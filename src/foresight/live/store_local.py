"""The live line's store on SQLite, for local runs and tests without Postgres (``sqlite:///path``).

The same functions as ``foresight.live.store``, with the same rows; JSON columns come back as
Python values, times as ISO text.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
create table if not exists live_sessions (
  session_id integer primary key autoincrement, environment text not null, source text not null,
  status text not null, runs_per_minute real not null default 1, speed real not null default 1,
  line_minutes real not null default 0, started_at text not null, finished_at text,
  heartbeat_at text, control text, summary text);
create table if not exists live_runs (
  session_id integer not null, run_key text not null, source_index integer not null,
  origin_time text, started_at text not null, updated_at text not null, step integer not null,
  status text not null, risk real, risks text not null, version integer, alarm_step integer,
  fail integer, data_flags text not null, started_line real, step_line real,
  finished_line real, primary key (session_id, run_key));
create table if not exists live_measurements (
  session_id integer not null, run_key text not null, step integer not null,
  measured_at text not null, sensor_values text not null, primary key (session_id, run_key, step));
create table if not exists live_reviews (
  session_id integer not null, review integer not null, version integer not null,
  promoted integer not null, reviewed_at text not null, labels integer not null,
  fails integer not null, record text not null, report text, report_status text,
  primary key (session_id, review));
create table if not exists live_events (
  event_id integer primary key autoincrement, session_id integer not null, at text not null,
  kind text not null, run_key text, detail text);
"""
JSON = {"control", "summary", "risks", "data_flags", "sensor_values", "record", "detail"}
BOOL = {"promoted", "fail"}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _dump(value) -> str | None:
    if value is None:
        return None
    return json.dumps(value, default=str, allow_nan=False) if not isinstance(value, str) \
        else value


def _clean(value):
    if isinstance(value, float) and value != value:  # NaN
        return None
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_clean(v) for v in value]
    return value


@contextmanager
def connect(url: str):
    path = Path(url.removeprefix("sqlite:///"))
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    columns = {r[1] for r in conn.execute("pragma table_info(live_runs)")}
    for column in ("started_line", "step_line", "finished_line"):  # a file from before them
        if column not in columns:
            conn.execute(f"alter table live_runs add column {column} real")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _row(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    out = dict(row)
    for key in out:
        if key in JSON and isinstance(out[key], str):
            out[key] = json.loads(out[key])
        elif key in BOOL and out[key] is not None:
            out[key] = bool(out[key])
    return out


def _rows(url: str, sql: str, params: list) -> list[dict]:
    with connect(url) as conn:
        return [_row(r) for r in conn.execute(sql, params).fetchall()]


def create_session(url, environment, source, runs_per_minute=1.0, speed=1.0) -> int:
    with connect(url) as conn:
        cur = conn.execute(
            "insert into live_sessions (environment, source, status, runs_per_minute, speed, "
            "started_at, heartbeat_at) values (?, ?, 'running', ?, ?, ?, ?)",
            [environment, source, runs_per_minute, speed, _now(), _now()])
        return int(cur.lastrowid)


def current_session(url, environment):
    rows = _rows(url, "select * from live_sessions where environment = ? "
                      "order by session_id desc limit 1", [environment])
    if not rows:
        return None
    row = rows[0]
    beat = row.get("heartbeat_at")
    row["heartbeat_age_s"] = (datetime.now(UTC) - datetime.fromisoformat(beat)).total_seconds() \
        if beat else None
    return row


def sessions(url, environment):
    return _rows(url, "select session_id, source, status, started_at, finished_at, line_minutes, "
                      "summary from live_sessions where environment = ? order by session_id desc",
                 [environment])


def request(url, session_id, control):
    with connect(url) as conn:
        conn.execute("update live_sessions set control = ? where session_id = ?",
                     [_dump(control), session_id])


def take_request(url, session_id):
    with connect(url) as conn:
        row = conn.execute("select control from live_sessions where session_id = ?",
                           [session_id]).fetchone()
        if row and row[0]:
            conn.execute("update live_sessions set control = null where session_id = ?",
                         [session_id])
            return json.loads(row[0])
    return None


def set_status(url, session_id, status, **fields):
    sets, values = ["status = ?", "heartbeat_at = ?"], [status, _now()]
    if status in ("finished", "stopped"):
        sets.append("finished_at = coalesce(finished_at, ?)")
        values.append(_now())
    for column in ("speed", "runs_per_minute"):
        if column in fields:
            sets.append(f"{column} = ?")
            values.append(fields[column])
    with connect(url) as conn:
        conn.execute(f"update live_sessions set {', '.join(sets)} where session_id = ?",
                     [*values, session_id])


def write_tick(url, session_id, line_minutes, runs, measurements, events, summary):
    now = _now()
    with connect(url) as conn:
        for r in runs:
            conn.execute(
                "insert into live_runs (session_id, run_key, source_index, origin_time, "
                "started_at, updated_at, step, status, risk, risks, version, alarm_step, fail, "
                "data_flags, started_line, step_line, finished_line) "
                "values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "on conflict (session_id, run_key) do update set step = excluded.step, "
                "status = excluded.status, risk = excluded.risk, risks = excluded.risks, "
                "version = excluded.version, alarm_step = excluded.alarm_step, "
                "fail = excluded.fail, data_flags = excluded.data_flags, "
                "step_line = excluded.step_line, finished_line = excluded.finished_line, "
                "updated_at = excluded.updated_at",
                [session_id, r["key"], r["index"],
                 None if r.get("origin_time") is None else str(r["origin_time"]),
                 str(r.get("started_at") or now), now, r["step"], r["status"], r.get("risk"),
                 _dump(_clean(r.get("risks", {}))), r.get("version"), r.get("alarm_step"),
                 r.get("fail"), _dump(_clean(r.get("data_flags", []))) or "[]",
                 r.get("started_line"), r.get("step_line"), r.get("finished_line")])
        for m in measurements:
            conn.execute("insert or ignore into live_measurements (session_id, run_key, step, "
                         "measured_at, sensor_values) values (?, ?, ?, ?, ?)",
                         [session_id, m["key"], m["step"], now, _dump(_clean(m["values"]))])
        for e in events:
            conn.execute("insert into live_events (session_id, at, kind, run_key, detail) "
                         "values (?, ?, ?, ?, ?)",
                         [session_id, now, e["kind"], e.get("key"),
                          _dump(_clean(e.get("detail")))])
        conn.execute("update live_sessions set line_minutes = ?, heartbeat_at = ?, "
                     "summary = coalesce(?, summary) where session_id = ?",
                     [line_minutes, now, _dump(_clean(summary)), session_id])


def add_review(url, session_id, review):
    with connect(url) as conn:
        conn.execute(
            "insert or ignore into live_reviews (session_id, review, version, promoted, "
            "reviewed_at, labels, fails, record, report_status) "
            "values (?, ?, ?, ?, ?, ?, ?, ?, 'pending')",
            [session_id, review["review"], review["version"], review["promoted"], _now(),
             review["labels"], review["fails"], _dump(_clean(review))])


def set_report(url, session_id, review, report, status):
    with connect(url) as conn:
        conn.execute("update live_reviews set report = ?, report_status = ? "
                     "where session_id = ? and review = ?", [report, status, session_id, review])


def runs_on_line(url, session_id):
    return _rows(url, "select * from live_runs where session_id = ? and status <> 'done' "
                      "order by started_at", [session_id])


def finished_runs(url, session_id, limit=500):
    return _rows(url, "select * from live_runs where session_id = ? and status = 'done' "
                      "order by updated_at desc, rowid desc limit ?", [session_id, limit])


def events(url, session_id, limit=50, kinds=None, since=None):
    where, params = ["session_id = ?"], [session_id]
    if kinds:
        where.append(f"kind in ({', '.join('?' * len(kinds))})")
        params += list(kinds)
    if since:
        where.append("at > ?")
        params.append(str(since))
    return _rows(url, f"select * from live_events where {' and '.join(where)} "
                      "order by event_id desc limit ?", [*params, limit])


def reviews(url, session_id):
    return _rows(url, "select * from live_reviews where session_id = ? order by review",
                 [session_id])


def measurements(url, session_id, step, limit=200):
    return _rows(url, "select run_key, measured_at, sensor_values from live_measurements "
                      "where session_id = ? and step = ? order by measured_at desc, rowid desc "
                      "limit ?", [session_id, step, limit])


def run_measurements(url, session_id, run_key):
    return _rows(url, "select step, measured_at, sensor_values from live_measurements where "
                      "session_id = ? and run_key = ? order by step", [session_id, run_key])


HOUR = "substr(replace({}, ' ', 'T'), 1, 13)"  # stored in UTC: '2026-12-02T18'


def stats(url, session_id):
    from foresight.live.store import line_stats

    flagged = "json_array_length(data_flags) > 0"
    return line_stats(
        _rows(url, f"select {HOUR.format('updated_at')} as hour, "
                   "count(*) as finished, sum(fail = 1) as failed, "
                   "sum(fail = 1 and alarm_step is not null) as caught, "
                   "sum(fail = 0 and alarm_step is not null) as false_alarms, "
                   f"sum({flagged}) as data_alarm_runs, max(version) as version "
                   "from live_runs where session_id = ? and status = 'done' group by 1 "
                   "order by 1", [session_id]),
        _rows(url, f"select {HOUR.format('started_at')} as hour, "
                   "count(*) as started from live_runs where session_id = ? group by 1",
              [session_id]),
        _rows(url, "select alarm_step, count(*) as n from live_runs where session_id = ? and "
                   "status = 'done' and fail = 1 group by 1", [session_id]),
        _rows(url, f"select count(*) as measured, coalesce(sum({flagged}), 0) as "
                   "data_alarm_runs from live_runs where session_id = ?", [session_id]))


def review_of_analysis(url, run_id):
    rows = _rows(url, "select * from live_reviews where report = ?", [run_id])
    return rows[0] if rows else None


def finished_between(url, session_id, first, last):
    return _rows(url, "select r.* from live_runs r, (select min(updated_at) lo, "
                      "max(updated_at) hi from live_runs where session_id = ? and run_key in "
                      "(?, ?)) b where r.session_id = ? and r.status = 'done' and "
                      "r.updated_at between b.lo and b.hi order by r.finished_line is not null, "
                      "r.finished_line, r.updated_at, r.rowid",
                 [session_id, first, last, session_id])
