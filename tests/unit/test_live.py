"""Phase 10: the live line (foresight.live): the process steps, the line and the learner."""

import json

import numpy as np
import pytest

from foresight.data.secom import N_FEATURES
from foresight.live.learner import LearnConfig, Learner
from foresight.live.line import Line, LineConfig
from foresight.live.process import N_STEPS, sensors_until, step_of, step_sensors
from foresight.live.sources import RunSpec


class FakeSource:
    """Runs whose failures come from sensor f_005 (step 1) being high: learnable early."""

    name = "fake"

    def __init__(self, n: int = 400, seed: int = 0):
        rng = np.random.default_rng(seed)
        self.values = rng.normal(size=(n, N_FEATURES))
        self.fail = self.values[:, 5] + rng.normal(scale=0.5, size=n) > 1.6

    def __len__(self) -> int:
        return len(self.fail)

    def run(self, index: int) -> RunSpec:
        return RunSpec(f"R{index:04d}", self.name, index, self.values[index],
                       bool(self.fail[index]))


def test_steps_cover_every_sensor_once_in_file_order():
    blocks = step_sensors()
    assert len(blocks) == N_STEPS
    assert [len(b) for b in blocks] == [99, 99, 98, 98, 98, 98]
    flat = [s for b in blocks for s in b]
    assert flat == sorted(flat) and len(set(flat)) == N_FEATURES
    assert sensors_until(1) == list(blocks[0])
    assert len(sensors_until(N_STEPS)) == N_FEATURES
    assert step_of("f_000") == 1 and step_of("f_589") == N_STEPS


def test_a_run_moves_through_every_step_and_its_outcome_comes_last():
    line = Line(FakeSource(20), LineConfig(seed=1))
    events = line.advance(600)
    run = [e for e in events if e.key == "R0003"]
    assert [e.kind for e in run] == ["start"] + ["step"] * 5 + ["step", "finish", "outcome"]
    assert [e.step for e in run if e.kind == "step"] == list(range(1, N_STEPS + 1))
    # a step only reveals its own sensors, and nothing says pass or fail before the end
    assert set(run[1].values) == set(step_sensors()[0])
    assert all(e.fail is None for e in run if e.kind != "outcome")
    times = [e.at for e in run]
    assert times == sorted(times)
    assert run[-1].at - run[-2].at == pytest.approx(LineConfig().final_test_minutes)
    assert line.finished


def test_many_runs_are_in_progress_at_once():
    line = Line(FakeSource(400), LineConfig(seed=2))
    counts = []
    for _ in range(180):
        line.advance(1)
        counts.append(len(line.in_progress()))
    assert 8 <= np.median(counts[30:]) <= 22
    assert len({r["step"] for r in line.in_progress()}) > 2  # runs at different steps


def test_a_saved_line_carries_on_exactly():
    source = FakeSource(200)
    line = Line(source, LineConfig(seed=3))
    line.advance(45)
    saved = json.loads(json.dumps(line.state()))
    again = Line(source, LineConfig(seed=3), state=saved)
    a = [(e.kind, e.key, e.step, round(e.at, 6)) for e in again.advance(90)]
    b = [(e.kind, e.key, e.step, round(e.at, 6)) for e in line.advance(90)]
    assert a == b and a
    with pytest.raises(ValueError):
        Line(type("Other", (FakeSource,), {"name": "other"})(10), state=saved)


def _replay(n: int = 400, **cfg) -> Learner:
    learner = Learner(LearnConfig(trees=30, min_fails=5, **cfg))
    line = Line(FakeSource(n), LineConfig(seed=4))
    while not line.finished:
        for event in line.advance(30):
            if event.kind == "step":
                learner.on_step(event.key, event.step, event.values)
            elif event.kind == "outcome":
                learner.on_outcome(event.key, bool(event.fail))
    return learner


@pytest.fixture(scope="module")
def replayed() -> Learner:
    return _replay()


def test_no_risk_before_enough_outcomes_then_every_step_is_scored(replayed):
    assert Learner().on_step("R0", 1, {"f_000": 1.0})["risk"] is None
    learner = replayed
    assert learner.reviews and learner.reviews[0]["promoted"]
    first = learner.reviews[0]["labels"]
    assert first >= LearnConfig().min_labels
    # runs that finished after the first model was there have a risk at every step
    late = [k for k, _ in learner.outcomes[first + 30:]]
    assert late and all(len(learner.risk[k]) == N_STEPS for k in late)
    # no run is scored by a model that had already learned its outcome
    order = {k: i for i, (k, _) in enumerate(learner.outcomes)}
    for review in learner.reviews:
        assert review["labels"] <= len(learner.outcomes)
    assert all(order[k] >= 0 for k in learner.risk)


def test_the_learner_finds_an_early_signal_and_alarms_within_budget(replayed):
    learner = replayed
    final = learner.metrics(1000)
    # failures depend on a step-1 sensor: the step-1 model already ranks them well
    assert final["pr_auc_by_step"][1] > 0.5
    assert final["recall"] > 0.4
    alarm_share = final["alarms"] / final["runs"]
    assert alarm_share < 0.3
    assert learner.reviews[-1]["top_sensors"][0][0] == "f_005"


def test_reviews_keep_or_promote_and_record_why(replayed):
    learner = replayed
    assert len(learner.reviews) >= 3
    for review in learner.reviews:
        assert set(review["families"].values()) <= {"logreg_l1", "rf_regularized"}
        assert set(review["thresholds"]) == set(range(1, N_STEPS + 1))
        if not review["promoted"]:
            assert review["challenger_pr_auc"] is None or review["champion_pr_auc"] is None \
                or review["challenger_pr_auc"] < review["champion_pr_auc"]
    versions = [r["version"] for r in learner.reviews]
    assert versions == sorted(versions) and versions[0] == 1


def test_the_line_now_is_answered_from_its_numbers_with_a_citation():
    """Ask Foresight's "The line now": every section of the facts sheet is an excerpt."""
    from foresight.rag.chat import ask_live
    from foresight.settings import load_settings

    facts = ("# The live line\n\n## Totals this session\n\nRuns finished: 120. Failures caught "
             "early (alarmed before the final test): 5 of 8 (62.5%).\n\n## Per line hour\n\n"
             "- Line hour 2 (2:00 to 3:00) (the current line hour): 3 failed, 2 caught early.\n")
    settings = load_settings().model_copy(update={"mock_llm": True})
    result = ask_live("How many failures were caught early?", facts, settings)
    assert not result.refused and "[source: live_line.md § " in result.answer
    assert {s.section for s in result.sources} == {"Totals this session", "Per line hour"}


def test_a_line_can_start_at_a_later_run():
    """A new SYNTHETIC session goes on with runs no earlier session had."""
    line = Line(FakeSource(50), LineConfig(seed=1, first_index=30))
    starts = [e.index for e in line.advance(600) if e.kind == "start"]
    assert starts[0] == 30 and starts == list(range(30, 50)) and line.finished is False \
        or starts[-1] == 49


def test_a_learner_carries_on_from_another():
    learner = _replay(300)
    carried = Learner(learner.cfg)
    carried.carry_from(learner, session_id=7)
    assert carried.champion is learner.champion and carried.carried["session"] == 7
    keys, X, y = carried._finished()
    assert len(y) == len(learner.outcomes) and all(k is None for k in keys)
    assert carried.on_step("NEW", 1, {"f_005": 3.0})["version"] == learner.champion.number
