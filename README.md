# Outwest Replenishment Planner

The Replenishment Planner produces the weekly replenishment and order plan for Outwest Building Supply's yards. It reads stock, sales, purchase order and transfer data from BisTrack (read-only), works out what each yard should order or transfer, and produces order sheets for the buyers to review. It never places orders, never writes to BisTrack and never sends email.

## Why it is being rebuilt

The first version kept its rules in long prose documents (RULES.md and the rulebook drafts) and used Claude as the calculation engine: Claude read the rules and worked out the numbers each run. That approach does not hold up. On 12/7 a single order sheet contained 13 errors.

The rebuild changes how the work is split:

- **Rules become data.** Every rule lives in a table (CSV files in `rules/`, loaded into Supabase), not in paragraphs of text.
- **Math and checks live in code.** Quantities, min/max and every check are calculated by tested code, the same way every time.
- **Every past error gets a test.** Each of the 12/7 errors (and any future one) becomes an automated test, so it cannot quietly come back.
- **Claude reviews exceptions only.** Claude looks at the items the code flags as unusual or in conflict, instead of doing the arithmetic.

## What is in `original/`

`original/` holds Max's files from the 2026-12-01 session, copied unchanged. It is the historical reference for the rebuild. Nothing in it is edited.

| File | What it is |
|---|---|
| `RULES.md` | The live rulebook (as of 12/5), written in prose. The main source for the rules tables. |
| `Planner-Rulebook_Archive_2026-12-04.md` | Archive of the rulebook as of 12/4, including retired and replaced rules. |
| `Planner-Rulebook_Archive_2026-12-05.md` | Archive of the rulebook as of 12/5. |
| `Planner-Rulebook_Clean-Draft_v1.md` | First clean draft of the rulebook (one rule per topic, latest version). |
| `Planner-Rulebook_Clean-Draft_v1.docx` | Word version of clean draft v1. |
| `Planner-Rulebook_Clean-Draft_v2.md` | Second clean draft, with Max's 12/5 decisions on the 8 conflicts. |
| `Planner-Rulebook_Clean-Draft_v2.docx` | Word version of clean draft v2. |
| `Planner-Rulebook_Cleanup-Review_v1.docx` | Review document listing rule conflicts and cleanup questions for Max. |
| `buyers.json` | Item-level settings: who buys what at each yard, min/max overrides, skips, holds, pack sizes, sourcing and notes. |
| `gen.py` | Builds the daily buyer order sheets (one spreadsheet per buyer) and the email draft text from the planner output. |
| `calc.js` | Runs the planner web page headlessly to produce planner min/max and order quantities for every item and yard. |
| `check.py` | The pre-draft check gate that every order or transfer list must pass. Hard-coded to `/home/claude/os/` paths, so it does not run here. It must be rebuilt (Session 7). |
| `despike.py` | Caps one-off monthly sales spikes before the planner calculation runs (steel is flagged, never capped). |
| `alloc.json` | Quantities allocated to customer orders for a few item and yard pairs, used by the check. |
| `pairs.txt` | Pairs of product codes (current code and matching old or alternate code). |
| `carton_rule_changes.json` | Items whose min/max changed when the order-by-carton rule was applied. |
| `chris_1201_decisions.json` | Chris's 12/1 min/max review decisions, item by item. |
| `review_src.json` | Source rows for the min/max review sheets sent to buyers. |
| `spikes_2026-12-02.json` | The sales spikes found and capped (or flagged) on 12/2. |
| `v15_import.json` | Version 15 min/max values by yard and item, prepared for import. |
| `v15_sp_import.tsv` | The same version 15 min/max import as a tab-separated file. |
| `v15_waiting.json` | Version 15 min/max changes still waiting on a buyer's review. |

### Not copied into `original/`

These files stay on SharePoint. SharePoint is for human documents only; the code does not read from it.

- `MinMax-Review_Chris_returned_2026-12-01.xlsx`
- `MinMax-Review_Josh-GJ-Stucco_returned_2026-12-02.xlsx`
- `MinMax-Review_Lupita_returned_2026-12-01.xlsx`
- `Order-Sheet_Glenwood_Max_2026-12-07_v1.xlsx`
- `Purchase-Order-Import_Hugh_2026-12-01.xls`

The three `.docx` rulebook drafts were included.

## How changes are made

All changes go through this repository by pull request. Nothing is changed by hand anywhere else (not in Supabase, not in Vercel, not on SharePoint copies of the code).

Outwest owns the GitHub organization, the Supabase project and the Vercel team. Outwest data stays in those systems.

## Folder layout

What exists today:

- `original/`: Max's files, unchanged (historical reference).
- `rules/` (Session 5): the rules as CSV tables, each row citing its source, plus a coverage map of every rule (`rule_inventory.csv`). See `rules/README.md`.
- `docs/questions-for-max.md` (Session 5): where the sources disagree or a value is missing, as numbered questions for Max, with an email draft.
- `docs/test-status.md` (Session 6): the current pass/fail list for the error tests (all 14 pass since Session 7) and the decisions some of them wait on. Generated by `scripts/test_report.py --write`.
- `planner/` (Sessions 6 and 7): the planner code. `checks.py` holds the 14 pre-draft checks (all built in Session 7), `rules.py` loads the rules tables, `plan.py` is the stock position math; `sheet.py` (2026-12-15) is the sheet builder that runs every applicable check on one sheet (vendor order, transfer or hub) and returns a draft only when nothing blocks.
- `scripts/`: `build_rules_seed.py` turns `rules/*.csv` into the seed migration; `test_report.py` runs the error tests and prints (or writes) the pass/fail table; `session5_build_rules_csv.py` is the one-time converter, kept for traceability; `build_order_sheets.py` writes the buyer .xlsx sheets plus one static review page `order_summary_<run_date>.html` (planner/order_summary.py) into an `--out` folder outside the repo.
- `supabase/`: a note recording the Supabase project, and `supabase/migrations/` (written as files; each applied only with Graham's yes). All six are applied to production; the last two on 2026-12-15.
- `tests/`: automated tests (`python3 -m unittest discover -s tests -v`). Session 5 checks the rules tables; Session 6 adds one test for every past 12/7 error plus the Stocked Y with 0/0 min/max test (`tests/test_errors.py`).
- `.github/workflows/tests.yml` (Session 6): runs every test on each pull request and push to `main`, and shows the error-test table in the job summary. Every test, including the error tests, is required (since 2026-12-15).

- `bistrack/` (Session 2): the planner's own read-only connection to BisTrack's hosted API. It can only log in and run the allowlisted SmartViews. It exports every page to CSV or stops with an error, never a partial pull. Nothing is installed on Hugh's or Max's PCs. See `docs/bistrack-api.md`.
- `.github/workflows/bistrack-connection-test.yml` (Session 2): the live connection test, run in GitHub Actions. BisTrack data stays on the runner and is never uploaded.

Planned:

- The sheet builder's open items (suggested quantities; see `STATUS.md`). SmartView columns are mapped from the live read-only probe headers (2026-12-15). The scheduled pull (Session 3) and nightly load (Session 4) workflows are built.

See `STATUS.md` for where the project stands and `HUB_SETUP_LOG.md` for how the accounts were set up.
