"""Buyer order sheets (planner/order_sheets.py, planner/xlsx.py, scripts/build_order_sheets.py).

The fixture tests/fixtures/order_sheets/weekly.json is made up: real product
codes so the rules tables apply; invented quantities, costs, PO numbers and
descriptions. No customers, no real prices. Every other override in the rules
for an item in the fixture is given stock above its min so only the lines
the tests name come out.

No network. Run: python3 -m unittest discover -s tests -v
"""
import copy
import importlib.util
import io
import re
import json
import os
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from xml.etree import ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from planner import order_sheets as O  # noqa: E402
from planner import rules as R  # noqa: E402
from planner import sheet as S  # noqa: E402
from planner import xlsx as X  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    'build_order_sheets', os.path.join(ROOT, 'scripts', 'build_order_sheets.py'))
CLI = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CLI)

FIXTURE = os.path.join(ROOT, 'tests', 'fixtures', 'order_sheets', 'weekly.json')
RULES = S.load_rules()
GJ, GW, EA, MO, DU = 'Grand Junction', 'Glenwood Springs', 'Eagle', 'Montrose', 'Durango'
NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}


def fixture():
    with open(FIXTURE) as f:
        return json.load(f)


def build(data=None, rules=None, **kw):
    data = data or fixture()
    return O.build_order_sheets(S.inputs_from_fixture(data), data['items'], data['run_date'],
                                rules if rules is not None else RULES, **kw)


_RESULT = None


def result():
    global _RESULT
    if _RESULT is None:
        _RESULT = build()
    return _RESULT


def sheet(res, key):
    return next(s for s in res.sheets if s.key == key)


def tab(bs, name):
    return next(t for t in bs.tabs if t.name == name)


def po_items(t):
    return {ln.item for ls in t.po.values() for ln in ls}


def check_line(bs, item, yard):
    return next(ln for ln in bs.lines() if ln.in_check and ln.item == item and ln.yard == yard)


def one_yard_conflict(rules):
    """A made-up conflict like the old MM0665..MM0669 one (retired 2026-12-21, PR #40):
    an item stocked at one other yard (stocked_at_one_yard) that also has an agreed
    GJ hub default, so error 11 wants it on the hub sheet and error 6 forbids it."""
    rules = copy.deepcopy(rules)
    rules['hub_items'].append({
        'rule_id': 'HBZQ1', 'hub_yard': MO, 'item': '^ZQ-CT', 'match_type': 'code_regex',
        'category': 'Testvendor grid', 'spoke_yards': '', 'hub_role': 'stocked_at_one_yard',
        'buyer': '', 'source_file': 'STATUS.md', 'source_ref': 'test', 'said_by': 'test',
        'source_date': '2026-12-15', 'status': 'active', 'conflict_id': '', 'notes': '',
        'decision_ref': '', 'pending_on': ''})
    rules['minmax_overrides'].append({
        'rule_id': 'MMZQ1', 'yard': GJ, 'item': 'ZQ-CT1', 'min_qty': '0', 'max_qty': '0',
        'reason': 'made up', 'source_file': 'STATUS.md', 'source_ref': 'gj_hub_defaults.set.ZQ-CT1',
        'said_by': 'test', 'source_date': '2026-12-15', 'status': 'active', 'conflict_id': '',
        'notes': '', 'decision_ref': '', 'pending_on': ''})
    return rules


def retire(rules, ids):
    rules = copy.deepcopy(rules)
    for r in rules['hub_items']:
        if r['rule_id'] in ids:
            r['status'] = 'retired'
    return rules


def cells(xml_bytes):
    """All cell texts / values of one worksheet, row by row, placed by column
    (blank cells are not written, so position comes from the cell reference)."""
    root = ET.fromstring(xml_bytes)
    out = []
    for row in root.iter(f'{{{NS["m"]}}}row'):
        vals = {}
        for c in row.findall('m:c', NS):
            col = 0
            for ch in re.match(r'[A-Z]+', c.get('r')).group(0):
                col = col * 26 + ord(ch) - 64
            t = c.find('m:is/m:t', NS)
            v = c.find('m:v', NS)
            vals[col] = t.text if t is not None else (v.text if v is not None else None)
        n = max(vals) if vals else 0
        out.append([vals.get(i) for i in range(1, n + 1)])
    return out


class TestRoutingPerBuyer(unittest.TestCase):

    def test_glenwood_category_buyers(self):
        res = result()
        self.assertEqual(po_items(tab(sheet(res, 'Edwin'), 'Glenwood - Edwin')), {'B41210', 'B43410'})
        self.assertEqual(po_items(tab(sheet(res, 'Lupita'), 'Glenwood - Lupita')), {'CS1145', 'D100'})

    def test_vendor_row_beats_category(self):
        # B43410 is a 'mask' item (Lupita by category) but the vendor is Western Pacific: Edwin (ER0060).
        ln = next(ln for ln in sheet(result(), 'Edwin').lines() if ln.item == 'B43410')
        self.assertIn('ER0060', ln.route.rule_ids)
        # Eagle Prime Source goes to Juliana (ER0058), not by category.
        ln = next(ln for ln in sheet(result(), 'Juliana').lines() if ln.item == 'CBE38')
        self.assertIn('ER0058', ln.route.rule_ids)

    def test_file_names_follow_gen_py(self):
        files = {s['sheet']: s['file'] for s in O.summary(result())['sheets']}
        self.assertEqual(files['Edwin'], 'Order-Sheet_Glenwood_Edwin_2026-12-15.xlsx')
        # The hub work is two workbooks (ER0071 / ER0072, Max 2026-12-21): ACT / grid and GJ
        # hub transfers for Hugh; insulation for Kaleo + Hugh (only when it has lines).
        self.assertEqual(files[O.HUB_SHEET], 'Order-Sheet_Hub-ACT-Grid_Hugh_2026-12-15.xlsx')
        self.assertEqual(files[O.COLORISTS], 'Order-Sheet_Stucco-Plaster_Colorists_2026-12-15.xlsx')

    def test_route_examples(self):
        d = '2026-12-15'
        r = O.route(GW, 'X', {'category': 'jt'}, RULES, d)
        self.assertEqual((r.sheet, r.tab, r.kind), ('Edwin', 'Glenwood - Edwin', 'po'))
        r = O.route(GW, 'X', {'category': 'steel'}, RULES, d)
        self.assertEqual(r.sheet, 'Max')                       # ER0002, through January
        r = O.route(GW, 'X', {'category': 'steel'}, RULES, '2027-02-08')
        self.assertEqual(r.sheet, O.UNROUTED)                  # ER0002 Max vs ER0056 Cody: rule 11
        self.assertIn('ER0056', r.review)
        r = O.route(GW, 'OKON', {'category': 'mask'}, RULES, d)
        self.assertEqual(r.sheet, 'Lupita')
        r = O.route(GJ, 'SWIRE20', {'category': 'other'}, RULES, d)
        self.assertEqual(r.sheet, 'Chris')

    def test_no_item_details_is_unrouted(self):
        r = O.route(GW, '1506', {}, RULES, '2026-12-15')
        self.assertEqual(r.sheet, O.UNROUTED)
        self.assertIn('no item details', r.review)
        bs = sheet(result(), O.UNROUTED)
        ln = check_line(bs, '1506', GW)
        self.assertIsNone(ln.line_amount)

    def test_hub_items_conflict_is_unrouted(self):
        rules = copy.deepcopy(RULES)
        rules['hub_items'].append({'rule_id': 'HBT1', 'hub_yard': MO, 'item': 'B41210',
                                   'match_type': 'code', 'category': 'test', 'spoke_yards': GW,
                                   'hub_role': 'hub_buys_for_network', 'buyer': '',
                                   'status': 'active'})
        rules['hub_items'].append({'rule_id': 'HBT2', 'hub_yard': EA, 'item': 'B41210',
                                   'match_type': 'code', 'category': 'test', 'spoke_yards': GW,
                                   'hub_role': 'hub_buys_for_network', 'buyer': '',
                                   'status': 'active'})
        r = O.route(GW, 'B41210', {'category': 'jt'}, rules, '2026-12-15')
        self.assertEqual(r.sheet, O.UNROUTED)
        self.assertIn('rule 11', r.review)


class TestHubAndStucco(unittest.TestCase):

    def test_hub_lines_on_hub_sheet_tabs(self):
        bs = sheet(result(), O.HUB_SHEET)
        names = {t.name for t in bs.tabs}
        self.assertIn('GJ - Hugh', names)                     # GJ grid PO (HB0002, ER0072)
        self.assertIn('Glenwood - Hugh + Kaleo', names)       # Glenwood hub transfer (ER0011, gen.py:344)
        dxl = next(ln for ln in bs.lines() if ln.item == 'DXL216')
        self.assertEqual((dxl.kind, dxl.route.from_yard), ('transfer', GJ))

    def test_hub_sheet_not_blocked_by_retired_one_yard_defaults(self):
        """Max 2026-12-21 (PR #40): the one-yard GJ hub defaults (MM0665..MM0669,
        0/0) are retired, so error 11 no longer asks for them on the hub sheet and
        error 6 (HB0048 / HB0049: stocked at Montrose) has nothing to block."""
        bs = sheet(result(), O.HUB_SHEET)
        self.assertEqual([s['section'] for s in bs.sections if s['blocked']], [])
        self.assertFalse(bs.blocks)
        ct = {r['item'] for r in RULES['minmax_overrides']
              if r['rule_id'] in ('MM0665', 'MM0666', 'MM0667', 'MM0668', 'MM0669')}
        self.assertEqual(len(ct), 5)
        self.assertFalse(ct & {r['item'] for r in bs.hub_minmax})
        self.assertFalse(ct & {ln.item for ln in bs.lines() if ln.yard == GJ})

    def test_hub_sheet_blocked_by_a_one_yard_conflict(self):
        """The check still blocks a real conflict (made-up rows): a GJ hub default
        for an item stocked at another yard. Rule 11: not picked, so the hub section
        is blocked and its lines wait under Check before ordering."""
        bs = sheet(build(rules=one_yard_conflict(RULES)), O.HUB_SHEET)
        self.assertEqual([s['section'] for s in bs.sections if s['blocked']], ['hub'])
        self.assertIn(('hub_items', 'ZQ-CT1'), {(b['check'], b['item']) for b in bs.blocks})
        self.assertEqual({b['item'] for b in bs.blocks}, {'ZQ-CT1'})   # (no stock row: free_stock too)
        for ln in bs.lines():
            self.assertTrue(ln.in_check)
            self.assertIsNone(ln.line_amount)
            self.assertTrue(any('hub section blocked' in r for r in ln.check_reasons))

    def test_hub_sheet_passes_when_conflict_resolved(self):
        bs = sheet(build(rules=retire(RULES, {'HB0048', 'HB0049'})), O.HUB_SHEET)
        self.assertFalse(bs.blocks)
        self.assertEqual(po_items(tab(bs, 'GJ - Hugh')), {'DX24'})
        t = tab(bs, 'Glenwood - Hugh + Kaleo')
        self.assertEqual(list(t.xfer), [GJ])
        self.assertEqual(t.xfer[GJ][0].suggested, 120)

    def test_gj_hub_minmax_tab_lists_every_agreed_item(self):
        bs = sheet(result(), O.HUB_SHEET)
        items = {r['item']: r for r in bs.hub_minmax}
        self.assertEqual(len(items), 33)          # 38 less the 5 retired defaults MM0665..MM0669 (PR #40)
        self.assertEqual((items['2310']['min'], items['2310']['max'], items['2310']['rule']),
                         (80, 160, 'MM0678'))
        self.assertEqual((items['W1']['min'], items['W1']['max']), (7400, 14800))

    def test_stucco_on_colorist_sheet(self):
        bs = sheet(result(), O.COLORISTS)
        self.assertEqual(po_items(tab(bs, 'GJ - Colorists')), {'DVTSP'})   # GJ buys stucco (HB0004)
        t = tab(bs, 'Eagle - Colorists')
        self.assertEqual(list(t.xfer), [GJ])                               # spokes transfer from GJ
        self.assertEqual(t.xfer[GJ][0].item, 'DVTDM9')
        gw = check_line(bs, 'DVTSP', GW)                                   # GJ has no spare
        self.assertEqual(gw.suggested, 0)
        self.assertIn('spare', gw.check_reasons[0])

    def test_hub_routing_examples(self):
        d = '2026-12-15'
        r = O.route(GJ, 'CS114', {'category': 'fast'}, RULES, d)           # container: Hugh (HB0005)
        self.assertEqual((r.sheet, r.tab, r.kind), (O.HUB_SHEET, 'GJ - Hugh', 'po'))
        r = O.route(GW, 'CS114', {'category': 'fast'}, RULES, d)           # spoke: transfer from GJ
        self.assertEqual((r.sheet, r.kind, r.from_yard), ('Lupita', 'transfer', GJ))
        r = O.route(GW, 'PW1', {'category': 'stucco'}, RULES, d)           # Plaster Weld hub: Edwin
        self.assertEqual((r.sheet, r.kind), ('Edwin', 'po'))
        r = O.route(EA, 'PW1', {'category': 'stucco'}, RULES, d)
        self.assertEqual((r.sheet, r.kind, r.from_yard), (O.COLORISTS, 'transfer', GW))
        r = O.route(EA, 'DVTSB1', {'category': 'stucco'}, RULES, d)        # single-market: pass_through
        self.assertEqual((r.sheet, r.tab, r.kind), (O.COLORISTS, 'Eagle - Colorists', 'po'))
        r = O.route(DU, 'X', {'category': 'hub', 'hub_group': 'insulation'}, RULES, d)
        # Insulation goes on the insulation hub workbook (ER0071, Max 2026-12-21).
        self.assertEqual((r.sheet, r.tab), (O.HUB_INSULATION, 'Durango - Kaleo (JM half truck)'))
        r = O.route(GJ, 'X', {'category': 'hub', 'hub_group': 'insulation'}, RULES, d)
        self.assertEqual((r.sheet, r.tab), (O.HUB_INSULATION, 'GJ - Hugh + Kaleo'))
        r = O.route(EA, 'SNS129W', {'category': 'seal'}, RULES, d)         # STI rides Glenwood's order
        self.assertEqual((r.sheet, r.tab), ('Lupita', 'Glenwood - Lupita'))
        self.assertIn('rides the Glenwood order', r.review)

    def test_steel_source_without_overage_orders_direct(self):
        rules = copy.deepcopy(RULES)
        rules['minmax_overrides'].append({'rule_id': 'MMT1', 'yard': MO, 'item': '362S162-43-16',
                                          'min_qty': '100', 'max_qty': '195', 'status': 'active'})
        data = fixture()
        r = O.route(GJ, '362S162-43-16', data['items']['362S162-43-16'], rules, data['run_date'],
                    S.inputs_from_fixture(data))
        self.assertEqual((r.sheet, r.kind), ('Max', 'po'))                 # 200 - 195 = 5 over max < 10
        self.assertIn('gen.py:320-321', ' '.join(r.notes))


class TestGroupingAndTotals(unittest.TestCase):

    def test_vendor_grouping(self):
        t = tab(sheet(result(), 'Lupita'), 'Glenwood - Lupita')
        self.assertEqual(sorted(t.po), ['Test Vendor B', 'Test Vendor C'])
        bands = [r[1][0] for r in O.tab_rows(t) if r[0] == 'vendor']
        self.assertEqual(bands, ['Order from Test Vendor B  -  1 line, $780',
                                 'Order from Test Vendor C  -  1 line, $32'])

    def test_transfer_grouped_by_sending_yard(self):
        bs = sheet(result(), 'Aaliyah')
        t = tab(bs, 'Eagle - Aaliyah')
        self.assertEqual(list(t.xfer), [GJ])
        rows = O.tab_rows(t, bs.short)
        self.assertIn(('header', O.XFER_HEADER), rows)
        self.assertIn('Transfer from GJ to Eagle  -  1 line (not a PO). GJ ships it.',
                      [r[1][0] for r in rows if r[0] == 'transfer'])

    def test_check_lines_have_reasons_and_no_dollars(self):
        res = result()
        cases = {
            ('Lupita', '3M90', GW): 'no active minmax override',
            ('Aaliyah', 'DX24', EA): 'rounding up',
            ('Max', '362S162-43-16', GJ): 'sender Montrose: no active min/max override',
            ('Alex', 'D100', MO): 'no stock row',
        }
        for (key, item, yard), text in cases.items():
            ln = check_line(sheet(res, key), item, yard)
            self.assertIn(text, ' '.join(ln.check_reasons), (key, item))
            self.assertIsNone(ln.line_amount)
        # GJ DVTF: SK0238 is a hold since 2026-12-17 (Max, rule 4): not on a sheet, counted.
        self.assertFalse([ln for bs in res.sheets for ln in bs.lines() if ln.item == 'DVTF'])
        self.assertGreaterEqual(res.counts.get(O.HOLD_COUNT, 0), 1)

    def test_no_override_shows_no_minmax_and_no_number(self):
        ln = check_line(sheet(result(), 'Lupita'), '3M90', GW)
        self.assertIsNone(ln.suggested)
        self.assertEqual((ln.min, ln.max), (None, None))      # BisTrack's 6/12 is never a Min/Max
        self.assertIn('BisTrack (SV 893) shows min 6 / max 12', ln.check_reasons[0])

    def test_bistrack_review_can_be_turned_off(self):
        res = build(review_bistrack_below_min=False)
        self.assertFalse([ln for ln in sheet(res, 'Lupita').lines() if ln.item == '3M90'])

    def test_totals_exclude_check_lines(self):
        s = {x['sheet']: x for x in O.summary(result())['sheets']}
        self.assertEqual((s['Lupita']['po_lines'], s['Lupita']['check_lines']), (2, 1))
        self.assertEqual(s['Lupita']['po_dollars'], 812)
        self.assertEqual(s['Edwin']['po_dollars'], 5040)
        self.assertEqual(s[O.HUB_SHEET]['po_dollars'], 1800)  # not blocked since PR #40
        blocked = build(rules=one_yard_conflict(RULES))
        hub = next(x for x in O.summary(blocked)['sheets'] if x['sheet'] == O.HUB_SHEET)
        self.assertEqual(hub['po_dollars'], 0)                # blocked: nothing counts
        start = O.start_rows(sheet(result(), 'Lupita'), '2026-12-15')
        self.assertIn(['', 'Glenwood - Lupita', 2, '$812', 0, 1, 0], [r[1] for r in start])

    def test_buyer_qty_blank_and_suggested_present(self):
        for bs in result().sheets:
            for t in bs.tabs:
                for style, row in O.tab_rows(t, bs.short):
                    if style != 'normal':
                        continue
                    self.assertIsNone(row[9], (bs.key, row[0]))     # Order / Send
                    self.assertIsNone(row[14], (bs.key, row[0]))    # Ordered / Sent
        t = tab(sheet(result(), 'Edwin'), 'Glenwood - Edwin')
        rows = {r[1][0]: r[1] for r in O.tab_rows(t) if r[0] == 'normal'}
        self.assertEqual(O.PO_HEADER[8], 'Suggested')
        self.assertEqual(rows['B41210'][8], 440)                   # free 140 + PO 20 <= min 200: to max 600
        self.assertEqual(rows['B41210'][13], 4400)                 # Line $ = suggested x cost

    def test_checks_ran_on_sections(self):
        bs = sheet(result(), 'Edwin')
        sec = {s['section']: s for s in bs.sections}
        self.assertIn('pack_size', sec['vendor_order']['checks_run'])
        self.assertIn('free_stock', sec['vendor_order']['checks_run'])
        ln = next(ln for ln in bs.lines() if ln.item == 'B41210')
        self.assertTrue(ln.review)                                  # flags from build_sheet


class TestRefusalAndDeterminism(unittest.TestCase):

    def test_refuses_when_no_good_night(self):
        inputs = S.inputs_from_staging([], {}, R.load_table('yards'))
        res = O.build_order_sheets(inputs, fixture()['items'], '2026-12-15', RULES)
        self.assertTrue(res.refusal)
        self.assertEqual(res.sheets, [])
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                O.write_sheets(res, d)
            self.assertEqual(os.listdir(d), [])

    def test_same_input_same_output(self):
        data = fixture()
        rev = copy.deepcopy(data)
        for k in rev['datasets']:
            rev['datasets'][k] = list(reversed(rev['datasets'][k]))
        rev['items'] = dict(reversed(list(rev['items'].items())))
        a, b = build(data), build(rev)
        self.assertEqual(json.dumps(O.summary(a), sort_keys=True),
                         json.dumps(O.summary(b), sort_keys=True))
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            n1, n2 = O.write_sheets(a, d1), O.write_sheets(b, d2)
            self.assertEqual(n1, n2)
            for n in n1:
                with open(os.path.join(d1, n), 'rb') as f1, open(os.path.join(d2, n), 'rb') as f2:
                    self.assertEqual(f1.read(), f2.read(), n)


class TestXlsx(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.names = O.write_sheets(result(), self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_valid_zip_with_expected_parts(self):
        for n in self.names:
            with zipfile.ZipFile(os.path.join(self.tmp.name, n)) as z:
                self.assertIsNone(z.testzip())
                parts = set(z.namelist())
                for p in ('[Content_Types].xml', '_rels/.rels', 'xl/workbook.xml',
                          'xl/_rels/workbook.xml.rels', 'xl/styles.xml', 'xl/worksheets/sheet1.xml'):
                    self.assertIn(p, parts, n)
                for p in parts:                                  # every part is well-formed XML
                    ET.fromstring(z.read(p))
        self.assertEqual(sorted(os.listdir(self.tmp.name)), sorted(self.names))
        self.assertTrue(all(n.endswith('.xlsx') for n in self.names))   # no drafts.json

    def test_tabs_and_headers_parse_back(self):
        fn = 'Order-Sheet_Glenwood_Lupita_2026-12-15.xlsx'
        with zipfile.ZipFile(os.path.join(self.tmp.name, fn)) as z:
            wb = ET.fromstring(z.read('xl/workbook.xml'))
            names = [s.get('name') for s in wb.iter(f'{{{NS["m"]}}}sheet')]
            self.assertEqual(names, ['Start here', 'Glenwood - Lupita', 'Checks'])
            rows = cells(z.read('xl/worksheets/sheet2.xml'))
        self.assertEqual(rows[0], O.PO_HEADER)
        texts = [r[0] for r in rows]
        self.assertIn('Order from Test Vendor B  -  1 line, $780', texts)
        self.assertTrue(any(t and t.startswith('Check before ordering  -  1 line') for t in texts))
        cs = next(r for r in rows if r[0] == 'CS1145')
        self.assertEqual(cs[8], '26')                             # Suggested
        self.assertIsNone(cs[9])                                  # Order left blank

    def test_hub_workbook_has_minmax_tab(self):
        with zipfile.ZipFile(os.path.join(self.tmp.name,
                                          'Order-Sheet_Hub-ACT-Grid_Hugh_2026-12-15.xlsx')) as z:
            wb = ET.fromstring(z.read('xl/workbook.xml'))
            names = [s.get('name') for s in wb.iter(f'{{{NS["m"]}}}sheet')]
            self.assertIn('GJ hub min-max', names)
            rows = cells(z.read(f'xl/worksheets/sheet{names.index("GJ hub min-max") + 1}.xml'))
        self.assertEqual(rows[0], O.HUB_MINMAX_HEADER)
        self.assertEqual(len(rows), 34)           # header + 33 agreed items (PR #40)

    def test_sheet_names_are_valid(self):
        self.assertEqual(X.sheet_names(['a/b', 'x' * 40, 'A', 'a']),
                         ['a-b', 'x' * 31, 'A', 'a (2)'])


class TestCli(unittest.TestCase):

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = CLI.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_cli_on_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = self.run_cli(FIXTURE, '--out', d)
            self.assertEqual(code, 0)
            files = sorted(f for f in os.listdir(d) if f.endswith('.xlsx'))
            self.assertIn('Order-Sheet_Glenwood_Edwin_2026-12-15.xlsx', files)
            self.assertIn(f'{len(files)} order sheets in {d}', out)

    def test_cli_refuses_inside_repo(self):
        code, _, err = self.run_cli(FIXTURE, '--out', os.path.join(ROOT, 'out-test'))
        self.assertEqual(code, 2)
        self.assertIn('inside the repository', err)
        self.assertFalse(os.path.exists(os.path.join(ROOT, 'out-test')))

    def test_cli_refuses_without_good_night(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, 'in.json')
            with open(src, 'w') as f:
                json.dump({'run_date': '2026-12-15', 'items': {},
                           'supabase': {'latest_good_night': [], 'staging': {}}}, f)
            out = os.path.join(d, 'out')
            code, _, err = self.run_cli(src, '--out', out)
            self.assertEqual(code, 2)
            self.assertIn('latest_good_night is empty', err)
            self.assertFalse(os.path.exists(out))


if __name__ == '__main__':
    unittest.main()
