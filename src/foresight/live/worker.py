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
from foresight.live.sources import SecomReplay, SyntheticSource
from foresight.settings import Settings, load_settings
from foresight.utils.logging import get_logger, redact

log = get_logger("live")
TICK_S = 2.0          # real seconds between ticks
SAVE_EVERY_S = 180.0  # the state is saved this often (and after every review)
MAX_STEP_MIN = 30.0   # line minutes moved in one tick at most (a long pause doesn't flood)
# the agents' review: the full CrewAI analysis of the latest finished runs, after a review
ANALYSIS_EVERY_S = 1800.0   # at most this often (each costs about 1 US cent of LLM calls)
ANALYSIS_MIN_RUNS = 300     # enough finished runs (and failures) for the analysis's gates
ANALYSIS_WINDOW = 600       # the latest finished runs it analyses


class Worker:
    def __init__(self, settings: Settings, source=None, learn: LearnConfig | None = None):
        self.settings, self.url = settings, store.address(settings)  # SQLite without Supabase
        self.env = settings.environment
        self.folder = settings.resolve(settings.paths.runs_dir) / "live"
        self.folder.mkdir(parents=True, exist_ok=True)
        if source is None:  # real SECOM first, then SYNTHETIC runs built from it
            raw_dir = settings.resolve(settings.paths.data_raw_dir)
            ensure_secom(raw_dir)
            raw = load_raw(raw_dir)
            self.sources = {"secom": SecomReplay(raw),
                            "synthetic": SyntheticSource(raw, seed=settings.seed)}
        else:
            self.sources = {source.name: source}
        self.source = next(iter(self.sources.values()))
        self.learn = learn or LearnConfig(seed=settings.seed)
        self.stopping = False
        self.session: dict | None = None
        self.line: Line | None = None
        self.learner: Learner | None = None
        self.runs: dict[str, dict] = {}   # what the database holds for runs on the line
        self.saved_at = 0.0
        self.index_of: dict[str, int] = {}  # run key -> its index in the source
        self.analysed_at = 0.0              # wall time of the last agents' analysis
        self.next_synthetic = 0             # the first SYNTHETIC run no session has used yet

    # --- sessions ------------------------------------------------------------------------

    def open(self) -> None:
        """Carry on with the current session, or start a new one on real SECOM."""
        session = store.current_session(self.url, self.env)
        saved = self._load()
        if session and session["status"] in ("running", "paused") and saved and \
                saved["session_id"] == session["session_id"] and \
                session["source"] in self.sources:
            self.source = self.sources[session["source"]]
            self.session, self.learner = session, saved["learner"]
            self.line = Line(self.source, LineConfig(seed=saved["seed"],
                                                     first_index=saved.get("first_index", 0)),
                             state=saved["line"])
            self.runs = saved["runs"]
            self.index_of = saved.get("index_of", {})
            self.next_synthetic = saved.get("next_synthetic", 0)
            log.info("live session %s resumed at line minute %.0f", session["session_id"],
                     self.line.clock)
            return
        if session and session["status"] in ("running", "paused"):
            store.set_status(self.url, session["session_id"], "stopped")
            log.info("live session %s had no saved state: stopped", session["session_id"])
        self.new_session()

    def new_session(self, speed: float | None = None, source: str | None = None,
                    keep: bool = False) -> None:
        """A new session. ``keep``: its model carries on from the current session's (the
        model, its alarm thresholds and every run it learned from); else new models from
        scratch. Its speed: the one given, else FORESIGHT_LIVE_SPEED (CI and demos run the line
        faster), else real time. A SYNTHETIC session always gets runs no earlier session had."""
        if speed is None:
            speed = float(os.getenv("FORESIGHT_LIVE_SPEED", "1"))
        previous = self.learner
        earlier = (self.session or {}).get("session_id")
        if self.line is not None and self.source.name == "synthetic":
            self.next_synthetic = max(self.next_synthetic, self.line.next_index)
        if source in self.sources:
            self.source = self.sources[source]
        first = self.next_synthetic if self.source.name == "synthetic" else 0
        sid = store.create_session(self.url, self.env, self.source.name, speed=speed)
        self.session = store.current_session(self.url, self.env)
        self.line = Line(self.source, LineConfig(seed=self.settings.seed + sid,
                                                 first_index=first))
        self.learner = Learner(self.learn)
        if keep and previous is not None:
            self.learner.carry_from(previous, earlier)
        self.runs, self.index_of = {}, {}
        store.write_tick(self.url, sid, 0.0, [], [], [], self.summary())
        self.save()
        log.info("live session %s started (%s, %s)", sid, self.source.name,
                 f"model carried on from session {earlier}" if self.learner.carried
                 else "new models")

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
            self.new_session(speed=float(self.session["speed"]), source=request.get("source"),
                             keep=bool(request.get("keep")))
            return
        elif action == "agents" and self.learner.reviews:  # the agents' review now (Admin)
            self.analyse(self.learner.reviews[-1], force=True)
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
                self.index_of[event.key] = event.index
                run = self.runs[event.key] = {
                    "key": event.key, "index": event.index, "step": 0, "status": "running",
                    "started_at": datetime.now(UTC), "risks": {}, "data_flags": [],
                    "origin_time": spec.origin_time, "started_line": round(event.at, 2),
                    "step_line": round(event.at, 2)}
            elif event.kind == "step":
                result = self.learner.on_step(event.key, event.step, event.values)
                run["step"], run["version"] = event.step, result["version"]
                run["step_line"] = round(event.at, 2)
                if result["risk"] is not None:
                    run["risk"] = round(result["risk"], 5)
                    run["risks"][str(event.step)] = run["risk"]
                if result["alarm"]:
                    run["alarm_step"] = event.step
                    feed.append({"kind": "alarm", "key": event.key, "detail": {
                        "step": event.step, "risk": run["risk"], "version": result["version"],
                        "threshold": self.learner.champion.thresholds.get(event.step),
                        "line": round(event.at, 2)}})
                limits = None if self.learner.champion is None else \
                    self.learner.champion.steps[event.step].limits
                flags = check_step(event.step, event.values, limits)
                if flags:
                    run["data_flags"].extend(flags)
                    feed.extend({"kind": "data", "key": event.key,
                                 "detail": {**f, "line": round(event.at, 2)}} for f in flags)
                measured.append({"key": event.key, "step": event.step, "values": event.values})
            elif event.kind == "finish":
                run["status"], run["step_line"] = "testing", round(event.at, 2)
            elif event.kind == "outcome":
                run["status"], run["fail"] = "done", bool(event.fail)
                run["finished_line"] = round(event.at, 2)
                feed.append({"kind": "outcome", "key": event.key, "detail": {
                    "fail": run["fail"], "alarm_step": run.get("alarm_step"),
                    "line": round(event.at, 2)}})
                review = self.learner.on_outcome(event.key, run["fail"])
                if review:
                    reviews.append(review)
                    feed.append({"kind": "review", "detail": {
                        "review": review["review"], "version": review["version"],
                        "promoted": review["promoted"],
                        "challenger": review["challenger_pr_auc"],
                        "live": review["champion_pr_auc"], "line": round(event.at, 2)}})
            if run is not None:
                changed[event.key] = run
        summary = self.summary()
        store.write_tick(self.url, sid, self.line.clock, list(changed.values()), measured, feed,
                         summary)
        for key in [k for k, r in changed.items() if r["status"] == "done"]:
            self.runs.pop(key, None)
        for review in reviews:
            store.add_review(self.url, sid, review)
            self.analyse(review)
            self.save()
        if self.line.finished:
            store.set_status(self.url, sid, "finished")
            self.session["status"] = "finished"
            log.info("live session %s finished: every run has been through the line", sid)
            if self.source.name == "secom" and "synthetic" in self.sources:
                # the real runs are all through: the line goes on with SYNTHETIC runs and new
                # models (never mixed with the real session's)
                self.new_session(speed=float(self.session["speed"]), source="synthetic")

    def analyse(self, review: dict, force: bool = False) -> None:
        """Hand the latest finished runs to the agents: the full CrewAI analysis (Data Contract,
        four crews, the cited engineering report, the chat index) runs in the background on
        them, like an uploaded CSV. Its run id is kept with the review. ``force`` (Admin):
        now, even if the last one was less than ANALYSIS_EVERY_S ago."""
        from foresight import jobs

        sid, number = self.session["session_id"], review["review"]
        finished = len(self.learner.outcomes)
        recent = time.time() - self.analysed_at < ANALYSIS_EVERY_S and not force
        if finished < ANALYSIS_MIN_RUNS or recent:
            store.set_report(self.url, sid, number, None, "skipped")
            return
        keys = [k for k, _ in self.learner.outcomes[-ANALYSIS_WINDOW:]]
        try:
            run_id = jobs.start_run(
                self.settings, upload=self.window_csv(keys), upload_name="line-review.csv",
                user="the line", label=f"Line review {number}"
                + (" · SYNTHETIC" if self.source.name != "secom" else "")
                + f" · runs {keys[0]} to {keys[-1]}")
        except jobs.RunLimitError as exc:
            log.info("agents' review %s not started: %s", number, exc)
            store.set_report(self.url, sid, number, None, "skipped")
            return
        self.analysed_at = time.time()
        store.set_report(self.url, sid, number, run_id, "started")
        log.info("agents' review %s started: analysis %s on %d runs", number, run_id, len(keys))

    def window_csv(self, keys: list[str]) -> bytes:
        """The finished runs in the upload layout (timestamp, label, sensors), in time order."""
        import pandas as pd

        from foresight.data.secom import feature_names, to_upload_csv

        rows = []
        start = datetime(2008, 1, 1)
        for i, key in enumerate(keys):
            spec = self.source.run(self.index_of[key])
            rows.append({"run_id": i, "timestamp": spec.origin_time or start.replace(
                minute=0) + pd.Timedelta(minutes=i), "label_raw": 1 if spec.fail else -1,
                **dict(zip(feature_names(len(spec.values)), spec.values, strict=True))})
        frame = pd.DataFrame(rows).sort_values("timestamp", kind="stable")
        return to_upload_csv(frame)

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
            "carried": learner.carried,
            "first_index": self.line.config.first_index,
            **({"truth": {**self.source.ground_truth, "shifts": self.source.shifts_between(
                self.line.config.first_index, self.line.next_index)}}
               if hasattr(self.source, "shifts_between") else {}),
        }

    # --- saving ------------------------------------------------------------------------------

    @property
    def path(self) -> Path:
        return self.folder / f"checkpoint-{self.env}.joblib"

    def save(self) -> None:
        temp = self.path.with_suffix(".tmp")
        joblib.dump({"session_id": self.session["session_id"], "seed": self.line.config.seed,
                     "line": self.line.state(), "learner": self.learner, "runs": self.runs,
                     "index_of": self.index_of, "first_index": self.line.config.first_index,
                     "next_synthetic": self.next_synthetic},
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
