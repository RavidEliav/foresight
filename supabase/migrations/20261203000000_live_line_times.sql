-- Phase 10: each run's line time (minutes since the session started) when it started, when it
-- was last measured and when its final test ended. The pages place a run inside its step by it,
-- and the line statistics count runs per line hour by it.

alter table foresight.live_runs
  add column if not exists started_line  real,
  add column if not exists step_line     real,
  add column if not exists finished_line real;
