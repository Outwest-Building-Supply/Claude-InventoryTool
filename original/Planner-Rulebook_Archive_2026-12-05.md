# Purchasing rules: read this first

## STOP-AND-CHECK before ANY recommendation (Max 11/17, after repeated misses)
Applies to order sheets, transfers, PO cuts, questions to buyers, replies Max will send, and one-off "what do you recommend" asks. Nothing goes to Max until every box is checked:
1. **Live BisTrack for each item at EVERY yard involved** (bistrack_stock_level): on hand, **allocated to customer orders**, on order, available. The morning snapshot has no allocations. Judge on *available after open POs land* (on hand - allocated + on order), not on hand.
2. **Open transfers** (SmartView 837): what is already moving in or out.
3. **buyers.json**: notes, skip, holds, minmax, source_from, not_hub, kits, vendor_part, inbound_xfer, for_hugh, and the orderfeedback docs for that item.
4. **This file**: every rule naming the item, its vendor, its yard or its buyer, plus truck and pack rules.
5. **The latest emails and replies** from the buyer who owns it, and any message Max shares in the chat.
6. **Practical check**: no cross-yard trucks unless confirmed, whole packs/pallets/bunks per the pack rules, nothing that leaves a yard far over max, nothing a buyer has already said is handled.
7. **"No order needed" is judged yard by yard, never company-wide.** Measure cover on the last 3 full months of sales (not the 52-week average), against each yard's own min, lead time and transfer time. Anything that runs out within lead time + 2 weeks gets ordered, even if another yard has extra. Before telling a yard it doesn't need a fast seller, check with that yard's buyer first (Max 11/18, after the EPS1224 miss James caught).
If one of these can't be checked (tool down, view broken), say which one in the answer instead of guessing.
When Max or a buyer corrects something, write it into buyers.json / this file in the same turn and republish. A correction logged as "no change" is a miss.

Read this file, and ordersheets/buyers.json, at the start of every session and after every chat summary, before any order, transfer, email or recommendation. That includes one-off questions, not just the daily sheets. When Max or a buyer gives a rule, save it to buyers.json (and this file) right away, then republish.

## Standing rules (Max)
- Never send email. Drafts only.
- Never write to BisTrack. Read-only SmartViews and API only.
- Never delete files.
- Questions: draft an email to the buyer or manager, with the context they need to decide.
- Max makes single-item BisTrack changes himself. Hugh only takes batch import files.
- Wait for every buyer answer before anything goes to Hugh. Buyers don't need to see the Hugh updates.
- Check live BisTrack (stock level / PO lines) before saying something is on order. The Daily Stock pull is a morning snapshot.

## Vendors and brands
- Firestop: STI (SpecSeal) for Glenwood and Eagle. Balco (Metacaulk/MC) for GJ, Montrose and Durango. GJ is the Balco hub.
- Texstone: paused, off all suggested orders until Max lifts it.

## Vendor notes
- PRIME SOURCE (Jeff): Coordinate with the front counter's Prime Source order (weekly) (Hugh 11/2)
- PAINT SUNDRIES (Jeff): Order OKON with the masking tape order (Hugh 11/2)
- CEMCO (^(Glenwood|Eagle|Montrose|Durango) - Jeff): Casing bead: create the PO, then get it on the metal order going to this yard (Hugh 11/2)
- CLARKDIETRICH (^(Glenwood|Eagle|Montrose|Durango) - Jeff): Casing bead: create the PO, then get it on the metal order going to this yard (Hugh 11/2)
- TREMCO (Jeff): Order in full pallets (27 pails); truck max about 45,000 lb (Hugh 11/2)
- QUIKRETE (Jeff): 42 bags/pallet, full pallets; truck max about 45,000 lb (Hugh 11/2)
- PRIME SOURCE (^Glenwood - (?!Jeff)): Prime Source order goes in Monday by 3pm (route truck deadline with Marty) (Lupita 11/3)
- PRIME SOURCE (^Eagle - (?!Jeff)): Prime Source order goes in Monday (Juliana 11/3)
- PRIME SOURCE (^Montrose - (?!Jeff)): Prime Source order goes in Friday (Alex 11/3)
- PRIME SOURCE (^Durango - (?!Jeff)): Prime Source order goes in Friday (Pablo 11/3)
- WESTERN PACIFIC (all tabs): Westpac ships full truckloads only. Use these lines to build the next truck, not as a separate order (Edwin 11/3; all yards, Max 11/5)
- ALBA (^Glenwood - Edwin): Can ride one of the Denver trips (Edwin 11/3)
- PRIME SOURCE (^GJ - Chris): Chris places the Prime Source order every Monday (Chris 11/4)
- TRIM-TEX (all tabs): Trim-Tex free shipping Nov 10-11 only: ship straight to your yard; 8' and longer needs a $400+ order (Hugh/Lupita 11/4)
- SPECIFIED TECHNOLOGIES (all tabs): STI: Glenwood and Eagle only (GJ/Montrose/Durango run Balco). Freight prepaid at $5,000 (Susan, STI customer service 12/8/2025). Under $5k we pay freight: LTL estimate was $230.53 on a ~$750 order (PO 7004, 6/30/2026). Freight varies, so roll it into product cost. Ask STI for the freight estimate when placing a short order; their order confirmation never shows it (Max 11/5)

- TREMCO (Jeff): Dryvit goes on two trucks at no extra cost: Glenwood + Eagle on one, GJ + Montrose on the other (Jeff after talking with Hugh 11/5)

## Pack sizes (also in buyers.json po_pack)
- SSP9S STI 9x9 putty pad: box of 20, order in whole boxes (Max 11/5).

## Holds and notes added 11/5 (evening)
- LCI329 Glenwood: held off the sheet. 20 tubes coming from Eagle on T13960; the full STI order waits because of the $5,000 freight-free minimum (Max 11/5). Eagle's 36 confirmed accurate (Aaliyah 11/5).
- LC129 / ES129BR Glenwood: Max's small STI order is going in; it includes 24 ES129BR for GJ, sent on the next transfer (Max 11/5).
- GJ Dryvit hub pallets: still open. Max asked Jeff + Josh 11/5; Jeff answered only the truck split.

- Transfer lines now show the hub's on-order too ("GJ has 12, 45 more on order at GJ"), so a PO already placed at the hub for the yards (e.g. 2310 on PO 8155) isn't missed (Max 11/5).

- Glenwood insulation via GJ: GJ's open POs count. Stock on order into GJ above GJ's max covers Glenwood before any new JM line (U1321: GJ has 330 on order, Max 11/5).
- Every PO line on the hub sheet is checked against live BisTrack on-order before the draft goes out (Max 11/5: misses are not allowed).

- Transfers in transit count as on order. BisTrack's on-order leaves them out, so buyers' reported transfers go in buyers.json inbound_xfer until received (Misty HSS40L 96, Alex 1503K 5 on T13820, 11/5).

- Westpac pallets (Edwin, Max 11/5): hot mud 96 per pallet, lightweight 64, full weight 48. Full pallets only.
- Montrose HSS40L max 107 so it orders 1 pallet at a time (Misty 11/5, Max approved).

- Glenwood (Edwin 11/5): FFM and A411410 off stock, special order only. MT4300 6/12, MT6W 5/10, 55260 max 6 (full box/case).

## Yard skips and other per-item rules
Kept in buyers.json: skip, skip_all, skip_suppliers, brand_yards, skip_desc_rx, oh_override, minmax, po_pack, pack_rx, vendor_buyer, vendor_truck_lb, source_from, steel_10_yards. Each entry carries who said it and when.
- note: Who orders what at each yard. Categories come from cat() in gen.py. 'xfer' = the buyer who gets the 'Ask GJ / Glenwood to send' lines for hub items (insulation, ACT, grid). Stucco/plaster at every yard goes to the colorists (colorist@outwestdrywall.com). GJ hub ACT/grid/insulation go to Hugh's sheet.
- box note: Carton/box counts for sending transfers in whole boxes. Codes here override the description. Grid from Hugh's 11/1 truck sheet; DX white = DX black; DXT and DXL same as DX; M7/M9 40 pcs (Max 11/2). Still unknown: W1212C, DXCE.
- minmax note: Buyer-set min/max approved by Max; overrides the planner on the order sheet until Hugh loads BisTrack. [min, max, note]. Where the buyer gave only a max, min was kept at the planner's or half the max.
- supplier note: Supplier fixes from buyers (Grabber #403780, Alex 11/2) until set in BisTrack.
- exclude note: Tools are not on the buyer sheets (Max's rule from the start). Product group Tools plus these tool lines.
- stucco hub note: Plaster Weld / Weld Crete (Larsen): Glenwood is the hub for every yard and Edwin places the POs (Edwin 11/2, Max 11/3). GJ sells almost none.
- po pack note: Dryvit pails order a full pallet of 27 per item (Max 11/3). P112 in 4s (Lupita 11/2).
- po pallet nearest note: USG grid via Western Interior: round the PO to the NEAREST full pallet, at least 1 (Max 11/3). [pcs per pallet, ctns per pallet] from SharePoint Product Information/GRID Product Data & Weights.xlsx. Other grid orders by the carton.
- overstock note: Don't put a line on the sheet when on hand + on order already covers 90+ days of sales, even if it's below a one-bunk min (Max 11/4, Durango 14R8/38R8).
- steel note: Max orders steel for Glenwood and GJ himself. Order qty is a multiple of 10; snap up to a quantity that divides the bunk/lift evenly (and is a multiple of 10) when that adds 10 pcs or less; 75%+ of a lift orders the full lift (Max 11/4). Confirmed 11/4: when no multiple of 10 splits the lift evenly (e.g. 144-pc lift), order plain 10s (Max).
- oh override note: Physical counts from buyers. Only used while BisTrack still shows the same wrong on-hand; once BisTrack changes, BisTrack wins.
- source from note: Red duct tape: Eagle bought Bron RDT in bulk; any other yard that needs red duct tape gets RDT transferred from Eagle instead of a PO (Jeff 11/4).
- yeti note: Yeti kits are moving to the split codes YETI-A / YETI-B (codes built). Max is converting GJ and Glenwood stock off the YETI set code on 11/4; Eagle's 8-set transfer goes on the new codes after that (Max 11/4).
- hub cover note: Hub covers its yards' transfers: if what it has to send would take the hub at or below its own min, the hub's order includes the transfer amount plus enough to get back to its max, noted with the yards it's for (Hugh 11/4, two emails). Hub holds (skip) still win.
- notsetup note: The 'Not set up in BisTrack' list was mislabeled. Those items DO exist in BisTrack; they are set to Stocked = No at that yard, so the Daily Stock SmartView leaves them out (e.g. DVTSB1 at GJ: product exists, Stocked = No, 25 due). The ask for Hugh is to flip Stocked to Yes + load min/max, not to create records (Max 11/4).
- vendor buyer note: Whole-vendor routing: Eagle Prime Source goes to Juliana (Fortune 11/4). Westpac at every yard goes to that yard's joint-treatment buyer so one person builds the truck (Max 11/5).
- westpac pallet note: Westpac mud and setting compound order by full pallets only: HLW 64, HTOPGL 64, HAP 48, HTB 48, HSS5L/20L/40L/90L 96 (Edwin 11/4).
- weights note: Unit weights in lb from BisTrack product records (11/5). HEZ shows 0 and HPC has no weight in BisTrack.
- bistrack updates note: Who changes BisTrack: Max makes single-item updates himself (one min/max, one stocked flag). Hugh only does batch loads (import files). Route one-offs to Max, batches to Hugh (Max 11/5).
- questions rule: STANDING RULE (Max 11/5): whenever a question comes up about an item, a min/max, a vendor or a process, don't just ask Max. Draft an Outlook email (draft only, never send) to the buyer or branch manager who owns it, with the context they need to decide: on hand, on order, sales per week, planner vs BisTrack min/max, cost, pack/truck limits, what other people said, and clear options. Cc the manager when two people disagree. Tell Max the draft is waiting.
- 1lb note: 1# screw boxes: none stocked except Glenwood MTD8121, PFZD7161, MT89161, PF7161 (Lupita) and Eagle CS1141, CS1581, FS1141, FS1581 (Juliana). GJ, Montrose, Durango none. All buyers answered 11/5. Ordered in boxes of 4.
- skip suppliers note: Whole-vendor pause: every item from these BisTrack suppliers is skipped at every yard until Max lifts it. Remove the key to resume.
- brand yards note: Firestop brand by yard. STI (SpecSeal) for Glenwood and Eagle; Balco (Metacaulk/MC) for GJ, Montrose, Durango. Items of the other brand are never suggested at a yard; GJ is the Balco hub for Montrose and Durango.

## Added 11/9 (feedback since 11/5)
- 362S125-18-14 (20ga 14' stud): Montrose is way over max. Any yard that needs it pulls from Montrose before ordering (Misty 11/5, Max 11/5). In buyers.json source_from; gen.py now shows the sending yard's stock and puts Montrose's send-out lines on Misty's sheet.
- Non-stock grid is special order; Max wants the codes turned off: DXCE224, DXCE424, M7CE, MS174, Kenbeck flex angle UF78-WH / UF78I-WH, Prelude 7300-WH / 7800-WH (Max 11/7). In skip_all.
- YETI set code is set to no sales / can't purchase; use YETI-A / YETI-B (Hugh 11/6). In skip_all.
- Eagle customers won't buy Shurtape 112M/2M; reorder 3M only. Eagle's extra Shurtape goes to GJ; Montrose and Glenwood will also take it (Hugh, Chris, Alex, Lupita 11/6). Notes on the lines.
- Eagle DGLW26: 24 on T13085 from GJ on Monday's box truck (Chris 11/6). In inbound_xfer. Montrose HSS40L inbound removed (received, Max 11/7).
- T11715 (Glenwood to Montrose, CBV1 40 / CBV112 30) never arrived; damaged at Eagle, ClarkDietrich claim open (Hugh 11/6). Don't count it.
- Montrose added 3 bunks 58DG8 + 1 bunk 12DS8 to Cody's Glenwood G-P order 11/9 (Jordan).
- Hugh is out until 11/23. His 11/4 min/max import didn't fully take (Max 11/7). Sheets stay on planner / buyers.json numbers until it's fixed.
- Cody's Glenwood board min/max proposal (11/5) is waiting for Max's OK; not applied.
- Montrose 58SB12: 850 sheets are ACES job stock for Hotel Columbia, invoicing this week. Not excess; held off the order sheets while Jordan finds out why 78 more are on order (Jordan 11/9).
- AG Glenwood ship schedule (11/9): 58F12 covered through 12/29 (20 trucks, 9,490 sheets) and matches BisTrack except new PO 8201. 58F8 shows 2,288 on order in BisTrack but only 416 on AG's schedule; Cody asked. January 58F12 trucks still need booking.
- Kraft insulation (K1263, K4924) isn't sold at Glenwood or Eagle; never order or transfer it in there (Max 11/10). Eagle's sales history shows some kraft (likely jobs) and 180 K1263 on hand: excess.

## Zero A-item stockouts (Max 11/10)
- Class A items must never stock out. The sheet no longer treats an open PO as cover if on-hand runs out before the PO lands (planner median lead time). It asks the nearest yard over its max to send enough to cover until the PO plus 3 days ("run-out risk" lines). Board is excluded (not worth the fuel). Triggered by Glenwood 362S125-18-10 running out 11/10 with a lift on order; 120 asked from Eagle.
- AG 5/8 4x12 (58F12) trucks: always plan and order 468 sheets (18 bunks) per truck, every yard. A 494 on AG's ship schedule only means a high-capacity trailer happened to be available; never plan on it (Max 11/10).
- Glenwood casing bead / corner aid / stucco trim belongs to Deddier (Deddier@outwestsupply.co) and Edwin, not Max. Never add it to Max's steel sheet or ClarkDietrich PO; route it to them (Max 11/10).
- Legacy steel codes (BisTrack ReplacementId set) are never suggested; use the industry code. 3581020ST3 -> 362SLT300-33-10, 35816T -> 362T125-54-10, 61016CSJ -> 600S162-54-10 (Max 11/10).

## Min/max import files (Max 11/10)
- Built per yard with ordersheets/build_minmax.py (calc_out.json, buyers.json, planner.html, yard, branch code). Import tab = Hugh's 5 columns (BranchCode, ProductCode, StockLevelMin, StockLevelMax, Stocked), every cell filled. Audit tab shows BisTrack now vs new and why; yellow "Needs buyer OK" lines must be answered before Hugh loads. Lines within 25% of the current max are left out. Temporary holds are left out. Skipped/legacy codes go to 0/0, Stocked = No. Glenwood first (pilot), then the other yards.
- Kaleo handles insulation only. Never send him ACT, grid or anything else (Max 11/10).

## Order-sheet cadence (Max, 11/10)
- Order sheets and buyer drafts go out ONCE A WEEK, on Monday at 11:23 MT, after the Monday planner rebuild. They no longer go out every day.
- Each weekly run reads the last 7 days of buyer replies, Max's sent mail and Teams before it builds the sheets.
- The weekday planner refresh still runs every day. It does not create any drafts.

## Buyer feedback 11/9 (read 11/10)
- Durango (Pablo 11/9): U1339 and AU397 aren't movers there. Don't stock them or transfer them in. They're in skip.
- Durango (Pablo 11/9): Durango doesn't order Yeti Hydra (YETI-HYDRA) anymore. Yeti XL is the big mover. YETI-HYDRA is in skip for Durango.
- Durango (Pablo 11/9): Pablo plans to get insulation as half-truck shipments from Kaleo instead of GJ transfers. Check with Kaleo before you put Durango insulation on a GJ transfer.
- Durango K259: Pablo says it hasn't come in since the first load, but the planner shows steady sales. It stays on hold. The question went to Kaleo, cc Pablo, on 11/10.
- Montrose (James McCarthy, colorist, 11/9): CBL78W doesn't normally sell, so it needs no min/max. A few were only kept as backup when CBS78W orders were delayed. It's in skip for Montrose.
- Glenwood doesn't stock 12LR5412 (54" Light Roc). Don't order it or transfer it in. BisTrack showed -112 on hand on 11/11 (Max 11/11). In skip.

## Building any one-off buy plan (Max 11/11, after the drywall pre-buy misses)
- Every buy plan, pre-buy or truck list must apply buyers.json, the same as the weekly sheets: skip, skip_all, minmax overrides, notes, oh_override, POs known to exist but not in BisTrack. The 11/11 pre-buy didn't apply them. It put 12LR5412 on Glenwood (not stocked), 546 58FCC12 on Montrose (Jordan's max is 78), 2 bunks each of 14R8/38R8 on Montrose (Misty: one bunk at a time), 58DG8 already on Cody's order, and 312 58FCC12 at Glenwood on top of PO 8201.
- Forecast with the same months last year x this year's trend (Aug-Oct this year vs last), not the 12-month average. On 11/11, 58F12 ran GJ -42%, Eagle -24%, Glenwood -17%, Montrose +41% year over year, and Eagle's January runs at less than half a normal week.
- Items with fewer than 26 order lines a year are job-driven. They get no pre-buy; flag them for the buyer. Negative on-hand, or a blank supplier, means ask the owner first. Don't put it on a truck.
- The corrected method is saved as ordersheets/prebuy_plan.py (quantities) and ordersheets/prebuy_trucks.py (truckloads and dates). Reuse and edit these for any future pre-buy. Don't write a new one-off.

## Before agreeing to ANY buy request (Max 11/12, after the B7700 miss)
When anyone proposes buying something (a truck, a PO, a pre-buy), whether it's a buyer, a vendor rep or Max, check the stock position BEFORE weighing their reasons:
1. On hand + on order against the planner max at that yard, AND across every yard that hub supplies, plus the whole company. Live BisTrack for the main item.
2. Weeks of cover at the recent pace (last 3 full months), not the requester's description of "a good level."
3. Any skip, hold, buyer min/max or note in buyers.json.
Open the answer with that verdict: overstocked, about right, or short, with the numbers. Only then weigh the requester's reasons (new customers, vendor tightening). If the stock is over max, the default answer is "use what we have first." The request has to prove the extra need.
(Miss on 11/12: Kaleo asked for 2 more B7700 trucks into GJ. I judged it on his framing and said it mostly made sense. The company already had 2,873 bags against a combined planner max of 659, about 3.5 months of cover.)
- Slow items with big packs (one bunk is more than 4 weeks of January sales): don't carry a full bunk of safety stock into February. The Feb 1 floor is lead time plus 2 weeks of January sales. Glenwood 38R8 went from 2 bunks to 1 this way (Max 11/12).
- Pre-buy emails tell buyers to follow the plan only if it fits under cover, and ask each yard for its total sheltered 4'x12' bunk spots, so total storage can be sized (Max 11/12).
- Shed capacity is kept in buyers.json "storage", in 12' bunk equivalents (8' = 2/3, 9' = 3/4, 10' = 5/6). Glenwood is 595, from Max's 11/12 photos, all positions confirmed; other pallets can be moved out of board spots. Any buy plan must keep the year-end board on hand under that number.

## BisTrack SmartViews for order sheets (added 11/12/2026, all shared with the API)
- 846 Open PO Lines by Branch (filters Branch, ProductCode, Supplier; blank = all). Use it to check every on-order number line by line. If BisTrack's on-order total doesn't match the open PO lines, flag the difference (that's how the bad PO 8219 got caught).
- 845 Monthly Usage by Product and Branch (filters Branch, ProductCode, Months; blank = 36). Ignore Branch ID 0 rows (company roll-up). Use invoice lines a year for the 26-orders-a-year rule.
- 847 Open Sales Orders by Product (filters Branch, ProductCode, Customer). Use it for job-driven demand already on the books.
- 842-844 are old copies with a broken blank-branch filter. Don't use them.

## Steel (Max 11/12) - LOCKED RULE
- Steel is ordered in FULL OR HALF BUNKS ONLY, at every yard. Quantities round up to the next half bunk (6" structural: 72-pc half lift). This replaces the 11/4 multiples-of-10 rule.
- Steel items with no bunk size on file still show in 10s with a note "bunk size unknown" until Max gives the bunk count. Ask him for the missing counts; don't guess.
- Stocked steel must NEVER run out. Planner: steel min uses a 99.9% service level, safety stock of at least 1 week and up to 4 weeks of sales. Order sheets: the run-out check (on hand won't last until the PO lands -> borrow from the nearest yard over max) runs on every stocked steel item, not just A items.
- Transfers between yards can still move loose pieces in 10s. The bunk rule is for purchase orders.
- Outside the bunk rule, ordered in multiples of 10 (Max 11/12): 200CR-15-10, 200HS-15-12, 250CT-33-12, 250JR-33-12, 400CT-33-12, 400JR-33-12, 61020JR, 362S162-43-16, 600S162-54-16, 362SLT250-30-10, 600SLT250-30-10, 600FS-30-10, 600FS-43-10, 600FS-54-10, RC112, RCD112, BC, CDSC, FB43, FB68, RSIC1, CD78SS (buyers.json steel_10s). They still get the never-run-out mins and run-out check.
- RCD112 is a legacy code (use RCD). It's in skip_all and is never suggested (Max 11/12).
- 250S125-18-14 is stocked at GJ (Max 11/12), even though the planner shows it as not stocked there. GJ's stock isn't excess, so don't suggest transferring it out.
- Steel 16' and longer (code ends in -16, -18, -20 or -24) is outside the bunk rule. It orders in multiples of 10 (Max 11/12).
- CDSC (ClarkDietrich sound clip) orders in boxes of 100 (Max 11/12). In buyers.json po_pack.

## SmartView API check (Max 11/12)
- At the start of every weekly run, test these views through the API with a small page: 818, 837, 845, 846, 847, 753. Also test 752, 751 and 93 once they're shared. If any comes back blocked ("not found or no access") or errors, list it at the top of Max's email with the fix: open it > User Access > tick "Available to all users" (or add BT API Admin).
- New SmartViews come from the .xml generator, which sets "Available to all users" = Yes. Hand-built views need that box ticked.
- The full list and what to do with each view is in SmartView-API-Access_Checklist_v1.xlsx (Inventory-Ops / Intelligent-Replenishment-Tool-project / outputs).
- Also each weekly run: read SmartView 753 (directory) and list every view created or changed in the last 7 days that has AvailableToAllUsers = False and isn't drill-down only. Put them in Max's email with the fix. (Max 11/12: new views must be shared. BisTrack has no company-wide default that Claude can set.)
- GMC (black paper 2PP/1PP) ships FULL TRUCKLOADS ONLY, about 28 pallets of 144 rolls. Paper comes in one truck at a time into GJ and gets transferred out to the yards (Max 11/12).

## Weekly grilling of buyers, Hugh, sales and Max (Max 11/12)
Goal: get yard-level knowledge that isn't in BisTrack into this rules file, a few questions at a time.
- Every Monday run, after the order sheets: draft ONE short Outlook email per person who has open questions (DRAFTS ONLY, Max sends). People: yard buyers/managers (Chris, Misty/Jordan, Juliana/Aaliyah, Pablo, Lupita/Edwin, Cody when back), Hugh, sales (Kaleo, Billy, others as they come up) and Max.
- 3 to 5 questions per email at most. Every question carries Claude's suggested answer so they can reply "yes", "no, it's X" or "ask ___". Plain words, no forms. Can ride in the same email as their order sheet.
- The question list lives in the ledger: WORK AREAS/Inventory-Ops/Intelligent-Replenishment-Tool-project/open-questions.md (section "purchasing data gaps, all yards"). Add new questions there whenever the week turns up a gap (an item stocked wrong, an unknown pack size, a PO nobody can explain, a vendor term).
- Read the last 7 days of replies (already part of the run). For each answer: tick it in the ledger with who answered and when, and save durable facts to buyers.json / this file. Anything that changes money (min/max, a vendor commitment, cancelling a PO, a buy) is NOT applied until Max OKs it. List those in Max's email.
- No reply after 2 weekly rounds: one nudge, then hand that question to Max.
- Don't re-ask anything already answered in buyers.json, this file or the ledger.
- First round goes out the first Monday Outlook drafts work again (Outlook was down 11/12). If Outlook still fails, say so in the summary and try again next Monday. Don't loop.
- First-round topics: covered 4'x12' bunk spots per yard; entering the vendor's ship date on every PO line; big jobs starting or ending in the next 90 days; items they think are stocked wrong; vendor terms and pack sizes only they know. Hugh's SmartView sharing email is separate (reminder set for 11/23).

## Montrose min/max review (Alex 11/13, Max approved)
- Alex's answers are saved in buyers.json minmax['Montrose'] (36 items) and skip['Montrose'] (13 non-stock). Low sellers keep a small min/max (1-2 / 2-4) on purpose, because they sell at the counter. MC150-5 is 2/4: the planner's pallet rounding (max 37) was wrong. SAS90-28F and TT847 are 12/24 (one case of 12 at a time, Max's change from Alex's 24/36). These go into Montrose's import file for Hugh.

## Max 11/17
- 1503K at Montrose and the casing bead transfers (T13995 / T13305 / T11715) are handled internally. Don't ask about them or list them again.
- Questions to buyers stay strictly on inventory improvement: stock levels, pack/truck/vendor limits, covered storage, upcoming jobs, what should or shouldn't be stocked.
- Grilling questions ride at the end of each buyer's order-sheet draft (not a separate email) whenever that buyer gets a sheet.
- SmartViews 845/846/847 are shared (AvailableToAllUsers = True) but return no rows or columns through the API, even with a Branch filter (11/16-11/17). The query itself needs checking, not the sharing.
- Hub sheet while Hugh is out (back 11/23): insulation lines (JM, Rockwool, spray foam, foam board, blow-in) go to Kaleo; ACT, grid and everything else go to Max. The stucco/plaster sheet doesn't cc Kaleo. Ask Max before routing hub items back to Hugh (Max 11/17).
- 11/17 order sheets were built from a stock pull Claude ran itself (SmartView 787), because the 11/16 planner refresh hit the usage limit. The Monday demand/lead-time rebuild did not run this week.
- Every transfer line names both yards: "Transfer from <sending yard, branch> to <receiving yard, branch>", and says which yard ships it. Never write "transfer to GJ" when GJ is the yard sending (Max 11/17, stucco sheet).
- Spray foam is stocked and ordered as A and B sides (1 set = 1 A + 1 B): YETI = YETI-A + YETI-B, YETI-XL = YETIXL-A + YETIXL-B. Sales history sits on the set code; on hand/on order sit on the A/B codes. Sheets count the smaller side as sets on hand and order/send the same number of each side. Hydra-XL has no A/B codes in BisTrack yet; ask Kaleo before ordering (Max 11/17). In buyers.json "kits"; refresh keeps the A/B codes via refresh/keep.txt.
- OKON (OKON, OKON1, OKONW2, OKONW21, OKONSF1, OKONSF5) lives at GLENWOOD with LUPITA. Glenwood stocks it; Lupita orders it from Paint Sundries with her masking tape order. No other yard stocks it (GJ has never sold it); if a customer elsewhere needs it, it's sent from Glenwood. It is not a stucco/hub item and never goes on Jeff's stucco sheet (Lupita; Hugh 11/2 + 11/6; Edwin 11/3; Max 11/17). Miss on 11/17: Hugh's 11/6 email was logged as "no change" instead of being turned into a rule. Any buyer correction must end up in buyers.json, not just in orderfeedback.
- Never suggest combining one yard's vendor truck with another yard's (e.g. Eagle + GJ Westpac). It isn't practical. Each yard fills its own truck. Only pairings a buyer or Max confirmed are allowed (Dryvit: Glenwood + Eagle, GJ + Montrose) (Max 11/17).
- Eagle's STI comes through Glenwood: Glenwood's STI order includes Eagle's share, then it's transferred to Eagle. Before suggesting or asking anything about an Eagle STI item, check Glenwood's on-order and open transfers (Max 11/17).
- Open transfers (SmartView 837) count as on order at the receiving yard, automatically. Save the pull as ordersheets transfers.json next to calc_out.json before running gen.py. T11715 is ignored (Max 11/17).
- BEFORE ANY QUESTION OR SUGGESTION goes in a draft (Max 11/17, after the Fortune/STI and OKON misses): check that item at every yard for on hand, on order, open transfers (837), buyers.json notes/skips/holds, and RULES.md. If the answer is already there, don't ask. Hand-written questions get the same check as sheet lines.
- W1206C and W1212C (hanger wire with clip & pin) come in bundles of 100. Transfers and POs go in whole bundles (Max 11/17). In buyers.json box + po_pack.
- GJ now stocks 58DG8 (DensGlass 4x8) and 58DS8 (DensShield 4x8) (Max 11/17). They aren't set as stocked at GJ in BisTrack yet, so they won't show on GJ's sheet until min/max is loaded. Ask Chris in the next GJ sheet what min/max he wants (suggest 58DG8 40/80 = 1-2 bunks), then Max OKs it.
- HUGH'S LIST (buyers.json "for_hugh"): when Hugh is back (weekly run on 11/23), draft Hugh ONE email with every open for_hugh item (draft only), then mark each "sent to Hugh <date>". First item: GJ Stocked = Yes + min/max for 58DG8 and 58DS8 (Max 11/17).
- Prime Source import container items (CS114, FS114, CS158, FS158, CS200, FS200, MTD812) come in pallets of 48. GJ is the hub. Transfers out of GJ go in full pallets of 48 (rounded up, at least one) when the receiving yard sells a pallet in about 3 months or less; slower yards get loose boxes up to max, e.g. FS200 at Glenwood (Max 11/17). Container items are never borrowed from a non-hub yard. In buyers.json container_items + container_pallet.
- Eagle (Juliana 11/17): 58F10 is a slow seller, keep one bunk on hand in the slow season. 12LR12: a full AG truck of 646 ordered 11/17. PF7165 counted 5 and corrected in BisTrack. NS1 is ordered from Prime Source as GRL13 (buyers.json vendor_part). GRL15M is on her latest Prime Source order. CS1145, MTD8125 and CS1005 go on her next Prime Source order. She didn't answer: 250S125-18-8 special order, supplier for B4110/SP58TH, covered bunk spots. Ask again next week.
- Montrose (Alex 11/17): SDC125C 3 coming from Glenwood. CS114 and CS158 turn fast; max 72 (1-1/2 pallets), mins 32 / 23 (Alex 11/17, Max approved 11/17; on Hugh's list). CS158: half pallet arriving next week plus a large order at the end of November. Alex is pulling CS114 from Durango this week, an exception to the GJ-only rule for container screws.
- Montrose (Alex 11/17, grilling answers): nothing stocked wrong at Montrose since his 11/13 review. He will enter the vendor's ship date on every PO line from now on. Don't ask either again.
- SWD is closing (Kaleo 11/17). Yeti, Yeti XL and Hydra XL spray foam are no longer stocked: no reorder point, sell to 0, never suggest a PO. The replacement is JM High Lift HFO foam. Kaleo and Aubree are getting Hugh the data sheet to set up A and B part numbers. When those exist, carry the Yeti + Yeti XL sales volume over to them.
- Durango insulation comes on Kaleo's JM half trucks, not GJ transfers (Pablo 11/9, Kaleo 11/17). The sheets list it under "Johns Manville half truck into Durango". GJ still keeps a little extra kraft batts as a buffer in case a Durango truck isn't ordered in time.
- K1263: GJ takes Eagle's extra instead of buying, for now, until Fading West is back on track (Kaleo 11/17).
- K259 Durango: stock it, IWS asked for it. 16 bags per pallet; min 8 / max 16, one pallet at a time; re-check once it moves (Kaleo 11/17, Max 11/17; on Hugh's list).
- Sheet fixes from Kaleo 11/17: one line per item per transfer list (duplicates merged), and Glenwood rows inside "Johns Manville into GJ" are labelled "FOR GLENWOOD" because their on-hand/min/max are Glenwood's, not GJ's.
- Eagle min/max review (Fortune 11/18): HANDLE (material handling fee), FUEL and PALLET-QUIKRETE aren't inventory. They're in skip_all now. HTOPG and UP3 were already answered (11/2, 11/4) and shouldn't have been asked again. Min/max review files never show fee or non-inventory codes, and never re-ask codes already in skip: those go straight to 0/0, Stocked = No in Hugh's import.
- EPS324 (3" EPS 2x4) is not stocked at any yard. It's special order for jobs (Billy 11/18, Max agreed). Billy is the company's stucco expert; weigh his stucco/EPS calls heavily. EPS check 11/18: every other EPS size has 5+ weeks across the yards. Rebalance by transfer, don't buy.
- TABLES IN EMAILS (Graham's suggestion, Max 11/18): every table in an email draft has visible borders. The Outlook connector rejects any table attribute (border, style, width), so tables of up to 6 columns are drawn as a monospace grid inside <pre> with ordersheets/grid.py (grid(header, rows)). Wider tables (order-sheet lines, 9-10 columns) stay as plain HTML tables because a grid that wide wraps on phones; the attached spreadsheet carries the borders. Keep grid cells short so a table stays under about 90 characters wide.
- Stucco min/max review, Eagle (AnaMae + Aaliyah 11/19): Y means use the planner's number, N means keep the current BisTrack min/max. Kept at BisTrack: CA10 209/289, CBE38 226/316, CBE38W 118/178, CBS12 93/153, CBS38 9/39, DVTBST 1/2, DVTQPP 1/2, GRP21 1/2, PW5 1/2, VVEJ1210 3/27. Not stocked at Eagle: BSFF, DVTAA, DVTAFM6, DVTDF, DVTSAMPLEW, DVTSB1, EPS3448, GRBCS1099, PLAKKS. EPS21224 is job-driven, special order. Eagle's extra DVTQPP from T14080 goes back to GJ (they asked for a couple, got a pallet).
- LLP (Lath Lock Plates): leave it alone at every yard. No sheet lines, no questions, no min/max changes in Hugh's import (Max 11/19).
- Eagle review (Fortune 11/18): 3M77, 3M90, SNS129W, TT847 come in cases of 12 (po_pack). Min/max for these: pending Fortune OK on proposed 6/12 (she wrote min 12). Eagle has ~3+ years of TT847 (148) and SNS129W (152) on hand, so no orders on those for a long time. Rest of her review loads as shown.
- Eagle review (Juliana 11/19): all Decide/FYI lines approved except TT9000 (Tearaway L bead), which stays stocked at 16/20. Live check 11/19: TT9000 0 on hand, 250 pcs on order; CS114 13 on hand (4 allocated) + 48 on order.
- Agreed transfers that aren't in BisTrack yet count as on order (Max 11/19). Before recommending, search Max's email for "transfer" from the last 2 weeks. The 11/17 Montrose steel split (Friday 11/20) sends Glenwood 100 600S125-18-14 and 40 600S162-43-12, and Eagle 140 362S125-18-14, 52 600S162-43-16 and 40 600S162-43-14. None of it is in 837 yet. Also: 846 open PO lines still returns nothing, so on-order comes only from the stock_level totals. Say so whenever on-order matters.
- On-order check (Max 11/19): 846/843 still return no rows and no columns, so the query itself is broken (not a sharing problem). Workaround: 820 (PO Paperwork Check) lists every PO header by branch, including SAVED POs that BisTrack doesn't count as on order. 790 lists PO lines by PurchaseOrderID (2nd field), but leaves out saved POs and some Incomplete ones. Always check 820 for saved or stale POs before recommending an order. Glenwood 11/19: PO 7128 still has CBV1/CBV112 open from July.
- 2310 stockout (Max 11/19): GJ sold 97 cartons in one recent week (its max is 42). The hub reorder (PO 8155, 11/4, Western Interior) was only 45 = GJ's own max, with nothing for Glenwood/Eagle. It was still unreceived on 11/19 with no confirmation or expected date. Glenwood hasn't bought 2310 since before July and relies on GJ. Rules: (1) hub POs for ceiling tile must include the yards' shortfalls, not just the hub's max; (2) any week that sells more than the hub's max triggers an immediate reorder flag in Max's email; (3) any Western Interior PO older than 7 days with no confirmation or expected date gets flagged.
- 11/19: the Friday Montrose steel split is now in BisTrack as transfer 14165 (Montrose to GJ), and Juliana entered the Eagle to Glenwood steel as 14195. Count them from 837 only, not from agreed_transfers.
- Eagle review (Aaliyah 11/19): N (keep current BisTrack) on 2110, the 8 access doors, CCW-48, CCW-IC10, DX24, LD, QG315; everything else as shown. Open: DWS4-13-20/DWS12-13-20 approved to order-on-demand even though Eagle sold 320/16 in 13 wks; confirm it was one job.
- Spray foam (Kaleo 11/19): JM Corbond Hi-Lift Winter Blend, CORBONDHFOW-A/-B (kit). 80-set truck plus 3 free at $1,980/set. B side has a 6-month shelf life: date-code it, sell first-in first-out, and finish the SWD (45 Yeti XL sets) first. Store at 50-80F. There is NO JM rebate on spray foam (Max 11/19), so it does not count toward the AD JM insulation tier.
- AD JM rebate (Max 11/19): spray foam (Corbond HFO) earns no JM rebate. It is not a way to reach the JM 3% tier. Never count spray foam in JM program math. Without it, the JM tier is back to "only if AD shows the extra rebate beats the carrying cost" (11/18 analysis).
- Montrose stucco review (James 11/20): answered from CBV2 down only. N/keep: DVTAF5, DVTAFM4, GRBCS1117, GRP17, ODWS, PW5, TL1, D100 (Summit Sealant); GRGSW16114 1/3. Open: OKON1 at Montrose (conflicts with OKON-at-Glenwood rule), LLP 1000/3000 suggestion (LLP on hold), and the 18 blank casing bead/corner aid lines. Glenwood/GJ tabs still blank.
- Montrose (Alex 11/20): 58DG8 20/40 (Zelham job); U1321 40/80; HSS20L one pallet at a time (96, max 107); FE375R not stocked; 58SB12 hold off, 2 bunks at a time; CertainTeed grid keep about 3 months, rest to GJ; no 9 or 10 ft board at Montrose; board storage by item in buyers.json storage.

## 11/23 (Max)
- Jeff Pickett is no longer with Outwest. He's off every mailing list. Stucco/plaster sheets, questions and min/max reviews go to the colorists only (colorist@outwestdrywall.com). Tabs are named "<Yard> - Colorists". Older "(Jeff 11/x)" citations stay as history.
- Montrose stucco review is finished (James 11/23). Answers are saved in buyers.json minmax/skip for Montrose. OKON1 at Montrose: James wants to keep 1/2, but the OKON rule says Glenwood only. It's on hold for Max.
- Min/max import for Hugh = build_ready.py. It produces one all-yards file. The Import tab holds only (a) lines a buyer reviewed and returned, plus (b) buyer-set/not-stocked decisions already in buyers.json. Every other planner suggestion sits on "Waiting on review" until its owner answers. Unanswered lines stay as BisTrack has them.
- Steel lines a buyer OK'd on 11/10 whose values the new steel rule has since changed are held for Max to choose.
- build_minmax.py: a skip reason that says "leave ... alone" (LLP) is now left out of the import. Before this fix it was zeroed.
- OKON1 at Montrose (Max 11/23): Montrose stocks OKON1 at 1/2. All OKON ordering stays at Glenwood (Lupita). Montrose's OKON1 comes by transfer from Glenwood and never gets its own PO (source_from OKON1 = Glenwood Springs).
- Steel maxes (Max 11/23): load the new steel-rule min/max at every yard wherever it raises the max. This doesn't wait on buyer reviews. 153 lines went in on 11/23. Where the rule would lower a stocked steel max (Eagle RC1, 200HS-15-12), BisTrack's current numbers stay. Steel the planner wants to take off stock (order-on-demand) still waits for the owner.
- Steel order-on-demand (Max 11/23): stocked steel that sold anything in the last 13 weeks stays stocked; never zero it. Only steel with no 13-week sales can go to 0/0, and only with the owner's OK.
- Minimum order rule (Max 11/23): no max can be lower than the minimum order (lift, case, carton, box, pallet). Crane Composites FRP comes in lifts of 50 (CCW items). Dryvit is per item: every stocked Dryvit max is at least 27.
- Glenwood board (Cody 11/5, trimmed by Max 11/23): 12MB8 34/102, 38R8 40/100, 12PB5 20/60, 12PB8 30/60, 12SB8 10/40, CCW-48 15/65. Cody's "14R4" was 14R8, which stays 120/180.
- Access doors (Cendrex, Acudor, Karp) are parked: no min/max changes until we cross-reference the three brands with sales history.
- GJ switched from EXP to Dens (Max 11/23): 58DG8 80/120, 58DS8 40/80 (40/bunk), 12DS8 160/210 (50/bunk). 58EXPS8, 58EXPTB8 and 12EXPTB8 go to 0/0 and sell down. GJ's EXP history counts toward the Dens codes (history_from). 58DG8 and 12DS8 still need setting up at GJ.
- Prime Source container items (CS114, FS114, CS158, FS158, CS200, FS200, MTD812, SDZ114): GJ's min/max covers all yards for a once-a-year container. Keep BisTrack's numbers, and the planner never suggests GJ min/max for these. A container is on the way (11/23).
- Dryvit/stucco hub questions go to Edwin, Billy Berry (Billy@outwestsupply.co) and the colorists.
- Wind-Lock Essential 5: skipped (Max 11/23).
- 2026-11-23 Jordan: Montrose 58SB12 26/52, Max approved; 78-sheet order = National missed the truck change
- 2026-11-23 Cody Glenwood review merged (Max): 58F10 234/338, 58MB8 156/624, 12LR8 102/510, 1MBS12 40/120, 58F9 104/468, 12SB8 10/46, 12F12 34/68, CCW trims 50/150 & 50/100; 14R8 120/180, 38R8 40/100, CCW-48 15/65 kept.
- Max 11/23: hold the Hugh import until all buyer reviews are back (due Wed 11/25); then send one final file.
- Juliana 11/23: Eagle 250S125-18-8 special order (0/0, Max approved, exception to steel rule); B4110 = Alba Sales, SP58TH = Grabber; covered bunk count coming.
- Edwin 11/23 Glenwood stucco: CBE*/D100 keep BisTrack; CBS1/38/38W 30/90, CBS34W 60/120; DM9W 16/32; IB 20/40; KDR020-1 2/3; DVTAS/QSM-SM250 special order (ZZ code for color-priced Dryvit); DVTBSS/DVTQPA/DVTSBA from GJ; VVEJ7810 job leftover.
- Max 11/23: GJ is the hub for ALL stucco/Dryvit; only GJ orders (full pallets); Eagle/Glenwood/Montrose/Durango keep small mins and transfer from GJ; Plaster Weld/Weld Crete stays at Glenwood. Two-truck Tremco split retired. Pallet minimum applies only at GJ.
- Max review 11/23: slow stocked steel = minimum stock, min half bunk / max one bunk (16ft+ and unknown-bunk items 10/20); CT grid only at Montrose + Durango; ISOMAX Glenwood only; black/white grid at Glenwood hub 1 carton/2 cartons.
- Max 11/23: Billy Berry has final say on stucco/Dryvit; cc Billy on all colorist emails; colorists get Billy's approval before replying.
- Max 11/23: Hugh handles the Prime Source screw containers; cc Hugh on container-screw emails.
- Billy 11/23 (final on stucco): GJ hub = common mid bases + only 4 accents (DVTQPA, DVTFSA, DVTSPA, DVTSPFA); no pastels at GJ; DVTG5/Primus only at markets that use them; DVTQPP discontinued; DVTP5 special order (Max); Color Prime + Color Prime W a pallet each at GJ (Max); no CP Accent/Limestone Accent/Pastel; GJ reorder points from Josh + Chris.
- Billy 11/23 correction: DVTP5 = Primus 5 gal, treat like Genesis wet pails: sparingly at markets that use it (Montrose keeps current 6/9), not at GJ. Not special order.
- Max 11/24: spoke Dryvit mins cover ~9 days (as-needed GJ transfers, assume weekly + 2 days) at 98% service; max = min + 1 week; colorist's higher number wins; GJ still buys all pallets (James 11/23 same-day demand).
- Max 11/24: action pings Mon + Wed; every assignment due on a Monday or Wednesday.
- Max 11/24: Hugh pulls the import from SharePoint (CoWork project folder outputs\minmax, newest All-Yards file); never attach it.
- Max 11/24 COMMUNICATION RULE: every email, chase and meeting prep moves the team toward the March 31 objective and milestones. Gauge people by group-dynamics stage (forming / storming / norming / performing) and engagement. Be very kind and thankful, name good work with the specific item, and hold people accountable plainly when they miss a date (what's late, what it holds up, new Mon/Wed date). Meeting prep = Max's talking points: short, read-aloud, in priority order.

- Max 11/24 MEETING PREP FLOW: he reads it live. Max-only line (stage + goal), then: 1 thank-yous, 2 what we're building / what's in it for them, 3 timeline, 4 what they'll see (rules), 5 the one thing holding us up, 6 go around the room (named direct questions, wait for a yes), 7 close. After-meeting chases in a footer. Lines written as quotes he can say word for word.

- Max 11/24 STYLE (from his edits): the team is 'the Outlaws'. Greeting = names only, no comma ('Kaleo, Jack'). Name who each ask is for when there are several recipients. Plain warm thanks. Full signature block, not 'Max'. Team talking points include: never stock out of our most important products; drywall by the bunk, last-year-same-months x trend, only what fits under cover; buy ahead of price increases intelligently. Don't read the Mon/Wed due-date rule to the team.
- Max 11/24 STYLE round 2: full sentences, not fragments; 'everyone's reviews'; credit managers with Max ('Max & Managers compare'). If Max edits an older copy of a draft, merge his edits into the latest version.
- Max 11/24: thank everyone by name, including people still behind, using something real (a rule they gave, list size, how close they are, keeping the counter moving). Never invent it. Frame what's left as 'you're close', not 'late'.
- Max 11/24: rotate 'the Outlaws' with other brand terms (the crew, the posse, the outfit, everyone who rides for the brand) so it isn't repetitive; 'Outlaws' once or twice per message.
- AnaMae 11/24: DVTFS 1 pallet Eagle->GJ; DVTQPP keep 29 at Eagle to sell down, no reorder; DVTSBP Eagle-managed pastel, 3 pallets needed for a job by ~12/4 (8 OH + 27 due, asked if included); Eagle has extra accent base for other yards; DVTSB 194 at Eagle vs 1 at GJ asked.
- Max 11/24 DELEGATION: never assume Max personally does anything; he doesn't place POs for others. Hub orders/transfers are coordinated by Josh, Hugh and Billy (cc all three). Every action in a draft gets a named owner who isn't Max. Max's list = decisions and approvals only.
- Max 11/24 EMAIL FORMAT (overrides earlier): no signature, end with 'Thanks!'; blank line between greeting, each paragraph and before Thanks; greeting 'Hi Name,' or 'Name, Name,' with comma; next-day deadline = 'by TOMORROW'.
- Max 11/24: GJ is NOT the steel hub (the 11/24 Chris chase draft wrongly said so; fixed). Only state hub roles that are written in the rules: GJ = stucco/Dryvit, container screws, Balco for Montrose/Durango, ACT/grid/insulation; Glenwood = Plaster Weld/Weld Crete, OKON.
- Max 11/24 (sent to Chris): 'GJ is the hub for ACT, Grid, Insulation, stucco and the screws containers.' Use that wording. Not steel.
- Max 11/24 DURANGO: just opened, not a good data source. Don't ask Dave, Pablo or Joe about Durango. Focus on Montrose, GJ, Glenwood, Eagle. Durango lines stay as BisTrack and don't hold the import; Durango joins later.
- Max 11/24: no empty spacer paragraphs in emails (they made 'extra large spaces'). Plain <p> paragraphs only; numbered points together with <br />.
- Misty + Jordan 11/25: Montrose review done (101 lines) and loaded in import v7. CT grid at Montrose ordered by full pallet only. Max storage sheets: 12LR12 2006, 12MB12 272, 58F12 2756, 58F8 260, 58MB12 234.
- 11/25: build_ready.py leaves Durango out of the import (Max 11/24 Durango rule).
- Hugh 11/25: BisTrack PO Import works (CSV: Product Code, Quantity, Branch Code, Supplier Code; Hugh converts + imports; buyer generates orders from Suggested Orders). No cost column: standard buy prices must be current. Transfers have no import (Hugh testing Suggested Orders for Branch Transfer items). SmartView 865 'Planner - Purchasing Setup by Yard' is live. Training answers by Mon 11/30.
- Hugh 11/25: Dane's job uses DVTSBP instead of DVTSB; 3 pallets total, Eagle's 8 + 27 in transit count toward it.
- Max 11/25: Hugh owns keeping standard buy prices current (planner POs price at standard buy).
- Edwin 11/25: Glenwood review (36 lines) back and saved; BN9, CJ093, TT4108 not stocked (only 8 and 10 ft bullnose; 10 ft arch bead only). B1XWEL10 400/1250: Beadex only, comes on the USG UP3 truck.
- Josh 11/25: 25 GJ stucco lines applied after Max sent the reply.
- Chris 11/25: GJ codes GRP15=NS114, GRP17=NS1, PL112=GRGSW16112, PL2=GRGSW162; GRP21 never at GJ. James 11/25: EPS148 special order only; DVTSB1 pallet = 190, DVTSB112 pallet = 125.
- James 11/25 (Billy cc'd): Montrose Dryvit min/max rounded to pallets (DVTSP 54/108, DVTQP 54/81, DVTGM 50/100, DVTSPF 27/54, DVTFS 27/54, DVTQPA/DVTSPFE/DVTSPA 18/27, DVTSPE 18/36, DVTSB1/DVTSB112 10/30, DVTP5/DVTG5 9/27). Extra goes to GJ.
- 11/25 SmartViews in use (keep, don't rename): 753, 787, 788, 789, 790, 837, 845, 846, 847, 809, 830, 831, 865 (+112, 87 for AR). Everything else Claude-built was listed to Hugh for cleanup. Any task that adds a SmartView must add it to this list.
- Kaleo 11/25: JM mineral wool (JMSAFB316) is obsolete at every yard; demand moves to Rockwool RXAFB316; sell down the JM stock. Sanctuary sells from Montrose only (direct truckloads). Eagle's K1263/K4924 stay at Eagle for Fading West (worst case to GJ as Durango backup).
- Max 11/25: Fading West doesn't buy from us anymore. Their kraft history (K1263, K4924, mostly Eagle) isn't real demand. Kraft at Eagle/Glenwood held until Kaleo answers (JM return / move to GJ / not stocked).
- Max 11/25: JM won't take the kraft back; Eagle's K1263 gets sold down (Kaleo picks GJ or Eagle).
- Hugh 11/28: SmartViews with filters must get EVERY filter on every API call, "" for blanks, or they return nothing. 865 = Branch, Supplier, ProductCode. 866 (new, Receipt Cost History by Yard) = DateFrom, DateTo, Branch, Supplier, ProductCode, LatestOnly. 752 = PONumber. 845/846/847 same fix pending filter names. 866 added to the in-use list. Retested 11/30: 865/866 work.
- CBE38 GJ avg cost $2.35 -> $2.89 (Hugh 11/28): Cemco receipt 11/13 at $3.22/pc vs Clark $2.35. Cemco list now $322/MLF, Clark $270/MLF. BisTrack std buy still $240/MLF on Cemco. Asked Hugh to update std buy and check main supplier (supplier switch needs Max's OK).
- Max 11/30: bring in ClarkDietrich for stock steel (price and SDI). Chris asked 11/30 to flag by Wed 12/2 anything that can't come from Clark.
- 11/30 correction: Hugh updated std buys 11/28 on steel (Clark list), USG grid, USG tile, STI. GJ stud/track now on Clark in BisTrack. Cemco casing beads/corner aids were not in that update; that's the open std buy ask. calc_out (11/23) supplier field for GJ steel is stale (shows Cemco).
- Hugh 11/28: only 6 of 31 lines from the 11/4 pre-vacation file took. All 25 misses are handled in the all-yards import (v11, 11/30): 0/0 lines in as not stocked; ES120BR GJ added 2/5 (build_ready step 4 now also picks up buyer/Max-set min/max on Stocked=No items it missed); JMSAFB316 obsolete, EPS3424 GJ special order, PC10 not stocked at GJ (all stay off); CB1141/CS1141/FS1001/FS1141 Glenwood wait on Lupita; DVTSB1/KDR020-1/BDR GJ wait on Josh/Billy/colorists. Hugh holds the stucco load until the GJ hub answers; he loads everything in one pass from SharePoint.
- Hugh 11/28 pack worksheet: staples have no pallet/case qty we'd order (buy by the box). Counts kept in buyers.json pack_ref, not fed to the max-under-minimum-order rule until Max OKs (would push ULP302 to 1/1000 and raise JM insulation maxes). Still open: rolls per case DM9W, DVTAFM9; bags per pallet 254P-G; RXAFB316 per unit.
- Max 11/30: STI products stocked only at Glenwood and Eagle. GJ/Montrose/Durango 0/0 not stocked (ES120BR at GJ reversed from 2/5 to 0/0). 11/30 BisTrack: 0 on hand of any STI item at GJ and Montrose.
- Max 11/30: firestop brand by yard is now enforced in the import (build_ready step 5 reads brand_yards: supplier, description regex, explicit codes). STI 0/0 not stocked at GJ/Montrose/Durango; Balco 0/0 not stocked at Glenwood/Eagle. GJ has 48 SNS129W + 5 AS205BR (STI) on hand: transfer to Glenwood (Chris, by Wed 12/2).
- Max 11/30: GJ slow steel stays stocked at 1 / half bunk: 250S125-18-14 1/150, 362S162-54-14 1/100, 600S162-43-12 1/72; 250SLT250-30-10 1/20. 362S162-54-16 pending its bunk count.
- Max 11/30: ClarkDietrich is the default supplier for all casing beads and stucco trim (buyers.json supplier until Hugh sets it in BisTrack, due Mon 12/7). Lath stays on its current supplier for now.
- Max 11/30: Montrose has no covered board storage; Alex's per-item storage limits are the cap.
- Max 11/30 STEEL RULE: no stocked steel goes to order-on-demand/special order. Any steel item the planner would zero is kept stocked with max = 1/4 bunk (rounded up) and min = half of that (at least 1); steel can never run out. Unknown bunk size: 5/10 until Max gives the count. Legacy local codes (BisTrack replacement set) are excluded. Max's explicit numbers win (GJ 250S125-18-14, 362S162-54-14, 600S162-43-12 at 1/half bunk; 250SLT250-30-10 1/20). Enforced in build_minmax.py. These quarter-bunk items reorder up to max (exception to the half-bunk order rule).
- Max 11/30: STI is Glenwood and Eagle only; GJ/Montrose/Durango never need STI (they use Balco), so Glenwood's STI min/max does not cover other yards.
- Max 11/30: every steel max is a multiple of 10, rounded up (build_ready step 4b, and the quarter-bunk rule rounds to 10s). Mins unchanged. GJ 600S162-43-12 1/72 -> 1/80.

## Weekly run 11/30 (learned since 11/23)
- SmartViews 845, 846 and 847 work through the API when EVERY filter is sent ("" for blanks): 845 Branch/ProductCode/Months, 846 Branch/ProductCode/Supplier, 847 Branch/ProductCode/Customer (tested 11/30). Use 846 for line-by-line on-order checks again.
- BisTrack PO import (Hugh 11/30, tested in Training): quantity in stock units (sheets, pieces, pails), BisTrack converts to MSF/MLF itself. Imported POs land Saved, unapproved, no PO number; a manager approves, then it still has to be sent (EDI or email). Transfers can't be imported: key approved transfers by hand from Feb 8. One file for all yards; run Suggested Orders once per yard before the next import or lines double up. Every row needs a Branch Code. Blank Supplier Code = the yard's default supplier. One PO per supplier per yard. Cost = standard buy.
- ClarkDietrich default for casing bead/stucco trim: Billy knows of no job or spec that needs Cemco (Billy 11/30). He asked that James be checked too.
- Stucco authority (Billy 11/30, twice): Billy says his stucco calls are suggestions, not final, and he leans on James McCarthy. This conflicts with Max's 11/23 "Billy has final say". Open for Max; until he answers, stucco questions go to James and Billy together.
- Starter board / DVTSBA (Billy 11/30): GJ sells no starter board; single-market items (starter board, Sandblast Accent) should pass through GJ, not be warehoused there; the yard that sells them owns them. Eagle should carry a little DVTSB1. Open for Max/James; no min/max changed.
- EPS1224 GJ 800/2400 (Chris 11/30, same as Josh 11/25). Waiting for Max's OK.
- Corbond Hi-Lift: Hugh used a different code than CORBONDHFOW-A/-B (Hugh 11/30). Kits entry not changed until Hugh gives the codes.
- Stucco sheet cc is Hugh, Billy and Josh. Never Kaleo (fixed 11/30; Kaleo had crept back onto buyers.json stucco cc).
- GJ Dryvit holds 11/30 (Max 11/23 pull-back rule): DVTSB, DVTSPE, DVTSPFE, DVTFS, DVTSPA held off GJ's PO because Eagle/Glenwood/Montrose hold far over their max. DVTSP: cut GJ's PO by Glenwood's ~130 extra.
- Westpac (Mike Gull 11/30): send every order as a PO with Westpac item number and description.
- gen.py 11/30: drafts now end with "Thanks!" and no name (Max 11/24 email format rule); intro says "Every Monday" (weekly cadence, Max 11/10).
- Trim-Tex 'free shipping Nov 10-11' vendor note removed 11/30 (expired).
- 2310: PO 8155 (100 ctn) landed at GJ 11/30, not yet received in BisTrack. Don't reorder; receive it, then T14310 sends Glenwood 40 (Max 11/30).
- Hub order emails (Max 11/30, after the GJ grid/ACT miss): build them from EVERY item in the category at all five yards (on hand, on order, allocated/open SOs via 847, last 13 weeks of sales), not just the lines that came out due on the sheet. Pull from over-max spokes before buying. Treat old notes' stock numbers as stale (BET197 Montrose was 41, not 91). Account for stock already sold on open orders and transfers (2310: the 40 to Glenwood were sold).
- If Max edits a draft while Claude is updating it, his save wins. Re-read the draft before every update and keep his edits (11/30: his Dane/DVTSBP line).
- Eagle covered board storage (Juliana + Aaliyah 11/30, Max 11/30): separate spaces by length, counted in bunks of that length: 396 bunks of 12' (incl. 54"x12'), 54 bunks of 9', 112 bunks of 8'. Cap each length on its own; spaces don't swap between lengths. Eagle will never fill the 9' space. In buyers.json storage. Eagle is placing the 11/12 AG truck plan within that.
- Eagle 58F12 POs 8346 and 8347 (Juliana 11/30) are 494 sheets each; the rule is 468 per truck (Max 11/10).
- GJ covered board storage (Max 11/30): 480 bunks by item: 58F12 108, 58F5412 70, 58F8 54, 12LR12 45, 12LR5412 40, 12F8 30, 12MB12 27, 58F10 22, 12DS8 14, 58MB12 13, 58DS8 12, 58F9 9, 12MB8 8, 58MB8 8, 58DG8 7, 1MBS12 5, 14R8 4, 38R8 4. 54 of the 480 are interchangeable (any item). Cap each item at its count; the 54 flex spots can absorb overflow.
- Eagle doesn't stock 58F10, it stocks 58F9 (Juliana 11/30; replaces her 11/17 one-bunk note). 58F10 in skip['Eagle']; BisTrack 78/104 needs 0/0 (Max, single item). Eagle 58F9: 761 on hand vs max 416 on 11/30, so no 58F9 on the AG trucks.
- 58F12 truck size (Max 11/30): AG's high-capacity trailer carries 19 bunks (494), but we don't know ahead of time when one is available. Plan and place every 58F12 truck at 468 (18 bunks). When AG confirms a high-capacity trailer on its ship schedule, the buyer can add the 19th bunk (26 sheets) to that PO. For stock cover, count unconfirmed trucks at 468. For covered storage, count them at 494 so the shed is never overfilled. Existing 494 POs stay as they are; they're treated the same way.
- Buyer-owners for planner-built POs from Feb 8 (Max 12/1, proposed, input due Mon 12/7): Aaliyah Eagle, Jordan Montrose, Cody Glenwood, Chris GJ, Dave Holland Durango. Hugh runs the weekly import. Durango is included here (exception to the 11/24 no-Durango rule): Dave gets the sheet with the caveat that Durango has little sales history, so its suggestions need an extra-close look.
- Hub pallet-minimum check (Max 12/1, after the DVTBST miss): before any hub line gets rounded up to a full pallet, check what all the yards hold against what all the yards sell (last 13 weeks and 52 weeks). If the network already has 8+ weeks of cover, don't buy; move spare stock by transfer instead. DVTBST: 27 pails across the yards against about 1 a week, so no pallet (held 12/1).
- 12/1 network check on the GJ Dryvit/ACT order (Max asked): sized on every yard's stock vs last winter's Dec-Feb sales x this fall's trend. Trim PO 8362: cut DVTFS 54, DVTSPA 54, DVTSPF 27, DVTGM 100; keep DVTSP 162; DVTSBP sized to Dane's job (~54). Don't add DVTBST, DVTSCFT, DVTCP, DVTDM9. 2310 second order 50, not 100. BET197 no PO, transfer from Montrose/Durango. Use winter (Dec-Feb) pace, not the 13-week fall pace, for stucco/ACT orders placed Nov-Jan.

## 12/1 steel follow-ups (Max)
- Steel quantities are ALWAYS multiples of 10: PO lines, transfers, overage pulls, mins/maxes. No 5s, ever (Max 12/1, repeated). Round overage transfers DOWN to 10s and maxes UP to 10s.
- CDSC replaces RSIC1 at Glenwood. RSIC1 0/0 not stocked. RSIC1 history counts as CDSC. Glenwood CDSC 500/700 (boxes of 100). Max may key these himself, also listed in the 12/1 Hugh old-codes email.
- Montrose steel overage (~$37k at cost over max, using the 11/30 quarter-bunk keep-stocked max) requested from Misty 12/1: GJ's shortages first, rest to Glenwood.
- Old steel codes (3581020ST3, 35816T, 61016CSJ at Glenwood; 35816T and RCD112 at Eagle; RCD112 at Glenwood and Montrose) still stocked with min/max in the 11/30 pull. They're in v11 all-yards import, which Hugh hasn't loaded. Asked Hugh 12/1 to load the old-code lines now and do the ReplacementId sweep.
- A half bunk that isn't a multiple of 10 (450 lift -> 225, 192 -> 96) rounds UP to the next 10 (230, 100). Enforced in gen.py steel10() (Max 12/1).
- Overage transfers: send only to a yard at or below its min, only up to its max, in 10s. Never push extra into a yard that doesn't sell the item (12/1 mistake: 310 of 150U50-54-20 to Glenwood, which sells none). The rest stays put and becomes source_from for the network (Max 12/1).

## 12/1 CHECK GATE (Max: "how am I going to trust you")
- Every order or transfer list runs through os/check.py BEFORE it goes into a draft or a reply. Checks: steel in 10s; not a skipped/legacy code; receiving yard sold it in the last 12 months; receiving yard at/below min; ends at or under max; no more than 16 weeks of cover at winter pace; for a PO, no other yard over max on it; for a transfer, the sending yard stays at/above its min. Any FAIL is fixed or explained line by line before Max sees the list. Show Max the check result with the list.
- 12/1 failures that led to this: Glenwood half bunks of 225/96 (5s), 45 from Montrose (5), Montrose overage dumped on Glenwood (35 of 38 lines failed), GJ Dryvit/ACT sized on one yard, DVTBST pallet minimum.
- Durango is never a transfer source for Glenwood (distance; Max 12/1). check.py ignores Durango overage on POs.
- Never call a saved PO by its PurchaseOrderID. Saved POs have PO Number 0 in BisTrack, so Max can't find them by that number. Name them by supplier, date and who saved it. Use the BisTrack PO Number for issued POs (Max 12/1).
- Max's saved ClarkDietrich PO from 10/30 at Glenwood is gone (Max 12/1). Never mention it or count it again.
- 12/1: Misty built TRN 14350 (Montrose overage: 362S125-18-14 240 + 600S125-18-10 40 to Glenwood, 600FS-54-10 10 + 600SLT250-30-10 10 to GJ). Count as on order. Montrose sold out of 362S125-18-12 (100 allocated vs 92 on hand); Glenwood sends 60 back (live: GW 484 on hand, 240 allocated, 244 available, 360 on PO 8268 with no expected date). check.py false-flagged it on 11/30 stock: when a buyer reports a sellout, re-pull live stock before running the check.
- GJ 362S125-18-12: 33 on hand, 25 available vs min 210, ~37/wk, nothing on order (live 12/1). Needs a ClarkDietrich bunk (300) on Max's GJ steel order.

## Hugh 12/1 reply on planner POs
- Buyer files are editable Excel in Hugh's import format (format coming from Hugh); approved file goes back to Hugh to import. Hugh owns the import, trains backups later.
- Transfers are keyed only by Hugh or yard managers (all-yard write access). Buyers don't get it. Per-yard transfer person still open for Max.
- Corbond Hi-Lift codes: JMCB-HLW-A / JMCB-HLW-B (kits key JMCB-HLW; carry Yeti + Yeti XL sales onto them). Both Stocked = No on 12/1.
- KRAFT IS CLOSED (Max 12/1): Eagle's K1263/K4924 stay at Eagle to sell down. Eagle and Glenwood kraft 0/0 not stocked, no reorder, no transfer (Eagle's 180 K1263 does NOT go to GJ). Never ask Max, Kaleo or Aaliyah about kraft again, in grilling questions, run summaries or drafts.
- Steel bunk sizes ALWAYS come from ClarkDietrich counts, at every yard (Max 12/1). GJ still lists Cemco as supplier in BisTrack, so its planner rows carry Cemco bunks (362S125-18-12 300, 600T125-54-10 84). Clark: 362S125-18-12 = 360, 600T125-54-10 = 192. gen.py and check.py now use the Clark bunk.
- Lupita 12/1 Glenwood min/max (P112 on 3/6, P612 5/10, P212 3/6, PL400 12/48, CS1005 off, HWD10345 2/4, FS1185 2/8, NS114 12/24, LCI329 12/24) in buyers.json minmax; sent to Hugh with the steel-to-ClarkDietrich supplier switch (Max 12/1).
- Tape rolls per box (Lupita 12/1) loaded into buyers.json box. Open: PG29112 20 vs 24 in description, 2G 24 vs 18 for other 2" masking (Lupita); PET4855REDST, TDT (Fortune, Eagle only). Hugh loads the 18 confirmed counts.
- PG29112 = 20 rolls per box (Max 12/1); the '24/rolls per box' in the BisTrack description is wrong.

## Hugh 12/1 (PO import format + transfer keyers)
- PO import file = Hugh's 'Purchase Order Generator Import' (.xls): Product Code, Bar Code, Quantity, Branch Code, Supplier Code. Code + qty required; supplier defaults; add Supplier Code only for a non-default supplier; fill Branch Code. Template saved in ref/.
- Transfer keyers: Billy, Dave, Jordan, Max, Jack, Aaliyah, Cody, Hugh, Kaleo, Sonja. Chris can't key transfers. Who keys GJ transfers is still Max's call (Billy is on the list).
- The product-level Stocked field in product search is not the branch stocked flag. Don't claim an item is unstocked from it (12/1 Corbond mistake).
- Max 12/1: the bunk rule is for 20ga material (18, 30 and 33 mil). Structural steel (43 mil/18ga and heavier: -43, -54, -68, -97) orders in plain multiples of 10, no full/half bunk. Enforced in gen.py and check.py.
- Max 12/1 steel order units: multiples of 10 for all SLT (slotted track), all CT and JR, and all structural (43 mil and heavier). Full/half bunks for 20ga 18 mil studs/track plus 150A150-30-10 and 078F125-30-12. Enforced in gen.py and check.py.
- 2G = 24 rolls per box (Lupita 12/1: vendor has changed counts over the years; 24 is current). Tape counts done except PET4855REDST and TDT (Fortune).

## ONE LOAD (Max 12/1, after I asked Hugh for piecemeal loads all day)
- Never ask Hugh to load anything piecemeal. All BisTrack changes go into the one all-yards file for 12/4, built by Claude after everything is in, on SharePoint; Hugh loads once when Max says it's final. Emails to Hugh say "this goes in the 12/4 file". Contents list in buyers.json _12_4_file_contents.
- Max 12/1: the 12/4 load is the v15 all-yards file (SharePoint outputs/minmax/2026-11-23, Product-Import_ProductBranch_All-Yards_2026-11-23_v15.xlsx), built from our own planner rules + buyer reviews. Do NOT recompute or change its numbers. Only ADD decisions made after v15 (12/1: Glenwood CDSC 500/700, RSIC1 0/0; Lupita's Glenwood lines). v15 already has the old steel codes and kraft at 0/0.
- Before asking Max anything, search buyers.json and RULES.md for it. Eagle 58F10 was decided 11/30 (0/0, Juliana) and I asked again on 12/1.
- 12/1 review drafts for the 12/4 load: Lupita 74, Kaleo 31, colorists 24 (cc Hugh, Billy, Josh), Fortune 4 + 2 tape counts, Chris 69 (addressed to Max at his request). Due Wed 12/2.
- 12/1 Chris GJ review: Max answered it (59 Y, 6 non-stocked 0/0: EZ20/45/5/90, PF7161, PFZD7161; keep BisTrack: MC150-5, MTD8121, MTUT, SAS90-28F). 250T 20/ctn, 500T 10/ctn, MT2 and MT2W 24/ctn order by the carton. In v16.
- GJ 250T = 15/40, order by the carton of 20 (Max 12/1).
- CARTON MAX RULE (Max 12/1): items bought by case/box/carton/bundle: max >= min + one full pack, rounded up to whole packs (250T 15/40). Every yard. Not pallets, not steel. 36 maxes raised on 12/1 (ref/carton_rule_changes.json), going in the 12/4 file.
- Carton rule follow-up (Max 12/1): slow spokes (one pack > ~6 months of their own sales) don't carry the case; the case counts toward the company total at the hub, spokes refill by transfer, extra goes back to the hub when there's time. 11 spoke maxes reverted; GJ DVTDM9 14/40 as hub; P112 (Glenwood) and CS1005 (Montrose) are sole stockers and keep the case.
- 12/1 15:25 Lupita returned her full Glenwood review (NEW.xlsx). All her waiting lines are answered; in buyers.json and v16. Her 74-line review draft is no longer needed. Open: FS1185/FS200/P612 differ between her emails and the file (emails used).
- SAVE RULE (Max 12/1, 'stop losing work'): after every batch of changes, upload gen.py, check.py, buyers.json, RULES.md and any new ref files to SharePoint generators/order-sheets/<date>-session (folder 2026-12-01-session, itemId 01E2LDQALBNUIYVWUVABD2MYI6DI6F7F6N). Next session starts by loading from the newest session folder.
- Max 12/1: when a buyer's email and returned review file disagree, the email wins (FS1185 2/8, FS200 2/4, P612 5/10).
- Max 12/1: Max doesn't key transfers. Before telling Max anything is open, check BisTrack (837 open transfers, 846/820 POs) and his Sent/Inbox first. Max's POs go to vendors by EDI; a PO in 846 with his name means it's placed.
- 12/1 check: PO 8374 (Glenwood, Clark: 078F125-18-12 230, 078F125-30-12 230, 162T125-18-10 210, 400JR-33-12 10, 600T125-54-10 96) and PO 8380 (GJ, Clark: 362S125-18-12 360, 600T125-54-10 50) placed by Max. FB43 not ordered.
- TRN 14350 (Misty) put 362S125-18-14 240 and 600S125-18-10 40 to GJ instead of Glenwood; drafted Misty to move them. CDSC 400 Eagle->GW drafted to Aaliyah; 600FS-54-10 20 GW->GJ drafted to Cody. 60 x 362S125-18-12 GW->MO not keyed yet (Misty asked to key it). Transfer owners: Eagle = Aaliyah, Glenwood = Cody, Montrose = Misty.
- Hugh 12/1 15:54: ALREADY LOADED in BisTrack: all old steel codes with a ReplacementId off (380 yard rows + RVT; sweep left only DVTS1, 1PP, Snips on purpose); RSIC1 already not stocked at GW. LOADING before Wed 12/2: GW CDSC 500/700, ClarkDietrich at yard level on the 39 rows (incl. Eagle BC), Lupita's 9 GW lines (P112/P612 set to Purchase + Transfer). v16 must not repeat these.
- Cemco bunks: BisTrack already had ClarkDietrich on all steel codes. The planner's supplier field ('s' in calc_out) came from GJ's last receipts / Cemco cross-reference, not BisTrack's supplier. Fixed on our side with CLARK_LIFT (12/1). Never trust the planner 's' field as the BisTrack supplier.
- Open from Hugh: Eagle 3581020S (20) and 35820T (6) allocated on old codes -> open orders need switching to new codes. 21025HS (GW, GJ) / 21025HT (GW): replacements 200HS-15-10 / 200CR-15-10 not stocked there; planner shows 21025HT GW 35/yr + 200CR-15-10 GW 24/yr; GJ already stocks 200CR-15-10 40/60; no 21025HS sales at GW/GJ in 12 mo (Eagle 265).
- Old-code mapping: look up ReplacementId in BisTrack (search_products), never guess from similar codes. 3581020S -> 362S125-18-10, 35820T -> 362T125-18-10 (12/1; I first guessed wrong in the Juliana draft and fixed it).
- Max 12/1: all CR and HS moved to 12'. 10' (200CR-15-10, 200HS-15-10, old 21025HS/21025HT) sell down: 0/0 not stocked, never reorder or transfer in. v15 has GJ 200CR-15-10 at 40/60, so v16 sets it to 0/0 No.
- Max 12/1: CC the receiving yard's buyer on every stock-transfer email. If that buyer is Max (Glenwood/GJ steel), cc the receiving yard's buyer-owner (Glenwood Cody, GJ Chris, Eagle Aaliyah, Montrose Jordan, Durango Dave).

## 12/1 evening (Max: 'anticipate the needs of people you ask')
- Every request to a person includes what they need to act fast: SO/PO/TRN numbers, line numbers, customer + job, dates, quantities, status (picked/delivered), who else touches it (sales rep). Look these up (847/846/837) before drafting. Think about what they'll have to look up and give it to them.
- Before suggesting any transfer, search Max's mail for that item + yard: Eagle's CDSC is a cash customer's job stock (Juliana 11/19), and I drafted a 400 pull from it anyway. Also check prior transfer requests (the 11/19 'Friday Transfer Bonanza' already asked for 600FS-54-10 x20 GW->GJ and 362S125-18-12 x110 GW->Eagle after PO 8268).
- One transfer request per destination yard. Never mix destinations in one list (12/1: Misty put my Glenwood lines on her open GJ transfer 14350). Subject line names from -> to.
- CR/HS 12': 10' history counts as 12'. GJ 200CR-15-12 40/60, Glenwood 200CR-15-12 10/20 (pending Max OK).
- 12/1 redraft: Glenwood 362S125-18-14 live = 565 on hand, 360 allocated (Superior), 205 available; TRN 14290's 140 to Eagle was already issued (out of stock). My earlier 'Glenwood 65 net' double-counted it. Use live stock_level 'Available' for allocations; don't subtract issued transfers again. So 14350 line 3 (240 x 362S125-18-14) stays at Montrose; line 4 (40 x 600S125-18-10) goes Montrose -> Glenwood (GW 140 vs min 150; GJ 90 at max 90).
- Glenwood CDSC: Cody orders 400 from ClarkDietrich (Max 12/1). Eagle CDSC request to Aaliyah is void.
- Transfer routing question (12/2): proposed rule = key transfers straight A->C with the route in notes; split A->B->C only when material is unloaded and staged at B (likely GJ hub). Planner suggests transfers, grouped by truck run, one per from/to pair; yards approve. Asked Aaliyah, Jordan, Billy, Dave, Pablo, Hugh (cc Jack) for input by Mon 12/7. NOT a rule until Max decides.
- 12/2: v15's 'Waiting on review' tab was stale. Kaleo answered all 31 insulation lines 11/25; Fortune answered the 4 case items 11/18 (min 12). I re-asked both and the morning reminders repeated it (incl. JMSAFB316, which Kaleo called obsolete). Before asking anyone anything, check buyers.json minmax/skip/notes and their mail for an existing answer. v16 = v15 + every buyers.json decision.
- Josh is sending Max the GJ stucco list 12/2 (walked through it with Max that morning); deleted the colorist/Josh reminder draft. Use Josh's list for GJ stucco in v16.
- Eagle 3M77/3M90/SNS129W/TT847 = 12/24 (Fortune 11/18 min 12 + carton rule). Overrides the 12/1 hub revert for Eagle 3M77.
- 12/2 Josh returned GJ stucco review (24 lines): 23 decided in buyers.json (DVTSP 135/378 = 5-14 pallets of 27; L175 250/500 per Chris; CBE38 60/180; ULP302 2/5; DVTSB1/DVTSB112/DVTEA110/VVEJ3410 0/0; EPS1224 800/2400; rest at planner). SWIRE20 pending rolls-per-truck. Josh's '?' answers were walked through with Max = yes.
- ACES is a primary GJ customer; their jobs ship from GJ (Max 12/2). Don't infer a customer's yard from old job-stock notes; check with Max or the SO branch.
- GJ National Gypsum needs (since GJ switched EXP to Dens, 58SB12 is about the only National item at GJ) ride on a Glenwood National stock truck and transfer GW->GJ; Cody orders it (Max 12/2). Montrose 58SB12 83 on hand is overstock from the 78-sheet National order, not job stock (Jordan 11/23).
- Glenwood: EXP sheathing and EXP tile backer (58EXPS8, 12EXPS8, 58EXPTB8, 12EXPTB8) are 0/0 non-stocked (Max 12/2, 58EXPTB8 since 11/4). I proposed a GJ->GW 58EXPTB8 transfer on 12/2 without checking skip['Glenwood Springs']; check.py's skip check must run on every transfer idea, including ones in chat.
- Kaleo 12/2 closed his review: JMSF424 is replaced by RXSAF424 (Rockwool; not in BisTrack yet, Hugh to create). GJ 0/0 not stocked: K259, SANCTUARY, JMSF424. Durango K259 16/32 (1-2 stacks of 16; ~50 bags/yr), replacing 8/16. Planner bug: Durango K259 June 2026 shows 1,440 in one month, which drove the 187/255. Single-month spikes over ~10x a yard's normal month must be capped or flagged before they set a min/max.
- SPIKE FILTER (Max 12/2): every weekly run does `python3 despike.py planner.html planner_despiked.html spikes.json` FIRST, then `node calc.js planner_despiked.html stockdocs calc_out.json`. A spike is a month > 10x the row's median non-zero month AND > 3x the next-largest month (and at least 20 more). It's capped at the next-largest month, and dw/sd come down with it. Steel is never capped (it must never run out); steel spikes are only flagged. List the capped and flagged rows in Max's weekly email so buyers can say if a spike was real repeat demand. Buyer min/max overrides in buyers.json still win. 12/2 test: 75 capped, 11 steel flagged (Durango K259 1,440 -> 30, Montrose 58SB12 850 ACES job -> 116, Glenwood EPS224 1,052 -> 204).
- Transfer routing input (12/2): Cody = key direct A->C when it rides through, re-transfer only layovers; Chris (to Max only) = key to the yard the truck physically goes to, that yard re-transfers. Both agree material that comes off the truck at B is keyed A->B then B->C. Waiting on Aaliyah, Jordan, Dave, Hugh (12/7). No rule yet.
- The project folder (Intelligent-Replenishment-Tool-project) is in Max's OneDrive, not a shared site. Hugh had no access (12/2); Max is sharing it with Hugh (edit). Anyone else who needs files there needs a share first.
- Hugh 12/2 asked to stock 10' replacements for 21025HS/HT at GW/GJ. Answer (Max 12/2): no, 10' to 12'. Hugh to repoint 21025HS -> 200HS-15-12 and 21025HT -> 200CR-15-12 with the 12/4 load; 200CR-15-10/200HS-15-10 -> 12' once sold down. 200HS-15-12 already stocked at GW and GJ.
- Jack 12/2 (to managers): planner runs side by side with yard ordering from January; by end of March it preps stock orders and transfers at most yards. December is clean-up month. Hugh's Nov 1-22 audit: 53% of transfers not on a Journey, 31% missing the signed ticket or GoCanvas report. Two numbers tracked per yard weekly (Hugh publishes): % of transfers on a Journey, % with signed ticket + GoCanvas attached. From now on every transfer request I draft says: send it on a Journey, with the signed ticket and GoCanvas report attached.
- 12/2: Misty keyed Montrose->GJ 31 58SB12 for ACES as TRN 14420 (count as on order at GJ).
- Kaleo 12/2 to Hugh: Rockwool safing code is RXSAF424 (not RXSAF424): 4"x24", 4#, 32 SF/bag, 12 bags/pallet, $2,040.10/MSF. JMSF424 (40 SF/pack) history x1.25 converts to bags. Which yards stock it is still unanswered.
- 12/3 Max: Eagle 200CR-15-12 Stocked=Yes 0/0 until the 10' runs low. Eagle steel planned on ClarkDietrich for now (BisTrack yard default is Cemco per Hugh).
- 12/3 v16 built and saved (1,060 lines, 225 changes vs v15; CR/HS rows match Hugh's 12/2 load). Draft to Hugh redone.
- WHY THINGS KEEP BREAKING (12/3, Max asked): the scheduled morning run and the live chat each work from their own copy and don't see each other's work; drafts named a file (v16) that didn't exist and asked Misty something she'd already answered. RULES: (1) Before saving ANY draft, check that every file, transfer, PO or number it names exists right now (folder listing, BisTrack, newest reply in that thread). (2) Every session starts by pulling buyers.json and RULES.md from the SharePoint session folder and saves back after each change; SharePoint is the one copy. (3) The scheduled run never tells anyone a file is ready unless it's in the folder; it lists what it couldn't confirm instead.
- PLAN (Max 12/3): Fri 12/4 after the load, build ONE current rulebook (each rule once, latest version, by topic) + a list of retired rules and what replaces each. Retired rules move to a dated archive file, never deleted. Same pass merges Max's memory preferences (remove lines only with his OK). Send both to Max for approval by Mon 12/7 morning; the 12/7 run uses the clean rulebook. Later it becomes the Outwest Ops 'Start Here' file.
- 12/3: Hugh built RXSAF424 (not -32) and pointed JMSF424 to it; JMSF424 0/0 at all yards in the 12/4 file. Draft reply: Montrose 2/3 bags (32 vs 40 SF), Glenwood not stocked (sales were one Jun-Aug job), GJ not stocked; flagged ~4% margin (sell $2,120 vs cost $2,040.10/MSF).
- CORRECTION 12/3: the scheduled runs (weekly order sheets, milestone pings) read RULES.md, buyers.json, gen.py and calc.js from the Replenishment Planner artifact (ordersheets/ paths), NOT from SharePoint. The artifact copy was 10 days stale on 12/3 (old steel logic, kraft and Rockwool decisions missing) and was synced that day. SAVE RULE from now on: after every change, publish ordersheets/{RULES.md,buyers.json,gen.py,calc.js,check.py,despike.py} to the artifact (republish the current page file unchanged) AND upload to the SharePoint session folder. The artifact is the copy runs use; SharePoint is the backup.
- Rulebook contradiction check: scheduled task every other month (2nd of Feb/Apr/Jun/Aug/Oct/Dec, 11:31 MT; Max 12/3). It reports and drafts an approval list only; it never changes rules itself.
- Transfer routing input 12/3, Aaliyah (Eagle): staging rare (Denver runs, sits ~1 week); prefers A->B->C for the paper trail; suggests testing BisTrack's 'via branch' field on A->C transfers. Tally so far: Cody direct A->C; Chris and Aaliyah A->B->C. Waiting on Jordan, Dave, Hugh (12/7). Ask Hugh whether the transfer 'via branch' field can carry the stop.
- 12/4: v17 built and saved (outputs/minmax/2026-11-23): v16 + JMSF424 0/0 at GW and Montrose + RXSAF424 Montrose 2/3, GW/GJ not stocked. Hugh draft updated to v17. v16 superseded (kept, not deleted).
- Max 12/4 (email to all yards): all CT, JR, HS and CR are 12' going forward; sell down 10', restock 12'. 10' sales count toward the 12' code (buyers.json history_from, every yard). Hugh asked to point the 10' codes at the 12' codes in BisTrack now: 200CR-15-10->200CR-15-12, 200HS-15-10->200HS-15-12, 600JR-33-10 and 61020JR->600JR-33-12, 600CT-33-10 and 61020CH->600CT-33-12 (21025HS/HT already done 12/2). Montrose sells the 6" J-runner (~136/yr on the 10' and old codes) and has 31 600JR-33-10 + 14 600CT-33-10 to sell down; set Montrose 12' min/max when the 10' runs low.
- Planner side of 10'->12': added the pairs to the artifact's refresh/pairs.txt (12/4) so Monday's rebuild merges 10' sales into the 12' code at every yard. buyers.json history_from is only a record; pairs.txt is what the rebuild actually uses.

## 12' framing standard (12/4, Max)
- All 2", 2-1/2", 4" and 6" CT, JR (J-runner), HS (H-stud) and CR (C-runner) are 12' only. Sell down the 10'; restock 12'. Studs, track and slotted track stay 10' (not part of this standard).
- Every 10' code points to its 12' code (Hugh sets the replacement in BisTrack; planner merges via refresh/pairs.txt). 2-1/2" and 4" exist only in 12'; old locals 2121220CH/2121220JR/41220CH/41220JR already point there.
- Old generic codes added 12/4: "600CT-33-10 old" (id 3931) -> 600CT-33-12; "600JR-33-" (id 3954) -> 600JR-33-12.
- Max 12/4: Montrose 6" 12' JR/CT min/max = same as the 10' = 0/0, not stocked, order on demand (Misty + Jordan 11/25). 600CT-33-12 was already 0/0 in v17; 600JR-33-12 at Montrose added for Hugh as a one-line follow-up to v17.
- Max 12/5 (Misty's 12/4 idea): one ClarkDietrich bunk of 150A150-30-10 (Montrose PO 8403, 500) is split: Montrose sends GJ 250 the day it's received; GJ's own 250 line comes off PO 8406 (Max pulls it with Clark). Count the 250 as an agreed transfer into GJ until keyed. Backup if GJ runs low first: Glenwood (1,651 on hand 12/5, min 1,240).
- 12/5 600FS-54-10 GJ: Chris sold 71 more; covered by transfer, no PO: GW 30 (TRN 14485) + Eagle 40 (TRN 14495) + Eagle 90 more (asked, by Mon 12/7). 400FS-54-10 isn't a BisTrack code: special order on a zz code, Chris owns.
- Misty keys Montrose transfers herself (TRN 14420, 14500), even though she isn't on Hugh's 12/1 keyer list (cleanup conflict 4).
