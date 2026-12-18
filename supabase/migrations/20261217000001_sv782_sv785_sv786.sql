-- SmartViews 782 (stock), 785 (demand) and 786 (lead time): self-refreshing
-- min/max data inputs from Max's refresh.py / rebuild_data.py (2026-12-17).
--
-- Written as a file only. NOT applied. Needs Graham's approval before it is
-- applied to Supabase.
--
-- Additive only: adds three staging tables and extends load_log's smartview_id
-- check. Does NOT touch load_night, latest_good_night, or any existing table.
-- Optional views: scripts/nightly_load.py pulls them after the six core views
-- and never fails the night if their tables are missing or if a pull fails.

create table public.bistrack_sv782 (
  night_id bigint not null references public.load_night (id),
  row_num integer not null,
  data jsonb not null,
  primary key (night_id, row_num)
);
alter table public.bistrack_sv782 enable row level security;
comment on table public.bistrack_sv782 is 'SmartView 782 (Planner stock snapshot for rebuild_minmax_data), one row per BisTrack row, data keyed by BisTrack header. Optional view: use only rows whose night_id is latest_good_night.id AND whose load_log row for that night passed with the same row count.';

create table public.bistrack_sv785 (
  night_id bigint not null references public.load_night (id),
  row_num integer not null,
  data jsonb not null,
  primary key (night_id, row_num)
);
alter table public.bistrack_sv785 enable row level security;
comment on table public.bistrack_sv785 is 'SmartView 785 (Planner 52-week and 24-month demand for rebuild_minmax_data), one row per BisTrack row, data keyed by BisTrack header. Optional view: use only rows whose night_id is latest_good_night.id AND whose load_log row for that night passed with the same row count.';

create table public.bistrack_sv786 (
  night_id bigint not null references public.load_night (id),
  row_num integer not null,
  data jsonb not null,
  primary key (night_id, row_num)
);
alter table public.bistrack_sv786 enable row level security;
comment on table public.bistrack_sv786 is 'SmartView 786 (Planner ASAP PO lead-time history for rebuild_minmax_data), one row per BisTrack row, data keyed by BisTrack header. Optional view: use only rows whose night_id is latest_good_night.id AND whose load_log row for that night passed with the same row count.';

alter table public.load_log
  drop constraint load_log_smartview_chk,
  add constraint load_log_smartview_chk check (smartview_id in (782, 785, 786, 893, 894, 846, 847, 837, 866, 907, 908));

grant select, insert on table
  public.bistrack_sv782,
  public.bistrack_sv785,
  public.bistrack_sv786
to service_role;
