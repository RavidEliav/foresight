"""Foresight Streamlit app (entry point used by Railway and local runs)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / "src", ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import streamlit as st  # noqa: E402

from app import auth, legal_page, ui  # noqa: E402
from foresight.settings import load_settings  # noqa: E402

st.set_page_config(page_title="Foresight", page_icon=str(ui.LOGO), layout="wide")
ui.apply_style()
settings = load_settings()
VIEW_KEY = "view_run"
PINNED_KEY = "view_pinned"  # True once the user picks a run in the sidebar


@st.cache_resource(show_spinner=False)
def _warm_embedding_model(models_dir: str) -> bool:
    """Once per server process: get the chat's embedding model ready in the background."""
    from app import store

    store.warm_up_chat(settings)
    return True


_warm_embedding_model(str(settings.resolve(settings.paths.models_dir)))


@st.cache_resource(show_spinner=False)
def _sync_registry(database_url: str) -> bool:
    """Once per server process: record the runs on this server in the Supabase registry."""
    from app import store

    store.sync_registry_in_background(settings)
    return True


_sync_registry(settings.database_url)


def line_page() -> None:
    from app import line_page as page
    page.render(settings)


def admin_page() -> None:
    from app import admin_page as page

    page.render(settings, auth.viewer())


def live_data_page() -> None:
    from app import data_live_page as page
    page.render(settings)


def live_model_page() -> None:
    from app import model_live_page as page
    page.render(settings)


def analysis_page() -> None:
    """Phase 10: the agents' analysis on demand (SECOM, an uploaded CSV or a scenario), for
    developers at /new only: in no menu, since the line's reviews run by themselves."""
    from app import run_page

    run_page.render(settings, FINDINGS)


def _run_selector() -> Path | None:
    """Sidebar choice of the analysis shown on Findings and Ask: the line's reviews, newest
    first (the newest is shown until another is picked), then the analyses from before the
    live line, marked "Earlier"."""
    from app import store
    from app.run_page import NEW_RUN_KEY
    from app.runs import describe_run, is_line_review, run_details

    runs = store.viewable_runs(settings, None if VIEWER.developer else VIEWER.email)
    if not runs:
        return None
    line = [p for p in runs if is_line_review(p)]
    options = [str(p) for p in [*line, *(p for p in runs if p not in line)]]
    reviews = {str(p) for p in line}

    def name(path: str) -> str:
        shown = describe_run(Path(path))
        return shown if path in reviews or not reviews else f"Earlier · {shown}"
    if new := st.session_state.pop(NEW_RUN_KEY, None):  # a run just finished: show it
        st.session_state[VIEW_KEY] = str(store.run_folder(settings, new))
        st.session_state[PINNED_KEY] = False
    if not st.session_state.get(PINNED_KEY) or st.session_state.get(VIEW_KEY) not in options:
        st.session_state[VIEW_KEY] = options[0]  # follow the newest run until one is picked
    choice = st.sidebar.selectbox("Analysis shown", options, key=VIEW_KEY,
                                  filter_mode=ui.search(),  # a phone: a tap opens the list
                                  format_func=name,
                                  help="The agents' review whose results Findings and Ask "
                                       "show; the newest is shown until you pick another. "
                                       "Earlier: analyses from before the live line. Times "
                                       "are in your local time zone.",
                                  on_change=lambda: st.session_state.update({PINNED_KEY: True}))
    st.sidebar.caption(run_details(Path(choice)))
    if store.is_stub(Path(choice)):  # an older run: its files are in Supabase (ADR-033)
        with st.sidebar, st.spinner("Loading the run's files..."):
            if not store.ensure_full(settings, Path(choice)):
                st.sidebar.warning("This run's files could not be loaded. Please try again in "
                                   "a minute.", icon=":material/cloud_off:")
    ui.run_report_button(Path(choice))  # the whole run in one PDF
    return Path(choice)


def _latest(required: str) -> Path | None:
    run_dir = SELECTED
    from app import store

    return run_dir if run_dir is not None and store.exists(run_dir, required) else None


def report_page() -> None:
    from app import report_page as page

    page.render(_latest("anomaly_summary.json"))


def ask_page() -> None:
    from app import ask_page as page

    page.render(_latest("engineering_report.md"), settings)


def activity_page() -> None:
    from app import activity_page as page

    page.render(settings, auth.viewer())


def review_page() -> None:
    from app import review_page as page

    page.render(settings, auth.viewer())


def gate_page() -> None:
    auth.gate_page(settings, SESSION, PRIVACY, TERMS)


def moved_page() -> None:
    """Phase 10: the batch pages became parts of the live pages."""
    ui.page_header("This page has moved")
    st.info("Foresight now follows a live line. The line, its data, its model, the agents' "
            "findings and Ask Foresight are in the menu.", icon=":material/move_up:")


def developer_only_page() -> None:
    ui.page_header("For developers")
    st.info("This page is part of the developer view. Choose a page in the menu.",
            icon=":material/lock:")


# Every page's address, so a saved link or a home-screen shortcut opens the app (signed out:
# the sign-in screen; a developer page for a user: a note) instead of "Page not found".
# Phase 10: five pages and Admin; the batch pages' old addresses say where they went.
PATHS = ["data", "model", "report", "ask", "activity", "admin", "new"]
OLD_PATHS = ["home", "data-quality", "eda", "replay", "trends", "users", "live-data",
             "live-model"]
DEVELOPER_PATHS = ["admin", "new"]
RUN_PAGES = {"report", "ask"}  # the pages that show one analysis (the agents' latest review)


def _placeholders(page, paths: list[str]) -> list:
    return [st.Page(page, title="Foresight", url_path=path) for path in paths]


# Public pages: Google's sign-in screen links to Privacy and Terms, and the access-request
# email links to Review (a signed link, Phase 8.6)
PRIVACY = st.Page(legal_page.privacy, title="Privacy", icon=":material/shield:",
                  url_path="privacy")
TERMS = st.Page(legal_page.terms, title="Terms", icon=":material/gavel:", url_path="terms")
REVIEW = st.Page(review_page, title="Access request", icon=":material/how_to_reg:",
                 url_path="review")
PUBLIC = [PRIVACY, TERMS, REVIEW]

SESSION = auth.session(settings)
if SESSION.status != "ok":  # sign in, ask for access or wait for approval
    SIGN_IN = st.Page(gate_page, title="Sign in", icon=":material/login:", default=True)
    legal_page.back_to(SIGN_IN, "Back to sign-in")  # Privacy and Terms have no menu here
    navigation = st.navigation([SIGN_IN, *PUBLIC, *_placeholders(gate_page, PATHS + OLD_PATHS)],
                               position="hidden")
    ui.brand()
    navigation.run()
    st.stop()

VIEWER = SESSION.viewer
ASK = st.Page(ask_page, title="Ask Foresight", icon=":material/forum:", url_path="ask")
ACTIVITY = st.Page(activity_page, title="My activity", icon=":material/history:",
                   url_path="activity")
FINDINGS = st.Page(report_page, title="Findings", icon=":material/description:",
                   url_path="report")
ADMIN = (st.Page(admin_page, title="Admin", icon=":material/tune:", url_path="admin")
         if VIEWER.developer else None)
ANALYSIS = (st.Page(analysis_page, title="New analysis", icon=":material/science:",
                    url_path="new") if VIEWER.developer else None)
MENU = [
    st.Page(line_page, title="Line", icon=":material/precision_manufacturing:", default=True),
    st.Page(live_data_page, title="Data", icon=":material/sensors:", url_path="data"),
    st.Page(live_model_page, title="Model", icon=":material/model_training:", url_path="model"),
    FINDINGS,
    ASK,
    *([ADMIN] if ADMIN else []),
]
# Streamlit draws its own page menu above everything else in the sidebar; it is hidden so that
# the brand comes first and the menu is drawn with page links (ui.sidebar_nav). My activity
# opens from the "Hi, name" menu.
legal_page.back_to(MENU[0], "Back to Foresight")
navigation = st.navigation(
    [*MENU, ACTIVITY, *PUBLIC, *([ANALYSIS] if ANALYSIS else []),
     *_placeholders(moved_page, OLD_PATHS),
     *([] if VIEWER.developer else _placeholders(developer_only_page, DEVELOPER_PATHS))],
    position="hidden")
st.set_page_config(page_title=f"{navigation.title} · Foresight")  # the browser tab (8.10)
ui.brand()
if VIEWER.developer:
    ui.environment_badge(settings)
ui.sidebar_nav(MENU, navigation)
SELECTED = _run_selector() if navigation.url_path in RUN_PAGES else None
if navigation.url_path in RUN_PAGES:
    ui.recent_questions(SELECTED, settings, ASK, VIEWER.email)
auth.top_bar(VIEWER, ACTIVITY, PRIVACY, TERMS)
with st.sidebar:
    auth.idle_watch(settings)
navigation.run()
