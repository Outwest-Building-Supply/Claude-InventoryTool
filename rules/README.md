# rules/

The planner's rules as data. Built in Session 5 (2026-12-11) from `original/RULES.md` (live from 12/5) and `original/buyers.json`. These CSV files are now the source of truth: change them by pull request, then run `python3 scripts/build_rules_seed.py` and the tests. Max's answers to the 22 questions (2026-12-14) are encoded here; see the conventions below.

## Tables

| File | What it holds |
|---|---|
| `vendor_minimums.csv` | Vendor order, truck and freight minimums, truck maximums, Prime Source order days |
| `pack_sizes.csv` | Pack, pallet, bunk and truck sizes and how each item is ordered or transferred |
| `never_out.csv` | The 7 never-run-out items |
| `hub_items.csv` | Hub yards, items bought by a hub for other yards, pass-through, not-hub items, transfer sources |
| `email_routing.csv` | Who gets what (To / Cc) by message type, yard, category or vendor |
| `item_skips.csv` | Skips, holds, not-stocked, leave-alone and excluded items |
| `minmax_overrides.csv` | Buyer and Max min/max overrides, GJ hub defaults |
| `supplier_overrides.csv` | Supplier per item until set in BisTrack |
| `item_weights.csv` | Weights for truck minimums (USG grid, Westpac mud) |
| `jm_truck_factors.csv` | Johns Manville truck-load factors |
| `storage_caps.csv` | Covered board storage caps |
| `yards.csv` | Yard names, BisTrack yard codes and branch IDs |
| `history_merges.csv` | Old codes whose sales history counts toward a new code |
| `people.csv` | People named in the routing rules, with Outwest addresses |
| `vendor_notes.csv` | Vendor facts that are not order minimums: prepaid-freight and free-freight amounts, vendor programs (2026-12-14); fuel surcharges, vendor part numbers, item notes kept from the archive (2026-12-15) |
| `notes_archive.csv` | The 85 old buyers.json per-item notes, retired and kept (Q22). Item codes, dates and note keys only; the text stays in `original/buyers.json` (2026-12-14) |
| `rule_inventory.csv` | Coverage map: every RULES.md line and every buyers.json key, and where it landed. Repo-only (not loaded into Supabase). |

## Columns on every row

`source_file`, `source_ref` (RULES.md `§` reference or buyers.json key path), `said_by` (who said it, or `unknown`), `source_date` (YYYY-MM-DD), `status` (`active`, `open_question`, `pending` or `retired`), `conflict_id` (Q-number when `open_question` or `pending`, else blank), `notes`, `decision_ref` (who decided and which question, e.g. `Max 2026-12-14 Q13`), `pending_on` (what the row still waits for; blank if nothing).

Rows created from one of Max's answers use `source_file = docs/questions-for-max.md`, `source_ref = Qn`, `said_by = Max`, `source_date = 2026-12-14`. Rows that existed before keep their original source columns; the answer is in `decision_ref` and `notes`. The answer email itself is never copied into the repo.

Max's follow-up reply of 2026-12-15 (answers 1 to 8) uses the same scheme with the date 2026-12-15: each answer cites the question it follows up (1 Q2, 2 Q4, 3 Q5, 4 Q6, 5 and 6 Q18, 7 Q22, 8 Q18), so its rows carry `decision_ref = Max 2026-12-15 Qn`, and new rows `source_ref = Qn`, `source_date = 2026-12-15`. A row created on 12/14 and updated on 12/15 keeps `source_date = 2026-12-14`.

## Conventions

- **Statuses.** `active`: used. `open_question`: waits on Max, not used (none left after 2026-12-14). `pending`: answered, but a value or an outside load is still missing; not used, the item is flagged. `retired`: a losing option, a replaced row or an archived note; kept for history, never used, must have a `decision_ref`. An `active` row with `pending_on` is used and the pending item is shown next to it. Every pending item is listed in `docs/pending-answers.md` (a test checks this).
- **Skips vs min/max (Q18).** `item_skips.skip_duration`: `permanent` (discontinued, closed or not carried) wins over a min/max; `one_time` (every hold) expires, so the min/max wins and the network check still runs. `expires_on` is when a hold ends; a hold without one is flagged (`pending_on`). A hold whose `expires_on` is on or before the run date has expired and is not applied (it stays `active` as the record; for example the holds that expired on 2026-12-14). Skip rows that never overlap a min/max keep `skip_duration` blank.
- **Flag, no suggestion, until a date.** A line that must be flagged with nothing suggested until someone sets it (for example Durango DWS4-13-20 and DWS12-13-20 until 2027-02-08) is a one-time `hold` with that `expires_on` plus `pending_on` for the flag.
- **Open questions are not used.** A row with `status = open_question` waits on Max (see `docs/questions-for-max.md`). The planner flags the item instead of guessing. When two sources disagree, both rows are kept with the same Q-number.
- **Dates.** `source_date` is the latest dated attribution in the source entry (for example "Max 12/5" gives 2026-12-05). If the entry has no date: RULES.md rows use the file's live date 2026-12-05; buyers.json rows use 2026-12-08 (buyers.json has no file date; 12/8 is the latest date found in it). Either case is stated in `notes`.
- **said_by** is taken from the "Name M/D" attributions in the source text, joined with `+` when several people are named.
- **`yard = ALL`** applies to every yard. A yard-specific row wins over an `ALL` row for the same item (for example Montrose CB8/9/10/12 stay on Western Pacific).
- **`match_type`** says how `item` is matched: `code`, `code_regex`, `desc_regex`, `category` (described in words), `supplier`, `brand_name`, `product_group`, `line_group`, `name_only`.
- **rule_inventory status** describes the mapping, not whether the rule is in force: `open_question` means the rule is tied to a question; destination `superseded` means a later rule in the same files replaced it.

## Migrations

- `20261211000000_rules_tables.sql` and `20261211000001_rules_seed.sql` (Session 5) are applied to production. The seed is frozen: `scripts/build_rules_seed.py` pins its sha256 and reads it back as the baseline.
- `20261214000000_max_answers.sql` adds the new statuses and columns and the two new tables, and, between its BEGIN/END GENERATED DATA markers, the DELETE / UPDATE / INSERT statements that turned the applied seed into the CSVs of 2026-12-14. Applied to production on 2026-12-15 (Graham's yes); now frozen and pinned by sha256 like the seed.
- `20261215000000_q18_notes_fix.sql` corrects the notes on 8 Q18 holds (UPDATEs of `notes` only). Applied to production on 2026-12-15 (Graham's yes); now frozen and pinned by sha256.
- Both files' headers still say "NOT applied": applied migrations are never edited. The tests check them against their pins instead.
- `20261215000001_rules_delta.sql` holds Max's 2026-12-15 reply (UPDATEs and INSERTs only). Written, NOT applied; it needs Graham's approval.
- Until that file is applied, further CSV changes regenerate its data block (its hand-written header is kept). CSV changes go in the delta at `DELTA_PATH` in `scripts/build_rules_seed.py` (today `20261215000001_rules_delta.sql`). Edit the CSVs, then run `python3 scripts/build_rules_seed.py`: it creates that file (header plus generated data) only when the CSVs differ from the applied state, and refuses to write any applied or pinned file. `--check` verifies every pin and fails until the new delta is written and up to date. `tests/test_rules_tables.py` replays the deltas on the seed and compares with the CSVs. Like every migration, the new file is applied only with Graham's approval; once applied, pin it in `APPLIED_DELTAS` and point `DELTA_PATH` at the next new file.

## How the tables were built

`scripts/session5_build_rules_csv.py` did the one-time conversion and is kept so every value can be traced. Do not re-run it over edited CSVs (it refuses to overwrite unless `--force`).
