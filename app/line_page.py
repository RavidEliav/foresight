"""Phase 10: Line, the start page. The live line as a factory view: runs move through the six
steps to the final test, each colored by its failure risk; alarms and results as they happen."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import plotly.graph_objects as go
import streamlit as st

from app import charts, live_view, ui
from foresight.live.process import N_STEPS
from foresight.settings import Settings

TEST_X, DONE_X = N_STEPS + 1.35, N_STEPS + 2.55
STATION_W = 0.84


def render(settings: Settings, admin=None) -> None:
    live_view.style()
    ui.page_header("Line")
    status, action = st.columns([5, 1], vertical_alignment="center")
    if admin is not None and ui.developer():  # the CrewAI analysis on demand, in Admin
        with action:
            if st.button("Run an analysis", key="home-new", icon=":material/play_arrow:",
                         width="stretch"):
                st.session_state["admin_tab"] = "Run an analysis"
                st.switch_page(admin)
    url = live_view.address(settings)

    @st.fragment(run_every=live_view.REFRESH)
    def live() -> None:
        snap = live_view.snapshot(url, settings.environment)
        if live_view.unavailable(snap, ":material/precision_manufacturing:"):
            return
        session = snap["session"]
        status.html(live_view.status_line(session))
        away(url, session)
        summary = session.get("summary") or {}
        tiles(summary)
        main = [[("The line now", lambda: charts.show(factory(snap, summary),
                                                      key="line-factory", height=260), "Line")],
                [("Live feed", lambda: feed(snap), "Feed")]]
        latest = [("Latest finished runs", lambda: finished(snap), "Results")]
        if ui.phone():  # one card with tabs, so the page fits a phone's screen
            ui.cards([*main, latest], key="line-main")
            return
        ui.cards(main, key="line-main", widths=[3, 2])
        ui.section_label("Extended data")
        ui.cards([latest], key="line-bottom")

    live()


def tiles(summary: dict) -> None:
    m = summary.get("metrics") or {}
    version = summary.get("version", 0)
    items = [
        ("On the line", str(summary.get("on_line", 0)),
         f"{summary.get('testing', 0)} in final test", "Runs started and not yet tested."),
        ("Failures caught", f"{m.get('caught', 0)} of {m.get('fails', 0)}",
         f"recall {live_view.pct(m.get('recall'))}",
         "Failing runs that alarmed before their final test, of the latest finished runs."),
        ("Alarms", live_view.pct(m.get("alarm_rate")),
         f"precision {live_view.pct(m.get('precision'))}",
         "Share of the latest finished runs that alarmed, and how many of those failed."),
        ("Model", f"v{version}" if version else "Control limits",
         f"next review in {summary.get('next_review_in', '–')} runs",
         "Version 0 uses control limits only (no labels yet); then a new model is trained "
         "and compared every 50 finished runs."),
    ]
    ui.kpis(items[:2] if ui.phone() else items)


def _color(run: dict, thresholds: dict) -> str:
    if run.get("alarm_step"):
        return charts.RED
    risk, step = run.get("risk"), run.get("step")
    limit = thresholds.get(str(step)) or thresholds.get(step)
    if risk is None or not limit:
        return charts.SLATE
    return charts.AMBER if risk >= 0.6 * limit else charts.GREEN


def factory(snap: dict, summary: dict) -> go.Figure:
    """Six stations, the final test and the latest results; a marker per run."""
    thresholds = summary.get("thresholds") or {}
    fig = go.Figure()
    for step in range(1, N_STEPS + 1):
        fig.add_shape(type="rect", x0=step - STATION_W / 2, x1=step + STATION_W / 2, y0=0, y1=1,
                      line={"color": "rgba(34,211,238,.35)", "width": 1},
                      fillcolor="rgba(34,211,238,.04)", layer="below")
        fig.add_annotation(x=step, y=1.07, text=f"Step {step}", showarrow=False,
                           font={"size": 13, "color": "#7DD3FC"})
    for x, name, color in ((TEST_X, "Final test", "rgba(167,139,250,"),
                           (DONE_X, "Results", "rgba(148,163,184,")):
        fig.add_shape(type="rect", x0=x - 0.55, x1=x + 0.55, y0=0, y1=1,
                      line={"color": color + ".45)", "width": 1}, fillcolor=color + ".05)",
                      layer="below")
        fig.add_annotation(x=x, y=1.07, text=name, showarrow=False,
                           font={"size": 13, "color": color + "1)"})
    for step in range(1, N_STEPS + 2):  # the flow between the stations
        x0 = step + STATION_W / 2 if step <= N_STEPS else None
        if x0 is not None:
            x1 = step + 1 - STATION_W / 2 if step < N_STEPS else TEST_X - 0.55
            fig.add_annotation(x=x1, y=0.5, ax=x0, ay=0.5, xref="x", yref="y", axref="x",
                               ayref="y", showarrow=True, arrowhead=2, arrowsize=1,
                               arrowwidth=1, arrowcolor="rgba(148,163,184,.35)", text="")

    rng = np.random.default_rng(7)
    groups: dict[float, list[dict]] = {}
    for run in snap["on_line"]:
        x = TEST_X if run["status"] == "testing" else min(run["step"] + 1, N_STEPS)
        groups.setdefault(x, []).append(run)
    xs, ys, colors, symbols, text = [], [], [], [], []
    for x, runs in groups.items():
        width = 0.55 if x in (TEST_X,) else STATION_W * 0.7
        for i, run in enumerate(runs):
            xs.append(x + rng.uniform(-width / 2, width / 2))
            ys.append((i + 0.6) / (len(runs) + 0.2) * 0.9 + 0.02)
            colors.append(_color(run, thresholds))
            symbols.append("diamond" if run.get("alarm_step") else "circle")
            risk = run.get("risk")
            text.append(f"<b>{run['run_key']}</b><br>"
                        + ("in final test" if run["status"] == "testing"
                           else f"measured to step {run['step']}")
                        + ("" if risk is None else f"<br>risk {risk:.3f}")
                        + (f"<br>alarm at step {run['alarm_step']}" if run.get("alarm_step")
                           else ""))
    fig.add_trace(go.Scatter(x=xs, y=ys, mode="markers", hovertext=text, hoverinfo="text",
                             marker={"size": 15, "color": colors, "symbol": symbols,
                                     "line": {"width": 1.5, "color": "rgba(255,255,255,.55)"}},
                             showlegend=False))
    # the latest results: a pass or a fail mark, alarmed ones outlined
    done = snap["done"][:12]
    if done:
        ys = [0.08 + 0.84 * i / max(len(done) - 1, 1) for i in range(len(done))]
        fig.add_trace(go.Scatter(
            x=[DONE_X] * len(done), y=ys, mode="markers+text", showlegend=False,
            text=[r["run_key"] for r in done], textposition="middle right",
            textfont={"size": 10, "color": "#94A3B8"}, hoverinfo="text",
            hovertext=[f"<b>{r['run_key']}</b><br>{'FAIL' if r['fail'] else 'pass'}"
                       + (f"<br>alarmed at step {r['alarm_step']}" if r.get("alarm_step")
                          else "") for r in done],
            marker={"size": 11, "symbol": ["x" if r["fail"] else "circle" for r in done],
                    "color": [charts.RED if r["fail"] else charts.GREEN for r in done],
                    "line": {"width": [2.5 if r.get("alarm_step") else 0 for r in done],
                             "color": charts.AMBER}}))
    fig.update_layout(xaxis={"visible": False, "range": [0.4, DONE_X + 0.9]},
                      yaxis={"visible": False, "range": [-0.05, 1.15]},
                      margin={"l": 6, "r": 6, "t": 16, "b": 6}, hovermode="closest")
    return fig


ICONS = {"alarm": "⚠️", "outcome_fail": "❌", "outcome_pass": "✅", "review": "🧠",
         "data": "🧪", "control": "🎛️"}


def _event_text(event: dict) -> tuple[str, str]:
    d, key = event.get("detail") or {}, event.get("run_key") or ""
    kind = event["kind"]
    if kind == "alarm":
        return ICONS["alarm"], f"<b>{key}</b> alarmed at step {d.get('step')} " \
                               f"(risk {d.get('risk', 0):.2f})"
    if kind == "outcome":
        caught = d.get("alarm_step")
        if d.get("fail"):
            note = f"caught at step {caught}" if caught else "missed"
            return ICONS["outcome_fail"], f"<b>{key}</b> failed the final test, {note}"
        return ICONS["outcome_pass"], f"<b>{key}</b> passed" + (" (false alarm)" if caught
                                                               else "")
    if kind == "review":
        if d.get("promoted"):
            return ICONS["review"], f"Model v{d.get('version')} promoted"
        return ICONS["review"], f"Review {d.get('review')}: v{d.get('version')} kept"
    if kind == "data":
        return ICONS["data"], f"<b>{key}</b> step {d.get('step')}: {d.get('text', 'data check')}"
    return ICONS["control"], f"Line {d.get('action', 'control')}"


def feed(snap: dict) -> None:
    now = snap.get("read_at") or datetime.now(UTC)
    shown = [e for e in snap["events"] if e["kind"] != "outcome"
             or (e.get("detail") or {}).get("fail") or (e.get("detail") or {}).get("alarm_step")]
    if not shown:
        st.caption("Nothing yet: alarms, failures and model reviews appear here.")
        return
    rows = "".join(f'<div><span class="t">{live_view.ago(e["at"], now)}</span>'
                   f'<span class="i">{icon}</span><span>{text}</span></div>'
                   for e in shown[:7] for icon, text in [_event_text(e)])
    st.html(f'<div class="fs-feed">{rows}</div>')


def finished(snap: dict) -> None:
    done = snap["done"][:200]
    if not done:
        st.caption("No run has finished its final test yet.")
        return
    keys = [r["run_key"] for r in reversed(done)]
    risk = [max((r.get("risks") or {}).values(), default=None) for r in reversed(done)]
    fig = go.Figure()
    for fail, name, color in ((False, "passed", charts.GREEN), (True, "failed", charts.RED)):
        idx = [i for i, r in enumerate(reversed(done)) if bool(r["fail"]) == fail]
        fig.add_trace(go.Scatter(
            x=[keys[i] for i in idx], y=[risk[i] for i in idx], mode="markers", name=name,
            marker={"color": color, "size": 7 if not fail else 10,
                    "symbol": "circle" if not fail else "x"},
            hovertemplate="%{x}<br>highest risk %{y:.3f}<extra>" + name + "</extra>"))
    fig.update_layout(xaxis={"showticklabels": False, "title": "finished runs, oldest to newest"},
                      yaxis={"title": "highest risk"})
    charts.show(fig, key="line-finished", height=charts.ROW_HEIGHT - 40)


def away(url: str, session: dict) -> None:
    """What happened since this viewer last looked (if that is more than 10 minutes ago)."""
    from foresight.live import store

    now = datetime.now(UTC)
    seen = st.session_state.get("live_seen_at")
    st.session_state["live_seen_at"] = now
    if seen is None or (now - seen).total_seconds() < 600:
        return
    events = store.events(url, session["session_id"], limit=5000, since=seen.isoformat())
    outcomes = [e for e in events if e["kind"] == "outcome"]
    fails = [e for e in outcomes if (e.get("detail") or {}).get("fail")]
    caught = [e for e in fails if (e.get("detail") or {}).get("alarm_step")]
    promoted = [e for e in events if e["kind"] == "review" and (e.get("detail") or {})
                .get("promoted")]
    st.html(f'<div class="fs-away">Since you were here ({live_view.ago(seen, now)} ago): '
            f'<b>{len(outcomes)}</b> runs finished, <b>{len(fails)}</b> failed, '
            f'<b>{len(caught)}</b> of them caught early, '
            f'<b>{sum(e["kind"] == "alarm" for e in events)}</b> alarms, '
            f'<b>{len(promoted)}</b> new model versions.</div>')
