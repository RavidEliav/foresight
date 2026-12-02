"""Phase 10: Model. How the line's model learns: every review (challenger against the live
model), the live results over time, how early failures are caught, and the current model."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import charts, live_view, ui
from foresight.live.learner import FAMILY_NAMES, LIMITS_FEATURE
from foresight.live.process import N_STEPS, step_of
from foresight.settings import Settings


def render(settings: Settings) -> None:
    live_view.style()
    ui.page_header("Model")
    url = live_view.address(settings)
    snap = live_view.snapshot(url, settings.environment)
    if live_view.unavailable(snap, ":material/model_training:"):
        return
    session = snap["session"]
    st.html(live_view.status_line(session))
    summary = session.get("summary") or {}
    reviews = [r["record"] for r in live_view.reviews(url, session["session_id"])]
    stats = live_view.stats(url, session["session_id"])
    tiles(summary, reviews)
    if not reviews:
        st.info(f"The first model is trained after {summary.get('next_review_in', 100)} more "
                "finished runs. Until then the line alarms on control limits.",
                icon=":material/hourglass_top:")
        return
    groups = [[("Live results over time", lambda: over_time(reviews), "Over time"),
               ("Challenger vs live", lambda: duel(reviews), "Reviews")],
              [("Failures caught by each step", lambda: by_step(stats), "By step"),
               ("Top sensors", lambda: top_sensors(reviews[-1]), "Sensors")]]
    if ui.phone():  # one card with tabs (the model per step is one of them)
        ui.cards([*groups, [("The current model", lambda: current(reviews), "Model")]],
                 key="model-live")
        return
    ui.cards(groups, key="model-live", widths=[3, 2])
    ui.section_label("Extended data")
    ui.label("The current model, step by step, and the candidates it was chosen from")
    current(reviews)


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
         "At the last step, on the latest finished runs, scored before their outcome was "
         "known. Random guessing scores the fail rate."),
        ("Recall", live_view.pct(m.get("recall")),
         f"{m.get('caught', 0)} of {m.get('fails', 0)} failures",
         "Failing runs that alarmed before their final test."),
        ("False alarms", f"{m.get('false_alarms_per_100') or 0:.1f}",
         "per 100 runs", "Passing runs that alarmed, per 100 finished runs."),
    ])


def over_time(reviews: list[dict]) -> None:
    rows = [{"labels": r["labels"], "version": r["version"], "promoted": r["promoted"],
             "recall": (r.get("metrics") or {}).get("recall"),
             "precision": (r.get("metrics") or {}).get("precision"),
             "alarms": (r.get("metrics") or {}).get("alarm_rate")} for r in reviews]
    frame = pd.DataFrame(rows)
    fig = go.Figure()
    for column, name, color in (("recall", "recall", charts.CYAN),
                                ("precision", "precision", charts.VIOLET),
                                ("alarms", "runs alarmed", charts.AMBER)):
        fig.add_trace(go.Scatter(x=frame["labels"], y=frame[column], name=name,
                                 mode="lines+markers", line={"color": color, "width": 2},
                                 marker={"size": 6}, connectgaps=True,
                                 hovertemplate="%{y:.0%} after %{x} runs<extra>" + name
                                 + "</extra>"))
    for _, r in frame[frame["promoted"]].iterrows():
        fig.add_vline(x=r["labels"], line={"color": "rgba(52,211,153,.35)", "width": 1,
                                           "dash": "dot"})
    fig.add_hline(y=0.10, line={"color": "rgba(251,191,36,.4)", "dash": "dash", "width": 1},
                  annotation_text="alarm budget 10%", annotation_font_color=charts.AMBER)
    fig.update_layout(xaxis={"title": "finished runs"}, yaxis={"tickformat": ".0%"})
    charts.show(fig, key="model-over-time", height=charts.ROW_HEIGHT - 50)
    st.caption("On the latest 200 finished runs at each review. Dotted lines: a new model "
               "was promoted.")


def duel(reviews: list[dict]) -> None:
    labels = [f"#{r['review']}" for r in reviews]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=labels, y=[r.get("champion_pr_auc") for r in reviews],
                         name="live model", marker_color=charts.SLATE))
    fig.add_trace(go.Bar(x=labels, y=[r.get("challenger_pr_auc") for r in reviews],
                         name="challenger",
                         marker_color=[charts.GREEN if r["promoted"] else charts.RED
                                       for r in reviews]))
    fig.update_layout(barmode="group", xaxis={"title": "review"},
                      yaxis={"title": "PR-AUC on the latest runs"})
    charts.show(fig, key="model-duel", height=charts.ROW_HEIGHT - 50)
    st.caption("Green: promoted. Red: kept the live model. Both scored on the same latest runs.")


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
    st.caption(f"The whole session ({total['finished']:,} finished runs): the share of failing "
               "runs that had alarmed by each step. It only grows: a failure caught at step 2 "
               "counts from step 2 on.")


def top_sensors(review: dict) -> None:
    top = review.get("top_sensors") or []
    if not top:
        st.caption("No sensor weights for this model.")
        return
    names = [n for n, _ in top][::-1]
    weights = [w for _, w in top][::-1]
    labels = [n if n == LIMITS_FEATURE else f"{n} · step {step_of(n)}" for n in names]
    fig = go.Figure(go.Bar(x=weights, y=labels, orientation="h", marker_color=charts.VIOLET,
                           hovertemplate="%{y}: %{x:.4f}<extra></extra>"))
    fig.update_layout(xaxis={"title": "weight in the step-6 model"})
    charts.show(fig, key="model-top", height=charts.ROW_HEIGHT - 50)
    st.caption("Correlations, not causes: the sensor names are anonymized.")


def current(reviews: list[dict]) -> None:
    last = reviews[-1]
    families, windows = last.get("families") or {}, last.get("windows") or {}
    cv, features = last.get("cv_pr_auc") or {}, last.get("features") or {}
    thresholds = last.get("thresholds") or {}
    tried = last.get("candidates") or {}
    rows = []
    for s in range(1, N_STEPS + 1):
        key = str(s)
        family = families.get(key, families.get(s))
        window = windows.get(key, windows.get(s))
        row = {"Step": s,
               "Model": FAMILY_NAMES.get(family, family),
               "Trained on": "all finished runs" if not window else f"latest {window}",
               "Sensors used": features.get(key, features.get(s)),
               "CV PR-AUC": cv.get(key, cv.get(s)),
               "Alarm threshold": thresholds.get(key, thresholds.get(s))}
        for name, score in (tried.get(key) or tried.get(s) or {}).items():
            fam, win = name.split("|")
            short = "RF" if fam == "rf_regularized" else "LogReg"
            row[f"{short} · {'all' if win == 'all' else 'latest ' + win}"] = score
        rows.append(row)
    ui.table(pd.DataFrame(rows), max_rows=N_STEPS)
    st.caption("At every review each step tries 4 candidates: a regularized random forest (RF) "
               "and an L1 logistic regression (LogReg), each trained on all finished runs or "
               "on the latest 500 (the same runs until 500 have finished). Time-ordered "
               "cross-validation (PR-AUC, higher is better) "
               "picks one per step; the new set replaces the live model only if it does at "
               "least as well on the latest runs.")
