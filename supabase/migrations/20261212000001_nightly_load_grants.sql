-- Session 4 follow-up: let the nightly loader (service role) read and write its tables.
-- The project does not grant data privileges to service_role by default, so the
-- first manual run got HTTP 403 (42501) on load_night. Only service_role is
-- granted; anon and authenticated get nothing. RLS stays on; service_role bypasses it.

grant select, insert, update on table
  public.load_night,
  public.load_log
to service_role;

grant select, insert on table
  public.bistrack_sv893,
  public.bistrack_sv894,
  public.bistrack_sv846,
  public.bistrack_sv847,
  public.bistrack_sv837,
  public.bistrack_sv866
to service_role;

grant select on table public.latest_night, public.latest_good_night to service_role;

grant usage, select on sequence public.load_night_id_seq, public.load_log_id_seq to service_role;
