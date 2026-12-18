# CLAUDE.md

Instructions for Claude Code working in this repository (Outwest Replenishment Planner rebuild). Read `README.md` and `STATUS.md` first.

## Hard rules

1. **BisTrack is read-only.** Only GET requests and read SmartView exports. Never write to BisTrack and never call any endpoint that creates, changes or deletes data.
2. **No secrets in the repository.** No passwords, keys or tokens in code, config, logs, commit messages, pull request text or test fixtures. Secrets come only from environment variables or GitHub Actions secrets. Test fixtures use made-up or scrubbed values.
3. **Outwest data stays in Outwest systems** (Outwest's GitHub, Supabase and Vercel). Never send Outwest data to any other service, tool or API. This follows MNDA sections 3.2 and 3.5.
4. **No database migration is applied to Supabase without Graham's approval.** Write migrations as files only (`supabase/migrations/`). Never apply them yourself.
5. **No merges to `main`.** Work on a branch and open a pull request.
6. **No Vercel production deploys, and no planner front end on Vercel** (decision 10). Preview builds only.
7. **Don't delete files, tables or branches.**
8. **Never edit anything in `original/`.** It is the historical reference, kept exactly as Max left it.
9. **Don't install global packages or tools.**
10. **Where things belong:**
    - Rules go in data tables (CSV files in `rules/`, loaded into Supabase), not in prose or hard-coded values.
    - Math and checks go in code.
    - Hard blocks go in `check.py`. A sheet that fails any check cannot become a draft.
11. **Never pick an answer when rules conflict.** List the conflict as a question for Max and leave it open.
12. **Two failures of the same step: stop and report.** Don't keep retrying or work around it.

## Folder layout

Exists today:

- `original/`: Max's files, unchanged. Read only.
- `rules/` (Session 5): rules as CSV tables, plus `rule_inventory.csv` (coverage map). See `rules/README.md`.
- `docs/questions-for-max.md` (Session 5): the 22 questions for Max and the email draft. All answered 2026-12-14 (an "Answered" line under each).
- `docs/pending-answers.md` (2026-12-14): every item still waiting on a value, file or load after Max's answers, by Q number and item code (no names). Keep it in step with `pending_on` in the tables; `tests/test_max_answers.py` checks it.
- `docs/test-status.md` (Session 6): generated pass/fail table for the error tests, plus the named decisions they wait on.
- `planner/` (Session 6 API, built in Session 7): `checks.py` holds the 14 pre-draft checks the error tests call (all built, 2026-12-14); `rules.py` loads the rules tables; `plan.py` is the stock position math for one item (pure function); `sheet.py` (2026-12-15) is the sheet builder: one `DraftLine` shape, a check-per-sheet-type table (`CHECKS`), loaders for already-fetched Supabase `latest_good_night` rows or saved fixtures, and `build_sheet()` (any BLOCK means no draft; FLAGs go in each line's review column; missing data is flagged, never guessed). Tests: `tests/test_sheet_builder.py` with made-up fixtures in `tests/fixtures/sheet_builder/`.
- `planner/planner_minmax.py` (2026-12-16): the planner's own min/max rebuilt from planner.html (port of the page engine with its default settings, as `original/calc.js` runs it; `despike()` = `original/despike.py`; `category()` = `original/gen.py` `cat()`). Constants and data are read from the page at run time (never copied into the repo). Feeds the optional `planner_minmax` dataset (`planner/sheet.py` `OPTIONAL`) that `suggest.py` uses when no override exists. Tests: `tests/test_planner_minmax.py`, made-up page in `tests/fixtures/planner_minmax/` (`make_fixture.py` rebuilds it; `run_engine.js` runs a page in node). `scripts/build_order_sheets.py --planner-html PATH` (path outside the repo) wires it in; `scripts/check_planner_minmax.py --html PATH --ref REF.json [--despiked]` compares with a calc.js dump, counts only.
- `planner/history.py` (2026-12-18): the one set of history-merge rules (active rows, upper-case codes, yard rows before all-yards rows, chains, conflicts left out). Used by `planner/rebuild_minmax_data.py` and by `planner/sheet.py apply_history_merges()`, which `planner/order_sheets.py` runs so 12-month sales include old codes (HM0002 / HM0003 never applied). Standalone min/max: `scripts/build_order_sheets.py` without `--planner-html` rebuilds the planner min/max from SV 782/785/786 (`planner_minmax.engine_config_from_rules`, optional `--engine-config` / `--prior-data` files outside the repo). Tests: `tests/test_pr31_history_standalone.py`.
- `scripts/`: `build_rules_seed.py` (keeps the rules migrations in step with the CSVs: the applied seed and the three applied deltas (max_answers, q18_notes_fix, 20261215000001_rules_delta.sql) are frozen and pinned by sha256; a CSV change is written only to the new delta `20261215000002_rules_delta.sql`); `build_order_sheets.py` (buyer .xlsx sheets plus the static `order_summary_<run_date>.html` page from `planner/order_summary.py`, into an `--out` folder outside the repo)
- `supabase/`: project note and `supabase/migrations/` (written as files; applied only with Graham's approval). `20261217000000_sv907_sv908.sql` (applied to production 2026-12-17 with Graham's yes) creates `bistrack_sv907` / `bistrack_sv908` and widens the `load_log` SmartView check; 907/908 are optional views, so they never change a night's pass/fail. `20261214000000_max_answers.sql` (Max's answers), `20261215000000_q18_notes_fix.sql` and `20261215000001_rules_delta.sql` were applied to production on 2026-12-15 with Graham's yes (their headers still say "NOT applied": applied files are never edited).
- `tests/`: stdlib unittest tests (Session 5 table integrity; Session 6 one test per past error).
- `.github/workflows/tests.yml` (Session 6): runs the tests on every pull request and push to `main`.
- `bistrack/` (Session 2): the planner's own read-only BisTrack API connection. `client.py` holds a hard allowlist: 3 endpoints and SmartViews 893/894/845/846/847/837/866/907/908 (907 product groups and 908 open customer PO lines added 2026-12-17, read-only). Never widen it to a write endpoint. `export.py` is the CSV export CLI. `smartviews.py` has the default filters (TODO names to confirm with Hugh). `connection_test.py` runs in GitHub Actions only. See `docs/bistrack-api.md`.
- `.github/workflows/bistrack-connection-test.yml` (Session 2): live read-only connection test (workflow_dispatch, and pull requests touching `bistrack/**`). Exports stay in runner temp. Nothing is uploaded.

- `.github/workflows/bistrack-scheduled-pull.yml` (Session 3), `bistrack-nightly-load.yml` (Session 4; loads into Supabase) and `bistrack-probe.yml` (read-only SmartView probe). See `STATUS.md`.
- SmartViews 907 / 908 (2026-12-17): optional nightly views (`scripts/nightly_load.py` `OPTIONAL_SMARTVIEWS`: never decide the night). `planner/sheet.py`: `optional_view_rows()` (rows used only when that night's `load_log` row passed with the same row count), `customer_po_lines_from_sv908()` (908 Customer PO = Y lines become `customer_po_lines`; Saved POs, transfer-linked lines, the named setting `SV908_TRANSFER_LINKED_IS_CUSTOMER`), `items_from_sv907()` (product group fields; never `category` / `hub_group`). `scripts/probe_smartviews.py` prints counts-only aggregates for both. Tests: `tests/test_sv907_908.py`, optional-view and migration tests in `tests/test_nightly_load.py`.

- `planner/publish.py` + `scripts/nightly_publish.py` (PR #32, 2026-12-18): nightly planner compute and Supabase publish. Reads `latest_good_night` and its staging rows (GET, paged), runs `scripts/build_order_sheets.py run_pipeline()` (the PR #31 pipeline, shared), and publishes `planner_run`, `planner_minmax_rows`, `planner_order_lines`, `planner_sheet_artifacts` and the files (private Storage bucket `planner-sheets`). Migration `20261218000000_planner_publish.sql` is a file only, NOT applied. Engine config from `--engine-config FILE` or `PLANNER_ENGINE_CONFIG_JSON` (never logged). `--dry-run` never writes; pull requests are always dry runs. Prints counts, ids, engine_mode and PASS/FAIL only. Workflow job `nightly-publish` in `bistrack-nightly-load.yml` (`publish_only` input). Tests: `tests/test_nightly_publish.py`.

Planned:

- The sheet builder's open items (skip check, and the named decisions that still stop a suggested quantity): see `STATUS.md` "Sheet builder" and "Suggested quantities". `planner/suggest.py` (2026-12-15) is the suggested-quantity math (pure function; `build_sheet(..., suggest=True)` puts it beside the buyer's qty, never replacing it); tests in `tests/test_suggest.py`. SmartView columns for 893/894/846/847/837/866 are mapped in `SV_COLUMNS` from the live read-only probe headers (2026-12-15); 846/847 read the yard from `Branch ID` via `yards.branch_id`.

## Running tests

Tests live in `tests/` and use the standard library `unittest` module (pytest is not installed; don't install it).

- Run them with: `python3 -m unittest discover -s tests -v`
- `tests/test_rules_tables.py` (Session 5) checks the integrity of the rules tables: common columns, dates, status values, question references, inventory coverage, CSV headers vs the migrations, that the applied seed is unchanged, that the delta migration is up to date, and that replaying it on the seed gives the CSVs.
- After editing any `rules/*.csv`, run `python3 scripts/build_rules_seed.py` (it writes only the new delta `20261215000002_rules_delta.sql` and refuses to touch an applied migration), then `--check` and the tests. Never edit an applied migration (the seed and the three applied deltas, up to and including `20261215000001_rules_delta.sql`, are pinned by sha256). When a delta is applied, add it to `APPLIED_DELTAS` with its sha256 and point `DELTA_PATH` at the next file name.
- `tests/test_max_answers.py` (2026-12-14) checks each of Max's 22 answers in the tables, that no open question is left, that every pending row is listed in `docs/pending-answers.md` with no people's names, and one active min/max per yard and item.
- `tests/test_errors.py` (Session 6) has one test per 12/7 error (`test_error_01_...` to `test_error_13_...`) plus `test_error_14_stocked_y_zero_minmax_flagged`. They call `planner/checks.py`; all 14 pass since Session 7 (2026-12-14) and CI requires them. Never skip or weaken one to make it pass; fix the check. Tests whose final answer still waits on a named decision carry `@needs_decision(...)` (today only error 4).
- `python3 scripts/test_report.py` prints the error-test table (PASS / FAIL (not implemented) / FAIL (other)); `--write` regenerates `docs/test-status.md`; `--counts` prints one line (`total=N pass=N not_implemented=N other=N`); `--fail-on-other` exits 1 if any error test is FAIL (other). Rerun it with `--write` whenever a check or test changes.
- `tests/test_bistrack_client.py` (Session 2) tests the BisTrack client and export against a local fake server on 127.0.0.1: paging, short page, cut-off JSON, oversized pull, allowlist (zero requests sent), retries, and no secrets in messages. It makes no real network calls and must always pass.
- GitHub Actions (`.github/workflows/tests.yml`) runs on every pull request and push to `main` in three steps: (1) "Required tests" runs every `tests/test_*.py` module except `test_errors.py` (computed, so new test files join automatically); (2) "Error tests" runs `tests.test_errors` (required since 2026-12-15; `continue-on-error` removed); (3) "Error test report" writes the table to the job summary, warns if any error test does not pass, and fails the job if any error test is FAIL (other). Any failing test turns the check red.
