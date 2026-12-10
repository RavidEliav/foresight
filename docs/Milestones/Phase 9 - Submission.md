---
date: 2026-11-27
updated: 2026-12-10
phase: 9
tags: [milestone, submission]
---
# Phase 9: Submission (done)

Ravid's order: the README, then the demo video, then the slides (10 to 12). Submitted on Dec 8 (first planned for Dec 4) and presented on Dec 9.

## README (#84)
- A showcase in the Foresight look:
  - the sign-in wordmark as a banner, and themed badges
  - New analysis with its fourth stage running as the main picture
  - every page in the menu's order, two per row, and four phone views in one row
  - the pipeline, RAG, deployment and results drawn as images (GitHub strips CSS)
- The long sections moved word for word to [[Technical reference]].
- How the pictures are made:
  - `scripts/take_screenshots.py` takes the screenshots: the local app with the real LLM, Trends after three real analyses, and the sign-in page of `main`.
  - `scripts/readme_art.py` draws the diagrams from the app's own CSS.
  - `FORESIGHT_LOCAL_NAME` names the local developer ("Hi, Ravid").

## Demo video
- `scripts/record_demo.py`: about 4 minutes at 1920x1080 and 60 fps, narrated in Ravid's voice. Three versions go to `Videos/`: `Foresight demo.mp4` (English), `Foresight demo (Hebrew).mp4` and `Foresight demo (no narration).mp4` (music only, to talk over). None is in the repo; English and Hebrew are on YouTube, unlisted: https://youtu.be/lTaBJutycHg and https://youtu.be/Otx33dST_yw. Slide 12 has a QR code for each language's video, and the PDFs link the video's picture to it.
- **What it shows, in order:**
  1. title cards: the intro, the challenge (SECOM in numbers) and how it works
  2. the sign-in page of `main`
  3. one take through the live app (`main`):
     - a real SECOM analysis, fast-forwarded to 18 seconds; the badge shows the real time
     - Data quality and Data insights
     - Model: all four chart tabs (risk scores, important sensors, alarms vs outcomes, precision-recall)
     - Findings: the anomalies and run map, the map's 3D view (the camera glides to the points), the simulated wafer
     - Line replay at 3 runs/s to the end of the test period, shown 10 times faster
     - Trends, and a real question on Ask Foresight
  4. title cards: RAG, the phone, deployment, the results and the links
- **Recorded on `main`** (Nov 29, `--live --cdp`): Google blocks sign-in in a browser the script starts, so Ravid starts Chrome himself (its own profile, with a debugging port), signs in, and the script connects to that window. The sign-in screen is recorded in a second, signed-out window. The analysis it runs (Analysis 16) stays in `main`'s history. The first version was recorded on a local app, since the script couldn't sign in.
- **How it is recorded:**
  - Chrome runs full screen on the second monitor, and ffmpeg records that screen at 60 fps (Desktop Duplication, `ddagrab`). The first version used the DevTools screencast, which gave 10 to 25 frames a second and looked choppy. A magenta corner, shown and removed at the start of each clip, lines the recording up with the script's clock.
  - Windows must stay unlocked: while it is locked the screen capture is black.
  - The effects are drawn in the page: a glowing cursor that glides at every frame, click ripples, numbered captions, smooth zooms (a CSS transform; CSS `zoom` cuts Plotly charts) and the fast-forward badges.
  - The title cards are animated HTML pages.
  - ffmpeg adds the dissolves and a progress line.
- **The narration** (`NARRATION`, `NARRATION_HE`): a line a scene, made before the recording so each scene waits for its line. Both languages share one recording: a scene waits for the longer of its two lines, and each language gets its own mix.
  - Ravid recorded both narrations: Hebrew as one reading with 2-second pauses (`voice-lines-he.m4a`, cut into lines automatically), English as one file a line (`voice-en-NN.m4a`). A `voice-<lang>-NN` file replaces a line. Each line is cut to its own sounds, so breaths and clicks around it are left out.
  - Tried first and dropped: a clone of his voice (Chatterbox, `scripts/demo_voice.py`), whose Hebrew needed forced vowel marks for his name, 590 and English names, and which ran on into noise after some sentences; and OpenAI's text to speech, which sounded wrong in Hebrew. The script can still make either.
- **The music** (`scripts/demo_music.py`): composed in numpy at 118 BPM, a four-chord loop with drums, bass, a plucked arpeggio and a lead. Its energy follows the video (lifts during the fast-forwards and the closing cards) and it dips 10 dB under the voice. The mix is about -17 LUFS. The first version, a slow ambient pad, sounded like a thriller.
- **Cost:** about 2 US cents of OpenAI per recording. The real recording takes about 15 minutes.
- **To share by email:** a 30 fps copy at CRF 26 is about 17 MB a version, and looks the same.

## Slides
- `scripts/make_slides.py`: 12 slides, 16:9, in English and Hebrew (right to left, in Heebo). Each slide is an HTML page in the app's look: its CSS, the wordmark, the README's art and screenshots, line icons. Chrome renders them.
- **The outline** follows the course's suggestion:
  1. title
  2. the business problem (failures found at the final test, too late)
  3. SECOM and its challenges
  4. the solution
  5. architecture
  6. workflow
  7. trust by design (Data Contract, 26 checks, cited evidence)
  8. data insights
  9. model results
  10. investigation and Ask
  11. limitations, ethics and next steps
  12. the demo, with QR codes for the live app and GitHub
- **The numbers:**
  - The results are the README's reference analysis: 5 of 24 caught with 40 alarms, 12.5% precision, PR-AUC 0.085 vs 0.061, 26 of 26 checks, 86% top-1 retrieval.
  - The data facts were recomputed from the raw SECOM files: 4.5% of values missing, 116 constant sensors, three months.
- **The outputs, in `docs/Presentation/`:**
  - `Foresight slides.pdf` and `Foresight slides (Hebrew).pdf`: for the submission and for reading.
  - `Speaker notes.md`: about 30 to 40 seconds a slide, about 7 minutes without the video. Ravid chose the shorter talk until the time slot is known.
  - The `.pptx` files: the slides as pictures with the speaker notes, and the demo video of their language embedded on slide 12 (a click plays it). They are about 75 MB each, so they are not committed (`.gitignore`); run the script to make them.
- **Gotchas:**
  - Hebrew notes in PowerPoint need right-to-left paragraphs (`rtl="1"`, aligned right, `lang="he-IL"`). Without them, English words and numbers shuffled the sentences.
  - A blur filter on the background glows made Chrome rasterize every PDF page (13 MB); plain radial gradients halved it.
  - A file open in PowerPoint or a PDF viewer can't be overwritten: close it before rebuilding.

## License
- MIT was replaced by **PolyForm Noncommercial 1.0.0** (the standard text, with a `Required Notice:` copyright line on top). The code can be read, run and changed for study, research and other noncommercial uses; commercial use needs Ravid's written permission. The repo stays public, for the graders and the slides' QR code.
- MIT can't be taken back from copies made while it applied (no forks existed when it changed).

## Release (#88)
- Released to `main` on Nov 29 as a merge commit (3666170): the README, the video and slide scripts, the slides and the license. No app code changed. CI and the deployed tests passed on `dev` and on `main`.

## Vault close-out
- **Lessons learned**, one note an area in `Lessons-Learned/`: [[CrewAI and agents]] · [[Data and modeling]] · [[Deployment and infrastructure]] · [[Testing]] · [[Working with AI coding assistants]] · [[Product, UX and submission]].
- **Final copies** of the reference analysis, so Obsidian can show them: `Model/` (model card, evaluation report) and `Results/` (engineering report, insights, investigation, and the 10 charts in `Results/figures/`). The working files stay in `artifacts/reference/`.
- The video's links (YouTube, unlisted) are in the README, Home and slide 12 (#92).

## The submission version (Dec 5)
- From Dec 1 a **live line** was built on a branch (Phase 10), with this version kept as the backup and released as `v1.0` (#91). On Dec 5 Ravid chose to submit `v1.0` and leave the live line for future development: [[ADR-040 The live line is future development, v1.0 is the submission]].
- **The last check against the requirements** (Dec 5) found two small things, both fixed:
  - **The model card's ethics** didn't name what a false alarm costs (scrap, rework) or that an engineer stays in the loop. These points are now added in code after the crew writes the card (`foresight/crews/card.py`), with the run's own counts. The first wording ("an engineer checks each alarm and decides what to do") took Ask Foresight's top excerpt for "What should engineers do next?" away from the report's next steps; the retrieval evaluation in CI caught it, and the reworded point keeps its measured values (hit@1 0.857, hit@4 0.929, MRR 0.893). The reference analysis's card has them; its 26 checks still pass, and its chat index was rebuilt (103 chunks). No other file of the analysis changed, and neither the video nor the slides show the card.
  - **The README** had no link to the slides; it now has one at the top and under Documentation.
- **Released** to `main` on Dec 5 as #97 (merge commit e1b3369) and tagged **`v1.2` "submission"**, the latest release, with both slide PDFs. CI and the deployed tests passed on `dev` and on `main`, and the two hold the same code. (`v1.1`, earlier that day, was the video links and ADR-040.)

## Requirements check (Dec 5 to Dec 8)
- Every item of the course's acceptance checklist passes on `main`:
  - the Flow (11 steps and a failure step) and its four crews (3, 3, 3 and 2 agents)
  - the 8 official artifacts and the rest of the reference analysis
  - the model card's 6 sections, with the ethics points
  - the report's 6 sections and its 26 of 26 checks; the investigation's facts, assumptions and hypotheses
  - reproducibility: seed 42, temperature 0, Python 3.11, every package pinned, and the run manifest
  - both Railway environments answer; the test gates and branch protection (`main` requires `test` and `deployed`, `dev` requires `test`); the E2E tests E0 to E9
  - the README's links to the apps, the videos and the slides all open
- One difference from the requirements' wording: test E4 expected a "Run pipeline" passcode. The app uses Google sign-in with approved accounts instead ([[ADR-032 Google sign-in with emailed approval and two roles]]); the tests check that a signed-out visitor sees only the sign-in page and that a forged approval link does nothing.
- **The Railway variables (Dec 8)**, compared by fingerprint (names and short hashes, never the values):
  - `main` and `dev` share every variable except `SUPABASE_DB_URL` and `SUPABASE_SECRET_KEY`, which differ by design: one Supabase project an environment ([[ADR-026 Two Supabase projects, one Railway project with two environments]]).
  - The secrets still start with the byte-order mark PowerShell added on Nov 21. The app strips it at startup (`_clean_environment` in `foresight/settings.py`).
  - `RUN_PASSCODE` was left over from before Google sign-in, and nothing read it. It was removed from both environments on Dec 10, without a redeploy.

## Submission and close-out
- **Dec 8, the submission**, sent on Slack:
  - the repository and the release `v1.2`
  - the live app on `main` and `dev`
  - the slides: to view on GitHub, and to download from the release
  - the two videos
- **Dec 9:** the presentation.
- **Dec 10, the close-out:**
  - the vault was backed up to `main` as a merge commit
  - only notes changed: the app's code on `main` is still that of `v1.2`, and `v1.2 "submission"` stays the latest release
- **What stays open:**
  - the live line, parked as draft PR #93 on `feat/live-engine` ([[ADR-040 The live line is future development, v1.0 is the submission]])
  - the ideas for after the submission: asking by voice, an MCP server of Foresight's tools, and a light mode ([[ADR-017 Phase order after Phase 4 and the design direction]])
