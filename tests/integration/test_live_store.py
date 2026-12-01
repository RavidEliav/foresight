"""Phase 10: the live line's tables in Postgres (foresight.live.store), on a throwaway database."""

import os
from datetime import UTC, datetime

import pytest

TEST_DB_URL = os.getenv("FORESIGHT_TEST_DB_URL")  # a throwaway Postgres (CI service container)


@pytest.fixture(params=["sqlite", "postgres"])
def url(request, tmp_path):
    if request.param == "sqlite":
        return f"sqlite:///{tmp_path / 'live.db'}"
    if not TEST_DB_URL:
        pytest.skip("set FORESIGHT_TEST_DB_URL to a throwaway Postgres")
    from foresight.registry.migrate import migrate

    migrate(TEST_DB_URL)
    return TEST_DB_URL


def test_a_session_ticks_reviews_and_is_read_back(url):
    from foresight.live import store

    TEST_DB_URL = url  # noqa: N806 (the same checks on both stores)
    env = f"test-{datetime.now(UTC).timestamp():.0f}"
    sid = store.create_session(TEST_DB_URL, env, "secom")
    assert store.current_session(TEST_DB_URL, env)["status"] == "running"

    run = {"key": "S0001", "index": 0, "step": 1, "status": "running", "risk": 0.2,
           "risks": {"1": 0.2}, "version": 1, "data_flags": [],
           "origin_time": datetime(2008, 7, 19, 11, 55, tzinfo=UTC)}
    values = {"f_000": 3030.93, "f_001": None, "f_002": float("nan")}
    store.write_tick(TEST_DB_URL, sid, 12.5, [run], [{"key": "S0001", "step": 1,
                                                       "values": values}],
                     [{"kind": "alarm", "key": "S0001", "detail": {"step": 1}}],
                     {"on_line": 1, "metrics": {"recall": None}})
    on_line = store.runs_on_line(TEST_DB_URL, sid)
    assert [r["run_key"] for r in on_line] == ["S0001"] and on_line[0]["fail"] is None
    stored = store.measurements(TEST_DB_URL, sid, 1)[0]["sensor_values"]
    assert stored == {"f_000": 3030.93, "f_001": None, "f_002": None}  # NaN stored as null

    store.write_tick(TEST_DB_URL, sid, 30.0, [dict(run, step=6, status="done", fail=True)], [],
                     [{"kind": "outcome", "key": "S0001", "detail": {"fail": True}}], None)
    assert store.runs_on_line(TEST_DB_URL, sid) == []
    assert store.finished_runs(TEST_DB_URL, sid)[0]["fail"] is True
    session = store.current_session(TEST_DB_URL, env)
    assert session["line_minutes"] == 30.0 and session["summary"]["on_line"] == 1  # kept

    store.add_review(TEST_DB_URL, sid, {"review": 1, "version": 1, "promoted": True,
                                        "labels": 100, "fails": 7, "thresholds": {"1": 0.3}})
    store.set_report(TEST_DB_URL, sid, 1, "Shift report", "done")
    review = store.reviews(TEST_DB_URL, sid)[0]
    assert review["report"] == "Shift report" and review["record"]["thresholds"] == {"1": 0.3}
    assert [e["kind"] for e in store.events(TEST_DB_URL, sid)] == ["outcome", "alarm"]
    assert [e["kind"] for e in store.events(TEST_DB_URL, sid, kinds=("alarm",))] == ["alarm"]

    store.request(TEST_DB_URL, sid, {"action": "pause"})
    assert store.take_request(TEST_DB_URL, sid) == {"action": "pause"}
    assert store.take_request(TEST_DB_URL, sid) is None
    store.set_status(TEST_DB_URL, sid, "stopped")
    assert store.current_session(TEST_DB_URL, env)["finished_at"] is not None
