# Status

**Session:** 6 (Tests for every past error)
**Date:** 2026-12-11
**Branch:** `session-6-error-tests`

Earlier: Session 1 (foundation, Supabase link) is done and merged (PRs #1, #2). Session 5 (rules into tables) is done and merged (PR #3). Sessions 2 to 4 are not done yet: Sessions 5 and 6 were run early because they need no BisTrack access.

## Done (Session 6)

- `tests/test_errors.py`: 14 tests, one per 12/7 error in the decision record plus `test_error_14_stocked_y_zero_minmax_flagged` (decision 3: any item Stocked Y with 0/0 min/max, e.g. 2310 at Montrose, is flagged). Each uses real items and numbers (2310, DGLW424, PO 8307, 3260/3270, W1, LSF25, 600FT125-18-10 and others) with the source cited, and reads the rules tables where the rule already exists.
- `planner/checks.py`: the check API the tests call, one stub per check (`check_vendor_minimum` to `check_stocked_zero_minmax`). Each raises NotImplementedError until Session 7 builds it.
- `scripts/test_report.py`: prints the pass/fail table; `--write` writes `docs/test-status.md`.
- `.github/workflows/tests.yml`: runs all tests on every pull request and push to `main`, and puts the table in the job summary. No secrets.
- The tests check now goes green while the 14 error tests are a visible to-do list in the job summary and a warning annotation; it still goes red if a required test fails or any error test fails for a reason other than "not implemented".
- `tests/test_rules_tables.py` (Session 5): 18 tests, still all passing.

## Error tests: current result (the Session 7 to-do list)

| # | Test | Result |
|---|---|---|
| 1 | `test_error_01_vendor_truck_minimum` | FAIL (not implemented) |
| 2 | `test_error_02_allocated_stock_not_free` | FAIL (not implemented) |
| 3 | `test_error_03_transfers_not_new_stock` | FAIL (not implemented) |
| 4 | `test_error_04_customer_po_not_stock` | FAIL (not implemented), needs decision |
| 5 | `test_error_05_pack_size_pallets_of_46` | FAIL (not implemented) |
| 6 | `test_error_06_wrong_items_on_hub_sheet` | FAIL (not implemented) |
| 7 | `test_error_07_wrong_email_recipients` | FAIL (not implemented) |
| 8 | `test_error_08_nonsensical_transfer` | FAIL (not implemented) |
| 9 | `test_error_09_old_notes_not_current` | FAIL (not implemented) |
| 10 | `test_error_10_same_input_same_output` | FAIL (not implemented) |
| 11 | `test_error_11_gj_hub_minmax_finished` | FAIL (not implemented), needs decision |
| 12 | `test_error_12_load_checked_line_by_line` | FAIL (not implemented) |
| 13 | `test_error_13_cut_off_pull_raises` | FAIL (not implemented) |
| 14 | `test_error_14_stocked_y_zero_minmax_flagged` | FAIL (not implemented) |

Total: 14 tests, 0 PASS, 14 FAIL (not implemented), 0 FAIL (other). Full table: `docs/test-status.md`.

## Named decisions needed

- **Error 4 (customer POs):** how customer PO lines are identified. BisTrack has no link from a PO to a sales order: a reference-field convention or a buyer-maintained list (decision record, open items). The test uses today's buyer-maintained list (`customer_po_lines`: PO 8307, 184 of 3270).
- **Error 11 (GJ hub min/max):** Q13 (GJ 2310 60/95 or 80/160) and Q19 (GJ hub defaults waiting on Billy and Kaleo, including W1 and LSF25). The test checks that these are flagged, never filled in.

## Open items and blockers

**(a) Session 5 migrations written, NOT applied.** Waiting on Graham's approval.

**(b) Questions for Max pending.** 22 questions in `docs/questions-for-max.md`; Q13 and Q19 also hold error test 11.

**(c) Error 13 fixture uses a placeholder truncation note.** The real text the connector appends is not in the repo; Session 2 replaces it when Hugh's connector output is seen.

**(d) Gaps carried from Session 5.** ClarkDietrich steel bunk sizes not stored in `original/` (needed for Session 7 steel rounding). Customer PO convention (above).

**(e) Carried from Session 1.** Grok Bot's Supabase connector sees only the Tenexity organization; Vercel repository not yet added (preview builds only); Session 2 waiting on Hugh for the read-only BisTrack API user and Swagger URL; Hugh's match report (893 vs the planner).

## Next

Graham reviews the Session 6 pull request. The workflow runs for the first time when it is opened (expected: rules-table step passes, error tests fail). Session 7 builds the checks in `planner/checks.py` until each test passes, then reruns `python3 scripts/test_report.py --write`.

## Session 5 migrations applied to production (2026-12-11, 4:30 PM ET)

- With Graham's explicit approval, exactly the two Session 5 migrations (`20261211000000_rules_tables`, `20261211000001_rules_seed`) were applied to project `uftdmvotayinntcatudf` with `supabase db push --linked`. No database password was needed.
- Read-only checks afterwards: `supabase migration list --linked` shows both applied; 14 `rules_*` tables exist with row level security on; row counts match the CSVs for all 14 tables (e.g. rules_minmax_overrides 680, rules_never_out 7); `supabase db advisors --linked --type security` reported no issues.

## Vercel (2026-12-11)

- Vercel project `claude-inventorytool` created in the `outwest-building-supply` team and connected to this GitHub repository (Hugh added the repo to the Vercel GitHub app; Graham is a team Member).
- Production deploys from `main` are stopped with an Ignored Build Step (`[ "$VERCEL_ENV" = "production" ]`, which exits 0 on production and so skips the build). Preview builds for branches and pull requests are allowed. Checked: 0 deployments of any kind exist; no app is deployed.
