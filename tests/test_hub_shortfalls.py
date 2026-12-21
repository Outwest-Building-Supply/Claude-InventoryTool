"""Hub rows order back to their own max after transfers out (Max 2026-12-17, rule 3).

Max's rule: on hub rows, do NOT add the spokes' shortfalls on top. The hub
orders max - (free stock + open POs after the customer PO exclusion +
transfers in - open transfers out), where transfers out are the open SV 837
transfers leaving the hub. RULES.md 7.10 (the network check) stays flagged.

Made-up data only: invented item codes (TGRID1, TACT1) routed by the real
hub_items category rows (HB0002 USG grid, HB0001 ACT), one real STI code
(ES120BR, HB0036 rides the Glenwood order) and one real container code
(CS114, HB0005) so the rules tables apply. Every min/max used here is a
made-up override added to a copy of the rules (real rows for these items are
set aside first); every quantity and transfer number is invented. No network.

Run: python3 -m unittest discover -s tests -p "test_*.py"
"""
import copy
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from planner import order_sheets as O  # noqa: E402
from planner import sheet as S  # noqa: E402
from planner import suggest as G  # noqa: E402

GJ, GW, EA, MO, DU = 'Grand Junction', 'Glenwood Springs', 'Eagle', 'Montrose', 'Durango'
RUN = '2026-12-15'
BASE_RULES = S.load_rules()
WEEKLY = os.path.join(ROOT, 'tests', 'fixtures', 'order_sheets', 'weekly.json')

ITEMS = {
    'TGRID1': {'description': 'test grid tee', 'vendor': 'TEST GRID VENDOR', 'category': 'hub',
               'hub_group': 'grid', 'unit_cost': 3},
    'TACT1': {'description': 'test ceiling tile', 'vendor': 'TEST TILE VENDOR', 'category': 'hub',
              'hub_group': 'ACT', 'unit_cost': 40},
    'ES120BR': {'description': 'test firestop', 'vendor': 'TEST FIRESTOP VENDOR', 'category': 'seal',
                'unit_cost': 12},
    'CS114': {'description': 'test screw box', 'vendor': 'TEST SCREW VENDOR', 'category': 'fast',
              'unit_cost': 30},
}

# (yard, item): (min, max) made-up approved overrides. Missing on purpose:
# Glenwood and Durango TACT1 (no approved min/max).
MINMAX = {
    (GJ, 'TGRID1'): (100, 200), (EA, 'TGRID1'): (10, 40), (MO, 'TGRID1'): (10, 30),
    (GW, 'TGRID1'): (10, 20), (DU, 'TGRID1'): (10, 20),
    (GJ, 'TACT1'): (100, 200), (EA, 'TACT1'): (10, 40), (MO, 'TACT1'): (10, 30),
    (GW, 'ES120BR'): (10, 30), (EA, 'ES120BR'): (5, 15),
    (GJ, 'CS114'): (1000, 2000), (EA, 'CS114'): (20, 68),
}

# (yard, item): on hand. Everything else is above min or not stocked.
ON_HAND = {
    # grid: GJ is above its own min (120 > 100); Eagle (5) and Montrose (0) are short.
    (GJ, 'TGRID1'): 120, (EA, 'TGRID1'): 5, (MO, 'TGRID1'): 0, (GW, 'TGRID1'): 15,
    (DU, 'TGRID1'): 18,
    # ceiling tile: GJ at or below its own min; Eagle short; Montrose fine;
    # Glenwood and Durango short but with no approved min/max.
    (GJ, 'TACT1'): 80, (EA, 'TACT1'): 0, (MO, 'TACT1'): 25, (GW, 'TACT1'): 0, (DU, 'TACT1'): 0,
    # STI: Glenwood fine on its own (12 > 10); Eagle short and rides Glenwood's order.
    (GW, 'ES120BR'): 12, (EA, 'ES120BR'): 1,
    # container: GJ below its min; Eagle short.
    (GJ, 'CS114'): 900, (EA, 'CS114'): 5,
}


def rules():
    r = copy.deepcopy(BASE_RULES)
    items = {it for _y, it in MINMAX} | {it for _y, it in ON_HAND}
    r['minmax_overrides'] = [x for x in r['minmax_overrides'] if x['item'] not in items]
    for n, ((yard, item), (mn, mx)) in enumerate(sorted(MINMAX.items())):
        r['minmax_overrides'].append({
            'rule_id': f'MMT{n:03d}', 'yard': yard, 'item': item, 'min_qty': str(mn),
            'max_qty': str(mx), 'reason': 'made-up test row', 'source_file': '', 'source_ref': '',
            'said_by': '', 'source_date': RUN, 'status': 'active', 'conflict_id': '',
            'notes': '', 'decision_ref': '', 'pending_on': ''})
    return r


def datasets(transfers_out=()):
    """transfers_out: [(item, from yard, to yard, qty)] made-up open SV 837 transfers."""
    stock = [{'yard': y, 'item': it, 'on_hand': q, 'allocated': 0}
             for (y, it), q in sorted(ON_HAND.items())]
    setup = [{'yard': y, 'item': it, 'stocked': 'Y', 'min': mn, 'max': mx}
             for (y, it), (mn, mx) in sorted(MINMAX.items())]
    # BisTrack shows a min/max where the planner has none: never used.
    setup += [{'yard': GW, 'item': 'TACT1', 'stocked': 'Y', 'min': 10, 'max': 30},
              {'yard': DU, 'item': 'TACT1', 'stocked': 'Y', 'min': 5, 'max': 15}]
    sales = [{'yard': y, 'item': it, 'sold_12m': 520} for (y, it) in sorted(ON_HAND)]
    xfers = [{'transfer': 'X-T1', 'item': 'TOTHER', 'from': GJ, 'to': DU, 'qty': 1}]
    xfers += [{'transfer': f'X-T{n + 2}', 'item': it, 'from': f, 'to': to, 'qty': q}
              for n, (it, f, to, q) in enumerate(transfers_out)]
    # One unrelated row each, so the views read as loaded (empty means not loaded).
    return {'stock': stock, 'setup': setup, 'sales_12m': sales,
            'open_pos': [{'po': 'P-T1', 'yard': DU, 'item': 'TOTHER', 'qty': 1}],
            'open_sos': [], 'open_transfers': xfers,
            'receipt_costs': [], 'customer_po_lines': []}


def build(rules_=None, transfers_out=()):
    data = {'source': 'fixture hub rows', 'datasets': datasets(transfers_out)}
    return O.build_order_sheets(S.inputs_from_fixture(data), ITEMS, RUN,
                                rules_ if rules_ is not None else rules())


def line(res, yard, item, from_yard=''):
    return next(ln for bs in res.sheets for ln in bs.lines()
                if ln.yard == yard and ln.item == item and ln.route.from_yard == from_yard)


def all_lines(res):
    return {(bs.key, ln.yard, ln.item, ln.route.from_yard): ln
            for bs in res.sheets for ln in bs.lines()}


def hub_po(item, yard=GJ, on_hand=None, transfers=(), spokes=(EA, MO), category='grid'):
    d = datasets(transfers)
    if on_hand is not None:
        d['stock'] = [dict(r, on_hand=on_hand) if (r['yard'], r['item']) == (yard, item) else r
                      for r in d['stock']]
    return G.suggest({'item': item, 'yard': yard, 'kind': 'po', 'run_date': RUN, 'category': category,
                      'hub_spokes': list(spokes)}, d, rules())


class TestHubFormula(unittest.TestCase):
    """max - (free + open POs + transfers in - transfers out), spokes never added."""

    def test_above_min_and_no_transfers_out_orders_nothing(self):
        """GJ grid at 120 (min 100): Eagle and Montrose are short, but their
        shortfalls are not added on top, so GJ orders nothing."""
        res = build()
        self.assertFalse(any(ln.item == 'TGRID1' and ln.yard == GJ and not ln.route.from_yard
                             for ln in all_lines(res).values()))
        s = hub_po('TGRID1')
        self.assertEqual((s.qty, s.status), (0, 'zero'))
        self.assertEqual(s.figures['transfers_out'], 0)
        self.assertEqual(s.figures['position_after_transfers'], 120)
        self.assertNotIn('spoke_shortfalls', s.figures)

    def test_transfers_out_take_hub_to_min_order_back_to_own_max(self):
        """Open transfers of 25 to Eagle and 10 to Montrose leave GJ at
        120 - 35 = 85, at or below min 100: order 200 - 85 = 115."""
        res = build(transfers_out=[('TGRID1', GJ, EA, 25), ('TGRID1', GJ, MO, 10)])
        ln = line(res, GJ, 'TGRID1')
        f = ln.suggestion['figures']
        self.assertEqual(ln.suggested, 115)
        self.assertEqual((f['position'], f['transfers_out'], f['position_after_transfers']),
                         (120, 35, 85))
        self.assertEqual(f['ends_at'], 200)
        self.assertNotIn('spoke_shortfalls', f)
        self.assertIn('hub row: 35 on open transfers out taken off; back to its own max, spokes '
                      'not added (Max 2026-12-17)', ln.route.notes)
        self.assertTrue(any('spokes\' shortfalls are not added on top' in x and 'Max 2026-12-17' in x
                            for x in ln.suggestion['reasons']))

    def test_formula_uses_free_stock_open_pos_and_transfers_in(self):
        """Free stock (on hand - allocated) + open POs + transfers in - transfers out."""
        d = datasets([('TGRID1', GJ, EA, 40), ('TGRID1', MO, GJ, 5)])
        d['stock'] = [dict(r, allocated=30) if (r['yard'], r['item']) == (GJ, 'TGRID1') else r
                      for r in d['stock']]
        d['open_pos'].append({'po': 'P-T2', 'yard': GJ, 'item': 'TGRID1', 'qty': 20})
        s = G.suggest({'item': 'TGRID1', 'yard': GJ, 'kind': 'po', 'run_date': RUN,
                       'category': 'grid', 'hub_spokes': [EA, MO]}, d, rules())
        # free 90 + open POs 20 + transfers in 5 = 115; minus 40 out = 75; 200 - 75 = 125
        self.assertEqual((s.figures['free'], s.figures['on_order'], s.figures['transfers_in']),
                         (90, 20, 5))
        self.assertEqual(s.figures['position_after_transfers'], 75)
        self.assertEqual(s.qty, 125)

    def test_transfers_out_of_other_yards_or_items_do_not_count(self):
        s = hub_po('TGRID1', transfers=[('TGRID1', EA, MO, 50), ('TACT1', GJ, EA, 50)])
        self.assertEqual(s.figures['transfers_out'], 0)
        self.assertEqual(s.qty, 0)

    def test_ceiling_tile_hub_po_is_its_own_need_only(self):
        """GJ ACT at 80 (min 100, max 200): 120, Eagle's shortfall not added."""
        ln = line(build(), GJ, 'TACT1')
        self.assertEqual(ln.suggested, 120)
        self.assertNotIn('spoke_shortfalls', ln.suggestion['figures'])
        self.assertFalse(any('incl.' in n for n in ln.route.notes))

    def test_container_items_use_the_same_formula_without_a_question(self):
        """CS114 (HUB_MINMAX_COVERS_ALL_YARDS): no 'question for Max' note, no rule 11 flag."""
        a = line(build(), GJ, 'CS114')
        self.assertEqual(a.suggested, 1100)                            # 2000 - 900
        b = line(build(transfers_out=[('CS114', GJ, EA, 48)]), GJ, 'CS114')
        self.assertEqual(b.suggested, 1148)                            # 2000 - (900 - 48)
        for ln in (a, b):
            texts = ln.suggestion['flags'] + ln.suggestion['reasons'] + ln.route.notes
            self.assertFalse(any('question for Max' in x or 'rule 11' in x for x in texts), texts)
            self.assertFalse(any('RULES.md 7.5 says' in x for x in texts))

    def test_rides_hub_order_line_shows_its_own_need(self):
        """STI: Eagle rides Glenwood's order (HB0036). Glenwood at 12 is above its
        min 10: no Glenwood order (Eagle's 14 is not added). The Eagle line stays a
        check line with its own suggested 14 for the hub buyer to add."""
        res = build()
        self.assertFalse(any(ln.item == 'ES120BR' and ln.yard == GW for ln in all_lines(res).values()))
        ride = line(res, EA, 'ES120BR')
        self.assertTrue(ride.in_check)
        self.assertEqual(ride.route.rides_hub, GW)
        self.assertEqual(ride.suggested, 14)
        self.assertIn("adds this line's suggested quantity", ride.check_reasons[0])
        self.assertIn('does not include it', ride.check_reasons[0])

    def test_network_check_stays_flagged(self):
        s = hub_po('TGRID1', on_hand=50)
        self.assertEqual(s.qty, 150)
        self.assertIn(G.NETWORK_CHECK_NOT_BUILT, s.flags)
        self.assertIn('13-week sales are not in the loaded data', G.NETWORK_CHECK_NOT_BUILT)

    def test_old_spoke_needs_request_is_ignored(self):
        """A caller passing the old spoke_needs key gets the new rule: nothing added."""
        d = datasets()
        s = G.suggest({'item': 'TGRID1', 'yard': GJ, 'kind': 'po', 'run_date': RUN,
                       'category': 'grid', 'hub_spokes': [EA],
                       'spoke_needs': [{'yard': EA, 'qty': 35, 'status': 'suggested'}]}, d, rules())
        self.assertEqual(s.qty, 0)
        self.assertNotIn('spoke_shortfalls', s.figures)


class TestHubRowWithoutMinMax(unittest.TestCase):

    def test_hub_without_approved_minmax_gets_no_number(self):
        r = rules()
        r['minmax_overrides'] = [x for x in r['minmax_overrides']
                                 if not (x['item'] == 'TGRID1' and x['yard'] == GJ)]
        s = G.suggest({'item': 'TGRID1', 'yard': GJ, 'kind': 'po', 'run_date': RUN,
                       'sheet_type': 'hub', 'category': 'grid', 'hub_spokes': [EA]},
                      datasets(), r)
        self.assertIsNone(s.qty)
        self.assertIn('minmax_source_no_override', s.decisions)

    def test_planner_hub_role_is_a_hub_row_without_spokes_given(self):
        """A planner.html hub row (role 'hub') takes transfers out off even when the
        caller names no spokes."""
        r = rules()
        r['minmax_overrides'] = [x for x in r['minmax_overrides']
                                 if not (x['item'] == 'TGRID1' and x['yard'] == GJ)]
        d = datasets([('TGRID1', GJ, EA, 30)])
        d['planner_minmax'] = [{'yard': GJ, 'item': 'TGRID1', 'min': 100, 'max': 200, 'stock': True,
                                'source': 'planner', 'figures': {'role': 'hub'}}]
        s = G.suggest({'item': 'TGRID1', 'yard': GJ, 'kind': 'po', 'run_date': RUN,
                       'category': 'grid'}, d, r)
        self.assertEqual(s.figures['planner_role'], {GJ: 'hub'})
        self.assertEqual(s.qty, 110)                                   # 200 - (120 - 30)
        d['planner_minmax'][0]['figures']['role'] = 'spoke'
        s = G.suggest({'item': 'TGRID1', 'yard': GJ, 'kind': 'po', 'run_date': RUN,
                       'category': 'grid'}, d, r)
        self.assertEqual(s.qty, 0)                                     # not a hub row: 120 > 100
        self.assertNotIn('transfers_out', s.figures)


class TestWeeklyFixture(unittest.TestCase):

    def test_hub_rows_follow_the_formula_and_hub_not_blocked(self):
        with open(WEEKLY) as f:
            data = json.load(f)
        res = O.build_order_sheets(S.inputs_from_fixture(data), data['items'], data['run_date'],
                                   BASE_RULES)
        hub = next(bs for bs in res.sheets if bs.key == O.HUB_SHEET)
        # PR #40: the GJ hub defaults MM0665..MM0669 that blocked it are retired.
        self.assertEqual([s['section'] for s in hub.sections if s['blocked']], [])
        rows = [ln for bs in res.sheets for ln in bs.lines()
                if 'position_after_transfers' in ln.suggestion['figures']]
        self.assertTrue(rows)
        for ln in rows:
            f = ln.suggestion['figures']
            self.assertNotIn('spoke_shortfalls', f)
            self.assertEqual(f['position_after_transfers'], f['position'] - f['transfers_out'])
            if ln.suggested:
                self.assertEqual(f['raw'], f['max'] - f['position_after_transfers'])


if __name__ == '__main__':
    unittest.main()
