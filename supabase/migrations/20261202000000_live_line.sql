-- Phase 10: the live line (ADR-039). A session is one pass of a source (real SECOM, or
-- synthetic) through the simulated line, with its own models. The worker writes; the app reads.
-- Server-side only, like the run registry: RLS on with no policies, no client-role privileges
-- (the schema's default privileges already revoke them; repeated below for these tables).

create table foresight.live_sessions (
  session_id     bigserial primary key,
  environment    text not null,
  source         text not null,                 -- secom or synthetic
  status         text not null,                 -- running, paused, finished, stopped
  runs_per_minute real not null default 1,
  speed          real not null default 1,       -- line minutes per real minute
  line_minutes   real not null default 0,
  started_at     timestamptz not null default now(),
  finished_at    timestamptz,
  heartbeat_at   timestamptz,                   -- the worker writes it while it runs
  control        jsonb,                         -- a developer's request: pause, resume, speed
  summary        jsonb                          -- latest live metrics, model version, counts
);

create index live_sessions_environment_idx on foresight.live_sessions (environment, session_id desc);

-- one row per run on the line (in progress or finished)
create table foresight.live_runs (
  session_id     bigint not null references foresight.live_sessions on delete cascade,
  run_key        text not null,                 -- S0001 for SECOM row 1
  source_index   integer not null,
  origin_time    timestamptz,                   -- SECOM's own timestamp (real runs only)
  started_at     timestamptz not null,
  updated_at     timestamptz not null default now(),
  step           smallint not null default 0,   -- the last step measured
  status         text not null,                 -- running, testing (final test), done
  risk           real,                          -- the latest risk
  risks          jsonb not null default '{}'::jsonb,  -- step -> risk
  version        integer,                       -- the model version of the latest risk
  alarm_step     smallint,                      -- the first step that alarmed
  fail           boolean,                       -- null until the final test
  data_flags     jsonb not null default '[]'::jsonb,  -- live Data Contract findings
  primary key (session_id, run_key)
);

create index live_runs_status_idx on foresight.live_runs (session_id, status);
create index live_runs_updated_idx on foresight.live_runs (session_id, updated_at desc);

-- what each step measured: about 98 sensors a step, null where nothing was measured
create table foresight.live_measurements (
  session_id     bigint not null,
  run_key        text not null,
  step           smallint not null,
  measured_at    timestamptz not null default now(),
  sensor_values  jsonb not null,
  primary key (session_id, run_key, step),
  foreign key (session_id, run_key) references foresight.live_runs on delete cascade
);

-- every review: the challenger, the decision, the thresholds, the metrics and the shift report
create table foresight.live_reviews (
  session_id     bigint not null references foresight.live_sessions on delete cascade,
  review         integer not null,
  version        integer not null,
  promoted       boolean not null,
  reviewed_at    timestamptz not null default now(),
  labels         integer not null,
  fails          integer not null,
  record         jsonb not null,
  report         text,                          -- the agents' shift report (markdown)
  report_status  text,                          -- pending, done, failed, skipped
  primary key (session_id, review)
);

-- the feed: alarms, outcomes, reviews, data alarms, controls
create table foresight.live_events (
  event_id       bigserial primary key,
  session_id     bigint not null references foresight.live_sessions on delete cascade,
  at             timestamptz not null default now(),
  kind           text not null,
  run_key        text,
  detail         jsonb
);

create index live_events_session_idx on foresight.live_events (session_id, event_id desc);

alter table foresight.live_sessions enable row level security;
alter table foresight.live_runs enable row level security;
alter table foresight.live_measurements enable row level security;
alter table foresight.live_reviews enable row level security;
alter table foresight.live_events enable row level security;

do $$
declare
  client_role text;
begin
  foreach client_role in array array['anon', 'authenticated'] loop
    if exists (select 1 from pg_roles where rolname = client_role) then
      execute format('revoke all on all tables in schema foresight from %I', client_role);
      execute format('revoke all on all sequences in schema foresight from %I', client_role);
    end if;
  end loop;
end
$$;
