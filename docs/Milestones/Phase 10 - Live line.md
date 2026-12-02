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
- **Railway:** the worker starts beside the app in the same service and is restarted if it stops. CI starts it at 20× speed for the E2E tests.
- `scripts/eval_live.py` replays a whole source offline through the line and the learner.

## After Ravid's first look (Dec 2)
Ravid tried PR #93 locally and found the pages unclear for an untrained user. Changed:
- **Line:**
  - every run is labeled with its number and placed by how far it is through its step (its line time)
  - a legend names every color and mark
  - the feed shows line time
  - "Latest finished runs" is in true time order (Plotly had put the failed runs last, as a separate category list)
  - a new "Line statistics" table: per line hour and in total, runs started and finished, failed, caught early, missed, false alarms, data alarms, model version
  - "Run an analysis" is in Admin only (developers)
- **Data:**
  - opens on all 590 sensors at once: "Sensors most often outside their usual range", split by runs that later failed or passed
  - the sensor stream opens on the worst sensor; the usual range is the boxplot rule (quartiles ± 1.5 IQR), because the median ± 3 robust SD band called sensors with two working levels out of range half the time
  - "How unusual each run is" replaced the heatmap
  - data alarms are counted one way everywhere: runs, this session
- **Model:**
  - "Failures caught by each step" is the share of all the session's failures, cumulative
  - the table shows all 4 candidates per step (RF or L1 logistic regression, trained on all runs or the latest 500) with their CV PR-AUC
- **Findings, for a line review:** the live model's own scores for the review's runs replace the analysis's train/test split. The line has no test period: each run is scored before its result. The run map is explained in words.
- **Ask Foresight:** three scopes: "The line now" (answers from a sheet of the line's current numbers, `foresight/live/facts.py`), "This review" and "All reviews". Line reviews are named "Line review N · runs X to Y" and every user sees them.
- **Admin:** what makes a session, fuller numbers per session, and any session's line statistics.
- **Supabase:** migration `20261203000000_live_line_times.sql` adds each run's line time (started, last step, finished).

## After Ravid's second look (Dec 2, evening)
Ravid asked to see the plan before any change; he approved all ten items. Changed:
- **Times:** every time on the pages is the viewer's clock time (the browser's time zone). "Line time" is gone from the pages; the line statistics count per clock hour (stored in UTC, shown in local time). The Line page still places a run inside its step by line time, out of sight.
- **Ask Foresight:** the answer shows as soon as it is ready (it used to show only after a full redraw, so the spinner seemed to vanish). The question bar keeps one key across scopes (a second bar showed for a moment, which also failed E2E test E7).
- **Data:**
  - the page keeps one snapshot of the line while you look; Refresh or another step reads it again (picking a sensor used to re-read the moving line, so the fleet chart changed)
  - the sensor shown is marked in the fleet chart (added if it isn't in the top 8), and clicking a bar picks that sensor
  - new "Raw data": one run step by step (when each step was measured, its sensors, the risk scored after it, any alarm, and when the final test's result was written, always later), and the latest runs' readings as stored, with the result empty until the final test
- **Model:**
  - the trend is on the latest 500 finished runs (about 30 failures), with the counts on hover
  - the challenger chart shows random guessing and says why scores jump
  - SYNTHETIC sessions shade the tool shifts built into the data and mark the hidden fault's sensors among the top sensors
  - "How it changed" (each review's model, window and result per step, and each step's alarm threshold over the reviews) and "Fixed settings"
- **Restart keeps the learning:** a reset can keep the model, its thresholds and every run it learned from (the default), or start from scratch. A kept model is first reviewed after 200 runs it scored live. A SYNTHETIC session always gets runs no earlier session had. Admin warns that a kept model on a second SECOM pass looks better than it is.
- **Admin:** "Run an analysis" became "Agents' review": the agents' analysis of the latest runs now, instead of waiting up to 30 minutes. The analysis on demand stays for developers at `/new`, in no menu (its tests and the E2E upload tests use it).
- **Findings and Ask:** the review list puts the line's reviews first, newest shown; older analyses are marked "Earlier".
- **Every page** has "How to read this page" behind the (i) next to its title.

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
- **A band that suits one sensor misleads on another:** a median-based band flagged two-level sensors as outliers half the time. The fleet view made it visible at once.
- **A page that re-reads a moving source on every click looks broken:** picking a sensor changed the chart next to it. Keep one snapshot while the viewer looks, and say how old it is.
- **Short windows of a rare event are noise:** 200 runs hold about 13 failures, so recall moved 8 points per failure. A longer window and the counts on hover show the trend.
- **Counts that look alike must count the same thing:** three "alarm" numbers (runs in a window, final-test failures, alarm events over the session) read as contradictions. Each page now counts runs, over the session, and says so.

## Next
- the deployed tests for the live pages
- deploy to `dev` and validate (Ravid), then the decision on Dec 5
