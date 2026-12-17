# Tenexity App Hub Setup Log

This is the setup script for a Tenexity App Hub. It records every account, setting and step, so the same setup can be repeated for another client. Placeholders like `<CLIENT_ORG>` appear next to the Outwest values.

| Placeholder | Outwest value |
|---|---|
| `<CLIENT_ORG>` (GitHub organization) | `Outwest-Building-Supply` |
| `<OPERATOR_GITHUB>` | `graham-ship-it` |
| `<REPO>` | `Claude-InventoryTool` |
| `<SUPABASE_REF>` | `uftdmvotayinntcatudf` |
| `<VERCEL_TEAM>` | `outwest-building-supply` |
| `<OPERATOR_MACHINE>` | Graham's Mac mini |
| `<LOCAL_PATH>` | `~/Developer/outwest/replenishment-planner` |

## Steps

### 1. Client creates the GitHub organization
- **What:** Client creates a GitHub organization (`<CLIENT_ORG>` = Outwest-Building-Supply) and adds the operator (`<OPERATOR_GITHUB>` = graham-ship-it) as a member.
- **Where:** https://github.com/organizations/new, then https://github.com/orgs/<CLIENT_ORG>/people
- **Who:** Client admin.
- **Why:** The client owns the code and its history from day one.
- **Status:** Done 12/11.

### 2. Client creates the Supabase project
- **What:** Client creates a Supabase project (`<SUPABASE_REF>` = uftdmvotayinntcatudf) in its own Supabase organization and invites the operator.
- **Where:** https://supabase.com/dashboard, organization settings, Team.
- **Who:** Client admin.
- **Why:** The client owns the database and its data.
- **Status:** Done 12/11. The operator's Supabase CLI login sees the client organization. The operator's Supabase connector still only sees the Tenexity organization; reconnect it with the client organization included.

### 3. Client creates the Vercel team
- **What:** Client creates a Vercel team (`<VERCEL_TEAM>` = outwest-building-supply) and adds the operator.
- **Where:** https://vercel.com/teams/create, then team settings, Members.
- **Who:** Client admin.
- **Why:** The client owns any hosting and preview builds.
- **Status:** Done 12/11. Connector access is pending.

### 4. Repository
- **What:** Use the existing, empty private repository (`<REPO>` = Claude-InventoryTool) instead of creating a new one. Clone it on the operator machine (`<OPERATOR_MACHINE>`) to `<LOCAL_PATH>`.
- **Where:** https://github.com/<CLIENT_ORG>/<REPO>
- **Who:** Operator.
- **Why:** One repository holds all code, rules and history for the tool.
- **Status:** Done 12/11.

### 5. Empty repository handling
- **What:** Create `main` with ONE empty commit and push it, so pull requests have a base branch: `git commit --allow-empty -m "Initial commit"` (no files). Nothing else goes to `main` directly.
- **Where:** Operator machine, in `<LOCAL_PATH>`.
- **Who:** Operator.
- **Why:** A pull request needs a base branch. Starting `main` empty means every real file arrives through a reviewed pull request.
- **Status:** Done 12/11.

### 6. Work branch and source files
- **What:** Create the work branch `session-1-foundation`. Copy the client's existing source files unchanged into `original/`, excluding `.xls` and `.xlsx` files (those stay on SharePoint).
- **Where:** Operator machine, in `<LOCAL_PATH>`.
- **Who:** Operator.
- **Why:** Keeps an exact historical reference of the old tool inside the repository.
- **Status:** Done 12/11 (22 files copied, 5 spreadsheets excluded).

### 7. Foundation documents
- **What:** Write `README.md`, `CLAUDE.md`, `STATUS.md` and `HUB_SETUP_LOG.md`. Open a pull request to `main` for the operator's review.
- **Where:** Operator machine; pull request at https://github.com/<CLIENT_ORG>/<REPO>/pulls
- **Who:** Claude Code writes; operator reviews and approves.
- **Why:** Anyone (person or Claude) starting work can see what the tool is, the rules and the current status.
- **Status:** Done 12/11. Pull request #1 merged with Graham's approval.

### 8. Supabase link
- **What:** Run `supabase link --project-ref <SUPABASE_REF>` from `<LOCAL_PATH>` (no database password was needed). Then confirm the project is empty, read-only: `supabase inspect db table-stats --linked` (no user tables) and `supabase migration list --linked` (no migrations). Add `supabase/.temp/` to `.gitignore`, since the link writes local files there. Create no tables.
- **Where:** Operator machine, in `<LOCAL_PATH>`.
- **Who:** Operator.
- **Why:** Lets migrations be written and checked against the right project.
- **Status:** Done 12/11. Linked; 0 user tables, 0 migrations.

### 9. Vercel
- **What:** To do:
  1. Add the repository to the Vercel GitHub app's allowed repositories on the client organization: https://github.com/organizations/<CLIENT_ORG>/settings/installations
  2. Grant the operator's Vercel connector access to the client team.
  3. Import the repository into the client team with preview builds only (no production deploy, no app).
- **Where:** GitHub organization settings; https://vercel.com/<VERCEL_TEAM>
- **Who:** Client admin (step 9.1 if the operator lacks org admin rights); operator for 9.2 and 9.3.
- **Why:** Preview builds for pull requests, kept inside the client's own Vercel team.
- **Status:** Pending. Operator's Vercel CLI logged in 12/11 with `vercel login` (device login approved in the browser at vercel.com/oauth/device); `vercel teams ls` lists `<VERCEL_TEAM>`. The operator's Vercel connector does not see the team yet. Do not import the repo until the GitHub app access and connector access are in place.

### 10. Claude Code MCP check on the operator machine
- **What:** Confirm which Claude Code MCP connections work. GitHub plugin MCP: connected. Supabase and Vercel plugin MCPs: need authentication.
- **Where:** Claude Code on `<OPERATOR_MACHINE>` (`/mcp`).
- **Who:** Operator.
- **Why:** Claude Code needs the right connections, and only those, to work in the client's systems.
- **Status:** GitHub done. Supabase and Vercel pending Graham's decision.

### 11. Rules into tables (Session 5)
- **What:** Convert the client's written rules into CSV tables, without applying anything to the database:
  1. Work on a branch (`session-5-rules-tables`). Read the project docs, the decision record and every rule source in full.
  2. Build one CSV per rule type in `rules/` (vendor minimums, pack sizes, never-run-out items, hub items, email routing, plus a few simple per-item tables). Every row carries the common columns `source_file`, `source_ref`, `said_by`, `source_date`, `status` (`active` / `open_question`), `conflict_id`, `notes`.
  3. Never pick an answer when sources disagree: keep both rows as `open_question` with the same Q-number. Treat gaps and stale notes the same way.
  4. Build `rules/rule_inventory.csv`: one row per rule line and per source key, with where it landed (table, question, check, process or superseded).
  5. Write `docs/questions-for-max.md` with numbered questions and a plain-text email draft for the operator to send to the client owner.
  6. Write the table migration (`supabase/migrations/<timestamp>_rules_tables.sql`: one `rules_*` table per CSV, NOT NULL source columns, status check, primary key, RLS on with no policies) and generate the seed migration with `scripts/build_rules_seed.py`.
  7. Add stdlib `unittest` integrity tests and run `python3 -m unittest discover -s tests -v`.
- **Where:** Operator machine, in `<LOCAL_PATH>`. No network calls, no database calls.
- **Who:** Claude Code builds; operator reviews the pull request, sends the questions email, and approves the migrations.
- **Why:** Rules become data that code can check, every value traceable to its source, and every disagreement goes to the person who decides.
- **Status:** Done 12/11 (files only). Migrations NOT applied (waiting on Graham's approval); applied later on 12/11 (step 13). Supabase branching is not enabled on `<SUPABASE_REF>` (branches list empty), so no preview-branch test yet. 22 questions pending with Max.

### 12. One test per past error, run on every pull request (Session 6)
- **What:** Turn every past error into an automated test before the checks that fix them exist:
  1. Work on a branch (`session-6-error-tests`). Read the project docs, the decision record (its list of past errors), the check gate in the rulebook, the old check script, the rules tables and the open questions.
  2. Create a minimal planner package (`planner/checks.py`) with one clearly named check function per error. Each is a stub that raises `NotImplementedError("Session 7: <what>")`, with a docstring saying what it must do. Shared result types (`Finding`, `CheckResult`, `PullIncompleteError`) live there too.
  3. Write `tests/test_errors.py` (stdlib `unittest`): one test per error (`test_error_NN_<name>`), plus any extra test the client asked for. Each test builds a tiny fixture from real items and numbers in the client's own sources and cites the source in a comment, reads the rules tables where the rule already exists (active rows only; open-question rows are asserted to be open and never used as answers), calls the check and asserts the correct outcome.
  4. Where a test's final answer waits on a client decision, mark it with `@needs_decision("<question or named decision>")`. It still runs and still fails; it is never skipped.
  5. Add `scripts/test_report.py` (stdlib): runs the error tests and prints test, error number and PASS / FAIL (not implemented) / FAIL (other), plus a total. `--write` writes `docs/test-status.md` (item codes and counts only, no customer names) with the named decisions; `--markdown` prints the same for the CI job summary.
  6. Add `.github/workflows/tests.yml`: on `pull_request` and push to `main`, `ubuntu-latest`, `actions/setup-python`, run the rules-table tests, then `python3 -m unittest discover -s tests -v`, then the report into `$GITHUB_STEP_SUMMARY` (`if: always()`). No secrets, no uploads, read-only permissions. A comment says the job is expected to fail until the checks are built.
  7. Run the tests and `python3 scripts/test_report.py --write`; keep the generated `docs/test-status.md` in the pull request as the current to-do list. Update the project docs (CLAUDE.md, README.md, STATUS.md).
- **Where:** Operator machine, in `<LOCAL_PATH>`. No network calls, no database calls, nothing installed.
- **Who:** Claude Code builds; operator reviews the pull request.
- **Why:** Every past error becomes a test that cannot quietly come back. The failing list is the build list for the next session, and it shows on every pull request.
- **Status:** Done 12/11. 14 tests, all FAIL (not implemented) as expected. Two wait on named decisions (see `docs/test-status.md`). Workflow added; it first runs when the pull request is opened.

## Rules for operators

Get explicit approval from Graham (and the client where it affects them) before any of these:

- Merging anything into `main`.
- Applying a database migration.
- Any production deploy.
- Sending any message to the client.
- Deleting files, tables, branches or projects.
- Changing access, permissions or billing on any account.
- Installing packages, tools, apps or integrations.

Never store a secret (password, key or token) in the repository, logs or this document.

### 13. Apply approved migrations to production (Session 5 example)
- **What:** After the operator approves, run `supabase migration list --linked`, then `supabase db push --linked` from `<LOCAL_PATH>`. Verify read-only with `supabase db query --linked` (table list, row level security flag, row counts vs the CSVs) and `supabase db advisors --linked --type security`.
- **Where:** Operator machine, in `<LOCAL_PATH>`.
- **Who:** Operator, only after Graham's explicit yes for the specific migration files.
- **Why:** Rules tables must exist before the planner can read them; the checks catch a bad load.
- **Status:** Done 12/11 for 2 migrations; 14 tables, counts match, no security advisories.

### 14. Vercel project with no production deploys
- **What:** (1) `vercel project add <project> --scope <VERCEL_TEAM>`. (2) Set the Ignored Build Step before connecting Git: `vercel api /v9/projects/<project> -X PATCH --input <json with commandForIgnoringBuildStep = [ "$VERCEL_ENV" = "production" ]> --scope <VERCEL_TEAM>` (note: pass `--scope`, not a `teamId=` query, or the CLI hits your default team). (3) In a scratch folder outside the repo: `vercel link --yes --project <project> --scope <VERCEL_TEAM>` then `vercel git connect <repo URL> --yes`. (4) Verify read-only: project exists in the team, `link` shows the repo, zero deployments.
- **Where:** Operator machine. Prerequisite: client org owner added the repo to the Vercel GitHub app (https://github.com/organizations/<CLIENT_ORG>/settings/installations).
- **Who:** Operator, after Graham's yes.
- **Why:** Preview builds only; no planner app on Vercel until Graham approves after Phase 2.
- **Status:** Done 12/11 (project `claude-inventorytool`, 0 deployments).

### 15. The app's own read-only ERP API connection (Session 2 example: BisTrack)
- **What:**
  1. Get the ERP's API spec. For BisTrack: the Swagger JSON at `<ERP_BASE_URL>/swagger/...`, saved outside the repo (here `~/Developer/<client>/bistrack-spec/swagger-v1.json`, OpenAPI 3). From the spec, read the login endpoints, the read endpoint (BisTrack: `POST /api/businessintelligence/smartview`, which the spec says runs read-only) and the paging shape (`PagingParameters`, `TotalCount`).
  2. Write a stdlib-only client with a hard allowlist of (method, path) pairs (logins plus the one read endpoint) and an allowlist of report or SmartView IDs. Any other request raises before any network call. Don't follow redirects.
  3. Pull every page until rows = `TotalCount`. Raise an error on a short page, a missing count, too many rows or a cut-off response. Raise an error before fetching further pages when the count is over a row cap. Retry once on 5xx or timeout, never on 4xx. Never return partial data.
  4. Write an export CLI that prints one summary line (file, report ID, rows, TotalCount, pages, columns, version), writes the file only after a full pull, and refuses to write inside the repo.
  5. Write tests against a local fake server (`http.server` on 127.0.0.1) covering paging, the error cases, the allowlist (assert zero requests) and that no token or secret appears in messages.
- **Where:** Operator machine, in `<LOCAL_PATH>` (code and tests; no network calls). Live check: GitHub Actions (step 16).
- **Who:** Claude Code builds; operator reviews the pull request.
- **Why:** The app owns its data connection (nothing installed on client PCs), and a cut-off pull can never quietly reach the planner.
- **Status:** Done 12/11 (`bistrack/`, 31 tests passing).

### 16. Live connection test in GitHub Actions
- **What:** GitHub Actions secrets (names only): `BISTRACK_API_BASE_URL`, `BISTRACK_API_USERNAME`, `BISTRACK_API_PASSWORD`, optional `BISTRACK_CLIENT_SECRET`. Add the workflow `.github/workflows/bistrack-connection-test.yml`: runs on `workflow_dispatch` and on pull requests touching `bistrack/**`, `permissions: contents: read`, secrets passed as env, runs `python3 -m bistrack.connection_test`. The test prints only booleans (is the base-URL secret set / an https URL / the expected host / the expected path), each login attempt's label, HTTP status and success, export summary lines, row count = TotalCount PASS/FAIL, a spot check for two known item codes, and an oversized-pull check that must fail clearly. Exports go to `$RUNNER_TEMP`, with no artifacts. The summary goes to `$GITHUB_STEP_SUMMARY`.
- **Where:** The client's GitHub repository (secrets set by the client admin; the operator never sees the values).
- **Who:** Client admin sets the secrets; the operator opens the pull request and reads the job summary.
- **Why:** It proves the credentials and the full-pull logic against the real ERP without any secret or data reaching a laptop, a log or the repo.
- **Status:** Workflow added 12/11. First run happens when the Session 2 pull request is opened.

### 17. Live BisTrack connection test (Session 2 result)
- **What:** Open the PR; the `bistrack-connection-test` workflow runs with the repository secrets and prints only booleans, HTTP status codes, row counts and column names. Check: login succeeds, each SmartView pages to a short last page, the oversized-pull guard fails clearly.
- **Lesson:** BisTrack's SmartView `TotalCount` equals the page size, not the total; never use it alone to decide a pull is complete. Name secrets for what they hold (client secret vs base URL).
- **Status:** 12/11: login OK, 894 complete (8,959 rows), oversized guard PASS, 845 returns null (pending Hugh).

### 18. Scheduled BisTrack pull and failure email (Session 3)
- **What:** GitHub Actions workflow `bistrack-scheduled-pull` pulls SmartView 894 on weekdays at 11:12 UTC (and by hand) and reports only rows, pages and PASS/FAIL. Failure email uses GitHub's own notifications, so no extra secrets.
- **Where:** The client's GitHub repository; secrets named in STATUS.md (values entered by Graham).
- **Who:** Operator builds; Graham confirms the failure email by running the workflow with simulate_failure ticked.
- **Why:** A failed or cut-off pull is noticed the same day instead of silently stale data.
- **Status:** 12/11: Session 2 approved with 845 deferred. Workflow added; test runs recorded in the pull request.


### 19. Nightly BisTrack load into Supabase (Session 4)
- **What:** Migration `20261212000000_nightly_load.sql` (load_night, load_log, one jsonb staging table per SmartView, latest_good_night view, RLS on) and the `bistrack-nightly-load` workflow using SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY (names only).
- **Where:** The client's Supabase project (after Graham approves the migration) and GitHub Actions.
- **Who:** Operator builds; Graham approves the migration; Hugh confirms filters for 846, 847, 866.
- **Why:** The planner reads only a night where every pull was complete, so stale or cut-off data can never reach it.
- **Status:** 12/11: Session 3 approved (PR #6 merged, failure email confirmed). Migration written and validated locally, not applied. 893 and 837 pull; 846, 847, 866 return null. Later 12/11: the migration and its grants fix (`20261212000001_nightly_load_grants.sql`) applied with Graham's yes (see STATUS.md, Session 4 follow-up).

### 20. Encode the client owner's answers to the rule questions (2026-12-14 example)
- **What:**
  1. Work on a branch (`rules-max-answers-1214`). Read the project docs, the decision record and the owner's reply in full. The reply stays outside the repo: never copy or quote it; encode each answer as rule rows with provenance (`decision_ref = "<owner> <date> Qn"`).
  2. For each question: the chosen row becomes `active`; losing or replaced rows become `retired` (kept, never used); new values get new rows citing `docs/questions-for-max.md` and the Q number. Where an answer still waits on a value, a file or an ERP load, mark the row `pending` (not used) or keep it `active` with `pending_on` (used, flagged). Never fill a gap the owner did not fill.
  3. Never edit an applied migration. Pin the applied seed by sha256, read it back as the baseline, and write ONE new additive migration: hand-written schema changes (new statuses, columns, tables, constraints) plus generated DELETE / UPDATE / INSERT statements (the difference between the seed and the CSVs). Archive, never delete, old notes.
  4. List every pending item by Q number and item code (no names) in `docs/pending-answers.md`; a test checks the list against `pending_on` in the tables.
  5. Add tests for the new rule data and a test that replays the migration on the seed and compares with the CSVs; update the error tests whose expected values the answers change. All required tests must still pass.
- **Where:** Operator machine, in `<LOCAL_PATH>`. No git, network or database commands during the encoding.
- **Who:** Claude Code encodes; the operator reviews the pull request and approves the migration.
- **Why:** The owner's decisions become data the planner enforces, each traceable to the question it answers, and nothing waiting on a value is quietly guessed.
- **Status:** 12/14: done as files. Migration `20261214000000_max_answers.sql` written, NOT applied. Required tests 89 to 113, all passing. 10 pending groups in `docs/pending-answers.md`.
- **Status 12/15:** `20261214000000_max_answers.sql` and the follow-up `20261215000000_q18_notes_fix.sql` applied to production with Graham's yes. Lesson: once a delta is applied, pin it by sha256 and start a new delta file for the next CSV change; never edit the applied file (its header keeps saying "NOT applied").

### 21. Build the blocking checks against the error tests (Session 7)
- **What:**
  1. Work on a branch (`session-7-order-checks`). The to-do list is the failing error tests (`tests/test_errors.py`, one per past error). Build each check in `planner/checks.py` (helpers under `planner/`) until its test passes. Never skip, weaken or edit a test to pass; change a test only if it contradicts a rule in the tables, and say so.
  2. Take every value from the rules tables (`rules/*.csv`); keep math in code (`planner/plan.py` as a pure function, so the same input always gives the same answer).
  3. Pending rules are flagged, never guessed: `pending` / `open_question` rows are not used and the line is flagged with `pending_on`; active rows with `pending_on` are used and flagged; two active rows that disagree are flagged, never picked. Missing input data blocks the line with the reason; it is never read as zero.
  4. Run the whole suite (`python3 -m unittest discover -s tests -p "test_*.py"`), then `python3 scripts/test_report.py --write`. Every previously required test must still pass.
- **Where:** Operator machine, in `<LOCAL_PATH>`. Standard library only; no installs, git, network or database commands.
- **Who:** Claude Code builds; the operator reviews the pull request.
- **Why:** The rules become hard blocks in code, each proven against the real error it prevents, so a bad sheet can no longer become a draft.
- **Status:** 12/14: done as files. 14 of 14 error tests pass (before: 14 FAIL not implemented); 127 of 127 tests pass. Error 4 passes on the buyer-maintained customer PO list; the identification convention is still an open decision.
- **Status 12/15:** PR #11 merged. The error tests are now a required CI step (`continue-on-error` removed from `.github/workflows/tests.yml`), so any failing error test turns the check red. Step 12's "expected to fail" workflow note no longer applies.
