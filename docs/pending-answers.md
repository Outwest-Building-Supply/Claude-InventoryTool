# Pending items after the answers of 2026-12-14

All 22 questions in `docs/questions-for-max.md` are answered (provenance in the tables: `decision_ref`, for example `... 2026-12-14 Q13`). Some answers still wait on a value, a file or a BisTrack load. Every such row carries a `pending_on` value in `rules/*.csv`; this list must name each one (checked by `tests/test_max_answers.py`). Item codes only.

How the planner treats them:

- `status = pending`: the row is not used. The item is flagged for a person.
- `status = active` with `pending_on`: the row is used, and the pending item is shown next to it.

| Q | Item code / scope | Yard(s) | Rule | Status | Waiting on |
|---|---|---|---|---|---|
| Q2 | `^(EZCS\|DWS\|WA14\|QSLC)` (CT grid codes other than EZCS4-12-12, EZCS2-12-12, EZCS12-12-15) | all | PK0189 | pending | Pallet counts from GRID Product Data & Weights.xlsx, 5,000 lb tab (SharePoint, Product Information). Not in the repo. |
| Q4 | ToolPro order minimum (LD, PC10) | Eagle, Grand Junction, Montrose, Durango | VM0025 | pending | Minimum for these yards ($800 is confirmed for Glenwood only, VM0032). |
| Q5 | Prime Source weekly order minimum | Montrose, Durango | VM0026 | pending | Minimum for the Friday-order yards ($750 per yard is confirmed for Glenwood, Eagle, Grand Junction, VM0033). |
| Q6 | CT grid (DWS4, DWS6, DWS12-13-20, BET154, 1140CRF1) | Durango | HB0051 | active | Durango's small CT grid min/max values. Durango refills by transfer from Montrose and places no CT grid PO. |
| Q12 | Eagle stock steel, supplier ClarkDietrich | Eagle | SU0160 | active | BisTrack's Eagle default is still Cemco until the next all-yards file switches it. The planner never leaves the supplier blank on these lines. |
| Q16 | 3210, min/max 0/0 | Grand Junction | MM0679 | active | BisTrack still shows 9/13; the 0/0 goes on the next all-yards load. |
| Q18 | LCI329 (one-time hold) | Glenwood Springs | SK0054 | active | Hold expiry date (`expires_on`). |
| Q18 | DVTSCFT, DVTCP, DVTDM9 (one-time holds) | Grand Junction | SK0304, SK0305, SK0306 | active | Hold expiry dates. |
| Q18 | DVTSB, DVTSPE, DVTSPFE, DVTFS, DVTSPA, DVTBST, DVTSPF, DVTGM (holds NOT named in Q18: skip type left unset) | Grand Junction | SK0298, SK0299, SK0300, SK0301, SK0302, SK0303, SK0307, SK0308 | active | Skip type (permanent or one-time; not named in the Q18 answer) and expiry dates. Until set, the hold is flagged; where the item has a min/max, min/max wins and the network check still runs. |
| Q22 | 85 archived buyers.json notes | all | NA0001 to NA0085 (`rules/notes_archive.csv`) | retired | The Q22 answer asks for every note with no matching rule by Wednesday 2026-12-16. Each row lists rules for the same yard and item (`same_item_rule_ids`) as a starting point; a person still has to read the note against them. |

## Q22: notes with no active rule for the same yard and item

These 20 have no same-item rule at all, so they are the first ones to check and send (note text is in `original/buyers.json` under each key):

- Eagle: RDTD, LCI329, 58DG8, ES120BR, SNS120W, 12LR12, PF7165, NS1, GRL15M, CS1145, MTD8125, 58F9
- Glenwood Springs: 58F8, 58FCC12
- Grand Junction: `_kraft_buffer`
- Montrose: EPS1224, CTGRID, 12EXPTB8, BET197
- ALL: CORBONDHFOW

## Not pending (for the record)

- Q19: the GJ hub defaults (MM0646 to MM0664) are active. They were loaded to BisTrack 12/8; any difference between a row and BisTrack (SV 893) is flagged by the load check, never picked.
- Q11: the container cadence is about every 6 months (VM0034). The GJ container min/max rows (MM0414 to MM0421) are unchanged (keep BisTrack); resizing them for the new cadence is planner math in Session 7, not a missing value.
