# rules/

The planner's rules as data. Built in Session 5 (2026-12-11) from `original/RULES.md` (live from 12/5) and `original/buyers.json`. These CSV files are now the source of truth: change them by pull request, then run `python3 scripts/build_rules_seed.py` and the tests.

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
| `rule_inventory.csv` | Coverage map: every RULES.md line and every buyers.json key, and where it landed. Repo-only (not loaded into Supabase). |

## Columns on every row

`source_file`, `source_ref` (RULES.md `§` reference or buyers.json key path), `said_by` (who said it, or `unknown`), `source_date` (YYYY-MM-DD), `status` (`active` or `open_question`), `conflict_id` (Q-number when `open_question`, else blank), `notes`.

## Conventions

- **Open questions are not used.** A row with `status = open_question` waits on Max (see `docs/questions-for-max.md`). The planner flags the item instead of guessing. When two sources disagree, both rows are kept with the same Q-number.
- **Dates.** `source_date` is the latest dated attribution in the source entry (for example "Max 12/5" gives 2026-12-05). If the entry has no date: RULES.md rows use the file's live date 2026-12-05; buyers.json rows use 2026-12-08 (buyers.json has no file date; 12/8 is the latest date found in it). Either case is stated in `notes`.
- **said_by** is taken from the "Name M/D" attributions in the source text, joined with `+` when several people are named.
- **`yard = ALL`** applies to every yard. A yard-specific row wins over an `ALL` row for the same item (for example Montrose CB8/9/10/12 stay on Western Pacific).
- **`match_type`** says how `item` is matched: `code`, `code_regex`, `desc_regex`, `category` (described in words), `supplier`, `brand_name`, `product_group`, `line_group`, `name_only`.
- **rule_inventory status** describes the mapping, not whether the rule is in force: `open_question` means the rule is tied to a question; destination `superseded` means a later rule in the same files replaced it.

## How the tables were built

`scripts/session5_build_rules_csv.py` did the one-time conversion and is kept so every value can be traced. Do not re-run it over edited CSVs (it refuses to overwrite unless `--force`).
