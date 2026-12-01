---
date: 2026-11-29
area: Product, UX and submission
tags: [lesson, ux, streamlit, submission]
---
# Product, UX and submission

## What happened
After Phase 4 the app worked but looked like a developer's tool, so a design phase followed ([[ADR-017 Phase order after Phase 4 and the design direction]], [[ADR-021 Headline-first pages in a cleanroom design system]]), then step 8.10, "a real app, not a developer's project" ([[ADR-038 Runs are analyses with a number and plain names]]). Phase 9 produced the README, a narrated demo video in English and Hebrew, and 12 slides in both languages.

## What worked / what didn't
- **Worked: headline first.** Every page opens with what it means, then the evidence. Plain names ("Analysis 12"), local times, and one screen per page with tabs inside cards ([[ADR-034 One screen per page with tabs inside cards and tables that wrap]]).
- **Worked: Streamlit for speed**, with care: `st.html` drops inline SVG, CSS aimed at elements Streamlit doesn't render does nothing, and swapping widgets (Play and Pause as two buttons) makes the page jump. One widget with a fixed key keeps the layout still.
- **Worked: honest limits on screen.** The app says the sensors are anonymized, the wafer is a simulation ([[ADR-030 Line Replay replays stored scores; the wafer is a labeled simulation]]), and the intervals are wide.
- **Didn't: background work and "done".** A stage marked done while its crew still worked showed a green tile next to "working"; the browser also sends stale values (a slider's old position), so code must tell an echo from a change.
- **Video:** the DevTools screencast gave 10 to 25 frames a second; recording the screen at 60 fps fixed the choppiness. A locked Windows screen records black. The first music sounded like a thriller; an upbeat track fit.
- **Slides:** Hebrew speaker notes in PowerPoint need right-to-left paragraphs, or English words and numbers shuffle the sentences; a CSS blur made every PDF page a picture (13 MB).
- **License:** MIT was picked in Phase 0 without much thought and replaced at the end with PolyForm Noncommercial, once I thought about what the app could become.

## What I'd do differently
- Design the user's journey and the page look early, alongside the pipeline, instead of a design phase after the features.
- Choose the license deliberately on day one.
- Plan the demo script and the slides while building, so the features that show best are finished and polished first.
- Leave a few days between the final release and the deadline for recording, review and feedback.
