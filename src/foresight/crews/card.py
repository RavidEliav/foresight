"""The model card's ethics points that every card must make, added in code after the Data
Scientist crew writes it (requirements §10): what a false alarm and a missed failure cost, with
this run's own numbers, and that an engineer stays in the loop. The crew writes the rest; these
bullets don't depend on the LLM, so no card can leave them out."""

from __future__ import annotations

import json
from pathlib import Path

ETHICS = "## Ethical considerations"
MARK = "**False alarms:**"  # present once the points were added (the step runs once per card)


def ethics_points(run_dir: Path) -> str:
    """The bullets, with the test period's counts from model_metrics.json."""
    path = run_dir / "model_metrics.json"
    cm = json.loads(path.read_text(encoding="utf-8")).get("confusion_matrix", {}) \
        if path.exists() else {}
    fp, tn, fn, tp = (cm.get(k) for k in ("fp", "tn", "fn", "tp"))
    counts = None not in (fp, tn, fn, tp)
    false_alarms = (f"{fp} of the {fp + tn} passing runs in the test period alarmed. "
                    if counts else "")
    missed = (f"{fn} of the {fn + tp} failing runs in the test period didn't alarm. "
              if counts else "")
    source = " [source: model_metrics.json]" if counts else ""
    return (
        f"- {MARK} {false_alarms}Acting on an alarm without a check means unnecessary scrap, "
        f"rework or held lots, so an alarm is a reason to look at a run, not to scrap it."
        f"{source}\n"
        f"- **Missed failures:** {missed}The model doesn't replace the final test or the usual "
        f"inspections; a failing run it misses can still reach a customer.{source}\n"
        # worded apart from "what should engineers do next?" (the report's next steps answer
        # that; the retrieval evaluation checks it)
        "- **An engineer stays in the loop:** the model only ranks runs for review. A person "
        "checks every alarm before any action; no run is scrapped, held or released on the "
        "model's score alone.\n")


def with_ethics(card: str, run_dir: Path) -> str:
    """The card with the fixed points at the end of its Ethical considerations section (the
    section is added before Intended use, or at the end, if the crew left it out)."""
    if MARK in card:
        return card
    points = ethics_points(run_dir)
    lines = card.rstrip("\n").split("\n")
    start = next((i for i, line in enumerate(lines) if line.strip() == ETHICS), None)
    block = points.rstrip("\n").split("\n")
    if start is None:  # no section: add it before Intended use, else at the end
        at = next((i for i, line in enumerate(lines) if line.startswith("## Intended use")),
                  None)
        if at is None:
            return "\n".join([*lines, "", ETHICS, *block]) + "\n"
        return "\n".join([*lines[:at], ETHICS, *block, "", *lines[at:]]) + "\n"
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")),
               len(lines))
    while end > start + 1 and not lines[end - 1].strip():  # after the section's last line
        end -= 1
    return "\n".join([*lines[:end], *block, *lines[end:]]).rstrip("\n") + "\n"
