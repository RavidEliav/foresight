"""Where the live line's runs come from.

- ``SecomReplay``: the 1,567 real SECOM runs, in time order (the default; every headline
  metric comes from it, as the director asked).
- The synthetic source (labeled SYNTHETIC) comes in a later step.

A source hands out ``RunSpec``s. A run's outcome is part of the spec only so the line can
reveal it at the final test; nothing reads it before then.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd

from foresight.data.secom import N_FEATURES, feature_names


@dataclass(frozen=True)
class RunSpec:
    key: str                     # "S0001" for SECOM row 1
    source: str                  # "secom" or "synthetic"
    index: int                   # position in the source's order
    values: np.ndarray           # every sensor's value (NaN where SECOM has none)
    fail: bool                   # revealed only at the final test
    origin_time: datetime | None = None  # SECOM's own timestamp


class SyntheticSource:
    """SYNTHETIC runs that look like SECOM's (ADR-039): kept apart from the real data, labeled
    on every page, and never mixed into a real session's models or metrics.

    - **The values** come from SECOM's own structure: each sensor's median and spread, the
      way sensors move together (30 principal components), and the missing-value pattern of a
      real run.
    - **The process drifts:** a slow wander of the main components, and tool shifts that move
      one step's sensors for a stretch of runs.
    - **Failures have a hidden cause:** a fault that some runs carry in a few sensors of
      steps 2 and 4 raises their chance of failing (about 6% of runs fail overall). The models
      are never told; ``ground_truth`` says what they should find.

    Every run is a function of its index and the seed, so the source needs no state.
    """

    name = "synthetic"
    COMPONENTS = 30

    def __init__(self, raw: pd.DataFrame, seed: int = 7, n: int = 100_000):
        from foresight.live.process import step_sensors

        names = feature_names(N_FEATURES)
        values = raw[names].to_numpy(dtype=float)
        self.n, self.seed = n, seed
        self.median = np.nanmedian(values, axis=0)
        spread = 1.4826 * np.nanmedian(np.abs(values - self.median), axis=0)
        self.scale = np.where(np.isfinite(spread) & (spread > 0), spread,
                              np.nan_to_num(np.nanstd(values, axis=0)))
        z = np.nan_to_num((values - self.median) / np.where(self.scale > 0, self.scale, 1))
        z = np.clip(z, -6, 6)
        _, s, vt = np.linalg.svd(z - z.mean(axis=0), full_matrices=False)
        self.components = vt[:self.COMPONENTS]
        self.strength = s[:self.COMPONENTS] / np.sqrt(len(z))
        residual = z - (z @ self.components.T) @ self.components
        self.noise = residual.std(axis=0)
        self.masks = np.isnan(values)  # a real run's missing pattern, reused
        self.constant = ~(self.scale > 0)
        rng = np.random.default_rng(seed)
        blocks = step_sensors()
        usable = [[POS[n] for n in blocks[s] if self.scale[POS[n]] > 0
                   and np.isnan(values[:, POS[n]]).mean() < 0.05] for s in range(6)]
        self.fault = sorted([*rng.choice(usable[1], 3, replace=False),
                             *rng.choice(usable[3], 2, replace=False)])
        self.shifts = [(int(rng.integers(0, n)), int(rng.integers(40, 160)),
                        int(rng.integers(0, 6)), float(rng.normal(0, 1.2)))
                       for _ in range(n // 300)]

    def __len__(self) -> int:
        return self.n

    @property
    def ground_truth(self) -> dict:
        names = feature_names(N_FEATURES)
        return {"fault_sensors": [names[i] for i in self.fault],
                "note": "Runs carrying the hidden fault are pushed up on these sensors and fail "
                        "much more often. The models are never told."}

    def shifts_between(self, first: int, last: int) -> list[list]:
        """The tool shifts that touch runs ``first`` to ``last``: [first run, last run, step,
        size in spreads]. Known only because the data is synthetic (the Model page marks
        them, to show what the model had to cope with)."""
        return [[start, start + length - 1, step + 1, round(size, 2)]
                for start, length, step, size in sorted(self.shifts)
                if start <= last and start + length - 1 >= first]

    def run(self, index: int) -> RunSpec:
        from foresight.live.process import step_sensors

        rng = np.random.default_rng([self.seed, index])
        drift = np.sin(index / np.array([700.0, 1900.0, 4100.0]))  # slow wander
        latent = rng.normal(size=self.COMPONENTS) * self.strength
        latent[:3] += 0.8 * drift * self.strength[:3]
        z = latent @ self.components + rng.normal(size=N_FEATURES) * self.noise
        blocks = step_sensors()
        for start, length, step, size in self.shifts:  # tool shifts
            if start <= index < start + length:
                z[[POS[n] for n in blocks[step]]] += size
        faulty = rng.random() < 0.08
        if faulty:
            z[self.fault] += rng.uniform(1.5, 3.0, size=len(self.fault))
        p_fail = 0.42 if faulty else 0.03
        values = self.median + z * self.scale
        values[self.constant] = self.median[self.constant]
        values[self.masks[rng.integers(len(self.masks))]] = np.nan
        return RunSpec(key=f"Y{index:05d}", source=self.name, index=index, values=values,
                       fail=bool(rng.random() < p_fail))


POS = {name: i for i, name in enumerate(feature_names(N_FEATURES))}


class SecomReplay:
    """The real runs in time order (ties by row). ``len()`` runs, then the source is done."""

    name = "secom"

    def __init__(self, raw: pd.DataFrame):
        ordered = raw.sort_values(["timestamp", "run_id"], kind="stable").reset_index(drop=True)
        self._rows = ordered["run_id"].to_numpy()
        self._times = ordered["timestamp"].tolist()
        self._fail = (ordered["label_raw"] == 1).to_numpy()
        self._values = ordered[feature_names(N_FEATURES)].to_numpy(dtype=float)

    def __len__(self) -> int:
        return len(self._rows)

    def run(self, index: int) -> RunSpec:
        row = int(self._rows[index])
        stamp = self._times[index]
        return RunSpec(key=f"S{row:04d}", source=self.name, index=index,
                       values=self._values[index], fail=bool(self._fail[index]),
                       origin_time=None if pd.isna(stamp) else stamp.to_pydatetime())
