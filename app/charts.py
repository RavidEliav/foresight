"""Interactive Plotly charts built from a run's files (the PNG figures stay in the run folder
for the reports). One template keeps every chart in the app's theme."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

CYAN, VIOLET, AMBER, GREEN, RED, SLATE = ("#22D3EE", "#A78BFA", "#FBBF24", "#34D399", "#F87171",
                                          "#64748B")
GRID = "rgba(148,163,184,0.10)"
# Charts that share a row have the same height, so their tops and bottoms line up.
ROW_HEIGHT, MODEL_HEIGHT, DETAIL_HEIGHT = 300, 290, 460  # Phase 8.7: rows fit a screen
TREND_HEIGHT, REPLAY_HEIGHT = 270, 205  # time lines read well lower

pio.templates["foresight"] = go.layout.Template(layout=go.Layout(
    font={"family": "Inter, sans-serif", "color": "#CBD5E1", "size": 13},
    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    colorway=[CYAN, VIOLET, AMBER, GREEN, RED, "#60A5FA"],
    xaxis={"gridcolor": GRID, "zerolinecolor": GRID, "linecolor": GRID},
    yaxis={"gridcolor": GRID, "zerolinecolor": GRID, "linecolor": GRID},
    legend={"orientation": "h", "y": 1.08, "x": 0, "bgcolor": "rgba(0,0,0,0)"},
    hoverlabel={"bgcolor": "#0E1626", "bordercolor": CYAN, "font": {"color": "#E2E8F0"}},
    margin={"l": 10, "r": 10, "t": 40, "b": 10},
))


PHONE_HEIGHT = 210  # the tallest chart on a phone, so a page fits its screen
THREE_D = {"scatter3d", "mesh3d", "surface"}


def show(fig: go.Figure, key: str, height: int = 380, select: bool = False):
    """A chart in the app's look. ``select``: a click picks a point; returns the selection
    (a phone's still chart has none)."""
    from app import ui

    config = {"displaylogo": False, "scrollZoom": True,
              "modeBarButtonsToRemove": ["lasso2d", "select2d"]}
    if ui.phone():
        height = min(height, PHONE_HEIGHT)
        # Plotly takes every touch on a 2D chart (it has no pinch zoom of its own), so a
        # pinch did nothing there: on a phone a 2D chart is a still picture and a pinch zooms
        # it like the rest of the page. 3D charts keep their own pinch and turn.
        if not any(trace.type in THREE_D for trace in fig.data):
            config["staticPlot"] = True
    fig.update_layout(template="foresight", height=height)
    if select and not config.get("staticPlot"):
        return st.plotly_chart(fig, key=key, config=config, on_select="rerun",
                               selection_mode="points")
    st.plotly_chart(fig, key=key, config=config)
    return None


def read_csv(run_dir: Path, name: str,
             columns: tuple[str, ...] | None = None) -> pd.DataFrame | None:
    from app import store

    return store.read_csv(run_dir, name, columns)


def _runs(frame: pd.DataFrame, mask, name: str, color: str, size: int, hover: str,
          custom: list[str], opacity: float = 0.9, **xy) -> go.Scattergl:
    part = frame[mask]
    return go.Scattergl(**{k: part[v] for k, v in xy.items()}, mode="markers", name=name,
                        marker={"color": color, "size": size, "opacity": opacity,
                                "line": {"width": 0}},
                        customdata=part[custom].to_numpy(), hovertemplate=hover)


def anomaly_timeline(run_dir: Path, score_limit: float) -> None:
    """Anomaly score of every run over time; failing runs stand out, the line is the flag
    limit (95% quantile of training scores)."""
    frame = read_csv(run_dir, "anomalies.csv", ("run_id", "timestamp", "label", "split",
                                                "anomaly_score", "n_out_of_limit",
                                                "top_signals"))
    if frame is None:
        return
    hover = ("Run %{customdata[0]}<br>%{x|%d %b %Y %H:%M}<br>Score %{y:.3f}"
             "<br>%{customdata[1]} sensors out of limits<br>%{customdata[2]}<extra></extra>")
    custom = ["run_id", "n_out_of_limit", "top_signals"]
    fig = go.Figure([
        _runs(frame, frame.label == 0, "passing runs", SLATE, 5, hover, custom, 0.55,
              x="timestamp", y="anomaly_score"),
        _runs(frame, frame.label == 1, "failing runs", AMBER, 8, hover, custom,
              x="timestamp", y="anomaly_score"),
    ])
    fig.add_hline(y=score_limit, line={"color": CYAN, "dash": "dot", "width": 1.5},
                  annotation_text="flag limit", annotation_font_color=CYAN)
    test = frame.loc[frame.split == "test", "timestamp"]
    if not test.empty:
        fig.add_vrect(x0=test.min(), x1=test.max(), fillcolor=VIOLET, opacity=0.06,
                      line_width=0, annotation_text="test period",
                      annotation_font_color=VIOLET, annotation_position="top left")
    fig.update_layout(yaxis_title="anomaly score", xaxis_title=None)
    show(fig, "anomaly-timeline")


def _focus(values: pd.Series) -> tuple[list[float], int]:
    """Axis range around the main cloud (1st-99th percentile, padded) and how many runs fall
    outside it; a few extreme runs would otherwise squash the rest into a corner."""
    low, high = values.quantile([0.01, 0.99])
    pad = (high - low) * 0.15
    return [low - pad, high + pad], int(((values < low - pad) | (values > high + pad)).sum())


def run_map(run_dir: Path, three_d: bool = False, split: bool = True) -> None:
    """Runs placed by their first principal components of the sensor profile: training runs
    as faint dots, test-period runs coloured by outcome (``split`` False, for a line review:
    every run by its outcome)."""
    columns = ("run_id", "label", "split", "pc1", "pc2", "pc3")
    frame = read_csv(run_dir, "run_embeddings.csv", columns)
    if frame is None:
        return
    groups = [(frame.split == "train", "training runs", SLATE, 4, 0.35),
              ((frame.split == "test") & (frame.label == 0), "test: passing", CYAN, 5, 0.8),
              ((frame.split == "test") & (frame.label == 1), "test: failing", AMBER, 8, 1.0)] \
        if split else [(frame.label == 0, "passed", CYAN, 5, 0.6),
                       (frame.label == 1, "failed", AMBER, 8, 1.0)]
    hover = "Run %{customdata[0]}<extra></extra>"
    ranges = {axis: _focus(frame[axis]) for axis in ("pc1", "pc2", "pc3")}
    shown = ("pc1", "pc2", "pc3") if three_d else ("pc1", "pc2")
    outside = int(sum(~frame[a].between(*ranges[a][0]) for a in shown).astype(bool).sum())
    if three_d:
        fig = go.Figure([go.Scatter3d(x=frame[m].pc1, y=frame[m].pc2, z=frame[m].pc3,
                                      mode="markers", name=name,
                                      marker={"color": color, "size": size / 2,
                                              "opacity": alpha},
                                      customdata=frame[m][["run_id"]].to_numpy(),
                                      hovertemplate=hover)
                         for m, name, color, size, alpha in groups])
        axis = {"backgroundcolor": "rgba(0,0,0,0)", "gridcolor": GRID, "showbackground": False}
        fig.update_layout(scene={f"{k}axis": {**axis, "title": f"pattern {pc[-1]}",
                                              "range": ranges[pc][0]}
                                 for k, pc in zip("xyz", shown, strict=True)})
        show(fig, "run-map-3d")
    else:
        fig = go.Figure([_runs(frame, m, name, color, size, hover, ["run_id"], alpha,
                               x="pc1", y="pc2")
                         for m, name, color, size, alpha in groups])
        fig.update_layout(xaxis={"title": "main pattern 1 (PC1)", "range": ranges["pc1"][0]},
                          yaxis={"title": "main pattern 2 (PC2)", "range": ranges["pc2"][0]})
        show(fig, "run-map")
    if outside:
        st.caption(f"{outside} unusual runs lie outside this view; "
                   + ("zoom out to see them." if three_d
                      else "double-click the chart to zoom out to every run."))



def weekly_fail_rate(eda: dict) -> None:
    """Runs per week (bars) and the weekly fail rate (line)."""
    weeks = pd.DataFrame(eda.get("weekly_fail_rate", []))
    if weeks.empty:
        return
    fig = go.Figure([
        go.Bar(x=weeks.week, y=weeks.runs, name="runs per week", marker_color=SLATE,
               opacity=0.35, yaxis="y2",
               hovertemplate="Week of %{x}<br>%{y} runs<extra></extra>"),
        go.Scatter(x=weeks.week, y=weeks.fail_rate, name="fail rate", mode="lines+markers",
                   line={"color": AMBER, "width": 2.5},
                   marker={"size": 7}, customdata=weeks[["fails", "runs"]].to_numpy(),
                   hovertemplate="Week of %{x}<br>fail rate %{y:.1%}"
                                 "<br>%{customdata[0]} of %{customdata[1]} runs<extra></extra>"),
    ])
    fig.update_layout(yaxis={"title": "fail rate", "tickformat": ".0%"},
                      yaxis2={"overlaying": "y", "side": "right", "showgrid": False,
                              "title": "runs", "tickformat": ",d"})
    show(fig, "weekly-fail-rate", height=ROW_HEIGHT)


def sensor_differences(eda: dict, limit: int = 14) -> None:
    """Effect size of the sensors that differ most between failing and passing runs."""
    table = pd.DataFrame(eda.get("top_discriminating_features", [])).head(limit)
    if table.empty:
        return
    table = table.iloc[::-1]
    colors = [AMBER if d.startswith("higher") else VIOLET for d in table.direction]
    fig = go.Figure(go.Bar(
        x=table.effect.abs(), y=table.feature, orientation="h", marker_color=colors,
        customdata=table[["direction", "q_value", "median_fail", "median_pass"]].to_numpy(),
        hovertemplate="%{y}: %{customdata[0]}<br>effect %{x:.3f} · q = %{customdata[1]:.2g}"
                      "<br>median failing %{customdata[2]} vs passing %{customdata[3]}"
                      "<extra></extra>"))
    fig.update_layout(xaxis_title="effect size (amber: higher in failing runs, violet: lower)",
                      yaxis={"type": "category"}, showlegend=False)
    show(fig, "sensor-differences", height=ROW_HEIGHT)


def risk_over_time(run_dir: Path, cutoff: float | None, threshold: float | None) -> None:
    """Model risk score of every test-period run; the alarm cutoff flags the riskiest runs."""
    frame = read_csv(run_dir, "predictions.csv", ("run_id", "timestamp", "label",
                                                  "fail_probability"))
    if frame is None:
        return
    hover = ("Run %{customdata[0]}<br>%{x|%d %b %Y %H:%M}<br>risk %{y:.3f}<extra></extra>")
    fig = go.Figure([
        _runs(frame, frame.label == 0, "passing runs", SLATE, 6, hover, ["run_id"], 0.6,
              x="timestamp", y="fail_probability"),
        _runs(frame, frame.label == 1, "failing runs", AMBER, 9, hover, ["run_id"],
              x="timestamp", y="fail_probability"),
    ])
    if cutoff is not None:
        fig.add_hline(y=cutoff, line={"color": CYAN, "dash": "dot", "width": 1.5},
                      annotation_text="alarm cutoff", annotation_font_color=CYAN)
    if threshold is not None:
        fig.add_hline(y=threshold, line={"color": VIOLET, "dash": "dash", "width": 1},
                      annotation_text="fixed threshold", annotation_position="bottom right",
                      annotation_font_color=VIOLET)
    fig.update_layout(yaxis_title="risk score")
    show(fig, "risk-over-time", height=MODEL_HEIGHT)


def pr_points(labels, scores) -> tuple:
    """Precision and recall at every distinct score threshold (as scikit-learn's
    precision_recall_curve, without importing scikit-learn into the app: about 60 MB)."""
    import numpy as np

    order = np.argsort(-np.asarray(scores, dtype=float), kind="mergesort")
    y = np.asarray(labels)[order]
    s = np.asarray(scores, dtype=float)[order]
    last = np.r_[np.where(np.diff(s))[0], len(s) - 1]  # last index of each distinct score
    tp = np.cumsum(y)[last]
    fp = (last + 1) - tp
    precision = tp / (tp + fp)
    recall = tp / y.sum()
    return np.r_[precision[::-1], 1.0], np.r_[recall[::-1], 0.0]


def pr_curve(run_dir: Path, baseline: float) -> None:
    """Precision-recall curve on the test period against random guessing."""
    frame = read_csv(run_dir, "predictions.csv", ("label", "fail_probability"))
    if frame is None or frame.label.nunique() < 2:
        return
    precision, recall = pr_points(frame.label, frame.fail_probability)
    # the last point (recall 0, precision 1) is a convention, not a threshold the model has;
    # without it the precision axis can fit the real curve
    precision, recall = precision[:-1], recall[:-1]
    top = min(1.0, max(float(precision.max()), baseline) * 1.15)
    fig = go.Figure([
        go.Scatter(x=recall, y=precision, mode="lines", name="selected model",
                   line={"color": CYAN, "width": 2.5, "shape": "hv"}, fill="tozeroy",
                   fillcolor="rgba(34,211,238,0.10)",
                   hovertemplate="recall %{x:.2f}<br>precision %{y:.2f}<extra></extra>"),
        go.Scatter(x=[0, 1], y=[baseline, baseline], mode="lines", name="random guessing",
                   line={"color": AMBER, "dash": "dot"}, hoverinfo="skip"),
    ])
    fig.update_layout(xaxis={"title": "recall (failing runs found)", "range": [0, 1]},
                      yaxis={"title": "precision", "range": [0, top]})
    show(fig, "pr-curve", height=MODEL_HEIGHT)


def confusion(cm: dict) -> None:
    """Alarms against outcomes on the test period."""
    z = [[cm["tp"], cm["fn"]], [cm["fp"], cm["tn"]]]
    text = [[f"{cm['tp']}<br>caught", f"{cm['fn']}<br>missed"],
            [f"{cm['fp']}<br>false alarms", f"{cm['tn']}<br>correctly quiet"]]
    fig = go.Figure(go.Heatmap(
        z=z, x=["alarm", "no alarm"], y=["failing run", "passing run"], text=text,
        texttemplate="%{text}", textfont={"size": 15, "color": "#F1F5F9"}, showscale=False,
        hoverinfo="skip",
        colorscale=[[0, "rgba(34,211,238,0.06)"], [1, "rgba(34,211,238,0.55)"]]))
    fig.update_layout(yaxis={"autorange": "reversed", "fixedrange": True},
                      xaxis={"side": "top", "fixedrange": True})
    show(fig, "confusion", height=MODEL_HEIGHT)


def importance(metrics: dict, limit: int = 12) -> None:
    """Permutation importance of the most important sensors (with its spread)."""
    table = pd.DataFrame(metrics.get("top_features_permutation") or []).head(limit)
    if table.empty:
        return
    table = table.iloc[::-1]
    fig = go.Figure(go.Bar(
        x=table.importance_mean, y=table.feature, orientation="h", marker_color=VIOLET,
        error_x={"type": "data", "array": table.importance_std, "color": "#CBD5E1",
                 "thickness": 1},
        hovertemplate="%{y}: %{x:.4f}<extra></extra>"))
    fig.update_layout(xaxis_title="drop in PR-AUC when the sensor is shuffled",
                      yaxis={"type": "category"}, showlegend=False)
    show(fig, "importance", height=MODEL_HEIGHT)


def missing_by_sensor(run_dir: Path, limit: int = 20) -> None:
    """Share of runs with a missing value, for the sensors with the most gaps."""
    frame = read_csv(run_dir, "clean_data.csv")
    if frame is None:
        return
    sensors = [c for c in frame.columns if c.startswith("f_")]
    share = frame[sensors].isna().mean()
    share = share[share > 0].sort_values(ascending=False).head(limit).iloc[::-1]
    if share.empty:
        st.caption("No sensor has missing values.")
        return
    fig = go.Figure(go.Bar(x=share.values, y=share.index, orientation="h", marker_color=VIOLET,
                           hovertemplate="%{y}: %{x:.1%} of runs missing<extra></extra>"))
    fig.update_layout(xaxis={"title": "share of runs with a missing value", "tickformat": ".0%"},
                      yaxis={"type": "category"}, showlegend=False)
    show(fig, "missing-by-sensor", height=DETAIL_HEIGHT)


def correlation(run_dir: Path, sensors: list[str], limit: int = 15) -> None:
    """Pearson correlation between the sensors that differ most (near duplicates stand out)."""
    names = tuple(sensors[:limit])
    frame = read_csv(run_dir, "clean_data.csv", names) if names else None
    if frame is None or frame.empty:
        return
    corr = frame[list(names)].corr()
    fig = go.Figure(go.Heatmap(
        z=corr.values, x=list(names), y=list(names), zmin=-1, zmax=1, zmid=0,
        colorscale=[[0, VIOLET], [0.5, "#0E1626"], [1, CYAN]],
        colorbar={"thickness": 10, "outlinewidth": 0},
        hovertemplate="%{x} vs %{y}: r = %{z:.2f}<extra></extra>"))
    fig.update_layout(yaxis={"autorange": "reversed", "type": "category"},
                      xaxis={"type": "category", "tickangle": -45})
    show(fig, "correlation", height=DETAIL_HEIGHT)


# --- Trends (run registry). Frames carry "when" (local start time) and "label" (run label). ---

STAGE_NAMES = {"ingest": "Load + contract", "analyze": "EDA", "model": "Model",
               "investigate": "Investigate", "report": "Report"}
STAGE_COLORS = {"ingest": SLATE, "analyze": CYAN, "model": VIOLET, "investigate": AMBER,
                "report": GREEN}


def quality_trend(runs: pd.DataFrame) -> None:
    """Test PR-AUC and fail recall of every successful run, against random guessing."""
    runs = runs[runs.status.eq("success") & runs.pr_auc.notna()].sort_values("when")
    if runs.empty:
        st.caption("No successful run with model results yet.")
        return
    custom = runs[["label", "source", "selected_model"]].to_numpy()
    fig = go.Figure([
        go.Scatter(x=runs.when, y=runs.pr_auc, name="PR-AUC", mode="lines+markers",
                   line={"color": CYAN, "width": 2.5}, marker={"size": 8}, customdata=custom,
                   hovertemplate="%{customdata[0]} (%{customdata[1]})<br>%{customdata[2]}"
                                 "<br>PR-AUC %{y:.3f}<extra></extra>"),
        go.Scatter(x=runs.when, y=runs.recall, name="fail recall", mode="lines+markers",
                   line={"color": VIOLET, "width": 2}, marker={"size": 7}, customdata=custom,
                   hovertemplate="%{customdata[0]}<br>fail recall %{y:.3f}<extra></extra>"),
        go.Scatter(x=runs.when, y=runs.baseline_pr_auc, name="random guessing (PR-AUC)",
                   mode="lines", line={"color": AMBER, "dash": "dot"}, hoverinfo="skip"),
    ])
    fig.update_layout(yaxis={"title": "test metric", "rangemode": "tozero"})
    show(fig, "trend-quality", height=TREND_HEIGHT)


def run_time_trend(runs: pd.DataFrame, stages: pd.DataFrame) -> None:
    """Where each run's time goes: seconds per stage (its crew included), stacked."""
    if stages.empty:
        st.caption("No stage times recorded yet.")
        return
    stages = stages.assign(total=stages.seconds.fillna(0) + stages.crew_seconds.fillna(0))
    order = runs[runs.run_id.isin(stages.run_id)].sort_values("when")
    bars = []
    for name, title in STAGE_NAMES.items():
        part = stages[stages.name.eq(name)].set_index("run_id").reindex(order.run_id)
        if part.total.notna().any():
            bars.append(go.Bar(x=order.label, y=part.total, name=title,
                               marker_color=STAGE_COLORS[name],
                               hovertemplate=f"{title}: " + "%{y:.0f} s<extra></extra>"))
    fig = go.Figure(bars)
    fig.update_layout(barmode="stack", yaxis_title="seconds", xaxis={"type": "category"})
    show(fig, "trend-run-time", height=TREND_HEIGHT)


def tokens_trend(runs: pd.DataFrame) -> None:
    """LLM tokens of every run with real crews."""
    real = runs.total_tokens.notna() & ~runs.llm_mock.astype("boolean").fillna(False)
    runs = runs[real].sort_values("when")
    if runs.empty:
        st.caption("No run with real LLM crews yet.")
        return
    fig = go.Figure(go.Bar(
        x=runs.label, y=runs.total_tokens, marker_color=VIOLET,
        customdata=runs[["status"]].to_numpy(),
        hovertemplate="%{x} (%{customdata[0]})<br>%{y:,} tokens<extra></extra>"))
    fig.update_layout(yaxis={"title": "tokens", "tickformat": ",d"}, showlegend=False,
                      xaxis={"type": "category"})
    show(fig, "trend-tokens", height=TREND_HEIGHT)


# --- Line Replay (Phase 8.4) -----------------------------------------------------------------

def replay_stream(frame: pd.DataFrame, shown: int, cutoff: float, key: str) -> None:
    """The test period up to the replayed run: every run's risk score, the alarm cutoff, the
    alarms (rings) and the failing runs (amber). The axes cover the whole period from the
    start, so the line fills in from left to right."""
    seen = frame.iloc[:shown]
    hover = ("Run %{customdata[0]}<br>%{x|%d %b %H:%M}<br>Risk %{y:.3f}"
             "<br>%{customdata[1]}<extra></extra>")

    def runs(mask, name: str, color: str, size: int, opacity: float = 0.9) -> go.Scatter:
        part = seen[mask]
        return go.Scatter(x=part.timestamp, y=part.risk_score, mode="markers", name=name,
                          marker={"color": color, "size": size, "opacity": opacity},
                          customdata=part[["run_id", "top_signals"]].to_numpy(),
                          hovertemplate=hover)

    alarms = seen[seen.flagged == 1]
    fig = go.Figure([
        go.Scatter(x=seen.timestamp, y=seen.risk_score, mode="lines", name="risk score",
                   line={"color": "rgba(148,163,184,0.25)", "width": 1}, hoverinfo="skip"),
        runs(seen.label == 0, "passing runs", SLATE, 5, 0.7),
        runs(seen.label == 1, "failing runs", AMBER, 9),
        go.Scatter(x=alarms.timestamp, y=alarms.risk_score, mode="markers", name="alarms",
                   hoverinfo="skip", marker={"symbol": "circle-open", "size": 15,
                                             "color": CYAN, "line": {"width": 2}}),
    ])
    fig.add_hline(y=cutoff, line={"color": CYAN, "dash": "dot", "width": 1.5},
                  annotation_text="alarm cutoff", annotation_font_color=CYAN)
    if shown:
        fig.add_vline(x=seen.timestamp.iloc[-1], line={"color": VIOLET, "width": 1.5})
    fig.update_layout(xaxis={"range": [frame.timestamp.min(), frame.timestamp.max()],
                             "title": None},
                      yaxis={"range": [0, 1.05], "title": "risk score"},
                      uirevision="replay")
    from app import ui

    show(fig, key, height=170 if ui.phone() else REPLAY_HEIGHT)  # a phone: below the controls


# Two triangles per face of a box: bottom, top, then the four sides
_BOX = [(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5),
        (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]


def _boxes(x, y, height: float, half: float, color: str, name: str) -> go.Mesh3d:
    """One mesh of square dies (boxes) standing on the wafer."""
    import numpy as np

    corners = np.array([(-1, -1), (1, -1), (1, 1), (-1, 1)]) * half
    vx = (x[:, None] + np.tile(corners[:, 0], 2)).ravel()
    vy = (y[:, None] + np.tile(corners[:, 1], 2)).ravel()
    vz = np.tile(np.repeat([0.0, height], 4), len(x))
    faces = (np.arange(len(x))[:, None, None] * 8 + np.array(_BOX)[None]).reshape(-1, 3)
    return go.Mesh3d(x=vx, y=vy, z=vz, i=faces[:, 0], j=faces[:, 1], k=faces[:, 2],
                     color=color, flatshading=True, name=name, hoverinfo="skip",
                     lighting={"ambient": 0.6, "diffuse": 0.8, "specular": 0.3})


GOOD_H, DEFECT_H = 0.012, 0.06  # die heights: defective dies stand out


def wafer_3d(wafer, key: str, height: int = ROW_HEIGHT) -> None:
    """A simulated wafer in 3D: good dies flat and teal, defective dies raised and amber."""
    import numpy as np

    from app.wafer import DIE

    angle = np.linspace(0, 2 * np.pi, 97)[:-1]
    disc = go.Mesh3d(x=np.r_[0, np.cos(angle)], y=np.r_[0, np.sin(angle)],
                     z=np.full(len(angle) + 1, -0.004), i=np.zeros(len(angle), int),
                     j=np.arange(1, len(angle) + 1), k=np.r_[np.arange(2, len(angle) + 1), 1],
                     color="#1E293B", hoverinfo="skip", name="wafer")
    half = DIE * 0.42
    good, bad = ~wafer.bad, wafer.bad
    traces = [disc, _boxes(wafer.x[good], wafer.y[good], GOOD_H, half, "#155E75", "good dies")]
    if bad.any():
        traces.append(_boxes(wafer.x[bad], wafer.y[bad], DEFECT_H, half, AMBER, "defective dies"))
    traces.append(go.Scatter3d(
        x=wafer.x, y=wafer.y, z=np.where(bad, DEFECT_H, GOOD_H), mode="markers", name="dies",
        marker={"size": 2, "color": np.where(bad, AMBER, CYAN), "opacity": 0.6},
        customdata=np.where(bad, "defective", "good"),
        hovertemplate="Die (%{x:.2f}, %{y:.2f}): %{customdata}<extra></extra>"))
    hidden = {"visible": False, "showbackground": False}
    fig = go.Figure(traces)
    fig.update_layout(showlegend=False, uirevision="wafer",
                      margin={"l": 0, "r": 0, "t": 0, "b": 0},
                      scene={"xaxis": hidden, "yaxis": hidden,
                             "zaxis": {**hidden, "range": [-0.01, 0.3]},  # fixed: true heights
                             "aspectmode": "manual",
                             "aspectratio": {"x": 1, "y": 1, "z": 0.3},
                             "camera": {"eye": {"x": 0.62, "y": -0.88, "z": 0.62}}})
    show(fig, key, height=height)
