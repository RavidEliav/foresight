"""Phase 10: Admin (developers). The line's controls (pause, speed, reset), the agents'
review on demand, the past sessions, and the account pages that were their own menu items
before (users and access, activity)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app import live_view, ui
from foresight.live import store
from foresight.settings import Settings

SPEEDS = [1, 5, 20, 60]
KEEP, FRESH = "keep", "fresh"
HELP = ("**Line controls**: pause, speed (how many times faster than real time the simulated "
        "line runs) and reset (a new session). **Agents' review**: the CrewAI agents' "
        "analysis of the latest finished runs (Findings), on demand. **Sessions**: every pass "
        "of runs through the line.")


def render(settings: Settings, viewer) -> None:
    live_view.style()
    ui.page_header("Admin", help=HELP)
    names = ["Line controls", "Agents' review", "Users & access", "Activity"]
    opened = st.session_state.pop("admin_tab", None)  # a tab another page asked for
    line, agents, users, activity = st.tabs(names, default=opened if opened in names else None)
    with line:
        controls(settings)
    with agents:
        agents_review(settings)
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
            "Speed (times faster than real time)", SPEEDS,
            default=current if current in SPEEDS else None, format_func=lambda s: f"×{s}",
            key="admin-speed")
        if speed and float(speed) != current:
            _ask(url, sid, {"action": "speed", "value": speed})
    with right, st.popover("Reset the line", icon=":material/restart_alt:", width="stretch"):
        st.markdown("A new session starts from the first run. The current session stays in "
                    "the history below.")
        source = st.radio("Runs", list(live_view.SOURCE_NAMES), key="admin-source",
                          format_func=lambda s: live_view.SOURCE_NAMES[s],
                          captions=["The 1,567 real runs, in time order (the headline "
                                    "results)", "Built from SECOM's statistics, with a hidden "
                                    "fault to find; labeled SYNTHETIC everywhere; always runs "
                                    "no earlier session had"])
        version = (session.get("summary") or {}).get("version") or 0
        model = st.radio("Model", [KEEP, FRESH], key="admin-model",
                         format_func=lambda m: f"Keep model v{version} and what it learned"
                         if m == KEEP else "Start from scratch (new models)",
                         captions=["Recommended: the new session goes on learning from where "
                                   "this one is", "As if the line had just been installed"])
        if model == KEEP and source == "secom" and session["source"] == "secom":
            st.warning("The kept model has already learned from these runs' results, so on a "
                       "second pass of SECOM it will look better than it is. For a fair test "
                       "use SYNTHETIC runs (new ones).", icon=":material/info:")
        if st.button("Reset now", type="primary", key="admin-reset"):
            _ask(url, sid, {"action": "reset", "source": source, "keep": model == KEEP})
    st.caption("At ×1 a run arrives about once a minute and a full pass of SECOM's 1,567 runs "
               "takes about 26 hours. The line keeps running when nobody is connected.")
    ui.section_label("Extended data")
    ui.label("Sessions")
    st.caption("A session is one pass of runs through the line. A new one starts when the "
               "worker first starts, when you reset the line (keeping the model or starting "
               "from scratch: the Model column), and by itself when SECOM's 1,567 real runs "
               "are all through (the line goes on with SYNTHETIC runs and new models). A "
               "worker restart continues the same session. Times are your clock time.")
    found = store.sessions(url, settings.environment)
    rows = []
    for s in found:
        total = live_view.stats(url, s["session_id"])["total"]
        summary = s.get("summary") or {}
        rows.append({
            "Session": s["session_id"],
            "Source": live_view.SOURCE_NAMES.get(s["source"], s["source"]),
            "Status": s["status"],
            "Started": live_view.local(s["started_at"], "%d %b %H:%M"),
            "Ended": live_view.local(s.get("finished_at"), "%d %b %H:%M"),
            "Model": "carried on from session " + str(summary["carried"]["session"])
            if summary.get("carried") else "new",
            "Runs started": total["started"], "Finished": total["finished"],
            "Failed": total["failed"], "Caught early": total["caught"],
            "Recall": live_view.pct(total["caught"] / total["failed"]) if total["failed"]
            else "–",
            "False alarms": total["false_alarms"],
            "Model at the end": f"v{summary.get('version')}" if summary.get("version")
            else "limits"})
    ui.table(pd.DataFrame(rows), max_rows=10)
    if found:
        from app import line_page

        pick = st.selectbox("A session's line statistics", [s["session_id"] for s in found],
                            format_func=lambda i: f"Session {i}", key="admin-session")
        ui.table(line_page.stats_table(live_view.stats(url, pick), hours=None), max_rows=12)


def agents_review(settings: Settings) -> None:
    """The agents' analysis of the latest finished runs, now: normally it runs by itself
    after a model review, at most every 30 minutes."""
    from foresight.live.worker import ANALYSIS_EVERY_S, ANALYSIS_MIN_RUNS, ANALYSIS_WINDOW

    st.markdown(
        f"After a model review the CrewAI agents analyse the latest {ANALYSIS_WINDOW} finished "
        f"runs (at most every {ANALYSIS_EVERY_S / 60:.0f} minutes; each costs about 1 US cent "
        "of LLM calls): the Data Contract, the data, their own models, anomalies and a cited "
        "engineering report. That's the Findings page, and Ask Foresight's \"This review\". "
        "It's a second opinion: the agents train their own models from scratch on those "
        "runs; the line's model (Model page) isn't changed by it.")
    url = live_view.address(settings)
    try:
        session = store.current_session(url, settings.environment)
    except Exception:  # noqa: BLE001 (a database or network problem)
        st.warning("The live line can't be reached right now.", icon=":material/cloud_off:")
        return
    if session is None:
        return
    sid = session["session_id"]
    found = live_view.reviews(url, sid)
    finished = (session.get("summary") or {}).get("finished", 0)
    if not found:
        st.info("No model review in this session yet.", icon=":material/hourglass_top:")
        return
    last = found[-1]
    state = {"started": "the agents' analysis of it was started",
             "skipped": "it has no agents' analysis (too soon after the last one)",
             "pending": "its agents' analysis is waiting"}.get(last.get("report_status") or "",
                                                               "it has no agents' analysis")
    st.caption(f"Latest model review: #{last['review']} after {last['labels']:,} finished "
               f"runs; {state}.")
    ready = last.get("report_status") != "started" and finished >= ANALYSIS_MIN_RUNS
    if st.button("Run the agents' review now", icon=":material/smart_toy:", type="primary",
                 disabled=not ready, key="admin-agents",
                 help=None if ready else "Needs a model review without an agents' analysis "
                 f"and at least {ANALYSIS_MIN_RUNS} finished runs this session."):
        _ask(url, sid, {"action": "agents"})
        st.caption("It appears in Findings when it finishes (a few minutes).")


def _ask(url: str, session_id: int, control: dict) -> None:
    store.request(url, session_id, control)
    st.toast("Sent to the line: it applies within a few seconds.", icon=":material/check:")
    live_view.snapshot.clear()
