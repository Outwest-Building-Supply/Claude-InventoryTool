"""Unit cost from planner.html: the page's uc per yard, the line cost, the PO totals.

All data here is made up (invented item codes and costs); nothing from Outwest is in this file.
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, 'tests')):
    if p not in sys.path:
        sys.path.insert(0, p)

from planner import order_sheets as O  # noqa: E402
from planner import order_summary as OS  # noqa: E402
from planner import planner_minmax as PM  # noqa: E402
from planner import sheet as S  # noqa: E402
import test_planner_minmax as TP  # noqa: E402

GJ, GW, MO, DU, EA = TP.GJ, TP.GW, TP.MO, TP.DU, TP.EA
RULES = TP.RULES
ITEM = TP.ITEM


def prow(yard, code, uc=None, syn=False):
    r = PM.PlannerRow(yard=yard, code=code, min=5, max=10, stock=True, abc='A', category='fast',
                      syn=syn)
    r.uc = uc
    return r


def fill(rows, items=None, codes=None):
    """items_from_planner over PlannerRows (a repeated (yard, code) goes in dups)."""
    out = {}
    for r in rows:
        key = (r.yard, PM.code_key(r.code))
        if key in out:
            out[key].dups.append(r)
        else:
            out[key] = r
    return PM.items_from_planner(out, items or {}, codes)


class TestPageUnitCost(unittest.TestCase):

    def test_only_a_positive_number_is_a_cost(self):
        self.assertEqual(PM.page_unit_cost(2.5), 2.5)
        self.assertEqual(PM.page_unit_cost(3), 3.0)
        for bad in (None, 0, 0.0, -1, -0.01, float('nan'), float('inf'), '2.5', '', True, False, [2], {}):
            self.assertIsNone(PM.page_unit_cost(bad), repr(bad))

    def test_compute_carries_the_page_cost(self):
        rows = [TP.mrow(GJ, 'ZC1', 6, uc=2.5), TP.mrow(MO, 'ZC1', 6, uc=3.75),
                TP.mrow(GJ, 'ZC2', 6, uc=None), TP.mrow(GJ, 'ZC3', 6, uc=0),
                TP.mrow(GJ, 'ZC4', 6, uc=-2), TP.mrow(GJ, 'ZC5', 6, uc='9')]
        out = PM.compute(TP.mini_page(rows))
        self.assertEqual(out[(GJ, 'ZC1')].uc, 2.5)
        self.assertEqual(out[(MO, 'ZC1')].uc, 3.75)
        for c in ('ZC2', 'ZC3', 'ZC4', 'ZC5'):
            self.assertIsNone(out[(GJ, c)].uc, c)

    def test_cost_is_not_in_the_parity_dump(self):
        r = PM.compute(TP.mini_page([TP.mrow(GJ, 'ZC1', 6, uc=2.5)]))[(GJ, 'ZC1')]
        self.assertNotIn('uc', r.as_dict())


class TestFillUnitCosts(unittest.TestCase):

    def test_cost_per_yard_not_one_cost_per_item(self):
        out, c = fill([prow(GJ, 'ZF1', 2.5), prow(MO, 'ZF1', 3.0), prow(GW, 'ZF1', 2.5)])
        self.assertEqual(out['ZF1']['unit_cost_by_yard'], {GJ: 2.5, MO: 3.0, GW: 2.5})
        self.assertNotIn('unit_cost', out['ZF1'])
        self.assertEqual((c['cost_filled'], c['cost_missing'], c['cost_conflict']), (3, 0, 0))

    def test_missing_and_zero_cost_stay_blank_and_are_counted(self):
        rows = [prow(GJ, 'ZF2', 2.0), prow(MO, 'ZF2', None), prow(GW, 'ZF2', PM.page_unit_cost(0)),
                prow(GJ, 'ZF3', None)]
        out, c = fill(rows)
        self.assertEqual(out['ZF2']['unit_cost_by_yard'], {GJ: 2.0})
        self.assertNotIn('unit_cost_by_yard', out['ZF3'])
        self.assertEqual((c['cost_filled'], c['cost_missing']), (1, 3))

    def test_repeated_page_rows(self):
        out, c = fill([prow(GJ, 'ZF4', 2.0), prow(GJ, 'zf4 ', 2.0),                  # same cost: used
                       prow(MO, 'ZF4', 2.0), prow(MO, 'ZF4', 2.5),                   # disagree: not used
                       prow(GW, 'ZF4', None), prow(GW, 'ZF4', 1.5)])                  # one has a cost
        self.assertEqual(out['ZF4']['unit_cost_by_yard'], {GJ: 2.0, GW: 1.5})
        self.assertEqual((c['cost_filled'], c['cost_conflict'], c['cost_missing']), (2, 1, 0))

    def test_explicit_values_win(self):
        items = {'ZF5': {'unit_cost': 9},                                  # one cost for every yard
                 'ZF6': {'unit_cost_by_yard': {GJ: 7.0}}}
        out, c = fill([prow(GJ, 'ZF5', 2.0), prow(MO, 'ZF5', 3.0),
                       prow(GJ, 'ZF6', 2.0), prow(MO, 'ZF6', 3.0)], items)
        self.assertEqual(out['ZF5']['unit_cost'], 9)
        self.assertNotIn('unit_cost_by_yard', out['ZF5'])
        self.assertEqual(out['ZF6']['unit_cost_by_yard'], {GJ: 7.0, MO: 3.0})
        self.assertEqual(c['cost_filled'], 1)
        self.assertEqual(items, {'ZF5': {'unit_cost': 9}, 'ZF6': {'unit_cost_by_yard': {GJ: 7.0}}},
                         'the input is not changed')

    def test_blank_explicit_by_yard_cost_is_filled_over(self):
        out, _ = fill([prow(GJ, 'ZF7', 2.0)], {'ZF7': {'unit_cost_by_yard': {GJ: ''}}})
        self.assertEqual(out['ZF7']['unit_cost_by_yard'], {GJ: 2.0})

    def test_hub_row_cost_is_borrowed_unless_every_yard_agrees(self):
        # the page copies the first spoke's cost onto a synthetic hub row
        out, c = fill([prow(MO, 'ZH1', 2.0), prow(GW, 'ZH1', 2.0), prow(GJ, 'ZH1', 2.0, syn=True),
                       prow(MO, 'ZH2', 2.0), prow(GW, 'ZH2', 3.0), prow(GJ, 'ZH2', 2.0, syn=True)])
        self.assertEqual(out['ZH1']['unit_cost_by_yard'], {MO: 2.0, GW: 2.0, GJ: 2.0})
        self.assertEqual(out['ZH2']['unit_cost_by_yard'], {MO: 2.0, GW: 3.0})
        self.assertEqual((c['cost_filled'], c['cost_hub_borrowed']), (5, 1))

    def test_real_hub_row_keeps_its_own_cost(self):
        out, c = fill([prow(MO, 'ZH3', 2.0), prow(GJ, 'ZH3', 3.5)])
        self.assertEqual(out['ZH3']['unit_cost_by_yard'], {MO: 2.0, GJ: 3.5})
        self.assertEqual(c['cost_hub_borrowed'], 0)

    def test_code_spelling_matches_existing_item(self):
        out, _ = fill([prow(GJ, 'zf8 ', 2.0)], {'ZF8': {'description': 'kept'}})
        self.assertEqual(out['ZF8']['unit_cost_by_yard'], {GJ: 2.0})
        self.assertEqual(len(out), 1)

    def test_counts_hold_numbers_only(self):
        _, c = fill([prow(GJ, 'ZF9', 2.0)])
        for k, v in c.items():
            self.assertIsInstance(v, int, k)

    def test_fixture_page_end_to_end(self):
        out = PM.compute(TP.page())
        items, c = PM.items_from_planner(out, {})
        self.assertEqual(c['cost_filled'] + c['cost_missing'] + c['cost_conflict']
                         + c['cost_hub_borrowed'], len(out))
        self.assertGreater(c['cost_filled'], 0)
        for d in items.values():
            for v in (d.get('unit_cost_by_yard') or {}).values():
                self.assertGreater(v, 0)



class TestLineCost(unittest.TestCase):

    def test_by_yard_then_item_cost_then_none(self):
        d = {'unit_cost': 4, 'unit_cost_by_yard': {GJ: 2.5}}
        self.assertEqual(O.unit_cost(d, GJ), 2.5)
        self.assertEqual(O.unit_cost(d, MO), 4)                      # no by-yard entry: the item cost
        self.assertIsNone(O.unit_cost({'unit_cost_by_yard': {GJ: 2.5}}, MO))   # another yard's cost is not used
        self.assertIsNone(O.unit_cost({}, GJ))

    def test_zero_blank_and_bad_costs_are_no_cost(self):
        for bad in (None, '', 0, 0.0, '0', -3, '-1', 'abc', float('nan'), float('inf'), True, False):
            self.assertIsNone(O.unit_cost({'unit_cost': bad}, GJ), repr(bad))
            self.assertIsNone(O.unit_cost({'unit_cost_by_yard': {GJ: bad}}, GJ), repr(bad))
        # a bad by-yard value falls back to the item's own cost
        self.assertEqual(O.unit_cost({'unit_cost': 4, 'unit_cost_by_yard': {GJ: 0}}, GJ), 4)

    def test_text_costs_are_read_like_the_rest_of_the_input(self):
        self.assertEqual(O.unit_cost({'unit_cost': '1,250.5'}, GJ), 1250.5)
        self.assertEqual(O.unit_cost({'unit_cost': '3'}, GJ), 3)


class TestPoTotals(unittest.TestCase):

    def setUp(self):
        d = TP.weekly()
        self.y = next(y for y in (MO, DU, EA, GW, GJ)
                      if O.route(y, ITEM, d['items'][ITEM], RULES, TP.RUN).sheet != O.UNROUTED)
        self.other = next(y for y in (MO, DU, EA, GW, GJ) if y != self.y)

    MINE = (ITEM, 'ZQPLAN2', 'ZQPLAN3', 'ZQPLAN4')

    def build(self, costs, planner=None, extra_items=('ZQPLAN2', 'ZQPLAN3', 'ZQPLAN4'), price_rest=False):
        """Four made-up items at self.y, all min 10 / max 30 with 2 on hand (so 28 each).
        costs: {item: items patch}. planner: {item: (min, max)} to override the default."""
        d = TP.weekly()
        base = d['items'][ITEM]
        for it in extra_items:
            for y in (GJ, GW, MO, DU, EA):
                d['datasets']['stock'].append({'yard': y, 'item': it, 'on_hand': 2, 'allocated': 0})
                d['datasets']['sales_12m'].append({'yard': y, 'item': it, 'sold_12m': 100})
            d['items'][it] = dict(base, description='made-up ' + it)
        every = (ITEM,) + tuple(extra_items)
        for it in every:
            d['items'][it].pop('unit_cost', None)
            d['items'][it].update(costs.get(it, {}))
        if price_rest:    # the fixture's other lines get a cost too
            for it, v in d['items'].items():
                if it not in every:
                    v['unit_cost'] = 1
        d['datasets']['planner_minmax'] = [
            {'yard': self.y, 'item': it, 'min': (planner or {}).get(it, (10, 30))[0],
             'max': (planner or {}).get(it, (10, 30))[1], 'stock': True, 'source': 'planner'}
            for it in every]
        return O.build_order_sheets(S.inputs_from_fixture(d), d['items'], d['run_date'], RULES)

    def lines(self, res):
        return {ln.item: ln for bs in res.sheets for ln in bs.lines()
                if ln.yard == self.y and ln.item in self.MINE}

    def totals(self, res):
        """(dollars, costed, no cost) over the four made-up items' lines that are on a PO."""
        po = [ln for ln in self.lines(res).values() if ln.kind == 'po' and not ln.in_check]
        return (sum(ln.line_amount or 0 for ln in po), sum(1 for ln in po if ln.line_amount is not None),
                sum(1 for ln in po if ln.line_amount is None))

    def summary_totals(self, res):
        s = O.summary(res)['sheets']
        return (sum(x['po_dollars'] for x in s), sum(x['po_lines_costed'] for x in s),
                sum(x['po_lines_no_cost'] for x in s))

    def test_dollars_are_quantity_times_cost_per_yard(self):
        res = self.build({ITEM: {'unit_cost_by_yard': {self.y: 2.5}},
                          'ZQPLAN2': {'unit_cost_by_yard': {self.y: 3, self.other: 99}},
                          'ZQPLAN3': {'unit_cost': 1.25}})
        ls = self.lines(res)
        self.assertEqual([ls[i].suggested for i in (ITEM, 'ZQPLAN2', 'ZQPLAN3')], [28, 28, 28])
        self.assertEqual(ls[ITEM].line_amount, 70)
        self.assertEqual(ls['ZQPLAN2'].line_amount, 84)           # this yard's cost, not the other's
        self.assertEqual(ls['ZQPLAN3'].line_amount, 35)
        self.assertIsNone(ls['ZQPLAN4'].line_amount)              # no cost anywhere
        self.assertEqual(self.totals(res), (70 + 84 + 35, 3, 1))
        self.assertEqual(self.summary_totals(res)[0] - self.summary_totals(self.build({}))[0], 70 + 84 + 35)

    def test_missing_zero_and_other_yard_cost_leave_the_line_unpriced(self):
        res = self.build({ITEM: {'unit_cost_by_yard': {self.other: 5}},    # cost only at another yard
                          'ZQPLAN2': {'unit_cost': 0},
                          'ZQPLAN3': {'unit_cost_by_yard': {self.y: 0}},
                          'ZQPLAN4': {'unit_cost': ''}})
        ls = self.lines(res)
        self.assertEqual({i: ln.line_amount for i, ln in ls.items()},
                         {ITEM: None, 'ZQPLAN2': None, 'ZQPLAN3': None, 'ZQPLAN4': None})
        self.assertEqual(self.totals(res), (0, 0, 4))

    def test_lines_to_check_are_left_out_of_the_total(self):
        res = self.build({ITEM: {'unit_cost_by_yard': {self.y: 2.5}},
                          'ZQPLAN2': {'unit_cost_by_yard': {self.y: 3}}},
                         planner={'ZQPLAN2': (None, None)})            # no number: Check before ordering
        ls = self.lines(res)
        self.assertTrue(ls['ZQPLAN2'].in_check)
        self.assertIsNone(ls['ZQPLAN2'].line_amount)
        t = self.totals(res)
        self.assertEqual(t[0], 70)
        self.assertEqual(t[1:], (1, 2))                                # the check line is in neither count

    def test_po_total_is_only_the_counted_po_lines(self):
        res = self.build({ITEM: {'unit_cost_by_yard': {self.y: 2.5}}})
        po = [ln for bs in res.sheets for ln in bs.lines() if ln.kind == 'po' and ln.ready]   # not check or hold
        self.assertEqual(self.summary_totals(res),
                         (round(sum(ln.line_amount or 0 for ln in po), 2),
                          sum(1 for ln in po if ln.line_amount is not None),
                          sum(1 for ln in po if ln.line_amount is None)))

    def test_sheet_shows_amount_and_no_cost_count(self):
        res = self.build({ITEM: {'unit_cost_by_yard': {self.y: 2.5}}})
        bs = next(b for b in res.sheets if any(ln.yard == self.y and ln.item == ITEM for ln in b.lines()))
        flat = [str(c) for t in bs.tabs for _kind, cells in O.tab_rows(t) for c in cells]
        self.assertIn('70.0', flat)          # the Line $ cell of the priced line
        self.assertTrue(any('$70 (3 lines with no cost)' in c for c in flat), 'band names the unpriced lines')

    def test_summary_page_says_how_many_lines_have_no_cost(self):
        res = self.build({ITEM: {'unit_cost_by_yard': {self.y: 2.5}}})
        _d, costed, no_cost = self.summary_totals(res)
        self.assertGreaterEqual(no_cost, 3)
        self.assertIn(f'{no_cost} of {costed + no_cost} purchase lines have no unit cost',
                      OS.render_summary_html(res))
        full = self.build({it: {'unit_cost': 1} for it in self.MINE}, price_rest=True)
        self.assertEqual(self.summary_totals(full)[2], 0)
        self.assertNotIn('have no unit cost', OS.render_summary_html(full))
        self.assertEqual(self.totals(full), (28 * 4, 4, 0))


class TestScript(unittest.TestCase):

    def run_main(self, args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = TP.BUILD.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_cli_prints_cost_counts_only(self):
        with tempfile.TemporaryDirectory() as d:
            html = os.path.join(d, 'planner.html')
            shutil.copy(TP.PAGE, html)
            inp = os.path.join(d, 'weekly.json')
            with open(inp, 'w') as f:
                json.dump(TP.weekly(), f)
            code, out, err = self.run_main([inp, '--out', os.path.join(d, 'out'), '--planner-html', html])
        self.assertEqual(code, 0, err)
        line = next(x for x in out.splitlines() if x.startswith('planner.html:'))
        for key in ('unit_cost_filled=', 'unit_cost_missing=', 'unit_cost_conflicts=',
                    'unit_cost_hub_borrowed='):
            self.assertIn(key, line)
        sheets = [x for x in out.splitlines() if 'po_lines=' in x]
        self.assertTrue(sheets)
        for x in sheets:
            self.assertIn('po_costed=', x)
            self.assertIn('po_no_cost=', x)
        self.assertNotIn('ZQPLAN', out)


if __name__ == '__main__':
    unittest.main()

