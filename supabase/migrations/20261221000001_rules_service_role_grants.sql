-- PR #36 follow-up (2026-12-21): let the dashboard's server key (service role) read and
-- change the 16 public.rules_* tables, and let the nightly publish read them.
--
-- The project does not grant data privileges to service_role by default, and the rules
-- table migrations granted nothing, so service_role got HTTP 403 (42501) on every
-- rules_* table. Only service_role is granted; anon and authenticated get nothing.
-- RLS stays on with no policies; service_role bypasses RLS. The browser never uses
-- this role: reads and edits go through the signed-in /api/rules routes.

grant select, insert, update, delete on table
  public.rules_email_routing,
  public.rules_history_merges,
  public.rules_hub_items,
  public.rules_item_skips,
  public.rules_item_weights,
  public.rules_jm_truck_factors,
  public.rules_minmax_overrides,
  public.rules_never_out,
  public.rules_notes_archive,
  public.rules_pack_sizes,
  public.rules_people,
  public.rules_storage_caps,
  public.rules_supplier_overrides,
  public.rules_vendor_minimums,
  public.rules_vendor_notes,
  public.rules_yards
to service_role;
