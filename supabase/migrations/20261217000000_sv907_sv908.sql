-- 2026-12-17: staging tables for BisTrack SmartViews 907 and 908 (Hugh's new read-only views).
-- Written as a file only. NOT applied. Needs Graham's approval.
-- Until it is applied, scripts/nightly_load.py pulls 907 and 908, prints
-- "sv907 table missing, skipped" (and the same for 908) and decides the night on
-- the original six views only. Nothing else changes.
--
-- What is here:
--   bistrack_sv907   SmartView 907 "Planner - Product Group by Item v1"
--                    (filter ProductCode ""; one row per product)
--   bistrack_sv908   SmartView 908 "Planner - Open Customer PO Lines v1"
--                    (filters Branch "", ProductCode "", Show "A": every open PO line
--                    with its "Customer PO" Y/N flag)
--   load_log_smartview_chk widened to allow 907 and 908 in load_log.
--   Grants for the loader (service_role), as in 20261212000001_nightly_load_grants.sql.
--
-- Same shape, RLS and comments as the Session 4 staging tables
-- (20261212000000_nightly_load.sql): night_id, row_num, data jsonb keyed by the
-- real BisTrack header, values as text exactly as BisTrack sent them. RLS on, no
-- policies: no anon/authenticated access; the loader writes with the service role.
--
-- 907 and 908 are OPTIONAL views: their pull never changes a night's pass/fail,
-- so latest_good_night does not change and is not recreated here. Because an
-- optional view can fail after some batches went in (nothing is ever deleted),
-- the planner uses its rows only when the view's load_log row for that night has
-- status 'pass' and row_count equal to the rows it reads; otherwise it treats the
-- dataset as missing for that night (planner/sheet.py optional_view_rows).
--
-- Headers Hugh named (to confirm from the read-only probe; the planner reads
-- them as data->>'Header' and looks each up by name):
--   907: ProductID, Product Code, Description, Product Group ID, Product Group,
--        group level 1/2/3 IDs and names (exact spellings not confirmed),
--        Product Type Code, Product Type, Special zz, Product Deleted
--   908: PO Number, Branch ID, Branch Code, Product Code, Open Qty, Open Qty Stock Units,
--        Linked Sales Order, Linked Order Type, Customer, Customer PO Ref,
--        Customer PO Reason, Customer PO (Y/N); there may be more.
--
-- The load_log check constraint is replaced in one statement (drop and add the
-- same name with 907 and 908 added). No table, row or data is dropped.

create table public.bistrack_sv907 (
  night_id bigint not null references public.load_night (id),
  row_num integer not null,
  data jsonb not null,
  primary key (night_id, row_num)
);
alter table public.bistrack_sv907 enable row level security;
comment on table public.bistrack_sv907 is 'SmartView 907 (Planner - Product Group by Item v1), one row per BisTrack row (one per product), data keyed by BisTrack header. Optional view: use only rows whose night_id is latest_good_night.id AND whose load_log row for that night passed with the same row count.';

create table public.bistrack_sv908 (
  night_id bigint not null references public.load_night (id),
  row_num integer not null,
  data jsonb not null,
  primary key (night_id, row_num)
);
alter table public.bistrack_sv908 enable row level security;
comment on table public.bistrack_sv908 is 'SmartView 908 (Planner - Open Customer PO Lines v1, Show A: every open PO line with its Customer PO flag), one row per BisTrack row, data keyed by BisTrack header. Optional view: use only rows whose night_id is latest_good_night.id AND whose load_log row for that night passed with the same row count.';

alter table public.load_log
  drop constraint load_log_smartview_chk,
  add constraint load_log_smartview_chk check (smartview_id in (893, 894, 846, 847, 837, 866, 907, 908));

grant select, insert on table
  public.bistrack_sv907,
  public.bistrack_sv908
to service_role;
