"""Phase 10: the live line offline. Replays every SECOM run through the line and the learner as
fast as the computer allows, and writes each review (model version, metrics) to JSON.

    python scripts/eval_live.py [--out runs/live-eval.json] [--trees 200]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from foresight.data.secom import load_raw  # noqa: E402
from foresight.live.learner import LearnConfig, Learner  # noqa: E402
from foresight.live.line import Line  # noqa: E402
from foresight.live.sources import SecomReplay, SyntheticSource  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "runs" / "live-eval.json")
    parser.add_argument("--trees", type=int, default=200)
    parser.add_argument("--source", choices=["secom", "synthetic"], default="secom")
    parser.add_argument("--runs", type=int, default=1500, help="synthetic runs to replay")
    args = parser.parse_args()
    raw = load_raw(ROOT / "data" / "raw")
    source = SecomReplay(raw) if args.source == "secom" else SyntheticSource(raw, n=args.runs)
    line, learner = Line(source), Learner(LearnConfig(trees=args.trees))
    began = time.time()
    while not line.finished:
        for event in line.advance(10):
            if event.kind == "step":
                learner.on_step(event.key, event.step, event.values)
            elif event.kind == "outcome":
                review = learner.on_outcome(event.key, bool(event.fail))
                if review:
                    m = review["metrics"]
                    print(f"review {review['review']:>2} at {review['labels']:>4} runs: "
                          f"v{review['version']} {'promoted' if review['promoted'] else 'kept    '}"
                          f" challenger {review['challenger_pr_auc']} vs live "
                          f"{review['champion_pr_auc']} | live recall {m.get('recall')} "
                          f"precision {m.get('precision')} on {m.get('runs')} runs "
                          f"({time.time() - began:.0f} s)", flush=True)
    result = {"source": args.source, "reviews": learner.reviews,
              "ground_truth": getattr(source, "ground_truth", None),
              "final": learner.metrics(len(learner.outcomes)),
              "line_minutes": round(line.clock, 1)}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    learner.table().to_csv(args.out.with_suffix(".csv"), index=False)
    print(json.dumps(result["final"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
