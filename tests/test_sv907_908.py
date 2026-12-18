"""SmartViews 907 (product groups) and 908 (open customer PO lines), 2026-12-17.

planner/sheet.py (optional_view_rows, customer_po_lines_from_sv908, items_from_sv907),
planner/checks.py check_customer_po wording, planner/suggest.py with and without 908,
planner/order_sheets.py item flags, scripts/build_order_sheets.py and the probe's
counts-only aggregates. Made-up data only: invented item codes (TST...), PO numbers,
quantities and labels; no real codes, names, POs or prices.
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
for p in (ROOT, os.path.join(ROOT, 'scripts')):
    if p not in sys.path:
        sys.path.insert(0, p)

from planner import checks as C  # noqa: E402
from planner import order_sheets as O  # noqa: E402
from planner import rules as R  # noqa: E402
from planner import sheet as S  # noqa: E402
from planner import suggest as SG  # noqa: E402
import probe_smartviews as P  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    'build_order_sheets_907_908', os.path.join(ROOT, 'scripts', 'build_order_sheets.py'))
CLI = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CLI)

RULES = S.load_rules()
YARDS = R.load_table('yards')
NIGHT_ID = 7
NIGHT = [{'id': NIGHT_ID, 'status': 'passed'}]
GJ, GW = 'Grand Junction', 'Glenwood Springs'
RUN = '2026-12-17'
OLD_MISSING = 'buyer-maintained customer PO list (error 4): not loaded'


def r908(n, po='9001', branch='6', item='TST908A', qty='10', po_qty='10', cust='Y',
         reason='Linked Sales Order', linked='Sales Order', drop=(), night=NIGHT_ID, **extra):
    data = {'PO Number': po, 'Branch ID': branch, 'Branch Code': 'XX', 'Product Code': item,
            'Open Qty': po_qty, 'Open Qty Stock Units': qty, 'Linked Sales Order': 'SO-TEST',
            'Linked Order Type': linked, 'Customer': 'Test Customer Co', 'Customer PO Ref': 'REF-T',
            'Customer PO Reason': reason, 'Customer PO': cust, 'PO Status': 'Open'}
    data.update(extra)
    for h in drop:
        data.pop(h, None)
    return {'night_id': night, 'row_num': n, 'data': data}


def r907(n, item='TST907A', group='Test Group One', l1='Test L1', zz='N', deleted='N',
         night=NIGHT_ID, desc='Test description', drop=()):
    data = {'ProductID': str(1000 + n), 'Product Code': item, 'Description': desc,
            'Product Group ID': '77', 'Product Group': group,
            'Group L1 ID': '1', 'Group L1': l1, 'Group L2 ID': '2', 'Group L2': 'Test L2',
            'Group L3 ID': '3', 'Group L3': 'Test L3',
            'Product Type Code': 'S', 'Product Type': 'Stock', 'Special zz': zz,
            'Product Deleted': deleted}
    for h in drop:
        data.pop(h, None)
    return {'night_id': night, 'row_num': n, 'data': data}


def log(sv, rows, status='pass', night=NIGHT_ID):
    return {'night_id': night, 'smartview_id': sv, 'status': status, 'row_count': rows}


def lines908(rows):
    return S.customer_po_lines_from_sv908(rows, YARDS)


class TestOptionalViewGate(unittest.TestCase):

    def test_no_rows_is_not_loaded_without_a_note(self):
        notes = []
        self.assertIsNone(S.optional_view_rows(908, {}, NIGHT_ID, None, notes))
        self.assertIsNone(S.optional_view_rows(908, {908: [r908(1, night=6)]}, NIGHT_ID, None, notes))
        self.assertEqual(notes, [])

    def test_rows_need_a_passing_load_log_with_the_same_count(self):
        rows = [r908(2), r908(1)]
        for lg, why in ((None, 'no load_log row'), ([log(908, 2, 'fail')], 'pull failed'),
                        ([log(908, 3)], 'row_count is 3'), ([log(907, 2)], 'no load_log row'),
                        ([log(908, 2, night=6)], 'no load_log row')):
            notes = []
            self.assertIsNone(S.optional_view_rows(908, {908: rows}, NIGHT_ID, lg, notes), why)
            self.assertEqual(len(notes), 1)
            self.assertIn(why, notes[0])
        got = S.optional_view_rows(908, {'908': rows}, NIGHT_ID, [log(908, 2)], [])
        self.assertEqual([r['row_num'] for r in got], [1, 2])


class TestSv908Mapping(unittest.TestCase):

    def test_only_customer_y_lines_and_reasons(self):
        lines, c, why = lines908([r908(1), r908(2, cust='N'), r908(3, cust='maybe'),
                                  r908(4, reason='Direct', linked='', po='9002')])
        self.assertEqual(why, '')
        self.assertEqual(len(lines), 2)
        self.assertEqual({(ln['po'], ln['yard'], ln['item'], ln['qty']) for ln in lines},
                         {('9001', GJ, 'TST908A', 10), ('9002', GJ, 'TST908A', 10)})
        self.assertEqual({ln['reason'] for ln in lines}, {'Linked Sales Order', 'Direct'})
        self.assertTrue(all(ln['source'] == 'SV 908' and not ln['keep_on_order'] for ln in lines))
        self.assertEqual((c['customer_y'], c['customer_n'], c['flag_unreadable'], c['excluded_lines']),
                         (2, 1, 1, 2))

    def test_branch_id_mapping_and_code_fallback(self):
        lines, c, _ = lines908([r908(1, branch='6.0'), r908(2, branch=' 1 '), r908(3, branch='99')])
        self.assertEqual(sorted(ln['yard'] for ln in lines), sorted([GJ, GW]))
        self.assertEqual(c['unknown_branch'], 1)
        # No Branch ID column: Branch Code (yards.yard_code) is used.
        rows = [r908(1, drop=('Branch ID',), **{'Branch Code': '19'})]
        lines, _, why = lines908(rows)
        self.assertEqual(why, '')
        self.assertEqual(lines[0]['yard'], GJ)

    def test_saved_po_fallback_and_flag_and_no_merging(self):
        rows = [r908(1, po='0', qty='0', po_qty='3', item='TST908S'),
                r908(2, po='0', qty='0', po_qty='5', item='TST908S'),
                r908(3, po='', qty='4', po_qty='4', item='TST908S'),
                r908(4, po='9003', qty='0', po_qty='0', item='TST908S')]
        lines, c, _ = lines908(rows)
        self.assertEqual(len(lines), 3)
        self.assertEqual(len({ln['po'] for ln in lines}), 3, 'Saved POs must not share a key')
        self.assertTrue(all(ln['saved'] for ln in lines))
        self.assertEqual(sorted(ln['qty'] for ln in lines), [3, 4, 5])
        self.assertEqual(sum(ln['qty_in_po_unit'] for ln in lines), 2)
        self.assertEqual((c['saved_po_lines'], c['saved_fallback_qty'], c['no_qty'], c['excluded_lines']),
                         (3, 2, 1, 0))

    def test_transfer_linked_kept_in_on_order(self):
        rows = [r908(1, linked='Transfer', reason='Linked Order'),
                r908(2, linked='Transfer', reason='Direct', po='9004'),
                r908(3, linked='Transfer', reason='Linked Order', item='zz_TSTSO'),
                r908(4, linked='TRANSFER', reason='Allocated to order', po='9005')]
        lines, c, _ = lines908(rows)
        keep = {(ln['po'], ln['item']) for ln in lines if ln['keep_on_order']}
        self.assertEqual(keep, {('9001', 'TST908A'), ('9005', 'TST908A')})
        self.assertEqual((c['transfer_linked_kept'], c['transfer_linked_excluded'], c['excluded_lines']),
                         (2, 0, 2))
        old = S.SV908_TRANSFER_LINKED_IS_CUSTOMER
        S.SV908_TRANSFER_LINKED_IS_CUSTOMER = True
        try:
            lines, c, _ = lines908(rows)
        finally:
            S.SV908_TRANSFER_LINKED_IS_CUSTOMER = old
        self.assertFalse(any(ln['keep_on_order'] for ln in lines))
        self.assertEqual((c['transfer_linked_kept'], c['transfer_linked_excluded']), (0, 2))

    def test_missing_needed_column_fails_soft(self):
        for h in ('Customer PO', 'PO Number', 'Linked Order Type', 'Customer PO Reason',
                  'Open Qty Stock Units'):
            lines, c, why = lines908([r908(1, drop=(h,))])
            self.assertIsNone(lines, h)
            self.assertIn(repr(h), why)
            self.assertEqual(c['missing_columns'], 1)
        lines, _, why = lines908([r908(1, drop=('Branch ID', 'Branch Code'))])
        self.assertIsNone(lines)
        self.assertIn('Branch ID or Branch Code', why)
        # Extra columns are fine; a missing optional one (Customer) too.
        lines, _, why = lines908([r908(1, drop=('Customer', 'PO Status'), **{'New Col': 'x'})])
        self.assertEqual((why, len(lines)), ('', 1))


class TestInputsFromStaging(unittest.TestCase):

    def staging(self, extra=None):
        st = {894: [{'night_id': NIGHT_ID, 'row_num': 1, 'data': {
                  'Branch Code': '19', 'Product Code': 'TST908A', 'On Hand': '5', 'Allocated': '0',
                  'Qty Sold 12M': '40'}}],
              846: [{'night_id': NIGHT_ID, 'row_num': 1, 'data': {
                  'PO Number': '9001', 'Branch ID': '6', 'Product Code': 'TST908A',
                  'Stock Qty Outstanding': '30'}}]}
        st.update(extra or {})
        return st

    def test_without_908_exactly_as_before(self):
        inp = S.inputs_from_staging(NIGHT, self.staging(), YARDS)
        self.assertFalse(inp.has('customer_po_lines'))
        self.assertEqual(inp.missing['customer_po_lines'], OLD_MISSING)
        self.assertEqual(inp.counts, {})
        self.assertFalse(any('908' in n for n in inp.notes))
        # Same with a load_log given but no 908 rows.
        inp2 = S.inputs_from_staging(NIGHT, self.staging(), YARDS, load_log=[log(908, 3)])
        self.assertEqual((inp2.datasets, inp2.missing, inp2.notes), (inp.datasets, inp.missing, inp.notes))

    def test_with_908_customer_lines_and_match_counts(self):
        rows = [r908(1), r908(2, po='9009'), r908(3, cust='N')]
        inp = S.inputs_from_staging(NIGHT, self.staging({908: rows}), YARDS, load_log=[log(908, 3)])
        self.assertTrue(inp.has('customer_po_lines'))
        self.assertEqual(len(inp.datasets['customer_po_lines']), 2)
        c = inp.counts['sv908']
        self.assertEqual((c['matched_846'], c['unmatched_846'], c['open_po_lines_with_customer_line']),
                         (1, 1, 1))

    def test_908_failed_or_unlogged_is_today_behaviour_with_a_note(self):
        inp = S.inputs_from_staging(NIGHT, self.staging({908: [r908(1)]}), YARDS)
        self.assertFalse(inp.has('customer_po_lines'))
        self.assertEqual(inp.missing['customer_po_lines'], OLD_MISSING)
        self.assertTrue(any(n.startswith('SV 908: 1 rows') for n in inp.notes))

    def test_908_missing_column_reason(self):
        inp = S.inputs_from_staging(NIGHT, self.staging({908: [r908(1, drop=('Customer PO',))]}),
                                    YARDS, load_log=[log(908, 1)])
        self.assertFalse(inp.has('customer_po_lines'))
        self.assertIn("SV 908 has no 'Customer PO' column", inp.missing['customer_po_lines'])


class TestCheckCustomerPoWording(unittest.TestCase):
    POS = [{'po': '9001', 'yard': GJ, 'item': 'TST908A', 'qty': 30}]

    def run_check(self, rows):
        lines, _, _ = lines908(rows)
        return C.check_customer_po(self.POS, lines)

    def test_sv908_exclusion_wording(self):
        res = self.run_check([r908(1)])
        self.assertEqual(res.values['on_order'][(GJ, 'TST908A')], 20)
        msgs = [f.message for f in res.findings]
        self.assertEqual(msgs, ['PO 9001: 10 excluded as a customer order (SV 908: Linked Sales Order)'])
        self.assertTrue(all(f.severity == C.FLAG for f in res.findings))

    def test_old_list_wording_unchanged(self):
        res = C.check_customer_po(self.POS, [{'po': '9001', 'yard': GJ, 'item': 'TST908A', 'qty': 10},
                                             {'po': '9008', 'yard': GJ, 'item': 'TST908A', 'qty': 2}])
        msgs = sorted(f.message for f in res.findings)
        self.assertEqual(msgs, [
            'PO 9001: 10 excluded as a customer order (buyer-maintained list; identification '
            'convention open)',
            'customer list has 2 of TST908A on PO 9008 with no matching open PO line; the list '
            'may be stale'])

    def test_transfer_linked_kept_and_flagged(self):
        res = self.run_check([r908(1, linked='Transfer', reason='Linked Order')])
        self.assertEqual(res.values['on_order'][(GJ, 'TST908A')], 30)
        self.assertEqual(len(res.findings), 1)
        self.assertIn('linked to a transfer order (SV 908: Linked Order): kept in on order',
                      res.findings[0].message)

    def test_saved_po_no_exclusion_no_stale_noise(self):
        res = self.run_check([r908(1, po='0', qty='0', po_qty='4'), r908(2, po='0', qty='3')])
        self.assertEqual(res.values['on_order'][(GJ, 'TST908A')], 30)
        msgs = [f.message for f in res.findings]
        self.assertEqual(len(msgs), 2)
        self.assertTrue(all(m.startswith('Saved PO (no PO number yet)') for m in msgs))
        self.assertFalse(any('stale' in m or 'no matching' in m for m in msgs))
        self.assertEqual(sum(S.SAVED_PO_UNIT_FLAG in m for m in msgs), 1)

    def test_sv908_unmatched_wording(self):
        res = self.run_check([r908(1, po='9777')])
        self.assertEqual([f.message for f in res.findings], [
            'SV 908 has 10 of TST908A on PO 9777 as a customer line with no matching open PO line '
            'in SV 846; check the PO'])

    def test_po_unit_fallback_on_a_real_po_is_flagged(self):
        res = self.run_check([r908(1, qty='0', po_qty='2')])
        self.assertIn(S.SAVED_PO_UNIT_FLAG, res.findings[0].message)
        self.assertEqual(res.values['on_order'][(GJ, 'TST908A')], 28)


class TestSuggestWith908(unittest.TestCase):

    def data(self, customer):
        d = {'stock': [{'yard': GJ, 'item': 'TST908A', 'on_hand': 5, 'allocated': 0}],
             'open_pos': [{'po': '9001', 'yard': GJ, 'item': 'TST908A', 'qty': 30}],
             'open_transfers': [], 'open_sos': [],
             'planner_minmax': [{'yard': GJ, 'item': 'TST908A', 'min': 40, 'max': 80, 'stock': True,
                                 'source': 'test planner'}]}
        if customer is not None:
            d['customer_po_lines'] = customer
        return d

    def suggest(self, customer):
        return SG.suggest({'item': 'TST908A', 'yard': GJ, 'kind': 'po', 'run_date': RUN},
                          self.data(customer), RULES)

    def test_without_908_needs_data_as_before(self):
        s = self.suggest(None)
        self.assertIsNone(s.qty)
        self.assertEqual(s.status, 'needs_data')
        self.assertTrue(any('customer PO list not given' in t for t in s.open))

    def test_with_908_customer_line_excluded(self):
        lines, _, _ = lines908([r908(1, qty='20')])
        s = self.suggest(lines)
        self.assertEqual(s.figures['on_order'], 10)
        self.assertEqual(s.figures['position'], 15)
        self.assertEqual(s.qty, 65)
        self.assertTrue(any('excluded as a customer order (SV 908' in f for f in s.flags))

    def test_with_908_transfer_linked_stays_on_order(self):
        lines, _, _ = lines908([r908(1, qty='20', linked='Transfer', reason='Linked Order')])
        s = self.suggest(lines)
        self.assertEqual(s.figures['on_order'], 30)
        self.assertEqual(s.figures['position'], 35)
        self.assertTrue(any('kept in on order' in f for f in s.flags))


class TestItemsFromSv907(unittest.TestCase):

    def fill(self, rows, items=None, lg=True):
        notes = []
        out, c = S.items_from_sv907(NIGHT, {907: rows}, items or {},
                                    [log(907, len(rows))] if lg else None, notes)
        return out, c, notes

    def test_fills_group_fields_never_category(self):
        out, c, notes = self.fill([r907(1), r907(2, item='TST907B', group='', zz='Y', deleted='Y')])
        a = out['TST907A']
        self.assertEqual((a['product_group'], a['group_l1'], a['group_l2'], a['group_l3'],
                          a['product_type'], a['special_zz'], a['product_deleted']),
                         ('Test Group One', 'Test L1', 'Test L2', 'Test L3', 'Stock', 'N', 'N'))
        for d in out.values():
            for k in S.SV907_NEVER_FILLS:
                self.assertNotIn(k, d)
        self.assertNotIn('product_group', out['TST907B'])
        self.assertEqual((c['rows'], c['codes'], c['with_product_group'], c['special_zz'],
                          c['product_deleted'], c['missing_headers']), (2, 2, 1, 1, 1, 0))
        self.assertEqual(notes, [])

    def test_precedence_explicit_and_earlier_fills_win(self):
        items = {'tst907a': {'description': 'Given description', 'product_group': 'Given group',
                             'category': 'jt'}}
        out, c, _ = self.fill([r907(1)], items)
        self.assertEqual(list(out), ['tst907a'])        # matched case-insensitively, key kept
        d = out['tst907a']
        self.assertEqual((d['description'], d['product_group'], d['category']),
                         ('Given description', 'Given group', 'jt'))
        self.assertEqual(d['group_l1'], 'Test L1')
        self.assertEqual((c['filled_description'], c['filled_product_group']), (0, 0))

    def test_duplicates_that_disagree_stay_blank(self):
        out, c, _ = self.fill([r907(1, group='G one'), r907(2, group='G two'), r907(3, item='TST907C')])
        self.assertNotIn('product_group', out['TST907A'])
        self.assertEqual(out['TST907A']['group_l1'], 'Test L1')
        self.assertEqual((c['duplicate_codes'], c['conflict_product_group']), (1, 1))

    def test_missing_headers_fail_soft(self):
        drop = ('Group L1', 'Group L1 ID', 'Special zz')
        out, c, notes = self.fill([r907(1, drop=drop)])
        self.assertEqual(c['missing_headers'], 3)
        self.assertEqual(len(notes), 3)
        self.assertNotIn('group_l1', out['TST907A'])
        self.assertEqual(out['TST907A']['product_group'], 'Test Group One')
        out, c, notes = self.fill([r907(1, drop=('Product Code',))])
        self.assertEqual(out, {})
        self.assertIn('no Product Code column', notes[0])

    def test_header_map_alternatives(self):
        hm = S.sv907_header_map(['Product Code', 'product_group', 'Product Group L2', 'L3 Name'])
        self.assertEqual(hm, {'_code': 'Product Code', 'product_group': 'product_group',
                              'group_l2': 'Product Group L2', 'group_l3': 'L3 Name'})

    def test_gated_by_load_log(self):
        out, c, notes = self.fill([r907(1)], lg=False)
        self.assertEqual((out, c['rows']), ({}, 0))
        self.assertEqual(len(notes), 1)


class TestItemFlags(unittest.TestCase):

    def test_flags_only_from_907_fields(self):
        self.assertEqual(O.item_flags({}), [])
        self.assertEqual(O.item_flags({'category': 'jt'}), [])
        self.assertEqual(O.item_flags({'product_deleted': 'Y', 'special_zz': 'N'}), [O.DELETED_FLAG])
        self.assertEqual(O.item_flags({'special_zz': 'yes'}), [O.SPECIAL_ZZ_FLAG])


# ---------------------------------------------------------------------------
# build_order_sheets on a staging input with sv907 / sv908 (made up)
# ---------------------------------------------------------------------------

def staging_input(with_new=True, with_log=True):
    def row(n, data):
        return {'night_id': NIGHT_ID, 'row_num': n, 'data': data}
    st = {
        '893': [row(1, {'Branch Code': '19', 'Product Code': 'TST908A', 'Stocked': 'Y',
                        'StockLevelMin': '40', 'StockLevelMax': '80'}),
                row(2, {'Branch Code': '19', 'Product Code': 'TST907Z', 'Stocked': 'Y',
                        'StockLevelMin': '10', 'StockLevelMax': '20'})],
        '894': [row(1, {'Branch Code': '19', 'Product Code': 'TST908A', 'On Hand': '5',
                        'Allocated': '0', 'Qty Sold 12M': '200', 'Description': 'Test item A',
                        'Main Supplier': 'TEST SUPPLY CO'}),
                row(2, {'Branch Code': '19', 'Product Code': 'TST907Z', 'On Hand': '1',
                        'Allocated': '0', 'Qty Sold 12M': '50', 'Description': 'Test item Z',
                        'Main Supplier': 'TEST SUPPLY CO'})],
        '846': [row(1, {'PO Number': '9001', 'Branch ID': '6', 'Product Code': 'TST908A',
                        'Stock Qty Outstanding': '30'})],
        '847': [row(1, {'Order Number': 'SO1', 'Branch ID': '6', 'Product Code': 'TST908A',
                        'Qty Outstanding': '1'})],
        '837': [row(1, {'Transfer Number': 'T1', 'Product Code': 'TST908A', 'From Branch Code': '11',
                        'To Branch Code': '19', 'Qty': '0'})],
        '866': [row(1, {'Branch Code': '19', 'Product Code': 'TST908A', 'PO Number': '9000',
                        'Receipt Number': 'R1', 'Receipt Date': '2026-12-01',
                        'Qty Received (Stock UOM)': '5'})],
    }
    load_log = []
    if with_new:
        st['908'] = [r908(1, qty='20'), r908(2, po='0', qty='0', po_qty='2'),
                     r908(3, linked='Transfer', reason='Linked Order', qty='3'), r908(4, cust='N')]
        st['907'] = [r907(1, item='TST908A'), r907(2, item='TST907Z', zz='Y', deleted='Y'),
                     r907(3, item='TST907ONLY')]
        if with_log:
            load_log = [log(907, 3), log(908, 4)]
    return {'run_date': RUN, 'items': {'TST908A': {'category': 'jt'}, 'TST907Z': {'category': 'jt'}},
            'supabase': {'latest_good_night': NIGHT, 'staging': st, 'load_log': load_log}}


class TestCli(unittest.TestCase):

    def run_cli(self, data):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, 'in.json')
            with open(src, 'w') as f:
                json.dump(data, f)
            out_dir = os.path.join(d, 'out')
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = CLI.main([src, '--out', out_dir])
            files = {}
            for name in sorted(os.listdir(out_dir)) if os.path.isdir(out_dir) else []:
                with open(os.path.join(out_dir, name), 'rb') as f:
                    files[name] = f.read()
        return code, out.getvalue(), err.getvalue(), files

    def test_counts_lines_and_no_codes_printed(self):
        code, out, err, files = self.run_cli(staging_input())
        self.assertEqual(code, 0, err)
        self.assertIn('SV 908 customer PO lines: rows=4, customer_y=3, customer_n=1, '
                      'flag_unreadable=0, customer_lines=3, transfer_linked_kept=1, '
                      'transfer_linked_excluded=0, saved_po_lines=1, saved_fallback_qty=1', out)
        self.assertIn('excluded_lines=1', out)
        self.assertIn('matched_846=1, unmatched_846=0', out)
        self.assertIn('SV 907 product groups: rows=3, codes=3, duplicate_codes=0, missing_headers=0, '
                      'with_product_group=3, special_zz=1, product_deleted=1', out)
        # The 907-only item's group is pure (both routed items are jt): routed by the fallback.
        self.assertIn('SV 907 category fallback: known_items_with_group=2, groups_pure=1, '
                      'groups_split=0, uncategorized_with_group=1, routed_pure_group=1, '
                      'left_split_group=0, left_unknown_group=0', out)
        self.assertIn('categories: with_category=3, with_907_group=3, both=3, '
                      'only_907_no_category_left_blank=0, category_no_907_group=0', out)
        for text in ('TST', '9001', 'Test Group', 'Test Customer', 'REF-T', 'TEST SUPPLY'):
            self.assertNotIn(text, out)
        self.assertTrue(any(n.endswith('.xlsx') for n in files))

    def test_old_style_input_unchanged(self):
        old = staging_input(with_new=False)
        old['supabase'].pop('load_log')
        code, out, err, files = self.run_cli(old)
        self.assertEqual(code, 0, err)
        self.assertNotIn('SV 908', out)
        self.assertNotIn('SV 907', out)
        # The same night with 908 / 907 rows that have no load_log row: not used,
        # and the sheets equal the old-style ones except for the one data note.
        code2, out2, _, files2 = self.run_cli(staging_input(with_log=False))
        self.assertEqual(code2, 0)
        self.assertIn('SV 908 customer PO lines: not used for this night', out2)
        self.assertEqual(sorted(files), sorted(files2))
        res_old = O.build_order_sheets(CLI.load_inputs(old), old['items'], RUN, RULES)
        new = staging_input(with_log=False)
        res_new = O.build_order_sheets(CLI.load_inputs(new), new['items'], RUN, RULES)
        strip = lambda xs: [x for x in xs if 'SV 90' not in x]  # noqa: E731
        for a, b in zip(res_old.sheets, res_new.sheets):
            self.assertEqual([(ln.item, ln.yard, ln.suggested, ln.check_reasons, strip(ln.review))
                              for ln in a.lines()],
                             [(ln.item, ln.yard, ln.suggested, ln.check_reasons, strip(ln.review))
                              for ln in b.lines()])

    def test_deleted_and_zz_flags_reach_the_line(self):
        data = staging_input()
        inputs = CLI.load_inputs(data)
        items, _ = S.items_from_sv907(NIGHT, {907: data['supabase']['staging']['907']},
                                      data['items'], data['supabase']['load_log'])
        res = O.build_order_sheets(inputs, items, RUN, RULES)
        z = [ln for s in res.sheets for ln in s.lines() if ln.item == 'TST907Z']
        self.assertTrue(z, 'TST907Z should be a review line (stocked, below BisTrack min)')
        for ln in z:
            self.assertEqual(ln.item_flags, [O.DELETED_FLAG, O.SPECIAL_ZZ_FLAG])
            self.assertIn(O.DELETED_FLAG, ' '.join(str(c) for c in O._line_cells(ln, False)))
        a = [ln for s in res.sheets for ln in s.lines() if ln.item == 'TST908A']
        self.assertTrue(all(ln.item_flags == [] for ln in a))


class TestProbeAggregates(unittest.TestCase):

    def table(self, rows):
        header = list(rows[0]['data'])
        return header, [[str(r['data'].get(h, '')) for h in header] for r in rows]

    def test_908_counts_only(self):
        h, rows = self.table([r908(1), r908(2, cust='N'), r908(3, po='0', qty='0', po_qty='2'),
                              r908(4, linked='Transfer', reason='Linked Order', branch='1')])
        out = '\n'.join(P.aggregates_908(h, rows))
        self.assertIn('SV 908 Customer PO: Y=3 N=1', out)
        self.assertIn('Linked Order=1|Linked Sales Order=2', out)
        self.assertIn('Sales Order=2|Transfer=1', out)
        self.assertIn('SV 908 rows with PO Number 0 or blank: 1', out)
        self.assertIn('Open Qty Stock Units 0 but Open Qty > 0: 1', out)
        self.assertIn('SV 908 distinct Branch ID: 2', out)
        for text in ('TST', '9001', 'Test Customer', 'REF-T'):
            self.assertNotIn(text, out)

    def test_labels_hidden_when_not_label_like(self):
        self.assertEqual(P._labels([f'free text {i}' for i in range(30)]),
                         'distinct=30 (values not shown)')
        self.assertEqual(P._labels(['x' * 60]), 'distinct=1 (values not shown)')

    def test_908_vs_846(self):
        h8, r8 = self.table([r908(1), r908(2, po='9002'), r908(3, po='0')])
        h6 = ['PO Number', 'Branch ID', 'Product Code', 'Stock Qty Outstanding']
        r6 = [['9001', '6.0', 'TST908A', '30'], ['9100', '6', 'TST908A', '1']]
        out = P.match_908_846(h8, r8, h6, r6)[0]
        self.assertIn('customer lines=3 matched_846=1 unmatched=2 (of which PO Number 0: 1)', out)
        self.assertIn('846 lines=2 with_customer_line=1', out)

    def test_907_counts_only(self):
        h, rows = self.table([r907(1), r907(2, item='TST907A', group=''), r907(3, item='zz_T', zz='Y'),
                              r907(4, item='TST907D', deleted='Y', l1='Other L1')])
        out = '\n'.join(P.aggregates_907(h, rows))
        self.assertIn('SV 907 rows=4 distinct_codes=3 duplicate_codes=1', out)
        self.assertIn('SV 907 blank Product Group: 1; distinct product groups: 1', out)
        self.assertIn('SV 907 distinct group_l1: 2', out)
        self.assertIn('SV 907 Special zz = Y: 1', out)
        self.assertIn('SV 907 Product Deleted = Y: 1', out)
        self.assertNotIn('TST', out)
        self.assertNotIn('Test Group', out)

    def test_probe_views_and_always_exit_zero(self):
        self.assertEqual(P.VIEWS, (845, 893, 846, 847, 837, 866, 907, 908, 782, 785, 786))
        # No credentials: login fails before any request (no network), still exit 0.
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as d, redirect_stdout(out):
            code = P.main({'BISTRACK_API_BASE_URL': '', 'RUNNER_TEMP': d})
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue(), 'login FAIL ExportError\n')


if __name__ == '__main__':
    unittest.main()
