"""Phase 10: Data. What the line's data looks like as it arrives: a sensor's stream with its
control limits, the latest runs at one step as a heatmap, and the live Data Contract's
findings."""

from __future__ import annotations

from collections import Counter

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import charts, live_view, ui
from foresight.live.process import N_STEPS, step_sensors
from foresight.settings import Settings

Z_LIMIT = 3.0
HEAT_RUNS = 30


def render(settings: Settings) -> None:
    live_view.style()
    ui.page_header("Data")
    url = live_view.address(settings)
    snap = live_view.snapshot(url, settings.environment)
    if live_view.unavailable(snap, ":material/sensors:"):
        return
    session = snap["session"]
    st.html(live_view.status_line(session))
    sid = session["session_id"]
    left, right = st.columns([3, 2], vertical_alignment="bottom")
    steps = list(range(1, N_STEPS + 1))
    if ui.phone():  # six buttons don't fit a phone's width: a list instead
        step = left.selectbox("Step", steps, format_func=lambda s: f"Step {s}",
                              key="data-step-list")
    else:
        step = left.segmented_control("Step", steps, default=1,
                                      format_func=lambda s: f"Step {s}", key="data-step") or 1
    rows = live_view.measurements(url, sid, step, 200)
    frame = _frame(rows)
    usable = [c for c in step_sensors()[step - 1] if c in frame and frame[c].notna().mean() > 0.5
              and frame[c].std() > 0]
    if not usable:
        st.info("No measurements at this step yet.", icon=":material/hourglass_top:")
        return
    sensor = right.selectbox("Sensor", usable, key=f"data-sensor-{step}")
    outcomes = {r["run_key"]: r["fail"] for r in snap["done"]}
    tiles(snap, rows, step)
    main = [[("Sensor stream", lambda: stream(frame, sensor, outcomes), "Stream")],
            [(f"Step {step}: the latest {HEAT_RUNS} runs", lambda: heatmap(frame, usable),
              "Heatmap")]]
    if ui.phone():  # one card with tabs: the data alarms are its third tab
        ui.cards([*main, [("Data alarms", lambda: health(url, sid), "Alarms")]], key="data-live")
        return
    ui.cards(main, key="data-live", widths=[3, 2])
    ui.section_label("Extended data")
    ui.cards([[("Data alarms", lambda: health(url, sid))]], key="data-health")


def _frame(rows: list[dict]) -> pd.DataFrame:
    """The step's measurements, oldest first: one row per run, one column per sensor."""
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame([{"run_key": r["run_key"], **(r["sensor_values"] or {})}
                          for r in reversed(rows)])
    return frame.set_index("run_key").apply(pd.to_numeric, errors="coerce")


def tiles(snap: dict, rows: list[dict], step: int) -> None:
    values = [v for r in rows for v in (r["sensor_values"] or {}).values()]
    missing = sum(v is None for v in values) / len(values) if values else None
    recent = [e for e in snap["events"] if e["kind"] == "data"]
    flagged = sum(1 for r in snap["done"][:200] if r.get("data_flags"))
    tiles = [
        ("Runs measured here", str(len(rows)), f"step {step} of {N_STEPS}",
         "The latest runs this step measured (up to 200)."),
        ("Sensors", str(len(step_sensors()[step - 1])), "measured at this step",
         "SECOM's sensors in file order, split into 6 simulated steps."),
        ("Missing values", live_view.pct(missing, 1), "at this step",
         "Values with no reading, of this step's latest measurements."),
        ("Runs with a data alarm", str(flagged), f"of the latest {min(200, len(snap['done']))}",
         "The live Data Contract flags a step with many usual sensors missing or several far "
         f"outside their range. Latest in the feed: {len(recent)}."),
    ]
    ui.kpis(tiles[2:] if ui.phone() else tiles)  # a phone: the two that need attention


def stream(frame: pd.DataFrame, sensor: str, outcomes: dict) -> None:
    values = frame[sensor]
    seen = values.dropna()
    median = float(seen.median())
    scale = float(1.4826 * (seen - median).abs().median()) or float(seen.std())
    x = list(range(1, len(values) + 1))
    fig = go.Figure()
    fig.add_hrect(y0=median - Z_LIMIT * scale, y1=median + Z_LIMIT * scale,
                  fillcolor="rgba(34,211,238,.06)", line_width=0)
    for y, dash in ((median, "dot"), (median - Z_LIMIT * scale, "dash"),
                    (median + Z_LIMIT * scale, "dash")):
        fig.add_hline(y=y, line={"color": "rgba(34,211,238,.45)", "dash": dash, "width": 1})
    fig.add_trace(go.Scatter(x=x, y=values, mode="lines", line={"color": "rgba(148,163,184,.35)",
                                                                "width": 1},
                             hoverinfo="skip", showlegend=False))
    state = ["fail" if outcomes.get(k) else "pass" if k in outcomes else "on the line"
             for k in values.index]
    for name, color, size in (("on the line", charts.CYAN, 6), ("pass", charts.GREEN, 6),
                              ("fail", charts.RED, 10)):
        idx = [i for i, s in enumerate(state) if s == name]
        fig.add_trace(go.Scatter(
            x=[x[i] for i in idx], y=[values.iloc[i] for i in idx], mode="markers", name=name,
            marker={"color": color, "size": size, "symbol": "x" if name == "fail" else "circle"},
            customdata=[values.index[i] for i in idx],
            hovertemplate="%{customdata}<br>%{y:.4g}<extra>" + name + "</extra>"))
    fig.update_layout(xaxis={"title": "runs, oldest to newest"}, yaxis={"title": sensor})
    charts.show(fig, key="data-stream", height=charts.ROW_HEIGHT - 70)
    if not ui.phone():
        st.caption("Band: median ± 3 robust SDs. Outcomes appear after the final test.")


def heatmap(frame: pd.DataFrame, usable: list[str]) -> None:
    latest = frame[usable].tail(HEAT_RUNS)
    median = frame[usable].median()
    scale = (1.4826 * (frame[usable] - median).abs().median()).replace(0, np.nan)
    z = ((latest - median) / scale).clip(-6, 6)
    fig = go.Figure(go.Heatmap(
        z=z.to_numpy(), x=usable, y=list(latest.index), zmin=-6, zmax=6, zmid=0,
        colorscale=[[0, "#7C3AED"], [0.5, "#0B1220"], [1, "#F59E0B"]],
        colorbar={"title": "z", "thickness": 10}, hoverongaps=False,
        hovertemplate="%{y} · %{x}<br>z %{z:.1f}<extra></extra>"))
    fig.update_layout(xaxis={"showticklabels": False, "title": f"{len(usable)} sensors"},
                      yaxis={"title": "", "tickfont": {"size": 9}, "autorange": "reversed"})
    charts.show(fig, key="data-heat", height=charts.ROW_HEIGHT - 70)
    if not ui.phone():
        st.caption("Distance from each sensor's median, in robust SDs.")


def health(url: str, session_id: int) -> None:
    from foresight.live import store

    events = store.events(url, session_id, limit=500, kinds=("data",))
    if not events:
        st.caption("No data alarms: every measured step passed the live checks.")
        return
    counts = Counter((e["detail"] or {}).get("step") for e in events)
    kinds = Counter((e["detail"] or {}).get("check") for e in events)
    left, right = st.columns([2, 3])
    with left:
        fig = go.Figure(go.Bar(x=[f"Step {s}" for s in range(1, N_STEPS + 1)],
                               y=[counts.get(s, 0) for s in range(1, N_STEPS + 1)],
                               marker_color=charts.AMBER))
        fig.update_layout(yaxis={"title": "data alarms"})
        charts.show(fig, key="data-alarms", height=220)
    with right:
        names = {"missing": "many usual sensors missing", "out_of_range": "sensors out of range"}
        st.markdown(" · ".join(f"**{n}** {names.get(k, k)}" for k, n in kinds.most_common()))
        table = pd.DataFrame([{"Run": e["run_key"], "Step": (e["detail"] or {}).get("step"),
                               "Finding": (e["detail"] or {}).get("text")}
                              for e in events[:8]])
        ui.table(table, max_rows=8)
