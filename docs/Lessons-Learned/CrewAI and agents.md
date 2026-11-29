---
date: 2026-11-29
area: CrewAI and agents
tags: [lesson, crewai, llm]
---
# CrewAI and agents

## What happened
Four crews (Data Analyst, Data Scientist, Investigation, Reporting) run inside one CrewAI Flow with a gate after each stage ([[ADR-002 Four-crew merged Flow]]). Every number is computed in Python first; the agents read fact sheets and write the reports ([[ADR-005 Tools compute, agents interpret]], [[ADR-013 Crews from YAML with fact sheets, mock LLM and output checks]]). A full analysis on Railway takes about 2.5 minutes and 25,500 tokens of gpt-4o-mini, under 1 US cent.

## What worked / what didn't
- **Worked: tools compute, agents interpret.** The reports never invent a metric, and 26 automatic checks (numbers, citations, labels, causal wording) pass on the reference run with no revisions.
- **Worked: a mock LLM.** CI, the Playwright tests and most of development ran without paying for a single token.
- **Didn't: letting agents search freely.** Free knowledge search gave different passages each run and invented section citations. Retrieval moved into code, and the passages are inserted into the prompt ([[ADR-019 Deterministic knowledge retrieval and inserted computed facts for crews]]).
- **Didn't: trusting the model's confidence.** The first real report rated a hypothesis "high" on weak evidence, and an early summary said "may be a contributing factor" with no basis. A confidence rubric and a causal-wording check fixed both ([[ADR-022 Structured investigation summary and a causal-wording check]]).
- **Didn't: CrewAI's defaults.** Tracing added about 15 seconds a crew ([[ADR-014 CrewAI tracing and telemetry off]]), and a Flow field named `resume` silently shadowed `Flow.resume()`, so Continue did nothing until it was renamed.
- **Cost leaks:** a run stopped at the features gate still paid for the Data Analyst crew, and token usage was first counted once per agent (2 to 3 times too high). Gates now run before the crews, and usage is read from the LLM instance.
- **Rules that are too strict also fail:** citation rules refused good answers (lists, a final citation line, cross-run summaries) until they were retuned on real chat logs.

## What I'd do differently
- Decide on day one which numbers come from code and which words come from the model, and write the output checks together with the first prompt, not after the first bad report.
- Put every gate before the crew that it protects, and log tokens per crew from the start.
- Read the framework's base classes before naming fields, and turn off what isn't needed (tracing, telemetry) before measuring speed.
- Tune guardrails on real questions and keep a control set of ordinary questions, so "safe" doesn't quietly become "useless".
