"""Phase 10: the live line's tables in Postgres (foresight.live.store), on a throwaway database."""

import os
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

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


def test_line_statistics_and_a_review_window(url):
    """Per clock hour and in total: started, finished, failed, caught early, false alarms, data
    alarms; the failures caught by each step; and a line review's runs found by its analysis."""
    from foresight.live import store
    from foresight.live.facts import line_facts

    env = f"stats-{datetime.now(UTC).timestamp():.0f}"
    sid = store.create_session(url, env, "synthetic")

    earlier = datetime.now(UTC) - timedelta(hours=3)  # two runs started three hours ago

    def run(key, minute, fail=None, alarm=None, flags=(), status="done"):
        return {"key": key, "index": int(key[1:]), "step": 6, "status": status, "risks": {},
                "version": 2, "alarm_step": alarm, "fail": fail, "data_flags": list(flags),
                "started_line": minute - 15, "step_line": minute, "finished_line": minute,
                "started_at": earlier if minute < 45 else None}

    store.write_tick(url, sid, 130.0, [
        run("Y00001", 30, fail=True, alarm=2), run("Y00002", 40, fail=False, alarm=4),
        run("Y00003", 50, fail=False, flags=[{"step": 1}]),
        run("Y00004", 70, fail=True), run("Y00005", 80, fail=True, alarm=5),
        run("Y00006", 125, status="running")], [], [], {"on_line": 1})
    stats = store.stats(url, sid)
    total = stats["total"]
    assert (total["started"], total["finished"], total["failed"], total["caught"],
            total["missed"], total["false_alarms"]) == (6, 5, 3, 2, 1, 1)
    assert total["data_alarm_runs"] == 1 and total["data_alarm_runs_all"] == 1
    assert total["measured"] == 6
    assert total["caught_by_step"] == {1: 0, 2: 1, 3: 1, 4: 1, 5: 2, 6: 2}
    hours = {r["hour"]: r for r in stats["hours"]}  # UTC clock hours, "2026-12-02T18"
    before = earlier.strftime("%Y-%m-%dT%H")
    assert hours[before]["started"] == 2 and hours[before]["finished"] == 0
    now = [r for h, r in hours.items() if h != before]
    assert sum(r["finished"] for r in now) == 5 and sum(r["started"] for r in now) == 4
    assert sum(r["caught"] for r in now) == 2 and sum(r["missed"] for r in now) == 1

    store.add_review(url, sid, {"review": 1, "version": 2, "promoted": True, "labels": 5,
                                "fails": 3})
    store.set_report(url, sid, 1, "20261203T100000000000Z", "started")
    review = store.review_of_analysis(url, "20261203T100000000000Z")
    assert review["session_id"] == sid and review["review"] == 1
    assert store.review_of_analysis(url, "20991231T000000000000Z") is None
    window = store.finished_between(url, sid, "Y00001", "Y00005")
    assert [r["run_key"] for r in window] == ["Y00001", "Y00002", "Y00003", "Y00004", "Y00005"]

    facts = line_facts(url, env, ZoneInfo("Asia/Jerusalem"))  # "The line now" sheet
    assert "## Totals this session" in facts and "caught early (alarmed before the final " \
        "test): 2 of 3 (66.7%)" in facts
    here = datetime.now(ZoneInfo("Asia/Jerusalem"))
    assert f"- {here:%H}:00–" in facts and "(the current hour)" in facts
