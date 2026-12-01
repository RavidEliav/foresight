---
date: 2026-11-29
area: Testing
tags: [lesson, testing, playwright, ci]
---
# Testing

## What happened
Four test gates ([[ADR-004 Test gates and Playwright E2E]]): CI (unit, integration, Streamlit AppTest and Playwright E2E against the local app with the mock LLM) on every PR, and smoke and deployed tests after every deploy to `dev` and `main`. By the end: 317 tests in CI, 14 E2E scenarios, a live retrieval evaluation (28 questions) and a live prompt-injection evaluation (23 attacks, 8 control questions).

## What worked / what didn't
- **Worked: E2E from the first phase.** Playwright caught broken pages that unit tests could not see, and its traces made CI failures debuggable.
- **Worked: shared, module-scoped runs** in the tests, instead of rebuilding the pipeline for every test.
- **Worked: evaluations as scripts** (`eval_retrieval.py`, `eval_injection.py`) with their results committed in [[Retrieval evaluation]] and [[Prompt injection evaluation]].
- **Didn't: "deployed" meaning "Railway says success".** E0 only runs against a deployed app, so the local suite passed while `dev`'s deployed tests failed. Checking the deployed-test run became part of every deploy.
- **Didn't: emulators standing in for devices.** Chromium's phone emulation scrolled a table fine; a real iPhone kept the swipe. A narrow desktop window showed none of the phone's problems.
- **Didn't: fixed waits and exact fits.** A 30-second wait that never ran out locally gave up on `main`; a layout that fit locally measured 730 px on CI's 730 px window. Tests now wait for state and leave a margin.
- **Flaky clicks:** a Streamlit expander sometimes missed its first click, so the test retries.
- **Live LLM tests vary:** the model refused a sentence in one run and wrote it in the next, so live checks run more than once.

## What I'd do differently
- Run the deployed tests on the first deploy, and treat their result, not the platform's status, as "live".
- Test on a real phone as soon as a phone view exists.
- Give every guard a control set from the start (ordinary questions that must still be answered).
- Keep a test-only way to sign in on `dev`, so the E2E tests can cover signed-in pages on the deployed app, not only locally.
