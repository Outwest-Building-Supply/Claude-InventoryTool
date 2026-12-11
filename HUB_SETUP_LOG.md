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
- **Status:** Done 12/11 (files only). Migrations NOT applied (waiting on Graham's approval). Supabase branching is not enabled on `<SUPABASE_REF>` (branches list empty), so no preview-branch test yet. 22 questions pending with Max.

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
