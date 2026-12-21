"""Max's 2026-12-21 order sheet review: the six misses.

1. Vendor minimums: PO groups under their minimum are HOLD (never ready POs),
   the ones over it carry vendor_rule so check_vendor_minimum runs; open vendor
   stock POs (SV 846 / 908 with a Supplier column) are named.
2. Johns Manville % of a truck (jm_truck_factors) in check_vendor_minimum and
   in the order sheet holds.
3. G-P full trucks: a transfer from a yard over its max, else HOLD.
4. Rules rows (FFT / FFT150 boxes, skips, Grabber, G-P) by rule_id.
5. Zero 12-month sales skips POs too; blocked runs are never published as
   passed (tests/test_nightly_publish.py TestBlockedGate).
6. The hub work is two workbooks (insulation; ACT / grid and GJ transfers).

All item codes, supplier names, PO numbers, costs and quantities here are made
up (ZQ- codes, TSTVEND suppliers, synthetic VMT / JMT rule rows). Yard names
are the planner's yards (the routing rules need them). No network.
Run: python3 -m unittest discover -s tests -v
"""
import copy
import csv
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from planner import checks as C  # noqa: E402
from planner import order_sheets as O  # noqa: E402
from planner import order_summary as OS  # noqa: E402
from planner import publish as P  # noqa: E402
from planner import sheet as S  # noqa: E402
from planner.suggest import suggest  # noqa: E402

RUN = '2026-12-21'
GJ, GW, EA, MO, DU = 'Grand Junction', 'Glenwood Springs', 'Eagle', 'Montrose', 'Durango'
BASE_RULES = S.load_rules()

ALPHA, BRAVO, BOARD = 'TSTVEND ALPHA', 'TSTVEND BRAVO', 'TSTVEND BOARD'


def _rule(rid, vendor, limit_type, minimum, unit):
    return {'rule_id': rid, 'vendor': vendor, 'limit_type': limit_type, 'minimum': str(minimum),
            'unit': unit, 'what_counts': '', 'what_doesnt_count': '', 'applies_to_yards': 'all yards',
            'source_file': 'STATUS.md', 'source_ref': 'test', 'said_by': 'test',
            'source_date': RUN, 'status': 'active', 'conflict_id': '', 'notes': '',
            'decision_ref': '', 'pending_on': ''}


def test_rules():
    rules = copy.deepcopy(BASE_RULES)
    rules['vendor_minimums'] += [
        _rule('VMT01', 'Test Alpha (made up)', 'min_order', 800, '$ per order'),
        _rule('VMT02', 'Test Bravo (made up)', 'min_order', 1500, '$ per order (freight-paid minimum)'),
        _rule('VMT03', 'Test Insul (made up)', 'full_truck_min', 100, '% of a truck (jm_truck_factors)'),
        _rule('VMT04', 'Test Board (made up)', 'full_truck_min', 560,
              'sheets per truck (~14 bunks; configurable)'),
    ]
    rules['jm_truck_factors'] += [
        {'rule_id': 'JMT01', 'item': 'ZQ-INS1', 'pct_of_truck_per_unit': '0.16',
         'units_per_truck': '625', 'uom': 'Bag', 'plant_status': '', 'status': 'active',
         'source_file': 'STATUS.md', 'source_ref': 'test', 'said_by': 'test', 'source_date': RUN,
         'conflict_id': '', 'notes': '', 'decision_ref': '', 'pending_on': ''}]
    return rules


GROUPS = {
    'VMT01': {'name': 'Test Alpha', 'suppliers': (ALPHA,)},
    'VMT02': {'name': 'Test Bravo', 'suppliers': (BRAVO,)},
    'VMT03': {'name': 'Test Insul', 'items': 'jm_truck_factors'},
    'VMT04': {'name': 'Test Board', 'suppliers': (BOARD,), 'transfer_fallback': True},
}


class Week:
    """A made-up week: rows per dataset, item details, planner min/max."""

    def __init__(self):
        self.ds = {k: [] for k in ('stock', 'setup', 'sales_12m', 'open_pos', 'open_sos',
                                   'open_transfers', 'receipt_costs', 'customer_po_lines',
                                   'planner_minmax')}
        # One row for a made-up item at no yard in the stock data, so no view is "empty".
        self.ds['open_pos'].append({'po': '1', 'yard': DU, 'item': 'ZQ-NONE', 'qty': 1})
        self.ds['open_sos'].append({'so': '1', 'yard': DU, 'item': 'ZQ-NONE', 'qty': 1})
        self.ds['open_transfers'].append({'transfer': '1', 'item': 'ZQ-NONE', 'from': GJ,
                                          'to': DU, 'qty': 1})
        self.ds['receipt_costs'].append({'yard': DU, 'item': 'ZQ-NONE', 'po': '1', 'receipt': '1',
                                         'receipt_date': RUN, 'qty_received': 1})
        self.items = {}

    def add(self, yard, item, on_hand, mn, mx, sold=100, allocated=0, **details):
        self.ds['stock'].append({'yard': yard, 'item': item, 'on_hand': on_hand,
                                 'allocated': allocated})
        self.ds['setup'].append({'yard': yard, 'item': item, 'stocked': 'Y', 'min': mn, 'max': mx})
        self.ds['sales_12m'].append({'yard': yard, 'item': item, 'sold_12m': sold})
        self.ds['planner_minmax'].append({'yard': yard, 'item': item, 'min': mn, 'max': mx,
                                          'stock': True, 'source': 'planner'})
        d = self.items.setdefault(item, {'description': 'made-up ' + item, 'abc': 'B'})
        d.update(details)
        return self

    def build(self, rules=None, groups=GROUPS, open_stock_pos=None):
        ds = dict(self.ds)
        if open_stock_pos is not None:
            ds['open_stock_pos'] = open_stock_pos
        inputs = S.inputs_from_fixture({'source': 'fixture: made up', 'datasets': ds})
        return O.build_order_sheets(inputs, self.items, RUN, rules or test_rules(),
                                    vendor_groups=groups)


def lines(res, item=None, yard=None):
    return [ln for bs in res.sheets for ln in bs.lines()
            if (item is None or ln.item == item) and (yard is None or ln.yard == yard)]


def one(res, item, yard):
    ls = lines(res, item, yard)
    assert len(ls) == 1, (item, yard, ls)
    return ls[0]


def sheet_of(res, item, yard):
    return next(bs for bs in res.sheets for ln in bs.lines() if ln.item == item and ln.yard == yard)


# ---------------------------------------------------------------------------
# 1. Vendor minimums ($) and open POs
# ---------------------------------------------------------------------------

class TestDollarMinimums(unittest.TestCase):

    def week(self, cost):
        # Two lines at Montrose: 10 on hand, min 10 / max 40, so 30 each.
        return (Week()
                .add(MO, 'ZQ-A1', 10, 10, 40, vendor=ALPHA, category='fast', unit_cost=cost)
                .add(MO, 'ZQ-A2', 10, 10, 40, vendor=ALPHA, category='fast', unit_cost=cost))

    def test_under_minimum_is_hold_not_a_ready_po(self):
        res = self.week(5).build()            # 2 x 30 x $5 = $300 < $800
        for item in ('ZQ-A1', 'ZQ-A2'):
            ln = one(res, item, MO)
            self.assertEqual(ln.vendor_rule, 'VMT01')
            self.assertTrue(ln.on_hold)
            self.assertFalse(ln.ready)
            self.assertEqual(ln.hold_reasons,
                             ['HOLD: under Test Alpha $800 minimum ($300.00 total; VMT01)'])
            self.assertEqual(P.section_for(ln), 'hold')
        bs = sheet_of(res, 'ZQ-A1', MO)
        t = next(t for t in bs.tabs if t.hold)
        self.assertEqual(t.po, {})                 # never on the ready-to-order PO band
        self.assertEqual({ln.item for ln in t.hold}, {'ZQ-A1', 'ZQ-A2'})
        c = O.sheet_counts(bs, RUN)
        self.assertEqual((c['po_lines'], c['hold_lines'], c['po_dollars']), (0, 2, 0))
        rows = O.tab_rows(t)
        self.assertTrue(any(k == 'check' and r[0].startswith('Hold (vendor minimum not met)')
                            for k, r in rows))
        # Published in the hold section with the reason.
        pub = P.build_order_lines(1, res)
        held = [r for r in pub if r['item_code'] in ('ZQ-A1', 'ZQ-A2')]
        self.assertEqual({r['section'] for r in held}, {'hold'})
        self.assertIn('HOLD: under Test Alpha', held[0]['explanation']['hold_reasons'][0])

    def test_over_minimum_is_ready_and_the_check_runs(self):
        res = self.week(20).build()           # 2 x 30 x $20 = $1,200 >= $800
        for item in ('ZQ-A1', 'ZQ-A2'):
            ln = one(res, item, MO)
            self.assertTrue(ln.ready)
            self.assertEqual((ln.vendor_rule, ln.counted), ('VMT01', 600))
        bs = sheet_of(res, 'ZQ-A1', MO)
        sec = next(s for s in bs.sections if s['section'] == 'vendor_order')
        self.assertIn('vendor_minimum', sec['checks_run'])
        self.assertNotIn('vendor_minimum', sec['checks_not_run'])
        self.assertFalse(sec['blocked'])

    def test_freight_paid_wording(self):
        w = Week().add(MO, 'ZQ-B1', 0, 10, 40, vendor=BRAVO, category='fast', unit_cost=10)
        ln = one(w.build(), 'ZQ-B1', MO)         # 40 x $10 = $400 < $1,500
        self.assertEqual(ln.hold_reasons, [
            'HOLD: under Test Bravo $1,500 freight-paid minimum ($400.00 total; freight applies '
            'under $1,500; VMT02)'])

    def test_no_cost_line_is_held_not_confirmed(self):
        # PR #40: a group that cannot be fully counted and is under by what was
        # counted is HOLD ("not confirmed"), not Check: never a ready PO, never a block.
        w = self.week(5)
        w.items['ZQ-A2'].pop('unit_cost')
        res = w.build()
        for item in ('ZQ-A1', 'ZQ-A2'):
            ln = one(res, item, MO)
            self.assertFalse(ln.in_check)
            self.assertTrue(ln.on_hold)
            self.assertEqual(P.section_for(ln), 'hold')
            self.assertEqual(ln.hold_reasons, [
                'HOLD: Test Alpha minimum 800 $ per order not confirmed (VMT01): $150.00 counted, '
                '1 line(s) could not be counted (no unit cost); never a ready PO under the minimum'])
        self.assertFalse(sheet_of(res, 'ZQ-A1', MO).blocks)

    def test_groups_are_per_yard(self):
        w = (Week().add(MO, 'ZQ-A1', 10, 10, 40, vendor=ALPHA, category='fast', unit_cost=20)
             .add(EA, 'ZQ-A1', 10, 10, 40, vendor=ALPHA, category='fast', unit_cost=20))
        res = w.build()                        # $600 at each yard: each under $800
        self.assertTrue(one(res, 'ZQ-A1', MO).on_hold)
        self.assertTrue(one(res, 'ZQ-A1', EA).on_hold)

    def test_open_stock_po_named_on_hold_and_ready_lines(self):
        osp = [{'po': '90017', 'yard': MO, 'item': 'ZQ-A9', 'supplier': 'Tstvend  Alpha',
                'source': 'SV 846'},
               {'po': '90018', 'yard': EA, 'item': 'ZQ-A9', 'supplier': ALPHA, 'source': 'SV 846'}]
        held = one(self.week(5).build(open_stock_pos=osp), 'ZQ-A1', MO)
        self.assertIn('open PO #90017 already on file for this vendor at this yard',
                      held.hold_reasons[0])
        self.assertNotIn('90018', held.hold_reasons[0])     # another yard's PO
        ready = one(self.week(20).build(open_stock_pos=osp), 'ZQ-A1', MO)
        self.assertIn('open PO #90017 already on file for this vendor at this yard (SV 846 / 908)',
                      ready.route.notes)

    def test_other_vendors_unchanged(self):
        w = Week().add(MO, 'ZQ-C1', 10, 10, 40, vendor='TSTVEND OTHER', category='fast', unit_cost=1)
        ln = one(w.build(), 'ZQ-C1', MO)
        self.assertTrue(ln.ready)
        self.assertEqual(ln.vendor_rule, '')

    def test_two_matching_rules_pick_none(self):
        groups = dict(GROUPS, VMT02={'name': 'Test Bravo', 'suppliers': (ALPHA,)})
        res = self.week(5).build(groups=groups)
        ln = one(res, 'ZQ-A1', MO)
        self.assertEqual(ln.vendor_rule, '')
        self.assertTrue(any('none picked (rule 11)' in n for n in ln.route.notes))

    def test_retired_rule_not_used(self):
        rules = test_rules()
        next(r for r in rules['vendor_minimums'] if r['rule_id'] == 'VMT01')['status'] = 'retired'
        ln = one(self.week(5).build(rules=rules), 'ZQ-A1', MO)
        self.assertTrue(ln.ready)
        self.assertEqual(ln.vendor_rule, '')

    def test_default_groups_cover_the_named_rules(self):
        self.assertEqual(set(O.VENDOR_GROUPS), {'VM0001', 'VM0002', 'VM0004', 'VM0006', 'VM0018',
                                                'VM0032', 'VM0033', 'VM0035', 'VM0036'})
        by_id = {r['rule_id']: r for r in BASE_RULES['vendor_minimums']}
        for rid in O.VENDOR_GROUPS:
            self.assertEqual(by_id[rid]['status'], 'active', rid)
            self.assertIn(by_id[rid]['limit_type'], C._TOTAL_MIN_TYPES, rid)
            self.assertIsNotNone(C._rule_unit(by_id[rid]), rid)


# ---------------------------------------------------------------------------
# 2. Johns Manville: % of a truck
# ---------------------------------------------------------------------------

JMT = [{'rule_id': 'JMT01', 'item': 'ZQ-INS1', 'pct_of_truck_per_unit': '0.16', 'status': 'active'},
       {'rule_id': 'JMT02', 'item': 'ZQ-INS2', 'pct_of_truck_per_unit': '0.25', 'status': 'active'}]


class TestJmTruckPercent(unittest.TestCase):

    def rules(self):
        return [_rule('VMT03', 'Test Insul', 'full_truck_min', 100, '% of a truck (jm_truck_factors)')]

    def test_under_100_percent_blocks(self):
        res = C.check_vendor_minimum(
            [{'vendor_rule': 'VMT03', 'item': 'ZQ-INS1', 'yard': GJ, 'qty': 100, 'unit': ''},
             {'vendor_rule': 'VMT03', 'item': 'ZQ-INS2', 'yard': GJ, 'qty': 100, 'unit': ''}],
            self.rules(), [], JMT)
        self.assertEqual(res.values['totals'], {'VMT03': 41})     # 16 + 25
        self.assertTrue(res.blocked)

    def test_full_truck_passes(self):
        res = C.check_vendor_minimum(
            [{'vendor_rule': 'VMT03', 'item': 'ZQ-INS2', 'yard': GJ, 'qty': 400, 'unit': 'bag'}],
            self.rules(), [], JMT)
        self.assertEqual(res.values['totals'], {'VMT03': 100})
        self.assertFalse(res.blocked)

    def test_item_without_factor_is_flagged_not_counted(self):
        res = C.check_vendor_minimum(
            [{'vendor_rule': 'VMT03', 'item': 'ZQ-INS9', 'yard': GJ, 'qty': 10, 'unit': ''}],
            self.rules(), [], JMT)
        self.assertFalse(res.blocked)
        self.assertTrue(any('no single active jm_truck_factors row' in f.message
                            for f in res.findings))

    def test_old_call_without_factors_still_works(self):
        res = C.check_vendor_minimum(
            [{'vendor_rule': 'VMT01', 'item': 'ZQ-A1', 'yard': MO, 'qty': 1, 'unit': '',
              'amount': 900}],
            [_rule('VMT01', 'Test Alpha', 'min_order', 800, '$ per order')], [])
        self.assertFalse(res.blocked)

    def test_counted_wins(self):
        res = C.check_vendor_minimum(
            [{'vendor_rule': 'VMT04', 'item': 'ZQ-G1', 'yard': MO, 'qty': 5, 'unit': '',
              'counted': 600}],
            [_rule('VMT04', 'Test Board', 'full_truck_min', 560, 'sheets per truck')], [])
        self.assertEqual(res.values['totals'], {'VMT04': 600})
        self.assertFalse(res.blocked)

    def test_order_sheet_hold_shows_truck_percent(self):
        # GJ insulation hub line: 10 on hand, min 20 / max 285 -> 275 bags x 0.16% = 44%.
        w = Week().add(GJ, 'ZQ-INS1', 10, 20, 285, category='hub', hub_group='insulation',
                       vendor='TSTVEND INSUL', unit_cost=1)
        res = w.build()
        ln = one(res, 'ZQ-INS1', GJ)
        self.assertEqual(ln.route.sheet, O.HUB_INSULATION)
        self.assertEqual(ln.hold_reasons,
                         ['HOLD: Test Insul at 44% of truck (100% full truck required, VMT03)'])

    def test_order_sheet_full_truck_is_ready(self):
        w = Week().add(GJ, 'ZQ-INS1', 0, 20, 700, category='hub', hub_group='insulation',
                       vendor='TSTVEND INSUL', unit_cost=1)
        ln = one(w.build(), 'ZQ-INS1', GJ)        # 700 x 0.16 = 112%
        self.assertFalse(ln.on_hold)
        self.assertEqual(ln.counted, 112)


# ---------------------------------------------------------------------------
# 3. G-P full trucks: transfer from an over-max yard, else hold
# ---------------------------------------------------------------------------

class TestGpFullTruck(unittest.TestCase):

    def week(self, sender_on_hand):
        # Eagle needs 80 sheets (0 on hand, min 20 / max 80); Montrose has
        # sender_on_hand against a max of 100.
        return (Week()
                .add(EA, 'ZQ-G1', 0, 20, 80, vendor=BOARD, category='board', unit_cost=10)
                .add(MO, 'ZQ-G1', sender_on_hand, 50, 100, vendor=BOARD, category='board',
                     unit_cost=10))

    def test_over_max_yard_sends_a_transfer(self):
        res = self.week(500).build()
        ln = one(res, 'ZQ-G1', EA)
        self.assertEqual((ln.kind, ln.route.from_yard, ln.suggested), ('transfer', MO, 80))
        self.assertFalse(ln.on_hold)
        self.assertTrue(any('VMT04 G-P full-truck fallback' in n and 'over its max by 400' in n
                            for n in ln.route.notes))
        self.assertEqual(P.section_for(ln), 'ready_transfer')

    def test_partial_cover(self):
        ln = one(self.week(130).build(), 'ZQ-G1', EA)        # 30 over max
        self.assertEqual((ln.kind, ln.suggested), ('transfer', 30))
        self.assertTrue(any('covers 30 of the 80 needed' in n for n in ln.route.notes))

    def test_no_over_max_yard_holds(self):
        ln = one(self.week(90).build(), 'ZQ-G1', EA)
        self.assertEqual(ln.kind, 'po')
        self.assertEqual(ln.hold_reasons, [
            'HOLD: under Test Board full-truck minimum (560 sheets per truck (~14 bunks; '
            'configurable), VMT04); 80 on this order; no over-max yard available for transfer'])

    def test_full_truck_orders(self):
        w = Week().add(EA, 'ZQ-G1', 0, 100, 600, vendor=BOARD, category='board', unit_cost=10)
        ln = one(w.build(), 'ZQ-G1', EA)
        self.assertTrue(ln.ready)
        self.assertEqual((ln.kind, ln.counted), ('po', 600))


class TestGpBrandWithoutSupplier(unittest.TestCase):
    """Real-data miss (2026-12-21): a G-P board item whose BisTrack Main
    Supplier is blank or "TO BE DETERMINED" stayed a ready PO. The default
    VM0036 group also matches G-P brand words in the description then."""

    DESC = 'made-up 5/8"x4x8\' DensShield Tile Backer'

    def resolve(self, vendor, desc=DESC):
        route = O.Route('x', 'x', 'po', '', [], [])
        return O.resolve_vendor_rule(EA, 'ZQ-GP1', {'vendor': vendor, 'description': desc},
                                     route, 'board', BASE_RULES)

    def test_brand_words_match_when_supplier_missing(self):
        for vendor in ('', None, 'TO BE DETERMINED', 'to be determined'):
            self.assertEqual(self.resolve(vendor), ('VM0036', ''), vendor)
        for word in ('densglass', 'DensArmor Plus', 'DENSELEMENT', 'ToughRock'):
            self.assertEqual(self.resolve('', f'made-up 1/2" {word} board'), ('VM0036', ''), word)

    def test_real_other_supplier_or_no_brand_word_not_matched(self):
        self.assertEqual(self.resolve('TSTVEND OTHER'), ('', ''))
        self.assertEqual(self.resolve('TO BE DETERMINED', 'made-up 5/8" type X board'), ('', ''))

    def week(self, sender_on_hand):
        return (Week()
                .add(EA, 'ZQ-GP1', 0, 20, 80, description=self.DESC, vendor='TO BE DETERMINED',
                     category='board', unit_cost=10)
                .add(MO, 'ZQ-GP1', sender_on_hand, 50, 100, description=self.DESC, vendor='',
                     category='board', unit_cost=10))

    def test_over_max_yard_sends_a_transfer(self):
        ln = one(self.week(500).build(groups=O.VENDOR_GROUPS), 'ZQ-GP1', EA)
        self.assertEqual((ln.kind, ln.route.from_yard, ln.suggested), ('transfer', MO, 80))
        self.assertTrue(any('VM0036 G-P full-truck fallback' in n for n in ln.route.notes))

    def test_no_over_max_yard_holds(self):
        ln = one(self.week(90).build(groups=O.VENDOR_GROUPS), 'ZQ-GP1', EA)
        self.assertEqual((ln.kind, ln.vendor_rule), ('po', 'VM0036'))
        self.assertFalse(ln.ready)
        self.assertEqual(len(ln.hold_reasons), 1)
        self.assertIn('HOLD: under Georgia-Pacific full-truck minimum', ln.hold_reasons[0])
        self.assertIn('VM0036', ln.hold_reasons[0])


# ---------------------------------------------------------------------------
# 4. Rules rows (by rule_id; values read from the CSVs)
# ---------------------------------------------------------------------------

def _csv(name):
    with open(os.path.join(ROOT, 'rules', f'{name}.csv'), newline='') as f:
        return {r['rule_id']: r for r in csv.DictReader(f)}


class TestRulesRows(unittest.TestCase):

    def test_vendor_minimums(self):
        vm = _csv('vendor_minimums')
        g = vm['VM0035']
        self.assertEqual((g['limit_type'], g['minimum'], g['applies_to_yards'], g['status']),
                         ('min_order', '1500', 'all yards', 'active'))
        self.assertIn('freight-paid', g['unit'])
        self.assertEqual(C._rule_unit(g), 'usd')
        gp = vm['VM0036']
        self.assertEqual((gp['vendor'], gp['limit_type'], gp['minimum'], gp['status']),
                         ('Georgia-Pacific (G-P drywall)', 'full_truck_min', '14', 'active'))
        self.assertEqual(C._rule_unit(gp), 'bunk')          # PR #40: 14 bunks, any mix of sizes
        self.assertEqual(C._rule_unit(vm['VM0018']), 'pct')

    def test_pack_sizes_boxes_of_24(self):
        pk = _csv('pack_sizes')
        for rid in ('PK0245', 'PK0246'):
            r = pk[rid]
            self.assertEqual((r['pack_qty'], r['pack_unit'], r['order_by'], r['applies_to'],
                              r['status']), ('24', 'box', 'box', 'po_and_transfer', 'active'))
            self.assertTrue(C._applies_to_kind(r, 'po') and C._applies_to_kind(r, 'transfer'))

    def test_item_skips(self):
        sk, mm = _csv('item_skips'), _csv('minmax_overrides')
        self.assertEqual((sk['SK0447']['yard'], sk['SK0448']['yard'], sk['SK0449']['yard']),
                         (GJ, DU, GJ))
        for rid in ('SK0447', 'SK0448', 'SK0449'):
            self.assertEqual((sk[rid]['skip_type'], sk[rid]['skip_duration'], sk[rid]['status']),
                             ('skip', 'permanent', 'active'))
        self.assertEqual(sk['SK0449']['reason'], 'container screws; off weekly sheet')
        # Durango keeps its other kraft item (MM0638): no active Durango skip for it.
        kept = mm['MM0638']['item']
        self.assertEqual(mm['MM0638']['yard'], DU)
        self.assertFalse([r for r in sk.values() if r['yard'] == DU and r['item'] == kept
                          and r['status'] == 'active'])

    def test_routing_rows_intact(self):
        hb = _csv('hub_items')
        for rid in ('HB0057', 'HB0058'):
            self.assertEqual((hb[rid]['hub_role'], hb[rid]['status']), ('not_hub', 'active'))
        self.assertEqual((hb['HB0048']['hub_yard'], hb['HB0048']['status']), (MO, 'active'))
        self.assertEqual((hb['HB0050']['hub_yard'], hb['HB0050']['hub_role']), (MO, 'transfer_source'))

    def test_skip_wins_over_override_in_suggest(self):
        sk, mm = _csv('item_skips'), _csv('minmax_overrides')
        item = sk['SK0447']['item']
        self.assertEqual(mm['MM0664']['item'], item)       # GJ has an active min/max for it
        s = suggest({'item': item, 'yard': GJ, 'kind': 'po', 'run_date': RUN}, {}, BASE_RULES)
        self.assertEqual((s.status, s.qty), ('zero', 0))
        self.assertIn('SK0447', s.rule_ids)


# ---------------------------------------------------------------------------
# 5. Zero 12-month sales: no PO
# ---------------------------------------------------------------------------

class TestZeroSalesPo(unittest.TestCase):

    def test_zero_sales_po_not_on_sheet(self):
        w = Week().add(MO, 'ZQ-Z1', 0, 5, 10, sold=0, vendor='TSTVEND OTHER', category='fast',
                       unit_cost=1)
        res = w.build()
        self.assertEqual(lines(res, 'ZQ-Z1'), [])
        self.assertEqual(res.counts.get('zero: above min, 0/0, skip or no 12-month sales'), 1)

    def test_sales_keep_the_po(self):
        w = Week().add(MO, 'ZQ-Z1', 0, 5, 10, sold=3, vendor='TSTVEND OTHER', category='fast',
                       unit_cost=1)
        self.assertEqual(one(w.build(), 'ZQ-Z1', MO).suggested, 10)

    def data(self, sold):
        return {'stock': [{'yard': MO, 'item': 'ZQ-Z1', 'on_hand': 0, 'allocated': 0}],
                'open_pos': [], 'customer_po_lines': [], 'open_transfers': [], 'open_sos': [],
                'sales_12m': [{'yard': MO, 'item': 'ZQ-Z1', 'sold_12m': sold}],
                'planner_minmax': [{'yard': MO, 'item': 'ZQ-Z1', 'min': 5, 'max': 10,
                                    'stock': True, 'source': 'planner'}]}

    def test_suggest_zero_and_reason(self):
        s = suggest({'item': 'ZQ-Z1', 'yard': MO, 'kind': 'po', 'run_date': RUN},
                    self.data(0), BASE_RULES)
        self.assertEqual((s.status, s.qty), ('zero', 0))
        self.assertTrue(any('sold no ZQ-Z1 in 12 months: no PO' in r for r in s.reasons))

    def test_missing_sales_row_not_read_as_zero(self):
        d = self.data(0)
        d['sales_12m'] = [{'yard': EA, 'item': 'ZQ-Z1', 'sold_12m': 4}]
        s = suggest({'item': 'ZQ-Z1', 'yard': MO, 'kind': 'po', 'run_date': RUN}, d, BASE_RULES)
        self.assertEqual(s.qty, 10)

    def test_active_override_is_used_and_flagged(self):
        rules = copy.deepcopy(BASE_RULES)
        rules['minmax_overrides'].append({
            'rule_id': 'MMT01', 'yard': MO, 'item': 'ZQ-Z1', 'min_qty': '5', 'max_qty': '10',
            'reason': 'test', 'source_file': 'STATUS.md', 'source_ref': 'test', 'said_by': 'test',
            'source_date': RUN, 'status': 'active', 'conflict_id': '', 'notes': '',
            'decision_ref': '', 'pending_on': ''})
        s = suggest({'item': 'ZQ-Z1', 'yard': MO, 'kind': 'po', 'run_date': RUN},
                    self.data(0), rules)
        self.assertEqual(s.qty, 10)
        self.assertTrue(any('zero-sales skip is not applied' in f for f in s.flags))

    def test_never_out_item_still_ordered(self):
        rules = copy.deepcopy(BASE_RULES)
        rules['never_out'].append({'rule_id': 'NOT01', 'item': 'ZQ-Z1', 'status': 'active'})
        s = suggest({'item': 'ZQ-Z1', 'yard': MO, 'kind': 'po', 'run_date': RUN},
                    self.data(0), rules)
        self.assertEqual(s.qty, 10)


# ---------------------------------------------------------------------------
# 6. Two hub workbooks
# ---------------------------------------------------------------------------

class TestHubSplit(unittest.TestCase):

    def test_insulation_and_act_grid_workbooks(self):
        w = (Week()
             .add(GJ, 'ZQ-INS1', 0, 20, 700, category='hub', hub_group='insulation',
                  vendor='TSTVEND INSUL', unit_cost=1)
             .add(GJ, 'ZQ-GRID1', 0, 5, 20, category='hub', hub_group='grid',
                  vendor='TSTVEND GRID', unit_cost=1))
        res = w.build()
        self.assertEqual(sheet_of(res, 'ZQ-INS1', GJ).key, O.HUB_INSULATION)
        self.assertEqual(sheet_of(res, 'ZQ-GRID1', GJ).key, O.HUB_SHEET)
        files = {s['sheet']: s['file'] for s in O.summary(res)['sheets']}
        self.assertEqual(files[O.HUB_INSULATION], f'Order-Sheet_Hub-Insulation_Kaleo-Hugh_{RUN}.xlsx')
        self.assertEqual(files[O.HUB_SHEET], f'Order-Sheet_Hub-ACT-Grid_Hugh_{RUN}.xlsx')
        ins = next(bs for bs in res.sheets if bs.key == O.HUB_INSULATION)
        act = next(bs for bs in res.sheets if bs.key == O.HUB_SHEET)
        self.assertEqual(ins.who, 'Kaleo + Hugh')
        self.assertEqual(ins.hub_minmax, [])            # the GJ hub min/max tab stays on Hugh's
        self.assertTrue(act.hub_minmax)
        self.assertEqual([s['section'] for s in ins.sections], ['hub'])
        html = OS.render_summary_html(res, sample=True)
        self.assertIn('Hub (insulation)', html)
        self.assertEqual(P.sheet_keys(res, RUN)[files[O.HUB_INSULATION]], O.HUB_INSULATION)

    def test_glenwood_hub_transfers_split_by_insulation(self):
        r = O.route(GW, 'ZQ-T1', {'category': 'hub', 'hub_group': 'insulation'}, BASE_RULES, RUN)
        if r.sheet in O.HUB_SHEETS:
            self.assertEqual(r.sheet, O.HUB_INSULATION)
        r = O.route(GW, 'ZQ-T2', {'category': 'hub', 'hub_group': 'grid'}, BASE_RULES, RUN)
        if r.sheet in O.HUB_SHEETS:
            self.assertEqual(r.sheet, O.HUB_SHEET)


# ---------------------------------------------------------------------------
# Open stock POs from staging (SV 846 / 908 with a Supplier column)
# ---------------------------------------------------------------------------

YARDS = [{'yard': 'Yard One', 'yard_code': '01', 'branch_id': '11', 'status': 'active'},
         {'yard': 'Yard Two', 'yard_code': '02', 'branch_id': '12', 'status': 'active'}]


def r846(n, **kw):
    d = {'PO Number': '7001', 'Branch ID': '11', 'Product Code': 'ZQ-P1', 'Supplier': ALPHA,
         'PO Status': 'Incomplete', 'PO Type': 'Stock', 'Stock Qty Outstanding': '5'}
    d.update(kw)
    return {'night_id': 1, 'row_num': n, 'data': d}


class TestOpenStockPos(unittest.TestCase):

    def test_from_846_and_908(self):
        rows908 = [{'night_id': 1, 'row_num': 1, 'data': {
            'PO Number': '7100', 'Branch Code': '02', 'Product Code': 'ZQ-P2', 'Supplier': BRAVO,
            'Customer PO': 'N'}},
            {'night_id': 1, 'row_num': 2, 'data': {
                'PO Number': '7101', 'Branch Code': '02', 'Product Code': 'ZQ-P2', 'Supplier': BRAVO,
                'Customer PO': 'Y'}}]
        out = S.open_stock_pos_from_staging(
            [r846(1), r846(2, **{'PO Status': 'Complete'}), r846(3, **{'PO Type': 'Direct'}),
             r846(4, **{'PO Number': '0'}), r846(5, **{'Branch ID': '99'}), r846(6)],
            rows908, YARDS)
        self.assertEqual(out, [
            {'po': '7001', 'yard': 'Yard One', 'item': 'ZQ-P1', 'supplier': ALPHA, 'source': 'SV 846'},
            {'po': '7100', 'yard': 'Yard Two', 'item': 'ZQ-P2', 'supplier': BRAVO, 'source': 'SV 908'}])

    def test_no_supplier_column_gives_none(self):
        row = r846(1)
        del row['data']['Supplier']
        self.assertIsNone(S.open_stock_pos_from_staging([row], None, YARDS))

    def test_dataset_is_optional(self):
        inputs = S.inputs_from_fixture({'datasets': {}})
        self.assertNotIn('open_stock_pos', inputs.missing)


if __name__ == '__main__':
    unittest.main()
