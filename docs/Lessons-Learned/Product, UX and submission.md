---
date: 2026-11-29
updated: 2026-12-10
area: Product, UX and submission
tags: [lesson, ux, streamlit, submission]
---
# Product, UX and submission

## What happened
After Phase 4 the app worked but looked like a developer's tool, so a design phase followed ([[ADR-017 Phase order after Phase 4 and the design direction]], [[ADR-021 Headline-first pages in a cleanroom design system]]), then step 8.10, "a real app, not a developer's project" ([[ADR-038 Runs are analyses with a number and plain names]]). Phase 9 produced the README, a narrated demo video in English and Hebrew, and 12 slides in both languages. In the last week a live line was tried on a branch and left for future development; `v1.2` was submitted on Dec 8.

## What worked / what didn't
- **Worked: headline first.** Every page opens with what it means, then the evidence. Plain names ("Analysis 12"), local times, and one screen per page with tabs inside cards ([[ADR-034 One screen per page with tabs inside cards and tables that wrap]]).
- **Worked: Streamlit for speed**, with care: `st.html` drops inline SVG, CSS aimed at elements Streamlit doesn't render does nothing, and swapping widgets (Play and Pause as two buttons) makes the page jump. One widget with a fixed key keeps the layout still.
- **Worked: honest limits on screen.** The app says the sensors are anonymized, the wafer is a simulation ([[ADR-030 Line Replay replays stored scores; the wafer is a labeled simulation]]), and the intervals are wide.
- **Didn't: background work and "done".** A stage marked done while its crew still worked showed a green tile next to "working"; the browser also sends stale values (a slider's old position), so code must tell an echo from a change.
- **Video:** the DevTools screencast gave 10 to 25 frames a second; recording the screen at 60 fps fixed the choppiness. A locked Windows screen records black. The first music sounded like a thriller; an upbeat track fit.
- **Slides:** Hebrew speaker notes in PowerPoint need right-to-left paragraphs, or English words and numbers shuffle the sentences; a CSS blur made every PDF page a picture (13 MB).
- **License:** MIT was picked in Phase 0 without much thought and replaced at the end with PolyForm Noncommercial, once I thought about what the app could become.
- **Worked: a released backup and a decision date.** The live line (Dec 1 to 5) was a big re-think late in the project. Because the finished version was released first as `v1.0` and Dec 5 was set as the day to choose, leaving the live line out was a small decision, not a crisis ([[ADR-040 The live line is future development, v1.0 is the submission]]).
- **Worked: one last pass over the requirements, item by item.** It found two gaps that weeks of features had missed: the model card's ethics didn't say what a false alarm costs, and the README didn't link to the slides.
- **Worked: measuring retrieval in CI.** A new sentence in the model card took Ask Foresight's top excerpt for "What should engineers do next?". The retrieval evaluation failed the PR, and rewording the sentence fixed it without lowering the bar.

## What I'd do differently
- Design the user's journey and the page look early, alongside the pipeline, instead of a design phase after the features.
- Choose the license deliberately on day one.
- Plan the demo script and the slides while building, so the features that show best are finished and polished first.
- Leave a few days between the final release and the deadline for recording, review and feedback.
- Check the work against the requirements at the end of every phase, not only before the submission.
- Try a big new direction only with time to finish it, or keep it on a branch from the start, as the live line was.
