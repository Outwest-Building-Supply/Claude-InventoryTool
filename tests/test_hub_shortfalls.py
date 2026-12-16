"""Hub POs add the spokes' shortfalls (RULES.md 7.9; 7.10 flagged, not applied).

Made-up data only: invented item codes (TGRID1, TACT1) routed by the real
hub_items category rows (HB0002 USG grid, HB0001 ACT), one real STI code
(ES120BR, HB0036 rides the Glenwood order) and one real container code
(CS114, HB0005) so the rules tables apply. Every min/max used here is a
made-up override added to a copy of the rules (real rows for these items are
set aside first); every quantity is invented. No network.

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
    'CS114': {'description': 'test screw box', 'vendor': 'PRIME SOURCE', 'category': 'fast',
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


def datasets():
    stock = [{'yard': y, 'item': it, 'on_hand': q, 'allocated': 0}
             for (y, it), q in sorted(ON_HAND.items())]
    setup = [{'yard': y, 'item': it, 'stocked': 'Y', 'min': mn, 'max': mx}
             for (y, it), (mn, mx) in sorted(MINMAX.items())]
    # BisTrack shows a min/max where the planner has none: never used.
    setup += [{'yard': GW, 'item': 'TACT1', 'stocked': 'Y', 'min': 10, 'max': 30},
              {'yard': DU, 'item': 'TACT1', 'stocked': 'Y', 'min': 5, 'max': 15}]
    sales = [{'yard': y, 'item': it, 'sold_12m': 520} for (y, it) in sorted(ON_HAND)]
    # One unrelated row each, so the views read as loaded (empty means not loaded).
    return {'stock': stock, 'setup': setup, 'sales_12m': sales,
            'open_pos': [{'po': 'P-T1', 'yard': DU, 'item': 'TOTHER', 'qty': 1}],
            'open_sos': [],
            'open_transfers': [{'transfer': 'X-T1', 'item': 'TOTHER', 'from': GJ, 'to': DU, 'qty': 1}],
            'receipt_costs': [], 'customer_po_lines': []}


def build(rules_=None, **kw):
    data = {'source': 'fixture hub shortfalls', 'datasets': datasets()}
    return O.build_order_sheets(S.inputs_from_fixture(data), ITEMS, RUN,
                                rules_ if rules_ is not None else rules(), **kw)


def line(res, yard, item, from_yard=''):
    return next(ln for bs in res.sheets for ln in bs.lines()
                if ln.yard == yard and ln.item == item and ln.route.from_yard == from_yard)


def all_lines(res):
    return {(bs.key, ln.yard, ln.item, ln.route.from_yard): ln
            for bs in res.sheets for ln in bs.lines()}


class TestHubCoversItsYards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = build()
        cls.off = build(add_spoke_shortfalls=False)

    def test_transfer_takes_hub_to_min_orders_transfer_plus_back_to_max(self):
        """GJ grid at 120 (above min 100) would not order alone. Eagle needs 35
        (5 -> max 40) and Montrose 30 (0 -> max 30): GJ drops to 55, at or
        below min, so GJ orders 65 + (200 - 120) = 145 and names the yards."""
        self.assertFalse(any(ln.item == 'TGRID1' and ln.yard == GJ
                             for ln in all_lines(self.off).values()))
        ln = line(self.res, GJ, 'TGRID1')
        f = ln.suggestion['figures']
        self.assertEqual(ln.suggested, 145)
        self.assertEqual(f['spoke_shortfalls'], {EA: 35, MO: 30})
        self.assertEqual(f['position_after_transfers'], 55)
        self.assertEqual(f['ends_at'], 200)
        self.assertIn('incl. 35 for Eagle, 30 for Montrose (RULES.md 7.9)', ln.route.notes)
        self.assertTrue(any('includes 65 for the spokes (Eagle 35, Montrose 30)' in x
                            for x in ln.suggestion['flags']))

    def test_spoke_need_is_before_the_hub_spare(self):
        """The Eagle transfer itself is still capped by GJ's spare (120 - 100 = 20);
        the hub order covers the whole need (35)."""
        ln = line(self.res, EA, 'TGRID1', GJ)
        self.assertEqual(ln.suggested, 20)
        self.assertEqual(ln.suggestion['figures']['need'], 35)

    def test_hub_covers_from_stock_when_it_stays_above_min(self):
        r = rules()
        for row in r['minmax_overrides']:
            if row['item'] == 'TGRID1' and row['yard'] == GJ:
                row['min_qty'] = '50'
        res = build(r)
        self.assertFalse(any(ln.item == 'TGRID1' and ln.yard == GJ
                             for ln in all_lines(res).values()))

    def test_ceiling_tile_hub_po_includes_spoke_shortfalls(self):
        """GJ ACT at 80 (min 100, max 200): the hub's own need is 120; Eagle is
        short 40, so the PO is 160, not only the hub's max."""
        off = line(self.off, GJ, 'TACT1')
        self.assertEqual(off.suggested, 120)
        ln = line(self.res, GJ, 'TACT1')
        self.assertEqual(ln.suggested, 160)
        self.assertEqual(ln.suggestion['figures']['spoke_shortfalls'], {EA: 40})
        self.assertTrue(any("ceiling tile hub POs include the yards' shortfalls" in x
                            for x in ln.suggestion['reasons']))
        self.assertIn('incl. 40 for Eagle (RULES.md 7.9)', ln.route.notes)

    def test_rides_hub_order_added_to_the_hub_po(self):
        """STI: Eagle rides Glenwood's order (HB0036). Glenwood at 12 is above its
        min 10 alone; Eagle needs 14 (1 -> 15), Glenwood drops to -2: it orders
        14 + (30 - 12) = 32. The Eagle line stays a check line (not ordered twice)."""
        ln = line(self.res, GW, 'ES120BR')
        self.assertEqual(ln.suggested, 32)
        self.assertEqual(ln.suggestion['figures']['spoke_shortfalls'], {EA: 14})
        ride = line(self.res, EA, 'ES120BR')
        self.assertTrue(ride.in_check)
        self.assertEqual(ride.route.rides_hub, GW)

    def test_network_check_stays_flagged(self):
        ln = line(self.res, GJ, 'TGRID1')
        self.assertIn(G.NETWORK_CHECK_NOT_BUILT, ln.suggestion['flags'])
        self.assertIn('13-week sales are not in the loaded data', G.NETWORK_CHECK_NOT_BUILT)


class TestNoApprovedMinMax(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = build()

    def test_spoke_without_approved_minmax_adds_nothing_and_is_flagged(self):
        """Glenwood and Durango TACT1 are short with BisTrack min/max but no
        approved override: nothing added for them, each flagged."""
        ln = line(self.res, GJ, 'TACT1')
        self.assertNotIn(GW, ln.suggestion['figures']['spoke_shortfalls'])
        self.assertNotIn(DU, ln.suggestion['figures']['spoke_shortfalls'])
        for yard in (GW, DU):
            flag = next(x for x in ln.suggestion['flags']
                        if x.startswith(f'{yard} shortfall not added'))
            self.assertIn("planner's own min/max is not rebuilt", flag)
            self.assertIn("BisTrack's is not used instead", flag)

    def test_hub_without_approved_minmax_gets_no_number(self):
        r = rules()
        r['minmax_overrides'] = [x for x in r['minmax_overrides']
                                 if not (x['item'] == 'TGRID1' and x['yard'] == GJ)]
        data = datasets()
        s = G.suggest({'item': 'TGRID1', 'yard': GJ, 'kind': 'po', 'run_date': RUN,
                       'sheet_type': 'hub', 'category': 'grid',
                       'spoke_needs': [{'yard': EA, 'qty': 35, 'status': 'suggested'}]},
                      data, r)
        self.assertIsNone(s.qty)
        self.assertNotIn('spoke_shortfalls', s.figures)
        self.assertTrue(any("spokes' shortfalls are not added" in x and 'not rebuilt' in x
                            for x in s.flags))

    def test_spoke_with_no_number_is_not_guessed(self):
        s = G.suggest({'item': 'TGRID1', 'yard': GJ, 'kind': 'po', 'run_date': RUN,
                       'category': 'grid',
                       'spoke_needs': [{'yard': EA, 'qty': None, 'status': 'needs_decision',
                                        'why': 'x', 'no_minmax': True}]},
                      datasets(), rules())
        self.assertEqual(s.qty, 0)   # GJ above its min alone; nothing added for Eagle
        self.assertTrue(any(x.startswith('Eagle shortfall not added') for x in s.flags))


class TestLeftAlone(unittest.TestCase):
    def test_container_items_left_open_rule_conflict(self):
        """CS114: RULES.md 7.5 (GJ min/max covers all yards) vs 7.9: not picked.
        The GJ quantity is unchanged and the line says why."""
        on, off = build(), build(add_spoke_shortfalls=False)
        a, b = line(on, GJ, 'CS114'), line(off, GJ, 'CS114')
        self.assertEqual(a.suggested, b.suggested)
        self.assertNotIn('spoke_shortfalls', a.suggestion['figures'])
        self.assertTrue(any('RULES.md 7.5' in x and 'not picked' in x for x in a.suggestion['flags']))

    def _compare(self, on, off, ignore):
        a, b = all_lines(on), all_lines(off)
        self.assertEqual(set(a) - ignore, set(b) - ignore)
        for k in set(a) - ignore:
            self.assertEqual((a[k].suggested, a[k].in_check), (b[k].suggested, b[k].in_check), k)
        for x, y in zip(on.sheets, off.sheets):
            self.assertEqual(x.key, y.key)
            self.assertEqual(x.blocks, y.blocks)
            # A hub line that now has a number can add a section; no section's block changes.
            self.assertEqual([s['section'] for s in x.sections if s['blocked']],
                             [s['section'] for s in y.sections if s['blocked']])

    def test_hub_block_and_non_hub_quantities_unchanged_on_made_up_data(self):
        on, off = build(), build(add_spoke_shortfalls=False)
        hub_po = {k for k, ln in all_lines(on).items() if ln.suggestion['figures'].get('spoke_shortfalls')}
        self.assertEqual({(k[1], k[2]) for k in hub_po},
                         {(GJ, 'TGRID1'), (GJ, 'TACT1'), (GW, 'ES120BR')})
        hub = next(bs for bs in on.sheets if bs.key == O.HUB_SHEET)
        self.assertEqual([s['section'] for s in hub.sections if s['blocked']], ['hub'])
        self._compare(on, off, hub_po)

    def test_hub_block_and_non_hub_quantities_unchanged_on_weekly_fixture(self):
        with open(WEEKLY) as f:
            data = json.load(f)

        def run(**kw):
            return O.build_order_sheets(S.inputs_from_fixture(data), data['items'], data['run_date'],
                                        BASE_RULES, **kw)
        on, off = run(), run(add_spoke_shortfalls=False)
        hub = next(bs for bs in on.sheets if bs.key == O.HUB_SHEET)
        self.assertEqual([s['section'] for s in hub.sections if s['blocked']], ['hub'])
        hub_po = {k for k, ln in all_lines(on).items() if ln.suggestion['figures'].get('spoke_shortfalls')}
        self._compare(on, off, hub_po)


if __name__ == '__main__':
    unittest.main()
