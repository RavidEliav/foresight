"""Phase 10: Model. How the line's model learns: its live results over time, every review
(challenger against the live model), how early failures are caught, the sensors it leans on,
the current model step by step, how its settings changed at each review, and what is fixed."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import charts, live_view, ui
from foresight.live.learner import FAMILY_NAMES, LIMITS_FEATURE, LearnConfig
from foresight.live.process import N_STEPS, step_of
from foresight.settings import Settings

TREND = 500   # the trend chart: results on the latest this many finished runs
EVERY = 50    # ...at every this many finished runs
SHORT = {"rf_regularized": "RF", "logreg_l1": "LogReg", "limits": "limits"}
HELP = ("**How to read this page.** The line's model gives every run a failure risk at each "
        "step, before the run's result is known, and alarms when the risk crosses that step's "
        "threshold.\n\n"
        "- **Recall**: the share of failing runs that alarmed before their final test. "
        "**Precision**: the share of alarms that were real failures. **Runs alarmed**: kept "
        "near 10% on purpose (the alarm budget).\n"
        "- **Every 50 finished runs** a challenger model is trained and compared with the live "
        "model on the same latest runs; it replaces it only if it does at least as well.\n"
        "- **PR-AUC**: how well the risks rank failing runs above passing ones (1 is perfect; "
        "random guessing scores the fail rate, about 0.07).\n"
        "- Failures are rare (about 1 run in 15), so a window of 200 runs holds only about 13 "
        "of them: one more caught failure moves recall by about 8 points. Look at the trend, "
        "not single points.")


def render(settings: Settings) -> None:
    live_view.style()
    ui.page_header("Model", help=HELP)
    url = live_view.address(settings)
    snap = live_view.snapshot(url, settings.environment)
    if live_view.unavailable(snap, ":material/model_training:"):
        return
    session = snap["session"]
    st.html(live_view.status_line(session))
    summary = session.get("summary") or {}
    sid = session["session_id"]
    reviews = [r["record"] for r in live_view.reviews(url, sid)]
    stats = live_view.stats(url, sid)
    carried = summary.get("carried")
    tiles(summary, reviews)
    model = reviews or _carried_reviews(url, carried)
    if not model:
        st.info(f"The first model is trained after {summary.get('next_review_in', 100)} more "
                "finished runs. Until then the line alarms on control limits.",
                icon=":material/hourglass_top:")
        return
    if carried and not reviews:
        st.caption(f"This session carries on with model v{carried['version']} from session "
                   f"{carried['session']} (it had learned from {carried['runs']:,} finished "
                   "runs). Its first review here is after 200 runs it scored live.")
    done = live_view.finished_all(url, sid)
    truth = summary.get("truth") or {}
    groups = [[("Live results over time", lambda: over_time(done, truth, summary), "Over time"),
               ("Challenger vs live", lambda: duel(reviews), "Reviews")],
              [("Failures caught by each step", lambda: by_step(stats), "By step"),
               ("Top sensors", lambda: top_sensors(model[-1], truth), "Sensors")]]
    details = [("The current model", lambda: current(model), "Model"),
               ("How it changed", lambda: history(model), "Changes"),
               ("Fixed settings", fixed, "Settings")]
    if ui.phone():  # one card with tabs
        ui.cards([*groups, details], key="model-live")
        return
    ui.cards(groups, key="model-live", widths=[3, 2])
    ui.section_label("Extended data")
    ui.cards([details], key="model-details")


def _carried_reviews(url: str, carried: dict | None) -> list[dict]:
    """A carried model's reviews, from the session it came from."""
    if not carried or not carried.get("session"):
        return []
    return [r["record"] for r in live_view.reviews(url, carried["session"])]


def tiles(summary: dict, reviews: list[dict]) -> None:
    m = summary.get("metrics") or {}
    promoted = sum(r["promoted"] for r in reviews)
    by_step = m.get("pr_auc_by_step") or {}
    final = by_step.get(str(N_STEPS)) or by_step.get(N_STEPS)
    ui.kpis([
        ("Model", f"v{summary.get('version', 0)}",
         f"{promoted} promoted in {len(reviews)} reviews",
         "A challenger is trained every 50 finished runs and replaces the live model only if "
         "it does at least as well on the latest runs."),
        ("Live PR-AUC", "–" if final is None else f"{final:.3f}",
         f"random {m.get('fail_rate', 0) or 0:.3f}",
         "At the last step, on the latest 200 finished runs, scored before their outcome was "
         "known. Random guessing scores the fail rate."),
        ("Recall", live_view.pct(m.get("recall")),
         f"{m.get('caught', 0)} of {m.get('fails', 0)} failures",
         "Of the latest 200 finished runs: failing runs that alarmed before their final test."),
        ("False alarms", f"{m.get('false_alarms_per_100') or 0:.1f}",
         "per 100 runs", "Passing runs that alarmed, per 100 of the latest 200 finished runs."),
    ])


def trend(done: list[dict]) -> pd.DataFrame:
    """Every EVERY finished runs: recall, precision and runs alarmed on the latest TREND."""
    runs = list(reversed(done))  # oldest first
    rows = []
    for end in range(EVERY, len(runs) + 1, EVERY):
        window = runs[max(0, end - TREND):end]
        fails = [r for r in window if r["fail"]]
        alarmed = [r for r in window if r.get("alarm_step")]
        caught = sum(1 for r in fails if r.get("alarm_step"))
        rows.append({"runs": end, "fails": len(fails), "caught": caught,
                     "alarms": len(alarmed), "window": len(window),
                     "recall": caught / len(fails) if fails else None,
                     "precision": caught / len(alarmed) if alarmed else None,
                     "alarm_rate": len(alarmed) / len(window)})
    return pd.DataFrame(rows)


def over_time(done: list[dict], truth: dict, summary: dict) -> None:
    frame = trend(done)
    if frame.empty:
        st.caption(f"The trend starts after {EVERY} finished runs.")
        return
    fig = go.Figure()
    hover = ("%{y:.0%} after %{x} runs<br>%{customdata[0]} of %{customdata[1]} failures caught"
             "<br>%{customdata[2]} alarms in %{customdata[3]} runs")
    custom = frame[["caught", "fails", "alarms", "window"]].to_numpy()
    for column, name, color in (("recall", "recall", charts.CYAN),
                                ("precision", "precision", charts.VIOLET),
                                ("alarm_rate", "runs alarmed", charts.AMBER)):
        fig.add_trace(go.Scatter(x=frame["runs"], y=frame[column], name=name,
                                 mode="lines+markers", line={"color": color, "width": 2},
                                 marker={"size": 5}, connectgaps=True, customdata=custom,
                                 hovertemplate=hover + "<extra>" + name + "</extra>"))
    first = int(summary.get("first_index") or 0)
    marks = []  # SYNTHETIC only: the tool shifts built into the data, named on hover
    for start, end, step, _ in truth.get("shifts") or []:
        x0, x1 = max(start - first, 0), end - first
        if x1 > 0:
            fig.add_vrect(x0=x0, x1=x1, fillcolor="rgba(248,113,113,.10)", line_width=0)
            marks.append(((x0 + x1) / 2, f"tool shift at step {step}<br>runs {x0:,} to {x1:,}"))
    if marks:
        fig.add_trace(go.Scatter(x=[m[0] for m in marks], y=[0.97] * len(marks),
                                 mode="markers", name="tool shift (SYNTHETIC)",
                                 marker={"symbol": "triangle-down", "size": 9,
                                         "color": "#FCA5A5"},
                                 hovertext=[m[1] for m in marks], hoverinfo="text"))
    fig.add_hline(y=0.10, line={"color": "rgba(251,191,36,.4)", "dash": "dash", "width": 1},
                  annotation_text="alarm budget 10%", annotation_font_color=charts.AMBER)
    fig.update_layout(xaxis={"title": "finished runs this session"},
                      yaxis={"tickformat": ".0%", "range": [0, 1.02]},
                      legend={"orientation": "h", "y": 1.12, "x": 0})
    charts.show(fig, key="model-over-time", height=charts.ROW_HEIGHT - 50)
    st.caption(f"Each point: the latest {TREND} finished runs (about "
               f"{max(1, round(frame['fails'].tail(5).mean()))} failures)."
               + (" Shaded: tool shifts built into the SYNTHETIC data; the model relearns "
                  "after them." if truth else ""))


def duel(reviews: list[dict]) -> None:
    if not reviews:
        st.caption("No review in this session yet.")
        return
    labels = [f"#{r['review']}" for r in reviews]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=labels, y=[r.get("champion_pr_auc") for r in reviews],
                         name="live model", marker_color=charts.SLATE))
    fig.add_trace(go.Bar(x=labels, y=[r.get("challenger_pr_auc") for r in reviews],
                         name="challenger",
                         marker_color=[charts.GREEN if r["promoted"] else charts.RED
                                       for r in reviews]))
    fig.add_trace(go.Scatter(x=labels, y=[(r.get("metrics") or {}).get("fail_rate")
                                          for r in reviews],
                             name="random guessing", mode="lines",
                             line={"color": charts.AMBER, "dash": "dot", "width": 1.5}))
    fig.update_layout(barmode="group", xaxis={"title": "review"},
                      yaxis={"title": "PR-AUC on the latest runs"},
                      legend={"orientation": "h", "y": 1.12, "x": 0})
    charts.show(fig, key="model-duel", height=charts.ROW_HEIGHT - 50)
    st.caption("Both scored on the same latest runs. Green: promoted; red: the live model was "
               "kept. Those runs hold only 10 to 20 failures, so both scores jump from review "
               "to review by chance; what counts is staying above random guessing.")


def by_step(stats: dict) -> None:
    total = stats["total"]
    fails = total["failed"]
    if not fails:
        st.caption("No run has failed its final test yet.")
        return
    caught = total["caught_by_step"]
    steps = list(range(1, N_STEPS + 1))
    counts = [caught.get(s, caught.get(str(s), 0)) for s in steps]
    shares = [n / fails for n in counts]
    fig = go.Figure(go.Bar(
        x=[f"by step {s}" for s in steps], y=shares, marker_color=charts.CYAN,
        text=[f"{v:.0%}" for v in shares], textposition="outside", customdata=counts,
        hovertemplate="%{customdata} of " + str(fails) + " failures caught %{x}"
                      "<extra></extra>"))
    fig.update_layout(yaxis={"title": f"of all {fails} failures", "tickformat": ".0%",
                             "range": [0, max(max(shares) * 1.25, 0.1)]})
    charts.show(fig, key="model-by-step", height=charts.ROW_HEIGHT - 50)
    st.caption(f"Whole session ({total['finished']:,} finished runs): failures that had "
               "alarmed by each step (a catch at step 2 counts from step 2 on).")


def top_sensors(review: dict, truth: dict) -> None:
    top = review.get("top_sensors") or []
    if not top:
        st.caption("No sensor weights for this model.")
        return
    fault = set(truth.get("fault_sensors") or [])
    names = [n for n, _ in top][::-1]
    weights = [w for _, w in top][::-1]
    labels = [n if n == LIMITS_FEATURE else f"{'★ ' if n in fault else ''}{n} · step "
              f"{step_of(n)}" for n in names]
    fig = go.Figure(go.Bar(x=weights, y=labels, orientation="h",
                           marker_color=[charts.GREEN if n in fault else charts.VIOLET
                                         for n in names],
                           hovertemplate="%{y}: %{x:.4f}<extra></extra>"))
    fig.update_layout(xaxis={"title": "weight in the step-6 model"})
    charts.show(fig, key="model-top", height=charts.ROW_HEIGHT - 50)
    st.caption("★ green: a sensor of the hidden fault built into the SYNTHETIC data (the "
               "model was never told)." if fault else
               "Correlations, not causes: the sensor names are anonymized.")


def _cell(review: dict, name: str, step: int):
    values = review.get(name) or {}
    return values.get(str(step), values.get(step))


def current(reviews: list[dict]) -> None:
    last = reviews[-1]
    tried = last.get("candidates") or {}
    rows = []
    for s in range(1, N_STEPS + 1):
        family, window = _cell(last, "families", s), _cell(last, "windows", s)
        row = {"Step": s,
               "Model": FAMILY_NAMES.get(family, family),
               "Trained on": "all finished runs" if not window else f"latest {window}",
               "Sensors used": _cell(last, "features", s),
               "CV PR-AUC": _cell(last, "cv_pr_auc", s),
               "Alarm threshold": _cell(last, "thresholds", s)}
        for name, score in (tried.get(str(s)) or tried.get(s) or {}).items():
            fam, win = name.split("|")
            row[f"{SHORT.get(fam, fam)} · {'all' if win == 'all' else 'latest ' + win}"] = score
        rows.append(row)
    ui.table(pd.DataFrame(rows), max_rows=N_STEPS)
    st.caption("At every review each step tries 4 candidates: a regularized random forest (RF) "
               "and an L1 logistic regression (LogReg), each trained on all finished runs or "
               "on the latest 500 (the same runs until 500 have finished). Time-ordered "
               "cross-validation (PR-AUC, higher is better) picks one per step. Alarm "
               "threshold: the risk at which that step alarms.")


def history(reviews: list[dict]) -> None:
    """Each review: its result and every step's model, window and alarm threshold."""
    rows = []
    for r in reversed(reviews):
        row = {"Review": r["review"], "After runs": r["labels"],
               "Result": f"promoted v{r['version']}" if r["promoted"] else
               f"kept v{r['version']}",
               "Challenger": r.get("challenger_pr_auc"), "Live": r.get("champion_pr_auc")}
        for s in range(1, N_STEPS + 1):
            family, window = _cell(r, "families", s), _cell(r, "windows", s)
            row[f"Step {s}"] = f"{SHORT.get(family, family)} {window or 'all'}"
        rows.append(row)
    left, right = st.columns([3, 2])
    with left:
        st.dataframe(pd.DataFrame(rows), hide_index=True, height=290, width="stretch")
        st.caption("Newest first. Step k: the model chosen for that step (RF or LogReg) and "
                   "its training window (all finished runs, or the latest 500).")
    with right:
        fig = go.Figure()
        colors = [charts.CYAN, charts.VIOLET, charts.AMBER, charts.GREEN, charts.RED,
                  "#60A5FA"]
        for s, color in zip(range(1, N_STEPS + 1), colors, strict=True):
            fig.add_trace(go.Scatter(x=[r["review"] for r in reviews],
                                     y=[_cell(r, "thresholds", s) for r in reviews],
                                     name=f"step {s}", mode="lines",
                                     line={"color": color, "width": 1.5}))
        fig.update_layout(xaxis={"title": "review"}, yaxis={"title": "alarm threshold"},
                          legend={"orientation": "h", "y": 1.15, "x": 0})
        charts.show(fig, key="model-thresholds", height=260)
        st.caption("The risk at which each step alarms. It moves so that about 10% of runs "
                   "alarm, as the model and the data change.")


def fixed() -> None:
    cfg = LearnConfig()
    rows = [
        ("Review", f"every {cfg.retrain_every} finished runs; the first after "
                   f"{cfg.min_labels} runs with at least {cfg.min_fails} failures"),
        ("Challenger test", f"the latest {cfg.recent} finished runs, which it wasn't trained "
                            "on; promoted if it does at least as well as the live model"),
        ("Candidates per step", "regularized random forest, L1 logistic regression; each on "
                                f"all finished runs or the latest {cfg.windows[-1]}"),
        ("Choosing", f"time-ordered cross-validation, {cfg.cv_folds} folds, PR-AUC"),
        ("Random forest", f"{cfg.trees} trees, at least 10 runs per leaf, 10% of the sensors "
                          "per split, classes balanced"),
        ("Logistic regression", "L1 penalty, strength C = 0.05 (keeps few sensors), classes "
                                "balanced, values standardized"),
        ("Missing values", f"filled with the sensor's median; a sensor missing in over "
                           f"{cfg.max_missing:.0%} of runs isn't used"),
        ("Alarms", f"about {cfg.alarm_budget:.0%} of runs alarm (the alarm budget); thresholds "
                   f"follow the live scores every {cfg.track_every} runs"),
        ("Before the first model", f"control limits: a robust z-score over {cfg.z_limit:g} "
                                   "(median and MAD per sensor, no labels needed)"),
    ]
    ui.table(pd.DataFrame(rows, columns=["Setting", "Value"]), max_rows=len(rows))
    st.caption("These don't change while the line runs; what each review changes is in How "
               "it changed.")
