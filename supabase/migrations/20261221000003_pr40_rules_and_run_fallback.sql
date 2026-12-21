-- PR #40 (2026-12-21): dashboard fallback to the last passed run, and Max's 2026-12-21 rules follow-up.
-- Written as a file only. NOT applied. Needs Graham's approval before it is applied to Supabase.
-- Apply after 20261221000002_rules_delta_max_dec21.sql (file order): the rules data below is generated
-- on top of it, and the seed and every earlier rules delta stay frozen (pinned by sha256 in
-- scripts/build_rules_seed.py).
--
-- 1. public.latest_good_planner_run: the most recent PASSED run. Before, it was the latest run only if
--    that run passed, so one failed night (a blocked buyer sheet, PR #39) blanked the dashboard. The
--    column list is unchanged (select * from planner_run, as in 20261221000000); security_invoker,
--    the comment and the service_role grant are kept. latest_planner_run is unchanged: the dashboard
--    reads it to show a warning when the newest run failed.
-- 2. Rules data (generated between the BEGIN/END markers by scripts/build_rules_seed.py):
--    - minmax_overrides MM0665..MM0669 retired: the five CertainTeed GJ hub defaults (0/0). Max
--      2026-12-21: CertainTeed is stocked at Montrose only and Grand Junction stays 0/0 through
--      hub_items HB0048 / HB0049 / HB0050 (enforced in planner/planner_minmax.py).
--    - vendor_minimums VM0036 (G-P full truck): 14 bunks per truck, any mix of 1/2" and 5/8" bunks
--      (replaces 560 sheets).

create or replace view public.latest_good_planner_run with (security_invoker = true) as
  select * from public.planner_run
  where status = 'passed'
  order by started_at desc, id desc
  limit 1;
comment on view public.latest_good_planner_run is 'The most recent planner run that passed. Never blank because a newer run failed; no row means no run has passed yet.';
grant select on table public.latest_good_planner_run to service_role;

-- BEGIN GENERATED DATA (scripts/build_rules_seed.py; do not edit by hand)
-- rules/email_routing.csv: 104 rows (0 inserted, 0 updated, 0 deleted)

-- rules/history_merges.csv: 118 rows (0 inserted, 0 updated, 0 deleted)

-- rules/hub_items.csv: 106 rows (0 inserted, 0 updated, 0 deleted)

-- rules/item_skips.csv: 448 rows (0 inserted, 0 updated, 0 deleted)

-- rules/item_weights.csv: 22 rows (0 inserted, 0 updated, 0 deleted)

-- rules/jm_truck_factors.csv: 330 rows (0 inserted, 0 updated, 0 deleted)

-- rules/minmax_overrides.csv: 682 rows (0 inserted, 5 updated, 0 deleted)
update public.rules_minmax_overrides set status = 'retired', notes = 'GJ hub default (Max 12/7 method: min = 1 month, max = 2 months of company usage). Buyer decisions in minmax win over these. | Max 2026-12-21 (PR #40): retired. CertainTeed is stocked at Montrose only; Grand Junction stays 0/0 through HB0048 / HB0049 (stocked_at_one_yard, Montrose) and HB0050 (transfer from Montrose), enforced in planner/planner_minmax.py, so this GJ hub default row is not needed and no longer puts the item on the GJ hub sheet.', decision_ref = 'Max 2026-12-21 Q6' where rule_id = 'MM0665';
update public.rules_minmax_overrides set status = 'retired', notes = 'GJ hub default (Max 12/7 method: min = 1 month, max = 2 months of company usage). Buyer decisions in minmax win over these. | Max 2026-12-21 (PR #40): retired. CertainTeed is stocked at Montrose only; Grand Junction stays 0/0 through HB0048 / HB0049 (stocked_at_one_yard, Montrose) and HB0050 (transfer from Montrose), enforced in planner/planner_minmax.py, so this GJ hub default row is not needed and no longer puts the item on the GJ hub sheet.', decision_ref = 'Max 2026-12-21 Q6' where rule_id = 'MM0666';
update public.rules_minmax_overrides set status = 'retired', notes = 'GJ hub default (Max 12/7 method: min = 1 month, max = 2 months of company usage). Buyer decisions in minmax win over these. | Max 2026-12-21 (PR #40): retired. CertainTeed is stocked at Montrose only; Grand Junction stays 0/0 through HB0048 / HB0049 (stocked_at_one_yard, Montrose) and HB0050 (transfer from Montrose), enforced in planner/planner_minmax.py, so this GJ hub default row is not needed and no longer puts the item on the GJ hub sheet.', decision_ref = 'Max 2026-12-21 Q6' where rule_id = 'MM0667';
update public.rules_minmax_overrides set status = 'retired', notes = 'GJ hub default (Max 12/7 method: min = 1 month, max = 2 months of company usage). Buyer decisions in minmax win over these. | Max 2026-12-21 (PR #40): retired. CertainTeed is stocked at Montrose only; Grand Junction stays 0/0 through HB0048 / HB0049 (stocked_at_one_yard, Montrose) and HB0050 (transfer from Montrose), enforced in planner/planner_minmax.py, so this GJ hub default row is not needed and no longer puts the item on the GJ hub sheet.', decision_ref = 'Max 2026-12-21 Q6' where rule_id = 'MM0668';
update public.rules_minmax_overrides set status = 'retired', notes = 'GJ hub default (Max 12/7 method: min = 1 month, max = 2 months of company usage). Buyer decisions in minmax win over these. | Max 2026-12-21 (PR #40): retired. CertainTeed is stocked at Montrose only; Grand Junction stays 0/0 through HB0048 / HB0049 (stocked_at_one_yard, Montrose) and HB0050 (transfer from Montrose), enforced in planner/planner_minmax.py, so this GJ hub default row is not needed and no longer puts the item on the GJ hub sheet.', decision_ref = 'Max 2026-12-21 Q6' where rule_id = 'MM0669';

-- rules/never_out.csv: 7 rows (0 inserted, 0 updated, 0 deleted)

-- rules/notes_archive.csv: 85 rows (0 inserted, 0 updated, 0 deleted)

-- rules/pack_sizes.csv: 246 rows (0 inserted, 0 updated, 0 deleted)

-- rules/people.csv: 22 rows (0 inserted, 0 updated, 0 deleted)

-- rules/storage_caps.csv: 30 rows (0 inserted, 0 updated, 0 deleted)

-- rules/supplier_overrides.csv: 161 rows (0 inserted, 0 updated, 0 deleted)

-- rules/vendor_minimums.csv: 34 rows (0 inserted, 1 updated, 0 deleted)
update public.rules_vendor_minimums set minimum = '14', unit = 'bunks per truck (any mix of 1/2" and 5/8"; 40 sheets per bunk when an item has no bunk pack size; configurable)', what_counts = 'G-P drywall bunks on one yard order: each line is qty / the item''s pack_sizes bunk size (1/2" 12DS8 50 sheets PK0187, 5/8" 58DS8 40 sheets PK0186); supplier name contains GEORGIA-PACIFIC or GEORGIA PACIFIC', notes = 'Max 2026-12-21: G-P ships full trucks only. 560 sheets (about 14 bunks) is configurable pending Hugh confirmation. Under a full truck: transfer from a yard over its max, else hold. | Max 2026-12-21 (PR #40): counted in bunks, 14 bunks per truck, any mix of 1/2" and 5/8" bunks (8 of 5/8" + 6 of 1/2" = 14 meets it; 13 is held or transferred). Items with no bunk pack size count 40 sheets per bunk. Replaces 560 sheets.' where rule_id = 'VM0036';

-- rules/vendor_notes.csv: 7 rows (0 inserted, 0 updated, 0 deleted)

-- rules/yards.csv: 5 rows (0 inserted, 0 updated, 0 deleted)
-- END GENERATED DATA
