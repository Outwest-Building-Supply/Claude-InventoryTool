"""One test per 12/7 error (Session 6), plus the Stocked Y 0/0 test.

Source of the 13 errors: OBS-Planner-Rebuild_Decision-Record.md ("The 13
errors"; decision 3 for test 14). Each test uses real items and numbers from
the decision record, original/RULES.md, original/buyers.json or rules/*.csv,
and cites where each number comes from.

These tests call planner/checks.py. The checks are Session 7 work, so most
tests fail now with NotImplementedError. That is expected: the failing list is
the to-do list. Do not skip or weaken a test to make it pass.

Run: python3 -m unittest discover -s tests -v
Report: python3 scripts/test_report.py [--write]
"""
import csv
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from planner import checks  # noqa: E402
from planner.checks import BLOCK, FLAG, PullIncompleteError  # noqa: E402

RULES_DIR = os.path.join(ROOT, 'rules')


def needs_decision(decision):
    """Mark a test whose full answer waits on a named decision (Max/Hugh).
    The test still runs and still fails until the check exists: never a skip.
    scripts/test_report.py lists these in docs/test-status.md."""
    def mark(fn):
        fn.needs_decision = decision
        return fn
    return mark


def rows(table, **match):
    """Rows of rules/<table>.csv whose columns equal every keyword given."""
    with open(os.path.join(RULES_DIR, table + '.csv'), newline='') as f:
        return [r for r in csv.DictReader(f)
                if all(r.get(k) == v for k, v in match.items())]


def one_row(test, table, rule_id):
    found = rows(table, rule_id=rule_id)
    test.assertEqual(len(found), 1, f'{table} {rule_id} missing')
    return found[0]


class TestPastErrors(unittest.TestCase):

    def test_error_01_vendor_truck_minimum(self):
        """Error 1: vendor truck minimums ignored.
        Session 7 check: check_vendor_minimum (RULES.md 3.7 practical check,
        3.15b binding limit; 14 USG order parameters).
        Real numbers: 12/7 hub sheet had USG tile lines of 49 ctn vs the
        80-ctn tile truck and grid lines of about 180 lb vs 10,000 lb
        (RULES.md 17, 12/7 'not following the USG order parameters').
        3270 vinyl rock never counts toward the tile truck (14 USG vinyl rock).
        """
        tile_min = one_row(self, 'vendor_minimums', 'VM0001')   # USG tile 80 ctn
        grid_min = one_row(self, 'vendor_minimums', 'VM0002')   # USG grid 10,000 lb
        self.assertEqual((tile_min['status'], tile_min['minimum']), ('active', '80'))
        self.assertEqual((grid_min['status'], grid_min['minimum']), ('active', '10000'))
        self.assertIn('3270', tile_min['what_doesnt_count'])
        weights = rows('item_weights', status='active')          # DGLW424 60 lb/ctn (WT0003)

        order_lines = [
            # Tile truck: 49 ctn counted (RULES.md 17 12/7). 2310 is the USG tile
            # fast mover used to balance this truck (RULES.md 16.10).
            {'vendor_rule': 'VM0001', 'item': '2310', 'yard': 'Grand Junction', 'qty': 49, 'unit': 'ctn'},
            # One pallet of 46 of 3270 (pack_sizes PK0051): must NOT count. With it,
            # the truck would wrongly reach 95 >= 80.
            {'vendor_rule': 'VM0001', 'item': '3270', 'yard': 'Grand Junction', 'qty': 46, 'unit': 'ctn'},
            # Grid truck: 3 ctn DGLW424 x 60 lb = 180 lb (RULES.md 17 12/7: about 180 lb).
            {'vendor_rule': 'VM0002', 'item': 'DGLW424', 'yard': 'Grand Junction', 'qty': 3, 'unit': 'ctn'},
        ]
        result = checks.check_vendor_minimum(order_lines, rows('vendor_minimums'), weights)
        self.assertTrue(result.blocked)
        self.assertEqual(result.values['totals']['VM0001'], 49)
        self.assertEqual(result.values['totals']['VM0002'], 180)
        self.assertTrue(result.for_item('2310', severity=BLOCK))
        self.assertTrue(result.for_item('DGLW424', severity=BLOCK))

    def test_error_02_allocated_stock_not_free(self):
        """Error 2: stock on sales orders counted as free.
        Session 7 check: check_free_stock (RULES.md 3.1 judge on available;
        8.6 allocations).
        Real numbers: 12/7 Glenwood had 35 of 2310 but 15 were allocated to
        SO 493810, so 20 free (RULES.md 17, 12/7 evening; decision record:
        Max confirmed SV 894 shows the 15 cartons of 2310 allocated on
        SO 493810 at Glenwood). GJ 38 free (same entry).
        """
        stock_rows = [
            {'yard': 'Glenwood Springs', 'item': '2310', 'on_hand': 35, 'allocated': 15},
            {'yard': 'Grand Junction', 'item': '2310', 'on_hand': 38, 'allocated': 0},
        ]
        # The 12/7 sheet used 35 at Glenwood and said no USG order was needed.
        sheet_lines = [
            {'yard': 'Glenwood Springs', 'item': '2310', 'stock_used': 35, 'decision': 'no order'},
        ]
        result = checks.check_free_stock(sheet_lines, stock_rows)
        self.assertEqual(result.values['free'][('Glenwood Springs', '2310')], 20)
        self.assertEqual(result.values['free'][('Grand Junction', '2310')], 38)
        self.assertTrue(result.for_item('2310', yard='Glenwood Springs', severity=BLOCK))

    def test_error_03_transfers_not_new_stock(self):
        """Error 3: transfers counted as new stock.
        Session 7 check: check_transfers_not_stock (never_out NO0001 check
        rule: 'Transfers between yards add nothing'; RULES.md 17 12/7 evening).
        Real numbers: network free 2310 on 12/7 = GJ 38 + Glenwood 20 = 58,
        nothing on order anywhere (RULES.md 17 12/7 evening). Transfer T14310,
        40 of 2310 GJ -> Glenwood (buyers.json notes 'Grand Junction|2310').
        """
        never_out = one_row(self, 'never_out', 'NO0001')
        self.assertEqual((never_out['item'], never_out['status']), ('2310', 'active'))
        result = checks.check_transfers_not_stock(
            item='2310',
            yard_free_stock={'Grand Junction': 38, 'Glenwood Springs': 20},
            open_pos=[],
            open_transfers=[{'transfer': '14310', 'item': '2310', 'from': 'Grand Junction',
                             'to': 'Glenwood Springs', 'qty': 40}],
        )
        self.assertEqual(result.values['network_supply'], 58)

    @needs_decision('Error 4 convention: how customer PO lines are identified '
                    '(BisTrack has no PO-to-SO link; reference field or a '
                    'buyer-maintained list). Decision record, open items.')
    def test_error_04_customer_po_not_stock(self):
        """Error 4: customer POs counted as stock (PO 8307).
        Session 7 check: check_customer_po (RULES.md 3.2 open POs; buyers.json
        customer_po_lines; _bistrack_fields_unreliable).
        Real numbers: PO 8307 (Glenwood, Max 11/19) holds 184 of 3270, 12 of
        3210 and 10 of 2110 (RULES.md 14 USG vinyl rock). The 184 of 3270 are
        a CUSTOMER order and never count toward cover (RULES.md 17 12/7
        evening; buyers.json customer_po_lines). The fixture uses the
        buyer-maintained list as it exists today; the convention is open.
        Only 3270 is asserted: the sources do not say 3210/2110 are customer lines.
        """
        open_po_lines = [
            {'po': '8307', 'yard': 'Glenwood Springs', 'item': '3270', 'qty': 184},
            {'po': '8307', 'yard': 'Glenwood Springs', 'item': '3210', 'qty': 12},
            {'po': '8307', 'yard': 'Glenwood Springs', 'item': '2110', 'qty': 10},
        ]
        customer_po_lines = [{'po': '8307', 'yard': 'Glenwood Springs', 'item': '3270', 'qty': 184}]
        result = checks.check_customer_po(open_po_lines, customer_po_lines)
        self.assertEqual(result.values['on_order'][('Glenwood Springs', '3270')], 0)

    def test_error_05_pack_size_pallets_of_46(self):
        """Error 5: pack sizes missing (3260/3270 pallets of 46).
        Session 7 check: check_pack_size (RULES.md 3.7 whole packs/pallets;
        14 USG vinyl rock).
        Real numbers: 3260 and 3270 order in full pallets of 46
        (pack_sizes PK0050, PK0051; Max 12/7, Tom 11/19). 39 of 3260 at GJ
        (the GJ hub default max, minmax_overrides MM0641) is not a whole
        pallet. 184 of 3270 (PO 8307, 4 pallets) is.
        """
        for rule_id, item in (('PK0050', '3260'), ('PK0051', '3270')):
            row = one_row(self, 'pack_sizes', rule_id)
            self.assertEqual((row['item'], row['pallet_qty'], row['status']), (item, '46', 'active'))
        order_lines = [
            {'kind': 'po', 'item': '3260', 'yard': 'Grand Junction', 'qty': 39},
            {'kind': 'po', 'item': '3270', 'yard': 'Glenwood Springs', 'qty': 184},
        ]
        result = checks.check_pack_size(order_lines, rows('pack_sizes', status='active'))
        self.assertTrue(result.for_item('3260', severity=BLOCK))
        self.assertFalse(result.for_item('3270', severity=BLOCK))

    def test_error_06_wrong_items_on_hub_sheet(self):
        """Error 6: wrong items on the hub sheet.
        Session 7 check: check_hub_items (RULES.md 7.1 hub roles; 14
        CertainTeed ACT and grid; 17 12/7 evening LD and PC10).
        Real items: LD and PC10 are NOT hub items (hub_items HB0057, HB0058).
        CertainTeed ACT/grid never go on GJ's hub sheet (HB0048, HB0049);
        BET197 and EZCS4-12-12 are CT items (RULES.md 17 12/8 CertainTeed).
        DGLW424 is a GJ hub USG grid item (HB0002) and must pass.
        """
        for rule_id in ('HB0002', 'HB0048', 'HB0049', 'HB0057', 'HB0058'):
            self.assertEqual(one_row(self, 'hub_items', rule_id)['status'], 'active')
        hub_sheet = [{'hub_yard': 'Grand Junction', 'item': i}
                     for i in ('LD', 'PC10', 'BET197', 'EZCS4-12-12', 'DGLW424')]
        result = checks.check_hub_items(hub_sheet, rows('hub_items', status='active'))
        for item in ('LD', 'PC10', 'BET197', 'EZCS4-12-12'):
            self.assertTrue(result.for_item(item, severity=BLOCK), item)
        self.assertFalse(result.for_item('DGLW424', severity=BLOCK))

    def test_error_07_wrong_email_recipients(self):
        """Error 7: wrong email recipients.
        Session 7 check: check_email_recipients (RULES.md 3.13, 6.13).
        Real rules: the 'Hub ACT, grid and transfer sheet' goes To Hugh
        (email_routing ER0072). Kaleo is insulation only, never ACT or grid
        (ER0094, RULES.md 6.6). Josh is never on ACT/grid (RULES.md 6.7a).
        Never cc Max (RULES.md 6.13). The 'Hub insulation order' To Kaleo +
        Hugh is correct (ER0071) and must pass.
        """
        for rule_id in ('ER0071', 'ER0072', 'ER0094'):
            self.assertEqual(one_row(self, 'email_routing', rule_id)['status'], 'active')
        routing = rows('email_routing', status='active')
        people = rows('people', status='active')
        bad = {'message_type': 'hub_act_grid_transfer_sheet', 'yard': 'Grand Junction',
               'to': ['Hugh', 'Kaleo'], 'cc': ['Max', 'Josh']}
        result = checks.check_email_recipients(bad, routing, people)
        blocked = {f.detail.get('person') for f in result.findings if f.severity == BLOCK}
        self.assertEqual(blocked, {'Kaleo', 'Max', 'Josh'})
        good = {'message_type': 'hub_insulation_order', 'yard': 'Grand Junction',
                'to': ['Kaleo', 'Hugh'], 'cc': []}
        self.assertFalse(checks.check_email_recipients(good, routing, people).blocked)

    def test_error_08_nonsensical_transfer(self):
        """Error 8: transfers that made no sense.
        Session 7 check: check_transfer_sense (RULES.md 3.8: receiving yard
        sold it in the last 12 months; 10.10 never to a yard that doesn't sell it).
        Real numbers: 600FT125-18-10, 40 on hand at Durango, Glenwood holds 18,
        no yard sold it in 12 months, 'so a transfer won't move it'
        (RULES.md 17 12/7, Durango flex track).
        """
        yard_rows = [
            {'yard': 'Durango', 'item': '600FT125-18-10', 'on_hand': 40, 'sold_12m': 0},
            {'yard': 'Glenwood Springs', 'item': '600FT125-18-10', 'on_hand': 18, 'sold_12m': 0},
        ]
        transfers = [{'item': '600FT125-18-10', 'from': 'Durango', 'to': 'Glenwood Springs', 'qty': 40}]
        result = checks.check_transfer_sense(transfers, yard_rows)
        self.assertTrue(result.for_item('600FT125-18-10', yard='Glenwood Springs', severity=BLOCK))

    def test_error_09_old_notes_not_current(self):
        """Error 9: old notes shown as current.
        Session 7 check: check_note_currency (RULES.md 3.14 no unverified
        facts; questions-for-max Q22: buyers.json notes are not rules).
        Real note: buyers.json notes 'Grand Junction|EZCS4-12-12' (check 11/5):
        'transfer from Montrose instead of a new order?' contradicts the 12/7
        rule that GJ is 0/0 on all CertainTeed (hub_items HB0048, RULES.md 14).
        Second note: 'Grand Junction|2310' (Max 11/30) about PO 8155 is a dated
        status note, not a current fact on the 12/7 sheet.
        """
        rule = one_row(self, 'hub_items', 'HB0048')
        self.assertEqual((rule['source_date'], rule['status']), ('2026-12-07', 'active'))
        sheet_notes = [
            {'yard': 'Grand Junction', 'item': 'EZCS4-12-12', 'note_date': '2026-11-05',
             'source': 'buyers.json notes', 'shown_as': 'current',
             'text': 'transfer from Montrose instead of a new order?'},
            {'yard': 'Grand Junction', 'item': '2310', 'note_date': '2026-11-30',
             'source': 'buyers.json notes', 'shown_as': 'current',
             'text': 'PO 8155 (100 ctn) landed at GJ 11/30, not yet received.'},
        ]
        result = checks.check_note_currency(sheet_notes, rows('hub_items', status='active'), '2026-12-07')
        self.assertTrue(result.for_item('EZCS4-12-12', yard='Grand Junction'))
        self.assertTrue(result.for_item('2310', yard='Grand Junction'))

    def test_error_10_same_input_same_output(self):
        """Error 10: changing answers (three different answers on 2310 in one
        evening, decision record 'The problem').
        Session 7 check: check_deterministic (decision 2: math in code).
        Real numbers for the input: 2310 on 12/7, Glenwood 35 on hand with 15
        allocated, GJ 38 on hand, nothing on order (RULES.md 17 12/7 evening);
        never-out item (never_out NO0001).
        """
        plan_inputs = {
            'item': '2310',
            'stock': [
                {'yard': 'Glenwood Springs', 'on_hand': 35, 'allocated': 15, 'on_order': 0},
                {'yard': 'Grand Junction', 'on_hand': 38, 'allocated': 0, 'on_order': 0},
            ],
            'open_pos': [],
            'open_transfers': [],
        }
        result = checks.check_deterministic(plan_inputs, runs=3)
        outputs = result.values['outputs']
        self.assertEqual(len(outputs), 3)
        self.assertTrue(outputs[0])
        self.assertTrue(all(o == outputs[0] for o in outputs))
        self.assertFalse(result.blocked)

    @needs_decision('Q13 (GJ 2310 min/max: 60/95 or 80/160) and Q19 (GJ hub '
                    'defaults waiting on Billy and Kaleo) in docs/questions-for-max.md')
    def test_error_11_gj_hub_minmax_finished(self):
        """Error 11: agreed GJ hub min/max work left unfinished.
        Session 7 check: check_gj_hub_minmax (buyers.json gj_hub_defaults,
        Max 12/7; RULES.md 17 12/8 decision 6).
        Real numbers: GJ 3260 agreed default 20/39 (minmax_overrides MM0641,
        active). GJ 2310 is open (Q13: MM0640 60/95 vs MM0678 80/160); the
        12/7 sheet showed the planner's unapproved 42/61 (RULES.md 17 12/7
        night). GJ W1 7400/14800 waits on Billy (MM0662, Q19); GJ was
        5071/7802 (same row).
        The test passes no answer to Q13 or Q19: those items must be flagged.
        """
        self.assertEqual(one_row(self, 'minmax_overrides', 'MM0641')['status'], 'active')
        for rule_id, q in (('MM0640', 'Q13'), ('MM0678', 'Q13'), ('MM0662', 'Q19')):
            row = one_row(self, 'minmax_overrides', rule_id)
            self.assertEqual((row['status'], row['conflict_id']), ('open_question', q))
        sheet_minmax = {
            ('Grand Junction', '2310'): (42, 61),
            ('Grand Junction', 'W1'): (5071, 7802),
            # 3260 missing: the agreed 12/7 default never made it onto the sheet.
        }
        result = checks.check_gj_hub_minmax(sheet_minmax, rows('minmax_overrides'))
        self.assertTrue(result.for_item('3260', yard='Grand Junction', severity=BLOCK))
        q13 = result.for_item('2310', yard='Grand Junction', severity=FLAG)
        self.assertTrue(q13)
        self.assertEqual(q13[0].detail.get('conflict_id'), 'Q13')
        w1 = result.for_item('W1', yard='Grand Junction', severity=FLAG)
        self.assertTrue(w1)
        self.assertEqual(w1[0].detail.get('conflict_id'), 'Q19')
        # Never pick an answer: no open-question numbers are applied.
        applied = result.values.get('applied', {})
        self.assertNotIn(('Grand Junction', '2310'), applied)
        self.assertNotIn(('Grand Junction', 'W1'), applied)

    def test_error_12_load_checked_line_by_line(self):
        """Error 12: Hugh's load never checked line by line.
        Session 7 check: check_load_line_by_line (RULES.md 13.2 import file
        = Hugh's 5 columns; reviewed lines and Max decisions only).
        Real numbers (RULES.md 17 12/7 night): Hugh's load DID take for GJ
        grid (GJ DGLW424 8784/11328, minmax_overrides MM0395, active). 2310
        was never approved: BisTrack kept 29/42 while the sheet showed the
        planner's unapproved 42/61. GJ BranchCode 19 (yards YD0005).
        """
        self.assertEqual(one_row(self, 'minmax_overrides', 'MM0395')['status'], 'active')
        self.assertEqual(one_row(self, 'yards', 'YD0005')['yard_code'], '19')
        load_rows = [
            {'BranchCode': '19', 'ProductCode': 'DGLW424', 'StockLevelMin': 8784, 'StockLevelMax': 11328, 'Stocked': 'Yes'},
            {'BranchCode': '19', 'ProductCode': '2310', 'StockLevelMin': 42, 'StockLevelMax': 61, 'Stocked': 'Yes'},
        ]
        bistrack_rows = [   # SV 893 after the load
            {'yard': 'Grand Junction', 'item': 'DGLW424', 'stocked': 'Y', 'min': 8784, 'max': 11328},
            {'yard': 'Grand Junction', 'item': '2310', 'stocked': 'Y', 'min': 29, 'max': 42},
        ]
        result = checks.check_load_line_by_line(load_rows, rows('minmax_overrides'), bistrack_rows)
        self.assertTrue(result.for_item('2310', yard='Grand Junction', severity=BLOCK))
        self.assertFalse(result.for_item('DGLW424', yard='Grand Junction'))
        self.assertEqual(result.values['lines_checked'], 2)

    def test_error_13_cut_off_pull_raises(self):
        """Error 13: cut-off data almost zeroed W1 and LSF25.
        Session 7 check: check_pull_complete (decision record, Hugh's findings:
        hard error on an oversized pull; RULES.md 3.10 say which check can't be done).
        Real numbers: W1 ~88,600 sold in 12 months, LSF25 ~9,600 (decision
        record, Hugh's findings; minmax_overrides MM0662 '88,642 in 12 mo',
        MM0661 '9,606 in 12 mo'). Pulls over ~80,000 characters were cut
        mid-row with a short note at the end. The note text below is a
        placeholder until Session 2 sees Hugh's connector output.
        """
        header = 'ProductCode,Branch,QtySold12M\n'
        complete = header + 'W1,,88642\nLSF25,,9606\n'
        cut = header + 'W1,,88642\nLSF2'          # cut mid-row
        truncated = {'view': 894, 'reported_rows': 2, 'text': cut + '\n[output truncated]'}
        with self.assertRaises(PullIncompleteError):
            checks.check_pull_complete(truncated)
        oversized = {'view': 894, 'reported_rows': 2, 'text': complete + ' ' * 80001}
        with self.assertRaises(PullIncompleteError):
            checks.check_pull_complete(oversized)
        parsed = checks.check_pull_complete({'view': 894, 'reported_rows': 2, 'text': complete})
        sold = {r['ProductCode']: int(r['QtySold12M']) for r in parsed}
        self.assertEqual(sold, {'W1': 88642, 'LSF25': 9606})

    def test_error_14_stocked_y_zero_minmax_flagged(self):
        """Error 14 (decision record decision 3): any item Stocked Y with 0/0
        min/max at a yard is flagged, e.g. 2310 at Montrose.
        Session 7 check: check_stocked_zero_minmax (RULES.md 4.10, 4.12).
        Real rows: 2310 at Montrose Stocked Y 0/0 (decision record decision 3).
        2310 at Eagle 2/3 Yes (original/v15_sp_import.tsv, BranchCode 13 =
        Eagle, yards YD0002) must not be flagged. GRP13 at Durango: all off,
        0/0 (RULES.md 17 12/8) must not be flagged.
        """
        setup_rows = [   # SV 893 shape: Stocked, min, max per item per yard
            {'yard': 'Montrose', 'item': '2310', 'stocked': 'Y', 'min': 0, 'max': 0},
            {'yard': 'Eagle', 'item': '2310', 'stocked': 'Y', 'min': 2, 'max': 3},
            {'yard': 'Durango', 'item': 'GRP13', 'stocked': 'N', 'min': 0, 'max': 0},
        ]
        result = checks.check_stocked_zero_minmax(setup_rows)
        self.assertTrue(result.for_item('2310', yard='Montrose'))
        self.assertFalse(result.for_item('2310', yard='Eagle'))
        self.assertFalse(result.for_item('GRP13', yard='Durango'))


if __name__ == '__main__':
    unittest.main()
