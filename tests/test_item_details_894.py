"""Item description and supplier from SmartView 894 (planner/sheet.py items_from_sv894,
scripts/build_order_sheets.py). Made-up data only."""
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

from planner import order_sheets as O  # noqa: E402
from planner import sheet as S  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    'build_order_sheets_894', os.path.join(ROOT, 'scripts', 'build_order_sheets.py'))
CLI = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CLI)

FIXTURE = os.path.join(ROOT, 'tests', 'fixtures', 'order_sheets', 'weekly.json')
RULES = S.load_rules()
NIGHT = [{'id': 7, 'status': 'passed'}]
GW = 'Glenwood Springs'


def row(code, desc, supplier, branch='GW', night=7, n=1):
    return {'night_id': night, 'row_num': n,
            'data': {'Branch Code': branch, 'Product Code': code, 'Description': desc,
                     'Main Supplier Code': 'ZZ01', 'Main Supplier': supplier,
                     'Supplier Source': 'Test', 'On Hand': 1, 'Allocated': 0,
                     'Qty Sold 12M': 0}}


class TestItemsFromSv894(unittest.TestCase):

    def test_fills_blank_description_and_vendor(self):
        staging = {894: [row('TST1', 'Test widget 10ft', 'TEST SUPPLY CO'),
                         row('TST1', 'Test widget 10ft', 'TEST SUPPLY CO', branch='GJ', n=2),
                         row('TST2', 'Test gadget', 'OTHER TEST CO', n=3)]}
        items = {'TST1': {'description': '', 'category': 'jt'}}
        out, counts = S.items_from_sv894(NIGHT, staging, items)
        self.assertEqual(out['TST1'], {'description': 'Test widget 10ft',
                                       'vendor': 'TEST SUPPLY CO', 'category': 'jt'})
        self.assertEqual(out['TST2'], {'description': 'Test gadget', 'vendor': 'OTHER TEST CO'})
        self.assertEqual(counts['filled_description'], 2)
        self.assertEqual(counts['filled_vendor'], 2)
        self.assertEqual(items['TST1']['description'], '')   # input not changed in place

    def test_never_invents_category_cost_or_abc(self):
        out, _ = S.items_from_sv894(NIGHT, {894: [row('TST2', 'Test gadget', 'OTHER TEST CO')]}, {})
        for key in ('category', 'hub_group', 'unit_cost', 'abc', 'vendor_rule'):
            self.assertNotIn(key, out['TST2'])

    def test_explicit_items_value_is_kept(self):
        staging = {894: [row('TST1', 'Desc from 894', 'SUPPLIER FROM 894')]}
        items = {'TST1': {'description': 'Buyer description', 'vendor': 'BUYER VENDOR'}}
        out, counts = S.items_from_sv894(NIGHT, staging, items)
        self.assertEqual(out['TST1']['description'], 'Buyer description')
        self.assertEqual(out['TST1']['vendor'], 'BUYER VENDOR')
        self.assertEqual(counts['filled_description'] + counts['filled_vendor'], 0)

    def test_disagreeing_rows_leave_field_blank(self):
        staging = {894: [row('TST1', 'Same desc', 'SUPPLIER A', branch='GW', n=1),
                         row('TST1', 'Same desc', 'SUPPLIER B', branch='GJ', n=2),
                         row('TST3', 'Desc one', 'SAME SUPPLIER', branch='GW', n=3),
                         row('TST3', 'Desc two', 'SAME SUPPLIER', branch='GJ', n=4)]}
        out, counts = S.items_from_sv894(NIGHT, staging, {})
        self.assertNotIn('vendor', out['TST1'])
        self.assertEqual(out['TST1']['description'], 'Same desc')
        self.assertNotIn('description', out['TST3'])
        self.assertEqual(out['TST3']['vendor'], 'SAME SUPPLIER')
        self.assertEqual(counts['conflict_vendor'], 1)
        self.assertEqual(counts['conflict_description'], 1)

    def test_other_nights_and_failed_night_ignored(self):
        staging = {894: [row('TST1', 'Old night desc', 'OLD SUPPLIER', night=6)]}
        out, _ = S.items_from_sv894(NIGHT, staging, {})
        self.assertEqual(out, {})
        out, _ = S.items_from_sv894([], {894: [row('TST1', 'D', 'S')]}, {})
        self.assertEqual(out, {})

    def test_filled_item_without_category_is_still_unrouted(self):
        # 1506 has no items entry in the fixture. Give it a description and a supplier that
        # has a Glenwood vendor routing row: with no category it must still be Unrouted.
        staging = {894: [row('1506', 'Test filled description', 'WESTERN PACIFIC')]}
        items, _ = S.items_from_sv894(NIGHT, staging, {})
        self.assertNotIn('category', items['1506'])
        r = O.route(GW, '1506', items['1506'], RULES, '2026-12-15')
        self.assertEqual(r.sheet, O.UNROUTED)
        self.assertIn('no item details', r.review)
        with open(FIXTURE) as f:
            data = json.load(f)
        data['items'].update(items)
        res = O.build_order_sheets(S.inputs_from_fixture(data), data['items'], data['run_date'],
                                   RULES)
        unrouted = next(s for s in res.sheets if s.key == O.UNROUTED)
        self.assertTrue(any(ln.item == '1506' and ln.yard == GW for ln in unrouted.lines()))
        for s in res.sheets:
            if s.key != O.UNROUTED:
                self.assertFalse(any(ln.item == '1506' for ln in s.lines()), s.key)


class TestCli894(unittest.TestCase):

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = CLI.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_fixture_items_used_as_given(self):
        with open(FIXTURE) as f:
            data = json.load(f)
        given = []
        orig = CLI.O.build_order_sheets

        def spy(inputs, items, *a, **kw):
            given.append(items)
            return orig(inputs, items, *a, **kw)
        CLI.O.build_order_sheets = spy
        try:
            with tempfile.TemporaryDirectory() as d:
                code, out, _ = self.run_cli(FIXTURE, '--out', d)
        finally:
            CLI.O.build_order_sheets = orig
        self.assertEqual(code, 0)
        self.assertEqual(given, [data['items']])
        self.assertNotIn('SV 894 item details', out)

    def test_staging_prints_counts_only(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, 'in.json')
            with open(src, 'w') as f:
                json.dump({'run_date': '2026-12-15', 'items': {},
                           'supabase': {'latest_good_night': NIGHT,
                                        'staging': {'894': [
                                            row('TST1', 'Secret test desc', 'SECRET SUPPLIER A'),
                                            row('TST1', 'Secret test desc', 'SECRET SUPPLIER B',
                                                branch='GJ', n=2)]}}}, f)
            code, out, _ = self.run_cli(src, '--out', os.path.join(d, 'out'))
        self.assertEqual(code, 0)
        self.assertIn('SV 894 item details: filled_description=1, filled_vendor=0, '
                      'conflict_description=0, conflict_vendor=1', out)
        for text in ('TST1', 'Secret', 'SECRET'):
            self.assertNotIn(text, out)


if __name__ == '__main__':
    unittest.main()
