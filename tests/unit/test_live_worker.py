"""Phase 10: the live worker (foresight.live.worker) with an in-memory stand-in for Supabase."""

import pytest

from foresight.live import worker as live_worker
from foresight.live.learner import LearnConfig
from foresight.settings import load_settings
from tests.unit.test_live import FakeSource


class FakeStore:
    """The functions of foresight.live.store the worker uses, kept in memory."""

    def __init__(self):
        self.sessions, self.runs, self.measurements = {}, {}, []
        self.events, self.reviews, self.controls = [], [], {}

    def address(self, settings):
        return "fake://"

    def create_session(self, url, environment, source, runs_per_minute=1.0, speed=1.0):
        sid = len(self.sessions) + 1
        self.sessions[sid] = {"session_id": sid, "environment": environment, "source": source,
                              "status": "running", "speed": speed, "line_minutes": 0}
        return sid

    def current_session(self, url, environment):
        return dict(self.sessions[max(self.sessions)]) if self.sessions else None

    def set_status(self, url, sid, status, **fields):
        self.sessions[sid].update(status=status, **fields)

    def take_request(self, url, sid):
        return self.controls.pop(sid, None)

    def write_tick(self, url, sid, line_minutes, runs, measurements, events, summary):
        self.sessions[sid].update(line_minutes=line_minutes, summary=summary)
        for run in runs:
            self.runs[(sid, run["key"])] = dict(run)
        self.measurements += measurements
        self.events += [dict(e, session_id=sid) for e in events]

    def add_review(self, url, sid, review):
        self.reviews.append((sid, review))

    def set_report(self, url, sid, review, report, status):
        self.reports = getattr(self, "reports", []) + [(sid, review, report, status)]


@pytest.fixture
def worker(monkeypatch, tmp_path):
    fake = FakeStore()
    monkeypatch.setattr(live_worker, "store", fake)
    settings = load_settings().model_copy(update={"database_url": "postgresql://fake"})
    settings.paths.runs_dir = tmp_path
    w = live_worker.Worker(settings, source=FakeSource(300), learn=LearnConfig(trees=20,
                                                                               min_fails=5))
    w.open()
    return w, fake


def test_the_worker_writes_runs_steps_outcomes_and_reviews(worker):
    w, fake = worker
    for _ in range(40):
        w.tick(15)
    sid = w.session["session_id"]
    runs = [r for (s, _), r in fake.runs.items() if s == sid]
    done = [r for r in runs if r["status"] == "done"]
    assert done and all(r["fail"] is not None for r in done)
    # a run still on the line has no outcome
    assert all(r.get("fail") is None for r in runs if r["status"] != "done")
    assert {m["step"] for m in fake.measurements} == set(range(1, 7))
    kinds = {e["kind"] for e in fake.events}
    assert {"outcome", "review"} <= kinds
    assert fake.reviews and fake.reviews[0][1]["promoted"]
    summary = fake.sessions[sid]["summary"]
    assert summary["finished"] == len(done) and summary["version"] >= 1
    assert any(r.get("risk") is not None for r in runs)


def test_controls_pause_speed_and_reset(worker):
    w, fake = worker
    sid = w.session["session_id"]
    fake.controls[sid] = {"action": "speed", "value": 500}
    w.controls()
    assert w.session["speed"] == 120.0  # capped
    fake.controls[sid] = {"action": "pause"}
    w.controls()
    assert fake.sessions[sid]["status"] == "paused"
    fake.controls[sid] = {"action": "reset"}
    w.controls()
    assert fake.sessions[sid]["status"] == "stopped"
    assert w.session["session_id"] == sid + 1 and w.learner.outcomes == []


def test_a_restarted_worker_carries_on_from_its_saved_state(worker, monkeypatch):
    w, fake = worker
    for _ in range(12):  # 180 line minutes: the 300 runs are not all through yet
        w.tick(15)
    assert w.session["status"] == "running"
    w.save()
    again = live_worker.Worker(w.settings, source=w.source, learn=w.learn)
    again.open()
    assert again.session["session_id"] == w.session["session_id"]
    assert again.line.clock == w.line.clock
    assert len(again.learner.outcomes) == len(w.learner.outcomes)
    a = [(e.kind, e.key) for e in again.line.advance(30)]
    b = [(e.kind, e.key) for e in w.line.advance(30)]
    assert a == b


def test_a_reset_can_keep_the_model_and_what_it_learned(worker):
    """Ravid (Dec 2): restarting the line shouldn't lose the learning. The new session starts
    with the same model and its training runs; its own metrics start empty, and the kept model
    is first reviewed after a full test window of runs it scored live."""
    w, fake = worker
    for _ in range(40):
        w.tick(15)
    before, version = len(w.learner.outcomes), w.learner.champion.number
    assert version >= 1
    sid = w.session["session_id"]
    fake.controls[sid] = {"action": "reset", "keep": True}
    w.controls()
    assert w.session["session_id"] == sid + 1
    kept = w.learner
    assert kept.champion.number == version and kept.outcomes == [] and not kept.reviews
    assert kept.carried == {"session": sid, "version": version, "runs": before,
                            "fails": kept.carried["fails"]}
    assert fake.sessions[sid + 1]["summary"]["carried"]["version"] == version
    for _ in range(6):  # some runs through: scored by the kept model from the first step
        w.tick(15)
    assert kept.outcomes and all(len(kept.risk[k]) == 6 for k, _ in kept.outcomes)
    assert not kept.reviews  # fewer than 200 of its own runs: no review yet
    assert kept.metrics()["runs"] == len(kept.outcomes)


def test_the_agents_review_can_be_asked_for_now(worker, monkeypatch):
    w, fake = worker
    for _ in range(40):
        w.tick(15)
    asked = []
    monkeypatch.setattr(w, "analyse", lambda review, force=False: asked.append(force))
    fake.controls[w.session["session_id"]] = {"action": "agents"}
    w.controls()
    assert asked == [True]
