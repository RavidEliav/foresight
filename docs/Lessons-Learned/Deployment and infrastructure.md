---
date: 2026-11-29
area: Deployment and infrastructure
tags: [lesson, railway, supabase, deployment]
---
# Deployment and infrastructure

## What happened
One Railway project with two environments, `main` and `dev`, each deploying from its branch with the same variables ([[ADR-003 Railway main and dev with same variables]], [[ADR-007 Railway IaC instead of railway.toml]]), and one Supabase project per environment ([[ADR-026 Two Supabase projects, one Railway project with two environments]]). Every feature reached `main` through `dev` and a test gate.

## What worked / what didn't
- **Worked: `dev` before `main`.** Problems (a sign-in test, a full volume, slow process starts) showed up on `dev` or in its deployed tests, not in front of the instructor.
- **Worked: infrastructure as code.** `railway.toml` was being retired on Dec 1; the IaC file made the service, the volume and the variables reviewable. Railway fills in volume defaults (size, region) that the file must pin, or every plan shows drift.
- **Didn't: the volume as storage.** At 500 MB it filled (the embedding model cache took 167 MB, runs 12 to 36 MB each), and two runs died without being able to write their own error. Run files moved to Supabase ([[ADR-033 Run files and chat history in Supabase, stubs on the volume]]).
- **Didn't: the free memory limit.** A run was killed at 1,009 MB of a 1 GB limit; the Hobby plan (8 GB) and Phase 7's measurements fixed it ([[ADR-025 Measure first, then speed up without changing any result]]).
- **Secrets on Windows:** PowerShell piped every secret with a byte-order mark, the database URL stopped parsing, and the driver's error printed the URL, password included, into a deploy log. Secrets are now written as exact bytes, and logs redact URL passwords.
- **Misleading errors:** a wrong database password showed as "unreachable" in the app; only Supabase's pooler logs said "password authentication failed".
- **Defaults that cost time:** the first Supabase projects were in Tokyo (the dashboard default) while Railway runs in Virginia; Railway's "redeploy" reuses the old variables and start command; merges didn't deploy until the Railway GitHub App was installed.
- **The office network** blocks Postgres (5432) and SSH (22), so migrations run in Railway's pre-deploy step and checks go over HTTPS.
- **Sign-in:** the work Google account can't complete OAuth (most likely company policy), so a personal Gmail account owns the OAuth app ([[ADR-032 Google sign-in with emailed approval and two roles]]).

## What I'd do differently
- Put anything that grows (runs, chat history, files) in a database or object storage from the first deploy, not on a small volume.
- Check region, plan limits and memory before the first real run, and measure memory early.
- Treat every error message that hides the real cause as a bug, and redact secrets in logs before the first deploy.
- Set secrets from a script that writes exact bytes, never through a shell pipe.
