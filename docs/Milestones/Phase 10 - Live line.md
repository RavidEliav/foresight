---
date: 2026-12-02
phase: 10
tags: [milestone, live]
---
# Phase 10: Live line (in progress)

Ravid's real goal, set on Dec 1:
- a live process with many runs in progress
- a failure risk mid-run, without the label
- models that keep learning
- pages that show the data flowing and the model improving

The batch version is the submission backup: release `v1.0`. Decision point Dec 5, submission Dec 8. See [[ADR-039 A live line with mid-run risk and continuous learning]].

## Delivered (on `feat/live-engine`)
- **`src/foresight/live/`:**
  - `process.py`: 6 simulated steps over SECOM's sensors in file order.
  - `line.py`: the line. Runs arrive about once a minute, and each step reveals only its own sensors. Pass/fail comes at the final test. The state is JSON.
  - `sources.py`: real SECOM in time order, and the SYNTHETIC source (built from SECOM's statistics, with a hidden fault).
  - `learner.py`:
    - control limits first, then a model per step
    - a challenger every 50 outcomes, promoted only if it beats the live model
    - alarm thresholds steered to 10% of runs
  - `checks.py`: the live Data Contract (missing sensors, values out of range), as data alarms.
  - `worker.py`: runs the line and the learner, writes every tick, and resumes after a restart. Developers control it.
    - After a review, it hands the latest 600 finished runs to the CrewAI analysis ("Line review N").
  - `store.py` and `store_local.py`: Supabase Postgres, or SQLite without it.
- **Supabase:** migration `20261202000000_live_line.sql`, with five `live_*` tables (RLS on, no client access).
- **Pages:**
  - Line (start page): the factory view, the headline tiles, the live feed and the latest results.
  - Data: the sensor stream with control limits, a heatmap of the latest runs and the data alarms.
  - Model: results over time, each challenger against the live model, caught by step, top sensors and the model per step.
  - Findings and Ask Foresight: the agents' latest review.
  - Admin: line controls, the analysis on demand, users and access, and activity.
- **Railway:** the worker starts beside the app in the same service and is restarted if it stops. CI starts it at 60× speed for the E2E tests.
- `scripts/eval_live.py` replays a whole source offline through the line and the learner.

## Results
On real SECOM, replayed offline (five versions of the learner):
- 12 to 16 of 96 failures caught at 8 to 13% alarms, about 1.5× random.
- About a third of the catches by step 2.
- Weak in the middle of the data, where the fail rate drifts.

On synthetic runs, the learning is clear: a live PR-AUC of about 0.35 to 0.39 by 650 runs, against about 0.06 at random.

## Issues found (lessons)
- **Alarm thresholds tuned on training scores drift away from live scores:** the line alarmed on 4 to 6% of runs instead of 10%. Thresholds per step also add up differently across steps than planned. A feedback loop on the share of runs that actually alarmed fixed the rate.
- **Data checks need SECOM's own tails:** "10 robust deviations" flagged half of all runs. The range seen in the finished runs, plus a margin, flags about 1 in 12, mostly SECOM's real missing blocks at step 6.
- **No database reachable from the office network:** a SQLite version of the store lets the line, the worker and the pages run locally and in tests.
- **Memory on the development PC:** the worker at 30×, the app, a replay and the test suite together ran out of memory. Run them one at a time.
- **A running Streamlit server keeps imported modules:** restart it after changing a page's helper modules.

## Next
- the synthetic ground truth on the Model page
- Ask Foresight with live queries
- the deployed tests for the live pages
- deploy to `dev` and validate (Ravid), then the decision on Dec 5
