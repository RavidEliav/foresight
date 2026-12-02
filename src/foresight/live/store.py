"""The live line in Supabase Postgres (ADR-039): the worker writes, the pages read.

One short connection per call, like the run registry. The worker writes one batch a tick (a
few seconds of line time) in one transaction. A ``sqlite:///path`` address uses the same
functions on SQLite (``store_local``), for local runs and tests without Postgres.
"""

from __future__ import annotations

import functools
import json
import math

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from foresight.live import store_local
from foresight.live.process import N_STEPS
from foresight.registry.db import connect


def _either(fn):
    """Postgres, or SQLite for a sqlite:/// address."""
    @functools.wraps(fn)
    def call(url: str, *args, **kwargs):
        if url.startswith("sqlite:"):
            return getattr(store_local, fn.__name__)(url, *args, **kwargs)
        return fn(url, *args, **kwargs)
    return call


def address(settings) -> str:
    """The live line's store: Supabase Postgres, or a local SQLite file without it."""
    if settings.database_url:
        return settings.database_url
    return f"sqlite:///{settings.resolve(settings.paths.runs_dir) / 'live' / 'live.db'}"


def _json(value):
    """JSON for jsonb columns, with NaN as null (Postgres refuses NaN in JSON)."""
    def clean(v):
        if isinstance(v, float) and not math.isfinite(v):
            return None
        if isinstance(v, dict):
            return {str(k): clean(x) for k, x in v.items()}
        if isinstance(v, list | tuple):
            return [clean(x) for x in v]
        return v
    return Jsonb(clean(value))


# --- sessions ----------------------------------------------------------------------------------

@_either
def create_session(url: str, environment: str, source: str, runs_per_minute: float = 1.0,
                   speed: float = 1.0) -> int:
    with connect(url) as conn:
        row = conn.execute(
            "insert into foresight.live_sessions (environment, source, status, runs_per_minute,"
            " speed, heartbeat_at) values (%s, %s, 'running', %s, %s, now()) "
            "returning session_id", [environment, source, runs_per_minute, speed]).fetchone()
    return int(row[0])


@_either
def current_session(url: str, environment: str) -> dict | None:
    with connect(url) as conn, conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            "select *, extract(epoch from now() - heartbeat_at) as heartbeat_age_s "
            "from foresight.live_sessions where environment = %s "
            "order by session_id desc limit 1", [environment]).fetchone()


@_either
def sessions(url: str, environment: str) -> list[dict]:
    with connect(url) as conn, conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            "select session_id, source, status, started_at, finished_at, line_minutes, summary "
            "from foresight.live_sessions where environment = %s order by session_id desc",
            [environment]).fetchall()


@_either
def request(url: str, session_id: int, control: dict) -> None:
    """A developer's request (pause, resume, speed, stop); the worker applies it."""
    with connect(url) as conn:
        conn.execute("update foresight.live_sessions set control = %s where session_id = %s",
                     [_json(control), session_id])


@_either
def take_request(url: str, session_id: int) -> dict | None:
    with connect(url) as conn, conn.transaction():
        row = conn.execute(
            "select control from foresight.live_sessions where session_id = %s for update",
            [session_id]).fetchone()
        if row and row[0]:
            conn.execute("update foresight.live_sessions set control = null "
                         "where session_id = %s", [session_id])
            return row[0]
    return None


@_either
def set_status(url: str, session_id: int, status: str, **fields) -> None:
    sets, values = ["status = %s", "heartbeat_at = now()"], [status]
    if status in ("finished", "stopped"):
        sets.append("finished_at = coalesce(finished_at, now())")
    for column in ("speed", "runs_per_minute"):
        if column in fields:
            sets.append(f"{column} = %s")
            values.append(fields[column])
    with connect(url) as conn:
        conn.execute(f"update foresight.live_sessions set {', '.join(sets)} "
                     "where session_id = %s", [*values, session_id])


# --- the worker's batch ------------------------------------------------------------------------

@_either
def write_tick(url: str, session_id: int, line_minutes: float, runs: list[dict],
               measurements: list[dict], events: list[dict], summary: dict | None) -> None:
    """Everything one tick produced, in one transaction; also the heartbeat."""
    with connect(url) as conn, conn.transaction(), conn.cursor() as cur:
        if runs:
            cur.executemany(
                "insert into foresight.live_runs (session_id, run_key, source_index, origin_time,"
                " started_at, step, status, risk, risks, version, alarm_step, fail, data_flags,"
                " started_line, step_line, finished_line) values (%s, %s, %s, %s, "
                "coalesce(%s, now()), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "on conflict (session_id, run_key) do update set step = excluded.step, "
                "status = excluded.status, risk = excluded.risk, risks = excluded.risks, "
                "version = excluded.version, alarm_step = excluded.alarm_step, "
                "fail = excluded.fail, data_flags = excluded.data_flags, "
                "step_line = excluded.step_line, finished_line = excluded.finished_line, "
                "updated_at = now()",
                [[session_id, r["key"], r["index"], r.get("origin_time"), r.get("started_at"),
                  r["step"], r["status"], r.get("risk"), _json(r.get("risks", {})),
                  r.get("version"), r.get("alarm_step"), r.get("fail"),
                  _json(r.get("data_flags", [])), r.get("started_line"), r.get("step_line"),
                  r.get("finished_line")] for r in runs])
        if measurements:
            cur.executemany(
                "insert into foresight.live_measurements (session_id, run_key, step, "
                "sensor_values) values (%s, %s, %s, %s) on conflict do nothing",
                [[session_id, m["key"], m["step"], _json(m["values"])] for m in measurements])
        if events:
            cur.executemany(
                "insert into foresight.live_events (session_id, kind, run_key, detail) "
                "values (%s, %s, %s, %s)",
                [[session_id, e["kind"], e.get("key"), _json(e.get("detail"))] for e in events])
        cur.execute(
            "update foresight.live_sessions set line_minutes = %s, heartbeat_at = now(), "
            "summary = coalesce(%s, summary) where session_id = %s",
            [line_minutes, _json(summary) if summary is not None else None, session_id])


@_either
def add_review(url: str, session_id: int, review: dict) -> None:
    with connect(url) as conn:
        conn.execute(
            "insert into foresight.live_reviews (session_id, review, version, promoted, labels, "
            "fails, record, report_status) values (%s, %s, %s, %s, %s, %s, %s, 'pending') "
            "on conflict (session_id, review) do nothing",
            [session_id, review["review"], review["version"], review["promoted"],
             review["labels"], review["fails"], _json(review)])


@_either
def set_report(url: str, session_id: int, review: int, report: str | None, status: str) -> None:
    with connect(url) as conn:
        conn.execute("update foresight.live_reviews set report = %s, report_status = %s "
                     "where session_id = %s and review = %s", [report, status, session_id, review])


# --- the pages' reads --------------------------------------------------------------------------

def _rows(url: str, sql: str, params: list) -> list[dict]:
    with connect(url) as conn, conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(sql, params).fetchall()


@_either
def runs_on_line(url: str, session_id: int) -> list[dict]:
    return _rows(url, "select * from foresight.live_runs where session_id = %s and "
                      "status <> 'done' order by started_at", [session_id])


@_either
def finished_runs(url: str, session_id: int, limit: int = 500) -> list[dict]:
    return _rows(url, "select * from foresight.live_runs where session_id = %s and "
                      "status = 'done' order by updated_at desc limit %s", [session_id, limit])


@_either
def events(url: str, session_id: int, limit: int = 50, kinds: tuple[str, ...] | None = None,
           since: str | None = None) -> list[dict]:
    where, params = ["session_id = %s"], [session_id]
    if kinds:
        where.append("kind = any(%s)")
        params.append(list(kinds))
    if since:
        where.append("at > %s")
        params.append(since)
    return _rows(url, f"select * from foresight.live_events where {' and '.join(where)} "
                      "order by event_id desc limit %s", [*params, limit])


@_either
def reviews(url: str, session_id: int) -> list[dict]:
    return _rows(url, "select * from foresight.live_reviews where session_id = %s "
                      "order by review", [session_id])


@_either
def measurements(url: str, session_id: int, step: int, limit: int = 200) -> list[dict]:
    """The latest values a step measured (newest first)."""
    return _rows(url, "select run_key, measured_at, sensor_values from "
                      "foresight.live_measurements where session_id = %s and step = %s "
                      "order by measured_at desc limit %s", [session_id, step, limit])


HOUR = "to_char(date_trunc('hour', {} at time zone 'UTC'), 'YYYY-MM-DD\"T\"HH24')"
STATS_HOURS = """select """ + HOUR.format("updated_at") + """ as hour, count(*) as finished,
  count(*) filter (where fail) as failed,
  count(*) filter (where fail and alarm_step is not null) as caught,
  count(*) filter (where not fail and alarm_step is not null) as false_alarms,
  count(*) filter (where jsonb_array_length(data_flags) > 0) as data_alarm_runs,
  max(version) as version
from foresight.live_runs where session_id = %s and status = 'done' group by 1 order by 1"""
STATS_STARTED = """select """ + HOUR.format("started_at") + """ as hour, count(*) as started
from foresight.live_runs where session_id = %s group by 1"""
STATS_CAUGHT = """select alarm_step, count(*) as n from foresight.live_runs
where session_id = %s and status = 'done' and fail group by 1"""
STATS_ALL = """select count(*) as measured,
  count(*) filter (where jsonb_array_length(data_flags) > 0) as data_alarm_runs
from foresight.live_runs where session_id = %s"""


@_either
def stats(url: str, session_id: int) -> dict:
    """The session's counts, in total and per clock hour in UTC (see ``line_stats``)."""
    return line_stats(*(_rows(url, sql, [session_id]) for sql in
                        (STATS_HOURS, STATS_STARTED, STATS_CAUGHT, STATS_ALL)))


def line_stats(hours: list[dict], started: list[dict], caught: list[dict],
               everything: list[dict]) -> dict:
    """Per clock hour ("2026-12-02T18", in UTC; the pages show it in the viewer's time): runs
    started and finished, failed, caught early (alarmed before the final test), missed, false
    alarms and runs with a data alarm; the totals; and how many failures each step had caught
    by then (cumulative)."""
    begun = {str(r["hour"]): int(r["started"]) for r in started}
    done = {str(r["hour"]): r for r in hours}
    rows = []
    for h in sorted({*begun, *done}):
        r = done.get(h, {})
        failed, caught_n = int(r.get("failed") or 0), int(r.get("caught") or 0)
        rows.append({"hour": h, "started": begun.get(h, 0), "finished": int(r.get("finished") or 0),
                     "failed": failed, "caught": caught_n, "missed": failed - caught_n,
                     "false_alarms": int(r.get("false_alarms") or 0),
                     "data_alarm_runs": int(r.get("data_alarm_runs") or 0),
                     "version": r.get("version")})
    total = {k: sum(r[k] for r in rows) for k in ("started", "finished", "failed", "caught",
                                                   "missed", "false_alarms", "data_alarm_runs")}
    first = {int(r["alarm_step"]): int(r["n"]) for r in caught if r["alarm_step"] is not None}
    total["caught_by_step"] = {s: sum(n for k, n in first.items() if k <= s) for s in
                               range(1, N_STEPS + 1)}
    every = everything[0] if everything else {}
    total["measured"] = int(every.get("measured") or 0)
    total["data_alarm_runs_all"] = int(every.get("data_alarm_runs") or 0)
    return {"hours": rows, "total": total}


@_either
def run_measurements(url: str, session_id: int, run_key: str) -> list[dict]:
    """One run's measurements, step by step, with when each was taken."""
    return _rows(url, "select step, measured_at, sensor_values from foresight.live_measurements "
                      "where session_id = %s and run_key = %s order by step",
                 [session_id, run_key])


@_either
def review_of_analysis(url: str, run_id: str) -> dict | None:
    """The line review whose agents' analysis is ``run_id``, if it is one."""
    rows = _rows(url, "select * from foresight.live_reviews where report = %s", [run_id])
    return rows[0] if rows else None


@_either
def finished_between(url: str, session_id: int, first: str, last: str) -> list[dict]:
    """The finished runs from ``first`` to ``last`` in the order they finished."""
    return _rows(url, "with b as (select min(updated_at) lo, max(updated_at) hi from "
                      "foresight.live_runs where session_id = %s and run_key in (%s, %s)) "
                      "select r.* from foresight.live_runs r, b where r.session_id = %s and "
                      "r.status = 'done' and r.updated_at between b.lo and b.hi "
                      "order by r.finished_line nulls first, r.updated_at",
                 [session_id, first, last, session_id])


def as_json(value) -> str:
    return json.dumps(value, default=str)
