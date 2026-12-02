"""Phase 10: Data. What the line's data looks like as it arrives: the sensors most often
outside their usual range (the whole fleet at a glance), one sensor's stream, how unusual each
run is, the live Data Contract's data alarms, and the raw data (one run step by step, and the
numbers as stored).

The page keeps one snapshot of the line while you look (picking a sensor or a run doesn't
re-read it, so the charts don't change under you); Refresh or another step reads it again."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import charts, live_view, ui
from foresight.live.process import N_STEPS, step_of, step_sensors
from foresight.settings import Settings

FENCE = 1.5       # the usual range: the boxplot rule, quartiles ± 1.5 × IQR
LATEST = 200      # runs per step the page reads
TOP = 8           # sensors in the fleet view
UNUSUAL_RUNS = 60
RAW_RUNS = 40     # runs in the raw numbers table
ALARMS_HEIGHT = 230  # the data alarms chart and table, side by side at the same height
ALL = 0           # the step control's "All steps"
STATE_COLORS = {"on the line": charts.CYAN, "passed": charts.GREEN, "failed": charts.RED}
VIEW = "data-view"               # the page's snapshot of the line
PENDING = "data-sensor-pending"  # a sensor clicked in the fleet chart, for the next run
HELP = ("**How to read this page.** Each run is measured step by step; these are its sensor "
        "readings as they arrive.\n\n"
        "- **Usual range**: where a sensor's readings normally fall (the boxplot rule on the "
        "latest runs).\n"
        "- **Sensors most often outside**: the sensors to look at first, split by runs that "
        "later passed or failed. A long red bar: a sensor that goes wrong in failing runs. "
        "Click a bar to see that sensor's stream.\n"
        "- **Sensor stream**: one sensor's readings, run after run.\n"
        "- **Data alarms**: data problems (missing or impossible readings), not failure "
        "predictions.\n"
        "- **Raw data** (below): one run as the line saw it, and the numbers as stored.\n\n"
        "The page keeps one snapshot while you look; Refresh reads the latest runs.")


def render(settings: Settings) -> None:
    live_view.style()
    ui.page_header("Data", help=HELP)
    url = live_view.address(settings)
    status = st.empty()
    phone = ui.phone()
    left, right, refresh = st.columns([3, 2, 1], vertical_alignment="bottom") if not phone \
        else (*st.columns(2, vertical_alignment="bottom"), None)
    options = [ALL, *range(1, N_STEPS + 1)]

    def name(s: int) -> str:
        return "All steps" if s == ALL else f"Step {s}"

    if phone:  # seven buttons don't fit a phone's width: a list instead
        step = left.selectbox("Step", options, format_func=name, key="data-step-list")
    else:
        step = left.segmented_control("Step", options, default=ALL, format_func=name,
                                      key="data-step")
        step = ALL if step is None else step
    again = refresh is not None and refresh.button(
        "Refresh", icon=":material/refresh:", width="stretch", key="data-refresh",
        help="Read the latest runs. The page keeps one snapshot of the line while you look, "
             "so the charts don't change under you.")
    view = _view(url, settings.environment, step, again)
    snap = view["snap"]
    with status.container():
        if live_view.unavailable(snap, ":material/sensors:"):
            return
        line = live_view.status_line(snap["session"])
        if not phone:
            line = line.replace("</div>", f'<span>data as of {live_view.local(view["at"])}'
                                          "</span></div>", 1)
        st.html(line)
    sid = snap["session"]["session_id"]
    steps = list(range(1, N_STEPS + 1)) if step == ALL else [step]
    frame = _frame([r for s in steps for r in view["rows"][s]])
    outcomes = {r["run_key"]: bool(r["fail"]) for r in snap["done"]}
    stats = view["stats"]
    table = outliers(frame, outcomes)
    if table.empty:
        tiles(stats, frame, step)
        st.info("No measurements here yet.", icon=":material/hourglass_top:")
        return
    key = f"data-sensor-{step}"
    if (pending := st.session_state.pop(PENDING, None)) in table.index:
        st.session_state[key] = pending  # clicked in the fleet chart
    sensor = right.selectbox(
        "Sensor (most often outside its usual range first)", list(table.index),
        format_func=lambda s: f"{s} · step {step_of(s)} · {table.at[s, 'all']:.0%} outside",
        key=key)
    tiles(stats, frame, step)
    main = [[("Sensors most often outside their usual range",
              lambda: fleet(table, sensor, step), "Outliers")],
            [(f"Sensor stream: {sensor}", lambda: stream(frame, sensor, outcomes), "Stream")]]
    unusual_card = ("How unusual each run is", lambda: unusual(frame, outcomes, snap), "Runs")
    alarms_card = ("Data alarms", lambda: health(url, sid, stats), "Alarms")
    raw_cards = [("One run, step by step", lambda: one_run(view, url, sid), "One run"),
                 ("The raw numbers", lambda: raw_numbers(frame, snap), "Numbers")]
    if phone:  # one card with tabs
        ui.cards([*main, [unusual_card], [alarms_card], raw_cards], key="data-live")
        return
    ui.cards(main, key="data-live", widths=[2, 3])
    ui.section_label("Extended data")
    ui.cards([[unusual_card]], key="data-unusual")
    ui.cards([[alarms_card]], key="data-health")
    ui.label("Raw data")
    ui.cards([raw_cards], key="data-raw")


def _view(url: str, environment: str, step: int, again: bool) -> dict:
    """The page's snapshot of the line: kept while the viewer looks (a sensor or run choice
    doesn't re-read it); read again on Refresh or another step."""
    held = st.session_state.get(VIEW)
    if held and not again and held["step"] == step:
        return held
    snap = live_view.snapshot(url, environment)
    if snap.get("error") or snap["session"] is None:
        return {"snap": snap, "at": datetime.now(UTC)}
    sid = snap["session"]["session_id"]
    held = {"snap": snap, "step": step, "at": datetime.now(UTC),
            "rows": {s: live_view.measurements(url, sid, s, LATEST)
                     for s in range(1, N_STEPS + 1)},
            "stats": live_view.stats(url, sid)}
    st.session_state[VIEW] = held
    return held


def _frame(rows: list[dict]) -> pd.DataFrame:
    """The measurements, oldest run first: one row per run, one column per sensor."""
    if not rows:
        return pd.DataFrame()
    merged: dict[str, dict] = defaultdict(dict)
    first: dict[str, str] = {}
    for r in rows:
        merged[r["run_key"]].update(r["sensor_values"] or {})
        when = str(r.get("measured_at") or "")
        first[r["run_key"]] = min(first.get(r["run_key"], when), when)
    keys = sorted(merged, key=lambda k: (first[k], k))
    frame = pd.DataFrame([merged[k] for k in keys], index=pd.Index(keys, name="run_key"))
    return frame.apply(pd.to_numeric, errors="coerce")


def bands(frame: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Each sensor's usual range by the boxplot rule: from the lower quartile minus 1.5 IQR
    to the upper quartile plus 1.5 IQR (a sensor that works at two levels keeps both inside).
    A sensor whose middle half is one value uses its SD instead; a constant one has none."""
    q1, q3 = frame.quantile(0.25), frame.quantile(0.75)
    iqr = (q3 - q1).where(q3 > q1, frame.std() / 2)
    iqr = iqr.where(iqr > 0)
    return q1 - FENCE * iqr, q3 + FENCE * iqr


def outside(frame: pd.DataFrame) -> pd.DataFrame:
    """True where a value is outside its sensor's usual range (missing values are not)."""
    low, high = bands(frame)
    return (frame < low) | (frame > high)


def outliers(frame: pd.DataFrame, outcomes: dict) -> pd.DataFrame:
    """Per sensor measured on most runs: the share of runs outside the usual range, overall
    and among the runs that later failed or passed; most often outside first."""
    if frame.empty:
        return pd.DataFrame()
    usable = [c for c in frame if frame[c].notna().mean() > 0.5]
    high = bands(frame[usable])[1]
    usable = [c for c in usable if pd.notna(high[c])]  # constant sensors have no range
    if not usable:
        return pd.DataFrame()
    out = outside(frame[usable])
    seen = frame[usable].notna()
    fail = frame.index.map(lambda k: outcomes.get(k) is True)
    passed = frame.index.map(lambda k: outcomes.get(k) is False)

    def share(mask) -> pd.Series:
        return out[mask].sum() / seen[mask].sum().replace(0, np.nan)

    table = pd.DataFrame({"all": out.sum() / seen.sum(), "failed": share(np.asarray(fail)),
                          "passed": share(np.asarray(passed))})
    return table.sort_values("all", ascending=False, kind="stable")


def tiles(stats: dict, frame: pd.DataFrame, step: int) -> None:
    total = stats["total"]
    missing = float(frame.isna().to_numpy().mean()) if not frame.empty else None
    sensors = sum(len(s) for s in step_sensors()) if step == ALL else len(step_sensors()[step - 1])
    where = "at every step" if step == ALL else f"at step {step}"
    items = [
        ("Runs measured", f"{total['measured']:,}", "this session",
         "Runs that have started on the line in this session."),
        ("Sensors", str(sensors), where, "SECOM's sensors in file order, split into 6 "
         "simulated steps of about 98 each."),
        ("Missing values", live_view.pct(missing, 1), f"latest {LATEST} runs {where}",
         "Readings with no value, of the latest runs' measurements."),
        ("Runs with a data alarm", f"{total['data_alarm_runs_all']:,}",
         f"of {total['measured']:,} this session",
         "Runs with at least one data alarm at any step (see Data alarms below)."),
    ]
    ui.kpis(items[2:] if ui.phone() else items)


def _label(sensor: str) -> str:
    return f"{sensor} · step {step_of(sensor)}"


def fleet(table: pd.DataFrame, sensor: str, step: int) -> None:
    """The top sensors, and the one picked (marked; added at the bottom if it isn't among
    them). A click on a bar picks that sensor."""
    shown = table.head(TOP)
    if sensor not in shown.index:
        shown = pd.concat([shown, table.loc[[sensor]]])
    names = [_label(s) for s in shown.index][::-1]
    fig = go.Figure()
    for column, label, color in (("passed", "passed runs", charts.GREEN),
                                 ("failed", "failed runs", charts.RED)):
        fig.add_trace(go.Bar(y=names, x=shown[column][::-1], orientation="h", name=label,
                             marker_color=color, showlegend=False,
                             hovertemplate="%{y}: outside on %{x:.0%} of the " + label
                             + f" (of the latest {LATEST})<extra>click: its stream</extra>"))
    where = names.index(_label(sensor))
    fig.add_shape(type="rect", xref="paper", x0=0, x1=1, yref="y", y0=where - 0.5,
                  y1=where + 0.5, fillcolor="rgba(34,211,238,.10)",
                  line={"color": "rgba(34,211,238,.6)", "width": 1}, layer="below")
    fig.update_layout(barmode="group", bargap=0.2, bargroupgap=0.05,
                      xaxis={"tickformat": ".0%", "title": None},
                      yaxis={"tickfont": {"size": 10}, "dtick": 1, "automargin": True},
                      margin={"t": 6, "b": 24}, clickmode="event+select", dragmode=False)
    event = charts.show(fig, key=f"data-fleet-{step}", height=charts.ROW_HEIGHT - 95,
                        select=True)
    points = ((event or {}).get("selection") or {}).get("points") or []
    if points:
        clicked = str(points[0].get("y", "")).split(" · ")[0]
        if clicked in table.index and clicked != sensor and \
                clicked != st.session_state.get("data-fleet-clicked"):
            st.session_state["data-fleet-clicked"] = clicked
            st.session_state[PENDING] = clicked
            st.rerun()
    live_view.legend([("■", charts.GREEN, "passed runs"), ("■", charts.RED, "failed runs"),
                      ("▭", charts.CYAN, "shown on the right")])


def stream(frame: pd.DataFrame, sensor: str, outcomes: dict) -> None:
    values = frame[sensor]
    low, high = (float(b[sensor]) for b in bands(frame[[sensor]]))
    median = float(values.median())
    x = list(range(1, len(values) + 1))
    seen = values.dropna()
    # a few wild readings would squash the band: the view spans the band and most readings
    lo = min(low, float(seen.quantile(0.01))) if len(seen) else low
    hi = max(high, float(seen.quantile(0.99))) if len(seen) else high
    pad = 0.08 * (hi - lo or 1)
    off = int(((seen < lo - pad) | (seen > hi + pad)).sum())
    fig = go.Figure()
    fig.add_hrect(y0=low, y1=high,
                  fillcolor="rgba(34,211,238,.06)", line_width=0)
    for y, dash in ((median, "dot"), (low, "dash"), (high, "dash")):
        fig.add_hline(y=y, line={"color": "rgba(34,211,238,.45)", "dash": dash, "width": 1})
    fig.add_trace(go.Scatter(x=x, y=values, mode="lines", line={"color": "rgba(148,163,184,.35)",
                                                                "width": 1},
                             hoverinfo="skip", showlegend=False))
    state = ["failed" if outcomes.get(k) else "passed" if k in outcomes else "on the line"
             for k in values.index]
    for name, color in STATE_COLORS.items():
        idx = [i for i, s in enumerate(state) if s == name]
        fig.add_trace(go.Scatter(
            x=[x[i] for i in idx], y=[values.iloc[i] for i in idx], mode="markers", name=name,
            marker={"color": color, "size": 10 if name == "failed" else 6,
                    "symbol": "x" if name == "failed" else "circle"},
            customdata=[values.index[i] for i in idx], showlegend=False,
            hovertemplate="%{customdata}<br>%{y:.4g}<extra>" + name + "</extra>"))
    fig.update_layout(xaxis={"title": {"text": "runs, oldest → newest", "standoff": 2},
                             "title_font": {"size": 11}}, yaxis={"title": sensor,
                                                    "range": [lo - pad, hi + pad]},
                      margin={"t": 6, "b": 24})
    charts.show(fig, key="data-stream", height=charts.ROW_HEIGHT - 95)
    items = [("●", charts.CYAN, "on the line"), ("●", charts.GREEN, "passed"),
             ("✕", charts.RED, "failed the final test")]
    if not ui.phone():  # a phone: the colors only, so the page fits
        items.append(("▬", charts.CYAN, "usual range (boxplot rule)"))
        if off:
            items.append(("", "", f"{off} off the chart"))
    live_view.legend(items)


def unusual(frame: pd.DataFrame, outcomes: dict, snap: dict) -> None:
    usable = [c for c in frame if frame[c].notna().mean() > 0.5]
    if not usable:
        st.caption("No measurements yet.")
        return
    counts = outside(frame[usable]).sum(axis=1).tail(UNUSUAL_RUNS)
    flagged = {r["run_key"] for r in snap["done"] + snap["on_line"] if r.get("data_flags")}
    state = ["failed" if outcomes.get(k) else "passed" if k in outcomes else "on the line"
             for k in counts.index]
    fig = go.Figure(go.Bar(
        x=list(counts.index), y=counts.to_numpy(), marker_color=[STATE_COLORS[s] for s in state],
        marker_line={"color": [charts.AMBER if k in flagged else "rgba(0,0,0,0)"
                               for k in counts.index], "width": 2},
        customdata=[f"{s}{' · data alarm' if k in flagged else ''}"
                    for k, s in zip(counts.index, state, strict=True)],
        hovertemplate="%{x}: %{y} sensors outside<br>%{customdata}<extra></extra>"))
    fig.update_layout(xaxis={"showticklabels": False, "title": f"the latest {len(counts)} runs, "
                             "oldest to newest"},
                      yaxis={"title": "sensors outside their range"})
    charts.show(fig, key="data-unusual", height=220)
    live_view.legend([("■", charts.CYAN, "on the line"), ("■", charts.GREEN, "passed"),
                      ("■", charts.RED, "failed"), ("□", charts.AMBER, "outline: data alarm")])
    st.caption("How many of a run's sensors were outside their usual range. A run far above "
               "the rest is unusual as a whole; that alone doesn't make it a failing run.")


def health(url: str, session_id: int, stats: dict) -> None:
    from foresight.live import store

    events = store.events(url, session_id, limit=20000, kinds=("data",))
    total = stats["total"]
    st.caption(f"**{total['data_alarm_runs_all']}** of {total['measured']:,} runs had a data "
               "alarm: at a step, over 30% of the usually reported sensors were missing, or 3 "
               "or more sensors were far outside anything seen before. A data alarm flags a data "
               "problem; it doesn't stop the run and isn't a failure prediction.")
    if not events:
        return
    runs: dict[int, set] = defaultdict(set)
    for e in events:
        runs[(e["detail"] or {}).get("step")].add(e["run_key"])
    left, right = st.columns([2, 3])
    with left:
        steps = list(range(1, N_STEPS + 1))
        fig = go.Figure(go.Bar(x=[f"Step {s}" for s in steps], y=[len(runs[s]) for s in steps],
                               marker_color=charts.AMBER, text=[len(runs[s]) for s in steps],
                               textposition="outside",
                               hovertemplate="%{x}: %{y} runs<extra></extra>"))
        fig.update_layout(yaxis={"title": "runs"}, margin={"t": 14})
        charts.show(fig, key="data-alarms", height=ALARMS_HEIGHT)
    with right:
        latest = pd.DataFrame([{"Time": live_view.local(e.get("at")),
                                "Run": e["run_key"], "Step": (e["detail"] or {}).get("step"),
                                "Finding": (e["detail"] or {}).get("text")} for e in events[:50]])
        st.dataframe(latest, hide_index=True, height=ALARMS_HEIGHT, width="stretch")


# --- the raw data ------------------------------------------------------------------------------

def _state(run: dict) -> str:
    if run.get("status") != "done":
        return ("in the final test" if run.get("status") == "testing"
                else f"on the line, measured to step {run.get('step') or 0}")
    return "FAILED" if run.get("fail") else "passed"


def one_run(view: dict, url: str, session_id: int) -> None:
    """A run as the line saw it: each step's time, sensors and risk, then the final test. Every
    risk was scored before the result existed."""
    from foresight.live import store

    snap = view["snap"]
    runs = [*reversed(snap["on_line"]), *snap["done"][:150]]
    if not runs:
        st.caption("No runs yet.")
        return
    by_key = {r["run_key"]: r for r in runs}
    newest_done = len(snap["on_line"]) if snap["done"] else 0
    key = st.selectbox("Run", list(by_key), index=newest_done, key="data-run",
                       format_func=lambda k: f"{k} · {_state(by_key[k])}")
    run = by_key[key]
    steps = {int(m["step"]): m for m in store.run_measurements(url, session_id, key)}
    risks = run.get("risks") or {}
    flags = defaultdict(list)
    for f in run.get("data_flags") or []:
        flags[f.get("step")].append(f.get("text", "data check"))
    blocks = step_sensors()
    rows = []
    for s in range(1, N_STEPS + 1):
        m = steps.get(s)
        values = (m or {}).get("sensor_values") or {}
        risk = risks.get(str(s), risks.get(s))
        rows.append({
            "Step": f"Step {s}",
            "Time": live_view.local(m["measured_at"]) if m else "not yet",
            "Sensors with a value": f"{sum(v is not None for v in values.values())} of "
                                    f"{len(blocks[s - 1])}" if m else "",
            "Risk after it": ("no model yet" if risk is None else f"{float(risk):.3f}")
            if m else "",
            "Alarm": "⚠ alarm" if run.get("alarm_step") == s else "",
            "Data alarm": "; ".join(flags.get(s, [])),
            "Result": ""})
    done = run.get("status") == "done"
    rows.append({"Step": "Final test",
                 "Time": live_view.local(run.get("updated_at")) if done else "not yet",
                 "Sensors with a value": "", "Risk after it": "", "Alarm": "",
                 "Data alarm": "", "Result": _state(run) if done else "not known yet"})
    left, right = st.columns([3, 2])
    with left:
        ui.table(pd.DataFrame(rows), max_rows=N_STEPS + 1)
        st.caption("Each step's risk is scored from the sensors measured so far, before the "
                   "run reaches its final test. The result is only written when the test ends "
                   "(compare the times), and only then does the model learn from the run.")
    with right:
        values = [{"Sensor": n, "Step": s, "Value": v}
                  for s, m in sorted(steps.items())
                  for n, v in (m.get("sensor_values") or {}).items()]
        st.dataframe(pd.DataFrame(values or [{"Sensor": "", "Step": None, "Value": None}]),
                     hide_index=True, height=ALARMS_HEIGHT + 40, width="stretch",
                     column_config={"Value": st.column_config.NumberColumn(format="%.4g")})
        st.caption("Its readings as stored. SECOM's sensors are anonymized (f_000 to f_589) "
                   "and have no published units; empty: no reading.")


def raw_numbers(frame: pd.DataFrame, snap: dict) -> None:
    """The latest runs' readings as stored, one row per run, with their result once known."""
    by_key = {r["run_key"]: r for r in [*snap["on_line"], *snap["done"]]}
    latest = frame.tail(RAW_RUNS).iloc[::-1]
    shown = pd.DataFrame({
        "Run": list(latest.index),
        "Started": [live_view.local((by_key.get(k) or {}).get("started_at")) for k in
                    latest.index],
        "Result": [_state(by_key[k]) if k in by_key else "" for k in latest.index]})
    shown = pd.concat([shown, latest.reset_index(drop=True)], axis=1)
    st.dataframe(shown, hide_index=True, height=ALARMS_HEIGHT + 40, width="stretch")
    st.caption(f"The latest {len(latest)} runs, newest first, with the sensors of the step "
               "chosen above (scroll sideways). A run's result appears only after its final "
               "test; until then it is \"on the line\" and the models can't see it.")
