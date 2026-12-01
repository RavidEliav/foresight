"""The live Data Contract (ADR-039): a check on every step as it arrives.

A batch analysis stops on a contract error. A live line can't stop for one bad record, so a
step that fails a check is flagged: the run carries the finding, a data alarm goes to the feed,
and the Data page counts them. The checks compare the step with the control limits learned
from the finished runs (no labels needed):

- **missing:** many of the sensors that are usually measured have no value
- **out of range:** several sensors far outside anything seen (robust z-score above 10)
"""

from __future__ import annotations

import numpy as np

from foresight.live.learner import POSITION, Limits
from foresight.live.process import step_sensors

MISSING_SHARE = 0.3   # a step with more of its usual sensors missing is flagged
FAR_Z = 10.0          # a value this far from the median (in robust SDs) is out of range
FAR_COUNT = 3         # ...and a step with at least this many such sensors is flagged


def check_step(step: int, values: dict[str, float | None], limits: Limits | None) -> list[dict]:
    """The findings for one measured step (empty if it looks normal)."""
    if limits is None:
        return []
    names = [n for n in step_sensors()[step - 1]
             if np.isfinite(limits.scale[POSITION[n]]) and limits.scale[POSITION[n]] > 0]
    if not names:
        return []
    out = []
    missing = [n for n in names if values.get(n) is None]
    if len(missing) / len(names) > MISSING_SHARE:
        out.append({"check": "missing", "step": step, "count": len(missing), "of": len(names),
                    "text": f"{len(missing)} of {len(names)} usual sensors missing"})
    far = []
    for n in names:
        value = values.get(n)
        if value is None:
            continue
        z = abs(value - limits.median[POSITION[n]]) / limits.scale[POSITION[n]]
        if z > FAR_Z:
            far.append((n, round(float(z), 1)))
    if len(far) >= FAR_COUNT:
        far.sort(key=lambda item: -item[1])
        out.append({"check": "out_of_range", "step": step, "count": len(far),
                    "sensors": [n for n, _ in far[:5]],
                    "text": f"{len(far)} sensors far outside their usual range"})
    return out
