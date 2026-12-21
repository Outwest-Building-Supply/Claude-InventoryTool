-- PR #35 (2026-12-21): Rules UI plan, Phase 1. Rules audit log and the rules version on each planner run.
-- Written as a file only. NOT applied. Needs Graham's approval before it is applied to Supabase.
-- Until it is applied, scripts/nightly_publish.py still runs: it writes the planner_run row
-- without rules_source / rules_snapshot (one-line notice), and records latest_audit_id as null.
--
-- What is here:
--   rules_audit_log          one row per change to a rules_* row (insert / update / delete /
--                            revert), who made it, why, and the row before and after.
--                            Append-only. Written later by the Rules UI (Phase 2); nothing
--                            writes it yet.
--   planner_run.rules_source    'supabase' or 'csv': where that run's rules came from
--   planner_run.rules_snapshot  {"counts": {table: rows}, "latest_audit_id": id or null,
--                                "loaded_at": time}; counts only, never rule values
--   latest_planner_run, latest_good_planner_run  recreated so they show the two new
--                            columns (a view's "select *" column list is fixed when the view
--                            is created; new planner_run columns do not appear otherwise).
--                            Same definitions, security_invoker and comments; columns are
--                            only appended, so existing readers keep working.
--
-- Same rules as 20261218000000_planner_publish.sql: row level security on, no policies, so
-- there is no anon/authenticated access. Only service_role is granted (the project does not
-- grant service_role by default); it bypasses RLS.

create table public.rules_audit_log (
  id bigserial primary key,
  table_name text not null,
  rule_id text not null,
  action text not null,
  changed_by_email text not null,
  reason text,
  before_row jsonb,
  after_row jsonb,
  created_at timestamptz not null default now(),
  constraint rules_audit_log_action_chk check (action in ('insert', 'update', 'delete', 'revert'))
);
alter table public.rules_audit_log enable row level security;
create index rules_audit_log_table_rule_created_idx
  on public.rules_audit_log (table_name, rule_id, created_at desc);
create index rules_audit_log_created_idx on public.rules_audit_log (created_at desc);
comment on table public.rules_audit_log is 'Append-only history of changes to the public.rules_* tables (Rules UI). One row per change: table, rule_id, action, who, why, and the row before / after as JSON. max(id) is the rules version stamped on planner_run.rules_snapshot.';

alter table public.planner_run
  add column rules_source text,
  add column rules_snapshot jsonb,
  add constraint planner_run_rules_source_chk
    check (rules_source is null or rules_source in ('supabase', 'csv'));
comment on column public.planner_run.rules_source is 'Where this run read its rules: supabase (public.rules_*) or csv (rules/*.csv). Null for runs before PR #35.';
comment on column public.planner_run.rules_snapshot is 'Counts only: {"counts": {table: rows}, "latest_audit_id": max(rules_audit_log.id) or null, "loaded_at": time the rules were read}.';

-- Recreate the two views so they include the new columns (appended at the end).
create or replace view public.latest_planner_run with (security_invoker = true) as
  select * from public.planner_run
  order by started_at desc, id desc
  limit 1;
comment on view public.latest_planner_run is 'The most recent planner run, any status.';

create or replace view public.latest_good_planner_run with (security_invoker = true) as
  select * from public.latest_planner_run
  where status = 'passed';
comment on view public.latest_good_planner_run is 'The latest planner run, only if it passed. No row means there is no publishable run.';

-- Only service_role is granted; anon and authenticated get nothing. Append-only log.
grant select, insert on table public.rules_audit_log to service_role;
grant usage, select on sequence public.rules_audit_log_id_seq to service_role;
grant select on table public.latest_planner_run, public.latest_good_planner_run to service_role;
