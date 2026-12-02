"""Phase 10: Admin (developers). The line's controls (pause, speed, reset), its past sessions,
and the account pages that were their own menu items before (users and access, activity)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app import live_view, ui
from foresight.live import store
from foresight.settings import Settings

SPEEDS = [1, 5, 20, 60]


def render(settings: Settings, viewer, analyses=None) -> None:
    live_view.style()
    ui.page_header("Admin")
    names = ["Line controls", "Run an analysis", "Users & access", "Activity"]
    opened = st.session_state.pop("admin_tab", None)  # a tab another page asked for
    line, run, users, activity = st.tabs(names, default=opened if opened in names else None)
    with line:
        controls(settings)
    with run:  # the CrewAI analysis on demand: SECOM, an uploaded CSV or a scenario
        if analyses is not None:
            analyses()
    with users:
        from app import access_page

        access_page.render(settings, viewer)
    with activity:
        from app import activity_page

        activity_page.render(settings, viewer)


def controls(settings: Settings) -> None:
    url = live_view.address(settings)
    try:
        session = store.current_session(url, settings.environment)
    except Exception:  # noqa: BLE001 (a database or network problem)
        st.warning("The live line can't be reached right now.", icon=":material/cloud_off:")
        return
    if session is None:
        st.info("No line session yet: the worker starts one when it starts.",
                icon=":material/precision_manufacturing:")
        return
    st.html(live_view.status_line(session))
    sid = session["session_id"]
    pending = session.get("control")
    if pending:
        st.caption(f"Waiting for the worker: {pending.get('action')}…")
    left, middle, right = st.columns([1, 2, 1], vertical_alignment="bottom")
    with left:
        if session["status"] == "running":
            if st.button("Pause the line", icon=":material/pause:", width="stretch"):
                _ask(url, sid, {"action": "pause"})
        elif session["status"] == "paused" and st.button(
                "Resume", icon=":material/play_arrow:", type="primary", width="stretch"):
            _ask(url, sid, {"action": "resume"})
    with middle:
        current = float(session["speed"])
        speed = st.segmented_control(
            "Speed (line minutes per real minute)", SPEEDS,
            default=current if current in SPEEDS else None, format_func=lambda s: f"×{s}",
            key="admin-speed")
        if speed and float(speed) != current:
            _ask(url, sid, {"action": "speed", "value": speed})
    with right, st.popover("Reset the line", icon=":material/restart_alt:", width="stretch"):
        st.markdown("A new session starts with **new models**. The current session stays in "
                    "the history below.")
        source = st.radio("Runs", list(live_view.SOURCE_NAMES), key="admin-source",
                          format_func=lambda s: live_view.SOURCE_NAMES[s],
                          captions=["The 1,567 real runs, in time order (the headline "
                                    "results)", "Built from SECOM's statistics, with a hidden "
                                    "fault to find; labeled SYNTHETIC everywhere"])
        if st.button("Reset now", type="primary", key="admin-reset"):
            _ask(url, sid, {"action": "reset", "source": source})
    st.caption("At ×1 a run arrives about once a minute and a full pass of SECOM's 1,567 runs "
               "takes about 26 hours. The line keeps running when nobody is connected.")
    ui.section_label("Extended data")
    ui.label("Sessions")
    st.caption("A session is one pass of runs through the line, with its own models. A new one "
               "starts when the worker first starts, when you reset the line, and by itself "
               "when SECOM's 1,567 real runs are all through (the line goes on with SYNTHETIC "
               "runs). A worker restart continues the same session.")
    found = store.sessions(url, settings.environment)
    rows = []
    for s in found:
        total = live_view.stats(url, s["session_id"])["total"]
        summary = s.get("summary") or {}
        rows.append({
            "Session": s["session_id"],
            "Source": live_view.SOURCE_NAMES.get(s["source"], s["source"]),
            "Status": s["status"],
            "Started": pd.to_datetime(s["started_at"]).strftime("%d %b %H:%M"),
            "Ended": "" if not s.get("finished_at") else
            pd.to_datetime(s["finished_at"]).strftime("%d %b %H:%M"),
            "Line time": live_view.clock(s.get("line_minutes")),
            "Runs started": total["started"], "Finished": total["finished"],
            "Failed": total["failed"], "Caught early": total["caught"],
            "Recall": live_view.pct(total["caught"] / total["failed"]) if total["failed"]
            else "–",
            "False alarms": total["false_alarms"],
            "Model": f"v{summary.get('version')}" if summary.get("version") else "limits"})
    ui.table(pd.DataFrame(rows), max_rows=10)
    if found:
        from app import line_page

        pick = st.selectbox("A session's line statistics", [s["session_id"] for s in found],
                            format_func=lambda i: f"Session {i}", key="admin-session")
        ui.table(line_page.stats_table(live_view.stats(url, pick), hours=None), max_rows=12)


def _ask(url: str, session_id: int, control: dict) -> None:
    store.request(url, session_id, control)
    st.toast("Sent to the line: it applies within a few seconds.", icon=":material/check:")
    live_view.snapshot.clear()
