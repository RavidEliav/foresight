---
date: 2026-12-05
status: accepted
tags: [decision, scope, submission]
---
# ADR-040 The live line is future development, v1.0 is the submission

## Context
- On Dec 1 Ravid re-thought the product as a **live line**: runs streaming through a simulated production line, a failure risk at every step before the result is known, and a model that keeps learning (Phase 10, ADR-039 on the branch `feat/live-engine`, draft PR #93).
- The version already built was kept as a backup: released to `main` on Dec 1 as v1.0 (#91), with the README, the slides and the demo video made for it.
- Dec 5 was the decision point between the two.
- On Dec 5 the live line ran locally and its CI passed, but:
  - **Against the course requirements:**
    - the Flow's results (validation summary, data insights, model comparison, model card) were only in the PDF, not on the pages
    - there was no run button with progress
    - the live model had no model card
    - it wasn't deployed to `dev` or `main`
  - **Deliverables:** the README, the slides and the video all describe v1.0.
  - **Open problems:** Admin's reset didn't reach the line, and the pages were slow to load and moved while redrawing.

## Options considered
1. **Finish the live line by Dec 8:** close the requirement gaps, deploy, then redo the README, the slides and the video. A lot of work in three days, with the risk of submitting something half-done.
2. **Submit v1.0:** it meets every requirement, it is deployed and tested on `main`, and its deliverables are done.

## Decision
Option 2 (Ravid, Dec 5). The submission is v1.0 on `main`, plus the YouTube links for the demo video (#92). The live line is **future development**: PR #93 is a draft and the branch `feat/live-engine` is kept; nothing of it is merged.

## Consequences
- `main` stays as released on Dec 1, plus the video links and this note.
- The last check against the requirements (Dec 5) added two small fixes: the model card's ethics points and a link to the slides in the README. So the version submitted is **`v1.2`** (#97): v1.0 plus those fixes, the video links and this note.
- The old analyses in Supabase stay: deleting them was planned only for the live line.
- **To pick the live line up later** (the list as of Dec 5):
  - **Requirement gaps:** show the Flow's results on the pages, add a run button with live progress, and write a model card for the live model.
  - **Open problems:** Admin's reset (the worker handles a reset; the request from the button is lost) and the pages' speed.
  - **Deploying:** `railway config apply` on `dev` (the worker runs beside the app), the Supabase migration, and the deployed tests for the live pages.
  - **Deliverables:** the README, the slides and the video.
- The live line's own notes (Phase 10, ADR-039) are on the branch.
