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
