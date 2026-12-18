# Pending items after the answers of 2026-12-14 and the follow-up of 2026-12-15

All 22 questions in `docs/questions-for-max.md` are answered (provenance in the tables: `decision_ref`, for example `... 2026-12-14 Q13`). The follow-up reply of 2026-12-15 settled most of what was pending; its rows carry `decision_ref = ... 2026-12-15 Qn`, where Qn is the question each answer follows up. Some answers still wait on a value, a file or a BisTrack load. Every such row carries a `pending_on` value in `rules/*.csv`; this list must name each one (checked by `tests/test_max_answers.py`). Item codes only.

How the planner treats them:

- `status = pending`: the row is not used. The item is flagged for a person.
- `status = active` with `pending_on`: the row is used, and the pending item is shown next to it.

| Q | Item code / scope | Yard(s) | Rule | Status | Waiting on |
|---|---|---|---|---|---|
| Q2 | QST6-13-20, QST8-13-20, QST10-13-20, QST12-13-20, QST14-13-20, QST16-13-20 (pallet of 360 = 30 x 12) | all | PK0233, PK0234, PK0235, PK0236, PK0237, PK0238 | active | The pallet counts are in use. QST is not in the CT grid code pattern `^(EZCS\|DWS\|WA14\|QSLC)` (PK0189, HB0048, VM0004), so confirm QST belongs there (full pallets, 5,000 lb truck minimum, Montrose stocking). |
| Q5 | Prime Source $45 fuel surcharge | Montrose, Durango | VN0006 | active | Whether the $45 also applies at Glenwood, Eagle and Grand Junction, and whether it is per order. |
| Q6 | CT grid DWS4-13-20, DWS12-13-20 | Durango | HB0051, SK0445, SK0446 | active | Durango's min/max for these two, set at the Durango sheet hand-over on 2027-02-08. Until then each line is flagged and nothing is suggested (one-time hold to 2027-02-08). BET154 0/0; DWS6-13-20 and 1140CRF1 not set up at Durango (as BisTrack). |
| Q12 | Eagle stock steel, supplier ClarkDietrich | Eagle | SU0160 | active | BisTrack's Eagle default is still Cemco until the next all-yards file switches it. The planner never leaves the supplier blank on these lines. |
| Q16 | 3210, min/max 0/0 | Grand Junction | MM0679 | active | BisTrack still shows 9/13; the 0/0 goes on the next all-yards load. |
| Q18 | DVTF (hold re-tagged from skip, 2026-12-17 rule 4) | Grand Junction | SK0238 | active | An end date for the hold (the reason says only "can wait"). Until then nothing is suggested and the line is flagged; the min/max (MM0647) is not set to 0/0. |
| Q22 | 65 archived buyers.json notes that have a same-item rule | all | NA0001 to NA0085 (`rules/notes_archive.csv`), except the 20 below | retired | Each row lists rules for the same yard and item (`same_item_rule_ids`) as a starting point; a person still has to read the note against them. |

## Q22: the 20 notes with no same-item rule (decided 2026-12-15)

Kept, in a new home (the archived row stays, `same_item_rule_ids` points to the new rule):

- Eagle NS1: vendor part number rule, Prime Source GRL13 (VN0005)
- Eagle ES120BR, SNS120W: item rules pointing to the STI brand rule; check Glenwood's on-order first (HB0036, HB0043)
- ALL CORBONDHFOW: JM vendor notes (VN0007)

Count check (closed 2026-12-15, a counting difference, not an open question): the reply said "Three of them stay" and "Archive the other 17", but the middle kept bullet covers two notes (ES120BR and SNS120W). So 3 groups = 4 notes kept, and 20 - 4 = 16 stay archived. All 20 are accounted for.

Stay archived, no rule (16; never deleted):

- Eagle: RDTD, LCI329, 58DG8, 12LR12, PF7165, GRL15M, CS1145, MTD8125, 58F9
- Glenwood Springs: 58F8 (extra on-order most likely National Gypsum pre-buy POs), 58FCC12
- Grand Junction: `_kraft_buffer`
- Montrose: EPS1224, CTGRID, 12EXPTB8, BET197

## Open, recorded here only (no row in the rules data is pending)

These have no `pending_on` in the CSVs, so the tests above do not track them. They are listed here so they are not missed.

| Item | Rule(s) | State | What is open | Revisit |
|---|---|---|---|---|
| GJ history merges: 58EXPTB8 into 58DS8, 12EXPTB8 into 12DS8 | HM0002, HM0003 | active, unchanged, `pending_on` empty | Set 2026-12-04: the old code's monthly usage is added to the new code's. On 2026-12-15 the GJ skips on the old codes came off (SK0254, SK0255 retired) because GJ now keeps a Durango reserve of those old codes. Whether their past sales should still roll into the new codes (they could count the same sales twice) is not decided. | Before the sheet builder reads sales history. Leave the merges as they are; do not change a merge without the confirmation of whoever set it. |
| CT grid item label on the Durango hub row | HB0051 | active, label unchanged | The item label still reads "CertainTeed grid (DWS4/DWS6/DWS12-13-20, BET154, 1140CRF1)". DWS6-13-20 and 1140CRF1 are not set up at Durango (2026-12-15, as BisTrack); the notes on HB0051 say so. Read the label as a description, not a stock list. Durango's list is DWS4-13-20 and DWS12-13-20 (flagged until 2027-02-08) and BET154 at 0/0. | Fix the label in the next rules delta that changes `hub_items.csv` for another reason. Not worth a migration alone. |

## Sheet builder (2026-12-15)

Open items found while wiring the checks into one draft (`planner/sheet.py`; details in `STATUS.md`, "Sheet builder"). No rules row changed. Until each is settled the builder flags the affected lines and never guesses.

| Item | What is open |
|---|---|
| SmartView columns | Closed 2026-12-15: mapped from the live read-only probe headers. 894 `On Hand`, `Allocated`, `Qty Sold 12M` (12-month sales; 845 is not in the nightly load); 846 `Stock Qty Outstanding`, 847 `Qty Outstanding` (yard from `Branch ID`); 866 receipt number, date, PO and `Qty Received (Stock UOM)`. |
| Missing data: flag or block | A check that cannot run because its data is missing flags its lines today. Decide whether it should block the draft. |
| Vendor to minimum rule | A vendor can have several `vendor_minimums` rows (by category and yard); which row a line belongs to is not in the data. Lines carry the rule id; lines without one are flagged. |
| Skip check | RULES.md 3.8 "not skipped or legacy" is not one of the 14 checks. Active `item_skips` rows covering a line are flagged only. |
| Transfer min/max source | The transfer check uses BisTrack's min/max (SV 893); an active `minmax_overrides` row that differs is flagged. Settled 2026-12-17 for transfers out of Grand Junction (2026-12-17 rule 5): the override or planner min/max wins and the difference is flagged, except the Prime Source container screws (hub_items `container_items`, HB0005 to HB0012) and WM48, where GJ keeps BisTrack's min/max (GJ's covers all yards). Still open for other transfers (no number, `transfer_minmax_override_vs_bistrack`). Revisit the exception list after the next all-yards (v3) BisTrack load. |
| History merges | Applied to 12-month sales by the order sheets since 2026-12-18 (`planner/history.py`, `planner/sheet.py apply_history_merges`). HM0002 and HM0003 stay undecided and are never applied (table above). |
| Planner hub departments with no planner.html | No rules table maps BisTrack product groups to the planner's hub departments (ACT, grid, insulation, stucco), so standalone min/max builds no synthetic hub rows unless an engine config file outside the repository gives them. Ask whoever owns the planner for the list before adding a rules table. Also: planner.html routes Eagle and Glenwood insulation through a Glenwood hub; hub_items HB0003 says GJ. Standalone follows HB0003 until that is confirmed. |
| Suggested quantity: min/max with no override | Settled 2026-12-16 for items in planner.html: the planner's own min/max is rebuilt from the page (`planner/planner_minmax.py`, RULES.md 1.6) and used when `scripts/build_order_sheets.py --planner-html` is given. Still open: (a) items with no override that are not in planner.html get no number (BisTrack is not used); (b) on a transfer not out of Grand Junction, planner min/max vs SV 893 disagreeing is the same open decision as override vs SV 893 (row above); (c) settled 2026-12-17 (2026-12-17 rule 4): a permanent skip wins over any min/max (0/0); a temporary hold never sets 0/0; (d) settled 2026-12-17 (2026-12-17 rule 2): the shared pack counts in config/packs are applied when given (`--planner-packs`, empty by default); lead-time overrides and hand-set safety stock are per-browser settings and stay ignored, as in calc.js. |
| Suggested quantity: rounding over max | Rounding up to a whole pack that ends more than 10% over max (PO) or over max (transfer): no number, both candidates shown. Decide round down, round up or a person picks. |
| Suggested quantity: GJ DVTF | Settled 2026-12-17 (rule 4): SK0238 is a hold ("can wait"), not a permanent skip, so nothing is suggested and MM0647 is kept (see Q18 above). A permanent skip now wins over a min/max override (`skip_vs_override` is no longer an open decision). |
| Suggested quantity: Glenwood CDSC | PK0121 (box of 100) and PK0171 (multiple of 10) both apply: no number until one is chosen. |

## Not pending (for the record)

- Q2: CT grid pallet counts for QSLC12-14-20, DWS4-13-20, DWS6-13-20, DWS12-13-20, WA14-14 and WA14-9 are in PK0239 to PK0244; PK0189 is the active full-pallet rule (2026-12-15).
- Q4: ToolPro $800 minimum and free freight at every yard, one account (VM0032, VN0002; VM0025 retired) (2026-12-15).
- Q5: Prime Source $750 per yard at all five yards (VM0033, VN0003; VM0026 retired). Cutoffs: Montrose Friday 3pm for Tuesday delivery (VM0029); Durango Tuesday 3pm for Thursday delivery (VM0030) (2026-12-15).
- Q18: every hold now has a date. Expired 2026-12-14: Glenwood LCI329 (SK0054); GJ DVTCP, DVTDM9 (SK0305, SK0306); GJ DVTSB, DVTSPE, DVTSPFE, DVTFS, DVTSPA, DVTBST, DVTGM (SK0298 to SK0303, SK0308). Held until 2027-03-01: GJ DVTSCFT (SK0304), DVTSPF (SK0307). GJ 58EXPTB8 and 12EXPTB8 skips taken off (SK0254, SK0255 retired) (2026-12-15).
- Q19: the GJ hub defaults (MM0646 to MM0664) are active. They were loaded to BisTrack 12/8; any difference between a row and BisTrack (SV 893) is flagged by the load check, never picked.
- Q11: the container cadence is about every 6 months (VM0034). The GJ container min/max rows (MM0414 to MM0421) are unchanged (keep BisTrack); resizing them for the new cadence is planner math in Session 7, not a missing value.
