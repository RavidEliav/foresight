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
    opened = st.session_state.pop("admin_tab", None)  # from the Line page's button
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
    ui.section_label("Sessions")
    rows = []
    for s in store.sessions(url, settings.environment):
        m = (s.get("summary") or {}).get("metrics") or {}
        rows.append({"Session": s["session_id"], "Source": live_view.SOURCE_NAMES.get(
            s["source"], s["source"]), "Status": s["status"],
            "Started": pd.to_datetime(s["started_at"]).strftime("%d %b %H:%M"),
            "Runs finished": (s.get("summary") or {}).get("finished"),
            "Model": (s.get("summary") or {}).get("version"),
            "Recall": live_view.pct(m.get("recall")),
            "Alarms": live_view.pct(m.get("alarm_rate"))})
    ui.table(pd.DataFrame(rows), max_rows=10)


def _ask(url: str, session_id: int, control: dict) -> None:
    store.request(url, session_id, control)
    st.toast("Sent to the line: it applies within a few seconds.", icon=":material/check:")
    live_view.snapshot.clear()
