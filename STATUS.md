# Status

## Session 4: nightly load into Supabase (2026-12-11)

**Branch:** `session-4-nightly-load` (off main). **Session 3 is approved (Graham, 2026-12-11): PR #6 merged, failure email confirmed.**

### Done

- Read-only probe (`scripts/probe_smartviews.py`, workflow `bistrack-probe`): 893 rows=70 PASS; 837 rows=28 PASS; 846, 847 and 866 return JSON null (filters not confirmed with Hugh, same as 845). 894 rows=8,959 (Session 3).
- Migration `supabase/migrations/20261212000000_nightly_load.sql` (**not applied; waits for Graham's yes**): `load_night` (one row per night, running/passed/failed), `load_log` (one row per SmartView pull: row count, pages, complete, pass/fail), `bistrack_sv893`, `bistrack_sv894`, `bistrack_sv846`, `bistrack_sv847`, `bistrack_sv837`, `bistrack_sv866` (one row per BisTrack row as jsonb, tied to the night), views `latest_night` and `latest_good_night` (empty unless the latest night passed, so the planner refuses to run). RLS on every table. Checked on a throwaway local Postgres: all three migrations apply cleanly.
- `scripts/nightly_load.py` and workflow `bistrack-nightly-load` (08:00 UTC nightly, manual with dry_run and simulate_failure). Any short, null or failed pull, or failed insert, marks the night failed. Pull requests always dry-run and get no Supabase secrets.
- `tests/test_nightly_load.py`; required tests pass (89).

### Session 4 follow-up (2026-12-11, 9:30 PM ET)

- Migration 20261212000000_nightly_load applied to production with Graham's yes; 8 tables with RLS on, 2 views, security advisors clean. PR #7 merged; the nightly schedule is active on main.
- First manual failure test: HTTP 403 (42501) on load_night. The project gives service_role no data privileges by default, so nothing was written. Fix: 20261212000001_nightly_load_grants.sql (service_role only). Applied 10:05 PM ET with Graham's yes.
- 10:05 PM ET: grants migration applied with Graham's yes (security advisors clean) and PR #8 merged. Manual failure test on main: night 1 marked failed (3 of 6 views passed; 846, 847 null, 866 simulated); load_log has 6 rows; latest_good_night is empty. 893=70, 894=8,959, 837=28 rows loaded.

### Open

- 846, 847, 866 (and 845) need filter names from Hugh. Until then every night is marked failed and the PR dry-run check is red by design.
- After the migration is applied and merged: two good nights in a row, and one manual run with dry_run off and simulate_failure on to show a night marked failed.
- Retention: tables keep every night; how many nights to keep is open.

---

## Session 3: scheduled jobs in GitHub Actions (2026-12-11)

**Branch:** `session-3-scheduled-jobs` (off main; PRs #4 and #5 are merged).

**Session 2 is approved (Graham, 2026-12-11) with SmartView 845 deferred to next week.** Session 6 and Session 5 are approved and merged.

### Done

- `.github/workflows/bistrack-scheduled-pull.yml`: pulls SmartView 894 on weekdays at 11:00 UTC, by hand (workflow_dispatch) and on this pull request. Prints one line, `SmartView 894 rows=N pages=P complete=PASS|FAIL`. Fails if the pull fails, is incomplete or has 0 rows. Nothing is uploaded.
- `scripts/scheduled_pull.py` (reuses `bistrack/`, standard library only) and `tests/test_scheduled_pull.py` (6 tests, local fake server). 65 required tests pass locally.
- Failure email: GitHub's own notifications (no new secrets). A failed scheduled run emails whoever last edited the cron line; a failed manual run emails whoever started it. To test: Actions, bistrack-scheduled-pull, Run workflow, tick simulate_failure.
- GitHub secrets in place (names only): BISTRACK_API_USERNAME, BISTRACK_API_PASSWORD, BISTRACK_API_BASE_URL (holds the client secret), SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY (the last two are for Session 4).

### Open

- Scheduled runs only start from main, so nothing runs on a schedule until this is merged.
- Failure email is confirmed only when Graham sees it in his inbox.
- 845 deferred. Row count of 894 should be compared with BisTrack by Hugh (last live count 8,959).

---

## Session 2: the planner's own read-only BisTrack API connection (2026-12-11)

**Branch:** `session-2-bistrack-api` (also carries the unmerged Session 6 commits).

Decision (Graham, 2026-12-11): the planner calls BisTrack's hosted API directly instead of fixing Hugh's desktop connector. Nothing is installed on Hugh's or Max's PCs.

### Done

- `bistrack/client.py`: read-only API client (Python standard library only). It has a hard allowlist of three endpoints: POST `/api/authenticate`, POST `/api/authenticate/customer` and POST `/api/businessintelligence/smartview`. Any other path or method raises before any network call. It also allowlists SmartViews 893, 894, 845, 846, 847, 837 and 866. `run_smartview_all` pages through until a short page (see the live-run fix below; TotalCount alone is not trusted). It raises `IncompletePullError` on a short page before TotalCount, a missing TotalCount, paging not advancing, the page cap, or a cut-off or invalid response. It raises `PullTooLargeError` when TotalCount or the rows fetched go over `max_rows`. A page gets 1 retry on a 5xx error or a timeout, and none on a 4xx. Redirects are never followed.
- `bistrack/export.py`: CLI that exports one SmartView to CSV and prints one summary line (counts only). It exits non-zero on any failure and writes no file. It refuses to write inside the repository.
- `bistrack/smartviews.py`: default filters for each SmartView. 894 sends Branch, Supplier and ProductCode, all `""` (Hugh). 845 sends a blank Branch for all yards. Filter names marked TODO are not yet confirmed with Hugh.
- `bistrack/connection_test.py` and `.github/workflows/bistrack-connection-test.yml`: the live test. **It runs in GitHub Actions on the pull request** and can also be started by hand. It reports booleans about the base-URL secret, makes up to 3 login attempts (prints status codes only), exports 894 and 845 to runner temp (nothing uploaded), checks row count = TotalCount, checks that W1 and LSF25 appear in 894, and runs the oversized-pull check.
- `tests/test_bistrack_client.py`: 41 tests against a local fake server, all passing.
- `docs/bistrack-api.md`: plain-English guide.

### First live run findings and follow-up fix (2026-12-11)

- **Auth:** login worked only with `authenticate_user` using `client_secret` = the value in the GitHub secret named `BISTRACK_API_BASE_URL`. **That secret holds the client secret, not a URL.** `authenticate_app` with the password returned HTTP 400. The connection test now tries (a) `BISTRACK_CLIENT_SECRET` if set, then (c) a non-URL `BISTRACK_API_BASE_URL`, then (b); `export.py` also falls back to a non-URL `BISTRACK_API_BASE_URL` as the client secret.
- **Recommendation (Hugh or Graham):** add a `BISTRACK_CLIENT_SECRET` GitHub secret with the value now in `BISTRACK_API_BASE_URL`, and set `BISTRACK_API_BASE_URL` to the real base URL. The code works with either layout.
- **TotalCount is not the full total (error 13 seen live):** 894 returned rows=500, TotalCount=500, pages=1 at page size 500; W1 missing, LSF25 present. TotalCount appears to equal the rows in the returned page, so the old check passed a silent cut-off. Fix: `run_smartview_all` now keeps paging while a page has exactly `page_size` rows and stops only on a short page; it reports first and largest TotalCount and `total_count_reliable`; it raises on a page identical to an earlier page (paging not advancing), on more than 2,000 pages, and with `PullTooLargeError` as soon as rows fetched would exceed `max_rows`. PageNumber is 1-based per the spec.
- **845:** failed with "response is not a JSON object" on page 1. Errors now show HTTP status, content type and the JSON kind (never the body), so the next run tells us more.
- The connection test now prints per export: rows, first-page TotalCount, `total_count_reliable`, pages, and PASS/FAIL "complete" (last page short); and for 894 the distinct Product Code and Branch counts.
- **Next:** rerun the connection test workflow. Expect 894 to take several pages and W1 to be present.

### Open

- **Rename the client-secret secret** (see recommendation above).
- **Filter names for 845, 893, 837, 846, 847 and 866** (TODO in `bistrack/smartviews.py`): confirm with Hugh. 845 failed on the first live run; the filter name is the first suspect.
- **Item-code header in 894:** found by name (ProductCode and similar). The connection test prints the header it used.
- **Error test 13 is unchanged.** `tests/test_errors.py` tests `planner.checks.check_pull_complete` on connector text that ends with a truncation note. The API client never produces that text, so the placeholder note does not clearly map to `IncompletePullError`, and the test was left as it was (still FAIL, not implemented). Session 7 can close it, either by building `check_pull_complete` or by pointing that check at `IncompletePullError` (planner/ was not touched in Session 2).

### Blockers

- None for the code. The live result depends on the secrets being correct and on BisTrack accepting the API user.

---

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

**(c) Error 13 fixture uses a placeholder truncation note.** The real text the connector appends is not in the repo. Session 2 replaced the connector with the planner's own API client, which raises `IncompletePullError` instead of producing truncated text, so the fixture was left unchanged (see Session 2 above).

**(d) Gaps carried from Session 5.** ClarkDietrich steel bunk sizes not stored in `original/` (needed for Session 7 steel rounding). Customer PO convention (above).

**(e) Carried from Session 1.** Grok Bot's Supabase connector sees only the Tenexity organization; Vercel repository not yet added (preview builds only); Session 2 built (see above), and the live check runs in GitHub Actions; Hugh's match report (893 vs the planner).

## Next

Graham reviews the Session 6 pull request. The workflow runs for the first time when it is opened (expected: rules-table step passes, error tests fail). Session 7 builds the checks in `planner/checks.py` until each test passes, then reruns `python3 scripts/test_report.py --write`.

## Session 5 migrations applied to production (2026-12-11, 4:30 PM ET)

- With Graham's explicit approval, exactly the two Session 5 migrations (`20261211000000_rules_tables`, `20261211000001_rules_seed`) were applied to project `uftdmvotayinntcatudf` with `supabase db push --linked`. No database password was needed.
- Read-only checks afterwards: `supabase migration list --linked` shows both applied; 14 `rules_*` tables exist with row level security on; row counts match the CSVs for all 14 tables (e.g. rules_minmax_overrides 680, rules_never_out 7); `supabase db advisors --linked --type security` reported no issues.

## Vercel (2026-12-11)

- Vercel project `claude-inventorytool` created in the `outwest-building-supply` team and connected to this GitHub repository (Hugh added the repo to the Vercel GitHub app; Graham is a team Member).
- Production deploys from `main` are stopped with an Ignored Build Step (`[ "$VERCEL_ENV" = "production" ]`, which exits 0 on production and so skips the build). Preview builds for branches and pull requests are allowed. Checked: 0 deployments of any kind exist; no app is deployed.

## Session 2 live connection test results (GitHub Actions, 2026-12-11, counts only)

- Login: works with the user login, using the value stored in the `BISTRACK_API_BASE_URL` secret as the client secret (that secret is not a URL). Application login with the password: HTTP 400.
- SmartView 894 (all yards, blank filters): 8,959 rows in 18 pages (last page 459 of 500), 5 yards, 4,700 distinct product codes; W1 and LSF25 present. BisTrack's TotalCount reports 500 (the page size), so it can't be used as the total; the client pages until a short page instead. Row count still to be confirmed against BisTrack by Hugh.
- Oversized pull (max_rows 10): fails clearly with PullTooLargeError, no data returned. PASS.
- SmartView 845: FAIL twice. The API returns HTTP 200 with JSON `null` (blank Branch filter). Stopped per the two-failures rule. Needs Hugh: 845's filter names and whether the planner's API user can run 845.
