-- Session 4 (2026-12-11): nightly BisTrack load tables.
-- Written as a file only. NOT applied. Needs Graham's approval before it is applied to Supabase.
-- Until it is applied, scripts/nightly_load.py prints "tables missing, skipping load" and loads nothing.
--
-- What is here:
--   load_night          one row per nightly run (running / passed / failed)
--   load_log            one row per SmartView pull in a night (counts only, never row data)
--   bistrack_sv<ID>     one staging table per SmartView: 893, 894, 846, 847, 837, 866
--   latest_good_night   the view the planner reads to find the data it may use
--
-- Row level security is enabled on every table with no policies, so there is no
-- anon/authenticated access (same as Session 5). The loader writes with the
-- service role key, which bypasses RLS. The views use security_invoker, so they
-- obey the same RLS and are not a way around it.
--
-- Staging table shape (decision for this session): every staging table is
--   night_id, row_num, data jsonb
-- and nothing else. data is one JSON object per BisTrack row, keyed by the real
-- BisTrack column header, values as text exactly as BisTrack sent them.
-- Why jsonb for all six, not typed columns:
--   - 846, 847 and 866 return JSON null today (filters not confirmed with Hugh),
--     and 894's column names are not recorded, so their columns are unknown.
--   - 893 and 837 columns are known (live probe 2026-12-11), but a header renamed
--     in BisTrack would break a typed insert every night. With jsonb the load still
--     works and load_log.column_names shows the change.
--   - One shape keeps the loader the same for all six views.
-- Known headers today (for reference; the planner reads them as data->>'Header'):
--   893: Branch ID, Branch Code, ProductID, Product Code, Stocked, StockLevelMin,
--        StockLevelMax, Main Supplier Code, Supplier Source, Yard Default Supplier Code,
--        Product Main Supplier Code, Product Deleted
--   837: OrderID, Transfer Number, Status Code, Status, From Branch Code, From Branch,
--        To Branch Code, To Branch, Issued, Line, ProductID, Product Code, Description,
--        Qty, Qty Delivered, Qty Per, Date Required, Date Issued, Created, Created By
-- Typed views (or typed tables) for 846, 847, 866 and 894 replace this once Hugh
-- confirms their filters and columns; that is a later migration.
--
-- Nothing is ever deleted by the loader. Each night adds rows under a new
-- night_id. Retention (how many nights to keep) is an open item.

create table public.load_night (
  id bigint generated always as identity primary key,
  run_date date not null default ((now() at time zone 'utc')::date),
  started_at timestamptz not null default now(),
  finished_at timestamptz,
  github_run_id text,
  status text not null default 'running',
  note text,
  constraint load_night_status_chk check (status in ('running', 'passed', 'failed')),
  constraint load_night_finished_chk check ((status = 'running') = (finished_at is null))
);
alter table public.load_night enable row level security;
comment on table public.load_night is 'One row per nightly BisTrack load (scripts/nightly_load.py). passed only if every SmartView pull was complete with rows and every insert succeeded. A night left running (job crashed) is never passed.';

create table public.load_log (
  id bigint generated always as identity primary key,
  night_id bigint not null references public.load_night (id),
  smartview_id integer not null,
  pulled_at timestamptz not null default now(),
  row_count integer not null default 0,
  total_count integer,
  pages integer not null default 0,
  complete boolean not null default false,
  column_names text[],
  status text not null,
  error text,
  constraint load_log_smartview_chk check (smartview_id in (893, 894, 846, 847, 837, 866)),
  constraint load_log_status_chk check (status in ('pass', 'fail')),
  constraint load_log_pass_chk check (status = 'fail' or (complete and row_count > 0 and error is null)),
  constraint load_log_night_sv_key unique (night_id, smartview_id)
);
alter table public.load_log enable row level security;
comment on table public.load_log is 'One row per SmartView pull in a night: row count, first-page TotalCount, pages, complete, column names and pass/fail. error holds the error type, HTTP status and code only, never row data.';

create table public.bistrack_sv893 (
  night_id bigint not null references public.load_night (id),
  row_num integer not null,
  data jsonb not null,
  primary key (night_id, row_num)
);
alter table public.bistrack_sv893 enable row level security;
comment on table public.bistrack_sv893 is 'SmartView 893 (Planner - MinMax Setup Check by Yard v1), one row per BisTrack row, data keyed by BisTrack header. Use only rows whose night_id is latest_good_night.id.';

create table public.bistrack_sv894 (
  night_id bigint not null references public.load_night (id),
  row_num integer not null,
  data jsonb not null,
  primary key (night_id, row_num)
);
alter table public.bistrack_sv894 enable row level security;
comment on table public.bistrack_sv894 is 'SmartView 894 (Planner - Item by Yard Summary v1), one row per BisTrack row, data keyed by BisTrack header (columns not yet recorded). Use only rows whose night_id is latest_good_night.id.';

create table public.bistrack_sv846 (
  night_id bigint not null references public.load_night (id),
  row_num integer not null,
  data jsonb not null,
  primary key (night_id, row_num)
);
alter table public.bistrack_sv846 enable row level security;
comment on table public.bistrack_sv846 is 'SmartView 846, data keyed by BisTrack header. Columns unknown: filters not confirmed with Hugh (returns JSON null today). Replaced by a typed shape once confirmed.';

create table public.bistrack_sv847 (
  night_id bigint not null references public.load_night (id),
  row_num integer not null,
  data jsonb not null,
  primary key (night_id, row_num)
);
alter table public.bistrack_sv847 enable row level security;
comment on table public.bistrack_sv847 is 'SmartView 847, data keyed by BisTrack header. Columns unknown: filters not confirmed with Hugh (returns JSON null today). Replaced by a typed shape once confirmed.';

create table public.bistrack_sv837 (
  night_id bigint not null references public.load_night (id),
  row_num integer not null,
  data jsonb not null,
  primary key (night_id, row_num)
);
alter table public.bistrack_sv837 enable row level security;
comment on table public.bistrack_sv837 is 'SmartView 837 (open transfers), one row per BisTrack row, data keyed by BisTrack header. Use only rows whose night_id is latest_good_night.id.';

create table public.bistrack_sv866 (
  night_id bigint not null references public.load_night (id),
  row_num integer not null,
  data jsonb not null,
  primary key (night_id, row_num)
);
alter table public.bistrack_sv866 enable row level security;
comment on table public.bistrack_sv866 is 'SmartView 866, data keyed by BisTrack header. Columns unknown: filters not confirmed with Hugh (returns JSON null today). Replaced by a typed shape once confirmed.';

-- The most recent night, whatever its status (for the run log and for checks).
create view public.latest_night with (security_invoker = true) as
  select * from public.load_night
  order by started_at desc, id desc
  limit 1;
comment on view public.latest_night is 'The most recent nightly load, any status.';

-- The planner reads this view to find the night it may use.
-- It returns the most recent night ONLY IF that night passed. If the most recent
-- night is running or failed, it returns no row, even when an older night passed.
-- RULE: the planner must refuse to run when this view returns no row. It must
-- never fall back to an older passed night or to a failed night's rows.
create view public.latest_good_night with (security_invoker = true) as
  select * from public.latest_night
  where status = 'passed';
comment on view public.latest_good_night is 'The latest night, only if it passed. No row means the planner must refuse to run.';
