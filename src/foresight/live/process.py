"""The simulated process: 6 steps, each measuring a block of SECOM's sensors.

SECOM records one row per run and does not say when, or in which order, its 590 sensors were
measured. The live line assumes the file order: step 1 measures the first block of sensors,
step 6 the last. That is a simulation, and the app says so.
"""

from __future__ import annotations

from functools import cache

from foresight.data.secom import N_FEATURES, feature_names

N_STEPS = 6


@cache
def step_sensors(n_features: int = N_FEATURES,
                 n_steps: int = N_STEPS) -> tuple[tuple[str, ...], ...]:
    """The sensors each step measures, in file order, as even blocks (99, 99, 98, 98, 98, 98)."""
    names = feature_names(n_features)
    size, extra = divmod(n_features, n_steps)
    blocks, start = [], 0
    for step in range(n_steps):
        end = start + size + (1 if step < extra else 0)
        blocks.append(tuple(names[start:end]))
        start = end
    return tuple(blocks)


def sensors_until(step: int, n_features: int = N_FEATURES) -> list[str]:
    """Every sensor measured by the end of a step (1-based): what a model can use there."""
    return [name for block in step_sensors(n_features)[:step] for name in block]


def step_of(sensor: str, n_features: int = N_FEATURES) -> int:
    """The step (1-based) that measures a sensor."""
    for step, block in enumerate(step_sensors(n_features), start=1):
        if sensor in block:
            return step
    raise KeyError(sensor)
