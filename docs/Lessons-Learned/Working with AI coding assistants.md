---
date: 2026-11-29
area: Working with AI coding assistants
tags: [lesson, ai-assistants, workflow]
---
# Working with AI coding assistants

## What happened
Foresight was built with AI coding assistants: GitHub Copilot CLI until Nov 20, then Claude Code. Every change went through a PR to `dev` with a self-review checklist and an AI code review; I merged only the PRs I named and approved every release to `main`. 88 PRs merged in 15 days (Nov 15 to 29).

## What worked / what didn't
- **Worked: clear standing rules.** One PR per change, merge only what I name, release only with my approval, update the vault after each phase, check the deployed tests after every deploy. Written once, they kept the pace fast without losing control.
- **Worked: AI code review.** It found real bugs: token usage counted 2 to 3 times, a finished run vanishing after a refresh, tests able to start paid runs on a deployed app, a timeout guard waiting on a slow database.
- **Worked: my own validation.** I caught what tests didn't: a green "done" tile next to a crew still working, swipes stuck on my phone, UTC times and technical wording, a wrong "1175 runs changed" count.
- **Didn't: speed without checks.** Git commands run in parallel with file edits put a commit on the wrong branch; parallel deletes and writes on one file raced. Git and file steps on one path now run one at a time.
- **Didn't: secrets near tools.** An error log printed a passcode, and a deploy log printed a database URL with its password. Both the passcode and the database password were changed; scripts now hide secrets in their output, logs redact URL passwords, and the assistant never prints or types a secret.
- **Windows details:** PowerShell added byte-order marks and mangled non-ASCII text, and the repo's CRLF line endings broke edits until they were handled explicitly.
- **AI voice for the demo:** a cloned voice and text-to-speech didn't sound like me, especially in Hebrew. I recorded the narration myself, and that worked best.

## What I'd do differently
- Write the working rules (PR flow, approvals, secrets, line endings) in the repo on day one, so every assistant and session starts from them.
- Ask the assistant for a plan before each phase, and check its claims (a deploy, a test, a number) against the real output.
- Keep validating as a user, on real devices, after every phase; that found the problems that mattered most to how the app feels.
