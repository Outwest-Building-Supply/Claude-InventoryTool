"""Planner min/max rebuilt from planner.html (planner/planner_minmax.py, 2026-12-16).

All data is made up: tests/fixtures/planner_minmax/planner_fixture.html is a
small planner page written for these tests (invented codes, descriptions,
suppliers, line groups, numbers and constants; its script has the structure of
the page's engine section). ref.json / ref_despiked.json are that page run in
node (tests/fixtures/planner_minmax/run_engine.js; the despiked one after
original/despike.py), so the comparisons below hold without node too.

Run: python3 -m unittest discover -s tests -v
"""
import ast
import contextlib
import copy
import importlib.util
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from planner import order_sheets as O  # noqa: E402
from planner import planner_minmax as PM  # noqa: E402
from planner import sheet as S  # noqa: E402
from planner import suggest as SG  # noqa: E402

FIX = os.path.join(ROOT, 'tests', 'fixtures', 'planner_minmax')
PAGE = os.path.join(FIX, 'planner_fixture.html')
GJ, GW, MO, DU, EA = 'Grand Junction', 'Glenwood Springs', 'Montrose', 'Durango', 'Eagle'
RULES = S.load_rules()
RUN = '2026-12-16'


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MF = _load_module('planner_fixture_maker', os.path.join(FIX, 'make_fixture.py'))
CHECK = _load_module('check_planner_minmax', os.path.join(ROOT, 'scripts', 'check_planner_minmax.py'))
BUILD = _load_module('build_order_sheets', os.path.join(ROOT, 'scripts', 'build_order_sheets.py'))


def page():
    return PM.load_planner_page(PAGE)


def mini_page(rows, asof='2026-12-12', seas=None):
    """A page with the fixture's script and these rows."""
    data = {'asof': asof, 'months': [], 'seas': seas or {'_company': [1.0] * 12}, 'rows': rows}
    html = ('<script id="data" type="application/json">' + json.dumps(data) + '</script><script>'
            + MF.ENGINE + '</script>')
    return PM.parse_planner_page(html)


def mrow(y, c, h, dw=10, sd=3, sal=100, g='Fasteners', lg='Zeta Screws', d='ZETA', **kw):
    r = {'y': y, 'c': c, 'd': d, 'g': g, 'lg': lg, 's': 'ZETA SUPPLY CO', 'h': h, 'dw': dw, 'sd': sd,
         'sal': sal, 'lm': 14, 'lp': 21, 'ln': 3, 'uc': 1.0, 'lot': None, 'm': [1] * 24, 'gm': 1.0}
    r.update(kw)
    return r


def ref(name):
    with open(os.path.join(FIX, name)) as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------

class TestLoader(unittest.TestCase):

    def test_reads_data_and_constants_from_the_page(self):
        p = page()
        self.assertEqual(p.data['asof'], '2026-12-12')
        self.assertEqual(p.yards, [GJ, GW, MO, DU, EA])
        self.assertEqual(p.bunk, {'ZDW12': 40, 'ZDW8': 36})
        self.assertEqual(p.lift['Grand Junction|ZS362-10'], [48, [24], 'made up'])
        self.assertEqual((p.hub, p.hub_gw, p.gw_net), (GJ, GW, {GW, EA}))
        self.assertEqual(p.leaf2hub['Zeta Wire'], 'Grid')
        self.assertEqual(p.box['ZBX2'], 12)
        self.assertEqual(p.dw_rcpt, {'ZRC1', 'ZRC2'})
        self.assertEqual(p.steel_lg, {'Zeta Stud', '6" Zeta Track'})
        self.assertEqual(p.settings_drift, [])

    def test_missing_block_fails_loudly(self):
        with open(PAGE, encoding='utf-8') as f:
            text = f.read()
        for broken, word in ((text.replace('const BOX=', 'const BOXES='), 'BOX'),
                             (text.replace('const DW_RCPT=', 'let DWR='), 'DW_RCPT'),
                             (text.replace('<script id="data"', '<script id="other"'), 'data'),
                             (text.replace('HUB_LEAF=', 'HUB_LEAVES:'), 'HUB_LEAF')):
            with self.assertRaises(PM.PlannerPageError) as cm:
                PM.parse_planner_page(broken)
            self.assertIn(word, str(cm.exception))

    def test_changed_default_setting_refuses_to_compute(self):
        with open(PAGE, encoding='utf-8') as f:
            text = f.read().replace("store.get('minHits',6)", "store.get('minHits',4)")
        p = PM.parse_planner_page(text)
        self.assertEqual(p.settings_drift, ['minHits'])
        with self.assertRaises(PM.PlannerPageError):
            PM.compute(p)


# ---------------------------------------------------------------------------
# Engine pieces
# ---------------------------------------------------------------------------

class TestZ(unittest.TestCase):

    def test_known_values(self):
        for p, z in ((50, 0.0), (90, 1.2816), (99, 2.3263), (99.5, 2.5758), (99.9, 3.0902)):
            self.assertAlmostEqual(PM.zOf(p), z, places=4)

    def test_clamped_and_nan(self):
        self.assertEqual(PM.zOf(10), PM.zOf(50))
        self.assertEqual(PM.zOf(100), PM.zOf(99.9))
        self.assertTrue(math.isnan(PM.zOf(None)))   # S.sl[undefined]

    def test_fm_from_asof(self):
        self.assertEqual(PM.fm_from_asof('2026-12-12'), 1)    # Dec -> Jan
        self.assertEqual(PM.fm_from_asof('2026-01-31'), 2)
        self.assertEqual(PM.fm_from_asof('2026-11-01'), 12)


class TestPacks(unittest.TestCase):

    def setUp(self):
        self.rows, _s = PM.engine_rows(page())
        self.by = {(r['y'], r['c']): r for r in self.rows if not r.get('syn')}

    def test_description_packs(self):
        self.assertEqual((self.by[(GJ, 'ZPK1')]['pk'], self.by[(GJ, 'ZPK1')]['pku']), (24, 'bunk'))
        self.assertEqual((self.by[(GJ, 'ZPK2')]['pk'], self.by[(GJ, 'ZPK2')]['pku']), (48, 'pallet'))
        self.assertEqual((self.by[(GJ, 'ZPK3')]['pk'], self.by[(GJ, 'ZPK3')]['pku']), (60, 'pallet'))
        self.assertEqual((self.by[(MO, 'ZPK4')]['pk'], self.by[(MO, 'ZPK4')]['pku']), (12, 'bundle'))
        self.assertNotIn('pk', self.by[(GJ, 'ZPL1')])

    def test_box_then_bunk_win(self):
        self.assertEqual((self.by[(GJ, 'ZBX1')]['pk'], self.by[(GJ, 'ZBX1')]['pku']), (30, 'box'))
        self.assertEqual((self.by[(GJ, 'ZDW12')]['pk'], self.by[(GJ, 'ZDW12')]['pku']), (40, 'bunk'))
        self.assertEqual(self.by[(MO, 'zdw8')]['pk'], 36)   # code matched upper-case

    def test_steel_gets_lift_not_pack(self):
        r = self.by[(GJ, 'ZS362-10')]
        self.assertNotIn('pk', r)
        self.assertEqual((r['lift'], r['half']), (48, [24]))
        self.assertEqual(self.by[(EA, 'ZOT1')]['lift'], 30)   # Other + STEEL_LG line group
        self.assertNotIn('lift', self.by[(GJ, 'ZS600-12')])


class TestSteelQty(unittest.TestCase):

    def test_half_bunk_from_lift_data(self):
        self.assertEqual(PM.steel_qty(30, {'c': 'ZS-10', 'lift': 48, 'half': [24]}), 48)
        self.assertEqual(PM.steel_qty(20, {'c': 'ZS-10', 'lift': 48, 'half': [24]}), 24)

    def test_even_lift_halves_odd_lift_whole(self):
        self.assertEqual(PM.steel_qty(30, {'c': 'ZS-10', 'lift': 50, 'half': []}), 50)   # H 25
        self.assertEqual(PM.steel_qty(20, {'c': 'ZS-10', 'lift': 50, 'half': []}), 25)
        self.assertEqual(PM.steel_qty(20, {'c': 'ZS-10', 'lift': 45, 'half': []}), 45)

    def test_no_lift_and_long_steel_in_tens(self):
        self.assertEqual(PM.steel_qty(3, {'c': 'ZS-10'}), 10)      # at least 10
        self.assertEqual(PM.steel_qty(23, {'c': 'ZS-12'}), 30)
        self.assertEqual(PM.steel_qty(23, {'c': 'ZS-16', 'lift': 48, 'half': [24]}), 30)
        self.assertEqual(PM.steel_qty(23, {'c': 'ZS-20 ', 'lift': 48, 'half': [24]}), 30)
        self.assertEqual(PM.steel_qty(23, {'c': 'ZS-08', 'lift': 48, 'half': [24]}), 24)
        self.assertEqual(PM.steel_qty(0, {'c': 'ZS-10'}), 0)


class TestCalc(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.p = page()
        cls.out = PM.compute(cls.p)
        cls.rows, cls.s = PM.engine_rows(cls.p)
        cls.by = {(r['y'], r['c']): r for r in cls.rows}

    def calc(self, y, c):
        return PM.calc(self.by[(y, c)], self.p, self.s, 1)

    def test_hand_computed_non_hub_item(self):
        # GJ ZPL1: h 20 (A), dw 10, sd 4, lead 14 / 21 days, Fasteners (other: cycle 2 weeks).
        # Season index for January (asof Dec): _company[0] = 0.82.
        # dwF = 8.2, sdF = 3.28; sdL = (21 - 14) / 1.2816 = 5.4619; z(99.5) = 2.5758
        # ss = 2.5758 * sqrt(14/7 * 3.28^2 + 8.2^2 * (5.4619/7)^2) = 2.5758 * sqrt(21.517 + 40.937)
        #    = 2.5758 * 7.9027 = 20.356; cap 8.2 * 3 = 24.6 (not hit)
        # lead-time demand = 8.2 * 14 / 7 = 16.4; min = ceil(16.4 + 20.356) = 37
        # lot = ceil(max(1, 8.2 * 2)) = 17; max = 37 + 17 = 54
        r = self.out[(GJ, 'ZPL1')]
        self.assertEqual((r.min, r.max, r.stock, r.abc), (37, 54, True, 'A'))
        self.assertAlmostEqual(r.dwF, 8.2)
        self.assertAlmostEqual(r.ss, 20.356, places=3)

    def test_bunk_rounds_min(self):
        o = self.calc(GJ, 'ZDW12')
        raw = math.ceil(o['ltd'] + o['ss'])
        self.assertNotEqual(raw % 40, 0)
        self.assertEqual(o['min'], math.ceil(raw / 40) * 40)
        self.assertEqual(o['max'], o['min'] + o['lot'])
        self.assertEqual(o['lot'] % 40, 0)

    def test_steel_min_in_tens_at_999(self):
        o = self.calc(GJ, 'ZS362-10')
        self.assertEqual(o['z'], PM.zOf(99.9))
        self.assertEqual(o['min'] % 10, 0)
        self.assertEqual(o['min'], math.ceil(math.ceil(o['ltd'] + o['ss']) / 10) * 10)
        self.assertGreaterEqual(o['ss'], o['dwF'])   # at least a week of safety stock
        self.assertEqual(o['lot'] % 24, 0)            # half bunk of 24

    def test_receipt_lot_only_without_pack(self):
        self.assertEqual(self.calc(GJ, 'ZRC1')['lot'], 25)    # ceil(18/25) * 25, Drywall cycle 1
        self.assertEqual(self.calc(GJ, 'ZRC2')['lot'] % 20, 0)  # 20/Bunk wins over the receipt lot

    def test_min_hits_gate(self):
        self.assertEqual((self.out[(DU, 'ZMH5')].min, self.out[(DU, 'ZMH5')].max,
                          self.out[(DU, 'ZMH5')].stock), (0, 0, False))
        self.assertTrue(self.out[(DU, 'ZMH6')].stock)
        self.assertGreater(self.out[(DU, 'ZMH6')].max, 0)

    def test_safety_stock_capped_by_abc(self):
        base = mrow(MO, 'ZCAP', 20, dw=1, sd=30)
        for abc, weeks in (('A', 3), ('B', 3), ('C', 1)):
            r = dict(base, abc=abc)
            o = PM.calc(r, self.p, self.s, 1)
            self.assertAlmostEqual(o['ss'], o['dwF'] * weeks)
            self.assertGreater(o['ssCalc'] if 'ssCalc' in o else 1e9, o['ss'])

    def test_spoke_uses_hub_lead_and_cycle(self):
        o = self.calc(MO, 'ZACT1')
        self.assertEqual(self.by[(MO, 'ZACT1')]['role'], 'spoke')
        self.assertEqual((o['Lm'], o['Lp'], o['cyc']), (2, 5, 1))
        self.assertEqual(o['lot'], math.ceil(max(1, o['dwF'])))

    def test_hub_row_aggregates_network(self):
        g = self.by[(GJ, 'ZACT1')]
        self.assertEqual((g['role'], g.get('syn')), ('hub', None))
        self.assertEqual(g['dw'], 8 + 5 + 3)
        self.assertAlmostEqual(g['sd'], math.sqrt(9 + 4 + 4))   # in quadrature
        self.assertEqual(g['h'], 20 + 12 + 9)
        self.assertEqual((g['lm'], g['lp'], g['ln']), (9, 12, 7))   # GJ has no receipts: most receipts
        self.assertEqual(g['own']['dw'], 8)

    def test_synthetic_hub_row(self):
        g = self.by[(GJ, 'ZGR1')]
        self.assertTrue(g['syn'])
        self.assertEqual((g['role'], g['dw'], g['h']), ('hub', 10, 34))
        self.assertAlmostEqual(g['sd'], math.sqrt(9 + 4))
        self.assertEqual((g['lm'], g['ln']), (16, 9))   # Durango, most receipts
        self.assertEqual(g['uc'], 3.25)                 # first row with a unit cost
        self.assertEqual(g['own'], {'dw': 0, 'h': 0, 'sal': 0})
        self.assertAlmostEqual(g['seas'][0], (6 * 0.82 + 4 * 1.0) / 10)   # weighted by demand
        self.assertEqual(self.by[(MO, 'ZGR1')]['role'], 'spoke')
        self.assertTrue(self.out[(GJ, 'ZGR1')].syn)

    def test_glenwood_insulation_network(self):
        self.assertEqual(self.by[(GW, 'ZIN1')]['role'], 'hub')
        self.assertEqual(self.by[(EA, 'ZIN1')]['role'], 'spoke')
        self.assertEqual(self.by[(GJ, 'ZIN1')]['role'], 'hub')
        self.assertEqual(self.by[(MO, 'ZIN1')]['role'], 'spoke')
        self.assertEqual(self.by[(GJ, 'ZIN1')]['dw'], 15 + 3)
        self.assertTrue(self.by[(GW, 'ZIN2')]['syn'])

    def test_abc_split_first_row_and_ties(self):
        p = mini_page([mrow(MO, 'Z1', 50), mrow(MO, 'Z2', 25), mrow(MO, 'Z3', 25),
                       mrow(DU, 'Z4', 10), mrow(DU, 'Z5', 90),
                       mrow(EA, 'Z6', 50), mrow(EA, 'Z7', 30), mrow(EA, 'Z8', 10), mrow(EA, 'Z9', 5),
                       mrow(EA, 'Z10', 5)])
        out = PM.compute(p)
        abc = {k[1]: v.abc for k, v in out.items()}
        self.assertEqual([abc[c] for c in ('Z1', 'Z2', 'Z3')], ['A', 'A', 'C'])   # tie: row order
        self.assertEqual((abc['Z5'], abc['Z4']), ('A', 'C'))                        # first is A at 90%
        self.assertEqual([abc[c] for c in ('Z6', 'Z7', 'Z8', 'Z9', 'Z10')], ['A', 'A', 'B', 'B', 'C'])

    def test_whole_fixture_matches_node_reference(self):
        out = CHECK.compare(self.out, ref('ref.json'))
        self.assertEqual(out['rows_compared'], len(ref('ref.json')))
        bad = {k: v for k, v in out.items() if k not in ('rows_compared', 'duplicate_keys') and v}
        self.assertEqual(bad, {})
        self.assertEqual(sum(1 for r in self.out.values() if r.syn), 17)


@unittest.skipUnless(shutil.which('node'), 'node not on PATH')
class TestNodeParity(unittest.TestCase):

    def test_engine_in_node_matches_port(self):
        res = subprocess.run(['node', os.path.join(FIX, 'run_engine.js'), PAGE],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        out = CHECK.compare(PM.compute(page()), json.loads(res.stdout))
        self.assertEqual({k: v for k, v in out.items() if k != 'rows_compared' and v}, {})

    def test_despiked_engine_in_node_matches_port(self):
        with tempfile.TemporaryDirectory() as d:
            dst = os.path.join(d, 'p.html')
            subprocess.run([sys.executable, os.path.join(ROOT, 'original', 'despike.py'), PAGE, dst,
                            os.path.join(d, 'r.json')], check=True, capture_output=True)
            res = subprocess.run(['node', os.path.join(FIX, 'run_engine.js'), dst],
                                 capture_output=True, text=True, timeout=60)
        p = page()
        PM.despike(p.data)
        out = CHECK.compare(PM.compute(p), json.loads(res.stdout))
        self.assertEqual({k: v for k, v in out.items() if k != 'rows_compared' and v}, {})


# ---------------------------------------------------------------------------
# Despike and category parity with original/
# ---------------------------------------------------------------------------

class TestDespikeParity(unittest.TestCase):

    def test_same_output_as_despike_py(self):
        with tempfile.TemporaryDirectory() as d:
            dst, rep = os.path.join(d, 'p.html'), os.path.join(d, 'r.json')
            subprocess.run([sys.executable, os.path.join(ROOT, 'original', 'despike.py'), PAGE, dst,
                            rep], check=True, capture_output=True)
            theirs = PM.load_planner_page(dst).data
            with open(rep) as f:
                their_report = json.load(f)
        p = page()
        mine = PM.despike(p.data)
        self.assertEqual(json.loads(json.dumps(mine)), their_report)
        self.assertEqual(p.data['rows'], theirs['rows'])
        self.assertEqual([x['action'] for x in mine], ['capped', 'flagged only (steel)'])
        row = next(r for r in p.data['rows'] if r['c'] == 'ZSP1')
        self.assertEqual(row['dw'], 0.0)   # 8 - (900 - 33) / 52, floored at 0


def _gen_cat():
    """original/gen.py cat() and its sets, extracted with ast (gen.py is not imported)."""
    with open(os.path.join(ROOT, 'original', 'gen.py')) as f:
        tree = ast.parse(f.read())
    names = ('TRIM', 'BOARDLG', 'FAST', 'JT', 'MASK', 'SEAL', 'STUCCOLG', 'ARCH', 'STEELLG')
    keep = [n for n in tree.body
            if (isinstance(n, ast.Assign) and any(getattr(t, 'id', '') in names for t in n.targets))
            or (isinstance(n, ast.FunctionDef) and n.name == 'cat')]
    ns = {}
    exec(compile(ast.Module(body=keep, type_ignores=[]), 'gen.py', 'exec'), ns)
    return ns


class TestCategoryParity(unittest.TestCase):

    def test_sets_and_function_match_gen_py(self):
        ns = _gen_cat()
        for name in ('TRIM', 'BOARDLG', 'FAST', 'JT', 'MASK', 'SEAL', 'STUCCOLG', 'ARCH', 'STEELLG'):
            self.assertEqual(getattr(PM, name), ns[name], name)
        lgs = sorted(set().union(*(ns[n] for n in ('TRIM', 'BOARDLG', 'FAST', 'JT', 'MASK', 'SEAL',
                                                   'STUCCOLG', 'ARCH', 'STEELLG'))))
        lgs += ['', None, 'Zeta Other']
        gs = ['Steel', 'Other', 'Drywall Trim', 'Drywall', 'Joint Treatment', 'Fasteners',
              'Masking Materials', 'Architectual Specialties', 'FRP', 'Ceiling Panels', 'Tools',
              'Suspension', 'Insulation', None, 'Zeta']
        n = 0
        for g in gs:
            for lg in lgs:
                for hub in (None, 'ACT', 'Grid', 'Insulation', 'Stucco/Plaster'):
                    r = {'g': g, 'lg': lg, 'hub': hub}
                    self.assertEqual(PM.category(r), ns['cat'](r), r)
                    n += 1
        self.assertGreater(n, 1000)

    def test_hub_group_words(self):
        self.assertEqual([PM.hub_group({'hub': h}) for h in ('ACT', 'Grid', 'Insulation',
                                                              'Stucco/Plaster', None)],
                         ['ACT', 'grid', 'insulation', 'stucco', ''])


# ---------------------------------------------------------------------------
# Item details
# ---------------------------------------------------------------------------

def prow(yard, code, category='fast', hub_group='', abc='A', mn=5, mx=10, stock=True):
    return PM.PlannerRow(yard=yard, code=code, min=mn, max=mx, stock=stock, abc=abc,
                         category=category, hub_group=hub_group)


class TestItemsFromPlanner(unittest.TestCase):

    def test_fill_explicit_wins_and_conflict(self):
        rows = {(GJ, 'ZQ1'): prow(GJ, 'ZQ1', abc='A'), (MO, 'ZQ1'): prow(MO, 'ZQ1', abc='C'),
                (GJ, 'ZQ2'): prow(GJ, 'ZQ2', 'jt'), (MO, 'ZQ2'): prow(MO, 'ZQ2', 'fast'),
                (GJ, 'ZQ3'): prow(GJ, 'ZQ3', 'hub', 'grid'), (MO, 'ZQ3'): prow(MO, 'ZQ3', 'hub', 'ACT'),
                (GJ, 'ZQ4'): prow(GJ, 'zq4', 'mask')}
        items = {'ZQ1': {'category': 'board', 'unit_cost': 3, 'abc_by_yard': {MO: 'B'}},
                 'zq4 ': {'description': 'kept'}}
        out, counts = PM.items_from_planner(rows, items)
        self.assertEqual(out['ZQ1']['category'], 'board')                    # explicit wins
        self.assertEqual(out['ZQ1']['abc_by_yard'], {MO: 'B', GJ: 'A'})      # explicit per yard
        self.assertEqual(out['ZQ1']['unit_cost'], 3)
        self.assertNotIn('category', out['ZQ2'])                              # yards disagree
        self.assertEqual(out['ZQ3']['category'], 'hub')
        self.assertNotIn('hub_group', out['ZQ3'])
        self.assertEqual(out['zq4 ']['category'], 'mask')                     # strip().upper() match
        self.assertNotIn('ZQ4', out)
        for d in out.values():
            self.assertNotIn('vendor_rule', d)
        self.assertEqual(counts['category_conflict'], 1)
        self.assertEqual(counts['hub_group_conflict'], 1)
        self.assertEqual(counts['category_filled'], 2)

    def test_dataset_rows(self):
        rows = {(GJ, 'ZQ1'): prow(GJ, 'zq1 ', mn=7, mx=20), (MO, 'ZQ1'): prow(MO, 'ZQ1', stock=False)}
        ds = PM.planner_dataset(rows, codes={'ZQ1': 'Zq1'})
        self.assertEqual([(r['yard'], r['item'], r['min'], r['max'], r['stock']) for r in ds],
                         [(GJ, 'Zq1', 7, 20, True), (MO, 'Zq1', 0, 0, False)])
        self.assertEqual({r['source'] for r in ds}, {'planner'})


# ---------------------------------------------------------------------------
# suggest() with the planner min/max
# ---------------------------------------------------------------------------

ITEM = 'ZQPLAN1'   # made up: in no rules table


def data(stock=(), setup=None, planner=None, sales=None):
    d = {'stock': [{'yard': y, 'item': i, 'on_hand': oh, 'allocated': 0} for y, i, oh in stock],
         'open_pos': [], 'customer_po_lines': [], 'open_transfers': [], 'open_sos': []}
    if setup is not None:
        d['setup'] = [{'yard': y, 'item': i, 'stocked': 'Y', 'min': mn, 'max': mx}
                      for y, i, mn, mx in setup]
    if planner is not None:
        d['planner_minmax'] = [{'yard': y, 'item': i, 'min': mn, 'max': mx, 'stock': st,
                                'source': 'planner'} for y, i, mn, mx, st in planner]
    if sales is not None:
        d['sales_12m'] = [{'yard': y, 'item': i, 'sold_12m': q} for y, i, q in sales]
    return d


def po(item, yard, d, rules=RULES):
    return SG.suggest({'item': item, 'yard': yard, 'kind': 'po', 'run_date': RUN}, d, rules)


class TestSuggestWithPlanner(unittest.TestCase):

    def test_rules_tables_do_not_know_the_made_up_item(self):
        for table, rows in RULES.items():
            for r in rows:
                self.assertNotIn(ITEM, json.dumps(r), table)

    def test_planner_minmax_gives_a_po_number(self):
        s = po(ITEM, MO, data(stock=[(MO, ITEM, 4)], planner=[(MO, ITEM, 10, 30, True)]))
        self.assertEqual((s.qty, s.status), (26, 'suggested'))             # 30 - 4
        self.assertIn('planner', s.rule_ids)
        self.assertTrue(any('planner.html' in x and 'RULES.md 1.6' in x for x in s.reasons))
        self.assertEqual(s.figures['planner_minmax'], {MO: [10, 30]})

    def test_po_flags_bistrack_difference(self):
        s = po(ITEM, MO, data(stock=[(MO, ITEM, 4)], setup=[(MO, ITEM, 2, 8)],
                              planner=[(MO, ITEM, 10, 30, True)]))
        self.assertEqual(s.qty, 26)
        self.assertTrue(any('BisTrack (SV 893) shows 2/8' in x and 'planner min/max is used' in x
                            for x in s.flags))

    def test_override_wins_over_planner(self):
        # GJ 2310 is 80/160 (MM0678).
        s = po('2310', GJ, data(stock=[(GJ, '2310', 10)], planner=[(GJ, '2310', 1, 2, True)]))
        self.assertEqual((s.figures['min'], s.figures['max'], s.figures['minmax_rule']),
                         (80, 160, 'MM0678'))
        self.assertNotIn('planner', s.rule_ids)

    def test_not_stocked_in_planner_is_zero_zero(self):
        s = po(ITEM, MO, data(stock=[(MO, ITEM, 0)], planner=[(MO, ITEM, 0, 0, False)]))
        self.assertEqual((s.qty, s.status), (0, 'zero'))
        self.assertTrue(any('order on demand' in x for x in s.reasons))

    def test_transfer_with_bistrack_disagreement(self):
        """Out of Grand Junction the planner min/max wins, flagged (Max 2026-12-17,
        rule 5); out of another yard a disagreement is still the open decision."""
        d = data(stock=[(GJ, ITEM, 100), (EA, ITEM, 0)], setup=[(EA, ITEM, 5, 10), (GJ, ITEM, 20, 60)],
                 planner=[(EA, ITEM, 6, 12, True), (GJ, ITEM, 20, 60, True)],
                 sales=[(EA, ITEM, 40), (GJ, ITEM, 400)])
        s = SG.suggest({'item': ITEM, 'yard': EA, 'from_yard': GJ, 'kind': 'transfer', 'run_date': RUN},
                       d, RULES)
        self.assertEqual((s.qty, s.status), (12, 'suggested'))
        self.assertNotIn('transfer_minmax_override_vs_bistrack', s.decisions)
        self.assertTrue(any('on a Grand Junction transfer the planner.html min/max wins' in x
                            for x in s.flags))
        d = data(stock=[(GW, ITEM, 100), (EA, ITEM, 0)], setup=[(EA, ITEM, 5, 10), (GW, ITEM, 20, 60)],
                 planner=[(EA, ITEM, 6, 12, True), (GW, ITEM, 20, 60, True)],
                 sales=[(EA, ITEM, 40), (GW, ITEM, 400)])
        s = SG.suggest({'item': ITEM, 'yard': EA, 'from_yard': GW, 'kind': 'transfer', 'run_date': RUN},
                       d, RULES)
        self.assertIsNone(s.qty)
        self.assertEqual(s.status, 'needs_decision')
        self.assertIn('transfer_minmax_override_vs_bistrack', s.decisions)
        d['setup'][0].update(min=6, max=12)
        s2 = SG.suggest({'item': ITEM, 'yard': EA, 'from_yard': GW, 'kind': 'transfer',
                         'run_date': RUN}, d, RULES)
        self.assertEqual((s2.qty, s2.status), (12, 'suggested'))

    def test_no_planner_row_stops_with_not_in_planner(self):
        s = po(ITEM, MO, data(stock=[(MO, ITEM, 0)], setup=[(MO, ITEM, 3, 9)], planner=[]))
        self.assertIsNone(s.qty)
        self.assertIn('minmax_source_no_override', s.decisions)
        self.assertTrue(any('not in planner.html' in x for x in s.open))
        self.assertEqual(s.figures['not_in_planner'], [MO])
        without = po(ITEM, MO, data(stock=[(MO, ITEM, 0)], setup=[(MO, ITEM, 3, 9)]))
        self.assertFalse(any('planner.html' in x for x in without.open))   # no planner data: as before

    def test_skip_with_no_duration_beats_planner(self):
        rules = copy.deepcopy(RULES)
        rules['item_skips'].append({'rule_id': 'SKZZ01', 'yard': MO, 'item': ITEM, 'match_type': 'code',
                                    'skip_type': 'skip', 'status': 'active', 'skip_duration': '',
                                    'expires_on': '', 'pending_on': ''})
        s = po(ITEM, MO, data(stock=[(MO, ITEM, 0)], planner=[(MO, ITEM, 10, 30, True)]), rules)
        self.assertEqual((s.qty, s.status), (0, 'zero'))
        self.assertIn('SKZZ01', s.rule_ids)
        self.assertNotIn('skip_vs_override', s.decisions)


# ---------------------------------------------------------------------------
# Order sheets and the CLIs
# ---------------------------------------------------------------------------

def weekly():
    """tests/fixtures/order_sheets/weekly.json plus the made-up ITEM (no override) at every
    yard, on hand 2, sold 100 in 12 months."""
    with open(os.path.join(ROOT, 'tests', 'fixtures', 'order_sheets', 'weekly.json')) as f:
        d = json.load(f)
    for y in (GJ, GW, MO, DU, EA):
        d['datasets']['stock'].append({'yard': y, 'item': ITEM, 'on_hand': 2, 'allocated': 0})
        d['datasets']['sales_12m'].append({'yard': y, 'item': ITEM, 'sold_12m': 100})
    d['items'][ITEM] = {'description': 'made-up planner item', 'vendor': 'TEST VENDOR B',
                        'category': 'fast', 'unit_cost': 1}
    return d


class TestOrderSheets(unittest.TestCase):

    def build(self, planner_rows=None, items_patch=None):
        d = weekly()
        if planner_rows is not None:
            d['datasets']['planner_minmax'] = planner_rows
        items = d['items']
        for code, patch in (items_patch or {}).items():
            items.setdefault(code, {}).update(patch)
        return O.build_order_sheets(S.inputs_from_fixture(d), items, d['run_date'], RULES)

    def test_not_judged_count_split(self):
        old = self.build().counts
        n = old.get(O.NOT_JUDGED_NO_PLANNER, 0)
        self.assertEqual(n, 10)   # 5 + the 5 GJ items whose 0/0 defaults MM0665..MM0669 are retired (PR #40)
        new = self.build([]).counts
        self.assertNotIn(O.NOT_JUDGED_NO_PLANNER, new)
        self.assertEqual(new.get(O.NOT_JUDGED_NOT_IN_PLANNER), n)

    def test_planner_line_is_judged_like_an_override(self):
        y = next(y for y in (MO, DU, EA, GW, GJ)
                 if O.route(y, ITEM, weekly()['items'][ITEM], RULES, RUN).sheet != O.UNROUTED)
        res = self.build([{'yard': y, 'item': ITEM, 'min': 10, 'max': 30, 'stock': True,
                           'source': 'planner'}], {ITEM: {'abc': 'A', 'abc_by_yard': {y: 'C'}}})
        lines = [ln for bs in res.sheets for ln in bs.lines() if (ln.yard, ln.item) == (y, ITEM)]
        self.assertEqual(len(lines), 1)
        ln = lines[0]
        self.assertEqual((ln.min, ln.max), (10, 30))
        self.assertEqual(ln.seller, 'Slow')                      # abc_by_yard beats abc
        self.assertIn('planner', ln.suggestion['rule_ids'])
        self.assertEqual(ln.suggestion['qty'], 28)               # 30 - 2
        self.assertEqual(res.counts.get(O.NOT_JUDGED_NOT_IN_PLANNER), 9)   # 4 + 5 (PR #40)
        # A planner line with no number goes under Check before ordering with the reason.
        res = self.build([{'yard': y, 'item': ITEM, 'min': None, 'max': None, 'stock': True,
                           'source': 'planner'}])
        ln = next(ln for bs in res.sheets for ln in bs.lines() if (ln.yard, ln.item) == (y, ITEM))
        self.assertTrue(ln.in_check)
        self.assertTrue(any('planner.html gives no number' in x for x in ln.check_reasons))

    def test_without_planner_data_output_is_unchanged(self):
        a = O.summary(self.build())
        d = weekly()
        b = O.summary(O.build_order_sheets(S.inputs_from_fixture(d), d['items'], d['run_date'], RULES))
        self.assertEqual(a, b)
        self.assertNotIn('planner_minmax', S.inputs_from_fixture(weekly()).missing)


class TestPlannerHubRow(unittest.TestCase):
    """A planner hub row orders back to its own max after the open transfers out;
    the spokes' shortfalls are never added on top (Max 2026-12-17, rule 3)."""

    def build(self, role, gj_on_hand=None, transfers=()):
        hs = _load_module('hub_shortfalls_fixture', os.path.join(ROOT, 'tests', 'test_hub_shortfalls.py'))
        rules = hs.rules()
        rules['minmax_overrides'] = [r for r in rules['minmax_overrides']
                                     if (r['yard'], r['item']) != (GJ, 'TGRID1')]
        ds = hs.datasets(transfers)
        if gj_on_hand is not None:
            ds['stock'] = [dict(r, on_hand=gj_on_hand) if (r['yard'], r['item']) == (GJ, 'TGRID1')
                           else r for r in ds['stock']]
        ds['planner_minmax'] = [{'yard': GJ, 'item': 'TGRID1', 'min': 100, 'max': 200, 'stock': True,
                                 'source': 'planner', 'figures': {'role': role}}]
        res = O.build_order_sheets(S.inputs_from_fixture({'source': 'fixture', 'datasets': ds}),
                                   hs.ITEMS, hs.RUN, rules)
        return [ln for bs in res.sheets for ln in bs.lines()
                if (ln.yard, ln.item, ln.route.from_yard) == (GJ, 'TGRID1', '')]

    def test_planner_hub_row_does_not_add_spokes(self):
        for role in ('hub', None):
            self.assertEqual(self.build(role), [], role)   # GJ at 120 is above its min 100

    def test_transfers_out_taken_off_no_question_for_max(self):
        lines = self.build('hub', transfers=[('TGRID1', GJ, EA, 30)])
        ln = lines[0]
        self.assertEqual(ln.suggestion['qty'], 110)        # 200 - (120 - 30)
        self.assertNotIn('spoke_shortfalls', ln.suggestion['figures'])
        self.assertFalse(any('rule 11' in x or 'question for Max' in x for x in ln.suggestion['flags']))
        ln = self.build('hub', gj_on_hand=50)[0]
        self.assertEqual(ln.suggestion['qty'], 150)        # 200 - 50, spokes not added


class TestScripts(unittest.TestCase):

    def run_main(self, fn, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = fn(argv)
        return code, out.getvalue(), err.getvalue()

    def test_build_refuses_planner_html_inside_repo(self):
        with tempfile.TemporaryDirectory() as d:
            code, _out, err = self.run_main(BUILD.main, [
                os.path.join(ROOT, 'tests', 'fixtures', 'order_sheets', 'weekly.json'),
                '--out', d, '--planner-html', PAGE])
            self.assertEqual(code, 2)
            self.assertIn('inside the repository', err)
            self.assertEqual(os.listdir(d), [])

    def test_build_with_planner_html_prints_counts_only(self):
        with tempfile.TemporaryDirectory() as d:
            html = os.path.join(d, 'planner.html')
            shutil.copy(PAGE, html)
            inp = os.path.join(d, 'weekly.json')
            with open(inp, 'w') as f:
                json.dump(weekly(), f)
            out_dir = os.path.join(d, 'out')
            code, out, _err = self.run_main(BUILD.main, [inp, '--out', out_dir, '--planner-html', html])
        self.assertEqual(code, 0)
        line = next(x for x in out.splitlines() if x.startswith('planner.html:'))
        self.assertIn('planner_rows=112 stocked=', line)
        self.assertIn('synthetic_hub_rows=17 despiked_rows=1', line)
        self.assertNotIn('Z', line.split(':', 1)[1].replace('planner_rows', ''))   # no item codes
        self.assertIn('not judged: no override and not in planner.html', out)

    def test_check_script_counts(self):
        code, out, _ = self.run_main(CHECK.main, ['--html', PAGE, '--ref', os.path.join(FIX, 'ref.json')])
        self.assertEqual(code, 0, out)
        self.assertIn('rows_compared=112 min_mismatch=0', out)
        code, out, _ = self.run_main(CHECK.main, ['--html', PAGE, '--ref',
                                                  os.path.join(FIX, 'ref_despiked.json'), '--despiked'])
        self.assertEqual(code, 0, out)
        code, out, _ = self.run_main(CHECK.main, ['--html', PAGE, '--ref',
                                                  os.path.join(FIX, 'ref_despiked.json')])
        self.assertEqual(code, 1)
        self.assertNotIn('min_mismatch=0 max_mismatch=0', out)
        broken = ref('ref.json')[:-3]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'r.json')
            with open(p, 'w') as f:
                json.dump(broken, f)
            code, out, _ = self.run_main(CHECK.main, ['--html', PAGE, '--ref', p])
        self.assertEqual(code, 1)
        self.assertIn('missing_in_ref=3', out)


if __name__ == '__main__':
    unittest.main()
