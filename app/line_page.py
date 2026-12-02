"""Phase 10: Line, the start page. The live line as a factory view: runs move through the six
steps to the final test, each colored by its failure risk; alarms and results as they happen,
and the line's statistics per hour (the viewer's clock time)."""

from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import charts, live_view, ui
from foresight.live.process import N_STEPS
from foresight.settings import Settings

TEST_X, DONE_X = N_STEPS + 1.35, N_STEPS + 2.55
STATION_W = 0.84
STEP_MINUTES, TEST_MINUTES = 2.0, 3.0  # the line's mean step time and its final test (LineConfig)

LEGEND = [("●", charts.GREEN, "normal"), ("●", charts.AMBER, "risk near the alarm limit"),
          ("◆", charts.RED, "alarmed: likely to fail"), ("●", charts.SLATE, "not scored yet"),
          ("✕", charts.RED, "failed the final test"), ("●", charts.GREEN, "passed"),
          ("◯", charts.AMBER, "ring: it had alarmed")]
HELP = ("**How to read this page.** A simulated production line: each run (a wafer lot) "
        "goes through 6 steps, then a final test that says pass or fail.\n\n"
        "- **The line now**: every run on the line, by its number, in the step it is in "
        "(left of a box: just arrived). Its color is its failure risk so far: green normal, "
        "amber close to the alarm limit, red diamond alarmed (likely to fail).\n"
        "- **Results**: the latest runs out of the final test: a red cross failed, a green "
        "dot passed; an amber ring means it had alarmed before.\n"
        "- **Failures caught**: failing runs that alarmed before their final test (the "
        "earlier, the more time to act).\n"
        "- **Live feed**: alarms, failures and model updates as they happen.\n"
        "- **Line statistics**: the counts per hour of your clock time.\n\n"
        "The model learns only from runs that have finished their final test; it never "
        "sees a run's result before that.")


def render(settings: Settings) -> None:
    live_view.style()
    ui.page_header("Line", help=HELP)
    url = live_view.address(settings)

    @st.fragment(run_every=live_view.REFRESH)
    def live() -> None:
        snap = live_view.snapshot(url, settings.environment)
        if live_view.unavailable(snap, ":material/precision_manufacturing:"):
            return
        session = snap["session"]
        st.html(live_view.status_line(session))
        away(url, session)
        summary = session.get("summary") or {}
        tiles(summary)
        main = [[("The line now", lambda: line_now(snap, summary), "Line")],
                [("Live feed", lambda: feed(snap), "Feed")]]
        latest = [("Latest finished runs", lambda: finished(snap), "Results"),
                  ("Line statistics", lambda: statistics(url, session), "Statistics")]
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
        ("Runs finished", f"{summary.get('finished', 0):,}",
         f"{summary.get('on_line', 0)} on the line now",
         "Runs through the final test since this session started; and the runs on the line "
         "now (in a step or in the final test)."),
        ("Failures caught", f"{m.get('caught', 0)} of {m.get('fails', 0)}",
         f"recall {live_view.pct(m.get('recall'))}",
         "Of the latest 200 finished runs: the failing runs that alarmed before their final "
         "test. The whole session is in Line statistics."),
        ("Alarms", live_view.pct(m.get("alarm_rate")),
         f"precision {live_view.pct(m.get('precision'))}",
         "Of the latest 200 finished runs: the share that alarmed, and how many of those "
         "really failed."),
        ("Model", f"v{version}" if version else "Control limits",
         f"next review in {summary.get('next_review_in', '–')} runs",
         "Version 0 uses control limits only (no results yet); then a new model is trained "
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


def number(key: str) -> str:
    """A run's short name on the chart: S0123 → 123."""
    return key.lstrip("SY").lstrip("0") or "0"


def _place(run: dict, now: float) -> tuple[float, float]:
    """The station a run is in and how far through it (0 to 1), by its line time."""
    testing = run["status"] == "testing"
    x = TEST_X if testing else min(int(run.get("step") or 0) + 1, N_STEPS)
    since = run.get("step_line")
    if since is None:
        return x, 0.5
    share = (now - float(since)) / (TEST_MINUTES if testing else STEP_MINUTES)
    return x, min(max(share, 0.04), 0.96)


def line_now(snap: dict, summary: dict) -> None:
    charts.show(factory(snap, summary), key="line-factory", height=250)
    live_view.legend(LEGEND)


def factory(snap: dict, summary: dict) -> go.Figure:
    """Six stations, the final test and the latest results. Each run is a marker with its
    number, placed by how far it is through its station (left: just arrived)."""
    thresholds = summary.get("thresholds") or {}
    now = float((snap.get("session") or {}).get("line_minutes") or 0)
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
    for step in range(1, N_STEPS + 1):  # the flow between the stations
        x0 = step + STATION_W / 2
        x1 = step + 1 - STATION_W / 2 if step < N_STEPS else TEST_X - 0.55
        fig.add_annotation(x=x1, y=0.5, ax=x0, ay=0.5, xref="x", yref="y", axref="x",
                           ayref="y", showarrow=True, arrowhead=2, arrowsize=1,
                           arrowwidth=1, arrowcolor="rgba(148,163,184,.35)", text="")

    groups: dict[float, list[tuple[dict, float]]] = {}
    for run in snap["on_line"]:
        x, share = _place(run, now)
        groups.setdefault(x, []).append((run, share))
    xs, ys, colors, symbols, labels, text = [], [], [], [], [], []
    for x, runs in groups.items():
        width = 1.1 if x == TEST_X else STATION_W
        runs.sort(key=lambda item: item[1])
        for i, (run, share) in enumerate(runs):
            xs.append(x - width / 2 + 0.06 + share * (width - 0.12))
            ys.append(0.12 + 0.76 * i / (len(runs) - 1) if len(runs) > 1 else 0.5)
            colors.append(_color(run, thresholds))
            symbols.append("diamond" if run.get("alarm_step") else "circle")
            labels.append(number(run["run_key"]))
            risk = run.get("risk")
            text.append(f"<b>{run['run_key']}</b><br>"
                        + ("in the final test" if run["status"] == "testing"
                           else f"in step {min(int(run['step'] or 0) + 1, N_STEPS)}, "
                                f"measured to step {run['step']}")
                        + f"<br>{share:.0%} through"
                        + ("" if risk is None else f"<br>risk {risk:.3f}")
                        + (f"<br>alarm at step {run['alarm_step']}" if run.get("alarm_step")
                           else ""))
    fig.add_trace(go.Scatter(x=xs, y=ys, mode="markers+text", hovertext=text, hoverinfo="text",
                             text=labels, textposition="top center",
                             textfont={"size": 10, "color": "#CBD5E1"},
                             marker={"size": 14, "color": colors, "symbol": symbols,
                                     "line": {"width": 1.5, "color": "rgba(255,255,255,.55)"}},
                             showlegend=False))
    # the latest results: a pass or a fail mark, ringed if it had alarmed
    done = snap["done"][:10]
    if done:
        ys = [0.06 + 0.86 * i / max(len(done) - 1, 1) for i in range(len(done))]
        fig.add_trace(go.Scatter(
            x=[DONE_X - 0.3] * len(done), y=ys, mode="markers+text", showlegend=False,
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
        return ICONS["data"], f"<b>{key}</b> data alarm at step {d.get('step')}: " \
                              f"{d.get('text', 'data check')}"
    names = {"pause": "Line paused", "resume": "Line resumed",
             "speed": f"Speed set to ×{d.get('value')}",
             "agents": "The agents' review was asked for"}
    return ICONS["control"], names.get(d.get("action"), f"Line {d.get('action', 'control')}")


def feed(snap: dict) -> None:
    shown = [e for e in snap["events"] if e["kind"] != "outcome"
             or (e.get("detail") or {}).get("fail") or (e.get("detail") or {}).get("alarm_step")]
    if not shown:
        st.caption("Nothing yet: alarms, failures and model reviews appear here.")
        return

    def when(event: dict) -> str:  # the viewer's clock time
        return live_view.local(event["at"]) if event.get("at") else ""

    rows = "".join(f'<div><span class="t">{when(e)}</span>'
                   f'<span class="i">{icon}</span><span>{text}</span></div>'
                   for e in shown[:7] for icon, text in [_event_text(e)])
    st.html(f'<div class="fs-feed">{rows}</div>')
    if not ui.phone():
        st.caption("Your clock time. Passing runs without an alarm are left out (they are "
                   "in Latest finished runs).")


def finished(snap: dict) -> None:
    done = list(reversed(snap["done"][:200]))  # oldest first
    if not done:
        st.caption("No run has finished its final test yet.")
        return
    risk_chart(done, "line-finished", charts.ROW_HEIGHT - 60)
    st.caption("Each run's highest risk while it was on the line, scored before its result was "
               "known. Ringed: it alarmed. Failing runs high up were caught early.")


def risk_chart(done: list[dict], key: str, height: int) -> None:
    """Finished runs in the order they finished, by the highest risk the live model gave them
    before their final test; failed runs as red crosses, alarmed runs ringed."""
    order = list(range(1, len(done) + 1))
    risk = [max((r.get("risks") or {}).values(), default=None) for r in done]
    fig = go.Figure()
    for fail, name, color in ((False, "passed", charts.GREEN), (True, "failed", charts.RED)):
        idx = [i for i, r in enumerate(done) if bool(r["fail"]) == fail]
        fig.add_trace(go.Scatter(
            x=[order[i] for i in idx], y=[risk[i] for i in idx], mode="markers", name=name,
            customdata=[done[i]["run_key"] for i in idx],
            marker={"color": color, "size": 7 if not fail else 10,
                    "symbol": "circle" if not fail else "x",
                    "line": {"width": [2 if done[i].get("alarm_step") else 0 for i in idx],
                             "color": charts.AMBER}},
            hovertemplate="%{customdata}<br>highest risk %{y:.3f}<extra>" + name + "</extra>"))
    fig.update_layout(xaxis={"title": f"{len(done)} finished runs, oldest to newest"},
                      yaxis={"title": "highest risk before the test"},
                      legend={"orientation": "h", "y": 1.12, "x": 0})
    charts.show(fig, key=key, height=height)


def stats_table(stats: dict, hours: int | None = 12) -> pd.DataFrame:
    """Per line hour, newest first, under a total row."""
    names = {"started": "Started", "finished": "Finished", "failed": "Failed",
             "caught": "Caught early", "missed": "Missed", "false_alarms": "False alarms",
             "data_alarm_runs": "Data alarms"}
    rows = [{"Hour": live_view.hour(r["hour"]),
             **{v: r[k] for k, v in names.items()},
             "Model": "limits" if not r.get("version") else f"v{r['version']}"}
            for r in reversed(stats["hours"])][:hours]
    total = stats["total"]
    rows.insert(0, {"Hour": "Whole session", **{v: total[k] for k, v in names.items()},
                    "Model": ""})
    return pd.DataFrame(rows)


def statistics(url: str, session: dict) -> None:
    stats = live_view.stats(url, session["session_id"])
    if not stats["hours"]:
        st.caption("No runs yet.")
        return
    ui.table(stats_table(stats), max_rows=7 if ui.phone() else 9)
    st.caption("Per hour of your clock time, newest first; a run counts in the hour it "
               "started (Started) or finished (the rest). Caught early: failed runs that "
               "alarmed before their final test. False alarms: passing runs that alarmed. Data "
               "alarms: runs with a data problem (see Data).")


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
