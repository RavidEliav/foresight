"""The live line's worker (ADR-039): runs the line and the learner, and writes to Supabase.

    python -m foresight.live.worker

It runs beside the app in the same Railway service and keeps going when nobody is connected.
Every tick (a few real seconds) it moves the line on by the time that passed times the speed,
scores every measured step, checks it against the live Data Contract, learns from every final
test result, and writes the batch in one transaction with its heartbeat.

Its state (the line and the learner, models included) is saved to the runs volume every few
minutes and after every review, so a redeploy or restart carries on where it was.
"""

from __future__ import annotations

import os
import signal
import time
from datetime import UTC, datetime
from pathlib import Path

import joblib

from foresight.data.secom import ensure_secom, load_raw
from foresight.live import store
from foresight.live.checks import check_step
from foresight.live.learner import LearnConfig, Learner
from foresight.live.line import Line, LineConfig
from foresight.live.process import N_STEPS
from foresight.live.sources import SecomReplay
from foresight.settings import Settings, load_settings
from foresight.utils.logging import get_logger, redact

log = get_logger("live")
TICK_S = 2.0          # real seconds between ticks
SAVE_EVERY_S = 180.0  # the state is saved this often (and after every review)
MAX_STEP_MIN = 30.0   # line minutes moved in one tick at most (a long pause doesn't flood)


class Worker:
    def __init__(self, settings: Settings, source=None, learn: LearnConfig | None = None):
        if not settings.database_url:
            raise SystemExit("the live line needs SUPABASE_DB_URL")
        self.settings, self.url = settings, settings.database_url
        self.env = settings.environment
        self.folder = settings.resolve(settings.paths.runs_dir) / "live"
        self.folder.mkdir(parents=True, exist_ok=True)
        if source is None:
            raw_dir = settings.resolve(settings.paths.data_raw_dir)
            ensure_secom(raw_dir)
            source = SecomReplay(load_raw(raw_dir))
        self.source, self.learn = source, learn or LearnConfig(seed=settings.seed)
        self.stopping = False
        self.session: dict | None = None
        self.line: Line | None = None
        self.learner: Learner | None = None
        self.runs: dict[str, dict] = {}   # what the database holds for runs on the line
        self.saved_at = 0.0

    # --- sessions ------------------------------------------------------------------------

    def open(self) -> None:
        """Carry on with the current session, or start a new one on real SECOM."""
        session = store.current_session(self.url, self.env)
        saved = self._load()
        if session and session["status"] in ("running", "paused") and saved and \
                saved["session_id"] == session["session_id"]:
            self.session, self.learner = session, saved["learner"]
            self.line = Line(self.source, LineConfig(seed=saved["seed"]), state=saved["line"])
            self.runs = saved["runs"]
            log.info("live session %s resumed at line minute %.0f", session["session_id"],
                     self.line.clock)
            return
        if session and session["status"] in ("running", "paused"):
            store.set_status(self.url, session["session_id"], "stopped")
            log.info("live session %s had no saved state: stopped", session["session_id"])
        self.new_session()

    def new_session(self, speed: float = 1.0) -> None:
        sid = store.create_session(self.url, self.env, self.source.name, speed=speed)
        self.session = store.current_session(self.url, self.env)
        self.line = Line(self.source, LineConfig(seed=self.settings.seed + sid))
        self.learner = Learner(self.learn)
        self.runs = {}
        self.save()
        log.info("live session %s started (%s)", sid, self.source.name)

    # --- the loop --------------------------------------------------------------------------

    def run(self) -> None:
        self.open()
        last = time.monotonic()
        while not self.stopping:
            time.sleep(TICK_S)
            now = time.monotonic()
            elapsed, last = now - last, now
            try:
                self.controls()
                if self.session["status"] == "running":
                    minutes = min(elapsed / 60 * float(self.session["speed"]), MAX_STEP_MIN)
                    self.tick(minutes)
                else:
                    store.set_status(self.url, self.session["session_id"],
                                     self.session["status"])  # heartbeat while paused
                if time.monotonic() - self.saved_at > SAVE_EVERY_S:
                    self.save()
            except Exception as exc:  # a failed tick is retried on the next one
                log.warning("live tick failed: %s: %s", type(exc).__name__, redact(exc))
                time.sleep(5)
        self.save()

    def controls(self) -> None:
        request = store.take_request(self.url, self.session["session_id"])
        if not request:
            return
        action, sid = request.get("action"), self.session["session_id"]
        log.info("live control: %s", request)
        if action in ("pause", "resume"):
            self.session["status"] = "paused" if action == "pause" else "running"
            store.set_status(self.url, sid, self.session["status"])
        elif action == "speed":
            self.session["speed"] = max(0.1, min(float(request.get("value", 1)), 120.0))
            store.set_status(self.url, sid, self.session["status"], speed=self.session["speed"])
        elif action == "reset":
            store.set_status(self.url, sid, "stopped")
            self.new_session(speed=float(self.session["speed"]))
            return
        store.write_tick(self.url, sid, self.line.clock, [], [],
                         [{"kind": "control", "detail": request}], None)

    def tick(self, minutes: float) -> None:
        sid = self.session["session_id"]
        changed: dict[str, dict] = {}
        measured, feed, reviews = [], [], []
        for event in self.line.advance(minutes):
            run = self.runs.get(event.key)
            if event.kind == "start":
                spec = self.source.run(event.index)
                run = self.runs[event.key] = {
                    "key": event.key, "index": event.index, "step": 0, "status": "running",
                    "started_at": datetime.now(UTC), "risks": {}, "data_flags": [],
                    "origin_time": spec.origin_time}
            elif event.kind == "step":
                result = self.learner.on_step(event.key, event.step, event.values)
                run["step"], run["version"] = event.step, result["version"]
                if result["risk"] is not None:
                    run["risk"] = round(result["risk"], 5)
                    run["risks"][str(event.step)] = run["risk"]
                if result["alarm"]:
                    run["alarm_step"] = event.step
                    feed.append({"kind": "alarm", "key": event.key, "detail": {
                        "step": event.step, "risk": run["risk"], "version": result["version"],
                        "threshold": self.learner.champion.thresholds.get(event.step)}})
                limits = None if self.learner.champion is None else \
                    self.learner.champion.steps[event.step].limits
                flags = check_step(event.step, event.values, limits)
                if flags:
                    run["data_flags"].extend(flags)
                    feed.extend({"kind": "data", "key": event.key, "detail": f} for f in flags)
                measured.append({"key": event.key, "step": event.step, "values": event.values})
            elif event.kind == "finish":
                run["status"] = "testing"
            elif event.kind == "outcome":
                run["status"], run["fail"] = "done", bool(event.fail)
                feed.append({"kind": "outcome", "key": event.key, "detail": {
                    "fail": run["fail"], "alarm_step": run.get("alarm_step")}})
                review = self.learner.on_outcome(event.key, run["fail"])
                if review:
                    reviews.append(review)
                    feed.append({"kind": "review", "detail": {
                        "review": review["review"], "version": review["version"],
                        "promoted": review["promoted"],
                        "challenger": review["challenger_pr_auc"],
                        "live": review["champion_pr_auc"]}})
            if run is not None:
                changed[event.key] = run
        summary = self.summary()
        store.write_tick(self.url, sid, self.line.clock, list(changed.values()), measured, feed,
                         summary)
        for key in [k for k, r in changed.items() if r["status"] == "done"]:
            self.runs.pop(key, None)
        for review in reviews:
            store.add_review(self.url, sid, review)
            self.save()
        if self.line.finished:
            store.set_status(self.url, sid, "finished")
            self.session["status"] = "finished"
            log.info("live session %s finished: every run has been through the line", sid)

    def summary(self) -> dict:
        learner = self.learner
        on_line = [r for r in self.runs.values() if r["status"] != "done"]
        return {
            "line_minutes": round(self.line.clock, 1),
            "on_line": len(on_line),
            "testing": sum(1 for r in on_line if r["status"] == "testing"),
            "finished": len(learner.outcomes),
            "fails": sum(f for _, f in learner.outcomes),
            "version": 0 if learner.champion is None else learner.champion.number,
            "reviews": len(learner.reviews),
            "next_review_in": max(0, learner.cfg.retrain_every - learner._since_review)
            if learner.reviews else max(0, learner.cfg.min_labels - len(learner.outcomes)),
            "steps": N_STEPS,
            "source_runs": len(self.source),
            "metrics": learner.metrics(),
            "thresholds": {} if learner.champion is None else learner.champion.thresholds,
        }

    # --- saving ------------------------------------------------------------------------------

    @property
    def path(self) -> Path:
        return self.folder / f"checkpoint-{self.env}.joblib"

    def save(self) -> None:
        temp = self.path.with_suffix(".tmp")
        joblib.dump({"session_id": self.session["session_id"], "seed": self.line.config.seed,
                     "line": self.line.state(), "learner": self.learner, "runs": self.runs},
                    temp, compress=3)
        os.replace(temp, self.path)
        self.saved_at = time.monotonic()

    def _load(self) -> dict | None:
        if not self.path.exists():
            return None
        try:
            return joblib.load(self.path)
        except Exception as exc:  # an unreadable save: start a new session
            log.warning("live state unreadable (%s): a new session starts", type(exc).__name__)
            return None


def main() -> int:
    worker = Worker(load_settings())

    def stop(*_):
        worker.stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    worker.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
