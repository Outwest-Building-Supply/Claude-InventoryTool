# Status

**Session:** 5 (Rules into tables)
**Date:** 2026-12-11
**Branch:** `session-5-rules-tables`

Earlier: Session 1 (foundation, Supabase link) is done and merged (PRs #1, #2; see `HUB_SETUP_LOG.md`). Sessions 2 to 4 are not done yet: Session 5 was run early because it needs no BisTrack access.

## Done (Session 5)

- `rules/`: 14 rules tables plus `rule_inventory.csv`, converted from `original/RULES.md` (live from 12/5) and `original/buyers.json`. Every row names its source file, reference, who said it and the date. See `rules/README.md`.
- `rules/rule_inventory.csv`: every RULES.md section 1 to 17 (heading, numbered rule and bullet) and every buyers.json top-level key, each with where it landed (a table, a question, a check for Session 7, a process rule, or superseded).
- `docs/questions-for-max.md`: 22 questions (conflicts, missing values, stale notes), each with the options and source references, plus a plain-text email draft to Max. Graham sends it; nobody else.
- `supabase/migrations/20261211000000_rules_tables.sql`: one `public.rules_*` table per CSV, RLS enabled, no policies.
- `scripts/build_rules_seed.py` and its output `supabase/migrations/20261211000001_rules_seed.sql`.
- `tests/test_rules_tables.py`: 18 integrity tests (stdlib unittest), all passing.

## Open items and blockers

**(a) Migrations written, NOT applied.** Both Session 5 migrations are files only. They wait for Graham's approval before anything is applied to Supabase.

**(b) No preview-branch test yet.** Supabase branching is not enabled on the project (the branches list is empty), so the migrations have not been run against a preview branch.

**(c) Questions for Max pending.** 22 questions in `docs/questions-for-max.md`. Rows tied to them stay `open_question` and are not used by the planner until he answers. The email draft is ready for Graham to send.

**(d) Gaps found that are not questions for Max.**
- ClarkDietrich steel bunk sizes are not stored in `original/` (gen.py derived them from planner data). Needed by Session 6/7 steel rounding.
- Customer PO lines (error 4): still needs a convention (decision record open item).

**(e) Carried from Session 1.**
- Supabase: linked to `uftdmvotayinntcatudf`; Grok Bot's Supabase connector still only sees the Tenexity organization.
- Vercel: repository not yet added to the Vercel GitHub app; preview builds only.
- Session 2: waiting on Hugh for the read-only BisTrack API user and Swagger URL.
- Hugh's match report (893 vs the planner).

## Next

Graham reviews the Session 5 pull request and sends the questions email to Max. Session 6 (tests for every past error) can start on the active rows.

## Session 5 verification (operator, 2026-12-11)

- Both migration files applied cleanly to a throwaway local Postgres 16 on the Mac mini (deleted afterwards). All 14 tables loaded, row counts match the CSVs 14/14, and row level security is on for every table. Nothing was applied to the Supabase project.
- `python3 -m unittest discover -s tests -v`: 18 tests pass.
