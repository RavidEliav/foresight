"""The line: runs arrive, move through the 6 steps and reach the final test.

Time is in line minutes. New runs arrive at random (a Poisson process, 1 a minute by default);
each step takes a random time (log-normal around 2 minutes), so about a dozen runs are in
progress at once, each at its own step. A run's pass/fail comes out of the final test a few
minutes after its last step: only then can a model learn from it.

The line is deterministic for a seed, and its whole state is plain JSON (``state()``), so the
worker can save it and carry on after a restart.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from foresight.live.process import N_STEPS, step_sensors
from foresight.live.sources import RunSpec


class Source(Protocol):
    name: str

    def __len__(self) -> int: ...

    def run(self, index: int) -> RunSpec: ...


@dataclass(frozen=True)
class LineConfig:
    runs_per_minute: float = 1.0
    step_minutes: float = 2.0         # mean time a step takes
    step_spread: float = 0.35         # log-normal sigma of a step's time
    final_test_minutes: float = 3.0   # from the last step to the pass/fail result
    seed: int = 42
    first_index: int = 0              # the source's first run (a new SYNTHETIC session goes on
    #                                   with runs no earlier session has seen)


@dataclass(frozen=True)
class Event:
    at: float                 # line minutes
    kind: str                 # "start", "step", "finish" (to the final test), "outcome"
    key: str
    index: int
    step: int = 0             # "step": the step just measured (1-based)
    values: dict[str, float | None] = field(default_factory=dict)  # "step": its sensors
    fail: bool | None = None  # "outcome" only


# the order of same-time events: an outcome first, then steps, then new runs
_ORDER = {"outcome": 0, "finish": 1, "step": 2, "start": 3}


class Line:
    def __init__(self, source: Source, config: LineConfig | None = None,
                 state: dict | None = None):
        self.source, self.config = source, config or LineConfig()
        self.rng = np.random.default_rng(self.config.seed)
        self.clock, self.next_index, self.seq = 0.0, self.config.first_index, 0
        self.heap: list[tuple[float, int, int, str, int, int]] = []
        self.progress: dict[str, dict] = {}  # runs started and not yet out of the final test
        if state:
            self._load(state)
        else:
            self._schedule(self.rng.exponential(1 / self.config.runs_per_minute), "start",
                           self.config.first_index, 0)

    # --- running ---------------------------------------------------------------------------

    def advance(self, minutes: float) -> list[Event]:
        """Move the clock on and return what happened, in time order."""
        until, events = self.clock + minutes, []
        while self.heap and self.heap[0][0] <= until:
            at, _, _, kind, index, step = heapq.heappop(self.heap)
            self.clock = at
            events.extend(self._handle(at, kind, index, step))
        self.clock = until
        return events

    @property
    def finished(self) -> bool:
        """Every run of the source has been through the line."""
        return self.next_index >= len(self.source) and not self.progress

    def in_progress(self) -> list[dict]:
        """Runs on the line now: key, the last step measured (0 = just started), start time."""
        return sorted(self.progress.values(), key=lambda r: r["started"])

    # --- the events ------------------------------------------------------------------------

    def _handle(self, at: float, kind: str, index: int, step: int) -> list[Event]:
        if kind == "start":
            return self._start(at, index)
        spec = self.source.run(index)
        if kind == "step":
            names = step_sensors(len(spec.values))[step - 1]
            offset = sum(len(b) for b in step_sensors(len(spec.values))[:step - 1])
            values = {name: _number(spec.values[offset + i]) for i, name in enumerate(names)}
            self.progress[spec.key]["step"] = step
            out = [Event(at, "step", spec.key, index, step, values)]
            if step < N_STEPS:
                self._schedule(at + self._step_time(), "step", index, step + 1)
            else:
                self.progress[spec.key]["testing"] = True
                out.append(Event(at, "finish", spec.key, index, step))
                self._schedule(at + self.config.final_test_minutes, "outcome", index, 0)
            return out
        # the final test: the outcome is known, the run leaves the line
        self.progress.pop(spec.key, None)
        return [Event(at, "outcome", spec.key, index, N_STEPS, fail=spec.fail)]

    def _start(self, at: float, index: int) -> list[Event]:
        if index >= len(self.source):
            return []
        spec = self.source.run(index)
        self.progress[spec.key] = {"key": spec.key, "index": index, "step": 0, "started": at,
                                   "testing": False}
        self.next_index = index + 1
        self._schedule(at + self._step_time(), "step", index, 1)
        if self.next_index < len(self.source):
            gap = self.rng.exponential(1 / self.config.runs_per_minute)
            self._schedule(at + gap, "start", self.next_index, 0)
        return [Event(at, "start", spec.key, index)]

    def _step_time(self) -> float:
        sigma = self.config.step_spread
        mu = math.log(self.config.step_minutes) - sigma ** 2 / 2  # mean stays step_minutes
        return float(self.rng.lognormal(mu, sigma))

    def _schedule(self, at: float, kind: str, index: int, step: int) -> None:
        self.seq += 1
        heapq.heappush(self.heap, (float(at), _ORDER[kind], self.seq, kind, index, step))

    # --- saving and restoring --------------------------------------------------------------

    def state(self) -> dict:
        return {"clock": self.clock, "next_index": self.next_index, "seq": self.seq,
                "heap": [list(h) for h in self.heap], "progress": list(self.progress.values()),
                "rng": self.rng.bit_generator.state, "source": self.source.name}

    def _load(self, state: dict) -> None:
        if state.get("source") != self.source.name:
            raise ValueError(f"saved line is for {state.get('source')}, not {self.source.name}")
        self.clock, self.next_index = float(state["clock"]), int(state["next_index"])
        self.seq = int(state["seq"])
        self.heap = [(float(a), int(o), int(s), str(k), int(i), int(st))
                     for a, o, s, k, i, st in state["heap"]]
        heapq.heapify(self.heap)
        self.progress = {r["key"]: dict(r) for r in state["progress"]}
        self.rng.bit_generator.state = state["rng"]


def _number(value: float) -> float | None:
    return None if value is None or (isinstance(value, float) and math.isnan(value)) else \
        float(value)
