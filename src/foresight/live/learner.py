"""Continuous learning for the live line (ADR-039).

- **One model per step.** The step-k model only uses the sensors measured by steps 1 to k (and
  the share of them outside their control limits), so a run gets a failure risk at every step,
  from what has been measured so far.
- **Before any outcome: control limits.** Robust limits (median and MAD per sensor) need no
  labels. Until the first model exists, a run's risk is the share of its sensors so far outside
  the limits (version 0), so the line can alarm from its first runs.
- **Score first, learn later.** Every run is scored at each step before its outcome exists; it
  joins the training data only after its final test. So every live metric is measured on runs
  the scoring model had not seen.
- **A challenger every N outcomes.** The learner trains a challenger on all finished runs but
  the latest ones. For each step it picks the model family and the training window (all
  history, or only the latest runs, which follows drift) by time-ordered CV, then compares the
  challenger on the latest runs with what the line actually scored live. It is promoted only
  if it does at least as well; then it is refitted on every finished run.
- **Alarms.** Each step has a threshold; a run alarms at the first step its risk crosses it.
  The thresholds are tuned so that about ``alarm_budget`` of the runs alarm at some step: at a
  promotion on the new model's out-of-sample scores, then every few runs on the scores the
  current model actually gave live (no labels needed, so the alarm rate holds under drift).
  While there are few runs to tune on, the line alarms less.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from foresight.data.secom import N_FEATURES, feature_names
from foresight.live.process import N_STEPS, sensors_until

FEATURES = feature_names(N_FEATURES)
POSITION = {name: i for i, name in enumerate(FEATURES)}
LIMITS_FEATURE = "out-of-limit share"
STEPS = range(1, N_STEPS + 1)


@dataclass(frozen=True)
class LearnConfig:
    retrain_every: int = 50     # a review after this many new outcomes
    min_labels: int = 100       # no model before this many finished runs...
    min_fails: int = 6          # ...with at least this many failures
    recent: int = 200           # the latest runs: the challenger's test, the rolling metrics
    alarm_budget: float = 0.10  # about this share of runs alarm at some step
    calibrate_min: int = 150    # with fewer runs to tune thresholds on, alarm less
    max_missing: float = 0.5    # a sensor missing in more of the training runs is not used
    windows: tuple[int | None, ...] = (None, 500)  # train on all history, or the latest runs
    z_limit: float = 3.0        # control limits: robust z-score
    limits_after: int = 30      # control limits once this many runs have finished
    limits_every: int = 25      # ...refitted every this many finished runs
    track_every: int = 25       # alarm thresholds follow the live scores every this many runs
    track_min: int = 40         # ...once the current model has scored a step this many times
    cv_folds: int = 3
    trees: int = 200
    jobs: int = 2               # CPU cores for training (the app shares the machine)
    seed: int = 42


FAMILY_NAMES = {"logreg_l1": "L1 logistic regression",
                "rf_regularized": "regularized random forest",
                "limits": "control limits (no labels yet)"}


def _pipeline(family: str, cfg: LearnConfig) -> Pipeline:
    if family == "logreg_l1":
        return Pipeline([("impute", SimpleImputer(strategy="median")),
                         ("scale", StandardScaler()),
                         ("model", LogisticRegression(C=0.05, l1_ratio=1.0, solver="liblinear",
                                                      class_weight="balanced", max_iter=5000))])
    return Pipeline([("impute", SimpleImputer(strategy="median")),
                     ("model", RandomForestClassifier(
                         n_estimators=cfg.trees, min_samples_leaf=10, max_features=0.1,
                         class_weight="balanced_subsample", n_jobs=cfg.jobs,
                         random_state=cfg.seed))])


def pr_auc(y: np.ndarray, scores: np.ndarray) -> float | None:
    return float(average_precision_score(y, scores)) if 0 < y.sum() < len(y) else None


class Limits:
    """Robust control limits per sensor (median and MAD), fitted on runs without their labels."""

    def __init__(self, X: np.ndarray, z_limit: float = 3.0):
        with warnings.catch_warnings():  # a sensor never measured has no limits (NaN)
            warnings.simplefilter("ignore", RuntimeWarning)
            self.median = np.nanmedian(X, axis=0)
            self.scale = 1.4826 * np.nanmedian(np.abs(X - self.median), axis=0)
            # the range seen (0.5% to 99.5%): the live Data Contract's out-of-range check
            self.low, self.high = np.nanpercentile(X, [0.5, 99.5], axis=0)
        self.z_limit, self.runs = z_limit, len(X)

    def share(self, X: np.ndarray, step: int) -> np.ndarray:
        """The share of a run's measured sensors (steps 1 to ``step``) outside the limits."""
        cols = [POSITION[s] for s in sensors_until(step)]
        cols = [c for c in cols if np.isfinite(self.scale[c]) and self.scale[c] > 0]
        z = np.abs(X[:, cols] - self.median[cols]) / self.scale[cols]
        seen = np.isfinite(z)
        out = ((z > self.z_limit) & seen).sum(axis=1)
        return out / np.maximum(seen.sum(axis=1), 1)


@dataclass
class StepModel:
    family: str
    window: int | None
    features: list[str]
    limits: Limits
    pipeline: Pipeline | None = None

    def matrix(self, X: np.ndarray, step: int) -> np.ndarray:
        cols = [POSITION[f] for f in self.features]
        return np.column_stack([X[:, cols], self.limits.share(X, step)])

    def top_sensors(self, n: int = 8) -> list[tuple[str, float]]:
        if self.pipeline is None:
            return []
        model = self.pipeline.named_steps["model"]
        weights = (model.feature_importances_ if hasattr(model, "feature_importances_")
                   else np.abs(model.coef_[0]))
        names = [*self.features, LIMITS_FEATURE]
        order = np.argsort(weights)[::-1][:n]
        return [(names[i], round(float(weights[i]), 4)) for i in order if weights[i] > 0]


@dataclass
class Version:
    number: int
    steps: dict[int, StepModel]
    thresholds: dict[int, float] = field(default_factory=dict)
    quantile: float = 0.95      # each step's threshold: this quantile of its scores

    def score(self, step: int, X: np.ndarray) -> np.ndarray:
        model = self.steps[step]
        if model.pipeline is None:  # version 0: control limits only
            return model.limits.share(X, step)
        return model.pipeline.predict_proba(model.matrix(X, step))[:, 1]


class Learner:
    def __init__(self, config: LearnConfig | None = None):
        self.cfg = config or LearnConfig()
        self.values: dict[str, np.ndarray] = {}      # every run seen: its values so far
        self.outcomes: list[tuple[str, bool]] = []   # finished runs, in the order they finished
        self.risk: dict[str, dict[int, float]] = {}  # live scores: run -> step -> risk
        self.scored_by: dict[str, dict[int, int]] = {}  # run -> step -> model version
        self.alarm: dict[str, int] = {}              # run -> the first step that alarmed
        self.log: list[tuple[int, int, float]] = []  # every live score: (step, version, risk)
        self.champion: Version | None = None          # version 0 until the first model
        self.reviews: list[dict] = []                # every review, promoted or not
        self._since_review = 0
        # earlier sessions' finished runs, when a session carries their learning on (values
        # and outcomes only: the live metrics are this session's own)
        self.memory_X = np.empty((0, N_FEATURES))
        self.memory_y = np.empty(0, dtype=int)
        self.carried: dict | None = None

    def __setstate__(self, state: dict) -> None:  # a checkpoint from before carrying existed
        self.__dict__.update(state)
        self.__dict__.setdefault("memory_X", np.empty((0, N_FEATURES)))
        self.__dict__.setdefault("memory_y", np.empty(0, dtype=int))
        self.__dict__.setdefault("carried", None)

    def carry_from(self, previous: Learner, session_id: int | None = None,
                   keep: int = 5000) -> None:
        """Start from where ``previous`` left off: its live model (version, alarm thresholds)
        and every run it learned from (the latest ``keep``), so a new session doesn't lose the
        learning. The new session's own metrics start empty."""
        _, X, y = previous._finished()
        self.memory_X, self.memory_y = X[-keep:], y[-keep:]
        self.champion = previous.champion
        self.carried = {"session": session_id, "version": previous._version_number(),
                        "runs": len(self.memory_y), "fails": int(self.memory_y.sum())}

    # --- the live line's events ------------------------------------------------------------

    def on_step(self, key: str, step: int, values: dict[str, float | None]) -> dict:
        """A step was measured: keep its values and score the run with the current model."""
        row = self.values.setdefault(key, np.full(N_FEATURES, np.nan))
        for name, value in values.items():
            row[POSITION[name]] = np.nan if value is None else value
        if self.champion is None:
            return {"risk": None, "alarm": False, "version": None}
        risk = float(self.champion.score(step, row[None, :])[0])
        self.risk.setdefault(key, {})[step] = risk
        self.log.append((step, self.champion.number, risk))
        self.scored_by.setdefault(key, {})[step] = self.champion.number
        alarm = False
        threshold = self.champion.thresholds.get(step)
        if key not in self.alarm and threshold is not None and risk >= threshold:
            self.alarm[key], alarm = step, True
        return {"risk": risk, "alarm": alarm, "version": self.champion.number}

    def on_outcome(self, key: str, fail: bool) -> dict | None:
        """A run's final test result: it becomes training data. Returns a review, if one ran."""
        self.outcomes.append((key, bool(fail)))
        self._since_review += 1
        n = len(self.outcomes)
        if self._version_number() > 0 and n % self.cfg.track_every == 0:
            self._track()
        if self._model_ready():
            # a carried model is first reviewed once a full test window of this session's runs
            # was scored live by it (a fair comparison with the challenger)
            waiting = self.carried and self._version_number() > 0 and n < self.cfg.recent
            if not waiting and (self._version_number() == 0
                                or self._since_review >= self.cfg.retrain_every):
                return self.review()
        elif n >= self.cfg.limits_after and (n - self.cfg.limits_after) % \
                self.cfg.limits_every == 0:
            self._limits_only()
        return None

    def _model_ready(self) -> bool:
        fails = sum(f for _, f in self.outcomes) + int(self.memory_y.sum())
        return self._labels() >= self.cfg.min_labels and fails >= self.cfg.min_fails

    def _labels(self) -> int:
        """Finished runs to learn from: this session's and any carried from earlier ones."""
        return len(self.outcomes) + len(self.memory_y)

    def _version_number(self) -> int:
        return 0 if self.champion is None else self.champion.number

    def _finished(self) -> tuple[list[str | None], np.ndarray, np.ndarray]:
        """Every finished run to learn from, oldest first (carried runs have no key here)."""
        keys = [k for k, _ in self.outcomes]
        X = np.vstack([self.memory_X, *[self.values[k][None, :] for k in keys]])
        y = np.concatenate([self.memory_y,
                            np.array([f for _, f in self.outcomes], dtype=int)])
        return [None] * len(self.memory_y) + keys, X, y

    # --- version 0: control limits, before any model --------------------------------------

    def _limits_only(self) -> None:
        """Refit the limits on the finished runs (no labels used) and tune their thresholds."""
        _, X, _ = self._finished()
        limits = Limits(X, self.cfg.z_limit)
        version = Version(0, {s: StepModel("limits", None, [], limits) for s in STEPS})
        recent = X[-self.cfg.recent:]
        version.thresholds, version.quantile = self._thresholds(
            np.column_stack([limits.share(recent, s) for s in STEPS]))
        self.champion = version

    def _track(self) -> None:
        """Each step's threshold follows the scores the current model gave live at that step.
        The quantile is steered so that the share of runs that actually alarmed (of the latest
        finished runs) comes to alarm_budget: a feedback loop that needs no labels."""
        number = self._version_number()
        latest = [k for k, _ in self.outcomes[-self.cfg.recent // 2:]]
        if latest:
            observed = sum(k in self.alarm for k in latest) / len(latest)
            target = self.cfg.alarm_budget
            exceed = (1 - self.champion.quantile) * min(2.0, max(0.5, target / max(observed,
                                                                                 0.01)))
            self.champion.quantile = float(min(0.999, max(0.5, 1 - exceed)))
        for step in STEPS:
            live = [r for s, v, r in self.log[-N_STEPS * self.cfg.recent:]
                    if s == step and v == number][-self.cfg.recent:]
            if len(live) >= self.cfg.track_min:
                self.champion.thresholds[step] = float(np.quantile(live, self.champion.quantile))

    # --- reviews -----------------------------------------------------------------------------

    def review(self) -> dict:
        """Train a challenger, compare it with the live model on the latest runs, promote it if
        it does at least as well, and re-tune the alarm thresholds."""
        self._since_review = 0
        keys, X, y = self._finished()
        n_recent = min(self.cfg.recent, max(len(y) // 4, 1))
        train, recent = slice(0, len(y) - n_recent), slice(len(y) - n_recent, len(y))

        # the challenger: chosen and trained without the latest runs, tested on them
        limits = Limits(X[train], self.cfg.z_limit)
        chosen, cv, oof = {}, {}, {}
        for step in STEPS:
            features = self._usable(X[train], step)
            chosen[step], cv[step], oof[step] = self._choose(X[train], y[train], step,
                                                             features, limits)
        trial = self._fit(X[train], y[train], chosen, limits)
        trial_scores = np.column_stack([trial.score(s, X[recent]) for s in STEPS])
        challenger = self._mean_pr_auc(y[recent], trial_scores)

        live_scores = self._live_matrix(keys[recent])
        champion = (self._mean_pr_auc(y[recent], live_scores)
                    if live_scores is not None and self._version_number() > 0 else None)
        promote = self._version_number() == 0 or (
            challenger is not None and (champion is None or challenger >= champion))
        number = self._version_number() + (1 if promote else 0)
        if promote:
            self.champion = self._fit(X, y, chosen, Limits(X, self.cfg.z_limit))
            self.champion.number = number
            # out-of-sample scores of the same choices: CV on the training runs, then the test
            calibration = np.vstack([s for s in (self._aligned(oof), trial_scores)
                                     if s is not None])
        else:
            calibration = live_scores if live_scores is not None else trial_scores
        self.champion.thresholds, self.champion.quantile = self._thresholds(calibration)

        best = self.champion.steps
        review = {
            "review": len(self.reviews) + 1, "version": self.champion.number,
            "promoted": promote, "labels": len(y), "fails": int(y.sum()),
            "challenger_pr_auc": _round(challenger), "champion_pr_auc": _round(champion),
            "families": {s: best[s].family for s in best},
            "windows": {s: best[s].window for s in best},
            "cv_pr_auc": {s: _round(cv[s].get((best[s].family, best[s].window))) for s in cv},
            # every candidate a step tried (family | window), so the page can show them all
            "candidates": {s: {f"{f}|{w or 'all'}": _round(v) for (f, w), v in cv[s].items()}
                           for s in cv},
            "features": {s: len(best[s].features) for s in best},
            "thresholds": {s: _round(t) for s, t in self.champion.thresholds.items()},
            "quantile": _round(self.champion.quantile),
            "calibration_runs": len(calibration),
            "carried_runs": len(self.memory_y),
            "top_sensors": best[N_STEPS].top_sensors(),
            "metrics": self.metrics(),
        }
        self.reviews.append(review)
        return review

    def _usable(self, X: np.ndarray, step: int) -> list[str]:
        """The step's sensors that are measured often enough and not constant."""
        out = []
        for name in sensors_until(step):
            col = X[:, POSITION[name]]
            seen = col[~np.isnan(col)]
            if len(seen) >= (1 - self.cfg.max_missing) * len(col) and np.ptp(seen) > 0:
                out.append(name)
        return out

    def _choose(self, X: np.ndarray, y: np.ndarray, step: int, features: list[str],
                limits: Limits) -> tuple[StepModel, dict, tuple | None]:
        """Each family and training window's time-ordered CV PR-AUC; the best is used. Also the
        best one's out-of-fold scores (for tuning the thresholds)."""
        scores: dict[tuple[str, int | None], float | None] = {}
        oof: dict[tuple[str, int | None], tuple] = {}
        splits = [(f, t) for f, t in TimeSeriesSplit(self.cfg.cv_folds).split(X)
                  if y[f].sum() >= 2 and y[t].sum() > 0]
        for family in ("logreg_l1", "rf_regularized"):
            for window in self.cfg.windows:
                spec = StepModel(family, window, features, limits)
                folds, idx, out = [], [], []
                for fit_idx, test_idx in splits:
                    fit_idx = fit_idx[-window:] if window else fit_idx
                    if y[fit_idx].sum() < 2:
                        continue
                    pipe = _pipeline(family, self.cfg)
                    pipe.fit(spec.matrix(X[fit_idx], step), y[fit_idx])
                    proba = pipe.predict_proba(spec.matrix(X[test_idx], step))[:, 1]
                    folds.append(average_precision_score(y[test_idx], proba))
                    idx.append(test_idx)
                    out.append(proba)
                scores[(family, window)] = float(np.mean(folds)) if folds else None
                if folds:
                    oof[(family, window)] = (np.concatenate(idx), np.concatenate(out))
        best = max(scores, key=lambda k: -1 if scores[k] is None else scores[k])
        return StepModel(best[0], best[1], features, limits), scores, oof.get(best)

    @staticmethod
    def _aligned(oof: dict[int, tuple | None]) -> np.ndarray | None:
        """The steps' out-of-fold scores as one matrix, on the runs every step scored."""
        if any(v is None for v in oof.values()):
            return None
        common = set.intersection(*(set(idx.tolist()) for idx, _ in oof.values()))
        if not common:
            return None
        rows = sorted(common)
        cols = []
        for step in STEPS:
            idx, scores = oof[step]
            where = {int(i): j for j, i in enumerate(idx)}
            cols.append([scores[where[r]] for r in rows])
        return np.column_stack(cols)

    def _fit(self, X: np.ndarray, y: np.ndarray, chosen: dict[int, StepModel],
             limits: Limits) -> Version:
        steps = {}
        for step, spec in chosen.items():
            rows = slice(-spec.window, None) if spec.window else slice(None)
            model = StepModel(spec.family, spec.window, spec.features, limits,
                              _pipeline(spec.family, self.cfg))
            model.pipeline.fit(model.matrix(X[rows], step), y[rows])
            steps[step] = model
        return Version(0, steps)

    def _live_matrix(self, keys: list[str]) -> np.ndarray | None:
        """What the line scored live for these runs (None if any step was never scored)."""
        rows = [self.risk.get(k, {}) for k in keys]
        if any(len(r) < N_STEPS for r in rows):
            return None
        return np.array([[r[s] for s in STEPS] for r in rows])

    @staticmethod
    def _mean_pr_auc(y: np.ndarray, scores: np.ndarray) -> float | None:
        values = [pr_auc(y, scores[:, i]) for i in range(scores.shape[1])]
        values = [v for v in values if v is not None]
        return float(np.mean(values)) if values else None

    def _thresholds(self, scores: np.ndarray) -> tuple[dict[int, float], float]:
        """One quantile for every step, chosen so that about alarm_budget of the runs cross
        their step's threshold at some step (less while the line has few finished runs)."""
        early = min(1.0, self._labels() / self.cfg.calibrate_min)
        target = self.cfg.alarm_budget * early
        lo, hi = 0.5, 1.0
        for _ in range(30):
            q = (lo + hi) / 2
            limits = np.quantile(scores, q, axis=0)
            share = (scores >= limits).any(axis=1).mean()
            lo, hi = (q, hi) if share > target else (lo, q)
        limits = np.quantile(scores, hi, axis=0)
        return {s: float(limits[s - 1]) for s in STEPS}, float(hi)

    # --- what the line has done ------------------------------------------------------------

    def metrics(self, last: int | None = None) -> dict:
        """Live results on the latest finished runs that were scored at every step."""
        last = last or self.cfg.recent
        done = [(k, f) for k, f in self.outcomes if len(self.risk.get(k, {})) == N_STEPS]
        done = done[-last:]
        if not done:
            return {"runs": 0}
        y = np.array([f for _, f in done], dtype=int)
        alarmed = np.array([k in self.alarm for k, _ in done])
        steps = {s: _round(pr_auc(y, np.array([self.risk[k][s] for k, _ in done])))
                 for s in STEPS}
        caught = [self.alarm[k] for k, f in done if f and k in self.alarm]
        return {
            "runs": len(done), "fails": int(y.sum()), "fail_rate": _round(y.mean()),
            "alarms": int(alarmed.sum()), "alarm_rate": _round(alarmed.mean()),
            "caught": len(caught), "missed": int(y.sum()) - len(caught),
            "recall": _round(len(caught) / y.sum()) if y.sum() else None,
            "precision": _round(len(caught) / alarmed.sum()) if alarmed.sum() else None,
            "false_alarms_per_100": _round(100 * (alarmed & (y == 0)).sum() / len(y)),
            "pr_auc_by_step": steps,
            "caught_by_step": {s: sum(1 for c in caught if c <= s) for s in STEPS},
        }

    def table(self) -> pd.DataFrame:
        """Every finished run: its outcome, live risks by step, the versions that scored it and
        its first alarm (for charts)."""
        rows = []
        for key, fail in self.outcomes:
            risks, by = self.risk.get(key, {}), self.scored_by.get(key, {})
            rows.append({"key": key, "fail": fail, "alarm_step": self.alarm.get(key),
                         "version": by.get(N_STEPS),
                         **{f"risk_{s}": risks.get(s) for s in STEPS}})
        return pd.DataFrame(rows)


def _round(value: float | None, digits: int = 4) -> float | None:
    return None if value is None else round(float(value), digits)
