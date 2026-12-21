"""PR #40 (2026-12-21): the check gate after Max's order sheet review.

1. Vendor minimums are grouped per (rule, yard, buyer sheet): each buyer places
   their own PO and each sheet's check_vendor_minimum sees only its own lines,
   so a vendor split over two sheets at one yard is held on each sheet that is
   under the minimum (never "neither held nor allowed"). Unconfirmed groups
   are held too. Hold and Check lines never reach the blocking check; a ready
   group under its minimum still blocks.
2. Split hub workbooks: each checks only its own GJ hub defaults (insulation
   vs ACT / grid and the rest); together they cover every one.
3. Items stocked at one yard (hub_items stocked_at_one_yard) stay 0/0 at the
   hub whatever the history says (the HB0048 / HB0049 GJ guardrail).
4. Full truck in bunks (VM0036): qty / the item's bunk size, any mix.

Everything here is made up: ZQ- item codes, TSTVEND suppliers, synthetic rule
rows (HBZQ / MMZQ / PKZQ / VMZQ) and costs. Yard names are the planner's yards
(the routing rules need them). No network.
Run: python3 -m unittest discover -s tests -v
"""
import copy
import csv
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, 'tests')
for p in (ROOT, TESTS):
    if p not in sys.path:
        sys.path.insert(0, p)

from planner import checks as C  # noqa: E402
from planner import order_sheets as O  # noqa: E402
from planner import planner_minmax as PM  # noqa: E402
from planner import publish as P  # noqa: E402
from planner import sheet as S  # noqa: E402
import test_max_dec21_fixes as M  # noqa: E402  (the made-up Week builder)

RUN = M.RUN
GJ, GW, EA, MO, DU = M.GJ, M.GW, M.EA, M.MO, M.DU
BASE_RULES = M.BASE_RULES
ALPHA, BOARD = M.ALPHA, M.BOARD


def _common(rid, **kw):
    row = {'rule_id': rid, 'source_file': 'STATUS.md', 'source_ref': 'test', 'said_by': 'test',
           'source_date': RUN, 'status': 'active', 'conflict_id': '', 'notes': '',
           'decision_ref': '', 'pending_on': ''}
    row.update(kw)
    return row


def no_gj_defaults(rules):
    """rules without the real GJ hub defaults: a made-up week has no stock rows
    for them, so their hub reference lines would block on free_stock and hide
    what these tests look at (whole-run blocked counts)."""
    rules = copy.deepcopy(rules)
    rules['minmax_overrides'] = [
        r for r in rules['minmax_overrides']
        if not (r['yard'] == GJ and r.get('source_ref', '').startswith('gj_hub_defaults'))]
    return rules


def vm_rules():
    return no_gj_defaults(M.test_rules())


def lines(res, item=None, yard=None):
    return M.lines(res, item, yard)


def sheet_by_key(res, key):
    return next(bs for bs in res.sheets if bs.key == key)


# ---------------------------------------------------------------------------
# 1. Vendor minimums per buyer sheet; holds never block; real blocks stay
# ---------------------------------------------------------------------------

class TestVendorMinimumPerSheet(unittest.TestCase):
    """One made-up $800 vendor (VMT01) at Grand Junction with lines on two
    buyer sheets: a fastener (a yard buyer) and a stucco item (Colorists)."""

    def week(self, fast_cost, stucco_cost, stucco_has_cost=True):
        w = (M.Week()
             .add(GJ, 'ZQ-F1', 10, 10, 40, vendor=ALPHA, category='fast', unit_cost=fast_cost)
             .add(GJ, 'ZQ-F2', 10, 10, 40, vendor=ALPHA, category='fast', unit_cost=fast_cost)
             .add(GJ, 'ZQ-S1', 10, 10, 40, vendor=ALPHA, category='stucco', unit_cost=stucco_cost))
        if not stucco_has_cost:
            w.items['ZQ-S1'].pop('unit_cost')
        return w

    def sheets(self, res):
        fast = M.sheet_of(res, 'ZQ-F1', GJ)
        stucco = M.sheet_of(res, 'ZQ-S1', GJ)
        self.assertNotEqual(fast.key, stucco.key)          # the split this test is about
        self.assertEqual(stucco.key, O.COLORISTS)
        return fast, stucco

    def test_split_groups_under_each_sheet_are_held_not_blocked(self):
        # Fasteners 2 x 30 x $10 = $600, stucco 30 x $10 = $300: $900 together (over
        # $800), but each sheet is its own PO and is under. Before PR #40 both stayed
        # ready and each sheet's check blocked.
        res = self.week(10, 10).build(rules=vm_rules())
        fast, stucco = self.sheets(res)
        for item in ('ZQ-F1', 'ZQ-F2', 'ZQ-S1'):
            ln = M.one(res, item, GJ)
            self.assertEqual(ln.vendor_rule, 'VMT01')
            self.assertTrue(ln.on_hold, item)
            self.assertEqual(P.section_for(ln), 'hold')
        self.assertEqual(M.one(res, 'ZQ-F1', GJ).hold_reasons,
                         ['HOLD: under Test Alpha $800 minimum ($600.00 total; VMT01)'])
        self.assertEqual(M.one(res, 'ZQ-S1', GJ).hold_reasons,
                         ['HOLD: under Test Alpha $800 minimum ($300.00 total; VMT01)'])
        for bs in (fast, stucco):
            self.assertFalse(bs.blocks)
            self.assertEqual([s['section'] for s in bs.sections if s['blocked']], [])
        self.assertEqual(P.blocked_sections(res), (0, 0))

    def test_split_groups_each_over_the_minimum_are_ready(self):
        res = self.week(20, 30).build(rules=vm_rules())        # $1,200 and $900
        fast, stucco = self.sheets(res)
        for item in ('ZQ-F1', 'ZQ-F2', 'ZQ-S1'):
            self.assertTrue(M.one(res, item, GJ).ready, item)
        for bs in (fast, stucco):
            sec = next(s for s in bs.sections if s['section'] == 'vendor_order')
            self.assertIn('vendor_minimum', sec['checks_run'])
            self.assertFalse(sec['blocked'])

    def test_one_sheet_over_one_under(self):
        res = self.week(20, 10).build(rules=vm_rules())        # $1,200 ready; $300 held
        self.assertTrue(M.one(res, 'ZQ-F1', GJ).ready)
        self.assertTrue(M.one(res, 'ZQ-S1', GJ).on_hold)
        self.assertEqual(P.blocked_sections(res), (0, 0))

    def test_unconfirmed_group_is_held_not_checked_or_blocked(self):
        res = self.week(10, 10, stucco_has_cost=False).build(rules=vm_rules())
        ln = M.one(res, 'ZQ-S1', GJ)
        self.assertTrue(ln.on_hold)
        self.assertFalse(ln.in_check)
        self.assertIn('not confirmed (VMT01): $0.00 counted, 1 line(s) could not be counted '
                      '(no unit cost)', ln.hold_reasons[0])
        self.assertEqual(P.blocked_sections(res), (0, 0))

    def test_hold_and_check_lines_never_reach_the_blocking_check(self):
        res = self.week(10, 10).build(rules=vm_rules())
        for bs in res.sheets:
            for b in bs.blocks:
                self.assertNotEqual(b['check'], 'vendor_minimum', b)
        # Held lines are not in any section's draft: the check ran on nothing there.
        fast = M.sheet_of(res, 'ZQ-F1', GJ)
        self.assertFalse([s for s in fast.sections if s['section'] == 'vendor_order'])

    def test_ready_group_under_its_minimum_still_blocks(self):
        # The check itself is unchanged: a ready PO section under the minimum blocks.
        rules = M.test_rules()
        dl = S.DraftLine(sheet_type=S.VENDOR_ORDER, item='ZQ-F1', yard=GJ, qty=30, vendor=ALPHA,
                         category='fast', vendor_rule='VMT01', description='made-up')
        dl.counted, dl.amount = 300.0, 300.0
        sheet = S.Sheet(S.VENDOR_ORDER, RUN, [dl])
        inputs = S.inputs_from_fixture({'source': 'fixture: made up',
                                        'datasets': M.Week().add(GJ, 'ZQ-F1', 10, 10, 40).ds})
        res = S.build_sheet(sheet, inputs, rules, suggest=False)
        self.assertTrue(res.blocked)
        self.assertIn('vendor_minimum', {b['check'] for b in res.blocks})
        direct = C.check_vendor_minimum(
            [{'vendor_rule': 'VMT01', 'item': 'ZQ-F1', 'yard': GJ, 'qty': 30, 'amount': 300.0}],
            rules['vendor_minimums'], [])
        self.assertTrue(direct.blocked)
        ok = C.check_vendor_minimum(
            [{'vendor_rule': 'VMT01', 'item': 'ZQ-F1', 'yard': GJ, 'qty': 30, 'amount': 900.0}],
            rules['vendor_minimums'], [])
        self.assertFalse(ok.blocked)


# ---------------------------------------------------------------------------
# 2. Split hub workbooks: each checks its own GJ hub defaults
# ---------------------------------------------------------------------------

def hub_rules(defaults):
    """The real rules with the GJ hub defaults replaced by made-up ones:
    defaults = {item: (min, max)}."""
    rules = no_gj_defaults(BASE_RULES)
    for i, (item, (mn, mx)) in enumerate(sorted(defaults.items())):
        rules['minmax_overrides'].append(_common(
            f'MMZQ{i}', yard=GJ, item=item, min_qty=str(mn), max_qty=str(mx), reason='made up',
            source_ref=f'gj_hub_defaults.set.{item}'))
    return rules


INS = {'category': 'hub', 'hub_group': 'insulation'}
GRID = {'category': 'hub', 'hub_group': 'grid'}


class TestSplitHubScopes(unittest.TestCase):

    DEFAULTS = {'ZQ-INS1': (10, 20), 'ZQ-INS2': (5, 10), 'ZQ-GRID1': (8, 16)}

    def items(self):
        return {'ZQ-INS1': dict(INS), 'ZQ-INS2': dict(INS), 'ZQ-GRID1': dict(GRID)}

    def test_scopes_split_and_cover_every_default(self):
        rules = hub_rules(self.DEFAULTS)
        sc = O.gj_hub_scopes(rules, self.items(), insulation_built=True)
        self.assertEqual(sc[O.HUB_INSULATION], frozenset({'ZQ-INS1', 'ZQ-INS2'}))
        self.assertEqual(sc[O.HUB_SHEET], frozenset({'ZQ-GRID1'}))
        self.assertEqual(sc[O.HUB_SHEET] | sc[O.HUB_INSULATION], set(self.DEFAULTS))
        self.assertFalse(sc[O.HUB_SHEET] & sc[O.HUB_INSULATION])

    def test_no_insulation_workbook_means_hugh_carries_all(self):
        rules = hub_rules(self.DEFAULTS)
        self.assertEqual(O.gj_hub_scopes(rules, self.items(), insulation_built=False),
                         {O.HUB_SHEET: None})

    def test_retired_only_defaults_left_out_replaced_ones_kept(self):
        rules = hub_rules(self.DEFAULTS)
        for r in rules['minmax_overrides']:
            if r['item'] in ('ZQ-INS2', 'ZQ-GRID1') and r['yard'] == GJ:
                r['status'], r['decision_ref'] = 'retired', 'Max 2026-12-21 Q6'
        # ZQ-GRID1's default is replaced by a row from another source (like a buyer decision).
        rules['minmax_overrides'].append(_common('MMZQ9', yard=GJ, item='ZQ-GRID1', min_qty='9',
                                                 max_qty='18', reason='made up'))
        self.assertEqual(O.gj_hub_default_items(rules), ['ZQ-GRID1', 'ZQ-INS1'])

    def test_check_scope(self):
        ov = hub_rules(self.DEFAULTS)['minmax_overrides']
        # In scope and missing: BLOCK. Out of scope and missing: nothing.
        r = C.check_gj_hub_minmax({(GJ, 'ZQ-INS1'): (10, 20)}, ov, GJ,
                                  scope_items=frozenset({'ZQ-INS1', 'ZQ-INS2'}))
        self.assertEqual([(f.item, f.severity) for f in r.findings], [('ZQ-INS2', C.BLOCK)])
        self.assertIn('missing from the sheet', r.findings[0].message)
        # Out of scope but shown with another min/max: still compared, BLOCK.
        r = C.check_gj_hub_minmax({(GJ, 'ZQ-INS1'): (10, 20), (GJ, 'ZQ-INS2'): (5, 10),
                                   (GJ, 'ZQ-GRID1'): (1, 2)}, ov, GJ,
                                  scope_items=frozenset({'ZQ-INS1', 'ZQ-INS2'}))
        self.assertEqual([(f.item, f.severity) for f in r.findings], [('ZQ-GRID1', C.BLOCK)])
        # No scope: every default is required (unchanged behaviour).
        r = C.check_gj_hub_minmax({(GJ, 'ZQ-INS1'): (10, 20)}, ov, GJ)
        self.assertEqual({f.item for f in r.findings if f.severity == C.BLOCK},
                         {'ZQ-INS2', 'ZQ-GRID1'})

    def week(self):
        # GJ orders one insulation item (the insulation workbook is built) and one grid item.
        return (M.Week()
                .add(GJ, 'ZQ-INS1', 0, 10, 20, vendor='TSTVEND INSUL', **INS)
                .add(GJ, 'ZQ-GRID1', 0, 8, 16, vendor='TSTVEND GRID', **GRID))

    def test_split_workbooks_pass_with_scoped_defaults(self):
        w = self.week()
        # Agreed default with stock at its max: not ordered tonight, shown as a reference line.
        w.add(GJ, 'ZQ-INS2', 10, 5, 10, vendor='TSTVEND INSUL', **INS)
        res = w.build(rules=hub_rules(self.DEFAULTS), groups={})
        self.assertEqual(P.blocked_sections(res), (0, 0))
        ins, hub = sheet_by_key(res, O.HUB_INSULATION), sheet_by_key(res, O.HUB_SHEET)
        self.assertEqual({r['item'] for r in ins.hub_minmax}, {'ZQ-INS1', 'ZQ-INS2'})
        self.assertEqual({r['item'] for r in hub.hub_minmax}, {'ZQ-GRID1'})
        for bs in (ins, hub):
            self.assertFalse([b for b in bs.blocks if b['check'] == 'gj_hub_minmax'], bs.key)
            self.assertFalse([s for s in bs.sections if s['blocked']], bs.key)
        # The insulation workbook gets its own GJ hub min/max tab.
        self.assertIn('GJ hub min-max', [n for n, _r, _w in O.render_tabs(ins, RUN)])

    def test_scoped_default_missing_blocks_its_workbook(self):
        # A hub workbook section whose scoped default is absent still blocks.
        rules = hub_rules(self.DEFAULTS)
        w = self.week()
        data = O._Data(S.inputs_from_fixture({'source': 'fixture: made up', 'datasets': w.ds}), rules)
        res, _back = O._run([], S.HUB, data, rules, RUN, GJ,
                            [S.DraftLine(sheet_type=S.HUB, item='ZQ-INS1', yard=GJ, qty=0,
                                         sheet_min=10, sheet_max=20)],
                            frozenset({'ZQ-INS1', 'ZQ-INS2'}))
        self.assertTrue(res.blocked)
        self.assertEqual({(b['check'], b['item']) for b in res.blocks
                          if b['check'] == 'gj_hub_minmax'}, {('gj_hub_minmax', 'ZQ-INS2')})
        # A wrong min/max shown for a scoped default blocks too.
        res, _back = O._run([], S.HUB, data, rules, RUN, GJ,
                            [S.DraftLine(sheet_type=S.HUB, item='ZQ-INS1', yard=GJ, qty=0,
                                         sheet_min=1, sheet_max=2),
                             S.DraftLine(sheet_type=S.HUB, item='ZQ-INS2', yard=GJ, qty=0,
                                         sheet_min=5, sheet_max=10)],
                            frozenset({'ZQ-INS1', 'ZQ-INS2'}))
        self.assertEqual({b['item'] for b in res.blocks if b['check'] == 'gj_hub_minmax'},
                         {'ZQ-INS1'})


# ---------------------------------------------------------------------------
# 3. Stocked at one yard: the hub stays 0/0 whatever its history says
# ---------------------------------------------------------------------------

def one_yard_rules(*extra):
    rules = copy.deepcopy(BASE_RULES)
    rules['hub_items'].append(_common(
        'HBZQ1', hub_yard=MO, item='^ZQCT', match_type='code_regex', category='Tstvend grid',
        spoke_yards='', hub_role='stocked_at_one_yard', buyer=''))
    rules['hub_items'].extend(extra)
    return rules


SUP = {'ZQCT1': {'TSTVEND CEILINGS'}, 'ZQCTX': {'OTHERCO TOOLS'}}


class TestOneYardGuard(unittest.TestCase):

    def test_guard_names_the_rule_at_the_hub_only(self):
        rules = one_yard_rules()
        self.assertEqual(PM.one_yard_guard('ZQCT1', GJ, rules, SUP), ['HBZQ1'])
        self.assertEqual(PM.one_yard_guard('ZQCT1', MO, rules, SUP), [])   # the stocking yard
        self.assertEqual(PM.one_yard_guard('ZQCT1', EA, rules, SUP), [])   # spokes: their own rules
        self.assertEqual(PM.one_yard_guard('ZQCT1', EA, rules, SUP, hub_yard=EA), ['HBZQ1'])

    def test_code_regex_needs_the_rules_vendor(self):
        rules = one_yard_rules()
        # Same code prefix, another vendor's item (like a tool whose code starts the same).
        self.assertEqual(PM.one_yard_guard('ZQCTX', GJ, rules, SUP), [])
        self.assertEqual(PM.one_yard_guard('ZQCT9', GJ, rules, {}), [])     # no supplier on file
        self.assertEqual(PM.one_yard_guard('ZQOTHER', GJ, rules, SUP), [])

    def test_two_rows_naming_different_yards_pick_none(self):
        rules = one_yard_rules(_common('HBZQ2', hub_yard=DU, item='^ZQCT1$', match_type='code_regex',
                                       category='Tstvend grid', spoke_yards='',
                                       hub_role='stocked_at_one_yard', buyer=''))
        self.assertEqual(PM.one_yard_guard('ZQCT1', GJ, rules, SUP), [])

    def test_retired_row_not_used(self):
        rules = one_yard_rules()
        rules['hub_items'][-1]['status'] = 'retired'
        self.assertEqual(PM.one_yard_guard('ZQCT1', GJ, rules, SUP), [])

    def row(self, y, c, h, dw, sal):
        r = {'y': y, 'c': c, 'd': 'made-up ceiling grid', 'g': 'Suspension', 'lg': 'Test Grid',
             's': 'TSTVEND CEILINGS', 'h': h, 'dw': dw, 'sd': 3, 'sal': sal, 'lm': 14, 'lp': 21,
             'ln': 3, 'uc': 1.0, 'lot': None, 'm': [4] * 24, 'gm': 1.0}
        return r

    def test_history_at_the_hub_never_rebuilds_a_min_max(self):
        """GJ sold the made-up item (12 months of history), so the engine gives it a
        min/max; Montrose is the stocking yard. After the guard GJ is 0/0 and
        Montrose keeps its numbers."""
        data = {'asof': '2026-12-12', 'months': [], 'seas': {'_company': [1.0] * 12},
                'rows': [self.row(GJ, 'ZQCT1', 12, 20, 1000), self.row(MO, 'ZQCT1', 20, 30, 1500),
                         self.row(GJ, 'ZQCTX', 12, 20, 1000)]}
        data['rows'][2]['s'] = 'OTHERCO TOOLS'
        rows = PM.compute(PM.page_with_data(data))
        self.assertTrue(rows[(GJ, 'ZQCT1')].max and rows[(GJ, 'ZQCT1')].max > 0)   # history alone
        before_mo = (rows[(MO, 'ZQCT1')].min, rows[(MO, 'ZQCT1')].max)
        self.assertTrue(before_mo[1] and before_mo[1] > 0)
        rep = {}
        PM.apply_one_yard_guard(rows, one_yard_rules(), PM.suppliers_by_code(data['rows']),
                                GJ, rep)
        gj = rows[(GJ, 'ZQCT1')]
        self.assertEqual((gj.min, gj.max, gj.stock), (0, 0, False))
        self.assertEqual((rows[(MO, 'ZQCT1')].min, rows[(MO, 'ZQCT1')].max), before_mo)
        self.assertTrue(rows[(GJ, 'ZQCTX')].max > 0)                 # other vendor untouched
        self.assertEqual(rep, {'one_yard_guard_rows': 1, 'one_yard_guard_items': 1})
        ds = {(r['yard'], r['item']): r for r in PM.planner_dataset(rows)}
        self.assertEqual((ds[(GJ, 'ZQCT1')]['min'], ds[(GJ, 'ZQCT1')]['max']), (0, 0))

    def test_guarded_hub_row_gives_no_po_line(self):
        # A 0/0 planner min/max at GJ (what the guard publishes): no line, even with
        # GJ sales and nothing on hand.
        w = M.Week().add(GJ, 'ZQCT1', 0, 0, 0, sold=500, vendor='TSTVEND CEILINGS', category='other')
        res = w.build(rules=no_gj_defaults(BASE_RULES), groups={})
        self.assertEqual(lines(res, 'ZQCT1', GJ), [])

    def test_real_rules_cover_the_stocked_at_one_yard_rows(self):
        # The guard reads the real stocked_at_one_yard rows by role, not by id.
        rows = PM.one_yard_rows(BASE_RULES)
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(r['hub_role'], 'stocked_at_one_yard')
            self.assertNotEqual(r['hub_yard'], GJ)
            self.assertTrue(PM._vendor_word(r))


# ---------------------------------------------------------------------------
# 4. G-P full truck in bunks (any mix of bunk sizes)
# ---------------------------------------------------------------------------

def bunk_rules():
    rules = vm_rules()
    rules['vendor_minimums'].append(_common(
        'VMZQ1', vendor='Test Board bunks (made up)', limit_type='full_truck_min', minimum='14',
        unit='bunks per truck (any mix; 40 sheets per bunk when an item has no bunk pack size)',
        what_counts='', what_doesnt_count='', applies_to_yards='all yards'))
    for rid, item, qty in (('PKZQ1', 'ZQ-B12', '50'), ('PKZQ2', 'ZQ-B58', '40')):
        rules['pack_sizes'].append(_common(
            rid, item=item, match_type='code', yard='', pack_qty=qty, pack_unit='sheets',
            pallet_qty='', packs_per_pallet='', order_by='bunk', applies_to='po'))
    return rules


BUNK_GROUPS = {'VMZQ1': {'name': 'Test Board', 'suppliers': (BOARD,), 'transfer_fallback': True}}


class TestBunks(unittest.TestCase):

    def test_bunk_size(self):
        rules = bunk_rules()
        rule = next(r for r in rules['vendor_minimums'] if r['rule_id'] == 'VMZQ1')
        self.assertEqual(O.bunk_size('ZQ-B12', EA, rules, rule), (50, 'PKZQ1'))
        self.assertEqual(O.bunk_size('ZQ-B58', EA, rules, rule), (40, 'PKZQ2'))
        self.assertEqual(O.bunk_size('ZQ-NOPK', EA, rules, rule), (40, 'default'))
        other = dict(rule, unit='bunks per truck (36 sheets per bunk when none)')
        self.assertEqual(O.bunk_size('ZQ-NOPK', EA, rules, other), (36, 'default'))
        self.assertEqual(O.bunk_size('ZQ-NOPK', EA, rules, {'unit': 'bunks'}),
                         (O.DEFAULT_SHEETS_PER_BUNK, 'default'))
        rules['pack_sizes'].append(_common('PKZQ3', item='ZQ-B12', match_type='code', yard='',
                                           pack_qty='60', pack_unit='sheets', pallet_qty='',
                                           packs_per_pallet='', order_by='bunk', applies_to='po'))
        size, why = O.bunk_size('ZQ-B12', EA, rules, rule)
        self.assertIsNone(size)
        self.assertIn('disagree', why)
        self.assertEqual(C._rule_unit(rule), 'bunk')

    def week(self, b58_max, b12_max):
        # Eagle orders up to max from 0 on hand: 5/8" ZQ-B58 (40 per bunk), 1/2" ZQ-B12 (50).
        return (M.Week()
                .add(EA, 'ZQ-B58', 0, 40, b58_max, vendor=BOARD, category='board', unit_cost=10)
                .add(EA, 'ZQ-B12', 0, 50, b12_max, vendor=BOARD, category='board', unit_cost=10))

    def test_mixed_bunks_meeting_the_truck_are_ready(self):
        res = self.week(320, 300).build(rules=bunk_rules(), groups=BUNK_GROUPS)  # 8 + 6 = 14
        b58, b12 = M.one(res, 'ZQ-B58', EA), M.one(res, 'ZQ-B12', EA)
        self.assertEqual((b58.suggested, b12.suggested), (320, 300))
        self.assertEqual((b58.counted, b12.counted), (8, 6))
        self.assertTrue(b58.ready and b12.ready)
        bs = M.sheet_of(res, 'ZQ-B58', EA)
        sec = next(s for s in bs.sections if s['section'] == 'vendor_order')
        self.assertIn('vendor_minimum', sec['checks_run'])
        self.assertFalse(sec['blocked'])

    def test_mixed_bunks_under_the_truck_are_held(self):
        res = self.week(320, 250).build(rules=bunk_rules(), groups=BUNK_GROUPS)  # 8 + 5 = 13
        for item in ('ZQ-B58', 'ZQ-B12'):
            ln = M.one(res, item, EA)
            self.assertTrue(ln.on_hold, item)
            self.assertEqual(ln.hold_reasons, [
                'HOLD: under Test Board full-truck minimum (14 bunks per truck (any mix; 40 sheets '
                'per bunk when an item has no bunk pack size), VMZQ1); 13 bunks on this order; no '
                'over-max yard available for transfer'])
        self.assertEqual(P.blocked_sections(res), (0, 0))

    def test_under_the_truck_transfers_from_an_over_max_yard(self):
        w = self.week(320, 250)
        w.add(MO, 'ZQ-B12', 600, 50, 300, vendor=BOARD, category='board', unit_cost=10)
        res = w.build(rules=bunk_rules(), groups=BUNK_GROUPS)
        b12 = M.one(res, 'ZQ-B12', EA)
        self.assertEqual((b12.kind, b12.route.from_yard, b12.suggested), ('transfer', MO, 250))
        self.assertTrue(M.one(res, 'ZQ-B58', EA).on_hold)       # 8 bunks left: still under

    def test_items_with_no_bunk_size_count_40(self):
        def wk(mx):
            return M.Week().add(EA, 'ZQ-NOPK', 0, 40, mx, vendor=BOARD, category='board',
                                unit_cost=10)
        ln = M.one(wk(560).build(rules=bunk_rules(), groups=BUNK_GROUPS), 'ZQ-NOPK', EA)
        self.assertEqual((ln.counted, ln.ready), (14, True))
        ln = M.one(wk(520).build(rules=bunk_rules(), groups=BUNK_GROUPS), 'ZQ-NOPK', EA)
        self.assertTrue(ln.on_hold)
        self.assertIn('13 bunks on this order', ln.hold_reasons[0])


class TestRulesRowsPr40(unittest.TestCase):
    """The rules rows (read from the CSVs by rule_id; values only)."""

    @staticmethod
    def csv_rows(name):
        with open(os.path.join(ROOT, 'rules', f'{name}.csv'), newline='') as f:
            return {r['rule_id']: r for r in csv.DictReader(f)}

    def test_vm0036_is_14_bunks(self):
        r = self.csv_rows('vendor_minimums')['VM0036']
        self.assertEqual((r['limit_type'], r['minimum'], r['status']), ('full_truck_min', '14', 'active'))
        self.assertEqual(C._rule_unit(r), 'bunk')
        self.assertEqual(O._default_bunk(r), 40)
        pk = self.csv_rows('pack_sizes')
        self.assertEqual((pk['PK0186']['pack_qty'], pk['PK0186']['order_by']), ('40', 'bunk'))
        self.assertEqual((pk['PK0187']['pack_qty'], pk['PK0187']['order_by']), ('50', 'bunk'))

    def test_certainteed_gj_defaults_retired(self):
        mm = self.csv_rows('minmax_overrides')
        for rid in ('MM0665', 'MM0666', 'MM0667', 'MM0668', 'MM0669'):
            self.assertEqual(mm[rid]['status'], 'retired', rid)
            self.assertEqual(mm[rid]['decision_ref'], 'Max 2026-12-21 Q6', rid)
            self.assertIn('HB0048 / HB0049', mm[rid]['notes'])
        hb = self.csv_rows('hub_items')
        for rid in ('HB0048', 'HB0049', 'HB0050'):
            self.assertEqual(hb[rid]['status'], 'active', rid)

    def test_migration_carries_the_view_and_rules(self):
        path = os.path.join(ROOT, 'supabase', 'migrations',
                            '20261221000003_pr40_rules_and_run_fallback.sql')
        with open(path) as f:
            text = f.read()
        self.assertIn('create or replace view public.latest_good_planner_run with (security_invoker = true) as\n'
                      "  select * from public.planner_run\n  where status = 'passed'\n"
                      '  order by started_at desc, id desc\n  limit 1;', text)
        self.assertIn('NOT applied', text)
        for rid in ('MM0665', 'MM0666', 'MM0667', 'MM0668', 'MM0669'):
            self.assertIn(f"set status = 'retired'", text)
            self.assertIn(f"where rule_id = '{rid}';", text)
        self.assertIn("update public.rules_vendor_minimums set minimum = '14'", text)
        self.assertIn("where rule_id = 'VM0036';", text)


if __name__ == '__main__':
    unittest.main()
