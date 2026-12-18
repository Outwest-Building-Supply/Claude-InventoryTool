"""Suggested quantity tests (planner/suggest.py, 2026-12-15).

Real product codes so the rules tables apply (min/max overrides, pack sizes,
skips, storage caps, vendor minimums). Every quantity, PO number and transfer
number is made up. No prices, customers or order details.

Run: python3 -m unittest discover -s tests -v
"""
import copy
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from planner import sheet as S  # noqa: E402
from planner import suggest as SG  # noqa: E402

RULES = S.load_rules()
RUN = '2026-12-15'
GJ, GW, EA = 'Grand Junction', 'Glenwood Springs', 'Eagle'


def data(stock=(), setup=None, open_pos=(), customer=(), transfers=(), sales=None, sos=()):
    """Datasets in planner/sheet.py DATASETS shapes. setup/sales None = not loaded."""
    d = {
        'stock': [{'yard': y, 'item': i, 'on_hand': oh, 'allocated': al} for y, i, oh, al in stock],
        'open_pos': [{'po': po, 'yard': y, 'item': i, 'qty': q} for po, y, i, q in open_pos],
        'customer_po_lines': [{'po': po, 'yard': y, 'item': i, 'qty': q} for po, y, i, q in customer],
        'open_transfers': [{'transfer': t, 'item': i, 'from': f, 'to': to, 'qty': q}
                           for t, i, f, to, q in transfers],
        'open_sos': [{'so': so, 'yard': y, 'item': i, 'qty': q} for so, y, i, q in sos],
    }
    if setup is not None:
        d['setup'] = [{'yard': y, 'item': i, 'stocked': 'Y', 'min': mn, 'max': mx}
                      for y, i, mn, mx in setup]
    if sales is not None:
        d['sales_12m'] = [{'yard': y, 'item': i, 'sold_12m': q} for y, i, q in sales]
    return d


def po(item, yard, d, **kw):
    return SG.suggest({'item': item, 'yard': yard, 'kind': 'po', 'run_date': kw.pop('run_date', RUN),
                       **kw}, d, RULES)


def xfer(item, frm, to, d, **kw):
    return SG.suggest({'item': item, 'yard': to, 'from_yard': frm, 'kind': 'transfer',
                       'run_date': RUN, **kw}, d, RULES)


def has(texts, part):
    return any(part in t for t in texts)


class TestBelowMinToMax(unittest.TestCase):

    def test_below_min_orders_up_to_max(self):
        # GJ 2310 is 80/160 (MM0678); no pack rule for 2310.
        d = data(stock=[(GJ, '2310', 10, 0)], open_pos=[('P-1', GJ, '2310', 20)],
                 transfers=[('X-1', '2310', GW, GJ, 2)])
        s = po('2310', GJ, d, vendor_rule='VM0001')
        self.assertEqual(s.status, 'suggested')
        self.assertEqual(s.qty, 128)                       # 160 - (10 + 20 + 2)
        self.assertEqual(s.figures['position'], 32)
        self.assertIn('MM0678', s.rule_ids)

    def test_above_min_is_zero(self):
        d = data(stock=[(GJ, '2310', 90, 0)])
        s = po('2310', GJ, d)
        self.assertEqual((s.qty, s.status), (0, 'zero'))

    def test_override_zero_zero_suggests_nothing(self):
        # Glenwood CS1005 is 0/0 (MM0295): order on demand.
        s = po('CS1005', GW, data(stock=[(GW, 'CS1005', 0, 0)]))
        self.assertEqual((s.qty, s.status), (0, 'zero'))
        self.assertTrue(has(s.reasons, '0/0'))


class TestFreeStockAndOnOrder(unittest.TestCase):

    def test_allocated_stock_is_not_free(self):
        d_free = data(stock=[(GJ, '2310', 100, 50)])
        s = po('2310', GJ, d_free)
        self.assertEqual(s.figures['free'], 50)
        self.assertEqual(s.qty, 110)                       # 160 - 50
        s_all_free = po('2310', GJ, data(stock=[(GJ, '2310', 100, 0)]))
        self.assertEqual(s_all_free.qty, 0)                # 100 > min 80

    def test_open_pos_count_after_customer_po_exclusion(self):
        d = data(stock=[(GJ, '2310', 10, 0)], open_pos=[('P-7', GJ, '2310', 60)],
                 customer=[('P-7', GJ, '2310', 40)])
        s = po('2310', GJ, d)
        self.assertEqual(s.figures['on_order'], 20)
        self.assertEqual(s.qty, 130)                       # 160 - (10 + 20)
        self.assertTrue(has(s.flags, 'customer_po: PO P-7: 40 excluded'))

    def test_open_pos_without_customer_list_gives_no_number(self):
        d = data(stock=[(GJ, '2310', 10, 0)], open_pos=[('P-7', GJ, '2310', 60)])
        del d['customer_po_lines']
        s = po('2310', GJ, d)
        self.assertIsNone(s.qty)
        self.assertEqual(s.status, 'needs_data')
        self.assertIn('missing_data', s.decisions)

    def test_transfers_in_count_as_on_order_at_receiving_yard(self):
        base = po('2310', GJ, data(stock=[(GJ, '2310', 10, 0)]))
        with_in = po('2310', GJ, data(stock=[(GJ, '2310', 10, 0)],
                                      transfers=[('X-2', '2310', GW, GJ, 30)]))
        self.assertEqual(base.qty - with_in.qty, 30)
        out_only = po('2310', GJ, data(stock=[(GJ, '2310', 10, 0)],
                                       transfers=[('X-3', '2310', GJ, GW, 30)]))
        self.assertEqual(out_only.qty, base.qty)           # outgoing not subtracted again (8.6)

    def test_never_out_shows_network_supply_from_plan(self):
        d = data(stock=[(GJ, '2310', 10, 0), (GW, '2310', 5, 2)], open_pos=[('P-1', GJ, '2310', 20)],
                 transfers=[('X-1', '2310', GW, GJ, 2)])
        s = po('2310', GJ, d)
        self.assertEqual(s.figures['network_supply'], 33)  # 10 + 3 + 20; transfers add nothing
        self.assertTrue(has(s.flags, 'NO0001 never-out'))

    def test_missing_stock_row_is_never_zero(self):
        s = po('2310', GJ, data(stock=[(GW, '2310', 5, 0)]))
        self.assertIsNone(s.qty)
        self.assertEqual(s.status, 'needs_data')


class TestPackRounding(unittest.TestCase):

    def test_rounds_up_to_whole_carton(self):
        # GJ 500T 232/353, cartons of 10 (PK0132).
        s = po('500T', GJ, data(stock=[(GJ, '500T', 103, 0)]))
        self.assertEqual(s.qty, 250)                       # 353 - 103 = 250, already whole
        s = po('500T', GJ, data(stock=[(GJ, '500T', 101, 0)]))
        self.assertEqual(s.qty, 260)                       # 252 -> 260
        self.assertIn('PK0132', s.rule_ids)
        self.assertTrue(has(s.flags, 'within 10%'))        # ends 361 vs max 353

    def test_round_up_far_over_max_needs_decision(self):
        # Glenwood SF100 20/40, case of 20 (PK0107): position 10, need 30 -> 40 ends 50.
        s = po('SF100', GW, data(stock=[(GW, 'SF100', 10, 0)]))
        self.assertIsNone(s.qty)
        self.assertEqual(s.status, 'needs_decision')
        self.assertIn('rounding_over_max', s.decisions)
        self.assertEqual(s.figures['candidates'], {'round_down': 20, 'round_up': 40})

    def test_nearest_full_pallet_at_least_one(self):
        # Eagle M7 13/80; PO rule PK0138 nearest full pallet (1600), at least one.
        s = po('M7', EA, data(stock=[(EA, 'M7', 10, 0)]))
        self.assertEqual(s.qty, 1600)
        self.assertIn('PK0138', s.rule_ids)
        self.assertTrue(has(s.flags, 'the pack rule sets this quantity'))

    def test_pack_rules_that_disagree_give_no_number(self):
        # Glenwood CDSC 500/700: PK0121 box of 100 and PK0171 multiple of 10.
        s = po('CDSC', GW, data(stock=[(GW, 'CDSC', 100, 0)]))
        self.assertIsNone(s.qty)
        self.assertIn('pack_rules_disagree', s.decisions)

    def test_truck_built_item_is_not_built(self):
        # GJ 2PP: full GMC trucks of 28 pallets (PK0184).
        s = po('2PP', GJ, data(stock=[(GJ, '2PP', 100, 0)]))
        self.assertIsNone(s.qty)
        self.assertEqual(s.status, 'not_built')


class TestVendorMinimum(unittest.TestCase):

    def test_per_item_minimum_raises_quantity(self):
        # Eagle CCW-48 1/2 (MM0603); Crane FRP one lift of 50 (VM0017 pack_min).
        s = po('CCW-48', EA, data(stock=[(EA, 'CCW-48', 0, 0)]), vendor_rule='VM0017')
        self.assertEqual(s.qty, 50)
        self.assertIn('VM0017', s.rule_ids)

    def test_order_level_minimum_is_flagged_not_applied(self):
        s = po('2310', GJ, data(stock=[(GJ, '2310', 10, 0)]), vendor_rule='VM0001')
        self.assertEqual(s.qty, 150)
        self.assertTrue(has(s.flags, 'VM0001: the whole order must reach 80'))

    def test_no_vendor_rule_is_flagged(self):
        s = po('2310', GJ, data(stock=[(GJ, '2310', 10, 0)]))
        self.assertTrue(has(s.flags, 'no vendor_rule'))


class TestSkipsAndHolds(unittest.TestCase):

    def test_skip_gives_zero(self):
        # Eagle RVT: SK0002 skip, no override.
        s = po('RVT', EA, data(stock=[(EA, 'RVT', 0, 0)]))
        self.assertEqual((s.qty, s.status), (0, 'zero'))
        self.assertIn('SK0002', s.rule_ids)

    def test_unexpired_hold_gives_no_number(self):
        # Durango DWS4-13-20: SK0445 one-time hold until 2027-02-08 (Q6).
        s = po('DWS4-13-20', 'Durango', data(stock=[('Durango', 'DWS4-13-20', 0, 0)]))
        self.assertIsNone(s.qty)
        self.assertEqual(s.status, 'hold')

    def test_expired_hold_is_not_applied(self):
        # GJ DVTSPF: SK0307 hold until 2027-03-01; GJ hub default 180/355 (MM0654).
        held = po('DVTSPF', GJ, data(stock=[(GJ, 'DVTSPF', 50, 0)]))
        self.assertEqual(held.status, 'hold')
        later = po('DVTSPF', GJ, data(stock=[(GJ, 'DVTSPF', 50, 0)]), run_date='2027-03-02')
        self.assertNotEqual(later.status, 'hold')
        self.assertIn('MM0654', later.rule_ids)

    def test_gj_dvtf_is_a_hold_not_a_skip(self):
        # GJ DVTF: SK0238 re-tagged to a hold (Max 2026-12-17, rule 4); MM0647 is kept.
        s = po('DVTF', GJ, data(stock=[(GJ, 'DVTF', 0, 0)]))
        self.assertIsNone(s.qty)
        self.assertEqual(s.status, 'hold')
        self.assertEqual(s.decisions, [])
        self.assertTrue(has(s.open, 'min/max is not set to 0/0'))
        self.assertTrue(has(s.flags, 'SK0238 waits on'))


class TestStorageCap(unittest.TestCase):

    def test_bunk_cap_cuts_the_order(self):
        # GJ 58DS8 40/80, bunks of 40 (PK0186), cap 12 bunks = 480 (ST0020).
        s = po('58DS8', GJ, data(stock=[(GJ, '58DS8', 460, 420)]))
        self.assertEqual(s.figures['rounded'], 40)
        self.assertEqual(s.qty, 0)                         # 460 on hand + 40 > 480
        self.assertIn('ST0020', s.rule_ids)
        self.assertTrue(has(s.flags, 'at or below min'))


class TestMinMaxSource(unittest.TestCase):

    def test_no_override_needs_decision(self):
        # 3260 has no override at Montrose: RULES.md 1.6 source undecided.
        d = data(stock=[('Montrose', '3260', 0, 0)], setup=[('Montrose', '3260', 5, 10)])
        s = po('3260', 'Montrose', d)
        self.assertIsNone(s.qty)
        self.assertIn('minmax_source_no_override', s.decisions)
        self.assertEqual(s.figures['bistrack_minmax'], {'Montrose': [5, 10]})

    def test_po_override_wins_over_bistrack_with_flag(self):
        d = data(stock=[(GJ, '2310', 10, 0)], setup=[(GJ, '2310', 9, 13)])
        s = po('2310', GJ, d)
        self.assertEqual(s.qty, 150)
        self.assertTrue(has(s.flags, 'the override is used'))


class TestTransfers(unittest.TestCase):

    def rdt(self, gw_free=120, eagle=24, sold=300, setup=None):
        # Eagle RDT 48/72 (MM0632), Glenwood RDT 48/72 (MM0343); boxes of 24 (PK0030).
        return data(stock=[(EA, 'RDT', eagle, 0), (GW, 'RDT', gw_free, 0)],
                    setup=setup if setup is not None else [(EA, 'RDT', 48, 72), (GW, 'RDT', 48, 72)],
                    sales=[(EA, 'RDT', sold)])

    def test_transfer_whole_boxes_from_sender_spare(self):
        s = xfer('RDT', GW, EA, self.rdt())
        self.assertEqual(s.qty, 48)                        # 72 - 24, two boxes
        self.assertEqual(s.figures['sender']['spare'], 72)

    def test_sender_keeps_its_min(self):
        s = xfer('RDT', GW, EA, self.rdt(gw_free=80))     # spare 32 -> one box
        self.assertEqual(s.qty, 24)
        self.assertTrue(has(s.flags, 'stays at or below min'))

    def test_receiving_yard_sold_none_is_zero(self):
        s = xfer('RDT', GW, EA, self.rdt(sold=0))
        self.assertEqual((s.qty, s.status), (0, 'zero'))

    def test_transfer_override_vs_bistrack_needs_decision(self):
        s = xfer('RDT', GW, EA, self.rdt(setup=[(EA, 'RDT', 40, 60), (GW, 'RDT', 48, 72)]))
        self.assertIsNone(s.qty)
        self.assertIn('transfer_minmax_override_vs_bistrack', s.decisions)

    def test_transfer_without_setup_needs_data(self):
        d = self.rdt()
        del d['setup']
        s = xfer('RDT', GW, EA, d)
        self.assertEqual(s.status, 'needs_data')

    def test_container_item_full_pallet_or_loose(self):
        # Glenwood CS114 27/75 (MM0319), GJ 1934/2798 (MM0414); PK0147 from GJ.
        def d(sold):
            return data(stock=[(GW, 'CS114', 20, 0), (GJ, 'CS114', 3000, 0)],
                        setup=[(GW, 'CS114', 27, 75), (GJ, 'CS114', 1934, 2798)],
                        sales=[(GW, 'CS114', sold)])
        fast = xfer('CS114', GJ, GW, d(400))               # ~100 in 3 months: full pallets
        self.assertEqual(fast.qty, 96)
        slow = xfer('CS114', GJ, GW, d(100))               # ~25 in 3 months: loose boxes
        self.assertEqual(slow.qty, 55)
        self.assertIn('PK0147', fast.rule_ids)

    def test_undecided_history_merge_with_no_sales_needs_decision(self):
        # GJ 58DS8 has HM0002 (58EXPTB8 into 58DS8), undecided.
        d = data(stock=[(GJ, '58DS8', 0, 0), (GW, '58DS8', 200, 0)],
                 setup=[(GJ, '58DS8', 40, 80)], sales=[(GJ, '58DS8', 0)])
        s = xfer('58DS8', GW, GJ, d)
        self.assertIsNone(s.qty)
        self.assertIn('history_merge_undecided', s.decisions)


class TestDeterministic(unittest.TestCase):

    def test_row_order_does_not_change_the_answer(self):
        d = data(stock=[(GJ, '2310', 10, 0), (GW, '2310', 5, 2)],
                 open_pos=[('P-1', GJ, '2310', 20), ('P-2', GJ, '2310', 5)],
                 customer=[('P-2', GJ, '2310', 5)], transfers=[('X-1', '2310', GW, GJ, 2)])
        first = po('2310', GJ, d).as_dict()
        rev = {k: list(reversed(v)) for k, v in d.items()}
        self.assertEqual(first, po('2310', GJ, rev).as_dict())
        before = copy.deepcopy(d)
        po('2310', GJ, d)
        self.assertEqual(d, before)                        # input not changed

    def test_every_open_decision_is_named(self):
        for key in ('minmax_source_no_override', 'transfer_minmax_override_vs_bistrack',
                    'rounding_over_max', 'pack_rules_disagree',
                    'history_merge_undecided', 'missing_data'):
            self.assertIn(key, SG.OPEN_DECISIONS)
        # Settled 2026-12-17 (Max, rule 4): a permanent skip wins over an override.
        self.assertNotIn('skip_vs_override', SG.OPEN_DECISIONS)


class TestSheetWiring(unittest.TestCase):

    def fixture(self):
        import json
        with open(os.path.join(ROOT, 'tests', 'fixtures', 'sheet_builder', 'vendor_order_gj.json')) as f:
            return json.load(f)

    def test_suggestion_beside_buyer_qty_and_flagged_when_different(self):
        data_ = self.fixture()
        result = S.build_sheet(S.sheet_from_dict(data_['sheet']),
                               S.inputs_from_fixture(data_['inputs']), RULES, suggest=True)
        line = result.lines[0]
        self.assertEqual(line.qty, 80)                     # buyer's qty kept
        self.assertEqual(line.suggested_qty, 128)
        self.assertTrue(any(m.startswith('suggest: buyer qty 80, suggested 128') for m in line.review))
        self.assertEqual(result.draft['lines'][0]['qty'], 80)
        self.assertEqual(result.draft['lines'][0]['suggested_qty'], 128)

    def test_default_build_has_no_suggestion(self):
        data_ = self.fixture()
        result = S.build_sheet(S.sheet_from_dict(data_['sheet']),
                               S.inputs_from_fixture(data_['inputs']), RULES)
        self.assertIsNone(result.lines[0].suggested_qty)
        self.assertFalse(any(m.startswith('suggest:') for m in result.lines[0].review))


if __name__ == '__main__':
    unittest.main()
