---
date: 2026-12-02
status: accepted
tags: [decision, live, modeling, architecture]
---
# ADR-039 A live line with mid-run risk and continuous learning

## Context
On Dec 1 Ravid stopped to reassess. His goal was never a batch analysis of a finished dataset. He wanted an app that:
- takes data from a running process, with many runs in progress at different points
- gives a failure risk **mid-run**, from what has been measured so far, without the pass/fail label
- keeps learning as outcomes arrive: models, alarm settings and parameters improve
- shows all of it: data flowing in, what the data looks like, and the model improving

The submission deadline moved to Dec 8. The batch version was kept as the submission backup: GitHub release `v1.0`.

## Options considered
- **Data:** real SECOM replayed live, synthetic data only, or both.
  - Chosen: **real SECOM first, then synthetic**, labeled SYNTHETIC and never mixed with the real data, as the director asked ([[ADR-029 Synthetic scenarios change only the training period]]).
- **Process steps:** SECOM doesn't record when each sensor is measured.
  - Chosen: **6 simulated steps in file order** (99, 99, 98, 98, 98, 98 sensors), stated as a simulation on every page.
  - Rejected: sensor groups by correlation.
- **Mid-run model:**
  - Chosen: **one model per step**, using only the sensors measured so far.
  - Rejected: one model with missing later steps.
- **Learning:**
  - Chosen: **score first, learn later**, with a challenger every 50 outcomes, promoted only if it does at least as well as the live model on the latest runs.
  - Rejected: online updates.
- **Where it runs:**
  - Chosen: **a worker beside the app**, in the same Railway service with the same volume, restarted if it stops.
  - Rejected: a second service, or running only while someone watches.
- **The agents:**
  - Chosen: **the full CrewAI analysis of the latest finished runs after a review.**
  - Rejected: a separate shift-report crew, or an LLM call per alarm.

## Decision
- **The line** (`foresight.live.line`):
  - Runs arrive at random, 1 a minute by default, and each step takes about 2 minutes, so about 15 runs are in progress at once.
  - A run's pass/fail comes 3 minutes after its last step: the final test.
  - The line is deterministic for a seed, and its state is plain JSON.
- **The sources** (`foresight.live.sources`):
  - **Real SECOM:** the 1,567 real runs in time order.
  - **SYNTHETIC:** built from SECOM's medians, spreads, 30 principal components and missing-value patterns, with a slow drift and tool shifts.
    - A hidden fault in 3 sensors of step 2 and 2 of step 4 raises the chance of failing.
    - The fail rate is 6.6% and the missing rate 4.7% (SECOM: 6.6% and 4.5%).
    - The models are never told about the fault; `ground_truth` names its sensors.
  - When SECOM's pass ends, the line goes on with a synthetic session and new models.
- **The learner** (`foresight.live.learner`):
  - **Version 0:** control limits (median and MAD per sensor, no labels). Each run's risk is the share of its sensors so far outside the limits.
  - **From 100 finished runs with 6 failures:** a model per step. Each review chooses, per step and by time-ordered CV, a regularized random forest or an L1 logistic regression, trained on all history or the latest 500 runs, plus the out-of-limit share as an input.
  - **Every 50 outcomes, a review:**
    - The challenger is trained without the latest 200 runs and tested on them, against what the line scored live on the same runs.
    - It is promoted if it does at least as well (mean PR-AUC over the 6 steps).
  - **Alarms:**
    - A run alarms at the first step its risk crosses that step's threshold.
    - The thresholds are tuned to an alarm budget of 10% of runs. Every 25 runs, a feedback loop on the share of runs that actually alarmed steers them, with no labels needed.
- **The live Data Contract** (`foresight.live.checks`): a check on every step as it arrives.
  - It flags many usual sensors missing, or several sensors beyond their range.
  - A flagged step stops nothing: it is a data alarm on the run and in the feed. The run still trains the models, since SECOM's missing blocks are part of the real data. Keeping flagged runs out of training is a possible later change.
- **The worker** (`foresight.live.worker`):
  - It moves the line on by the time that passed times the speed, scores, checks and learns.
  - It writes each tick in one transaction: Supabase tables `live_sessions`, `live_runs`, `live_measurements`, `live_reviews`, `live_events`, or a SQLite file without Supabase, for local runs and tests.
  - It saves its state to the volume every 3 minutes and after every review, and carries on after a restart.
  - Developers pause, change the speed (×1 to ×60) and reset with a source, from Admin. A reset keeps the model and the runs it learned from by default (or starts from scratch); a kept model is first reviewed after 200 runs it scored live. A SYNTHETIC session always starts after the last synthetic run used.
- **The agents:**
  - After a review, with at least 300 finished runs and at most every 30 minutes (about 1 US cent each), the latest 600 finished runs go to the existing CrewAI Flow as an analysis named "Line review N".
  - That brings the Data Contract gate, the four crews, the cited engineering report and the chat index. Findings and Ask Foresight show it, to every user.
  - On Findings, a line review's runs are shown as the live model scored them, before each result was known, not with the analysis's own training and test periods: the line has no test period.
- **Ask Foresight, "The line now":** a short sheet of the line's current numbers (this session's totals, each line hour, failures caught by step, the model and its reviews, the latest alarms) is the only source. The same citation and refusal checks as for an analysis apply. The sheet writes every number out, so the answer never computes one.
- **Times:** the pages show clock times in the viewer's time zone. Each run also keeps its line time (migration `20261203000000_live_line_times.sql`), which places it inside its step on the Line page; the statistics count per clock hour.
- **Pages:** Line (start page), Data, Model, Findings, Ask Foresight, and Admin for developers.
  - Admin holds the line controls, the agents' review on demand, users and access, and activity. The analysis on demand (SECOM, a CSV or a scenario) stays at `/new` for developers, in no menu.
  - The batch pages' old addresses say where their content went.

## Consequences
- **Real SECOM, replayed offline through the whole line** (`scripts/eval_live.py`, 1,519 runs scored at every step, 96 failures):
  - 12 to 16 failures caught with alarms on 8 to 13% of runs: about 1.5 times better than alarming at random.
  - About a third of the catches by step 2.
  - The middle of the data barely gets caught (the fail rate drifts from 22% to 3% a month).
  - Learning on only the latest runs was chosen once in 30 reviews: drift here isn't fixed by a shorter memory.
  - The app shows this as it is.
- **Synthetic runs** (a pattern to learn): by about 650 runs, a live PR-AUC of about 0.35 to 0.39 (random about 0.06), recall about 50% and precision about 25%. Here the learning is clear.
- **Data alarms on real SECOM:** about 1 run in 12, mostly at step 6, where SECOM has blocks of missing values.
- **Costs:**
  - The worker shares the app's 8 GB (models of about 150 MB).
  - A full SECOM pass is about 10 MB in Postgres.
  - The agents' reviews cost at most about 50 cents a day at ×1.
- **Still to do:** deleting the old analyses from Supabase (after Dec 5, with a copy first).
