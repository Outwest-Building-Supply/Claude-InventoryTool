# Status

## PR #40 (2026-12-21): check gate fixes after Run #6, CertainTeed at GJ, G-P in bunks, dashboard fallback

- **Vendor minimums per buyer sheet** (`planner/order_sheets.py apply_vendor_minimums`): PO groups are now per (rule, yard, buyer sheet), not per (rule, yard). Run #6: one vendor's GJ lines sat on two sheets (a yard buyer and the colorists); together they passed the $ minimum, so neither was held, but each sheet's `check_vendor_minimum` saw only its own lines and blocked. Each buyer places their own PO, so each sheet's group is judged alone. A group that cannot be fully counted (no unit cost) and is under by what was counted is now HOLD ("... minimum ... not confirmed (rule): $X counted, N line(s) could not be counted"), no longer "Check before ordering". Hold and Check lines are never in the blocking check; a ready group under its minimum still blocks (unchanged check).
- **Split hub workbooks** (`gj_hub_scopes`, `checks.check_gj_hub_minmax(..., scope_items)`, `sheet.Sheet.gj_hub_scope`): each hub workbook carries and checks only its own GJ hub defaults (insulation vs ACT / grid and the rest, by the same insulation test as routing); the insulation workbook gets its own "GJ hub min-max" tab; together they cover every default. With no insulation workbook tonight, Hugh's carries them all. A default shown on a workbook outside its scope is still compared. Defaults whose GJ rows are all retired are left out.
- **CertainTeed stays 0/0 at GJ** (`planner/planner_minmax.py one_yard_guard / apply_one_yard_guard`, wired in `scripts/build_order_sheets.py`): for active hub_items `stocked_at_one_yard` rows (HB0048 / HB0049, Montrose), the network hub yard (GJ) gets 0/0 whatever its history or synthetic hub row says. The code regex is a prefix match that also catches another vendor's codes (a ToolPro sanding sponge starts with DWS), so the item must also have a supplier on file (any yard, or item details) naming the rule's vendor word (first word of its category). Spoke yards are not changed (HB0050 transfers; HB0051 Durango keeps a small CT grid min/max): **question for Max** if Eagle / Glenwood should also be 0/0 for CertainTeed. Rules: MM0665..MM0669 retired (decision_ref Max 2026-12-21 Q6).
- **G-P in bunks** (VM0036 = 14 "bunks per truck", any mix): each line counts qty / the item's pack_sizes bunk size (`order_sheets.bunk_size`: PK0187 50, PK0186 40; else "N sheets per bunk" in the rule unit, else 40; two different sizes: not counted, rule 11). `checks._RULE_UNITS` knows bunks. Under 14: transfer fallback, else HOLD "... 13 bunks on this order".
- **Dashboard fallback**: migration `20261221000003_pr40_rules_and_run_fallback.sql` (file only, NOT applied; apply after `20261221000002`): `latest_good_planner_run` = the most recent PASSED run (it was the latest run only if it passed, so one blocked night blanked the dashboard), plus the rules delta above (generated). `/api/planner/run` adds `latest_failed` (`src/lib/runNotice.ts`): when the newest run failed and is newer than the last passed one, the dashboard shows a calm banner and keeps the last passed run's data.
- **Seed builder**: `20261221000002_rules_delta_max_dec21.sql` is pinned as the frozen predecessor; `DELTA_PATH` is `20261221000003_...`.
- **Dry runs on the Dec 21 staging data** (offline, CSV rules): standalone_rules PASS (exit 0, 0 blocked sections; was 1); standalone_config (engine config file outside the repo; `original/buyers.json` is not an engine config) PASS (was 4 blocked sections). Every CertainTeed item at GJ is 0/0 with 0 lines in both modes.
- **Tests:** `tests/test_pr40_check_gate.py` (27, made-up ZQ- codes, TSTVEND suppliers, synthetic rule rows); `web-tests/pr40.test.ts` (16). Tests that pinned the old CertainTeed hub conflict now use a made-up conflict (still blocks) and check the fixture hub is not blocked.

## PR #39 (2026-12-21): Max's 12/21 order sheet review, the six misses

- **Vendor minimums are HOLD, not ORDER** (`planner/order_sheets.py` `VENDOR_GROUPS`, `resolve_vendor_rule`, `apply_vendor_minimums`). PO lines are matched to their order-level vendor_minimums rule (VM0001 USG tile, VM0002 USG grid, VM0004 / VM0006 CertainTeed grid / tile by the what_counts code regex, VM0018 JM by jm_truck_factors, VM0032 ToolPro, VM0033 Prime Source weekly (never hub-sheet lines), VM0035 Grabber, VM0036 G-P, also by the brand words DENSSHIELD / DENSGLASS / DENSARMOR / DENSELEMENT / TOUGHROCK in the description when the BisTrack supplier is blank or a placeholder such as "TO BE DETERMINED"; suppliers matched as whole words). Groups are per (rule, yard) and counted in the rule's unit ($ = suggested x unit cost; % = qty x pct_of_truck_per_unit; lb through item_weights, a per-carton weight divided by the pack_sizes carton count; sheets / cartons as stock units; pallets through pallet_qty or the "= N cartons" in the unit). Under the minimum: every line of the group goes to the tab's "Hold (vendor minimum not met)" band with the total vs the minimum ("HOLD: under ToolPro $800 minimum ($X total; VM0032)", Grabber adds "freight applies under $1,500", JM "at 44% of truck (100% full truck required, VM0018)"). A group that cannot be fully counted and is under by what could be counted goes to "Check before ordering". Lines over the minimum keep `vendor_rule` and their counted amount, so `check_vendor_minimum` now runs on the ready PO section. Two matching rules: none picked (rule 11). Published as section `hold` with `explanation.hold_reasons`; `sheet_counts()` has `hold_lines`.
- **Open vendor POs:** optional dataset `open_stock_pos` (`planner/sheet.py open_stock_pos_from_staging`): SV 846 rows and SV 908 Customer PO = N rows that carry a `Supplier` column (open status, PO Type Stock / Stock Call Off or no type column, no Saved PO 0). PO lines whose yard and supplier have one get "open PO #N already on file for this vendor at this yard"; a hold adds it with "add these lines to it". Without a Supplier column nothing changes. **To confirm:** 846's live headers include `Supplier`, `PO Status`, `PO Type` (the probe lists them).
- **JM % of a truck:** `checks.check_vendor_minimum(..., jm_truck_factors=None)` counts `%` rules as qty x `pct_of_truck_per_unit` (None loads the table only when needed; old calls unchanged); a caller may pass `counted` (already in the rule's unit).
- **G-P full trucks (VM0036, 560 sheets, configurable pending Hugh):** a G-P group under a full truck first becomes a transfer from the yard furthest over its max (free stock minus max; overrides, else planner min/max), whole packs, partial cover noted; otherwise HOLD "no over-max yard available for transfer".
- **Rules (CSV + migration file only, NOT applied):** PK0245 / PK0246 FFT and FFT150 24 per box (po_and_transfer); SK0447 GJ K1242, SK0448 Durango K1243, SK0449 GJ CS200 ("container screws; off weekly sheet"), all permanent skips (Durango K259 is not skipped); VM0035 Grabber $1,500 freight-paid; VM0036 G-P 560 sheets. Source `STATUS.md` (this entry), said_by Max, 2026-12-21. `20261217000002_rules_delta.sql` (applied) is now pinned; the new delta is `supabase/migrations/20261221000002_rules_delta_max_dec21.sql` (inserts only, generated by `scripts/build_rules_seed.py`). LD / PC10 per-yard ToolPro (HB0057 / HB0058) and CertainTeed to Montrose (HB0048 / HB0050) unchanged. After the delta is applied, `scripts/check_rules_parity.py` should show 0 differences.
- **Zero 12-month sales skips POs too** (`planner/suggest.py` step 4b): a PO line whose yard sold none in 12 months (merged history counted) suggests 0, as transfers already did. Not applied to hub rows, never-out items, or an active min/max override (flagged). A missing sales row is not read as zero.
- **Blocked runs are never "passed"** (`scripts/nightly_publish.py`, `planner/publish.py blocked_sections`): if any buyer-sheet section failed a blocking check, the rows and files are still written for review but `planner_run.status` is `failed` with a counts-only note, exit 1; a dry run says FAIL and exits 1. **Watch:** on the made-up test night the hub section is blocked by the rules themselves (GJ hub min/max reference lines for CertainTeed items vs HB0048 / HB0049, and reference items with no stock row). If the real nightly hub sheet blocks the same way, every run will now be marked failed until that is resolved; run a dry run on a real night before merging.
- **Two hub workbooks (ER0071 / ER0072):** `Order-Sheet_Hub-Insulation_Kaleo-Hugh_<date>.xlsx` (sheet key `Hub-Insulation`: insulation POs, JM truck incl. Durango's direct half truck, insulation transfers) and `Order-Sheet_Hub-ACT-Grid_Hugh_<date>.xlsx` (key `Hub`: ACT, grid, GJ hub transfers, the GJ hub min/max tab). The summary page names "Hub (insulation)" and lists held lines; the Buyer sheets tab shows the hold reasons.
- **Tests:** `tests/test_max_dec21_fixes.py` (37, made-up ZQ- codes, TSTVEND suppliers and synthetic VMT / JMT rule rows); `tests/test_nightly_publish.py` `TestBlockedGate` (4; the other publish tests stub the gate). Existing tests updated for the hub file names, the Hold column on "Start here" and ready-vs-hold totals.

## PR #37 (2026-12-21): Rules UI plan, Phase 3: "Re-run Planner Now" button and live status in the Rules tab

- **What it does:** editors (`PLANNER_RULE_EDITORS`) can start the publish-only job of `bistrack-nightly-load.yml` from the Rules tab, so saved rule edits show up in about 35 seconds instead of at the next nightly run (3:11 AM ET). It rebuilds and publishes from the current `latest_good_night` with the Supabase rules; it does not re-pull BisTrack. Everyone allowed sees the latest run's status.
- **Workflow finding (checked in the YAML):** `workflow_dispatch` inputs are `dry_run` (boolean, **default true**), `simulate_failure` (default false) and `publish_only` (default false). The publish step adds `--dry-run` when a dispatch has `dry_run` true, so a dispatch with only `publish_only` would write nothing. The button therefore sends exactly `{ ref, inputs: { publish_only: "true", dry_run: "false" } }`. With `publish_only` the `nightly-load` job is skipped and `nightly-publish` runs with `--rules-source supabase`.
- **API:** `GET /api/rules/rerun` (503 / 401 / 403 as `/api/rules`): `{ configured, canRerun, latestRun }`; token unset -> `configured: false`; GitHub unreachable or token refused -> 200 with `statusError: "github_unavailable"`, never a 500. `POST` (JSON body only, like the other rules writes): 403 `forbidden_editor`, 503 `rerun_not_configured`, 409 `rerun_already_running` when the latest run is queued / in_progress / waiting / requested / pending, 502 `rerun_dispatch_failed`, else 202 `{ ok, dispatchedAt, message, previousRunId }`. Only id, status, conclusion, times, run URL and event are passed on.
- **Pull request runs:** the workflow also runs (always as a dry run) on pull requests touching the planner files. Those runs are skipped when picking the latest run (10 most recent listed, `event` pull_request ignored), so a PR check never shows as the planner's status or blocks the button.
- **UI:** `src/components/RerunPlannerBar.tsx`. Confirmation ("Runs the ~35s publish job using your saved Supabase rules - does not re-pull BisTrack"), status pill (Starting -> Queued -> Running (~35s) -> Completed / Failed) with local finish time and GitHub link, polling every 5 s while not finished (stops on completion, on leaving the tab, or after 3 minutes). After a dispatch, runs not newer than `previousRunId` are ignored, so GitHub's short listing delay never shows the previous run as done. "Refresh Planner Data" reloads the run list in `Dashboard.tsx` and switches to the newest passed run.
- **Config (Vercel, server-only, optional):** `GITHUB_ACTIONS_DISPATCH_TOKEN` (fine-grained, Actions read & write on this repo only), `GITHUB_REPO` (default `Outwest-Building-Supply/Claude-InventoryTool`), `GITHUB_RERUN_REF` (default `main`). Invalid repo / ref values count as not configured. Until the token is set the button is disabled with a note.
- **Tests:** `web-tests/rerun.test.ts` (27; fake client and mocked fetch, made-up ids and URLs; the fake token is checked absent from every response and error).

## PR #36 (2026-12-21): Rules UI plan, Phase 2: editable Rules tab, edit guardrails, rules-parity workflow, rules grants migration

- **Rules tab:** third dashboard tab. The 16 `public.rules_*` tables in five plain-English groups (Stocking & Targets; Purchasing & Ordering; Hubs & History; Yards, People & Routing; System Formulas & Process Rules, read-only) with row counts. Per table: description, search, Status and Yard filters, status pills, paged table, Edit / + Add Rule for editors, a form with typed inputs and help, a required "Why are you making this change?", a before / after review step and the note that changes apply on the next nightly run (3:11 AM ET). Recent changes: who, when, table, rule, action, reason, field diff, one-click Revert with confirmation. The old notes archive is read-only. Process rules come from `rules/rule_inventory.csv` (default destinations `process` and `check:session7`, filter for any other) under the banner "Read-only: changing formula logic requires a code PR".
- **API:** `GET /api/rules` (overview, `?table=`, `?table=process_rules&destination=`), `POST` (create), `PATCH` (edit), `POST /api/rules/revert` (by audit id). Same sign-in and allowlist as `/api/planner` (503 / 401 / 403); writes also need `PLANNER_RULE_EDITORS` (unset = nobody; 403 `forbidden_editor`). JSON bodies only. Validation mirrors the table constraints (NOT NULL, status, pending / open_question need a `Q<n>` conflict_id and others must not have one, retired needs decision_ref, skip_duration) plus non-negative numbers, min <= max, real dates, enum vocabularies, compilable regex patterns, no unknown columns, a reason, and one active min/max per yard and item. New rules get `source_file` `dashboard:rules-ui`, `source_ref` from the reason, `said_by` the editor's email and today's date unless given; blank rule_id becomes `UI-<table>-<timestamp>-<random>`. Provenance and rule_id cannot be changed by an edit. Every write appends a `rules_audit_log` row with the verified session email; if that insert fails the data change is undone (and the response says whether the undo worked). Revert restores before_row (update), deletes (insert) or re-inserts (delete), refuses if the rule changed again since (409), and appends a `revert` entry; audit rows are never changed or deleted.
- **Database grants finding (checked live, read-only, before this PR):** `service_role` has SELECT on `rules_audit_log` but no SELECT / INSERT / UPDATE / DELETE on any of the 16 `rules_*` tables. Until a grants migration is approved and applied, the tab shows "The Rules tables are not readable by the dashboard yet (database permissions). Nothing is broken in the Planner." (reads answer 200 with `rulesAccess: "unavailable"`, writes 503). Reverting an insert also needs DELETE. Fixed by migration `20261221000001_rules_service_role_grants.sql` (SELECT, INSERT, UPDATE, DELETE on the 16 tables to `service_role` only; anon and authenticated get nothing; RLS unchanged), approved by Graham. The audit log migration `20261221000000_rules_audit_and_version.sql` is applied.
- **CSV vs Supabase:** after the first edit in the Rules tab the tables differ from `rules/*.csv` by design (Supabase is the source for the nightly run since PR #35). `.github/workflows/rules-parity.yml` (manual, read-only, counts only) runs `scripts/check_rules_parity.py` and goes red on any difference. UI edits do not run the Python CSV tests; the guardrails above are what checks them.
- **Bundling:** `next.config.ts` `outputFileTracingIncludes` adds `rules/rule_inventory.csv` to `/api/rules`; the production build trace (`.next/server/app/api/rules/route.js.nft.json`) lists it. The reader lives in `src/lib/server/processRulesFile.ts` and only `/api/rules` imports it, so the other functions do not carry the file. A missing file shows a calm "not available" note.
- **Guardrail docs:** `docs/MAX_EDIT_GUIDE.md` (Rules tab vs Claude Code pull requests, recommended branch protection for `main`), CLAUDE.md "Safe to edit vs off-limits".
- **Tests:** `web-tests/rules.test.ts` (made-up rows; real CSVs read for header names only): catalog completeness and columns vs CSV headers, gating, validation, create / edit / revert with audit entries, permission errors, process rules parsing and missing file.

## PR #35 (2026-12-21): Rules UI plan, Phase 1: the nightly planner reads its rules from Supabase

- **What changes:** once merged, the nightly publish reads the 16 `public.rules_*` tables instead of `rules/*.csv`. The CSVs become the seed and backup (still the source for `scripts/build_rules_seed.py`, the tests and every other caller). `rules/rule_inventory.csv` stays repo-only.
- **Loader:** `planner/rules_supabase.py` (stdlib, GET only). Paged reads (limit/offset until an empty page, so a server row cap cannot cut a table short), numbers parsed as Decimal, rows normalized to exactly the `csv.DictReader` shape (CSV header order, `loaded_at` dropped, null -> '', 80 -> '80', long decimals kept), sorted by rule_id (the CSV order). A missing / unreachable / empty table, a missing column, a blank rule_id or status, or a duplicate rule_id fails loudly. Errors carry HTTP status and PostgREST code only.
- **Injection:** `planner/rules.py` `rules_override(rules)` (context manager). While active, `load_table()` (so `sheet.load_rules()`, `build_order_sheets.load_inputs()` yards and the `checks.py` default yards) returns those rows; it needs all 16 tables (no mixing) and is cleared afterwards, also on an error. Default behaviour (no override) is unchanged. No engine math changed.
- **`scripts/nightly_publish.py --rules-source {supabase,csv,auto}`** (default auto: supabase when both Supabase secrets are set, else csv). supabase that cannot load fails with exit 1 before anything is written; never a fallback to the CSVs. Prints the rules source and per-table counts. A live run stamps `planner_run.rules_source` and `rules_snapshot` (`counts`, `latest_audit_id` = max `rules_audit_log.id` or null, `loaded_at`); if those columns are missing (migration not applied: PGRST204 / 42703) the row is written without them and one notice line is printed.
- **Workflow:** scheduled and workflow_dispatch publish runs pass `--rules-source supabase`; pull requests keep the offline dry run on `--rules-source csv`. Cron unchanged.
- **Migration (file only, NOT applied; needs Graham's approval):** `20261221000000_rules_audit_and_version.sql` adds `rules_audit_log` (append-only, RLS on, no policies, service_role select/insert only), `planner_run.rules_source` / `rules_snapshot` (nullable), and recreates `latest_planner_run` / `latest_good_planner_run` (a `select *` view keeps the column list it had when created, so without this the new columns would not show; columns are appended, security_invoker and comments kept). Checked on a throwaway local Postgres only.
- **Parity check:** `scripts/check_rules_parity.py` (GET only, counts only) compares the 16 Supabase tables with the CSVs by rule_id and column, and the whole pipeline-facing rules dict (also order-independent). Exit 1 on any difference.
- **Parity (checked 2026-12-21, read-only):** all 16 `public.rules_*` tables in production Supabase match `rules/*.csv` exactly after normalization (same rule_ids, same values in every column, same row order; 0 differences). The rules delta `20261217000002_rules_delta.sql` is applied remotely (`supabase migration list --linked`). The check read the tables through the linked Supabase CLI as JSON, because the service role key is not on the Mac mini; `scripts/check_rules_parity.py` itself needs `SUPABASE_URL` / `SUPABASE_SERVICE_ROLE_KEY` (for example in GitHub Actions).
- **Tests:** `tests/test_pr35_rules_supabase.py` (52, fake PostgREST, made-up rows; the CSV-vs-Supabase equivalence tests read `rules/*.csv` at run time). `tests/test_nightly_publish.py`: the fake now serves the rules tables; `test_happy_path_order_and_counts` pins `--run-date` (it compared with a fixed date and failed on `main` from 2026-12-19).

## PR #34 (2026-12-18): What-If explanation pop-up and monthly demand sparklines

- **What-If pop-up:** a "How What-If works" button sits next to the What-If toggle (always visible). It opens an accessible dialog (`role="dialog"`, `aria-modal`, Escape and backdrop close, focus moves in and returns, Tab stays inside) explaining in plain words what On does (estimated min / max / safety stock in the browser, extra table columns, one KPI tile, the estimate caveats), what it never touches (nothing saved or sent, tonight's run, Buyer sheets and .xlsx unchanged; "Copy view as CSV" adds what-if min / max columns while On), how to get back (Off, or "Reset to nightly settings") and a glossary of every control. The first switch-on in a browser session shows it as a confirmation ("Got it, turn on What-If" / "Cancel", which leaves it Off); after that, or from the button, it has just Close. Shown-once flag: `sessionStorage` key `planner.whatifHelpShown`, guarded (private mode, server render) with an in-memory fallback. Text and helpers in `src/lib/whatifHelp.ts` (no React).
- **Sparklines:** `planner_minmax.compute()` now carries each page row's `m` (monthly units, oldest first, matching `data['months']`, after despike and the hub pass) on `PlannerRow.m` (not in `as_dict()`). Synthetic hub rows carry the network sum (the hub pass already sums it); real hub rows keep their own yard's history. `publish.build_minmax_rows()` writes it to `details.m` via `demand_series()`: rounded to 2 decimals, whole numbers as ints; left out when missing, shorter than 2, not all finite numbers, or all zeros (the flat dashed mark shows). No migration (`details` is JSONB); `scripts/nightly_publish.py` needs no change. Sparklines get a `<title>` tooltip and label ("Monthly demand, last N months, low X to high Y"); the item panel notes when a synthetic hub series is a network sum.
- **Not changed:** Buyer sheets logic, nightly engine math, `as_dict()`.
- **Tests:** `tests/test_pr34_demand_series.py` (11: rounding, omission cases, existing `details` keys, dict records, compute() carry-through on the made-up planner fixture, synthetic hub sum, real hub own history). `web-tests/pr34.test.ts` (8: `details.m` as published, null cases, label, prompt rule, session key, blocked storage, help content coverage).

## PR #33 (2026-12-18): Next.js web dashboard (Vercel project claude-inventorytool)

- **What:** a read-only Next.js 16 (App Router) dashboard at the repo root (`package.json`, `src/`), on top of the PR #32 publish tables. Look and layout follow Max's planner.html (CSS variables, fonts, header and freshness stamp, yard chips, KPI tiles, filters, paged sortable table, detail panel, "Copy view as CSV"). Only styles and interaction patterns were taken; no planner.html data is in the repository.
- **Planner tab:** every `planner_minmax_rows` row of the chosen run (paged reads of 1000), yard chips, tiles (stocked, rows, synthetic hub rows, A/B/C, changes vs a compared run), search and filters (category, stock status, ABC, hub / spoke / synthetic / regular), sparklines (drawn from a demand series in `details` when one is published; today's `details` has none, so a flat dashed mark shows), item detail panel (plan per week, lead-time demand, safety stock, lot, min, max, role, hub, groups, pack, other `details` keys), night-over-night diff (`prev_run_id`: min/max deltas, stocked changes, new and removed rows). What-if tuning bar (service level, safety stock method, caps, cycles, hub settings, min hits) is **Off by default**; On re-estimates the loaded rows in the browser only. It rescales the published safety stock by z (the demand spread is not published), so it is an estimate; with default settings it reproduces the nightly numbers exactly. Orders per year are not published, so min hits keeps the stocked flag.
- **Buyer sheets tab:** `planner_order_lines` for the run, filters (buyer sheet, yard, section, search), tiles (PO, transfer, check, hold lines, extended cost in view), expandable "why" rows (applied_rules, flags, explanation reasons / check reasons / decisions / open / route notes / figures), and download buttons for each `planner_sheet_artifacts` file.
- **Security:** Supabase Auth email + password (`/login`, no sign-up). Each `/api/planner/*` route checks the signed-in user (401), an optional allowlist (`PLANNER_ALLOWED_EMAILS`, `PLANNER_ALLOWED_EMAIL_DOMAINS`; 403), validates parameters (400), accepts only passed runs, then reads with the service role key on the server. The tables keep RLS with no policies (no migration added). Downloads: plain file name, must be a `planner_sheet_artifacts` row for that run, in `planner-sheets` at `<run_date>/<run_id>/<file>`; returns a 60-second signed URL. API responses are `no-store`; storage paths are never sent to the browser.
- **Vercel env vars:** `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` (server only). Missing ones show a configuration page naming them; the build needs none.
- **How Outwest users sign in:** an admin invites each user in Supabase Auth (Users > Invite, or create with a password); they sign in at `/login`. Keep public sign-ups off in Supabase Auth, or set the allowlist, because any signed-in Supabase user can otherwise read the planner.
- **Needs before it is useful:** migration `20261218000000_planner_publish.sql` applied and a passed planner run. Hard rule 6 / decision 10 (no planner front end on Vercel) still stands in CLAUDE.md: Graham to confirm and update it. Preview builds only.
- **Tests:** `web-tests/` (70, node:test, made-up data: auth gating 401 / 403 / 503 / 200 for all five routes, download validation and path traversal, CSV escaping, paging, diff, what-if, sparkline, env). CI job `dashboard` (npm ci, tsc, tests, build). Python suite unchanged.

## PR #32 (2026-12-18): nightly planner compute and Supabase publish

- **Migration (file only, NOT applied; needs Graham's approval):** `supabase/migrations/20261218000000_planner_publish.sql` adds `planner_run` (one row per run: night_id, run_date, running / passed / failed, engine_mode `standalone_config` / `standalone_rules`, counts only), `planner_minmax_rows`, `planner_order_lines` (section `ready_po` / `ready_transfer` / `check` / `hold`), `planner_sheet_artifacts`, the views `latest_planner_run` / `latest_good_planner_run` (security_invoker) and the private Storage bucket `planner-sheets` (guarded, so plain Postgres skips it). RLS on, no policies, grants to service_role only, append-only.
- **`planner/publish.py`:** pure payload builders (`build_minmax_rows`, `build_order_lines`, `build_sheet_artifacts`), `validate_publish_payload` (columns, required values, enums, non-negative counts, primary keys; messages carry counts and column names only) and `resolve_engine_config` (`--engine-config FILE` or `PLANNER_ENGINE_CONFIG_JSON`, parsed in memory, never logged).
- **`scripts/nightly_publish.py`:** reads `latest_good_night` (refuses on no row, never an older night), the night's staging rows with paging (optional views only when their load_log row passed), runs the PR #31 pipeline (now `scripts/build_order_sheets.py run_pipeline()`, shared, no copy) into a temporary folder, then inserts `planner_run` (running), min/max rows, order lines, uploads the files to `planner-sheets/<run_date>/<run_id>/`, inserts the artifact rows and marks the run passed with its counts. A failure after the run row exists marks it failed with a note of stage and error type / HTTP status only. `planner_run` missing: "planner_run table missing, skipping publish", exit 1 on schedule, 0 otherwise. `--dry-run` writes nothing (offline with `--staging-json`, GET-only with Supabase credentials, or an offline self-check with neither). Output: counts, ids, engine_mode, PASS/FAIL only.
- **Workflow:** `bistrack-nightly-load.yml` gets job `nightly-publish` (after a successful scheduled load; `workflow_dispatch` input `publish_only` skips the BisTrack pull; pull requests run a dry run with no secrets). Cron unchanged. Needs the GitHub secret `PLANNER_ENGINE_CONFIG_JSON` for hub departments (else `standalone_rules`, no synthetic hub rows).
- **Open:** holds are counted off-sheet by the builder, not put on sheets, so `hold_lines` (rows in the `hold` section) is 0 today. Retention of runs and Storage files is not decided.
- Tests: `tests/test_nightly_publish.py` (46, local fake Supabase, made-up codes).

## PR #31 (2026-12-18): history merges in the order sheets; planner min/max with no planner.html

- **Why one GJ transfer section was blocked on 2026-12-18:** the item is the new code of an all-yards history merge, and Grand Junction's 12-month sales sat on the old code. The transfer check read BisTrack's 12-month sales without the merge ("sold none in 12 months"), while `suggest.py` already added decided merges, so the two disagreed. Re-run on the same night: with merges applied the block is gone; with `--no-history-merges` it comes back.
- **`planner/history.py` (new):** one set of merge rules for every reader of sales history: active rows only, codes on strip().upper(), a yard row beats an all-yards row, `A;B` yard lists, chains followed per yard, loops never followed, two rows sending one old code to two new codes in one scope are both left out (rule 11). `planner/rebuild_minmax_data.py` now uses it (chains followed; `build_merge_maps()` keeps its shape).
- **Order sheets apply merges:** `planner/sheet.py apply_history_merges()` adds each old code's 12-month sales at a yard to its new code's row there (old rows keep their own; unknown or missing rows are never made up). `planner/order_sheets.build_order_sheets(apply_history=True)` runs it first, so the transfer check, days left and suggested quantities read the merged number. Each row carries `sold_12m_own` and `history_applied`, and `suggest.py` uses them instead of adding a merge twice. Transfer lines say "applied" with both numbers. HM0002 / HM0003 stay undecided and are never applied (sheets and rebuild). Real data 2026-12-18 (counts only): 116 usable merge rules, 84 applied, 204 old-code rows added, 13 new codes with no sales row at that yard.
- **Standalone min/max (no `--planner-html`):** `scripts/build_order_sheets.py` rebuilds the planner data from the latest good night's SV 782 / 785 / 786 (decided merges applied), despikes it and runs the same engine. Top group `g`: `--prior-data` (an earlier `planner_data_<date>.json`, written to `--out` every run), else SV 907 Group L1 (`rebuild_minmax_data.product_groups_from_sv907`), so categories no longer collapse to one (11 of 12 on 2026-12-18). Items get category, hub_group, abc_by_yard and unit_cost_by_yard from the rebuilt rows as from planner.html. `--planner-html` still works and stays the min/max source when given, with a counts-only rebuilt-vs-page line. `--no-rebuild` and `--no-history-merges` turn the new parts off.
- **Engine config with no planner.html** (`planner_minmax.engine_config_from_rules`): hub yard from `hub_items` category rows, bunk counts from `pack_sizes` order_by bunk rows, steel lift groups from gen.py; box, lift and receipt-lot lists empty (engine defaults; steel in 10s as PK0177 / PK0181 say). Nothing is copied from planner.html into the repository.
- **Open (not picked):** (1) No rules table maps BisTrack product groups to the planner's four hub departments, so with rules alone no row is a hub row and no synthetic hub row is built. `--engine-config FILE` (kept outside the repository; `--save-engine-config` writes one from planner.html once) supplies them; with it the 2026-12-18 run builds all 182 synthetic hub rows with no planner.html. A `hub_departments` rules table needs Max's list. (2) planner.html sends Eagle and Glenwood insulation through a Glenwood hub; `hub_items` HB0003 says GJ is the insulation hub for Eagle, Glenwood and Montrose. Standalone follows HB0003 unless an engine config says otherwise. Question for Max (docs/pending-answers.md).
- Tests: `tests/test_pr31_history_standalone.py` (41, made-up codes).

## PR #30 (2026-12-17): SmartViews 782/785/786, pairs.txt reconciliation, and rebuild_data.py port

- **SmartViews 782 (Stock), 785 (Demand), 786 (Lead Time):** Added to bistrack/client.py (ALLOWED_SMARTVIEW_IDS), bistrack/smartviews.py (filters_confirmed=False, default_filters={} pending live probe / Hugh confirmation), scripts/nightly_load.py (OPTIONAL_SMARTVIEWS, fail-soft, never fails the night), and scripts/probe_smartviews.py (counts-and-headers-only check).
- **Supabase staging migration (NOT applied):** supabase/migrations/20261217000001_sv782_sv785_sv786.sql adds public.bistrack_sv782, public.bistrack_sv785, public.bistrack_sv786 (RLS on, service_role select/insert) and extends load_log_smartview_chk. latest_good_night is unchanged.
- **pairs.txt reconciliation:** Reconciled Max's 72-pair pairs.txt against rules/history_merges.csv (9 already present, 0 conflicts, 63 new canonical SSMA pairs added as HM0056..HM0118, yard=ALL, total 118 rows). Pinned applied 20261215000002_rules_delta.sql in scripts/build_rules_seed.py and generated unapplied supabase/migrations/20261217000002_rules_delta.sql (63 inserts, NOT applied).
- **rebuild_data.py port (planner/rebuild_minmax_data.py + planner/planner_minmax.py):** Ported Max's min/max data builder (legacy-to-canonical merges, 52-week/13-week/24-month demand aggregation, 5-step ASAP lead-time fallback with -1 day min-1 clamping, unit cost derivation, short-history yard annualization, and sales-weighted seasonality with n / (n + 10) shrinkage). Added rebuild_from_staging() (gated by optional_view_rows) and planner_minmax.page_with_data() so planner_minmax.compute() runs directly on rebuilt data with or without planner.html.


## Max's rules of 2026-12-17 and SV 907 fallback routing (2026-12-17)

**Branch:** `sv907-routing-and-max-rules` (PR #29). One `rules/*.csv` row changed (SK0238); one new migration file, `supabase/migrations/20261215000002_rules_delta.sql`, written only, NOT applied (needs Graham's approval; one UPDATE of SK0238). No `original/` file or applied migration changed; `build_rules_seed.py --check` is clean. No network, Supabase or BisTrack call; the tests use made-up codes, POs and labels (plus a few real rule ids, SK0238 and HB0005-HB0012, and the one named GJ item in `tests/test_max_rules_1217.py`; `tests/test_pr29_sv907_and_max_rules.py` uses made-up codes only).

**What is built.**
- **SV 907 fallback routing** (`planner/sheet.py` `fill_categories_from_sv907`): planner.html and explicit `category` / `hub_group` stay primary; `items_from_sv907` and `SV907_NEVER_FILLS` are unchanged. A lookup Product Group -> (category, hub_group) is built from items that already have both a routing key and a 907 group. An item with no category gets one only from a PURE group (every known item routes the same way), marked `category_source = sv907_product_group` and named in the line's Note. SPLIT and unknown groups stay on the Unrouted review file. Wired into `scripts/build_order_sheets.py` right after the 907 fill ("SV 907 category fallback: ..." line, counts only); `build_order_sheets()` itself takes items as given.
- **Rule 2, shared pack counts** (`planner/planner_minmax.py`): `parse_packs()` reads the page's Firestore `config/packs` document (`{"rows": {"<yard>|<CODE>": {"q": n}}}`, confirmed from planner.html's pack dialog and `applyPacks()`); `compute(page, packs=...)` applies it after the hub pass as the page does (steel: lift n, no half lift; drywall: bunks of n; other: packs of n). Empty by default. Lead-time (`S.ovr`) and hand-set safety stock (`S.ssItem`) are per-browser localStorage and stay ignored. The pack rides in the `planner_minmax` figures (`pack_set`, `pack_unit`); `suggest.py` uses it on PO lines with no `pack_sizes` row (rule id `planner_pack`); a `pack_sizes` row with another multiple is `pack_rules_disagree` (no number). CLI: `--planner-packs FILE` (outside the repo, needs `--planner-html`), one counts-only line.
- **Rule 3, hub rows** (`planner/suggest.py`, `planner/order_sheets.py`): the spokes' shortfalls are never added. A PO at a yard other yards get the item from (`hub_spokes`), or with a planner hub row (role `hub`), orders back to its own max after transfers out: max - (free + open POs after the customer PO exclusion + transfers in - open SV 837 transfers from the hub). Container items get the same formula; the old 7.5 vs 7.9 "question for Max" note is gone. Riding lines (into Eagle) stay check lines with their own suggested quantity. `spoke_needs`, `spoke_need()` and `build_order_sheets(add_spoke_shortfalls=...)` are removed. The 7.10 network check stays flagged.
- **Rule 4, skips and holds**: a permanent skip wins over any min/max override (0, flagged when the override is non-zero); `skip_vs_override` is no longer an open decision. A temporary hold (skip_type `hold`, a one-time duration, or a reason matching `HOLD_RE`, the regex of Max's `build_minmax.py`, unless the duration is `permanent`) gives no number and never sets 0/0; a permanent skip beats a hold on the same line. SK0238 (one GJ item) re-tagged from skip to a one-time hold with no date: `decision_ref` "Max 2026-12-17 Q18", `pending_on` set, listed in `docs/pending-answers.md`. Off-sheet count key is now "hold: temporary hold (one-time or until a date)".
- **Rule 5, GJ transfers**: on a transfer out of Grand Junction the override / planner min/max wins over SV 893 at both yards (flag, not a stop; SV 893 not loaded is a flag too). Exceptions, from data: hub_items rows at GJ with `source_ref` in `GJ_BISTRACK_SOURCE_REFS` (`container_items`, HB0005-HB0012) plus `GJ_BISTRACK_ITEMS` (1 named item): GJ's min/max on the transfer is SV 893's (rule id `SV893`); no SV 893 row means no number (needs_data), unless the receiving yard needs nothing (then 0). Other transfers keep `transfer_minmax_override_vs_bistrack`. GJ POs are unchanged.

**Real data (latest load, 2026-12-17; local run, counts only, output outside the repo).** Fallback: 1,669 routed items carry a 907 group; 139 pure groups, 5 split; of 3,341 uncategorized items with a group, 798 routed, 285 left (split), 2,258 left (unknown group). None of the 798 is on a sheet yet (no override and not in planner.html). Against `HEAD` on the same input: 511 lines to 490; PO lines 240 and transfer lines 16 unchanged; 20 skip-vs-override check lines gone (the skip wins: 0); 11 hub PO quantities changed (2 up for transfers out, 9 down as spokes are no longer added); 1 GJ container transfer now waits on GJ's SV 893 row; rounding-over-max lines 2 gone, 1 new (from the quantity changes); holds off the sheets 4 to 11. SV 893 had 70 rows that night (3 at GJ, none for the 9 exception items).

**Choices to confirm.**
1. The named GJ item is a code list in `planner/suggest.py` (`GJ_BISTRACK_ITEMS`): no rules table has a field for "GJ keeps BisTrack" without changing routing, and a new table needs a schema migration. Move it to a table if the list grows after Monday's v3 load.
2. Rule 5 applies to transfer lines only; a GJ PO for a container item still uses its override (the hub_items notes say "keep BisTrack's numbers": confirm for POs too).
3. The HOLD regex also turns SK0237 (another GJ item, same "can wait" reason), SK0098, SK0342 and the `leave_alone` rows SK0336, SK0435-SK0437 into holds (no number instead of 0; all stay off the sheets). Only SK0238 was re-tagged in the CSV.
4. A shared pack that differs from a `pack_sizes` row stops the line (rule 11) instead of replacing it.
5. HB0001's notes still say "Hub POs for ceiling tile include the yards' shortfalls (7.9)"; rule 3 supersedes that. Fix the note in the next rules delta.

**Tests:** new `tests/test_max_rules_1217.py` (36 tests: fallback pure/split/unknown/hub, counts, order line note; packs parse/apply/steel/drywall/yard keys, suggest pack and conflict, CLI; skip vs override, hold regex cases, permanent vs hold, SK0238 row; GJ transfers planner/override win, non-GJ still a decision, containers and the named item keep SV 893, missing row, no-need zero, GJ PO unchanged). `tests/test_hub_shortfalls.py` rewritten for rule 3 (12 tests). Updated: `test_suggest.py`, `test_planner_minmax.py`, `test_order_sheets.py`, `test_order_summary.py`, `test_sv907_908.py` (fallback line), `test_max_reply_1215.py` and `test_rules_tables.py` (2026-12-17 decision refs). New `tests/test_pr29_sv907_and_max_rules.py` (60 tests, made-up codes only: fallback pure/split/unknown, planner primary, `optional_view_rows` gate pass/fail/row-count/no log, Unrouted vs routed line; hub formula, spokes not added, cover from stock, transfers out tipping to min, planner hub role; permanent skip vs override, hold type, HOLD regex words, permanent duration, expired/unexpired holds, skip beats hold; GJ override/planner win, SV 893 not loaded, non-GJ decision, container and named-item exceptions, PO unchanged; packs parse/default/ignored values, apply by unit, browser-local overrides ignored, dataset figures, suggest pack, conflict, agreement, transfers). Full suite 496 tests, all pass; error tests 14/14 (`test_report.py --fail-on-other` exit 0); `build_rules_seed.py --check` clean.

## SmartViews 907 and 908 (2026-12-17)

**Branch:** `smartviews-907-908-1217`. No `rules/*.csv`, `original/` file or applied migration changed; one new migration file, NOT applied (needs Graham's approval). No test weakened. No network, Supabase or BisTrack call; the tests use made-up codes, POs and labels.

**What is built.**
- `bistrack/`: 907 and 908 added to `ALLOWED_SMARTVIEW_IDS` (SmartView IDs only; the three endpoints are unchanged). `smartviews.py`: 907 "Planner - Product Group by Item v1", filter `ProductCode` ""; 908 "Planner - Open Customer PO Lines v1", filters `Branch` "", `ProductCode` "", `Show` "A" (every open PO line with its Customer PO flag, so the planner sees the transfer-linked lines and the Saved POs itself instead of BisTrack's flag deciding alone). Both `filters_confirmed` (Hugh's email).
- Nightly load (`scripts/nightly_load.py`): 907 and 908 are `OPTIONAL_SMARTVIEWS`, pulled after the six and never deciding the night. Staging table missing (migration not applied): "sv907 table missing, skipped", no `load_log` row, night decided by the six. Table present but the pull or an insert fails: `load_log` row with status fail, a WARNING line, night not failed. The night note adds "optional (not counted): 907 passed, 908 skipped (table missing)". A test shows the six's `load_log` rows and staging rows are identical with and without the optional views.
- Migration `supabase/migrations/20261217000000_sv907_sv908.sql` (written only, NOT applied): `bistrack_sv907`, `bistrack_sv908` in the Session 4 shape (night_id, row_num, data jsonb), RLS on, no policies, comments; `load_log_smartview_chk` replaced in one statement to allow 907 and 908 (no table or data dropped); `select, insert` granted to `service_role` only. `latest_good_night` is unchanged (optional views do not change a night's status). The rules-seed pins (`scripts/build_rules_seed.py`) list only the rules migrations, so the new file does not touch them; `--check` is clean.
- Planner gate (`planner/sheet.py` `optional_view_rows`): a failed optional load can leave some rows (nothing is deleted), so 907/908 rows are used only when that night's `load_log` row for the view has status pass and `row_count` equal to the rows read. Otherwise the dataset is treated as not loaded for that night (today's behaviour) with one counts-only data note. The staging input gets an optional `supabase.load_log`.
- 908 to the customer PO list (`customer_po_lines_from_sv908`): only Customer PO = Y lines; yard from `Branch ID` through `yards.branch_id` (as 846), `Branch Code` only if the view has no Branch ID; quantity `Open Qty Stock Units` (846's unit), falling back to `Open Qty` when it is 0 or blank (flag "Saved PO: quantity in PO unit, may differ from stock unit"). Saved POs (PO Number 0 or blank) get a key of their own per row, so they never merge. Every header it needs is in one table (`SV908_COLUMNS`); a missing one means the list is not loaded (today's behaviour) with the reason. Extra columns are ignored.
- `check_customer_po` (error 4): an SV 908 exclusion reads "PO N: Q excluded as a customer order (SV 908: <reason>)"; a 908 line with no 846 line reads "SV 908 has ... with no matching open PO line in SV 846; check the PO". Still a FLAG (no rule makes it a block). A Saved customer line is flagged and excludes nothing: RULES.md 3.2 says open POs are "846, plus 820 for saved/stale POs", so 846 has no Saved POs and nothing is on order to take it from (no stale-list noise, no wrong exclusion). Transfer-linked lines: below. Rows without the new keys (a list given in a fixture) give exactly the old wording.
- 907 item details (`items_from_sv907`): fills blank `product_id`, `description`, `product_group(_id)`, `group_l1..l3(_id)`, `product_type(_code)`, `special_zz`, `product_deleted`. Precedence: explicit input > SV 894 > planner.html > 907 (it runs last and never overwrites). Codes match on strip().upper(); rows of one code that disagree leave the field blank (counted). The header table is `SV907_COLUMNS` (several spellings tried for the unconfirmed group-level headers); a missing header is counted and noted, never guessed.
- `planner/order_sheets.py`: Product Deleted = Y and Special zz = Y put a flag in the line's Flag column (`item_flags`); no line is moved or dropped.
- `scripts/build_order_sheets.py`: reads `staging["907"]` / `staging["908"]` and `load_log`; prints "SV 908 customer PO lines: ..." (customer lines, transfer-linked kept, Saved lines, PO-unit fallback, excluded lines, matched / unmatched to 846: counts only, no quantities), "SV 907 product groups: ..." and "categories: ..." (items with a category, with a 907 group, both, 907 group but no category, and with `--planner-html` how often 907's product group equals planner.html's own group `g`).
- `scripts/probe_smartviews.py`: pulls 907 and 908 (Show "A") and prints counts only: 908 Y/N, by Customer PO Reason, by Linked Order Type (Y lines), reasons where the linked type is Transfer, PO Number 0 rows, stock-unit-0 / Open-Qty-above-0 rows, distinct branches; 908 vs 846 on (PO Number, Branch ID, Product Code) both ways, and 846 rows with PO Number 0; 907 rows, distinct and duplicate codes, blank group, distinct groups / L1-L3 / types, Special zz = Y, Product Deleted = Y, and which `SV907_COLUMNS` headers were found. Reason and linked-type labels are printed only when they look like labels (at most 15 distinct, 40 characters), otherwise only their count. Still always exits 0; the probe workflow runs on this PR (it touches `scripts/probe_smartviews.py`).

**Without 907 / 908, nothing changes.** Proved by running `main`'s `scripts/build_order_sheets.py` (from `git archive main`, in a temp folder) and this branch's on the same inputs: `tests/fixtures/order_sheets/weekly.json` and a made-up old-style staging input give byte-identical .xlsx and HTML files and identical printed lines. The customer PO list stays missing with the old text and suggest still says "customer PO list not given" (tests).

**Recommendation on Hugh's Transfer question.** Keep transfer-linked PO lines as stock (on order), not customer orders. The rules treat stock bought at one yard for another yard as network stock: RULES.md 6.4 (a PO is ordered at one yard and transfers go to other yards, keyed from the PO), 7.9 (the hub's order includes the transfers to its yards, so that stock is part of the hub's own cover), 8.5 (open transfers count as on order at the receiving yard). The customer rule is about a customer's order (RULES.md 17, 12/7 evening: PO 8307's 184 of 3270 "are a CUSTOMER order, not stock"; 12/7 night: Hugh asked for "Linked SO on customer PO lines"). So Hugh can leave the flag as it is (the planner pulls Show "A" and decides); if he prefers, dropping Transfer-only links from the Customer PO flag would match the rules. Built as one named setting, `planner/sheet.py` `SV908_TRANSFER_LINKED_IS_CUSTOMER = False`: Customer PO = Y lines whose Linked Order Type is Transfer and whose reason names nothing else (no drop-ship / special / zz word, code not zz) stay in on order and are flagged "linked to a transfer order ... kept in on order"; counted as `transfer_linked_kept`. Hugh's 5 such lines are the ones to check first. One thing the rules do not settle: when the transfer is also open in 837, the receiving yard counts it (8.5) while the ordering yard still counts the PO, the same as for every PO-to-transfer line today.

**Choices to confirm.**
1. 908 pulled with Show "A" (not "C"), so N lines come too (counted, not used).
2. Optional views never fail the night; a failed 907/908 makes the planner fall back to today's behaviour for that night (Graham's preference). The planner trusts an optional view only with a passing `load_log` row and equal row count.
3. Transfer-linked customer lines kept in on order (above). The "names nothing else" test uses the words in `SV908_OTHER_REASON_WORDS` (direct, drop, special, zz): Hugh's reason labels are not confirmed; fix the words after the probe.
4. Saved PO customer lines exclude nothing (846 has no Saved POs, RULES.md 3.2); flagged with the PO-unit warning when the quantity is Open Qty.
5. The customer exclusion stays a FLAG with the new wording; error 4 keeps `@needs_decision` (text updated: SV 908's flag is now the candidate convention, to confirm with Max/Hugh along with the Transfer question). The test itself is unchanged.
6. Routing `category` is never filled from 907. `original/gen.py` `cat()` (planner/planner_minmax.py `category()`) needs the planner's line group and hub department besides the group, and 907 is not known to carry the line group, so there is no exact documented map. Items with a 907 group and no category stay on the Unrouted review file (counted as `only_907_no_category_left_blank`). The `907_vs_planner_g` counts (with `--planner-html`) show whether 907's group is the planner's own `g` vocabulary.
7. Special zz = Y: `original/gen.py:251` leaves ZZ codes off the sheets ("Special orders (zz_SO) ... aren't on here", gen.py:589 and 726), but no rules-table row says so, so it is a flag only (rule 10: rules go in tables). Product Deleted = Y: a flag only.
8. 907's Description fills a blank description after 894 (input > 894 > 907).

**Open questions.**
- For Hugh: the Transfer question (recommendation above); the exact Customer PO Reason and Linked Order Type labels and the 907 group-level headers (the probe prints them; then fix `SV908_OTHER_REASON_WORDS` and `SV907_COLUMNS`); whether "paging off" means the API still pages (if BisTrack returned every row on page 1 regardless of page size, the client stops with "paging not advancing": the probe's pages count shows it); whether any Saved PO lines appear in 846 (the probe counts 846 rows with PO Number 0).
- For Max (rule 11, not picked): should zz special-order items come off the sheets as gen.py did (needs an item_skips row or a new match type); should deleted products come off; may a 907-to-routing-category map be written (only from an explicit table).
- Not built: Saved POs that are stock (Customer PO = N, PO Number 0) are still not counted as on order anywhere (they are not in 846; RULES.md 3.2 names 820 for them). 908 Show "A" now carries them; using them is a separate decision. `item_skips` SK0408 (product_group Tools) could be matched against 907's Product Group once the vocabulary is confirmed; skip matching by product group is still not built.
- Apply `20261217000000_sv907_sv908.sql` (Graham's approval), then the nightly load stores 907/908 and the planner can use them from a fetched staging input with `load_log`.

**Tests:** `tests/test_sv907_908.py`, 35 tests (optional-view gate, 908 mapping: Y/N, reasons, Branch ID and Branch Code, Saved POs and no merging, PO-unit fallback, transfer-linked kept and the setting, missing headers; inputs from staging with and without 908; check wording old and new; suggest with and without 908; 907 fill, precedence, conflicts, missing headers, gate; item flags; `build_order_sheets` CLI counts lines, old-style input unchanged, flags on the line; probe aggregates counts only and exit 0). `tests/test_nightly_load.py`: 8 optional-view tests and 4 migration tests (existing tests updated for the two extra pulls). `tests/test_bistrack_client.py`: allowlist and filters. Full suite 377 tests, all pass; error tests 14/14 (`test_report.py --fail-on-other` exit 0); `build_rules_seed.py --check` clean; `docs/test-status.md` regenerated (error 4 decision text).

## Unit cost from planner.html (2026-12-16)

**Branch:** `planner-unit-cost-1216`. No `rules/*.csv`, migration, workflow, `bistrack/` or `original/` file changed; no check changed; no test weakened. No network, Supabase or BisTrack call. No Outwest data in the repository.

**What is built.**
- `planner/planner_minmax.py`: each planner row carries `uc`, the page's cost per unit (its 24-month average cost; the unit the page's min/max, and so every suggested quantity from it, is in). Only a number above zero is a cost (`page_unit_cost`); blank, 0, NaN, negative or text is no cost. `items_from_planner` now also fills `unit_cost_by_yard` {yard: cost} for each item. It is per yard because the page's cost differs by yard.
- Not filled, and counted: no cost above zero on the page (`cost_missing`); the page has two rows for one yard and item with different costs (`cost_conflict`); a synthetic hub row (the hub yard has no row of its own, so the page copies the first spoke's cost onto it) unless every spoke with a cost agrees (`cost_hub_borrowed`). An explicit `unit_cost` on the item, or an explicit by-yard cost, always wins and nothing is filled over it.
- `planner/order_sheets.py`: a line's cost is its yard's `unit_cost_by_yard`, else the item's `unit_cost`, else none. Zero, negative, blank, NaN or text is no cost (a cost of 0 used to read as a free item with a $0 line). A line with no cost is not in the PO total and the vendor band says "N lines with no cost" (as before). `sheet_counts` gains `po_lines_costed` and `po_lines_no_cost`.
- `planner/order_summary.py`: when any PO line has no cost, one sentence under the cards says how many, so the purchase total is not read as complete.
- `scripts/build_order_sheets.py`: the `planner.html:` line adds `unit_cost_filled`, `unit_cost_missing`, `unit_cost_conflicts`, `unit_cost_hub_borrowed`; each sheet line adds `po_costed` and `po_no_cost`. Counts only.
- Tests: `tests/test_unit_cost.py` (23 tests, made-up data).

**Real data (latest load, 2026-12-16 12:38).** 4,032 planner rows: cost filled for 3,886 (yard, item) pairs, 68 have no cost on the page, 0 conflict, 78 hub rows left blank (the spokes' costs disagree). Of 201 PO lines, 181 have a cost and 20 do not (16 hub rows with disagreeing spoke costs, 3 with no page cost, 1 not in the page). 12 of 14 sheets have a non-zero PO total; the other two have no PO lines (hub, blocked; unrouted review).

**Choices to confirm.**
1. The cost is the page's 24-month average cost per page unit. It is not the latest receipt cost (SV 866 would be that; no check uses it yet).
2. A hub line whose spokes disagree on cost gets no cost rather than the first spoke's (the page's own rule). A rule for it (average? the hub's own latest cost?) is for Max.
3. An override may be in a different unit from the page's; its dollars would then be wrong. The page's unit (`u`) is not compared with a stock unit because SV 894 has none in these datasets.
4. The line cost is a guide for the buyer, not the price on the PO. PO totals exclude lines to check and transfers.

## Planner min/max and categories from planner.html (2026-12-16)

**Branch:** `planner-minmax-1216`. No `rules/*.csv`, migration, workflow, `bistrack/` or `original/` file changed; no check changed; no test weakened. No network, Supabase or BisTrack call. No Outwest data in the repository: the tests use a made-up planner page.

**What is built.**
- `planner/planner_minmax.py` ports the planner page's engine section (page script lines 1-101) with the default settings, as `original/calc.js` runs it (localStorage cleared, no `config/packs`, no `minmax/` documents, no lead-time or safety-stock overrides). `load_planner_page()` reads the data block and the constants (YARDS, BUNK, LIFT, HUB / HUB_GW / GW_NET / HUB_LEAF, BOX, DW_RCPT, STEEL_LG) from the page at run time; no constant value is copied into the repo, and a missing block fails loudly. It also reads the page's own `store.get` defaults and the `fm` formula; if they no longer match `DEFAULTS`, `compute()` refuses. `despike()` is `original/despike.py`'s row logic (run before compute, RULES.md 2.7). `compute()` gives min, max, stock, ABC, role (hub / spoke), synthetic hub rows, hub department and the figures (plan per week, safety stock, lot, lead days). `category()` is `original/gen.py` `cat()`; `hub_group()` maps the planner hub departments to the hub_items words (ACT, grid, insulation, stucco).
- `planner/suggest.py`: an active override still wins. With none, the planner min/max is used when the optional dataset `planner_minmax` has the (yard, item): rule id `planner`, reason naming planner.html and RULES.md 1.6. On a PO a different SV 893 min/max is a flag; on a transfer it is the open decision `transfer_minmax_override_vs_bistrack` (no number, rule 11), exactly as for an override. A planner row with stock False (fewer orders than the page's threshold, no min/max on the page) is 0/0. Not in planner.html: no number, the reason says so. Spoke needs for hub POs use the same lookup.
- `planner/order_sheets.py`: a planner line is judged like an override line (a number, or "Check before ordering" with the reason). The count "not judged: no active minmax override (no planner min/max)" becomes "not judged: no override and not in planner.html" when planner data is given (old wording otherwise). Seller column: `abc_by_yard[yard]`, else `abc`. The Start tab and `planner/order_summary.py` wording follow.
- `planner/sheet.py`: optional dataset `planner_minmax` (`OPTIONAL`: not listed as missing when absent, so inputs without it behave exactly as before; `add_dataset()` adds it).
- `scripts/build_order_sheets.py --planner-html PATH`: refuses a path inside the repo; loads, despikes, computes, adds the dataset and fills blank item `category`, `hub_group` and `abc_by_yard` (explicit input and SV 894 fills unchanged; yards that disagree leave the field blank and are counted). Prints one counts-only line.
- `scripts/check_planner_minmax.py --html PATH --ref REF.json [--despiked]`: compares compute() with a reference dump (calc.js fields y, c, min, max, stock, abc, role, syn); counts only; exit 1 on any mismatch or missing row.

**How faithful.** Checked three ways, all on made-up data: (1) the test page's script (same structure as the engine section) run in node gives the same min, max, stock, ABC, role, synthetic flag and hub on all 112 rows (17 synthetic hub rows), raw and after despike; (2) locally, the real engine script (made-up constants and rows swapped in, temp folder, counts only) gave 112/112 rows and 0 mismatches, raw and despiked; (3) the loader read every constant block of the real script and found its defaults equal to `DEFAULTS`. JS semantics kept: null as 0 in arithmetic, NaN propagation (a yard outside YARDS has no ABC: min/max NaN, given as None, and suggest gives no number), left-to-right sums (Python's compensated `sum()` not used), stable sorts with first-of-ties picks, JSON-clone synthetic rows, `?? null` for the hub unit cost, `r.lot` only for DW_RCPT codes with no pack, `max(1, dwF*cyc)`, bunk rounding of min, steel min to 10s at 99.9%, the numeric compare in steelQty's 16 ft test, and month after `asof` for the season index.

**Not ported, or possibly different on real data (listed, not guessed).**
- Only the min/max part of calc(): the page's own order quantity (`need` / `buy`: position = on hand + on order from uploaded stock, then pack / lift / receipt-lot rounding) is not used. The sheets keep suggest.py's position (free stock + open POs after the customer PO exclusion + transfers in) and the rules' pack sizes.
- Hand-set packs (`config/packs`), lead-time overrides (`S.ovr`) and safety stock set by hand (`S.ssItem`) are absent, as in calc.js today. If people set these in the live page, the page view and calc.js differ; the port follows calc.js.
- `build_minmax.py` is not in this repository, so anything it adds after calc.js is not ported. The `buyers.json` min/max overrides are the `minmax_overrides` table already (RULES.md 1.6).
- Edge cases the made-up data does not reach: last-bit differences between V8's and the platform's `Math.log` (only in zOf, constant inputs); JS `\s` vs Python `\s` on unusual Unicode spaces; a line group named like an object prototype key (`constructor`); a row with a missing (not null) `ln`, `h` or `sd` field (JS NaN, here 0).

**Choices to confirm.**
1. A skip with no skip_duration wins over a planner min/max (0, as for a skip without an override); `skip_vs_override` stays about override rows only.
2. A planner row with stock False is taken as 0/0 (order on demand): nothing suggested, the line is not on the sheet.
3. On a PO the planner min/max is used even when SV 893 differs (flagged), as for an override.
4. A planner min/max that is NaN on the page (no ABC or season index) gives no number: "Check before ordering".
5. New (not asked for, rule 11): when the hub yard's min/max comes from a planner hub row (already network demand), the spokes' shortfalls are not added to the hub PO (RULES.md 7.9 would add them on top); the line names the conflict. An open question (rule 11), like the container items.
6. Lines come only from SV 894 stock rows and overrides, as before; a planner row for a (yard, item) not in SV 894 adds no line. Synthetic hub rows give the hub yard a min/max when SV 894 has a stock row for it there.
7. `check_planner_minmax.py --despiked` means "despike the page first" (the reference came from calc.js on despike.py's output).
8. Item details: codes match on strip().upper(); filled entries use the stock data's spelling; `items_from_planner` also adds entries for planner codes not in the stock data (harmless: no line).
9. `compute()` refuses when the page's own defaults change, instead of computing with stale ones.

**Real-page check (2026-12-16, Mac mini, outside the repo).** The real planner.html's own engine (page script up to `window.__planner`, default settings, no packs: what calc.js runs) was run in node and compared with `compute()` by `scripts/check_planner_minmax.py`: 4,032 rows (182 synthetic hub rows), 0 mismatches on min, max, stock, ABC, role and synthetic flag, both raw and despiked. calc.js itself was not run (it needs playwright, which is not installed); the node run executes the same page code.

**Still needs (calc.js / build_minmax.py / gen.py or the planner's owner).** A calc.js dump of the real page (`node original/calc.js`, outside the repo) checked with `scripts/check_planner_minmax.py` to confirm the port on real rows; `build_minmax.py` (if it changes min/max after calc.js); whether the live page's hand-set packs should be read; the hub-row vs 7.9 question above (an answer from the planner's owner); whether gen.py's planner order quantity (need / buy) should replace suggest.py's.

**Tests:** `tests/test_planner_minmax.py`, 47 tests (loader and missing blocks, settings drift, zOf, fm, packs, steelQty, a hand-computed item, bunk and steel rounding, receipt lot, minHits, the safety-stock cap, spokes, hub rows with and without a GJ row, Glenwood insulation, ABC, node parity if node is present, despike parity with `original/despike.py`, `cat()` parity with `original/gen.py` via ast, item fill, suggest with planner min/max, order sheets, both scripts). Fixture: `tests/fixtures/planner_minmax/` (made-up page, its generator, the node runner and the reference dumps). Full suite 329 tests, all pass; error tests 14/14; `build_rules_seed.py --check` clean.

## Hub POs add the spokes' shortfalls (2026-12-15)

**Branch:** `hub-shortfalls-1215`. No `rules/*.csv`, migration, workflow, `bistrack/` or `original/` file changed; no check, routing or buyer changed. No network, Supabase or BisTrack call.

**What is built (RULES.md 7.9).**
- A PO at a yard that other yards get the item from (a transfer from it, or a need that rides its order, by the same routing the sheets use) is a hub PO. `order_sheets` runs `suggest()` for each spoke under the existing rules and passes the results to the hub's `suggest()` as `spoke_needs`. A spoke's shortfall is a transfer's whole-pack need before the hub's spare caps it (`figures['need']`), or a riding line's PO quantity; 0 when the rules give 0.
- The transfers T come off the hub's position. If that leaves the hub at or below its min, the hub orders up to max from there: (max - position) + T. If the hub stays above min, it covers them from stock and orders nothing. Ceiling tile (ACT) hub POs use the same sum (7.9, second sentence). Pack rounding and the over-max check run on the total, measured after the transfers go out.
- The hub line's Note names the yards and quantities ("incl. 35 for Eagle, 30 for Montrose (RULES.md 7.9)"), and its figures carry `spoke_shortfalls`. A riding line (STI into Eagle) stays a check line, so it is not ordered twice. Transfer lines are unchanged (still capped by the hub's spare).
- `build_order_sheets(..., add_spoke_shortfalls=False)` gives the old output (used by the tests to show nothing else moved).

**Left flagged.**
- A spoke or hub with no approved min/max (active override) adds nothing and gets no invented number. The line says the planner min/max is not rebuilt and BisTrack's is not used. A spoke whose own suggestion has no number for any other reason (rounding over max, missing data) is also flagged and not added.
- RULES.md 7.10 network check is not applied: 13-week sales are not in the loaded data (only SV 894 12-month sales) and "weeks of cover" is not defined (stock only or with open POs and transfers, at which pace). Not built: 8+ weeks of network cover, moving spare stock instead of buying, pulling from over-max spokes first, and hub order emails from every item in the category at all five yards. Every hub PO with spokes carries this flag.
- The hub sheet block (error 11 `gj_hub_minmax` vs error 6 `hub_items`, below) is unchanged; hub lines still sit under "Check before ordering" while it stands.

**Question for Max (rule 11, not picked).** Prime Source container items (HB0005 to HB0012, `source_ref` container_items): RULES.md 7.5 says GJ's min/max already covers all yards; 7.9 says the hub order adds the yards' shortfalls. Adding them could count the spokes twice. Until Max answers, these GJ lines keep today's quantity with a flag naming the conflict (`HUB_MINMAX_COVERS_ALL_YARDS` in `planner/order_sheets.py`).

**Tests:** `tests/test_hub_shortfalls.py`, 12 tests on made-up data. Covered: the transfer takes the hub to min (transfer plus back to max, yards named); ceiling tile includes the spoke shortfalls; a riding line is added; the hub or a spoke with no approved min/max gets no number and stays flagged; the container conflict is left open; the 7.10 flag; the hub block is unchanged and non-hub quantities are unchanged (made-up data and `weekly.json`). On `weekly.json` the only changed quantity is GJ DVTSP, 270 to 297 (incl. 28 for Glenwood). Full suite 259 tests, all pass; error tests 14/14; `build_rules_seed.py --check` clean.

## Buyer order sheets (2026-12-15)

**Branch:** `buyer-sheets-1215`. No `rules/*.csv`, migration, workflow, `bistrack/` or `original/` file changed; no check or suggest logic changed. No network, Supabase or BisTrack call. No drafts.json, no email, nothing sent.

**What is built.**
- `planner/order_sheets.py` (pure): `build_order_sheets(inputs, items, run_date, rules)` picks the lines, routes them, runs `build_sheet(..., suggest=True)` per section and returns one sheet per buyer plus the hub, colorist and unrouted-review sheets. `items` is a new input: per item code `description`, `vendor` (BisTrack supplier), `category` (gen.py `cat()` key), `hub_group`, `unit_cost`, `abc`, `vendor_rule`.
- Lines: every (yard, item) in SV 894 or with an active override. `suggest()` gives a number: order/transfer line. No number for an override item (needs_decision, needs_data, not_built), or 0 because the sender has no spare: "Check before ordering" with the reason. Items with no override get no number (RULES.md 1.6); they are listed for review only when SV 893 shows them stocked and at or below BisTrack's min (BisTrack's values are named in the reason, never used as Min/Max or a total; `review_bistrack_below_min=False` turns this off). Override items missing from SV 894 entirely are counted, not listed.
- Routing (module docstring has the file/line for each): `hub_items.csv` (code rows beat category rows; disagreeing rows go to the Unrouted file, rule 11), then stucco to the colorists (gen.py:326-336), hub ACT/grid/insulation to the hub sheet (gen.py:342-346, 373-377), then `email_routing.csv` yard_order_sheet rows: item, then vendor, then category (gen.py:389-396); "from YYYY-MM-DD" rows apply from that date. No item details: Unrouted, never guessed.
- Checks: hub sheet = one HUB build (hub_yard GJ) plus a reference line per GJ hub default (error 11); other sheets = a vendor_order and a transfer build. Draft qty = the suggested qty. A BLOCK stops its section: its lines move to "Check before ordering" with the block. Check lines are also checked (qty 0); their blocks show as flags.
- `planner/xlsx.py`: minimal .xlsx writer (zipfile + XML, inline strings, fixed timestamps: same input, same bytes). `scripts/build_order_sheets.py INPUT.json --out DIR`: fixture JSON or saved Supabase staging rows; refuses when `latest_good_night` is empty (exit 2, nothing written) and refuses an `--out` inside the repo.
- `planner/order_summary.py` (2026-12-15, branch `browser-summary-1215`): `scripts/build_order_sheets.py` also writes `order_summary_<run_date>.html` beside the .xlsx files: one static page (inline CSS, no script, no external links) built from the same result; per-sheet numbers from `order_sheets.sheet_counts()`, shared with `summary()`. Tests: `tests/test_order_summary.py`.

**Sheets produced** (gen.py names): `Order-Sheet_<Yard>_<Buyer>_<date>.xlsx` per buyer, `Order-Sheet_Hub-Trucks_Hugh_<date>.xlsx`, `Order-Sheet_Stucco-Plaster_Colorists_<date>.xlsx`, `Order-Sheet_Unrouted_Review_<date>.xlsx`. Tabs: "Start here" (summary per tab), one "<Yard> - <Buyer>" tab per yard (hub: "GJ - Hugh", "GJ - Hugh + Kaleo", "Glenwood - Hugh + Kaleo", "<Yard> - Kaleo (JM half truck)"; colorists: "<Yard> - Colorists"), hub only "GJ hub min-max", and "Checks" (checks run / not run, blocks, sheet flags). Each yard tab: PO header (Item, Description, Seller, On hand, On order, Min, Max, Days left, **Suggested**, Order, Pack, Note, **Flag / reason**, Line $, Ordered), "Order from <vendor>" bands with totals, then a transfer header (Yard on hand ... Send, Hub on hand ... Sent) and "Transfer from <yard> to <yard>" bands, then "Check before ordering" (left out of the totals). Order / Send / Ordered / Sent are always blank.

**Question for Max (rule 11, not picked).** The hub sheet is blocked on real rules: error 11 (`gj_hub_minmax`) needs every GJ hub default on it, including the CertainTeed 0/0 items BET197, EZCS12-12-15, EZCS2-12-12, EZCS4-12-12 and WA14-14 (MM0665 to MM0669), while error 6 (`hub_items`, HB0048 / HB0049: stocked at Montrose only) blocks those items on the GJ hub sheet. Until one of the two rules changes, every hub line sits under "Check before ordering". With HB0048/HB0049 set aside (a test does this on a copy of the rules) the hub sheet passes.

**Still missing.** Item details (`items`): description and supplier can come from SmartView 894 (Description, Main Supplier; `planner/sheet.py` `items_from_sv894`, staging input only: an explicit input value wins, disagreeing 894 rows leave the field blank and are counted). Category / product group, unit cost and ABC are still not in any SmartView we load; until a source is named they come from the input file, and an item with no category stays on the Unrouted review file. Hub orders add the spokes' shortfalls since `hub-shortfalls-1215` (7.9, top section); the 7.10 network check is still not built. Truck building (JM, GMC, Westpac weights), the gen.py $ hold check (order $ over 3x a year of sales), the zero-stockout borrow for A items (8.4), overstock skip and weeks-of-cover caps, kits, ClarkDietrich bunks. The seven `OPEN_DECISIONS` in suggest.py still give no number, the biggest being items with no override. The .xlsx was checked by the tests (valid zip, well-formed XML, headers parse back), not opened in Excel.

**Tests:** `tests/test_order_sheets.py`, 30 tests on `tests/fixtures/order_sheets/weekly.json` (made up). Full suite 282 tests, all pass; error tests 14/14; `build_rules_seed.py --check` clean.

## Suggested quantities (2026-12-15)

**Branch:** `suggested-qty-1215`. No `rules/*.csv`, migration, workflow, `bistrack/` or `original/` file changed; no check changed; no test weakened. No network or BisTrack call.

**What it does.** `planner/suggest.py` `suggest(request, data, rules)` is a pure function: for one item at one yard (PO line, or transfer from a sender) it returns a `Suggestion` with `qty` (a number, 0, or None), `status` (suggested / zero / hold / needs_decision / needs_data / not_built), the `rule_ids` and `reasons` used, `flags` for a person, `open` (why there is no number) and `figures` (position, min/max, raw, rounded, candidates). Same input in any row order gives the same output. `build_sheet(..., suggest=True)` fills `DraftLine.suggested_qty` and `suggestion` BESIDE the buyer's `qty` (never replaced) and adds a review flag when there is no number or it differs. Default is off, so the existing builder output is unchanged.

**Rules followed** (sources in the module docstring):
- Position = free stock (on hand minus allocated) + open POs after the customer PO exclusion (`check_customer_po`) + open transfers into the yard (RULES.md 3.1, 8.5, 8.6). Uses `plan.free_stock`; never-out items show `plan.plan_item` network supply and flag that the run-out test is not built.
- At or below min: order up to max (RULES.md 3.8; original/gen.py:239-240). An active `minmax_overrides` row wins over BisTrack on a PO line, with a flag when SV 893 differs (RULES.md 1.6, 9.1; original/check.py:41-42). 0/0 = nothing (10.6).
- Skips: permanent or no-duration skip = 0; unexpired one-time hold = no number until its date; expired hold ignored (rules/README.md Q18).
- Whole packs from `pack_sizes` (round up), plus the explicit rules: nearest full pallet at least 1 (Western Interior grid), whole 58F12 trucks, one CCW lift per order, board by the bunk, GJ container items in full pallets of 48 if the yard sells a pallet in about 3 months, else loose. A PO may end up to 10% over max (original/check.py:44); a transfer must end at or under max (3.8).
- Per-item vendor minimum (`pack_min`) raises the quantity; order-level minimums are flagged (the order is checked by `vendor_minimum`). Per-item storage caps cut to what fits, in whole packs (11.2, 11.3).
- Transfers: receiving yard sold it in 12 months; sender keeps its min and ships free stock only, in whole packs; Durango flagged as last resort (3.8, 10.10, 10.11).

**No number, listed as a decision** (`OPEN_DECISIONS` in `planner/suggest.py`; also in `docs/pending-answers.md`):
1. `minmax_source_no_override`: an item with no active override. RULES.md 1.6 says the planner's own min/max (not rebuilt), not BisTrack. Until decided, only items with an override get a number. This is the biggest gap.
2. `transfer_minmax_override_vs_bistrack`: override and SV 893 disagree on a transfer (sheet builder item 5).
3. `rounding_over_max`: rounding up to a whole pack ends over max (PO more than 10% over; transfer any). Both candidates are given.
4. `pack_rules_disagree`: two active pack rows give different multiples (for example Glenwood CDSC: PK0121 box of 100 vs PK0171 tens).
5. `skip_vs_override`: a no-duration skip and a non-zero override on the same item and yard. Only one in the data today: GJ DVTF (SK0238 vs MM0647 17/34).
6. `history_merge_undecided`: 12-month sales of 0 and HM0002 / HM0003 touch the item.
7. `missing_data`: needed data missing (stock row, 846 with no customer PO list, 837, 893 on transfers, sales on transfers). Whether missing data blocks the draft is still open (item 2 below).

**Not built** (flagged or not applied): truck building (JM, GMC 2PP/1PP, Westpac); weeks-of-cover caps (16 weeks at winter pace, 90 days; needs monthly sales); "no other yard over max" on POs; the network check before a hub PO (7.10, flagged; 7.9 spoke shortfalls built since `hub-shortfalls-1215`, top section); ClarkDietrich bunk sizes (category rule PK0179 rounds in 10s with a flag); aggregate board storage caps (flagged); skip rows matched by supplier, line group, brand or product group (same as the builder).

**Tests:** `tests/test_suggest.py`, 35 tests (below-min to max, free stock, open POs and customer PO exclusion, transfers in, pack rounding, nearest pallet, pack conflict, truck items, vendor minimums, skips and holds, storage cap, min/max source, transfers and sender limits, container pallets, history merge, determinism, sheet wiring). Full suite: 217 tests, all pass; error tests 14/14; `build_rules_seed.py --check` clean.

## Sheet builder (wiring the checks into one draft) (2026-12-15)

**Branch:** `sheet-builder-1215`. Nothing applied to Supabase, no BisTrack or network call, no `rules/*.csv`, migration, workflow, `bistrack/` or `original/` file changed. No check signature or behaviour changed; no test weakened.

### What is built

- `planner/sheet.py`: `build_sheet(sheet, inputs, rules=None)` runs every check that applies to the sheet type and returns a `SheetResult`. Any BLOCK from any check: `blocked` is true, `blocks` lists them all, `draft` is None. FLAGs go in the review column of the line they are about (`DraftLine.review`); flags about no single line go in `SheetResult.review`. Same input gives the same output: lines and data rows are sorted first, nothing reads the clock or network (a test reverses every list and compares the JSON).
- Inputs (`SheetInputs`), two loaders, both pure:
  - `inputs_from_staging(latest_good_night, staging, yards, column_maps=None)`: rows already fetched from Supabase. No row in `latest_good_night` (or not `passed`) means the planner refuses to run: a sheet-level block, no checks run (the migration's rule; it never falls back to an older night). Only rows of that night are used. Column map per SmartView in `SV_COLUMNS`: 893 and 837 use the headers recorded in the nightly-load migration; 893/837 `Branch Code` is read as `yards.yard_code`. 894, 846, 847 and 866 use the headers the live read-only probe returned (2026-12-15): 894 `Branch Code`, `Product Code`, `On Hand`, `Allocated`, `Qty Sold 12M` (stock and 12-month sales); 846 `PO Number`, `Branch ID`, `Product Code`, `Stock Qty Outstanding`; 847 `Order Number`, `Branch ID`, `Product Code`, `Qty Outstanding`; 866 `Branch Code`, `Product Code`, `PO Number`, `Receipt Number`, `Receipt Date`, `Qty Received (Stock UOM)`. `Branch Code` maps through `yards.yard_code`; 846/847 `Branch ID` through `yards.branch_id` (the `Branch` column is never read as a yard). Unknown codes or IDs: row skipped with a note. `column_maps` can still override a view.
  - `inputs_from_fixture(data)`: saved fixtures already in the dataset shapes (`DATASETS` in the module).
  - Missing or empty data is never guessed: the checks that need it are not run, and every line they would cover is FLAGged "not checked, data missing (...)". The empty customer PO list is the one empty list that is a real answer (none).
- Error 4: the buyer-maintained customer PO list goes through `check_customer_po` unchanged; every exclusion is flagged on its line; the open POs after exclusion feed `check_transfers_not_stock` and the plan. No list given: both checks are not run and the lines are flagged.
- History merges: none applied. Where 12-month sales are used (transfer check), lines whose item and yard have a history merge are flagged; HM0002 and HM0003 say "undecided". The merge rows are unchanged.
- Pending rows: besides the checks' own flags, every pending / open_question row and every active row with `pending_on` that touches a line (by item code, regex, category, or vendor name for `vendor_notes` / `vendor_minimums`) is flagged on it, once (e.g. MM0679, SK0445, HB0051, VN0006, PK0233 to PK0238, SU0160).
- Skips: no check reads `item_skips`, so active skip rows covering a line are flagged (holds past `expires_on` are not applied and not flagged). Not a block: see open items.
- Tests: `tests/test_sheet_builder.py` (38 tests) on three made-up fixtures in `tests/fixtures/sheet_builder/` (real product codes so the rules apply; invented quantities, PO numbers and people; no prices or customers). Email tests pass a made-up routing table and people list.

### Draft-line fields (`DraftLine`)

`sheet_type`, `item`, `yard` (where the stock lands), `qty`, `unit`, `vendor`, `category`, `review` (output), plus fields an existing check needs: `from_yard` (transfers: transfer_sense, pack_size kind, hub_items to_yard), `vendor_rule` and `amount` (vendor_minimum), `description` (pack_size desc_regex rows), `stock_used` (free_stock), `network_supply` (transfers_not_stock), `sheet_min` / `sheet_max` (gj_hub_minmax), `notes` (note_currency). The sheet: `sheet_type`, `run_date`, `lines`, `hub_yard` (hub sheets), `email` (the draft email, or none).

### Which check runs on which sheet (`CHECKS` in `planner/sheet.py`)

| Check | vendor_order | transfer | hub | Lines | Needs data |
|---|---|---|---|---|---|
| vendor_minimum | yes | no | yes | PO lines with a `vendor_rule` | none |
| pack_size | yes | yes | yes | all (po / transfer by `from_yard`) | none |
| free_stock | yes | yes | yes | all | stock (894) |
| customer_po | yes | yes | yes | all | open POs (846), customer PO list |
| transfers_not_stock | yes | yes | yes | lines that show `network_supply` | stock, open POs, open transfers (837), customer PO list |
| transfer_sense | no | yes | yes | transfer lines | stock, 12-month sales (893 min/max if present, else flagged) |
| hub_items | no | no | yes | all | none |
| gj_hub_minmax | no | no | GJ hub only | lines at GJ with `sheet_min`/`sheet_max` | none |
| stocked_zero_minmax | yes | yes | yes | all (both yards of a transfer) | setup (893) |
| note_currency | yes | yes | yes | lines with notes | none |
| deterministic | yes | yes | yes | each item's stock plan | stock |
| email_recipients | yes | yes | yes | the draft email (none given: sheet flag) | none |
| load_line_by_line | not run | | | Hugh's load file is not a sheet | |
| pull_complete | not run | | | completeness is the nightly load's job (`latest_good_night`) | |

SV 847 (open sales orders) and SV 866 (receipt costs) feed no check yet: when missing, every line (847) or every PO line (866) is flagged that job demand / price vs cheapest receipt was not checked.

### Live SmartView data

- 2026-12-15: the live read-only probe returned rows and headers for 846, 847 and 866 (earlier they returned JSON null). All five nightly views now have a column map in `SV_COLUMNS`. The builder still refuses to run on any night that `latest_good_night` does not return as passed. Fixtures stand in for tests.
- 12-month sales come from 894 `Qty Sold 12M` (845 is not in the nightly load).

### Open items (also in `docs/pending-answers.md`, "Sheet builder")

1. Closed 2026-12-15: SmartView columns mapped from the live probe headers (see "Inputs" above).
2. A check that cannot run for missing data FLAGs (this brief); decide whether it should BLOCK the draft instead (RULES.md 3.10 says "say which check can't be done").
3. Vendor to vendor_minimums rule: not in the data (a vendor can have several rules by category and yard). Lines carry `vendor_rule` set by the caller; lines without one are flagged.
4. Skip check: RULES.md 3.8 "not skipped or legacy" is not among the 14 checks; the builder only flags active skips.
5. Transfer min/max source: the transfer check uses BisTrack's 893 min/max; where an active `minmax_overrides` row differs, the line is flagged. Which one should win is not decided.
6. History merges: not applied by the builder; HM0002 / HM0003 undecided (unchanged).
7. Order quantities: the builder checks the lines it is given. Built 2026-12-15: `planner/suggest.py` suggests a quantity beside each line (`build_sheet(..., suggest=True)`); seven named decisions still give no number (see "Suggested quantities" at the top).
8. Pack size on transfers is checked at the receiving yard's pack rules.
9. Pending sweep by vendor name matches the rule's vendor text from the start (e.g. "Prime Source" flags both Prime Source programs); only ever a flag.

---

## Follow-ups, part 2 (2026-12-15)

**Branch:** `followups-open-questions-1215`. Nothing applied to Supabase. No `rules/*.csv` or migration file changed, and no new migration was added.

- **Pinned the applied delta.** `20261215000001_rules_delta.sql` (applied to production 2026-12-15, sha256 `8064bd06...49b4`) is now in `APPLIED_DELTAS` in `scripts/build_rules_seed.py`. `DELTA_PATH` now points at `20261215000002_rules_delta.sql`, which does not exist: the CSVs equal the applied state, so no data migration is needed. This closes the two "Leftovers" below about pinning the Q18 delta and the "not applied" test assertion.
- **Tests follow the new path.** `tests/test_rules_tables.py`: `NEW_DELTA` is `...000002`; the applied list and the sha256 checks now cover three deltas; the "NOT applied" assertion on the applied file is gone (its header text is frozen); `NOT applied` is still asserted for the header of a new delta. 144 tests pass.
- **Five items recorded** in `docs/pending-answers.md`: QST (Q2 row) and the fuel surcharge (Q5 row) stay listed; the archive count is closed as a counting difference (3 groups = 4 notes, so 16 stay archived); the GJ history merges (HM0002, HM0003) and the HB0051 label are open, recorded in the new "Open, recorded here only" table. No CSV change.
- **Next piece of work:** the sheet builder (see below). It first needs the five decisions listed there. (Built later the same day: see the top section.)

## Follow-ups (2026-12-15)

**Branch:** `followups-1215`. No git, network or database commands; nothing applied; `rules/*.csv` and `supabase/migrations/` untouched.

### Current state

- `20261214000000_max_answers.sql` and `20261215000000_q18_notes_fix.sql` were **applied to production on 2026-12-15** with Graham's yes. All six migrations are now applied. Their headers still say "NOT applied" (applied files are never edited). Older "not applied" lines below are history.
- Session 7 (PR #11) is merged: `planner/checks.py` has all 14 checks; `tests/test_errors.py` passes 14/14. Older "stub" / "FAIL (not implemented)" lines below are history.

### Done

- CI: `.github/workflows/tests.yml` now runs the error tests as a required step (`continue-on-error` removed, header comments and step names updated). Any failing error test turns the check red.
- Stale wording fixed in CLAUDE.md, README.md, rules/README.md, HUB_SETUP_LOG.md (dated status lines added), `planner/__init__.py`, the `tests/test_errors.py` docstring (comment only), `scripts/test_report.py` (report text) and the `scripts/build_rules_seed.py` docstring. `docs/test-status.md` regenerated.
- Tests: 129 run, all pass (14/14 error tests). `build_rules_seed.py --check`: up to date.

### Sheet builder (wiring the checks into one draft): not started, decisions needed

(History: built later on 2026-12-15, see "Sheet builder" at the top.) There was no sheet builder yet: `planner/plan.py` is the stock math for one item, and each check takes its own input shape. No test or doc specifies a draft format, so this was not built. Decisions needed:

1. **Draft shape:** one sheet-line format (item, yard, vendor, qty, unit, category, sheet type: vendor order / transfer / hub) that every check reads from.
2. **Inputs:** read from Supabase `latest_good_night` staging tables (jsonb per SmartView) or from CSV exports; and which SmartView supplies each field (846, 847, 866 filters still wait on Hugh). (Later on 2026-12-15 the live probe returned rows and headers for all three; see the top section.)
3. **Which checks per sheet type** (e.g. hub items and GJ hub min/max only on the hub sheet; email routing on the draft email).
4. **Outcome rule:** any BLOCK stops the draft (CLAUDE.md rule 10); FLAGs go where (a review column on the sheet, or a separate list)?
5. **Error 4 input:** the customer PO identification convention (still open).

### Leftovers not done (bigger, or need a decision)

- **Pin the Q18 delta in the builder.** `scripts/build_rules_seed.py` still treats `20261215000000_q18_notes_fix.sql` as the current, writable delta. Before the next CSV change: pin its sha256 in `APPLIED_DELTAS` and point `DELTA_PATH` at a new delta file. Needs a new migration file, so not done here.
- **Migration-header tests.** `tests/test_rules_tables.py` asserts the applied delta files contain "not applied". Harmless (files are frozen), but it reads oddly; a new delta should drop that assertion.
- **BisTrack filter TODOs** in `bistrack/smartviews.py` and `docs/bistrack-api.md` (845, 846, 847, 866, 893, 837): wait on Hugh.
- **Error 13 placeholder** truncation-note pattern; **Q11** GJ container min/max resizing (planner math, `docs/pending-answers.md`).

---

## Session 7: order-sheet blocking checks (2026-12-14)

**Branch:** `session-7-order-checks`. No git, network or database commands; nothing applied; `supabase/migrations/` untouched; no test edited.

### Done

- `planner/checks.py`: all 14 checks built (no stubs left). Each reads its values from the rules tables passed in; blocks stop the draft, flags go to a person.
- `planner/rules.py` (new): table loading, status handling (active / pending / open_question / retired), item matching (code, code_regex, desc_regex, category), yard scope.
- `planner/plan.py` (new): one item's stock position as a pure function: free = on hand minus allocated; network supply = free at every yard + open POs; transfers reported, never added; on order from one source only (no double count).
- Pending items are flagged, never guessed: `status = pending` rows are not used and the line gets a FLAG carrying `pending_on` (e.g. VM0025 ToolPro outside Glenwood, VM0026, PK0189 other CT grid pallet counts); active rows with `pending_on` are used and flagged (e.g. MM0679 GJ 3210 0/0 vs BisTrack 9/13, shown by the load check). Two active rows that disagree are flagged, never picked (rule 11).
- Missing input is never read as zero: a line that cannot be checked (no stock row, no 12-month sales, unknown BranchCode, no reported row count) is blocked with the reason.
- `docs/test-status.md` regenerated.

### Tests

- Before: 127 tests; 113 required passing; 14 error tests FAIL (not implemented).
- After: 127 tests, all passing (113 required + 14 error tests). `scripts/test_report.py --counts`: total=14 pass=14 not_implemented=0 other=0.

### Still open (no test blocked)

- **Error 4 (customer POs):** passes using today's buyer-maintained list, but how customer PO lines are identified in BisTrack is still an open decision (no PO-to-SO link). Every exclusion is flagged for a person; the test keeps its `needs_decision` marker.
- **Error 13:** `check_pull_complete` checks pasted connector text. The truncation-note pattern is a placeholder; the API client (`bistrack/client.py`) raises its own `IncompletePullError` and never produces this text.
- **Error 6:** a hub sheet line with no category and no code row in `hub_items` (e.g. DGLW424, a USG grid item covered only by the category row HB0002) is flagged to confirm its category, not blocked or passed silently. The sheet builder should pass each line's category.
- **Error 1:** minimums in % of a JM truck need `jm_truck_factors`, and $ minimums need a line amount; lines that can't be counted are flagged and the total says so.
- **Error 11:** scope is every GJ item with a `gj_hub_defaults` row (38 rows), so a sheet missing any agreed GJ hub min/max (including the agreed 0/0 items) is blocked.

### Next

- Graham reviews the PR. Then: make the error tests a required step in `.github/workflows/tests.yml` (drop `continue-on-error`), and wire the checks into the sheet builder so one draft runs every check.

---

## Max's answers 2026-12-14

**Branch:** `rules-max-answers-1214` (off main). Max answered all 22 rule questions (reply 2026-12-14). Every answer is now in `rules/*.csv` with provenance `decision_ref = "Max 2026-12-14 Qn"`; the email itself is not in the repo.

### Done

- Rules tables: every open question resolved. Winners `active`; losing or replaced rows `retired` (kept, never used). Two new statuses: `pending` (answered, value or load still missing; not used, flagged) and `retired`. New columns on every table: `decision_ref`, `pending_on`. `item_skips` gained `skip_duration` (permanent / one_time) and `expires_on` (Q18).
- New tables: `vendor_notes` (STI $5,000 prepaid freight moved out of `vendor_minimums`, Q3; ToolPro and Prime Source free freight, Q4/Q5; Wind-Lock Essential 5 program, Q21) and `notes_archive` (all 85 buyers.json notes retired, never deleted, codes and dates only, Q22).
- Values: CT tile one rule of 4 full pallets = 80 cartons, 20 cartons per pallet (Q1/Q2); EZCS4-12-12 and EZCS2-12-12 3,600, EZCS12-12-15 600 per pallet (Q2); ToolPro $800 Glenwood (Q4); Prime Source $750 per yard at Glenwood, Eagle, GJ (Q5); container about every 6 months (Q11); Eagle steel ClarkDietrich (Q12); GJ 2310 80/160, Montrose CCW-410 6/50, Glenwood DVTSP 31/48, GJ 3210 0/0, Glenwood W3 1,000/2,000 (Q13 to Q17); GJ hub defaults active (Q19); pack worksheet reference only (Q20). Routing: hub sheet = USG ACT and grid plus GJ hub transfers (Q8), colorist Cc option (b) (Q9), Montrose Cc Misty (Q10). Glenwood not a carton hub (Q7). CT grid: Montrose orders, Durango refills by transfer (Q6).
- Migration `supabase/migrations/20261214000000_max_answers.sql` (**NOT applied; waits for Graham's yes**). Additive: the applied seed `20261211000001_rules_seed.sql` is untouched and pinned by sha256. Schema part hand-written; data part generated by `scripts/build_rules_seed.py` as the difference between the seed and the CSVs (3 row deletes, all moves into `vendor_notes`). Not run against a local Postgres this session (the throwaway-Postgres check needed an approval that was not available); the replay test below covers the data, not the SQL syntax.
- `tests/test_max_answers.py` (21 tests, one per answer plus integrity), `tests/test_rules_tables.py` updated (21 tests: frozen seed, delta up to date, delta replayed on the seed equals the CSVs, delta safety). `tests/test_errors.py` error 11 now expects GJ 2310 80/160 and W1 7400/14800 (Q13/Q19) and no longer needs a decision. `planner/checks.py` docstrings: how pending/retired rows and skip_duration are used, and how the Stocked-0/0 check treats a rule-table 0/0 (Q16, GJ 3210).
- Required tests: 89 before, 113 after, all passing. Error tests: 14, all FAIL (not implemented), 0 FAIL (other); only error 4 still needs a named decision.
- `docs/questions-for-max.md` has an "Answered" line under each question. `docs/pending-answers.md` lists every pending item.

### Pending (details in `docs/pending-answers.md`)

- Q2 other CT grid pallet counts (PK0189). Q4 ToolPro minimum outside Glenwood (VM0025). Q5 Prime Source minimum at Montrose and Durango (VM0026). Q6 Durango CT grid min/max values (HB0051). Q12 Eagle BisTrack supplier switch (SU0160). Q16 GJ 3210 still 9/13 in BisTrack (MM0679). Q18 expiry dates for 12 one-time holds. Q22 notes with no matching rule to send to Max by Wednesday 2026-12-16 (20 have no same-item rule at all).

### Next

- Graham reviews the PR and decides on applying `20261214000000_max_answers.sql`.
- Q22 follow-up for Max by 2026-12-16 (a person reads each note against `same_item_rule_ids`).

---

## Session 4: nightly load into Supabase (2026-12-11)

**Branch:** `session-4-nightly-load` (off main). **Session 3 is approved (Graham, 2026-12-11): PR #6 merged, failure email confirmed.**

### Done

- Read-only probe (`scripts/probe_smartviews.py`, workflow `bistrack-probe`): 893 rows=70 PASS; 837 rows=28 PASS; 846, 847 and 866 return JSON null (filters not confirmed with Hugh, same as 845). 894 rows=8,959 (Session 3). (2026-12-15: the probe now returns rows and headers for 846, 847 and 866.)
- Migration `supabase/migrations/20261212000000_nightly_load.sql` (**not applied; waits for Graham's yes**): `load_night` (one row per night, running/passed/failed), `load_log` (one row per SmartView pull: row count, pages, complete, pass/fail), `bistrack_sv893`, `bistrack_sv894`, `bistrack_sv846`, `bistrack_sv847`, `bistrack_sv837`, `bistrack_sv866` (one row per BisTrack row as jsonb, tied to the night), views `latest_night` and `latest_good_night` (empty unless the latest night passed, so the planner refuses to run). RLS on every table. Checked on a throwaway local Postgres: all three migrations apply cleanly.
- `scripts/nightly_load.py` and workflow `bistrack-nightly-load` (08:11 UTC nightly, manual with dry_run and simulate_failure). Any short, null or failed pull, or failed insert, marks the night failed. Pull requests always dry-run and get no Supabase secrets.
- `tests/test_nightly_load.py`; required tests pass (89).

### Session 4 follow-up (2026-12-11, 9:30 PM ET)

- Migration 20261212000000_nightly_load applied to production with Graham's yes; 8 tables with RLS on, 2 views, security advisors clean. PR #7 merged; the nightly schedule is active on main.
- First manual failure test: HTTP 403 (42501) on load_night. The project gives service_role no data privileges by default, so nothing was written. Fix: 20261212000001_nightly_load_grants.sql (service_role only). Applied 10:05 PM ET with Graham's yes.
- 10:05 PM ET: grants migration applied with Graham's yes (security advisors clean) and PR #8 merged. Manual failure test on main: night 1 marked failed (3 of 6 views passed; 846, 847 null, 866 simulated); load_log has 6 rows; latest_good_night is empty. 893=70, 894=8,959, 837=28 rows loaded.

### Open

- 846, 847, 866 (and 845) need filter names from Hugh. Until then every night is marked failed and the PR dry-run check is red by design. (2026-12-15: the read-only probe now returns rows for 846, 847 and 866; 845 is not loaded nightly.)
- After the migration is applied and merged: two good nights in a row, and one manual run with dry_run off and simulate_failure on to show a night marked failed.
- Retention: tables keep every night; how many nights to keep is open.

---

## Session 3: scheduled jobs in GitHub Actions (2026-12-11)

**Branch:** `session-3-scheduled-jobs` (off main; PRs #4 and #5 are merged).

**Session 2 is approved (Graham, 2026-12-11) with SmartView 845 deferred to next week.** Session 6 and Session 5 are approved and merged.

### Done

- `.github/workflows/bistrack-scheduled-pull.yml`: pulls SmartView 894 on weekdays at 11:12 UTC, by hand (workflow_dispatch) and on this pull request. Prints one line, `SmartView 894 rows=N pages=P complete=PASS|FAIL`. Fails if the pull fails, is incomplete or has 0 rows. Nothing is uploaded.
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
