# Questions for Max (Session 5, 2026-12-11)

**All 22 answered 2026-12-14.** Each answer is encoded in `rules/*.csv` with `decision_ref = "Max 2026-12-14 Qn"`; the "Until answered" lines below are history. What still waits on a value or a load: `docs/pending-answers.md`.

These came up while turning `original/RULES.md` (live from 12/5) and `original/buyers.json` into the tables in `rules/`. Each one is a place where two sources disagree, a value is missing, or an older note does not match the live rule.

**What the planner does until Max answers:** nothing with that rule. Every row tied to a question has `status = open_question` and its question number in `conflict_id`. The planner does not use those rows; it flags the item for a person instead of guessing.

**Not treated as conflicts:** places where the live source itself says one rule replaces another (for example RULES.md §6.13 "replaces every scattered cc rule", §6.6 "gen.py still builds one email; change it to split", §10.11 "replaces the 12/1 'never a source for Glenwood'"). Those older rules are marked `superseded` in `rules/rule_inventory.csv`.

References: `§` = section of `original/RULES.md`; other references are key paths in `original/buyers.json`.

---

## Q1. CertainTeed ACT tile minimum: 80 cartons or 4 pallets?
- Option A: 80 cartons "for now (a special deal Dave worked out)". §14 CertainTeed bullet (Dave 10/27).
- Option B: 4 pallets, "replacing Dave's 80 cartons". Same §14 bullet (Hugh 12/7; Max noted it in his 12/7 reply to Hugh). Also `vendor_minimums_table.rows[CertainTeed ACT tile]`.
- Rows: `vendor_minimums` VM0005 and VM0006.
- Until answered: no CertainTeed tile minimum is applied; CT tile orders are flagged for review.
- **Answered (Max 2026-12-14, Q1):** one rule: 4 full pallets = 80 cartons. VM0006 active; VM0005 retired.

## Q2. CertainTeed pallet sizes are not on file
- CT grid: "EZCS only in full pallets" (§14 CertainTeed bullet) and "CT grid by full pallet only" at Montrose (§15 Montrose bullet), but no pieces-per-pallet count exists for EZCS/DWS/WA14/QSLC.
- CT ACT tile: the 4-pallet minimum (Q1, option B) needs cartons per pallet, also not on file.
- Rows: `pack_sizes` rows with `conflict_id = Q2`.
- Until answered: CT grid and tile lines are not rounded to pallets; they are flagged.
- **Answered (Max 2026-12-14, Q2):** CT tile 20 cartons per pallet (PK0190). EZCS4-12-12 and EZCS2-12-12 3,600 per pallet, EZCS12-12-15 600 (PK0230 to PK0232). Other CT grid counts are on the GRID Product Data & Weights.xlsx 5,000 lb tab: PENDING (PK0189).

## Q3. STI $5,000: an order minimum, or the prepaid-freight amount?
- Option A: hard order minimum. `vendor_minimums` = {"SPECIFIED TECHNOLOGIES": 5000} (no unit or note; gen.py used it as a minimum).
- Option B: freight threshold only. §14 STI bullet: "Freight prepaid at $5,000; under that we pay freight (roll it into cost; ask STI for the estimate)". `vendor_notes[SPECIFIED TECHNOLOGIES]` (Max 11/5; Susan at STI).
- Until answered: STI orders under $5,000 are neither blocked nor passed; they are flagged.
- **Answered (Max 2026-12-14, Q3):** (b) prepaid freight only. STI taken out of vendor_minimums (VM0012, VM0013) and recorded as a prepaid-freight threshold (vendor_notes VN0001).

## Q4. ToolPro order minimum is missing
- `vendor_minimums_table.rows[ToolPro]`: "not on file ... Asked the buyers 12/8 (due Wednesday)". §17 12/8: still open (Lupita).
- Until answered: no ToolPro minimum is applied; LD and PC10 lines are flagged.
- **Answered (Max 2026-12-14, Q4):** $800, also free freight, confirmed for Glenwood only (VM0032, VN0002). Other yards PENDING (VM0025).

## Q5. Prime Source weekly (domestic) order minimum is missing
- `vendor_minimums_table.rows[Prime Source (weekly domestic)]`: "not on file". §17 12/8: still open (Juliana).
- Until answered: no minimum is applied to weekly Prime Source orders; they are flagged.
- **Answered (Max 2026-12-14, Q5):** $750 per yard, also free freight; yards cannot combine orders (VM0033, VN0003). Montrose and Durango PENDING (VM0026).

## Q6. Does Durango stock CertainTeed grid?
- Option A: Montrose only; "other yards get CT by transfer from Montrose". §14 CertainTeed ACT and grid bullet (Dave Holland + Jordan + Max, 12/7).
- Option B: Montrose and Durango. `_ct_grid_note` (Max 11/23: "only stocked in Montrose and Durango") and `vendor_minimums_table.rows[CertainTeed grid]` (Max 12/7: "Stocked at Montrose (Jordan) and Durango only").
- Both agree: Montrose stocks it (Jordan) and GJ is 0/0.
- Until answered: Durango CT grid lines are flagged, not ordered or transferred.
- **Answered (Max 2026-12-14, Q6):** Montrose places every CT grid order; Durango keeps a small min/max and refills by transfer from Montrose (HB0050, HB0051). Durango values PENDING.

## Q7. Is Glenwood a hub for tape, adhesive and fasteners?
- Option A: yes, for the carton rule. `_carton_max_rule` (Max 12/1): "Hubs: GJ for Dryvit/stucco and grid, Glenwood for tape/adhesive/fasteners unless the item has a designated hub."
- Option B: no. §7.1 "Never state a hub role that isn't written here", and §17 12/8 decision (2): hub groups locked; "Glenwood hub: Plaster Weld/Weld Crete and OKON."
- Until answered: for slow tape, adhesive and fastener items at spokes, the planner does not move "the case" to Glenwood; those lines are flagged.
- **Answered (Max 2026-12-14, Q7):** no. The 12/8 locked hub list wins (HB0106). Slow spokes still refill the case by transfer, but that yard is not called a hub.

## Q8. What goes on the "Hub ACT, grid and transfer sheet" to Hugh?
- §6.6 (Max 12/7) lists: "USG/ACT/grid, Lag Driver, Plaster Weld, NoCoat, stucco and steel hub transfers".
- Conflicts: (a) §17 12/7 evening: LD (Lag Driver) and PC10 are "NOT hub items ... Never put them on the hub sheet"; (b) §7.1 and §17 12/8: GJ is not the steel hub and steel is not a hub group, so what are "steel hub transfers"?; (c) Plaster Weld is Glenwood's (§7.2, Edwin places the POs) and gen.py puts it on the colorist tab.
- The recipients themselves (To Hugh; Cc per §6.13) are not in question.
- Until answered: Lag Driver, steel and Plaster Weld lines are left off that email and flagged.
- **Answered (Max 2026-12-14, Q8):** no to Lag Driver, steel transfers and Plaster Weld; NoCoat comes off too. The sheet is USG ACT and grid plus GJ hub transfers (ER0072, ER0102; ER0073 retired; ER0074 active).

## Q9. Who is copied on the weekly stucco / colorist sheet?
- Option A: Cc Hugh, Billy, Josh. `stucco.cc`; `_stucco_cc_note` (Max 11/24 delegation).
- Option B: §6.13 Stucco/Dryvit bullet (Max 12/5, "replaces every scattered cc rule"): Billy and James cc'd when they have nothing to do (To when there is a question); Edwin, Josh and Hugh cc'd on stucco decisions; plus the buyer-owner of each yard whose stock changes. James is not on the buyers.json list.
- Both agree: To = colorists; never Kaleo.
- Until answered: the colorist sheet draft shows both Cc options for a person to pick.
- **Answered (Max 2026-12-14, Q9):** (b) (ER0077 active, ER0103 added; ER0076 retired).

## Q10. Montrose buyer-owner for Cc: Jordan or Misty?
- Option A: Jordan. §6.13 Cc bullet (Max 12/5) lists "Montrose Jordan" as the buyer-owner to cc; `_transfer_cc_rule` (Max 12/1) also says Jordan.
- Option B: Misty. §6.3 (Max 12/7 confirmed): "Montrose = Misty, Tuesdays 9am, backup Jordan."
- Not in question: transfers involving Montrose cc Jordan (§6.13 Transfers bullet).
- Until answered: general Montrose Cc is flagged for a person to pick.
- **Answered (Max 2026-12-14, Q10):** Misty for the Montrose Cc (ER0104; ER0082 retired). Jordan stays on transfers that touch Montrose (ER0086).

## Q11. Prime Source screw container: once a year or about every 6 months?
- Option A: once a year. §7.5 "GJ's min/max covers all yards for a once-a-year container"; `_container_note` (Max 11/17-11/23): GJ max ~12 months, min ~8 months of all-yard demand.
- Option B: about every 6 months. `_container_plan` (Claude's call, Max 12/5): "one Prime Source container about every 6 months"; `notes.Grand Junction|CS114` etc.: "twice-yearly"; §17 12/5: "Max: Claude decides container cadence".
- Until answered: container sizing and GJ container min/max are not recalculated; BisTrack's numbers stay (§7.5 says keep them either way).
- **Answered (Max 2026-12-14, Q11):** (b) about every 6 months (vendor_minimums VM0034).

## Q12. Eagle stock steel supplier: ClarkDietrich or Cemco?
- Option A: ClarkDietrich. §10.5 "ClarkDietrich is the default steel supplier"; §14 ClarkDietrich bullet; `_eagle_steel_supplier` (Max 12/3: "plan Eagle steel on ClarkDietrich bunk sizes for now").
- Option B: Cemco. §17 12/7 late session (c), Hugh: yard default suppliers are BisTrack settings, "Eagle steel Cemco, others ClarkDietrich"; `_eagle_steel_supplier` (Hugh 12/2).
- Until answered: Eagle steel lines keep ClarkDietrich bunk sizes (both sources agree on that) but carry no supplier; they are flagged.
- **Answered (Max 2026-12-14, Q12):** (a) ClarkDietrich (SU0160 active, SU0161 retired). Never blank on Eagle steel lines. BisTrack default switch PENDING the next all-yards file.

## Q13. GJ 2310 min/max
- Option A: 60/95. `gj_hub_defaults.set.2310` (Max 12/7 method: never-out min 1.5 months, max 2.5 months).
- Option B: 80/160. Proposed in the 12/7 review; §17 12/7 night: "proposed GJ 2310 80/160 waits on Max"; §17 12/8: "Still open with Max".
- For reference: BisTrack 29/42 and planner 42/61, both called too low (§17 12/7 night).
- 2310 is a never-run-out item either way (`never_out` NO0001); the network never-out check still runs.
- Until answered: no GJ 2310 min/max override is used.
- **Answered (Max 2026-12-14, Q13):** (b) 80/160 (MM0678 active; MM0640 retired).

## Q14. Montrose CCW-410: 6/9, or at least one lift of 50?
- Option A: 6/9. `minmax.Montrose.CCW-410` ("keep BisTrack", Misty + Jordan review 11/25).
- Option B: max at least 50. §9.2 "no max below the minimum order ... CCW (Crane FRP) lifts of 50"; §17 12/7 VALTO: "Montrose CCW-410 planner max is 9 (buyers.json), not BisTrack's 50", and a Montrose CCW-410 lift was approved.
- Until answered: no Montrose CCW-410 override is used; the line is flagged.
- **Answered (Max 2026-12-14, Q14):** (b) 6/50 (MM0681; MM0122 retired).

## Q15. Glenwood DVTSP min/max re-check
- Current: 31/40. `minmax.Glenwood Springs.DVTSP` (spoke Dryvit rule, Max 11/24).
- §17 12/7 evening: "Open with Max: whether Glenwood DVTSP min/max (BisTrack 31/40 vs about 17/wk sold) gets re-checked." `notes.Grand Junction|DVTSP` (11/30) says Glenwood max 17.
- Until answered: the Glenwood DVTSP override is not used; the line is flagged.
- **Answered (Max 2026-12-14, Q15):** 31/48: min stays, max = min + 1 week (MM0682; MM0240 retired).

## Q16. GJ 3210: 9/13 or 0/0?
- Option A: 9/13. `minmax.Grand Junction.3210` ("keep current BisTrack min/max", Max review 11/23).
- Option B: 0/0. `pending_bistrack_load.items[5]`: "Max OK'd 0/0 on 12/7; ready for v18" (27 ctn company-wide in 12 months, none since May).
- Until answered: neither is used; the line is flagged.
- **Answered (Max 2026-12-14, Q16):** (b) 0/0 (MM0679 active; MM0437 retired). BisTrack still 9/13 until the next load: PENDING.

## Q17. Glenwood W3 min/max (Edwin's 1,000/2,000)
- Proposed 1,000/2,000 (whole boxes of 1,000). §17 12/8 (Edwin): "Proposed Glenwood W3 min/max 1,000/2,000 waits on Max." `pending_bistrack_load`: vs planner 268/350, "Max to OK".
- Until answered: no Glenwood W3 override is used. Whole-box transfers of 1,000 still apply (`box.W3`, active).
- **Answered (Max 2026-12-14, Q17):** yes, 1,000/2,000 (MM0680 active).

## Q18. Items that are both skipped/held and have a min/max override: which wins?
- Eagle YETI (skip: SWD no reorder, Kaleo 11/17 / minmax 4/8, Aaliyah 11/3); Eagle DVTQPP (skip: discontinued, Billy 11/23 / minmax 1/2, 11/19); Glenwood LCI329 (hold / minmax 12/24, Lupita 12/1); Glenwood DVTSPFP (skip: no pastel base, Edwin 12/8 / minmax 7/8, Max 11/24); GJ DVTSCFT, DVTCP, DVTDM9 (12/1 network-check holds / minmax 54/81, 5/27, 14/40).
- Option A: skip/hold wins (this is what gen.py did: it applied the skip after the min/max).
- Option B: min/max wins.
- Until answered: both rows are `open_question`; these items are flagged, not ordered.
- **Answered (Max 2026-12-14, Q18):** depends on the reason. Permanent skips win (YETI, DVTQPP, Glenwood DVTSPFP; their min/max rows retired). One-time holds expire, so min/max wins and the network check runs (Glenwood LCI329; GJ DVTSCFT, DVTCP, DVTDM9). item_skips gained skip_duration and expires_on; holds without a date are PENDING.

## Q19. GJ hub defaults waiting on Billy (stucco) and Kaleo (insulation)
- `gj_hub_defaults.set` rows with a `confirm` field (DF, DVTF, DVTFS, DVTGM, DVTM48, DVTQP, DVTSB, DVTSPA, DVTSPF, QSM-Corefill, EPS124, W2, W3, W1212, W1212C, LSF25, W1: Billy; U1339, K1242: Kaleo). `pending_bistrack_load`: "Billy to confirm" / "Kaleo to confirm".
- Option A: use Max's defaults now. Option B: wait for Billy and Kaleo.
- Until answered: those 19 GJ defaults are not used. The other GJ defaults (Max 12/7, no confirm needed) are active.
- **Answered (Max 2026-12-14, Q19):** (a) use the defaults now; they were loaded to BisTrack 12/8 (MM0646 to MM0664 active).

## Q20. Hugh's 11/28 pack worksheet (pack_ref): use it?
- `pack_ref` (39 items) and `_po_pack_note`: "reference only, NOT used by the max-under-minimum-order rule ... Max to decide before any of these feed the rule" (it would push ULP302 to 1/1000 and raise JM insulation maxes; JM bags per unit may not match the BisTrack stock unit).
- Until answered: pack_ref rows are not used.
- **Answered (Max 2026-12-14, Q20):** reference only (PK0191 to PK0229 active with applies_to = reference; never used by the minimum-order rule).

## Q21. Wind-Lock Essential 5 has no product code
- §14: "Wind-Lock Essential 5: skipped." No code for it appears in `original/`.
- Until answered: the skip cannot be applied; the item is not matched.
- **Answered (Max 2026-12-14, Q21):** a Wind-Lock program, not an item; moved to vendor_notes (VN0004; SK0444 removed from item_skips).

## Q22. Old per-item notes that don't match the live rules
The 85 entries in `buyers.json notes` are dated status notes (11/3 to 12/7). They are not loaded as rules (12/7 error 9: old notes shown as current). These ones contradict live rules:
- `notes.Grand Junction|EZCS12-12-15`, `EZCS2-12-12`, `EZCS4-12-12`, `WA14-14`, `DWS12-13-20`, `DWS4-13-20`, `BET197` (11/5): "transfer from Montrose instead of a new order?" vs §14 (12/7): GJ is 0/0 on all CertainTeed.
- `notes.Montrose|BET197` (11/30) "can send 25 to GJ" and `notes.Montrose|CTGRID` (Alex 11/20) "send the rest to GJ" vs the same §14 rule.
- `notes.Montrose|CS114` / `CS158` (11/17) "max 72" and `for_hugh` (11/17) "CS114 32/72, CS158 23/72" vs `minmax.Montrose.CS114` 12/60 and `CS158` 8/56 (Max 12/5).
- `notes.Grand Junction|_kraft_buffer` (Kaleo 11/17) "GJ keeps a little extra kraft" vs kraft closed (Max 12/1, §14).
- `notes.Grand Junction|EPS1224` "Waiting for Max's OK before it goes into minmax" vs `minmax.Grand Junction.EPS1224` 800/2400 (Josh 12/2).
- Option A: retire all 85 notes (durable facts are already in the tables). Option B: keep some as standing rules (name them).
- Until answered: none of the notes are used by the planner.
- **Answered (Max 2026-12-14, Q22):** yes, retire them to an archive, never delete (rules/notes_archive.csv, 85 rows). Notes with no matching rule go to Max by Wednesday 2026-12-16: PENDING (docs/pending-answers.md).

---

## Email draft to Max (Graham sends it; nobody else)

To: Max <Max@outwestsupply.co>
Subject: 22 quick questions on the planner rules

Hi Max,

I've turned RULES.md and buyers.json into rule tables for the new planner. Most of it converted cleanly. A few spots disagree with each other or are missing a number, and I don't want the planner guessing on any of them. Until you answer, the planner leaves each of these alone and flags the item for a person.

You can reply inline with the letter or a short answer.

1. CertainTeed ACT tile minimum: (a) 80 cartons (Dave's deal) or (b) 4 pallets (Hugh 12/7)?
2. CertainTeed pallet sizes: how many pieces of EZCS grid per pallet, and how many cartons of CT tile per pallet?
3. STI $5,000: (a) a hard order minimum, or (b) just the prepaid-freight amount, so smaller orders are OK and we pay freight?
4. ToolPro order minimum: still missing (asked Lupita 12/8). Do you know it?
5. Prime Source weekly order minimum: still missing (asked Juliana 12/8). Do you know it?
6. CertainTeed grid: (a) Montrose only, or (b) Montrose and Durango?
7. Carton rule: is Glenwood the hub for tape, adhesive and fasteners? The 12/1 note says yes; the locked hub list from 12/8 says Glenwood is only Plaster Weld/Weld Crete and OKON.
8. "Hub ACT, grid and transfer sheet" to Hugh: should it include Lag Driver, steel transfers and Plaster Weld? Your 12/7 note says LD is not a hub item and GJ isn't the steel hub.
9. Weekly colorist sheet Cc: (a) Hugh, Billy, Josh, or (b) Billy, James, Edwin, Josh, Hugh?
10. Montrose buyer-owner for Cc: (a) Jordan or (b) Misty?
11. Screw container: (a) once a year or (b) about every 6 months?
12. Eagle stock steel supplier: (a) ClarkDietrich or (b) Cemco (Eagle's BisTrack default)?
13. GJ 2310 min/max: (a) 60/95 or (b) 80/160?
14. Montrose CCW-410: (a) keep 6/9, or (b) max at least one lift of 50?
15. Glenwood DVTSP: keep 31/40, or re-check (it sells about 17 a week)?
16. GJ 3210: (a) 9/13 or (b) 0/0 (your 12/7 OK)?
17. Glenwood W3: OK Edwin's 1,000/2,000?
18. When an item is both skipped/held and has a min/max (Eagle YETI, DVTQPP; Glenwood LCI329, DVTSPFP; GJ DVTSCFT, DVTCP, DVTDM9): (a) skip wins or (b) min/max wins?
19. GJ hub defaults waiting on Billy (stucco) and Kaleo (insulation): (a) use your defaults now, or (b) wait for them?
20. Hugh's 11/28 pack worksheet: use it for the minimum-order rule, or keep it as reference only?
21. Wind-Lock Essential 5 is "skipped" but I can't find its product code. What is it?
22. Old item notes in buyers.json (some from November say things like "transfer CT grid from Montrose to GJ"): OK to retire all of them, since the current rules are now in the tables?

Thanks!
