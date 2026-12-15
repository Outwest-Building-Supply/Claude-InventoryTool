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
- `planner/` (Session 6): `checks.py` holds the check API the error tests call. Every check is a stub (NotImplementedError) until Session 7.
- `scripts/`: `build_rules_seed.py` (keeps the rules migrations in step with the CSVs: the applied seed is frozen, the data part of `20261214000000_max_answers.sql` is generated), `test_report.py` (error test table) and the one-time Session 5 converter.
- `supabase/`: project note and `supabase/migrations/` (written as files; applied only with Graham's approval). `20261214000000_max_answers.sql` (Max's answers) is written, NOT applied.
- `tests/`: stdlib unittest tests (Session 5 table integrity; Session 6 one test per past error).
- `.github/workflows/tests.yml` (Session 6): runs the tests on every pull request and push to `main`.
- `bistrack/` (Session 2): the planner's own read-only BisTrack API connection. `client.py` holds a hard allowlist: 3 endpoints and SmartViews 893/894/845/846/847/837/866. Never widen it to a write endpoint. `export.py` is the CSV export CLI. `smartviews.py` has the default filters (TODO names to confirm with Hugh). `connection_test.py` runs in GitHub Actions only. See `docs/bistrack-api.md`.
- `.github/workflows/bistrack-connection-test.yml` (Session 2): live read-only connection test (workflow_dispatch, and pull requests touching `bistrack/**`). Exports stay in runner temp. Nothing is uploaded.

Planned:

- More workflows (Session 3): name the credential that works as a secret, then the scheduled BisTrack pull.

## Running tests

Tests live in `tests/` and use the standard library `unittest` module (pytest is not installed; don't install it).

- Run them with: `python3 -m unittest discover -s tests -v`
- `tests/test_rules_tables.py` (Session 5) checks the integrity of the rules tables: common columns, dates, status values, question references, inventory coverage, CSV headers vs the migrations, that the applied seed is unchanged, that the delta migration is up to date, and that replaying it on the seed gives the CSVs.
- After editing any `rules/*.csv`, regenerate the rules migration with `python3 scripts/build_rules_seed.py`, then run the tests. Never edit an applied migration (`20261211000001_rules_seed.sql` is pinned by sha256). Once `20261214000000_max_answers.sql` is applied, the next CSV change needs a new delta migration on top of it (see the script docstring).
- `tests/test_max_answers.py` (2026-12-14) checks each of Max's 22 answers in the tables, that no open question is left, that every pending row is listed in `docs/pending-answers.md` with no people's names, and one active min/max per yard and item.
- `tests/test_errors.py` (Session 6) has one test per 12/7 error (`test_error_01_...` to `test_error_13_...`) plus `test_error_14_stocked_y_zero_minmax_flagged`. They call `planner/checks.py` and fail with NotImplementedError until Session 7 builds each check. Never skip or weaken one to make it pass; build the check. Tests whose final answer waits on Max or Hugh carry `@needs_decision(...)` and still fail.
- `python3 scripts/test_report.py` prints the error-test table (PASS / FAIL (not implemented) / FAIL (other)); `--write` regenerates `docs/test-status.md`; `--counts` prints one line (`total=N pass=N not_implemented=N other=N`); `--fail-on-other` exits 1 if any error test is FAIL (other). Rerun it with `--write` whenever a check or test changes.
- `tests/test_bistrack_client.py` (Session 2) tests the BisTrack client and export against a local fake server on 127.0.0.1: paging, short page, cut-off JSON, oversized pull, allowlist (zero requests sent), retries, and no secrets in messages. It makes no real network calls and must always pass.
- GitHub Actions (`.github/workflows/tests.yml`) runs on every pull request and push to `main` in three steps: (1) "Required tests" runs every `tests/test_*.py` module except `test_errors.py` (computed, so new test files join automatically) and fails the job on any failure; (2) "Session 6 error tests" runs `tests.test_errors` with `continue-on-error`, so the Session 7 stubs don't turn the check red; (3) "Error test report" writes the table to the job summary, adds a `Session 6 to-do` warning annotation with the real counts, and fails the job if any error test is FAIL (other). So the check is green while the only error-test failures are "not implemented", and red on any real breakage.
