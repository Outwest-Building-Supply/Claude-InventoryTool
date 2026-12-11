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
- `docs/questions-for-max.md` (Session 5): open questions for Max and the email draft.
- `scripts/`: `build_rules_seed.py` (CSV to seed migration) and the one-time Session 5 converter.
- `supabase/`: project note and `supabase/migrations/` (written as files; applied only with Graham's approval).
- `tests/`: stdlib unittest tests (Session 5 table integrity; Session 6 adds one per past error).

Planned:

- `connector/` or `bistrack/` (Session 2): read-only BisTrack API connection.
- `.github/workflows/` (Session 3): checks on every pull request.

## Running tests

Tests live in `tests/` and use the standard library `unittest` module (pytest is not installed; don't install it).

- Run them with: `python3 -m unittest discover -s tests -v`
- `tests/test_rules_tables.py` (Session 5) checks the integrity of the rules tables: common columns, dates, status values, question references, inventory coverage, CSV headers vs the migration, and that the seed file is up to date.
- After editing any `rules/*.csv`, regenerate the seed with `python3 scripts/build_rules_seed.py`, then run the tests.
- Session 6 adds one test for every past error. GitHub Actions will run the tests on every pull request (Session 3).
