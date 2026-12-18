"""PR #29: SV 907 fallback routing and Max's rules of 2026-12-17 (rules 2 to 5).

Five areas, one class group each:
1. SV 907 Product Group fallback category routing (planner/sheet.py
   fill_categories_from_sv907, optional_view_rows gate, order_sheets note).
2. Hub rows (rule 3): max - (free + on order + transfers in - transfers out);
   the spokes' shortfalls are never added on top.
3. Skip vs override (rule 4): a permanent skip wins (0/0); a temporary hold
   (skip_type hold, one-time, or the HOLD regex) gives no number and never 0/0.
4. GJ transfers (rule 5): the override / planner min/max wins over SV 893
   (flagged, not stopped), except GJ container items and GJ_BISTRACK_ITEMS,
   which keep BisTrack's GJ min/max.
5. Shared config/packs (rule 2): replaces the pack count when given, empty by
   default; browser-local lead-time and safety-stock overrides stay ignored.

Made-up data only: invented item codes (ZQ...), rule ids (ZT...), product
groups, POs, transfers and quantities. Rows are added to a copy of the real
rules tables so the real tables are never changed. No network.

Run: python3 -m unittest discover -s tests -v
"""
import copy
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from planner import order_sheets as O  # noqa: E402
from planner import planner_minmax as PM  # noqa: E402
from planner import sheet as S  # noqa: E402
from planner import suggest as SG  # noqa: E402

BASE_RULES = S.load_rules()
RUN = '2026-12-17'
GJ, GW, EA, MO = 'Grand Junction', 'Glenwood Springs', 'Eagle', 'Montrose'
FIXTURE_PAGE = os.path.join(ROOT, 'tests', 'fixtures', 'planner_minmax', 'planner_fixture.html')

# Made-up item codes (in no real rules table; checked in TestFixtureSanity).
HUB_ITEM = 'ZQHUB1'
SKIP_ITEM = 'ZQSKP1'
XFER_ITEM = 'ZQXFR1'
CONT_ITEM = 'ZQCNT1'
ONLY_ITEM = 'ZQONL1'
PACK_ITEM = 'ZQPCK1'
MADE_UP = (HUB_ITEM, SKIP_ITEM, XFER_ITEM, CONT_ITEM, ONLY_ITEM, PACK_ITEM)


# Rule rows (made up) and rules copies
# ---------------------------------------------------------------------------

def mm(rid, yard, item, mn, mx):
    return {'rule_id': rid, 'yard': yard, 'item': item, 'min_qty': str(mn), 'max_qty': str(mx),
            'reason': 'made-up test row', 'source_file': '', 'source_ref': '', 'said_by': '',
            'source_date': RUN, 'status': 'active', 'conflict_id': '', 'notes': '',
            'decision_ref': '', 'pending_on': ''}


def skip(rid, yard, item, skip_type='skip', reason='made-up: not stocked here', duration='',
         expires='', pending=''):
    return {'rule_id': rid, 'yard': yard, 'item': item, 'match_type': 'code',
            'skip_type': skip_type, 'reason': reason, 'source_file': '', 'source_ref': '',
            'said_by': '', 'source_date': RUN, 'status': 'active', 'conflict_id': '', 'notes': '',
            'skip_duration': duration, 'expires_on': expires, 'decision_ref': '',
            'pending_on': pending}


def hub(rid, item, source_ref='container_items', hub_yard=GJ):
    return {'rule_id': rid, 'hub_yard': hub_yard, 'item': item, 'match_type': 'code',
            'category': 'made-up container', 'spoke_yards': f'{EA};{GW};{MO}',
            'hub_role': 'hub_buys_for_network', 'buyer': '', 'source_file': '',
            'source_ref': source_ref, 'said_by': '', 'source_date': RUN, 'status': 'active',
            'conflict_id': '', 'notes': '', 'decision_ref': '', 'pending_on': ''}


def pack(rid, item, qty, yard=''):
    return {'rule_id': rid, 'item': item, 'match_type': 'code', 'yard': yard,
            'pack_qty': str(qty), 'pack_unit': 'box', 'pallet_qty': '', 'packs_per_pallet': '',
            'order_by': 'box', 'applies_to': 'po_and_transfer', 'source_file': '',
            'source_ref': '', 'said_by': '', 'source_date': RUN, 'status': 'active',
            'conflict_id': '', 'notes': '', 'decision_ref': '', 'pending_on': ''}


def rules_with(minmax=(), skips=(), hubs=(), packs=()):
    r = copy.deepcopy(BASE_RULES)
    r['minmax_overrides'] = list(r['minmax_overrides']) + list(minmax)
    r['item_skips'] = list(r['item_skips']) + list(skips)
    r['hub_items'] = list(r['hub_items']) + list(hubs)
    r['pack_sizes'] = list(r['pack_sizes']) + list(packs)
    return r


# Datasets (planner/sheet.py DATASETS shapes)
# ---------------------------------------------------------------------------

def data(stock=(), setup=None, open_pos=(), customer=(), transfers=(), sales=None, planner=None):
    """stock: (yard, item, on_hand, allocated); setup / sales None = not loaded;
    planner: (yard, item, min, max, figures) rows of planner_minmax."""
    d = {
        'stock': [{'yard': y, 'item': i, 'on_hand': oh, 'allocated': al} for y, i, oh, al in stock],
        'open_pos': [{'po': po, 'yard': y, 'item': i, 'qty': q} for po, y, i, q in open_pos],
        'customer_po_lines': [{'po': po, 'yard': y, 'item': i, 'qty': q} for po, y, i, q in customer],
        'open_transfers': [{'transfer': t, 'item': i, 'from': f, 'to': to, 'qty': q}
                           for t, i, f, to, q in transfers],
        'open_sos': [],
    }
    if setup is not None:
        d['setup'] = [{'yard': y, 'item': i, 'stocked': 'Y', 'min': mn, 'max': mx}
                      for y, i, mn, mx in setup]
    if sales is not None:
        d['sales_12m'] = [{'yard': y, 'item': i, 'sold_12m': q} for y, i, q in sales]
    if planner is not None:
        d['planner_minmax'] = [{'yard': y, 'item': i, 'min': mn, 'max': mx, 'stock': True,
                                'source': 'planner', 'figures': dict(f or {})}
                               for y, i, mn, mx, f in planner]
    return d


def po(item, yard, d, rules, **kw):
    return SG.suggest({'item': item, 'yard': yard, 'kind': 'po', 'run_date': RUN, **kw}, d, rules)


def xfer(item, frm, to, d, rules):
    return SG.suggest({'item': item, 'yard': to, 'from_yard': frm, 'kind': 'transfer',
                       'run_date': RUN}, d, rules)


def has(texts, part):
    return any(part in t for t in texts)


class TestFixtureSanity(unittest.TestCase):
    """The made-up codes are in no real rules table, so only the rows added here apply."""

    def test_made_up_codes_are_in_no_rules_table(self):
        for table, rows in BASE_RULES.items():
            for row in rows:
                for code in MADE_UP:
                    self.assertNotEqual(row.get('item'), code, (table, row.get('rule_id')))

    def test_made_up_item_with_no_rules_has_no_number(self):
        s = po(HUB_ITEM, GJ, data(stock=[(GJ, HUB_ITEM, 0, 0)]), BASE_RULES)
        self.assertIsNone(s.qty)


# 1. SV 907 Product Group fallback routing
# ---------------------------------------------------------------------------

def item(category='', group='', hub_group='', **kw):
    d = {'description': 'made-up item', 'vendor': 'TEST VENDOR'}
    if category:
        d['category'] = category
    if hub_group:
        d['hub_group'] = hub_group
    if group:
        d['product_group'] = group
    d.update(kw)
    return d


class TestSv907FallbackRouting(unittest.TestCase):

    def test_pure_group_routes_automatically(self):
        items = {'ZQK1': item('jt', 'Test Group Pure'), 'ZQK2': item('jt', ' test group pure '),
                 'ZQU1': item('', 'TEST GROUP PURE')}
        out, c = S.fill_categories_from_sv907(items)
        self.assertEqual(out['ZQU1']['category'], 'jt')
        self.assertEqual(out['ZQU1']['category_source'], S.SV907_CATEGORY_SOURCE)
        self.assertEqual((c['groups_pure'], c['groups_split'], c['routed_pure_group']), (1, 0, 1))
        self.assertEqual(c['known_items_with_group'], 2)
        self.assertEqual(c['uncategorized_with_group'], 1)

    def test_pure_hub_group_fills_hub_group_too(self):
        items = {'ZQK1': item('hub', 'Test Grid Group', hub_group='grid'),
                 'ZQU1': item('', 'Test Grid Group')}
        out, c = S.fill_categories_from_sv907(items)
        self.assertEqual((out['ZQU1']['category'], out['ZQU1']['hub_group']), ('hub', 'grid'))
        self.assertEqual(c['routed_pure_group'], 1)

    def test_hub_category_with_other_hub_group_makes_the_group_split(self):
        items = {'ZQK1': item('hub', 'Test Hub Group', hub_group='grid'),
                 'ZQK2': item('hub', 'Test Hub Group', hub_group='ACT'),
                 'ZQU1': item('', 'Test Hub Group')}
        out, c = S.fill_categories_from_sv907(items)
        self.assertNotIn('category', out['ZQU1'])
        self.assertEqual((c['groups_split'], c['left_split_group']), (1, 1))

    def test_split_group_stays_unrouted(self):
        items = {'ZQK1': item('jt', 'Test Group Split'), 'ZQK2': item('board', 'Test Group Split'),
                 'ZQU1': item('', 'Test Group Split')}
        out, c = S.fill_categories_from_sv907(items)
        self.assertNotIn('category', out['ZQU1'])
        self.assertNotIn('category_source', out['ZQU1'])
        self.assertEqual((c['groups_split'], c['left_split_group'], c['routed_pure_group']),
                         (1, 1, 0))

    def test_unknown_group_stays_unrouted(self):
        items = {'ZQK1': item('jt', 'Test Group Known'), 'ZQU1': item('', 'Test Group Nobody Has')}
        out, c = S.fill_categories_from_sv907(items)
        self.assertNotIn('category', out['ZQU1'])
        self.assertEqual((c['left_unknown_group'], c['routed_pure_group']), (1, 0))

    def test_unknown_routing_key_does_not_build_the_lookup(self):
        # 'hub' with no hub_group and a category outside gen.py cat() are not routing keys.
        items = {'ZQK1': item('hub', 'Test Group Odd'), 'ZQK2': item('not-a-cat', 'Test Group Odd'),
                 'ZQU1': item('', 'Test Group Odd')}
        out, c = S.fill_categories_from_sv907(items)
        self.assertNotIn('category', out['ZQU1'])
        self.assertEqual((c['known_items_with_group'], c['left_unknown_group']), (0, 1))

    def test_planner_category_stays_primary(self):
        # An item that already has a category (planner.html / explicit input) is never re-routed.
        items = {'ZQK1': item('jt', 'Test Group Pure'), 'ZQK2': item('jt', 'Test Group Pure'),
                 'ZQP1': item('steel', 'Test Group Other'),
                 'ZQP2': item('board', 'Test Group Pure', hub_group='')}
        out, c = S.fill_categories_from_sv907(items)
        self.assertEqual(out['ZQP1']['category'], 'steel')
        self.assertEqual(out['ZQP2']['category'], 'board')
        for code in items:
            self.assertNotIn('category_source', out[code])
        self.assertEqual(c['uncategorized_with_group'], 0)

    def test_no_group_is_left_alone_and_input_not_changed(self):
        items = {'ZQK1': item('jt', 'Test Group Pure'), 'ZQU1': item('', '')}
        before = copy.deepcopy(items)
        out, c = S.fill_categories_from_sv907(items)
        self.assertEqual(items, before)
        self.assertNotIn('category', out['ZQU1'])
        self.assertEqual(c['uncategorized_with_group'], 0)

    def test_counts_only(self):
        items = {'ZQK1': item('jt', 'Test Group Pure'), 'ZQU1': item('', 'Test Group Pure')}
        _out, c = S.fill_categories_from_sv907(items)
        self.assertTrue(all(isinstance(v, int) for v in c.values()))
        text = repr(c)
        for word in ('ZQK1', 'ZQU1', 'Test Group'):
            self.assertNotIn(word, text)


NIGHT_ID = 41
NIGHT = [{'id': NIGHT_ID, 'status': 'passed'}]


def r907(n, code, group):
    return {'night_id': NIGHT_ID, 'row_num': n, 'data': {
        'ProductID': str(5000 + n), 'Product Code': code, 'Description': 'made-up description',
        'Product Group ID': '9', 'Product Group': group, 'Group L1 ID': '1', 'Group L1': 'Test L1',
        'Group L2 ID': '2', 'Group L2': 'Test L2', 'Group L3 ID': '3', 'Group L3': 'Test L3',
        'Product Type Code': 'S', 'Product Type': 'Stock', 'Special zz': 'N',
        'Product Deleted': 'N'}}


class TestSv907GateThenFallback(unittest.TestCase):
    """The fallback sees a 907 group only when optional_view_rows() accepted the night."""

    ROWS = [r907(1, 'ZQK1', 'Test Group Gate'), r907(2, 'ZQU1', 'Test Group Gate')]
    ITEMS = {'ZQK1': item('jt'), 'ZQU1': item('')}

    def run_gate(self, load_log):
        notes = []
        items, _c = S.items_from_sv907(NIGHT, {907: self.ROWS}, self.ITEMS, load_log, notes)
        out, counts = S.fill_categories_from_sv907(items)
        return out, counts, notes

    def test_passing_load_routes_the_pure_group(self):
        log = [{'night_id': NIGHT_ID, 'smartview_id': 907, 'status': 'pass', 'row_count': 2}]
        out, c, _notes = self.run_gate(log)
        self.assertEqual(out['ZQU1']['category'], 'jt')
        self.assertEqual(c['routed_pure_group'], 1)

    def test_failed_load_is_not_used(self):
        log = [{'night_id': NIGHT_ID, 'smartview_id': 907, 'status': 'fail', 'row_count': 2}]
        out, c, notes = self.run_gate(log)
        self.assertNotIn('category', out['ZQU1'])
        self.assertEqual((c['uncategorized_with_group'], c['routed_pure_group']), (0, 0))
        self.assertTrue(has(notes, 'failed'))

    def test_row_count_mismatch_is_not_used(self):
        log = [{'night_id': NIGHT_ID, 'smartview_id': 907, 'status': 'pass', 'row_count': 3}]
        out, c, notes = self.run_gate(log)
        self.assertNotIn('category', out['ZQU1'])
        self.assertEqual(c['routed_pure_group'], 0)
        self.assertTrue(has(notes, 'row_count'))

    def test_no_load_log_row_is_not_used(self):
        out, c, notes = self.run_gate([])
        self.assertNotIn('category', out['ZQU1'])
        self.assertEqual(c['routed_pure_group'], 0)
        self.assertTrue(has(notes, 'no load_log row'))


class TestSv907RoutingOnSheets(unittest.TestCase):
    """A fallback-routed line leaves the Unrouted file and carries the check note."""

    def build(self, items):
        rules = rules_with(minmax=[mm('ZT0001', EA, 'ZQU1', 10, 40), mm('ZT0002', EA, 'ZQU2', 10, 40)])
        ds = data(stock=[(EA, 'ZQU1', 0, 0), (EA, 'ZQU2', 0, 0)],
                  setup=[(EA, 'ZQU1', 10, 40), (EA, 'ZQU2', 10, 40)],
                  sales=[(EA, 'ZQU1', 120), (EA, 'ZQU2', 120)])
        ds['receipt_costs'] = []
        res = O.build_order_sheets(S.inputs_from_fixture({'source': 'fixture pr29', 'datasets': ds}),
                                   items, RUN, rules)
        return {ln.item: (bs.key, ln) for bs in res.sheets for ln in bs.lines()}

    def test_pure_routed_vs_split_unrouted(self):
        items = {'ZQK1': item('fast', 'Test Group Pure'), 'ZQU1': item('', 'Test Group Pure'),
                 'ZQK2': item('fast', 'Test Group Split'), 'ZQK3': item('jt', 'Test Group Split'),
                 'ZQU2': item('', 'Test Group Split')}
        filled, _c = S.fill_categories_from_sv907(items)
        lines = self.build(filled)
        key1, ln1 = lines['ZQU1']
        self.assertNotEqual(key1, O.UNROUTED)
        self.assertIn(S.SV907_CATEGORY_NOTE, ln1.route.notes)
        key2, ln2 = lines['ZQU2']
        self.assertEqual(key2, O.UNROUTED)
        self.assertNotIn(S.SV907_CATEGORY_NOTE, ln2.route.notes)

    def test_without_fallback_both_stay_unrouted(self):
        items = {'ZQU1': item('', 'Test Group Pure'), 'ZQU2': item('', 'Test Group Split')}
        lines = self.build(items)
        self.assertEqual(lines['ZQU1'][0], O.UNROUTED)
        self.assertEqual(lines['ZQU2'][0], O.UNROUTED)


# 2. Hub rows (Max 2026-12-17, rule 3)
# ---------------------------------------------------------------------------

class TestHubRowFormula(unittest.TestCase):
    """max - (free + on order + transfers in - transfers out); spokes never added."""

    RULES = rules_with(minmax=[mm('ZT0101', GJ, HUB_ITEM, 100, 200),
                               mm('ZT0102', EA, HUB_ITEM, 10, 40),
                               mm('ZT0103', MO, HUB_ITEM, 10, 30)])

    def hub_po(self, on_hand=70, allocated=10, open_po=20, customer=5, t_in=10, t_out=30,
               spoke_stock=0, spokes=(EA, MO)):
        transfers = [('X-Z1', HUB_ITEM, GW, GJ, t_in), ('X-Z2', HUB_ITEM, GJ, EA, t_out)]
        d = data(stock=[(GJ, HUB_ITEM, on_hand, allocated), (EA, HUB_ITEM, spoke_stock, 0),
                        (MO, HUB_ITEM, spoke_stock, 0)],
                 setup=[(GJ, HUB_ITEM, 100, 200)],
                 open_pos=[('P-Z1', GJ, HUB_ITEM, open_po)],
                 customer=[('P-Z1', GJ, HUB_ITEM, customer)] if customer else [],
                 transfers=transfers, sales=[(GJ, HUB_ITEM, 900)])
        kw = {'hub_spokes': list(spokes)} if spokes is not None else {}
        return po(HUB_ITEM, GJ, d, self.RULES, **kw)

    def test_formula(self):
        s = self.hub_po()
        f = s.figures
        # free 60 + on order 15 (20 - 5 customer) + transfers in 10 = 85; minus out 30 = 55.
        self.assertEqual((f['free'], f['on_order'], f['transfers_in']), (60, 15, 10))
        self.assertEqual(f['position'], 85)
        self.assertEqual(f['transfers_out'], 30)
        self.assertEqual(f['position_after_transfers'], 55)
        self.assertEqual((s.qty, s.status), (145, 'suggested'))   # 200 - 55
        self.assertTrue(has(s.reasons, "the spokes' shortfalls are not added on top"))

    def test_spoke_shortfalls_never_added(self):
        short = self.hub_po(spoke_stock=0)
        full = self.hub_po(spoke_stock=40)
        self.assertEqual(short.qty, full.qty)
        self.assertNotIn('spoke_shortfalls', short.figures)
        self.assertNotIn('spoke_total', short.figures)
        self.assertFalse(has(short.flags, 'question for Max'))

    def test_hub_covers_from_stock_when_above_min_after_transfers(self):
        s = self.hub_po(on_hand=160, allocated=0, open_po=0, customer=0, t_in=0, t_out=30)
        self.assertEqual(s.figures['position_after_transfers'], 130)
        self.assertEqual((s.qty, s.status), (0, 'zero'))

    def test_transfers_out_can_tip_the_hub_to_min(self):
        # 130 without transfers out is above min; 30 out leaves exactly min 100: order to max.
        s = self.hub_po(on_hand=130, allocated=0, open_po=0, customer=0, t_in=0, t_out=30)
        self.assertEqual(s.figures['position_after_transfers'], 100)
        self.assertEqual(s.qty, 100)

    def test_planner_hub_role_is_a_hub_row_without_spokes(self):
        rules = rules_with()
        d = data(stock=[(GJ, HUB_ITEM, 130, 0)], setup=[(GJ, HUB_ITEM, 100, 200)],
                 transfers=[('X-Z3', HUB_ITEM, GJ, EA, 30)], sales=[(GJ, HUB_ITEM, 900)],
                 planner=[(GJ, HUB_ITEM, 100, 200, {'role': 'hub'})])
        s = po(HUB_ITEM, GJ, d, rules)
        self.assertEqual(s.figures['transfers_out'], 30)
        self.assertEqual(s.qty, 100)

    def test_not_a_hub_row_ignores_transfers_out(self):
        s = self.hub_po(on_hand=130, allocated=0, open_po=0, customer=0, t_in=0, t_out=30,
                        spokes=None)
        self.assertNotIn('transfers_out', s.figures)
        self.assertEqual((s.qty, s.status), (0, 'zero'))   # 130 > min 100

    def test_spoke_note_no_longer_used(self):
        # The old spoke_needs / spoke_note request keys are gone: they change nothing.
        base = self.hub_po()
        d = data(stock=[(GJ, HUB_ITEM, 70, 10)], setup=[(GJ, HUB_ITEM, 100, 200)],
                 open_pos=[('P-Z1', GJ, HUB_ITEM, 20)], customer=[('P-Z1', GJ, HUB_ITEM, 5)],
                 transfers=[('X-Z1', HUB_ITEM, GW, GJ, 10), ('X-Z2', HUB_ITEM, GJ, EA, 30)],
                 sales=[(GJ, HUB_ITEM, 900)])
        s = po(HUB_ITEM, GJ, d, self.RULES, hub_spokes=[EA, MO],
               spoke_needs=[{'yard': EA, 'qty': 99}], spoke_note='made-up note')
        self.assertEqual(s.qty, base.qty)
        self.assertFalse(has(s.flags, 'made-up note'))
        self.assertFalse(hasattr(SG, 'spoke_need'))


# 3. Skip vs override (Max 2026-12-17, rule 4)
# ---------------------------------------------------------------------------

class TestSkipVsOverride(unittest.TestCase):

    MM = mm('ZT0201', GJ, SKIP_ITEM, 10, 40)

    def run_skip(self, *skips, run_date=RUN):
        rules = rules_with(minmax=[self.MM], skips=skips)
        d = data(stock=[(GJ, SKIP_ITEM, 0, 0)], setup=[(GJ, SKIP_ITEM, 10, 40)],
                 sales=[(GJ, SKIP_ITEM, 200)])
        return SG.suggest({'item': SKIP_ITEM, 'yard': GJ, 'kind': 'po', 'run_date': run_date},
                          d, rules)

    def test_no_skip_baseline_orders_to_max(self):
        s = self.run_skip()
        self.assertEqual((s.qty, s.status), (40, 'suggested'))

    def test_permanent_skip_wins_over_nonzero_override(self):
        for dur in ('permanent', ''):
            with self.subTest(duration=dur):
                s = self.run_skip(skip('ZT0202', GJ, SKIP_ITEM, duration=dur))
                self.assertEqual((s.qty, s.status), (0, 'zero'))
                self.assertIn('ZT0202', s.rule_ids)
                self.assertTrue(has(s.flags, 'wins over the active min/max override'))
                self.assertNotIn('skip_vs_override', s.decisions)

    def test_skip_vs_override_is_no_longer_an_open_decision(self):
        self.assertNotIn('skip_vs_override', SG.OPEN_DECISIONS)

    def test_hold_type_gives_no_number_and_keeps_minmax(self):
        s = self.run_skip(skip('ZT0203', GJ, SKIP_ITEM, skip_type='hold', duration='one_time',
                               pending='made-up: end date'))
        self.assertIsNone(s.qty)
        self.assertEqual(s.status, 'hold')
        self.assertTrue(has(s.open, 'min/max is not set to 0/0'))
        self.assertTrue(has(s.open, 'no date (flagged)'))
        self.assertTrue(has(s.flags, 'ZT0203 waits on'))
        self.assertEqual(s.decisions, [])

    def test_hold_regex_on_a_skip_gives_a_hold_not_zero(self):
        s = self.run_skip(skip('ZT0204', GJ, SKIP_ITEM, reason='made-up: can wait, off this truck'))
        self.assertIsNone(s.qty)
        self.assertEqual(s.status, 'hold')
        self.assertTrue(has(s.open, 'min/max is not set to 0/0'))

    def test_hold_regex_words(self):
        for reason in ('on hold for the season', 'paused by buyer', 'can wait', 'until spring',
                       'skip for now', 'leave it alone', 'leave this one alone', 'code question'):
            with self.subTest(reason=reason):
                self.assertTrue(SG.is_temporary_hold(skip('ZT0', GJ, SKIP_ITEM, reason=reason)))
        for reason in ('discontinued', 'not stocked here', 'sell down to zero'):
            with self.subTest(reason=reason):
                self.assertFalse(SG.is_temporary_hold(skip('ZT0', GJ, SKIP_ITEM, reason=reason)))

    def test_permanent_duration_overrides_the_hold_regex(self):
        row = skip('ZT0205', GJ, SKIP_ITEM, reason='made-up: on hold', duration='permanent')
        self.assertFalse(SG.is_temporary_hold(row))
        s = self.run_skip(row)
        self.assertEqual((s.qty, s.status), (0, 'zero'))

    def test_hold_type_and_one_time_are_holds(self):
        self.assertTrue(SG.is_temporary_hold(skip('ZT0', GJ, SKIP_ITEM, skip_type='hold')))
        self.assertTrue(SG.is_temporary_hold(skip('ZT0', GJ, SKIP_ITEM, duration='one_time')))

    def test_expired_one_time_hold_is_ignored(self):
        s = self.run_skip(skip('ZT0206', GJ, SKIP_ITEM, skip_type='hold', duration='one_time',
                               expires='2026-12-01'))
        self.assertEqual((s.qty, s.status), (40, 'suggested'))
        self.assertIn('ZT0201', s.rule_ids)

    def test_unexpired_one_time_hold_waits_for_its_date(self):
        s = self.run_skip(skip('ZT0207', GJ, SKIP_ITEM, skip_type='hold', duration='one_time',
                               expires='2027-01-15'))
        self.assertEqual(s.status, 'hold')
        self.assertTrue(has(s.open, 'until 2027-01-15'))

    def test_permanent_skip_wins_over_a_hold_on_the_same_line(self):
        s = self.run_skip(skip('ZT0208', GJ, SKIP_ITEM, skip_type='hold', duration='one_time'),
                          skip('ZT0209', GJ, SKIP_ITEM, duration='permanent'))
        self.assertEqual((s.qty, s.status), (0, 'zero'))
        self.assertTrue(has(s.flags, 'ZT0208 (temporary hold) also covers'))
        self.assertTrue(has(s.flags, 'the permanent skip ZT0209 wins'))


# 4. GJ transfers (Max 2026-12-17, rule 5)
# ---------------------------------------------------------------------------

class TestGjTransferMinmaxSource(unittest.TestCase):

    def xfer_data(self, item, frm=GJ, setup=True, planner=None):
        # Override / planner: EA 10/40, sender 50/100. SV 893: EA 5/20, sender 60/120.
        return data(stock=[(frm, item, 200, 0), (EA, item, 0, 0)],
                    setup=[(EA, item, 5, 20), (frm, item, 60, 120)] if setup else None,
                    sales=[(EA, item, 300), (frm, item, 900)], planner=planner)

    def override_rules(self, item, frm=GJ, hubs=()):
        return rules_with(minmax=[mm('ZT0301', EA, item, 10, 40), mm('ZT0302', frm, item, 50, 100)],
                          hubs=hubs)

    def test_override_wins_on_gj_transfer_flagged_not_stopped(self):
        s = xfer(XFER_ITEM, GJ, EA, self.xfer_data(XFER_ITEM), self.override_rules(XFER_ITEM))
        self.assertEqual(s.status, 'suggested')
        self.assertEqual(s.qty, 40)   # EA up to its override max 40; GJ spare 150 above min 50
        self.assertNotIn('transfer_minmax_override_vs_bistrack', s.decisions)
        self.assertTrue(has(s.flags, 'on a Grand Junction transfer ZT0301 wins'))
        self.assertTrue(has(s.flags, 'on a Grand Junction transfer ZT0302 wins'))
        self.assertIn('ZT0301', s.rule_ids)
        self.assertIn('ZT0302', s.rule_ids)
        self.assertNotIn(SG.BISTRACK_SOURCE, s.rule_ids)

    def test_planner_wins_on_gj_transfer(self):
        planner = [(EA, XFER_ITEM, 10, 40, {}), (GJ, XFER_ITEM, 50, 100, {})]
        s = xfer(XFER_ITEM, GJ, EA, self.xfer_data(XFER_ITEM, planner=planner), rules_with())
        self.assertEqual((s.qty, s.status), (40, 'suggested'))
        self.assertTrue(has(s.flags, 'on a Grand Junction transfer the planner.html min/max wins'))

    def test_gj_transfer_without_sv893_is_flagged_not_stopped(self):
        s = xfer(XFER_ITEM, GJ, EA, self.xfer_data(XFER_ITEM, setup=False),
                 self.override_rules(XFER_ITEM))
        self.assertEqual(s.status, 'suggested')
        self.assertTrue(has(s.flags, 'SV 893 min/max not loaded; on a Grand Junction transfer'))

    def test_other_sender_is_still_the_open_decision(self):
        s = xfer(XFER_ITEM, GW, EA, self.xfer_data(XFER_ITEM, frm=GW),
                 self.override_rules(XFER_ITEM, frm=GW))
        self.assertIsNone(s.qty)
        self.assertEqual(s.status, 'needs_decision')
        self.assertIn('transfer_minmax_override_vs_bistrack', s.decisions)

    def test_container_item_keeps_bistrack_minmax_at_gj(self):
        rules = self.override_rules(CONT_ITEM, hubs=[hub('ZT0303', CONT_ITEM)])
        self.assertEqual(SG.gj_keeps_bistrack(rules, CONT_ITEM), ['ZT0303'])
        s = xfer(CONT_ITEM, GJ, EA, self.xfer_data(CONT_ITEM), rules)
        self.assertEqual(s.status, 'suggested')
        self.assertIn(SG.BISTRACK_SOURCE, s.rule_ids)
        self.assertEqual(s.figures['bistrack_minmax'], {GJ: [60, 120]})
        self.assertTrue(has(s.flags, 'ZT0302 is 50/100, BisTrack (SV 893) shows 60/120; BisTrack '
                                     'is used on this GJ transfer'))
        # The receiving yard is not an exception: EA's override still wins, flagged.
        self.assertIn('ZT0301', s.rule_ids)
        self.assertTrue(has(s.flags, 'on a Grand Junction transfer ZT0301 wins'))

    def test_container_item_without_sv893_stops(self):
        rules = self.override_rules(CONT_ITEM, hubs=[hub('ZT0304', CONT_ITEM)])
        s = xfer(CONT_ITEM, GJ, EA, self.xfer_data(CONT_ITEM, setup=False), rules)
        self.assertIsNone(s.qty)
        self.assertEqual(s.status, 'needs_data')
        self.assertIn('missing_data', s.decisions)

    def test_hub_row_with_other_source_ref_is_not_an_exception(self):
        rules = self.override_rules(XFER_ITEM, hubs=[hub('ZT0305', XFER_ITEM, source_ref='other_ref')])
        self.assertEqual(SG.gj_keeps_bistrack(rules, XFER_ITEM), [])
        s = xfer(XFER_ITEM, GJ, EA, self.xfer_data(XFER_ITEM), rules)
        self.assertNotIn(SG.BISTRACK_SOURCE, s.rule_ids)

    def test_container_exception_is_only_on_gj_transfers(self):
        # The same item bought on a PO at GJ uses the override, as before (flag only).
        rules = self.override_rules(CONT_ITEM, hubs=[hub('ZT0306', CONT_ITEM)])
        d = data(stock=[(GJ, CONT_ITEM, 0, 0)], setup=[(GJ, CONT_ITEM, 60, 120)],
                 sales=[(GJ, CONT_ITEM, 900)])
        s = po(CONT_ITEM, GJ, d, rules)
        self.assertIn('ZT0302', s.rule_ids)
        self.assertNotIn(SG.BISTRACK_SOURCE, s.rule_ids)

    def test_named_item_list_keeps_bistrack(self):
        # GJ_BISTRACK_ITEMS (the named item rule) works for any code in it, matched without
        # case; a made-up code is patched in (the real entry is pinned in test_max_rules_1217.py).
        self.assertTrue(SG.GJ_BISTRACK_ITEMS)
        self.assertEqual(SG.gj_keeps_bistrack(rules_with(), XFER_ITEM), [])
        rules = self.override_rules(XFER_ITEM)
        with mock.patch.object(SG, 'GJ_BISTRACK_ITEMS', (XFER_ITEM.lower(),)):
            self.assertEqual(len(SG.gj_keeps_bistrack(rules, XFER_ITEM)), 1)
            s = xfer(XFER_ITEM, GJ, EA, self.xfer_data(XFER_ITEM), rules)
        self.assertIn(SG.BISTRACK_SOURCE, s.rule_ids)
        self.assertEqual(s.figures['bistrack_minmax'], {GJ: [60, 120]})

    def test_container_refs_are_shared_with_order_sheets(self):
        self.assertEqual(O.HUB_MINMAX_COVERS_ALL_YARDS, SG.GJ_BISTRACK_SOURCE_REFS)
        self.assertIn('container_items', SG.GJ_BISTRACK_SOURCE_REFS)


# 5. Shared config/packs (Max 2026-12-17, rule 2)
# ---------------------------------------------------------------------------

class TestParsePacks(unittest.TestCase):

    def test_defaults_to_empty(self):
        for doc in (None, {}, {'rows': {}}):
            with self.subTest(doc=doc):
                rep = {}
                self.assertEqual(PM.parse_packs(doc, rep), {})
                self.assertEqual(rep.get('packs_ignored'), 0)

    def test_valid_counts_kept_invalid_ignored(self):
        doc = {'rows': {f'{EA}|ZQA': {'q': 12, 'by': 'someone', 'at': 'sometime'},
                        f'{EA}|ZQB': {'q': '6'}, f'{EA}|ZQC': {'q': 2.5},
                        f'{EA}|ZQD': {'q': 0}, f'{EA}|ZQE': {'q': -3}, f'{EA}|ZQF': {'q': 'abc'},
                        f'{EA}|ZQG': {'q': True}, f'{EA}|ZQH': {}}}
        rep = {}
        out = PM.parse_packs(doc, rep)
        self.assertEqual(out, {f'{EA}|ZQA': 12, f'{EA}|ZQB': 6, f'{EA}|ZQC': 2.5})
        self.assertEqual((rep['packs_given'], rep['packs_ignored']), (8, 5))

    def test_rows_map_alone_is_accepted(self):
        self.assertEqual(PM.parse_packs({f'{GJ}|ZQA': {'q': 4}}), {f'{GJ}|ZQA': 4})

    def test_bad_shape_fails_loudly(self):
        with self.assertRaises(PM.PlannerPageError):
            PM.parse_packs({'rows': ['not', 'a', 'map']})


class TestComputeWithPacks(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.page = PM.load_planner_page(FIXTURE_PAGE)
        cls.base = PM.compute(cls.page)

    def test_no_packs_is_the_default(self):
        self.assertTrue(all(pr.pack_set is None for pr in self.base.values()))
        empty = PM.compute(self.page, packs={})
        self.assertEqual({k: (p.min, p.max) for k, p in empty.items()},
                         {k: (p.min, p.max) for k, p in self.base.items()})

    def test_pack_replaces_the_page_pack(self):
        packs = {f'{GJ}|ZPL1': 7, f'{GJ}|ZPK2': 24, f'{GJ}|ZDW12': 30, f'{GJ}|ZS362-10': 40,
                 f'{GJ}|ZQNOPAGEROW': 5}
        rep = {}
        out = PM.compute(self.page, packs=packs, report=rep)
        units = {c: (out[(GJ, c)].pack_set, out[(GJ, c)].pack_unit)
                 for c in ('ZPL1', 'ZPK2', 'ZDW12', 'ZS362-10')}
        self.assertEqual(units, {'ZPL1': (7, 'pack'), 'ZPK2': (24, 'pallet'), 'ZDW12': (30, 'bunk'),
                                 'ZS362-10': (40, 'lift')})
        self.assertEqual((rep['pack_rows_changed'], rep['packs_unmatched']), (4, 1))
        # Other yards' rows of the same code are not touched.
        self.assertIsNone(out[(MO, 'ZS362-10')].pack_set)

    def test_engine_rows_steel_gets_lift_no_half(self):
        rows, _s = PM.engine_rows(self.page, packs={f'{GJ}|ZS362-10': 40})
        r = next(x for x in rows if x.get('y') == GJ and x.get('c') == 'ZS362-10')
        self.assertEqual((r['lift'], r['half'], r['liftSrc']), (40, [], 'set in planner'))
        self.assertIsNone(self.page.data['rows'][0].get('pkSet'))   # the page is not changed

    def test_browser_local_overrides_stay_ignored(self):
        # Lead-time overrides (S.ovr) and hand-set safety stock (S.ssItem) are per browser:
        # empty in the defaults, and keys beside 'rows' in a packs document are not read.
        self.assertEqual(PM.DEFAULTS['ovr'], {})
        self.assertEqual(PM.DEFAULTS['ssItem'], {})
        doc = {'rows': {f'{GJ}|ZPL1': {'q': 7}},
               'ovr': {'ZETA': 99}, 'ssItem': {f'{GJ}|ZPL1': 500}}
        packs = PM.parse_packs(doc)
        self.assertEqual(packs, {f'{GJ}|ZPL1': 7})
        a = PM.compute(self.page, packs=packs)
        b = PM.compute(self.page, packs={f'{GJ}|ZPL1': 7})
        self.assertEqual({k: (p.min, p.max, p.ss, p.Lm) for k, p in a.items()},
                         {k: (p.min, p.max, p.ss, p.Lm) for k, p in b.items()})
        self.assertEqual((a[(GJ, 'ZPL1')].ss, a[(GJ, 'ZPL1')].Lm),
                         (self.base[(GJ, 'ZPL1')].ss, self.base[(GJ, 'ZPL1')].Lm))

    def test_planner_dataset_carries_pack_only_when_set(self):
        out = PM.compute(self.page, packs={f'{GJ}|ZPL1': 7})
        rows = PM.planner_dataset(out)
        zpl = next(r for r in rows if r['yard'] == GJ and r['item'] == 'ZPL1')
        self.assertEqual((zpl['figures']['pack_set'], zpl['figures']['pack_unit']), (7, 'pack'))
        other = next(r for r in rows if r['yard'] == GJ and r['item'] == 'ZPK2')
        self.assertNotIn('pack_set', other['figures'])


class TestSuggestWithPlannerPack(unittest.TestCase):

    def run_po(self, figures, packs=()):
        # EA 10/50, 5 on hand: raw need 45.
        d = data(stock=[(EA, PACK_ITEM, 5, 0)], setup=[(EA, PACK_ITEM, 10, 50)],
                 sales=[(EA, PACK_ITEM, 200)], planner=[(EA, PACK_ITEM, 10, 50, figures)])
        return po(PACK_ITEM, EA, d, rules_with(packs=packs))

    def test_no_pack_set_orders_the_raw_need(self):
        s = self.run_po({})
        self.assertEqual(s.qty, 45)
        self.assertNotIn(SG.PLANNER_PACK, s.rule_ids)

    def test_pack_set_rounds_to_whole_packs(self):
        s = self.run_po({'pack_set': 12, 'pack_unit': 'box'})
        self.assertIn(SG.PLANNER_PACK, s.rule_ids)
        self.assertTrue(has(s.reasons, 'pack of 12 (box) set in planner.html for everyone'))
        self.assertEqual((s.qty, s.status), (48, 'suggested'))   # 45 up to 4 packs of 12

    def test_bad_pack_set_is_ignored(self):
        for bad in (0, -4, True, 'twelve', None):
            with self.subTest(pack_set=bad):
                s = self.run_po({'pack_set': bad})
                self.assertNotIn(SG.PLANNER_PACK, s.rule_ids)
                self.assertEqual(s.qty, 45)

    def test_pack_sizes_row_that_disagrees_is_a_named_conflict(self):
        s = self.run_po({'pack_set': 12, 'pack_unit': 'box'}, packs=[pack('ZT0501', PACK_ITEM, 10)])
        self.assertIsNone(s.qty)
        self.assertEqual(s.status, 'needs_decision')
        self.assertIn('pack_rules_disagree', s.decisions)

    def test_pack_sizes_row_that_agrees_is_used(self):
        s = self.run_po({'pack_set': 10, 'pack_unit': 'box'}, packs=[pack('ZT0502', PACK_ITEM, 10)])
        self.assertIn('ZT0502', s.rule_ids)
        self.assertNotIn(SG.PLANNER_PACK, s.rule_ids)
        self.assertEqual(s.qty, 50)

    def test_transfers_do_not_use_the_planner_pack(self):
        planner = [(EA, PACK_ITEM, 10, 50, {'pack_set': 12, 'pack_unit': 'box'}),
                   (GJ, PACK_ITEM, 50, 100, {})]
        d = data(stock=[(GJ, PACK_ITEM, 200, 0), (EA, PACK_ITEM, 5, 0)],
                 setup=[(EA, PACK_ITEM, 10, 50), (GJ, PACK_ITEM, 50, 100)],
                 sales=[(EA, PACK_ITEM, 200), (GJ, PACK_ITEM, 900)], planner=planner)
        s = xfer(PACK_ITEM, GJ, EA, d, rules_with())
        self.assertNotIn(SG.PLANNER_PACK, s.rule_ids)
        self.assertEqual(s.qty, 45)


if __name__ == '__main__':
    unittest.main()
