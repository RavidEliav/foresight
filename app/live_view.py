"""Phase 10: what the live pages share: one cached read of the live line, and small helpers."""

from __future__ import annotations

from datetime import UTC, datetime

import streamlit as st

from foresight.live import store
from foresight.live.process import N_STEPS
from foresight.settings import Settings

REFRESH = "3s"       # the live parts of a page redraw this often
STALE_S = 180        # a worker silent this long is shown as stopped
SOURCE_NAMES = {"secom": "Real SECOM runs", "synthetic": "SYNTHETIC runs"}


def address(settings: Settings) -> str:
    return store.address(settings)


def snapshot(url: str, environment: str) -> dict:
    """The current session and what is on the line now. An unreachable store gives no session
    and an error (the page says the line can't be reached instead of failing)."""
    try:
        return _snapshot(url, environment)
    except Exception as exc:  # noqa: BLE001 (a database or network problem)
        from foresight.utils.logging import get_logger, redact

        get_logger("live").warning("live line unreachable: %s: %s", type(exc).__name__,
                                   redact(exc))
        return {"session": None, "error": type(exc).__name__}


snapshot.clear = lambda: _snapshot.clear()


@st.cache_data(ttl=2, show_spinner=False)
def _snapshot(url: str, environment: str) -> dict:
    session = store.current_session(url, environment)
    if not session:
        return {"session": None}
    sid = session["session_id"]
    return {
        "session": session,
        "on_line": store.runs_on_line(url, sid),
        "done": store.finished_runs(url, sid, 400),
        "events": store.events(url, sid, 40),
        "read_at": datetime.now(UTC),
    }


@st.cache_data(ttl=10, show_spinner=False)
def reviews(url: str, session_id: int) -> list[dict]:
    return store.reviews(url, session_id)


@st.cache_data(ttl=10, show_spinner=False)
def stats(url: str, session_id: int) -> dict:
    """The session's counts in total and per line hour (``store.stats``)."""
    return store.stats(url, session_id)


@st.cache_data(ttl=15, show_spinner=False)
def finished_all(url: str, session_id: int) -> list[dict]:
    """Every finished run of the session, newest first (the Model page's trend)."""
    return store.finished_runs(url, session_id, 100_000)


@st.cache_data(ttl=5, show_spinner=False)
def measurements(url: str, session_id: int, step: int, limit: int = 200) -> list[dict]:
    return store.measurements(url, session_id, step, limit)


def unavailable(snap: dict, icon: str) -> bool:
    """Say why there is nothing to show (unreachable, or not started); True if so."""
    if snap.get("error"):
        st.warning("The live line can't be reached right now. Please try again in a minute.",
                   icon=":material/cloud_off:")
        return True
    if snap["session"] is None:
        st.info("The line hasn't started yet. It starts with the worker.", icon=icon)
        return True
    return False


def running(session: dict) -> bool:
    age = session.get("heartbeat_age_s")
    return session["status"] == "running" and age is not None and age < STALE_S


def status_line(session: dict) -> str:
    """One line: the state, the source, the speed and when the session started."""
    if session["status"] == "running" and not running(session):
        state, color = "Worker not responding", "#F87171"
    else:
        state, color = {"running": ("Running", "#34D399"), "paused": ("Paused", "#FBBF24"),
                        "finished": ("Finished", "#94A3B8"),
                        "stopped": ("Stopped", "#94A3B8")}.get(session["status"],
                                                               (session["status"], "#94A3B8"))
    source = SOURCE_NAMES.get(session["source"], session["source"])
    synthetic = ' <span class="fs-live-syn">SYNTHETIC</span>' if session["source"] != "secom" \
        else ""
    from app import ui

    details = "" if ui.phone() else (  # a phone: the state and the source only
        f'<span title="The simulated line runs this many times faster than real time">'
        f'speed ×{float(session["speed"]):g}</span>'
        f'<span>session {session["session_id"]}, started '
        f'{local(session.get("started_at"), "%d %b %H:%M")}</span>'
        f'<span>{N_STEPS} simulated steps</span>')
    return (f'<div class="fs-live-status"><span class="dot" style="background:{color}"></span>'
            f'<b>{state}</b><span>{source}{synthetic}</span>{details}</div>')


STYLE = """<style>
.fs-live-status { display: flex; gap: 18px; align-items: center; flex-wrap: wrap;
  font-size: 14px; color: #94A3B8; margin: -6px 0 10px; }
.fs-live-status b { color: #E2E8F0; }
.fs-live-status .dot { width: 9px; height: 9px; border-radius: 50%; display: inline-block;
  box-shadow: 0 0 10px currentColor; }
.fs-live-syn { margin-left: 6px; padding: 2px 8px; border-radius: 6px; background: #4C1D95;
  color: #E9D5FF; font-size: 11px; letter-spacing: .08em; }
.fs-feed { display: flex; flex-direction: column; gap: 6px; font-size: 14px; }
.fs-feed div { display: flex; gap: 10px; align-items: baseline; color: #CBD5E1; }
.fs-feed .t { color: #64748B; font-size: 12px; min-width: 56px; }
.fs-feed .i { width: 18px; text-align: center; }
.fs-away { padding: 10px 16px; border-radius: 12px; border: 1px solid rgba(34,211,238,.35);
  background: rgba(34,211,238,.06); font-size: 14px; color: #CBD5E1; margin-bottom: 10px; }
.fs-away b { color: #E2E8F0; }
.fs-legend { display: flex; flex-wrap: wrap; gap: 6px 16px; font-size: 12.5px; color: #94A3B8;
  margin: 2px 0 4px; }
.fs-legend span { display: inline-flex; align-items: center; gap: 6px; }
.fs-legend i { font-style: normal; font-size: 14px; line-height: 1; }
</style>"""


def style() -> None:
    st.html(STYLE)


def ago(when, now: datetime) -> str:
    if when is None:
        return ""
    if isinstance(when, str):
        when = datetime.fromisoformat(when)
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    seconds = max(0, (now - when).total_seconds())
    if seconds < 60:
        return f"{seconds:.0f} s"
    if seconds < 3600:
        return f"{seconds / 60:.0f} min"
    return f"{seconds / 3600:.0f} h"


def pct(value, digits: int = 0) -> str:
    return "–" if value is None else f"{100 * value:.{digits}f}%"


def local(value, fmt: str = "%H:%M:%S") -> str:
    """A stored UTC time in the viewer's time zone (the browser's)."""
    from app.runs import local_zone
    from foresight.live.facts import when

    return when(value, local_zone(), fmt)


def hour(value: str) -> str:
    """A statistics hour ("2026-12-02T18", UTC) as the viewer's "20:00–21:00"."""
    from app.runs import local_zone
    from foresight.live.facts import hour_label

    return hour_label(value, local_zone())


def legend(items: list[tuple[str, str, str]]) -> None:
    """A row of (symbol, color, meaning) under a chart, so every color and mark is named."""
    st.html('<div class="fs-legend">' + "".join(
        f'<span><i style="color:{color}">{symbol}</i>{text}</span>'
        for symbol, color, text in items) + "</div>")
