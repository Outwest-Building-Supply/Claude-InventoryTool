"""Sheet builder tests (planner/sheet.py, 2026-12-15).

Fixtures in tests/fixtures/sheet_builder/ are made up: real product codes (so
the rules tables apply) with invented quantities, PO numbers and people. No
real names, prices or customers. Email tests use a made-up routing table and
people list passed in place of rules/email_routing.csv and rules/people.csv.

No network: the Supabase path is tested on rows built here.

Run: python3 -m unittest discover -s tests -v
"""
import copy
import inspect
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from planner import checks  # noqa: E402
from planner import rules as R  # noqa: E402
from planner import sheet as S  # noqa: E402

FIXTURES = os.path.join(ROOT, 'tests', 'fixtures', 'sheet_builder')
RULES = S.load_rules()


def fake_rules():
    """The real rules tables, with made-up people and routing for the email check."""
    rules = copy.deepcopy(RULES)
    rules['people'] = [{'person': p, 'status': 'active'} for p in ('BuyerA', 'LeadB', 'OutsiderC')]
    rules['email_routing'] = [{
        'rule_id': 'ERT1', 'message_type': 'test_vendor_order', 'yard': 'Grand Junction',
        'category_or_vendor': '', 'to_people': 'BuyerA', 'cc_people': 'LeadB', 'condition': '',
        'status': 'active'}]
    return rules


def fixture(name):
    with open(os.path.join(FIXTURES, name + '.json')) as f:
        return json.load(f)


def build(data, rules=None):
    return S.build_sheet(S.sheet_from_dict(data['sheet']), S.inputs_from_fixture(data['inputs']),
                         rules or fake_rules())


def review_of(result, item, yard=None):
    out = []
    for ln in result.lines:
        if ln.item == item and (yard is None or ln.yard == yard):
            out.extend(ln.review)
    return out


def blocks_of(result, check=None, item=None):
    return [b for b in result.blocks
            if (check is None or b['check'] == check) and (item is None or b['item'] == item)]


class TestCheckTable(unittest.TestCase):

    def test_every_check_is_placed(self):
        """Each check_* in planner/checks.py is either in the table or listed as not run."""
        names = {n[len('check_'):] for n, f in inspect.getmembers(checks, inspect.isfunction)
                 if n.startswith('check_')}
        placed = {s.name for s in S.CHECKS} | set(S.NOT_RUN)
        self.assertEqual(names, placed)
        self.assertFalse({s.name for s in S.CHECKS} & set(S.NOT_RUN))
        self.assertEqual(set(S._RUNNERS), {s.name for s in S.CHECKS})

    def test_hub_checks_only_on_hub_sheet(self):
        for st in (S.VENDOR_ORDER, S.TRANSFER):
            names = S.checks_for(st, 'Grand Junction')
            self.assertNotIn('hub_items', names)
            self.assertNotIn('gj_hub_minmax', names)
        self.assertIn('hub_items', S.checks_for(S.HUB, 'Montrose'))
        self.assertNotIn('gj_hub_minmax', S.checks_for(S.HUB, 'Montrose'))
        self.assertIn('gj_hub_minmax', S.checks_for(S.HUB, 'Grand Junction'))

    def test_email_check_everywhere_transfer_sense_not_on_vendor_order(self):
        for st in S.SHEET_TYPES:
            self.assertIn('email_recipients', S.checks_for(st, 'Grand Junction'))
        self.assertNotIn('transfer_sense', S.checks_for(S.VENDOR_ORDER))
        self.assertNotIn('vendor_minimum', S.checks_for(S.TRANSFER))


class TestVendorOrder(unittest.TestCase):

    def test_clean_sheet_becomes_a_draft(self):
        result = build(fixture('vendor_order_gj'))
        self.assertFalse(result.blocked, result.blocks)
        self.assertIsNotNone(result.draft)
        for name in ('vendor_minimum', 'pack_size', 'free_stock', 'customer_po',
                     'transfers_not_stock', 'stocked_zero_minmax', 'deterministic',
                     'email_recipients'):
            self.assertIn(name, result.checks_run)
        self.assertNotIn('hub_items', result.checks_run)
        self.assertEqual(result.draft['lines'][0]['item'], '2310')
        self.assertEqual(review_of(result, '2310'), [])

    def test_under_truck_minimum_blocks_and_no_draft(self):
        data = fixture('vendor_order_gj')
        data['sheet']['lines'][0]['qty'] = 49          # error 1 shape: 49 ctn vs 80
        result = build(data)
        self.assertTrue(result.blocked)
        self.assertIsNone(result.draft)
        self.assertTrue(blocks_of(result, 'vendor_minimum', '2310'))

    def test_stock_used_over_free_blocks(self):
        data = fixture('vendor_order_gj')
        data['inputs']['datasets']['stock'][0]['allocated'] = 4   # free 6 < used 10
        result = build(data)
        self.assertTrue(blocks_of(result, 'free_stock', '2310'))
        self.assertIsNone(result.draft)

    def test_line_without_vendor_rule_is_flagged_not_guessed(self):
        data = fixture('vendor_order_gj')
        data['sheet']['lines'][0]['vendor_rule'] = ''
        result = build(data)
        self.assertNotIn('vendor_minimum', result.checks_run)
        self.assertTrue(any('no vendor_rule' in m for m in review_of(result, '2310')))

    def test_network_supply_with_transfers_counted_blocks(self):
        data = fixture('vendor_order_gj')
        data['sheet']['lines'][0]['network_supply'] = 35   # 33 + the transfer of 2
        result = build(data)
        self.assertTrue(blocks_of(result, 'transfers_not_stock', '2310'))


class TestErrorFourCustomerPO(unittest.TestCase):
    """Error 4: today's buyer-maintained list, through check_customer_po."""

    def data(self):
        data = fixture('vendor_order_gj')
        ds = data['inputs']['datasets']
        ds['open_pos'].append({'po': 'T-200', 'yard': 'Grand Junction', 'item': '2310', 'qty': 15})
        ds['customer_po_lines'] = [{'po': 'T-200', 'yard': 'Grand Junction', 'item': '2310', 'qty': 15}]
        return data

    def test_exclusion_is_flagged_and_supply_excludes_it(self):
        result = build(self.data())                     # sheet shows 33: customer PO left out
        self.assertFalse(blocks_of(result, 'transfers_not_stock'))
        msgs = review_of(result, '2310')
        self.assertTrue(any(m.startswith('customer_po:') and 'T-200' in m for m in msgs), msgs)

    def test_counting_the_customer_po_blocks(self):
        data = self.data()
        data['sheet']['lines'][0]['network_supply'] = 48   # 33 + the customer's 15
        self.assertTrue(blocks_of(build(data), 'transfers_not_stock', '2310'))

    def test_no_list_means_not_checked(self):
        data = self.data()
        data['inputs']['datasets']['customer_po_lines'] = None
        result = build(data)
        self.assertIn('customer_po', result.checks_not_run)
        self.assertIn('transfers_not_stock', result.checks_not_run)
        self.assertTrue(any('customer_po: not checked' in m for m in review_of(result, '2310')))


class TestTransferSheet(unittest.TestCase):

    def test_missing_846_847_866_flag_never_block(self):
        result = build(fixture('transfer_missing_views'))
        self.assertFalse(result.blocked, result.blocks)
        self.assertIsNotNone(result.draft)
        msgs = review_of(result, '58DS8')
        self.assertTrue(any('SV 846' in m and m.startswith('customer_po: not checked') for m in msgs))
        self.assertTrue(any('SV 847' in m for m in msgs))
        self.assertIn('transfer_sense', result.checks_run)
        self.assertNotIn('vendor_minimum', result.checks_run + list(result.checks_not_run))

    def test_history_merge_hm0002_flagged_not_applied(self):
        result = build(fixture('transfer_missing_views'))
        msgs = review_of(result, '58DS8')
        self.assertTrue(any('HM0002' in m and 'undecided' in m for m in msgs), msgs)
        hm = {r['rule_id']: r for r in RULES['history_merges']}
        for rid in ('HM0002', 'HM0003'):            # unchanged in the tables
            self.assertEqual((hm[rid]['status'], hm[rid]['pending_on']), ('active', ''))

    def test_receiving_yard_sold_none_blocks(self):
        data = fixture('transfer_missing_views')
        data['inputs']['datasets']['sales_12m'][0]['sold_12m'] = 0
        result = build(data)
        self.assertTrue(blocks_of(result, 'transfer_sense', '58DS8'))
        self.assertIsNone(result.draft)

    def test_sales_missing_flags_transfer_not_checked(self):
        data = fixture('transfer_missing_views')
        data['inputs']['datasets']['sales_12m'] = None
        result = build(data)
        self.assertIn('transfer_sense', result.checks_not_run)
        self.assertTrue(any(m.startswith('transfer_sense: not checked') for m in review_of(result, '58DS8')))
        self.assertFalse(any('HM0002' in m for m in review_of(result, '58DS8')))

    def test_bistrack_minmax_differs_from_active_rule_is_flagged(self):
        result = build(fixture('transfer_missing_views'))
        self.assertTrue(any('MM0412' in m for m in review_of(result, '58DS8')))

    def test_transfer_line_needs_from_yard(self):
        data = fixture('transfer_missing_views')
        data['sheet']['lines'][0]['from_yard'] = ''
        with self.assertRaises(ValueError):
            build(data)


class TestHubSheet(unittest.TestCase):

    def test_wrong_items_and_missing_gj_minmax_block(self):
        result = build(fixture('hub_gj_wrong_items'))
        self.assertTrue(result.blocked)
        self.assertIsNone(result.draft)
        self.assertTrue(blocks_of(result, 'hub_items', 'LD'))
        self.assertFalse(blocks_of(result, 'hub_items', 'DGLW424'))
        self.assertTrue(blocks_of(result, 'gj_hub_minmax', '3260'))   # agreed 20/39 missing
        self.assertFalse(blocks_of(result, 'gj_hub_minmax', 'DGLW424'))

    def test_other_hub_does_not_run_gj_minmax(self):
        data = fixture('hub_gj_wrong_items')
        data['sheet']['hub_yard'] = 'Montrose'
        for ln in data['sheet']['lines']:
            ln['yard'] = 'Montrose'
        result = build(data)
        self.assertNotIn('gj_hub_minmax', result.checks_run)
        self.assertNotIn('gj_hub_minmax', result.checks_not_run)
        self.assertIn('hub_items', result.checks_run)

    def test_hub_sheet_needs_hub_yard(self):
        data = fixture('hub_gj_wrong_items')
        data['sheet']['hub_yard'] = ''
        with self.assertRaises(ValueError):
            build(data)


class TestPendingAndSkips(unittest.TestCase):

    def one_line_sheet(self, item, yard, qty, **extra):
        data = fixture('vendor_order_gj')
        data['sheet']['email'] = None
        data['sheet']['lines'] = [dict({'item': item, 'yard': yard, 'qty': qty, 'unit': 'ctn'}, **extra)]
        ds = data['inputs']['datasets']
        ds['stock'].append({'yard': yard, 'item': item, 'on_hand': 0, 'allocated': 0})
        return data

    def test_active_row_with_pending_on_is_flagged(self):
        result = build(self.one_line_sheet('3210', 'Grand Junction', 10))   # MM0679
        self.assertTrue(any('MM0679' in m for m in review_of(result, '3210')))

    def test_durango_hold_flagged_nothing_suggested(self):
        result = build(self.one_line_sheet('DWS4-13-20', 'Durango', 10, category='CertainTeed grid'))
        msgs = review_of(result, 'DWS4-13-20')
        self.assertTrue(any('SK0445' in m for m in msgs), msgs)
        self.assertTrue(any('HB0051' in m for m in msgs), msgs)

    def test_pack_rule_pending_flag_not_duplicated(self):
        result = build(self.one_line_sheet('QST6-13-20', 'Montrose', 360))   # PK0233
        msgs = review_of(result, 'QST6-13-20')
        waits = [m for m in msgs if 'PK0233' in m and 'still waits on' in m]
        self.assertEqual(len(waits), 1, msgs)              # the check's flag, not a second copy
        self.assertTrue(waits[0].startswith('pack_size:'))
        self.assertFalse(any(m.startswith('pending: PK0233') for m in msgs))

    def test_vendor_note_pending_flagged_by_vendor(self):
        result = build(self.one_line_sheet('3210', 'Montrose', 10, vendor='Prime Source'))  # VN0006
        self.assertTrue(any('VN0006' in m for m in review_of(result, '3210')))

    def test_expired_hold_not_flagged(self):
        holds = [r for r in RULES['item_skips'] if r['rule_id'] == 'SK0305']   # GJ DVTCP, expired 12/14
        self.assertEqual(holds[0]['expires_on'], '2026-12-14')
        result = build(self.one_line_sheet('DVTCP', 'Grand Junction', 10))
        self.assertFalse(any('SK0305' in m for m in review_of(result, 'DVTCP')))


class TestEmailAndNotes(unittest.TestCase):

    def test_wrong_to_blocks(self):
        data = fixture('vendor_order_gj')
        data['sheet']['email']['to'] = ['BuyerA', 'OutsiderC']
        result = build(data)
        self.assertTrue(any(b['check'] == 'email_recipients' and b['detail'].get('person') == 'OutsiderC'
                            for b in result.blocks))
        self.assertIsNone(result.draft)

    def test_no_email_is_a_sheet_flag(self):
        data = fixture('vendor_order_gj')
        data['sheet']['email'] = None
        result = build(data)
        self.assertIn('email_recipients', result.checks_not_run)
        self.assertTrue(any(m.startswith('email_recipients:') for m in result.review))
        self.assertFalse(result.blocked)

    def test_old_note_is_flagged(self):
        data = fixture('vendor_order_gj')
        data['sheet']['lines'][0]['notes'] = [
            {'note_date': '2026-11-01', 'source': 'buyers.json notes', 'text': 'made-up note'}]
        result = build(data)
        self.assertIn('note_currency', result.checks_run)
        self.assertTrue(any(m.startswith('note_currency:') for m in review_of(result, '2310')))


class TestDeterministic(unittest.TestCase):

    def test_same_input_same_output_any_row_order(self):
        data = fixture('transfer_missing_views')
        data['sheet']['lines'].append({'item': '58DS8', 'yard': 'Grand Junction',
                                       'from_yard': 'Glenwood Springs', 'qty': 40, 'unit': 'sheet'})
        first = build(data).as_json()
        shuffled = copy.deepcopy(data)
        shuffled['sheet']['lines'].reverse()
        for rows in shuffled['inputs']['datasets'].values():
            if rows:
                rows.reverse()
        self.assertEqual(first, build(shuffled).as_json())
        self.assertEqual(first, build(data).as_json())

    def test_inputs_not_changed(self):
        data = fixture('vendor_order_gj')
        sheet = S.sheet_from_dict(data['sheet'])
        inputs = S.inputs_from_fixture(data['inputs'])
        before = (json.dumps([vars(ln) for ln in sheet.lines], default=str),
                  json.dumps(inputs.datasets, sort_keys=True))
        S.build_sheet(sheet, inputs, fake_rules())
        after = (json.dumps([vars(ln) for ln in sheet.lines], default=str),
                 json.dumps(inputs.datasets, sort_keys=True))
        self.assertEqual(before, after)


class TestStagingLoader(unittest.TestCase):
    """Supabase rows as already fetched (no network)."""

    yards = R.load_table('yards')
    night = [{'id': 7, 'status': 'passed'}]

    def staging(self):
        return {
            893: [
                {'night_id': 7, 'row_num': 2, 'data': {'Branch Code': '19', 'Product Code': '2310',
                                                       'Stocked': 'Y', 'StockLevelMin': '80',
                                                       'StockLevelMax': '160'}},
                {'night_id': 7, 'row_num': 1, 'data': {'Branch Code': '99', 'Product Code': '2310',
                                                       'Stocked': 'Y', 'StockLevelMin': '1',
                                                       'StockLevelMax': '2'}},
                {'night_id': 6, 'row_num': 1, 'data': {'Branch Code': '11', 'Product Code': '2310',
                                                       'Stocked': 'Y', 'StockLevelMin': '1',
                                                       'StockLevelMax': '2'}},
            ],
            837: [
                {'night_id': 7, 'row_num': 1, 'data': {'Transfer Number': 'X-9', 'Product Code': '2310',
                                                       'From Branch Code': '11', 'To Branch Code': '19',
                                                       'Qty': '4'}},
            ],
            894: [
                {'night_id': 7, 'row_num': 1, 'data': {'Branch Code': '19', 'Branch': 'Test Yard',
                                                       'Product Code': 'TEST-1', 'On Hand': '10',
                                                       'Allocated': '2', 'Qty Sold 12M': '120'}},
                {'night_id': 7, 'row_num': 2, 'data': {'Branch Code': '98', 'Branch': 'Test Yard',
                                                       'Product Code': 'TEST-1', 'On Hand': '1',
                                                       'Allocated': '0', 'Qty Sold 12M': '1'}},
            ],
            846: [
                {'night_id': 7, 'row_num': 1, 'data': {'PO Number': 'PO-T1', 'PurchaseOrderID': '1',
                                                       'Branch ID': '6', 'Branch': '19',
                                                       'Product Code': 'TEST-1',
                                                       'Stock Qty Outstanding': '5'}},
                {'night_id': 7, 'row_num': 2, 'data': {'PO Number': 'PO-T2', 'PurchaseOrderID': '2',
                                                       'Branch ID': '99', 'Branch': '19',
                                                       'Product Code': 'TEST-1',
                                                       'Stock Qty Outstanding': '5'}},
            ],
            847: [
                {'night_id': 7, 'row_num': 1, 'data': {'Order Number': 'SO-T1', 'Branch ID': 1.0,
                                                       'Branch': 'Test Yard', 'Product Code': 'TEST-2',
                                                       'Qty Outstanding': '3'}},
            ],
            866: [
                {'night_id': 7, 'row_num': 1, 'data': {'Receipt Date': '2026-12-01', 'Branch Code': '18',
                                                       'Product Code': 'TEST-1', 'Supplier Code': 'SUP-T',
                                                       'PO Number': 'PO-T0', 'Receipt Number': 'R-T1',
                                                       'Qty Received (Stock UOM)': '7', 'Stock UOM': 'EA',
                                                       'Cost per Stock Unit': '1',
                                                       'Landed Cost per Stock Unit': '1'}},
            ],
        }

    def test_no_good_night_refuses(self):
        inputs = S.inputs_from_staging([], self.staging(), self.yards)
        self.assertTrue(inputs.refusal)
        result = S.build_sheet(S.sheet_from_dict(fixture('vendor_order_gj')['sheet']), inputs, fake_rules())
        self.assertTrue(result.blocked)
        self.assertIsNone(result.draft)
        self.assertEqual(result.checks_run, [])

    def test_maps_all_five_views(self):
        inputs = S.inputs_from_staging(self.night, self.staging(), self.yards)
        self.assertEqual(inputs.refusal, '')
        self.assertEqual(inputs.datasets['setup'],
                         [{'yard': 'Grand Junction', 'item': '2310', 'stocked': 'Y', 'min': 80, 'max': 160}])
        self.assertEqual(inputs.datasets['open_transfers'],
                         [{'transfer': 'X-9', 'item': '2310', 'from': 'Glenwood Springs',
                           'to': 'Grand Junction', 'qty': 4}])
        self.assertEqual(inputs.datasets['stock'],
                         [{'yard': 'Grand Junction', 'item': 'TEST-1', 'on_hand': 10, 'allocated': 2}])
        self.assertEqual(inputs.datasets['sales_12m'],
                         [{'yard': 'Grand Junction', 'item': 'TEST-1', 'sold_12m': 120}])
        self.assertEqual(inputs.datasets['receipt_costs'],
                         [{'yard': 'Montrose', 'item': 'TEST-1', 'po': 'PO-T0', 'receipt': 'R-T1',
                           'receipt_date': '2026-12-01', 'qty_received': 7}])
        for name in ('setup', 'open_transfers', 'stock', 'sales_12m', 'open_pos', 'open_sos',
                     'receipt_costs'):
            self.assertNotIn(name, inputs.missing)
        self.assertFalse(any('not confirmed' in why for why in inputs.missing.values()))

    def test_846_847_branch_id_maps_to_yard(self):
        inputs = S.inputs_from_staging(self.night, self.staging(), self.yards)
        # Branch ID 6 is Grand Junction; the 'Branch' column ('19') is never read as a yard code.
        self.assertEqual(inputs.datasets['open_pos'],
                         [{'po': 'PO-T1', 'yard': 'Grand Junction', 'item': 'TEST-1', 'qty': 5}])
        # Branch ID 1.0 (a float) is Glenwood Springs.
        self.assertEqual(inputs.datasets['open_sos'],
                         [{'so': 'SO-T1', 'yard': 'Glenwood Springs', 'item': 'TEST-2', 'qty': 3}])

    def test_branch_id_text_forms(self):
        for value in ('8', ' 8 ', '8.0', 8, 8.0):
            self.assertEqual(S._branch_key(value), '8', value)

    def test_unknown_branch_id_skipped_with_note(self):
        inputs = S.inputs_from_staging(self.night, self.staging(), self.yards)
        self.assertTrue(any(n.startswith('SV 846 row 2') and "unknown branch id '99'" in n
                            for n in inputs.notes), inputs.notes)
        self.assertNotIn('PO-T2', [r['po'] for r in inputs.datasets['open_pos']])

    def test_unknown_branch_code_skipped_with_note(self):
        inputs = S.inputs_from_staging(self.night, self.staging(), self.yards)
        self.assertTrue(any("SV 893 row 1: unknown yard code '99'" in n for n in inputs.notes))
        self.assertTrue(any("SV 894 row 2: unknown yard code '98'" in n for n in inputs.notes))
        self.assertEqual(len(inputs.datasets['stock']), 1)

    def test_column_map_override_replaces_default(self):
        maps = {894: (('stock', {'yard_code': 'BC', 'item': 'Code', 'on_hand': 'OH',
                                 'allocated': 'Alloc'}), ('sales_12m', None))}
        staging = self.staging()
        staging[894] = [{'night_id': 7, 'row_num': 1,
                         'data': {'BC': '19', 'Code': 'TEST-1', 'OH': '10', 'Alloc': '0'}}]
        inputs = S.inputs_from_staging(self.night, staging, self.yards, column_maps=maps)
        self.assertEqual(inputs.datasets['stock'],
                         [{'yard': 'Grand Junction', 'item': 'TEST-1', 'on_hand': 10, 'allocated': 0}])
        self.assertIn('no column map', inputs.missing['sales_12m'])

    def test_staging_sheet_flags_missing_stock(self):
        staging = self.staging()
        del staging[894]
        inputs = S.inputs_from_staging(self.night, staging, self.yards)
        result = S.build_sheet(S.sheet_from_dict(fixture('vendor_order_gj')['sheet']), inputs, fake_rules())
        self.assertIn('free_stock', result.checks_not_run)
        self.assertTrue(any(m.startswith('free_stock: not checked') for m in review_of(result, '2310')))
        self.assertTrue(any('unknown yard code' in m for m in result.review))


if __name__ == '__main__':
    unittest.main()
