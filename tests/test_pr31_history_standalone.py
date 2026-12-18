"""Tests for PR #31 (2026-12-18): history merges in the order sheets, and the
planner min/max rebuilt with no planner.html (standalone mode).

All item codes, groups, suppliers and numbers here are made up.
"""
import copy
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from planner import history as H  # noqa: E402
from planner import order_sheets as O  # noqa: E402
from planner import planner_minmax as PM  # noqa: E402
from planner import rebuild_minmax_data as RB  # noqa: E402
from planner import sheet as S  # noqa: E402
from planner import suggest as SG  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    'build_order_sheets_pr31', os.path.join(ROOT, 'scripts', 'build_order_sheets.py'))
CLI = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CLI)

RULES = S.load_rules()
GJ, GW, EA, MO = 'Grand Junction', 'Glenwood Springs', 'Eagle', 'Montrose'
RUN = '2026-12-18'
NIGHT_ID = 31
NIGHT = [{'id': NIGHT_ID, 'status': 'passed'}]
ORDER_FIXTURE = os.path.join(ROOT, 'tests', 'fixtures', 'order_sheets', 'weekly.json')
SHEET_FIXTURES = os.path.join(ROOT, 'tests', 'fixtures', 'sheet_builder')


def hm(rid, yard, new, old, status='active'):
    return {'rule_id': rid, 'yard': yard, 'item': new, 'history_from_item': old,
            'status': status, 'pending_on': '', 'notes': '', 'source_date': '2026-12-18'}


def rules_with(merges):
    rules = copy.deepcopy(RULES)
    rules['history_merges'] = merges
    return rules


def sales(*rows):
    return [{'yard': y, 'item': i, 'sold_12m': q} for y, i, q in rows]


# ---------------------------------------------------------------------------
# planner/history.py semantics
# ---------------------------------------------------------------------------

class TestMergeMap(unittest.TestCase):

    def test_active_only_and_case_normalised(self):
        mm = H.build([hm('T1', 'ALL', 'tst-new', ' tst-old '),
                      hm('T2', 'ALL', 'TST-X', 'TST-Y', status='retired'),
                      hm('T3', 'ALL', 'TST-P', 'TST-Q', status='ACTIVE')])
        self.assertEqual(mm.canon(GJ, 'TST-OLD'), 'TST-NEW')
        self.assertEqual(mm.canon(GJ, 'tst-old'), 'TST-NEW')
        self.assertEqual(mm.canon(GJ, 'TST-Y'), 'TST-Y')          # retired row unused
        self.assertEqual(mm.canon(GJ, 'TST-Q'), 'TST-P')          # status compares without case

    def test_yard_row_beats_all_yards_row_and_yard_lists(self):
        mm = H.build([hm('T1', 'ALL', 'TST-NEW', 'TST-OLD'),
                      hm('T2', GW, 'TST-GW', 'TST-OLD'),
                      hm('T3', f'{EA};{MO}', 'TST-EM', 'TST-OLD2'),
                      hm('T4', 'all yards', 'TST-AY', 'TST-OLD3'),
                      hm('T5', '', 'TST-BL', 'TST-OLD4')])
        self.assertEqual(mm.canon(GJ, 'TST-OLD'), 'TST-NEW')
        self.assertEqual(mm.canon(GW, 'TST-OLD'), 'TST-GW')
        self.assertEqual(mm.canon(EA, 'TST-OLD2'), 'TST-EM')
        self.assertEqual(mm.canon(MO, 'TST-OLD2'), 'TST-EM')
        self.assertEqual(mm.canon(GJ, 'TST-OLD2'), 'TST-OLD2')
        self.assertEqual(mm.canon(GJ, 'TST-OLD3'), 'TST-AY')
        self.assertEqual(mm.canon(GJ, 'TST-OLD4'), 'TST-BL')

    def test_chains_followed_per_yard(self):
        mm = H.build([hm('T1', 'ALL', 'TST-B', 'TST-A'), hm('T2', GJ, 'TST-C', 'TST-B')])
        self.assertEqual(mm.canon(GJ, 'TST-A'), 'TST-C')
        self.assertEqual(mm.rule_ids(GJ, 'TST-A'), ['T1', 'T2'])
        self.assertEqual(mm.canon(GW, 'TST-A'), 'TST-B')          # T2 is GJ only

    def test_loop_never_followed(self):
        mm = H.build([hm('T1', 'ALL', 'TST-B', 'TST-A'), hm('T2', 'ALL', 'TST-A', 'TST-B')])
        self.assertEqual(mm.canon(GJ, 'TST-A'), 'TST-A')
        self.assertEqual(mm.path(GJ, 'TST-B'), [])
        self.assertIn((GJ, 'TST-A'), mm.loops)

    def test_conflict_left_out_rule_11(self):
        mm = H.build([hm('T1', 'ALL', 'TST-N1', 'TST-OLD'), hm('T2', 'ALL', 'TST-N2', 'TST-OLD'),
                      hm('T3', GJ, 'TST-N3', 'TST-OLD')])
        self.assertEqual(mm.conflicts, ['T1', 'T2'])
        self.assertEqual(mm.canon(GW, 'TST-OLD'), 'TST-OLD')
        self.assertEqual(mm.canon(GJ, 'TST-OLD'), 'TST-N3')       # the yard row is not in conflict

    def test_exclude_self_merge_and_pairs(self):
        mm = H.build([hm('HMX1', 'ALL', 'TST-N', 'TST-O'), hm('T2', 'ALL', 'TST-S', 'tst-s')],
                     pairs=[('TST-PN', 'TST-PO')], exclude=('HMX1',))
        self.assertEqual(mm.excluded, ['HMX1'])
        self.assertEqual(mm.canon(GJ, 'TST-O'), 'TST-O')
        self.assertEqual(mm.canon(GJ, 'TST-S'), 'TST-S')
        self.assertEqual(mm.canon(GJ, 'TST-PO'), 'TST-PN')
        self.assertFalse(H.build([]))

    def test_rebuild_build_merge_maps_shape_kept(self):
        g, y = RB.build_merge_maps(history_merges=[hm('T1', 'ALL', 'TST-N', 'TST-O'),
                                                   hm('T2', GJ, 'TST-G', 'TST-O2')])
        self.assertEqual(g, {'TST-O': 'TST-N'})
        self.assertEqual(y, {(GJ, 'TST-O2'): 'TST-G'})


class TestApplyToSales(unittest.TestCase):

    def test_old_sales_added_old_row_kept(self):
        mm = H.build([hm('T1', 'ALL', 'TST-NEW', 'TST-OLD')])
        rows, c = H.apply_to_sales_12m(sales((GJ, 'TST-NEW', 0), (GJ, 'TST-OLD', 40),
                                             (GW, 'TST-NEW', 5), (GW, 'TST-OLD', 7)), mm)
        by = {(r['yard'], r['item']): r for r in rows}
        self.assertEqual(by[(GJ, 'TST-NEW')]['sold_12m'], 40)
        self.assertEqual(by[(GJ, 'TST-NEW')]['sold_12m_own'], 0)
        self.assertEqual(by[(GJ, 'TST-NEW')]['history_applied'], ['T1'])
        self.assertEqual(by[(GW, 'TST-NEW')]['sold_12m'], 12)      # per yard, never across yards
        self.assertEqual(by[(GJ, 'TST-OLD')]['sold_12m'], 40)      # old row keeps its own sales
        self.assertEqual(by[(GJ, 'TST-OLD')]['history_applied'], [])
        self.assertEqual((c['old_rows_added'], c['rows_changed'], c['merges_applied']), (2, 2, 1))

    def test_chain_sums_into_last_code(self):
        mm = H.build([hm('T1', 'ALL', 'TST-B', 'TST-A'), hm('T2', 'ALL', 'TST-C', 'TST-B')])
        rows, _c = H.apply_to_sales_12m(sales((GJ, 'TST-A', 3), (GJ, 'TST-B', 4),
                                              (GJ, 'TST-C', 5)), mm)
        by = {r['item']: r for r in rows}
        self.assertEqual(by['TST-C']['sold_12m'], 12)
        self.assertEqual(sorted(by['TST-C']['history_applied']), ['T1', 'T2'])
        self.assertEqual(by['TST-B']['sold_12m'], 4)               # middle code: own sales

    def test_unknown_and_missing_never_guessed(self):
        mm = H.build([hm('T1', 'ALL', 'TST-N', 'TST-O'), hm('T2', 'ALL', 'TST-N2', 'TST-O2'),
                      hm('T3', 'ALL', 'TST-N3', 'TST-O3')])
        rows, c = H.apply_to_sales_12m(sales((GJ, 'TST-N', 5), (GJ, 'TST-O', None),
                                             (GJ, 'TST-N2', None), (GJ, 'TST-O2', 9),
                                             (GJ, 'TST-O3', 9)), mm)
        by = {r['item']: r for r in rows}
        self.assertEqual(by['TST-N']['sold_12m'], 5)
        self.assertIsNone(by['TST-N2']['sold_12m'])
        self.assertNotIn('TST-N3', by)                             # no row made up
        self.assertEqual((c['old_sales_unknown'], c['new_sales_unknown'], c['new_row_missing']),
                         (1, 1, 1))

    def test_input_rows_not_changed_and_case_matching(self):
        mm = H.build([hm('T1', 'ALL', 'TST-NEW', 'TST-OLD')])
        src = sales((GJ, 'tst-new', 1), (GJ, 'Tst-Old', 2))
        before = copy.deepcopy(src)
        rows, _c = H.apply_to_sales_12m(src, mm)
        self.assertEqual(src, before)
        self.assertEqual(rows[0]['sold_12m'], 3)
        self.assertEqual(rows[0]['item'], 'tst-new')               # data spelling kept


class TestSheetInputs(unittest.TestCase):

    def inputs(self, sales_rows):
        return S.inputs_from_fixture({'source': 't', 'datasets': {
            'stock': [{'yard': GJ, 'item': 'TST-NEW', 'on_hand': 1, 'allocated': 0}],
            'sales_12m': sales_rows}})

    def test_apply_history_merges_skips_undecided(self):
        rules = rules_with([hm('T1', 'ALL', 'TST-NEW', 'TST-OLD'),
                            hm('HM0002', GJ, 'TST-U', 'TST-UO')])
        inp, c = S.apply_history_merges(self.inputs(sales((GJ, 'TST-NEW', 0), (GJ, 'TST-OLD', 6),
                                                          (GJ, 'TST-U', 0), (GJ, 'TST-UO', 9))),
                                        rules)
        by = {r['item']: r for r in inp.datasets['sales_12m']}
        self.assertEqual(by['TST-NEW']['sold_12m'], 6)
        self.assertEqual(by['TST-U']['sold_12m'], 0)               # undecided: never applied
        self.assertEqual(c['merge_rules'], 1)

    def test_no_sales_dataset_unchanged(self):
        inp = S.inputs_from_fixture({'source': 't', 'datasets': {'stock': []}})
        out, c = S.apply_history_merges(inp, rules_with([hm('T1', 'ALL', 'A', 'B')]))
        self.assertIs(out, inp)
        self.assertNotIn('rows_changed', c)


# ---------------------------------------------------------------------------
# GJ transfer check (the 2026-12-18 block) and suggest.py
# ---------------------------------------------------------------------------

def transfer_case(new_sold, old_sold):
    """A transfer into GJ of TST-NEWSTUD, whose history sits on TST-OLDSTUD."""
    return {
        'sheet': {'sheet_type': 'transfer', 'run_date': RUN, 'lines': [
            {'item': 'TST-NEWSTUD', 'yard': GJ, 'from_yard': MO, 'qty': 10, 'unit': 'piece'}]},
        'inputs': {'source': 'made up', 'datasets': {
            'stock': [{'yard': MO, 'item': 'TST-NEWSTUD', 'on_hand': 100, 'allocated': 0},
                      {'yard': GJ, 'item': 'TST-NEWSTUD', 'on_hand': 0, 'allocated': 0}],
            'setup': [{'yard': MO, 'item': 'TST-NEWSTUD', 'stocked': 'Y', 'min': 10, 'max': 200},
                      {'yard': GJ, 'item': 'TST-NEWSTUD', 'stocked': 'Y', 'min': 10, 'max': 50}],
            'open_pos': [], 'open_sos': [], 'open_transfers': [], 'receipt_costs': [],
            'customer_po_lines': [],
            'sales_12m': sales((GJ, 'TST-NEWSTUD', new_sold), (GJ, 'TST-OLDSTUD', old_sold))}}}


class TestGjTransferCheck(unittest.TestCase):

    def build(self, case, rules, apply=True):
        inputs = S.inputs_from_fixture(case['inputs'])
        if apply:
            inputs, _c = S.apply_history_merges(inputs, rules)
        return S.build_sheet(S.sheet_from_dict(case['sheet']), inputs, rules)

    def blocks(self, res):
        return [b for b in res.blocks if b['check'] == 'transfer_sense' and 'sold no' in b['message']]

    def test_all_yards_merge_unblocks_gj_transfer(self):
        rules = rules_with([hm('TSTHM1', 'ALL', 'TST-NEWSTUD', 'TST-OLDSTUD')])
        self.assertTrue(self.blocks(self.build(transfer_case(0, 120), rules, apply=False)))
        res = self.build(transfer_case(0, 120), rules)
        self.assertFalse(self.blocks(res))
        msgs = [m for ln in res.lines for m in ln.review]
        self.assertTrue(any('TSTHM1' in m and 'applied' in m and '120' in m for m in msgs), msgs)

    def test_gj_only_merge_and_other_yard_merge(self):
        res = self.build(transfer_case(0, 120),
                         rules_with([hm('TSTHM2', GJ, 'TST-NEWSTUD', 'TST-OLDSTUD')]))
        self.assertFalse(self.blocks(res))
        res = self.build(transfer_case(0, 120),
                         rules_with([hm('TSTHM3', GW, 'TST-NEWSTUD', 'TST-OLDSTUD')]))
        self.assertTrue(self.blocks(res))                         # merge is not for GJ

    def test_old_code_with_no_sales_still_blocks(self):
        res = self.build(transfer_case(0, 0),
                         rules_with([hm('TSTHM1', 'ALL', 'TST-NEWSTUD', 'TST-OLDSTUD')]))
        self.assertTrue(self.blocks(res))

    def test_retired_merge_not_applied(self):
        res = self.build(transfer_case(0, 120), rules_with(
            [hm('TSTHM1', 'ALL', 'TST-NEWSTUD', 'TST-OLDSTUD', status='retired')]))
        self.assertTrue(self.blocks(res))


class _Rec:
    def __init__(self):
        self.used, self.flags, self.stops = [], [], []

    def use(self, rid, text):
        self.used.append((rid, text))

    def flag(self, text):
        self.flags.append(text)

    def stop(self, status, text, decision=None):
        self.stops.append((status, decision))


class TestSuggestNoDoubleCount(unittest.TestCase):

    def test_pre_applied_sales_not_added_twice(self):
        rules = rules_with([hm('TSTHM1', 'ALL', 'TST-NEW', 'TST-OLD')])
        raw = {'sales_12m': sales((GJ, 'TST-NEW', 10), (GJ, 'TST-OLD', 30))}
        rec = _Rec()
        self.assertEqual(SG._sales_12m(raw, 'TST-NEW', GJ, rules, rec), 40)   # added here
        applied, _c = H.apply_to_sales_12m(raw['sales_12m'], H.build(rules['history_merges']))
        rec2 = _Rec()
        self.assertEqual(SG._sales_12m({'sales_12m': applied}, 'TST-NEW', GJ, rules, rec2), 40)
        self.assertIn('TSTHM1', [r for r, _t in rec2.used])

    def test_old_code_flagged_and_undecided_kept(self):
        rules = rules_with([hm('TSTHM1', 'ALL', 'TST-NEW', 'TST-OLD'),
                            hm('HM0003', GJ, 'TST-U', 'TST-UO')])
        rows, _c = S.apply_history_merges(S.inputs_from_fixture({'source': 't', 'datasets': {
            'sales_12m': sales((GJ, 'TST-NEW', 1), (GJ, 'TST-OLD', 2), (GJ, 'TST-U', 0),
                               (GJ, 'TST-UO', 5))}}), rules)
        d = {'sales_12m': rows.datasets['sales_12m']}
        rec = _Rec()
        self.assertEqual(SG._sales_12m(d, 'TST-OLD', GJ, rules, rec), 2)
        self.assertTrue(any('also count toward TST-NEW' in f for f in rec.flags))
        rec = _Rec()
        self.assertIsNone(SG._sales_12m(d, 'TST-U', GJ, rules, rec))
        self.assertIn(('needs_decision', 'history_merge_undecided'), rec.stops)


class TestOrderSheetsHistory(unittest.TestCase):

    def test_order_sheets_read_merged_sales(self):
        with open(ORDER_FIXTURE) as f:
            data = json.load(f)
        inputs = S.inputs_from_fixture(data)
        base = O.build_order_sheets(inputs, data['items'], data['run_date'], RULES,
                                    apply_history=False)
        line = next(ln for bs in base.sheets for ln in bs.lines()
                    if isinstance(ln.days_left, int) and ln.days_left > 0 and (ln.on_hand or 0) > 0)
        srow = next(r for r in inputs.datasets['sales_12m']
                    if r['yard'] == line.yard and r['item'] == line.item)
        data2 = copy.deepcopy(data)
        data2['datasets']['sales_12m'].append(
            {'yard': line.yard, 'item': 'TST-OLD-PR31', 'sold_12m': srow['sold_12m'] * 3})
        rules = copy.deepcopy(RULES)
        rules['history_merges'] = rules['history_merges'] + [
            hm('TSTHM9', line.yard, line.item, 'TST-OLD-PR31')]
        res = O.build_order_sheets(S.inputs_from_fixture(data2), data2['items'],
                                   data2['run_date'], rules)
        merged = next(ln for bs in res.sheets for ln in bs.lines()
                      if (ln.yard, ln.item) == (line.yard, line.item))
        self.assertLess(merged.days_left, line.days_left)          # 4x the sales: fewer days
        self.assertGreaterEqual(res.history['old_rows_added'], 1)
        self.assertIn('history_merges', O.summary(res))
        off = O.build_order_sheets(S.inputs_from_fixture(data2), data2['items'],
                                   data2['run_date'], rules, apply_history=False)
        self.assertEqual(off.history, {})


# ---------------------------------------------------------------------------
# Standalone min/max: categories, hub rows, engine config
# ---------------------------------------------------------------------------

def dem(branch, code, grp, q52=520, orders=20, sd=3.0):
    row = {'Branch Code': branch, 'Product Code': code, 'Description': f'Made up {code}',
           'Product Group': grp, 'Stock Unit': 'EA', 'Units 52 Wk': str(q52),
           'Weekly Std Dev': str(sd), 'Orders 52 Wk': str(orders), 'Sales 52 Wk': str(q52 * 10),
           'Cost 52 Wk': str(q52 * 5), 'Units Last 13 Wk': '100', 'Units Same 13 Wk LY': '90',
           'Last Sold': '12/10/2026'}
    for col in RB.MONTH_COLS:
        row[col] = str(q52 / 52 * 4)
    return row


def stock(branch, code, cost='4.00'):
    return {'Branch Code': branch, 'Product Code': code, 'Average Cost': cost,
            'Main Supplier': 'TST SUPPLIER', 'Stock Unit': 'EA'}


def lt(branch, code):
    return {'Branch Code': branch, 'Product Code': code, 'Supplier': 'TST SUPPLIER',
            'PO Lines Received': '10', 'ASAP PO Lines': '8', 'Lead Days Median': '8',
            'Lead Days Slow 1 in 10': '14', 'Usual Receipt Qty': '20'}


def g907(code, l1, pg):
    return {'Product Code': code, 'Group L1': l1, 'Product Group': pg, 'Description': code}


# Made-up product groups. 'TSTLEAF-INS' plays an insulation leaf group.
DEMAND = [dem('11', 'TST-INS1', 'TSTLEAF-INS'), dem('13', 'TST-INS1', 'TSTLEAF-INS'),
          dem('19', 'TST-STEEL1', 'TSTLEAF-ST'), dem('19', 'TST-JT1', 'TSTLEAF-JT'),
          dem('19', 'TST-OLDJT', 'TSTLEAF-JT', q52=104)]
SV907 = [g907('TST-INS1', 'TST L1 Insulation', 'TSTLEAF-INS'),
         g907('TST-STEEL1', 'Steel - New', 'TSTLEAF-ST'),
         g907('TST-JT1', 'Joint Treatment', 'TSTLEAF-JT')]


class TestStandaloneCategories(unittest.TestCase):

    def test_product_groups_from_sv907(self):
        pg = RB.product_groups_from_sv907([{'data': r} for r in SV907] +
                                          [g907('tst-x', 'A', 'B'), g907('TST-X', 'C', 'B')])
        self.assertEqual(pg['TST-STEEL1'], {'g': 'Steel', 'lg': 'TSTLEAF-ST'})
        self.assertNotIn('TST-X', pg)                               # rows disagree: left out

    def test_rebuild_uses_907_l1_when_no_prior(self):
        pg = RB.product_groups_from_sv907(SV907)
        data = RB.rebuild_minmax_data([], DEMAND, [], today=RUN, product_groups=pg)
        g = {r['c']: r['g'] for r in data['rows']}
        self.assertEqual(g['TST-STEEL1'], 'Steel')
        self.assertEqual(g['TST-JT1'], 'Joint Treatment')
        cats = {pr.category for pr in PM.compute(PM.page_with_data(data)).values()}
        self.assertEqual(cats, {'other', 'steel', 'jt'})
        flat = RB.rebuild_minmax_data([], DEMAND, [], today=RUN)
        self.assertEqual({r['g'] for r in flat['rows']}, {'Other'})   # the old 1-category result

    def test_prior_g_beats_907(self):
        prior = {'asof': '2026-12-01', 'rows': [{'y': GJ, 'c': 'TST-JT1', 'g': 'TST Prior G',
                                                 'lm': 7, 'lp': 14, 'ln': 0}]}
        data = RB.rebuild_minmax_data([], DEMAND, [], today=RUN, prior_data=prior,
                                      product_groups=RB.product_groups_from_sv907(SV907))
        self.assertEqual({r['c']: r['g'] for r in data['rows']}['TST-JT1'], 'TST Prior G')

    def test_rebuild_history_chain_and_exclude(self):
        merges = [hm('T1', 'ALL', 'TST-MID', 'TST-OLDJT'), hm('T2', GJ, 'TST-JT1', 'TST-MID')]
        data = RB.rebuild_minmax_data([], DEMAND, [], history_merges=merges, today=RUN)
        codes = {r['c'] for r in data['rows'] if r['y'] == GJ}
        self.assertNotIn('TST-OLDJT', codes)
        jt = next(r for r in data['rows'] if r['c'] == 'TST-JT1')
        self.assertAlmostEqual(jt['dw'], (520 + 104) / 52, places=2)
        kept = RB.rebuild_minmax_data([], DEMAND, [], history_merges=merges, today=RUN,
                                      merge_exclude=('T1',))
        self.assertIn('TST-OLDJT', {r['c'] for r in kept['rows']})


class TestEngineConfig(unittest.TestCase):

    def fake_rules(self):
        return {'hub_items': [
            {'status': 'active', 'match_type': 'category', 'category': 'insulation',
             'hub_role': 'hub_buys_for_network', 'hub_yard': GJ},
            {'status': 'active', 'match_type': 'category', 'category': 'steel',
             'hub_role': 'not_hub', 'hub_yard': ''}],
            'pack_sizes': [
            {'status': 'active', 'match_type': 'code', 'order_by': 'bunk', 'yard': '',
             'item': 'tst-bd1', 'pack_qty': '40'},
            {'status': 'active', 'match_type': 'code', 'order_by': 'bunk', 'yard': '',
             'item': 'TST-BD2', 'pack_qty': '40'},
            {'status': 'active', 'match_type': 'code', 'order_by': 'bunk', 'yard': '',
             'item': 'TST-BD2', 'pack_qty': '50'},
            {'status': 'retired', 'match_type': 'code', 'order_by': 'bunk', 'yard': '',
             'item': 'TST-BD3', 'pack_qty': '30'},
            {'status': 'active', 'match_type': 'code', 'order_by': 'box', 'yard': '',
             'item': 'TST-BX', 'pack_qty': '12'}]}

    def test_from_rules(self):
        rep = {}
        cfg = PM.engine_config_from_rules(self.fake_rules(), rep)
        self.assertEqual(cfg['hub'], GJ)
        self.assertEqual(cfg['bunk'], {'TST-BD1': 40})             # conflict and retired left out
        self.assertEqual((cfg['box'], cfg['lift'], cfg['hub_leaf'], cfg['gw_net']), ({}, {}, {}, []))
        self.assertEqual(set(cfg['steel_lg']), PM.STEELLG)
        self.assertEqual((rep['bunk_conflicts'], rep['hub_yards_in_rules']), (1, 1))

    def test_real_rules_tables(self):
        cfg = PM.engine_config_from_rules(RULES)
        self.assertEqual(cfg['hub'], GJ)
        self.assertTrue(cfg['bunk'])

    def test_two_hub_yards_not_picked(self):
        r = self.fake_rules()
        r['hub_items'].append({'status': 'active', 'match_type': 'category', 'category': 'grid',
                               'hub_role': 'hub_buys_for_network', 'hub_yard': MO})
        self.assertEqual(PM.engine_config_from_rules(r)['hub'], PM.DEFAULT_HUB)

    def test_load_and_merge(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'cfg.json')
            with open(p, 'w') as f:
                json.dump({'hub_leaf': {'Insulation': ['TSTLEAF-INS']}, 'box': {'TST-BX': 12}}, f)
            cfg = PM.merge_engine_config(PM.engine_config_from_rules(self.fake_rules()),
                                         PM.load_engine_config(p))
            self.assertEqual(cfg['hub_leaf'], {'Insulation': ['TSTLEAF-INS']})
            self.assertEqual(cfg['bunk'], {'TST-BD1': 40})
            for bad in ({'nope': 1}, {'hub_leaf': []}, []):
                with open(p, 'w') as f:
                    json.dump(bad, f)
                with self.assertRaises(PM.PlannerPageError):
                    PM.load_engine_config(p)

    def test_page_round_trip(self):
        data = RB.rebuild_minmax_data([], DEMAND, [], today=RUN)
        cfg = {'yards': [GJ, GW, EA], 'hub': GJ, 'hub_gw': GW, 'gw_net': [EA],
               'hub_leaf': {'Insulation': ['TSTLEAF-INS']}, 'box': {'TST-BX': 6},
               'bunk': {'TST-BD': 40}, 'lift': {f'{GJ}|TST-STEEL1': [50, [], 'made up']},
               'dw_rcpt': ['TST-DW'], 'steel_lg': sorted(PM.STEELLG)}
        page = PM.page_with_data(data, config=cfg)
        self.assertEqual(PM.engine_config_from_page(page), {**cfg, 'yards': [GJ, GW, EA]})


class TestStandaloneHubRows(unittest.TestCase):

    def data(self):
        return RB.rebuild_minmax_data([], DEMAND, [], today=RUN,
                                      product_groups=RB.product_groups_from_sv907(SV907))

    def test_synthetic_hub_row_from_config(self):
        cfg = PM.merge_engine_config(PM.engine_config_from_rules(RULES),
                                     {'hub_leaf': {'Insulation': ['TSTLEAF-INS']}})
        rows = PM.compute(PM.page_with_data(self.data(), config=cfg))
        hub = rows[(GJ, 'TST-INS1')]
        self.assertTrue(hub.syn)
        self.assertEqual((hub.role, hub.hub, hub.hub_group, hub.category),
                         ('hub', 'Insulation', 'insulation', 'hub'))
        self.assertEqual(rows[(GW, 'TST-INS1')].role, 'spoke')
        self.assertEqual(rows[(EA, 'TST-INS1')].role, 'spoke')
        self.assertEqual(PM.counts(rows)['synthetic_hub_rows'], 1)

    def test_gw_net_sends_insulation_to_glenwood(self):
        cfg = {'hub_leaf': {'Insulation': ['TSTLEAF-INS']}, 'gw_net': [GW, EA], 'hub_gw': GW}
        rows = PM.compute(PM.page_with_data(self.data(), config=cfg))
        self.assertEqual(rows[(GW, 'TST-INS1')].role, 'hub')
        self.assertNotIn((GJ, 'TST-INS1'), rows)

    def test_no_config_no_hub_rows(self):
        rows = PM.compute(PM.page_with_data(self.data(), config=PM.engine_config_from_rules(RULES)))
        self.assertEqual(PM.counts(rows)['synthetic_hub_rows'], 0)
        self.assertNotIn((GJ, 'TST-INS1'), rows)

    def test_bunk_rounds_min_for_drywall(self):
        data = RB.rebuild_minmax_data([], [dem('19', 'TST-BD1', 'TSTLEAF-BD', q52=2600, orders=40)],
                                      [], today=RUN,
                                      product_groups={'TST-BD1': {'g': 'Drywall', 'lg': 'TSTLEAF-BD'}})
        plain = PM.compute(PM.page_with_data(data))[(GJ, 'TST-BD1')]
        bunk = PM.compute(PM.page_with_data(data, config={'bunk': {'tst-bd1': 40}}))[(GJ, 'TST-BD1')]
        self.assertEqual(bunk.min % 40, 0)
        self.assertGreaterEqual(bunk.min, plain.min)
        self.assertEqual(bunk.category, 'board')

    def test_steel_without_lift_in_tens(self):
        rows = PM.compute(PM.page_with_data(self.data(), config=PM.engine_config_from_rules(RULES)))
        st = rows[(GJ, 'TST-STEEL1')]
        self.assertEqual(st.category, 'steel')
        self.assertEqual(st.min % 10, 0)


# ---------------------------------------------------------------------------
# scripts/build_order_sheets.py with no --planner-html
# ---------------------------------------------------------------------------

def staging_input(with_minmax_views=True):
    def rows(sv_rows):
        return [{'night_id': NIGHT_ID, 'row_num': i + 1, 'data': d} for i, d in enumerate(sv_rows)]
    st = {
        '893': rows([{'Branch Code': '19', 'Product Code': 'TST-JT1', 'Stocked': 'Y',
                      'StockLevelMin': '5', 'StockLevelMax': '10'}]),
        '894': rows([{'Branch Code': b, 'Product Code': c, 'On Hand': '1', 'Allocated': '0',
                      'Qty Sold 12M': '50', 'Description': f'Made up {c}',
                      'Main Supplier': 'TST SUPPLIER'}
                     for b, c in (('19', 'TST-JT1'), ('19', 'TST-STEEL1'), ('11', 'TST-INS1'),
                                  ('13', 'TST-INS1'), ('19', 'TST-INS1'))]),
        '846': rows([{'PO Number': 'TSTPO1', 'Branch ID': '6', 'Product Code': 'TST-JT1',
                      'Stock Qty Outstanding': '0'}]),
        '847': rows([{'Order Number': 'TSTSO1', 'Branch ID': '6', 'Product Code': 'TST-JT1',
                      'Qty Outstanding': '0'}]),
        '837': rows([{'Transfer Number': 'TSTT1', 'Product Code': 'TST-JT1',
                      'From Branch Code': '11', 'To Branch Code': '19', 'Qty': '0'}]),
        '866': rows([{'Branch Code': '19', 'Product Code': 'TST-JT1', 'PO Number': 'TSTPO0',
                      'Receipt Number': 'R1', 'Receipt Date': '2026-12-01',
                      'Qty Received (Stock UOM)': '1'}]),
        '907': rows(SV907),
    }
    if with_minmax_views:
        st['782'] = rows([stock('19', 'TST-JT1'), stock('19', 'TST-STEEL1', '2.00'),
                          stock('11', 'TST-INS1', '3.00'), stock('13', 'TST-INS1', '3.00')])
        st['785'] = rows(DEMAND)
        st['786'] = rows([lt('19', 'TST-JT1'), lt('11', 'TST-INS1')])
    log = [{'night_id': NIGHT_ID, 'smartview_id': int(sv), 'status': 'pass', 'row_count': len(r)}
           for sv, r in st.items() if sv in ('907', '782', '785', '786')]
    return {'run_date': RUN, 'items': {},
            'supabase': {'latest_good_night': NIGHT, 'staging': st, 'load_log': log}}


class TestCliStandalone(unittest.TestCase):

    def run_cli(self, data, *extra, files_in=None):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, 'in.json')
            with open(src, 'w') as f:
                json.dump(data, f)
            args = []
            for flag, content in (files_in or {}).items():
                p = os.path.join(d, flag.strip('-') + '.json')
                with open(p, 'w') as f:
                    json.dump(content, f)
                args += [flag, p]
            out_dir = os.path.join(d, 'out')
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = CLI.main([src, '--out', out_dir] + args + list(extra))
            files = {}
            for name in sorted(os.listdir(out_dir)) if os.path.isdir(out_dir) else []:
                with open(os.path.join(out_dir, name), 'rb') as f:
                    files[name] = f.read()
        return code, out.getvalue(), err.getvalue(), files

    def test_builds_without_planner_html(self):
        code, out, err, files = self.run_cli(staging_input())
        self.assertEqual(code, 0, err)
        self.assertIn('engine config: source=rules, hub_departments=0', out)
        self.assertIn('no synthetic hub rows built', out)
        self.assertIn('rebuilt min/max (no planner.html): planner_rows=', out)
        self.assertIn('categories=3', out)                          # other, steel, jt (not 1)
        self.assertIn('history merges: merge_rules=', out)
        self.assertIn(f'planner_data_{RUN}.json', files)
        data = json.loads(files[f'planner_data_{RUN}.json'])
        # SV 907 Group L1 per code; the code 907 does not list reads 'Other'.
        self.assertEqual({r['g'] for r in data['rows']},
                         {'Steel', 'Joint Treatment', 'TST L1 Insulation', 'Other'})
        self.assertTrue(any(n.endswith('.xlsx') for n in files))
        for text in ('TST-', 'TSTLEAF', 'TST SUPPLIER', 'TSTPO'):
            self.assertNotIn(text, out)

    def test_engine_config_file_builds_hub_rows_and_is_saved(self):
        cfg = {'hub_leaf': {'Insulation': ['TSTLEAF-INS']}}
        code, out, err, files = self.run_cli(staging_input(), '--save-engine-config',
                                             files_in={'--engine-config': cfg})
        self.assertEqual(code, 0, err)
        self.assertIn('source=rules+file, hub_departments=1', out)
        self.assertIn('synthetic_hub_rows=1', out)
        self.assertIn('hub_group_filled=1', out)
        saved = json.loads(files['planner_engine_config.json'])
        self.assertEqual(saved['hub_leaf'], cfg['hub_leaf'])
        self.assertEqual(saved['hub'], GJ)

    def test_prior_data_feeds_the_rebuild(self):
        prior = {'asof': '2026-12-01', 'rows': [{'y': GJ, 'c': 'TST-JT1', 'g': 'Steel',
                                                 'lm': 7, 'lp': 14, 'ln': 0}]}
        code, out, err, files = self.run_cli(staging_input(), files_in={'--prior-data': prior})
        self.assertEqual(code, 0, err)
        data = json.loads(files[f'planner_data_{RUN}.json'])
        self.assertEqual({r['c']: r['g'] for r in data['rows']}['TST-JT1'], 'Steel')

    def test_no_rebuild_and_views_missing(self):
        code, out, err, files = self.run_cli(staging_input(), '--no-rebuild')
        self.assertEqual(code, 0, err)
        self.assertNotIn('rebuilt min/max', out)
        self.assertNotIn(f'planner_data_{RUN}.json', files)
        code, out, err, files = self.run_cli(staging_input(with_minmax_views=False))
        self.assertEqual(code, 0, err)
        self.assertIn('rebuild: SV 782/785/786 not usable for this night', out)

    def test_no_history_merges_flag(self):
        code, out, err, _f = self.run_cli(staging_input(), '--no-history-merges')
        self.assertEqual(code, 0, err)
        self.assertNotIn('history merges:', out)

    def test_refuses_config_inside_repo(self):
        inside = os.path.join(ROOT, 'rules', 'yards.csv')
        for flag in ('--engine-config', '--prior-data'):
            with tempfile.TemporaryDirectory() as d:
                src = os.path.join(d, 'in.json')
                with open(src, 'w') as f:
                    json.dump(staging_input(), f)
                err = io.StringIO()
                with redirect_stdout(io.StringIO()), redirect_stderr(err):
                    code = CLI.main([src, '--out', os.path.join(d, 'o'), flag, inside])
                self.assertEqual(code, 2)
                self.assertIn('inside the repository', err.getvalue())

    def test_bad_engine_config_writes_nothing_sheetwise(self):
        code, _o, err, files = self.run_cli(staging_input(), files_in={'--engine-config': {'x': 1}})
        self.assertEqual(code, 2)
        self.assertIn('engine config: unknown keys', err)
        self.assertFalse(any(n.endswith('.xlsx') for n in files))


if __name__ == '__main__':
    unittest.main()
