"""The model card's fixed ethics points (foresight.crews.card): false alarms, missed failures
and an engineer in the loop, with the run's own counts, whatever the crew wrote."""

import json
from pathlib import Path

from foresight.crews.card import MARK, with_ethics
from foresight.crews.checks import check_outputs

REFERENCE = Path(__file__).resolve().parents[2] / "artifacts" / "reference"
CARD = """# Model card

## Model purpose
Rank runs.

## Ethical considerations
- The crew's own point.

## Intended use
For engineers.
"""


def _run(tmp_path: Path) -> Path:
    (tmp_path / "model_metrics.json").write_text(json.dumps(
        {"confusion_matrix": {"tn": 331, "fp": 37, "fn": 21, "tp": 3}}), encoding="utf-8")
    return tmp_path


def test_the_points_close_the_ethics_section_with_the_runs_counts(tmp_path):
    card = with_ethics(CARD, _run(tmp_path))
    section = card[card.index("## Ethical considerations"):card.index("## Intended use")]
    assert section.index("The crew's own point") < section.index(MARK)
    assert "37 of the 368 passing runs" in section and "21 of the 24 failing runs" in section
    assert "scrap, rework" in section and "**An engineer stays in the loop:**" in section
    assert card.endswith("For engineers.\n")
    assert with_ethics(card, tmp_path) == card  # added once


def test_a_card_without_the_section_gets_one_before_intended_use(tmp_path):
    card = with_ethics(CARD.replace("## Ethical considerations\n- The crew's own point.\n\n",
                                    ""), _run(tmp_path))
    assert card.index("## Ethical considerations") < card.index("## Intended use")
    assert card.count("## Ethical considerations") == 1


def test_without_metrics_the_points_have_no_numbers(tmp_path):
    card = with_ethics(CARD, tmp_path)
    assert MARK in card and "[source: model_metrics.json]" not in card


def test_the_reference_card_makes_every_point_and_passes_its_checks():
    """The committed reference analysis: the points are in, and every number traces back."""
    card = (REFERENCE / "model_card.md").read_text(encoding="utf-8")
    assert MARK in card and "engineer stays in the loop" in card
    found = {c.name: c.status.value for c in check_outputs(REFERENCE, ["model_card.md"]).checks}
    assert set(found.values()) == {"PASS"}, found
