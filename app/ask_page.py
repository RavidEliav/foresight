"""Ask Foresight: questions about the live line now (its current numbers), the selected
analysis (only from its artifacts, §18.3) or all analyses."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from app import ui
from app.runs import cited, no_run, run_line
from foresight.settings import Settings
from foresight.sources import file_title

EXAMPLES = ["What is the model's test PR-AUC?", "Which sensors differ most between failing "
            "and passing runs?", "What are the hypotheses and how confident are they?",
            "Did the data pass the Data Contract validation?"]
EXAMPLES_ALL = ["How did the test PR-AUC differ between runs?", "Which sensors were among the "
                "most important in several runs?", "Did the data pass the Data Contract in "
                "every run?"]
EXAMPLES_LIVE = ["How many failures were caught this hour?", "What is the model's recall so "
                 "far?", "How many runs had a data alarm?", "Which runs alarmed last?"]
LIVE, THIS, ALL = "The line now", "This review", "All reviews"
HELP = ("**How to read this page.** Ask a question in plain words.\n\n"
        "- **The line now**: answered from the live line's current numbers (this session's "
        "totals, each hour, the model and its reviews, the latest alarms).\n"
        "- **This review**: answered from the agents' report on the review chosen in the "
        "sidebar (Findings).\n"
        "- **All reviews**: across every review you can see.\n\n"
        "Every answer cites where it comes from; a question the sources can't answer gets "
        "\"Not found\" instead of a guess.")
SCOPES = [LIVE, THIS, ALL]


def render(run_dir: Path | None, settings: Settings) -> None:
    ui.page_header("Ask Foresight", help=HELP)
    from app.store import ALL_RUNS, LIVE_LINE

    if opened := st.session_state.get("chat_open"):  # a question from the sidebar: its scope
        st.session_state["chat_scope"] = {ALL_RUNS: ALL, LIVE_LINE: LIVE}.get(
            opened.get("run"), THIS)
    if st.session_state.get("chat_scope") not in SCOPES:  # unset, or from before Phase 10
        st.session_state["chat_scope"] = LIVE
    scope = st.segmented_control("Scope", SCOPES, key="chat_scope",
                                 label_visibility="collapsed") or LIVE
    every, live = scope == ALL, scope == LIVE
    if run_dir is None and not live:
        no_run("report to ask about")
        return
    if live:
        st.caption("The live line's numbers right now", help="Answers come only from the "
                   "line's current numbers (this session's totals, each line hour, the model "
                   "and its reviews, the latest alarms) and cite them; anything else gets "
                   "\"Not found in the live line's numbers.\"")
    elif every:
        runs = "All analyses" if ui.developer() else "Your analyses and the reference analysis"
        st.caption(runs, help="Answers come only from the analyses' reports, say which "
                   "analysis each statement is about and show its sources; anything else gets "
                   "\"Not found in the recorded runs.\"")
    else:
        run_line(run_dir, "Answers come only from this analysis's reports and show their "
                          "sources; anything else gets \"Not found in this run's artifacts.\"")

    key = LIVE_LINE if live else "all_runs" if every else str(run_dir)
    history: list[dict] = st.session_state.setdefault("chat", {}).setdefault(key, [])
    opened = st.session_state.pop("chat_open", None)  # picked in the sidebar's history
    if opened and opened.get("run") == (LIVE_LINE if live else ALL_RUNS if every
                                        else run_dir.name) and (
            not history or history[-1]["question"] != opened["question"]):
        history.append({**opened, "from_history": True})
    # the conversation scrolls in its own box (its height follows the window, ui.CSS), so the
    # title, the scope and the question bar stay in place
    log = st.container(height=400, key="chat-log", border=False)
    with log:
        for item in history:
            _show(item)
        if not history:
            st.caption("Ask a question below, or pick an example.")

    turn = st.session_state.setdefault("example_turn", 0)
    # the examples sit right above the question bar: on a computer both in one box under the
    # conversation (a chat input inside a container is not pinned to the window's bottom); on
    # a phone both pinned to the bottom of the screen (Streamlit's bottom area, st.bottom)
    with st.bottom if ui.phone() else st.container(), \
            st.container(key="ask-bottom", gap="small"):
        picked = st.pills("Examples", EXAMPLES_LIVE if live else EXAMPLES_ALL if every
                          else EXAMPLES, key=f"examples-{scope}-{turn}",
                          label_visibility="collapsed")
        prompt = ("Ask about the line now" if live else "Ask about all reviews" if every
                  else "Ask about this review")
        # one key for every scope: the bar changes its prompt instead of being replaced (a
        # second bar showed for a moment while the page redrew)
        question = st.chat_input(prompt, key="ask-input") or picked
    if picked:
        st.session_state["example_turn"] = turn + 1  # use a picked example only once
    if question:
        with log, st.chat_message("user"):
            st.markdown(question)
        with log, st.chat_message("assistant", avatar=ui.LOGO_IMAGE):
            with st.spinner("Reading the line's numbers..." if live
                            else "Searching all reports..." if every
                            else "Searching this review's reports..."):
                item = _ask(question, None if every or live else run_dir, settings, live)
            if item:  # shown at once, in place of the spinner; the redraw keeps it there
                _answer(item)
        if item:
            history.append(item)
            st.rerun()


def _ask(question: str, run_dir: Path | None, settings: Settings,
         live: bool = False) -> dict | None:
    """``live``: about the line now; ``run_dir`` None: about all runs. Logged with who asked
    (Phase 8.6)."""
    from app import store

    try:
        if live:
            return store.ask_live(question, settings, ui.user_email())
        if run_dir is None:  # a user's question covers their own runs and the reference run
            return store.ask_all(question, settings, ui.user_email(), store.visible_run_ids(
                settings, None if ui.developer() else ui.user_email()))
        return store.ask(question, run_dir, settings, ui.user_email())
    except Exception as exc:  # friendly message, never a stack trace; the store logs it
        from foresight.utils.logging import redact

        ui.friendly_error(f"The question could not be answered: {redact(exc)}")
        return None


def _show(item: dict) -> None:
    with st.chat_message("user"):
        st.markdown(item["question"])
    with st.chat_message("assistant", avatar=ui.LOGO_IMAGE):
        _answer(item)


def _answer(item: dict) -> None:
    st.markdown(cited(item["answer"]))  # Phase 8.10: sources as plain-name chips
    if item.get("from_history"):
        from app.runs import local_time

        st.caption(f"From the chat history, asked {local_time(item['time'])}")
    if item["refused"]:
        st.caption(f"Why: {item['reason']}")
    if item["sources"] and ui.developer():  # technical details (Phase 8.6)
        with st.expander(f"Sources ({len(item['sources'])})"):
            for s in item["sources"]:
                if isinstance(s, str):  # logged answers keep "file § section (score)"
                    st.markdown(f"**{s}**")
                    continue
                run = f"{_run_name(s['run'])} › " if s.get("run") else ""
                st.markdown(f"**{run}{file_title(s['file'])} › {s['section']}** · "
                            f"similarity {s['score']:.2f}")
                st.caption(s["text"])


def _run_name(label: str) -> str:
    """An All runs source's run ("run 20261118T201632841000Z: started ...") as its analysis
    name."""
    from app import store
    from foresight.sources import RUN_ID, run_name

    found = RUN_ID.search(label)
    if not found:
        return label
    numbers = store.analysis_numbers()
    return run_name(found.group(0), {r: f"Analysis {n}" for r, n in numbers.items()})
