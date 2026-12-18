-- PR #32 (2026-12-18): nightly planner compute and publish layer.
-- Written as a file only. NOT applied. Needs Graham's approval before it is applied to Supabase.
-- Until it is applied, scripts/nightly_publish.py prints "planner_run table missing,
-- skipping publish" and publishes nothing.
--
-- What is here:
--   planner_run              one row per nightly planner run (running / passed / failed),
--                            counts only
--   planner_minmax_rows      the planner min/max computed for that run, one row per
--                            (yard, item)
--   planner_order_lines      every line on the buyer sheets for that run, with its
--                            section (ready_po / ready_transfer / check / hold)
--   planner_sheet_artifacts  the files built for that run (.xlsx, summary page,
--                            planner data JSON) and where they sit in Storage
--   latest_planner_run       the most recent run, any status
--   latest_good_planner_run  the most recent run, only if it passed
--   Storage bucket planner-sheets (private)
--
-- Same rules as the nightly load (20261212000000_nightly_load.sql): row level
-- security is enabled on every table with no policies, so there is no
-- anon/authenticated access. The publisher writes with the service role key,
-- which bypasses RLS. The views use security_invoker, so they obey the same RLS.
-- Append-only: each run adds rows under a new run_id; nothing is ever deleted.
-- A run reads only public.latest_good_night (planner_run.night_id records which).

create table public.planner_run (
  id bigint generated always as identity primary key,
  night_id bigint not null references public.load_night (id),
  run_date date not null,
  started_at timestamptz not null default now(),
  finished_at timestamptz,
  status text not null default 'running',
  engine_mode text not null,
  github_run_id text,
  minmax_rows integer not null default 0,
  po_lines integer not null default 0,
  transfer_lines integer not null default 0,
  check_lines integer not null default 0,
  hold_lines integer not null default 0,
  sheet_count integer not null default 0,
  note text,
  constraint planner_run_status_chk check (status in ('running', 'passed', 'failed')),
  constraint planner_run_finished_chk check ((status = 'running') = (finished_at is null)),
  constraint planner_run_engine_mode_chk check (engine_mode in ('standalone_config', 'standalone_rules')),
  constraint planner_run_counts_chk check (minmax_rows >= 0 and po_lines >= 0 and transfer_lines >= 0
                                           and check_lines >= 0 and hold_lines >= 0 and sheet_count >= 0)
);
alter table public.planner_run enable row level security;
comment on table public.planner_run is 'One row per nightly planner run (scripts/nightly_publish.py) on latest_good_night. passed only when every row and file was published. Counts only; note holds the failed stage and error type / HTTP status, never row data.';

create table public.planner_minmax_rows (
  run_id bigint not null references public.planner_run (id),
  yard text not null,
  item_code text not null,
  min_qty numeric,
  max_qty numeric,
  stocked boolean,
  is_synthetic_hub boolean not null default false,
  category text,
  hub_group text,
  abc_class text,
  unit_cost numeric,
  sold_12m numeric,
  lead_time_days numeric,
  details jsonb not null default '{}'::jsonb,
  primary key (run_id, yard, item_code)
);
alter table public.planner_minmax_rows enable row level security;
create index planner_minmax_rows_run_yard_category_idx on public.planner_minmax_rows (run_id, yard, category);
create index planner_minmax_rows_run_abc_idx on public.planner_minmax_rows (run_id, abc_class);
comment on table public.planner_minmax_rows is 'The planner min/max of one planner_run (planner/planner_minmax.py, standalone engine), one row per yard and item. details holds the engine figures (role, hub, groups, plan per week, safety stock, lot).';

create table public.planner_order_lines (
  run_id bigint not null references public.planner_run (id),
  line_num integer not null,
  yard text not null,
  section text not null,
  buyer_sheet text,
  supplier_code text,
  item_code text not null,
  on_hand numeric,
  allocated numeric,
  on_order numeric,
  transfers_in numeric,
  transfers_out numeric,
  suggested_qty numeric,
  unit_cost numeric,
  ext_cost numeric,
  applied_rules text[] not null default '{}',
  flags text[] not null default '{}',
  explanation jsonb not null default '{}'::jsonb,
  primary key (run_id, line_num),
  constraint planner_order_lines_section_chk check (section in ('ready_po', 'ready_transfer', 'check', 'hold'))
);
alter table public.planner_order_lines enable row level security;
create index planner_order_lines_run_yard_section_idx on public.planner_order_lines (run_id, yard, section);
create index planner_order_lines_run_buyer_sheet_idx on public.planner_order_lines (run_id, buyer_sheet);
comment on table public.planner_order_lines is 'Every buyer-sheet line of one planner_run (planner/order_sheets.py), numbered from 1. explanation holds the suggestion status, reasons and check reasons.';

create table public.planner_sheet_artifacts (
  run_id bigint not null references public.planner_run (id),
  file_name text not null,
  artifact_type text not null,
  buyer_sheet text,
  storage_bucket text not null default 'planner-sheets',
  storage_path text not null,
  byte_size integer not null,
  sha256 text,
  created_at timestamptz not null default now(),
  primary key (run_id, file_name),
  constraint planner_sheet_artifacts_type_chk check (artifact_type in ('buyer_xlsx', 'summary_html', 'planner_data_json')),
  constraint planner_sheet_artifacts_size_chk check (byte_size >= 0)
);
alter table public.planner_sheet_artifacts enable row level security;
comment on table public.planner_sheet_artifacts is 'Files built by one planner_run, uploaded to the private Storage bucket planner-sheets at <run_date>/<run_id>/<file_name>.';

-- Private Storage bucket for the files. Guarded so this file also runs on a
-- plain Postgres with no storage schema (local checks).
do $$
begin
  if to_regclass('storage.buckets') is not null then
    insert into storage.buckets (id, name, public)
    values ('planner-sheets', 'planner-sheets', false)
    on conflict (id) do nothing;
  end if;
end $$;

-- The most recent planner run, whatever its status.
create view public.latest_planner_run with (security_invoker = true) as
  select * from public.planner_run
  order by started_at desc, id desc
  limit 1;
comment on view public.latest_planner_run is 'The most recent planner run, any status.';

-- The most recent planner run ONLY IF it passed. A running or failed latest run
-- gives no row; readers never fall back to an older run.
create view public.latest_good_planner_run with (security_invoker = true) as
  select * from public.latest_planner_run
  where status = 'passed';
comment on view public.latest_good_planner_run is 'The latest planner run, only if it passed. No row means there is no publishable run.';

-- Only service_role is granted; anon and authenticated get nothing.
grant select, insert, update on table public.planner_run to service_role;

grant select, insert on table
  public.planner_minmax_rows,
  public.planner_order_lines,
  public.planner_sheet_artifacts
to service_role;

grant select on table public.latest_planner_run, public.latest_good_planner_run to service_role;

grant usage, select on sequence public.planner_run_id_seq to service_role;
