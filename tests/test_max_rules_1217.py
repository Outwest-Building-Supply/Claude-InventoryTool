"""Max's rules of 2026-12-17 and the SV 907 fallback routing.

1. SV 907 Product Group fallback routing (planner/sheet.py fill_categories_from_sv907).
2. Shared config/packs pack counts (planner/planner_minmax.py, planner/suggest.py).
3. Hub rows: tests/test_hub_shortfalls.py.
4. Permanent skip vs override, temporary holds (planner/suggest.py; rules/item_skips.csv SK0238).
5. Grand Junction transfers: planner / override wins, except GJ's container screws and WM48.

Made-up data only: invented item codes (T1217...), yards from yards.csv, invented
quantities, groups and labels. Rules rows added here are made-up copies; the only
real rows read are SK0238, the container hub_items rows (HB0005-HB0012) and the
exception code WM48 (codes only, no prices, customers or names). No network.

Run: python3 -m unittest discover -s tests -v
"""
import contextlib
import copy
import csv
import io
import json
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from planner import order_sheets as O  # noqa: E402
from planner import order_summary as OS  # noqa: E402
from planner import planner_minmax as PM  # noqa: E402
from planner import sheet as S  # noqa: E402
from planner import suggest as SG  # noqa: E402

RULES = S.load_rules()
RUN = '2026-12-17'
GJ, GW, EA, MO, DU = 'Grand Junction', 'Glenwood Springs', 'Eagle', 'Montrose', 'Durango'
PAGE = os.path.join(ROOT, 'tests', 'fixtures', 'planner_minmax', 'planner_fixture.html')
WEEKLY = os.path.join(ROOT, 'tests', 'fixtures', 'order_sheets', 'weekly.json')


def _load_module(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BUILD = _load_module('build_order_sheets_1217', os.path.join(ROOT, 'scripts', 'build_order_sheets.py'))


def data(stock=(), setup=None, transfers=(), sales=None, planner=None, open_pos=()):
    """setup / sales / planner None = not loaded. stock: (yard, item, on_hand)."""
    d = {'stock': [{'yard': y, 'item': i, 'on_hand': oh, 'allocated': 0} for y, i, oh in stock],
         'open_pos': [{'po': po, 'yard': y, 'item': i, 'qty': q} for po, y, i, q in open_pos],
         'customer_po_lines': [],
         'open_transfers': [{'transfer': t, 'item': i, 'from': f, 'to': to, 'qty': q}
                            for t, i, f, to, q in transfers],
         'open_sos': []}
    if setup is not None:
        d['setup'] = [{'yard': y, 'item': i, 'stocked': 'Y', 'min': mn, 'max': mx}
                      for y, i, mn, mx in setup]
    if sales is not None:
        d['sales_12m'] = [{'yard': y, 'item': i, 'sold_12m': q} for y, i, q in sales]
    if planner is not None:
        d['planner_minmax'] = [{'yard': y, 'item': i, 'min': mn, 'max': mx, 'stock': True,
                                'source': 'planner', 'figures': dict(fig or {})}
                               for y, i, mn, mx, fig in planner]
    return d


def override(rid, yard, item, mn, mx):
    return {'rule_id': rid, 'yard': yard, 'item': item, 'min_qty': str(mn), 'max_qty': str(mx),
            'reason': 'made-up test row', 'source_file': '', 'source_ref': '', 'said_by': '',
            'source_date': RUN, 'status': 'active', 'conflict_id': '', 'notes': '',
            'decision_ref': '', 'pending_on': ''}


def skip(rid, yard, item, stype='skip', reason='made-up reason', dur='', expires='', pending=''):
    return {'rule_id': rid, 'yard': yard, 'item': item, 'match_type': 'code', 'skip_type': stype,
            'reason': reason, 'source_file': '', 'source_ref': '', 'said_by': '',
            'source_date': RUN, 'status': 'active', 'conflict_id': '', 'notes': '',
            'skip_duration': dur, 'expires_on': expires, 'decision_ref': '', 'pending_on': pending}


def rules_with(overrides=(), skips=(), hub_items=(), pack_sizes=()):
    r = copy.deepcopy(RULES)
    r['minmax_overrides'] += list(overrides)
    r['item_skips'] += list(skips)
    r['hub_items'] += list(hub_items)
    r['pack_sizes'] += list(pack_sizes)
    return r


def po(item, yard, d, rules, **kw):
    return SG.suggest({'item': item, 'yard': yard, 'kind': 'po', 'run_date': RUN, **kw}, d, rules)


def xfer(item, frm, to, d, rules):
    return SG.suggest({'item': item, 'yard': to, 'from_yard': frm, 'kind': 'transfer',
                       'run_date': RUN}, d, rules)


def has(texts, part):
    return any(part in t for t in texts)


# ---------------------------------------------------------------------------
# 1. SV 907 Product Group fallback routing
# ---------------------------------------------------------------------------

class TestSv907Fallback(unittest.TestCase):

    ITEMS = {
        'T1217A': {'category': 'jt', 'product_group': 'Test Group Pure'},
        'T1217B': {'category': 'jt', 'product_group': ' test group pure '},   # same group, case/space
        'T1217C': {'product_group': 'Test Group Pure'},                       # -> jt
        'T1217D': {'category': 'fast', 'product_group': 'Test Group Split'},
        'T1217E': {'category': 'seal', 'product_group': 'Test Group Split'},
        'T1217F': {'product_group': 'Test Group Split'},                      # split: left blank
        'T1217G': {'product_group': 'Test Group Unknown'},                    # unknown: left blank
        'T1217H': {'category': 'hub', 'hub_group': 'grid', 'product_group': 'Test Group Hub'},
        'T1217I': {'product_group': 'Test Group Hub'},                        # -> hub / grid
        'T1217J': {'category': 'hub', 'product_group': 'Test Group HubNoGroup'},   # not a known key
        'T1217K': {'product_group': 'Test Group HubNoGroup'},                 # unknown: left blank
        'T1217L': {'category': 'bogus', 'product_group': 'Test Group Bogus'},  # not a routing key
        'T1217M': {'product_group': 'Test Group Bogus'},
        'T1217N': {'category': 'arch'},                                       # no group: untouched
        'T1217P': {},                                                         # nothing: untouched
    }

    def run_fill(self, items=None):
        return S.fill_categories_from_sv907(copy.deepcopy(items or self.ITEMS))

    def test_pure_group_routes_split_and_unknown_stay_blank(self):
        out, counts = self.run_fill()
        self.assertEqual(out['T1217C']['category'], 'jt')
        self.assertEqual(out['T1217C']['category_source'], S.SV907_CATEGORY_SOURCE)
        self.assertNotIn('hub_group', out['T1217C'])
        for code in ('T1217F', 'T1217G', 'T1217K', 'T1217M'):
            self.assertFalse(out[code].get('category'), code)
            self.assertNotIn('category_source', out[code])
        self.assertEqual(counts, {'known_items_with_group': 5, 'groups_pure': 2, 'groups_split': 1,
                                  'uncategorized_with_group': 6, 'routed_pure_group': 2,
                                  'left_split_group': 1, 'left_unknown_group': 3})

    def test_hub_group_is_filled_with_a_hub_category(self):
        out, _ = self.run_fill()
        self.assertEqual((out['T1217I']['category'], out['T1217I']['hub_group']), ('hub', 'grid'))

    def test_existing_values_never_change(self):
        out, _ = self.run_fill()
        for code, d in self.ITEMS.items():
            for k, v in d.items():
                self.assertEqual(out[code][k], v, (code, k))
        self.assertEqual(out['T1217N'], {'category': 'arch'})
        self.assertEqual(out['T1217P'], {})

    def test_hub_and_non_hub_in_one_group_is_split(self):
        items = {'T1217A': {'category': 'hub', 'hub_group': 'ACT', 'product_group': 'G'},
                 'T1217B': {'category': 'hub', 'hub_group': 'grid', 'product_group': 'G'},
                 'T1217C': {'product_group': 'G'}}
        out, counts = self.run_fill(items)
        self.assertFalse(out['T1217C'].get('category'))
        self.assertEqual(counts['groups_split'], 1)

    def test_filled_items_do_not_feed_the_lookup_and_input_is_not_changed(self):
        items = copy.deepcopy(self.ITEMS)
        before = copy.deepcopy(items)
        out, _ = S.fill_categories_from_sv907(items)
        self.assertEqual(items, before)
        again, counts = S.fill_categories_from_sv907(out)
        self.assertEqual(again, out)
        self.assertEqual(counts['routed_pure_group'], 0)
        # Filled items (T1217C, T1217I) count as known only on a second pass.
        self.assertEqual(counts['known_items_with_group'], 7)

    def test_sv907_never_fills_is_kept(self):
        self.assertEqual(S.SV907_NEVER_FILLS, ('category', 'hub_group'))
        self.assertEqual(S.ROUTING_CATEGORIES, O.CATEGORIES)

    def test_counts_hold_no_codes_or_groups(self):
        _, counts = self.run_fill()
        self.assertNotIn('T1217', json.dumps(counts))
        self.assertNotIn('Group', json.dumps(counts))

    def test_order_line_routes_and_names_the_source(self):
        with open(WEEKLY) as f:
            d = json.load(f)
        known = next(c for c, v in d['items'].items() if v.get('category') == 'jt')
        d['items'][known]['product_group'] = 'Test Group Pure'
        for y in (GJ, GW, MO, DU, EA):
            d['datasets']['stock'].append({'yard': y, 'item': 'T1217Q', 'on_hand': 0, 'allocated': 0})
        d['items']['T1217Q'] = {'description': 'made-up', 'vendor': 'TEST VENDOR B',
                                'product_group': 'Test Group Pure'}
        rules = rules_with(overrides=[override('MMT1217', MO, 'T1217Q', 2, 6)])
        before = O.build_order_sheets(S.inputs_from_fixture(d), d['items'], d['run_date'], rules)
        ln = next(ln for bs in before.sheets for ln in bs.lines() if (ln.yard, ln.item) == (MO, 'T1217Q'))
        self.assertEqual(ln.route.sheet, O.UNROUTED)
        items, _ = S.fill_categories_from_sv907(d['items'])
        after = O.build_order_sheets(S.inputs_from_fixture(d), items, d['run_date'], rules)
        ln = next(ln for bs in after.sheets for ln in bs.lines() if (ln.yard, ln.item) == (MO, 'T1217Q'))
        self.assertNotEqual(ln.route.sheet, O.UNROUTED)
        self.assertIn(S.SV907_CATEGORY_NOTE, ln.route.notes)
        self.assertEqual(ln.suggested, 6)


# ---------------------------------------------------------------------------
# 2. Shared config/packs pack counts
# ---------------------------------------------------------------------------

def page():
    return PM.load_planner_page(PAGE)


class TestSharedPacks(unittest.TestCase):

    PACKS = {'rows': {'Grand Junction|ZPL1': {'q': 25, 'by': 'made-up', 'at': '2026-12-17'},
                      'Grand Junction|ZS362-10': {'q': 40},
                      'Montrose|ZDW8': {'q': 50},
                      'Nowhere|ZZZ': {'q': 3},
                      'Eagle|ZOT1': {'q': 0},
                      'Eagle|ZOT2': {'q': 'x'}}}

    def test_parse_packs(self):
        rep = {}
        packs = PM.parse_packs(self.PACKS, rep)
        self.assertEqual(packs, {'Grand Junction|ZPL1': 25, 'Grand Junction|ZS362-10': 40,
                                 'Montrose|ZDW8': 50, 'Nowhere|ZZZ': 3})
        self.assertEqual(rep, {'packs_given': 6, 'packs_ignored': 2})
        self.assertEqual(PM.parse_packs(self.PACKS['rows']), packs)   # the rows map alone
        self.assertEqual(PM.parse_packs(None), {})
        self.assertEqual(PM.parse_packs({}), {})
        self.assertEqual(PM.parse_packs({'rows': {'A|B': {'q': '12'}, 'A|C': {'q': True}}}), {'A|B': 12})
        with self.assertRaises(PM.PlannerPageError):
            PM.parse_packs({'rows': ['not', 'a', 'map']})

    def test_empty_by_default_and_unchanged_without_packs(self):
        p = page()
        base = PM.compute(p)
        for packs in (None, {}):
            again = PM.compute(page(), packs=packs)
            self.assertEqual({k: (r.min, r.max, r.lot) for k, r in base.items()},
                             {k: (r.min, r.max, r.lot) for k, r in again.items()})
        self.assertTrue(all(r.pack_set is None for r in base.values()))
        self.assertFalse(any('pack_set' in r['figures'] for r in PM.planner_dataset(base)))

    def test_pack_replaces_the_pack_count(self):
        rep = {}
        base = PM.compute(page())
        rows = PM.compute(page(), packs=PM.parse_packs(self.PACKS), report=rep)
        self.assertEqual(rep, {'pack_rows_changed': 3, 'packs_unmatched': 1})
        k = (GJ, 'ZPL1')                                     # fasteners: lot in packs of 25
        self.assertEqual((rows[k].pack_set, rows[k].pack_unit), (25, 'pack'))
        self.assertEqual(rows[k].lot % 25, 0)
        self.assertEqual(rows[k].max, rows[k].min + rows[k].lot)
        self.assertEqual(rows[k].min, base[k].min)
        k = (GJ, 'ZS362-10')                                 # steel: lift 40, half lift 20
        self.assertEqual((rows[k].pack_set, rows[k].pack_unit), (40, 'lift'))
        self.assertEqual(rows[k].lot % 20, 0)
        k = (MO, 'ZDW8')                                     # drywall: bunks of 50, min in bunks
        self.assertEqual((rows[k].pack_set, rows[k].pack_unit), (50, 'bunk'))
        self.assertEqual((rows[k].min % 50, rows[k].lot % 50), (0, 0))
        changed = {key for key in base if (base[key].min, base[key].max) != (rows[key].min, rows[key].max)}
        self.assertLessEqual(changed, {(GJ, 'ZPL1'), (GJ, 'ZS362-10'), (MO, 'ZDW8')})
        ds = {(r['yard'], r['item']): r for r in PM.planner_dataset(rows)}
        self.assertEqual((ds[(GJ, 'ZPL1')]['figures']['pack_set'],
                          ds[(GJ, 'ZPL1')]['figures']['pack_unit']), (25, 'pack'))

    def test_pack_key_is_yard_specific_like_the_page(self):
        rows = PM.compute(page(), packs={'Montrose|ZS362-10': 40})
        base = PM.compute(page())
        self.assertEqual(rows[(GJ, 'ZS362-10')].max, base[(GJ, 'ZS362-10')].max)
        self.assertEqual(rows[(MO, 'ZS362-10')].pack_set, 40)

    def test_browser_local_settings_stay_ignored(self):
        self.assertEqual(PM.DEFAULTS['ovr'], {})
        self.assertEqual(PM.DEFAULTS['ssItem'], {})

    def test_suggest_uses_the_shared_pack_when_no_pack_rule(self):
        d = data(stock=[(MO, 'T1217PK', 7)], planner=[(MO, 'T1217PK', 10, 30, {'pack_set': 12,
                                                                                'pack_unit': 'pack'})])
        s = po('T1217PK', MO, d, RULES)
        self.assertEqual(s.qty, 24)                       # 30 - 7 = 23, whole packs of 12
        self.assertIn(SG.PLANNER_PACK, s.rule_ids)
        self.assertEqual(s.figures['pack'], {'rule': SG.PLANNER_PACK, 'order_by': 'pack', 'multiple': 12})
        d['planner_minmax'][0]['figures'] = {}
        self.assertEqual(po('T1217PK', MO, d, RULES).qty, 23)

    def test_shared_pack_vs_pack_sizes_row(self):
        row = {'rule_id': 'PKT1217', 'item': 'T1217PK', 'match_type': 'code', 'yard': MO,
               'description': '', 'order_by': 'box', 'pack_qty': '10', 'pallet_qty': '',
               'pack_unit': 'box', 'applies_to': 'po', 'status': 'active', 'pending_on': ''}
        rules = rules_with(pack_sizes=[row])
        d = data(stock=[(MO, 'T1217PK', 10)], planner=[(MO, 'T1217PK', 10, 30, {'pack_set': 12,
                                                                                 'pack_unit': 'pack'})])
        s = po('T1217PK', MO, d, rules)
        self.assertIsNone(s.qty)
        self.assertIn('pack_rules_disagree', s.decisions)
        self.assertTrue(has(s.open, 'planner.html shared pack (config/packs) 12'))
        d['planner_minmax'][0]['figures']['pack_set'] = 10
        s = po('T1217PK', MO, d, rules)
        self.assertEqual(s.qty, 20)                       # 30 - 10 in boxes of 10, both say 10
        self.assertIn('PKT1217', s.rule_ids)

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = BUILD.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_cli_packs_needs_page_and_refuses_repo_paths(self):
        with tempfile.TemporaryDirectory() as d:
            packs = os.path.join(d, 'packs.json')
            with open(packs, 'w') as f:
                json.dump(self.PACKS, f)
            code, _o, err = self.run_cli([WEEKLY, '--out', os.path.join(d, 'o'), '--planner-packs', packs])
            self.assertEqual(code, 2)
            self.assertIn('needs --planner-html', err)
            inside = os.path.join(ROOT, 'tests', 'fixtures', 'order_sheets', 'weekly.json')
            page_copy = os.path.join(d, 'planner.html')
            with open(PAGE) as src, open(page_copy, 'w') as dst:
                dst.write(src.read())
            code, _o, err = self.run_cli([WEEKLY, '--out', os.path.join(d, 'o'),
                                          '--planner-html', page_copy, '--planner-packs', inside])
            self.assertEqual(code, 2)
            self.assertIn('inside the repository', err)
            code, out, err = self.run_cli([WEEKLY, '--out', os.path.join(d, 'o'),
                                           '--planner-html', page_copy, '--planner-packs', packs])
            self.assertEqual(code, 0, err)
            self.assertIn('planner packs (config/packs): packs_given=6, packs_ignored=2, '
                          'pack_rows_changed=3, packs_unmatched=1', out)
            self.assertNotIn('ZPL1', out)


# ---------------------------------------------------------------------------
# 4. Permanent skip vs override; temporary holds
# ---------------------------------------------------------------------------

class TestSkipsAndHolds(unittest.TestCase):

    def test_hold_regex_is_max_build_minmax(self):
        self.assertEqual(SG.HOLD_RE.pattern,
                         r'leave \S+.{0,40}alone|\bhold|paused|can wait|until|for now|code question')
        self.assertTrue(SG.HOLD_RE.flags & re.I)

    def test_permanent_skip_wins_over_nonzero_override(self):
        rules = rules_with([override('MMT1', MO, 'T1217S', 10, 30)], [skip('SKT1', MO, 'T1217S')])
        s = po('T1217S', MO, data(stock=[(MO, 'T1217S', 0)]), rules)
        self.assertEqual((s.qty, s.status), (0, 'zero'))
        self.assertIn('SKT1', s.rule_ids)
        self.assertNotIn('skip_vs_override', s.decisions)
        self.assertTrue(has(s.flags, 'SKT1 (skip) wins over the active min/max override'))

    def test_permanent_skip_wins_over_planner_and_other_zero_types(self):
        for stype in ('skip', 'not_stocked', 'exclude', 'no_reorder', 'sell_down'):
            rules = rules_with([], [skip('SKT2', MO, 'T1217S', stype, dur='permanent')])
            s = po('T1217S', MO, data(stock=[(MO, 'T1217S', 0)],
                                      planner=[(MO, 'T1217S', 10, 30, {})]), rules)
            self.assertEqual((s.qty, s.status), (0, 'zero'), stype)

    def test_hold_does_not_zero_the_minmax(self):
        for stype, reason, dur in (('hold', 'made-up', ''),
                                   ('skip', 'can wait for the next truck', ''),
                                   ('skip', 'off the order for now', ''),
                                   ('skip', 'vendor paused', ''),
                                   ('skip', 'on hold', ''),
                                   ('leave_alone', 'leave TX1 alone for a while', ''),
                                   ('skip', 'wait until the new code', ''),
                                   ('skip', 'code question to the buyer', ''),
                                   ('skip', 'made-up', 'one_time')):
            rules = rules_with([override('MMT1', MO, 'T1217S', 10, 30)],
                               [skip('SKT3', MO, 'T1217S', stype, reason, dur)])
            s = po('T1217S', MO, data(stock=[(MO, 'T1217S', 0)]), rules)
            self.assertIsNone(s.qty, (stype, reason))
            self.assertEqual(s.status, 'hold', (stype, reason))
            self.assertTrue(has(s.open, 'min/max is not set to 0/0'))
            self.assertEqual(s.decisions, [])

    def test_permanent_duration_is_not_a_hold_even_with_hold_words(self):
        row = skip('SKT4', MO, 'T1217S', 'skip', 'not stocked here for now', 'permanent')
        self.assertFalse(SG.is_temporary_hold(row))
        rules = rules_with([override('MMT1', MO, 'T1217S', 10, 30)], [row])
        s = po('T1217S', MO, data(stock=[(MO, 'T1217S', 0)]), rules)
        self.assertEqual((s.qty, s.status), (0, 'zero'))

    def test_plain_skip_is_not_a_hold(self):
        self.assertFalse(SG.is_temporary_hold(skip('SKT5', MO, 'X', 'skip', 'not a mover here')))
        self.assertTrue(SG.is_temporary_hold(skip('SKT5', MO, 'X', 'hold', 'not a mover here')))

    def test_permanent_skip_beats_a_hold_on_the_same_line(self):
        rules = rules_with([], [skip('SKT6', MO, 'T1217S', 'hold'), skip('SKT7', MO, 'T1217S', 'skip')])
        s = po('T1217S', MO, data(stock=[(MO, 'T1217S', 0)]), rules)
        self.assertEqual((s.qty, s.status), (0, 'zero'))
        self.assertTrue(has(s.flags, 'SKT6 (temporary hold) also covers'))

    def test_expired_hold_is_ignored(self):
        rules = rules_with([override('MMT1', MO, 'T1217S', 10, 30)],
                           [skip('SKT8', MO, 'T1217S', 'hold', dur='one_time', expires='2026-12-01')])
        s = po('T1217S', MO, data(stock=[(MO, 'T1217S', 4)]), rules)
        self.assertEqual(s.qty, 26)

    def test_sk0238_is_a_dated_rule_4_hold(self):
        with open(os.path.join(ROOT, 'rules', 'item_skips.csv'), newline='') as f:
            row = next(r for r in csv.DictReader(f) if r['rule_id'] == 'SK0238')
        self.assertEqual((row['yard'], row['item'], row['skip_type'], row['skip_duration'],
                          row['status'], row['decision_ref']),
                         (GJ, 'DVTF', 'hold', 'one_time', 'active', 'Max 2026-12-17 Q18'))
        self.assertTrue(row['pending_on'])
        self.assertIn('Max 2026-12-17 rule 4', row['notes'])
        self.assertTrue(SG.is_temporary_hold(row))

    def test_hold_is_counted_off_the_sheet_in_plain_words(self):
        with open(WEEKLY) as f:
            d = json.load(f)
        res = O.build_order_sheets(S.inputs_from_fixture(d), d['items'], d['run_date'], RULES)
        self.assertFalse([ln for bs in res.sheets for ln in bs.lines() if ln.item == 'DVTF'])
        self.assertGreaterEqual(res.counts.get(O.HOLD_COUNT, 0), 1)
        self.assertIn(O.HOLD_COUNT, OS.NOT_ON_SHEET)


# ---------------------------------------------------------------------------
# 5. Grand Junction transfers
# ---------------------------------------------------------------------------

CONTAINER_ROW = {'rule_id': 'HBT1217', 'hub_yard': GJ, 'item': 'T1217CS', 'match_type': 'code',
                 'category': 'made-up container', 'spoke_yards': f'{EA};{GW};{MO};{DU}',
                 'hub_role': 'hub_buys_for_network', 'buyer': '', 'source_file': '',
                 'source_ref': 'container_items', 'said_by': '', 'source_date': RUN,
                 'status': 'active', 'conflict_id': '', 'notes': '', 'decision_ref': '',
                 'pending_on': ''}


class TestGjTransfers(unittest.TestCase):

    def gj(self, item='T1217X', setup=((EA, 5, 10), (GJ, 20, 60)), planner=((EA, 6, 12), (GJ, 20, 60))):
        return data(stock=[(GJ, item, 100), (EA, item, 0)],
                    setup=None if setup is None else [(y, item, mn, mx) for y, mn, mx in setup],
                    planner=[(y, item, mn, mx, {}) for y, mn, mx in planner],
                    sales=[(EA, item, 40), (GJ, item, 400)])

    def test_planner_wins_on_a_gj_transfer_with_a_flag(self):
        s = xfer('T1217X', GJ, EA, self.gj(), RULES)
        self.assertEqual((s.qty, s.status), (12, 'suggested'))
        self.assertNotIn('transfer_minmax_override_vs_bistrack', s.decisions)
        self.assertTrue(has(s.flags, 'on a Grand Junction transfer the planner.html min/max wins'))
        self.assertTrue(has(s.flags, 'BisTrack (SV 893) shows 5/10'))

    def test_override_wins_on_a_gj_transfer_at_both_yards(self):
        rules = rules_with([override('MMT2', EA, 'T1217X', 8, 16), override('MMT3', GJ, 'T1217X', 30, 90)])
        s = xfer('T1217X', GJ, EA, self.gj(), rules)
        self.assertEqual(s.qty, 16)
        self.assertEqual(s.figures['sender']['min'], 30)
        self.assertTrue(has(s.flags, 'MMT2 is 8/16, BisTrack (SV 893) shows 5/10; on a Grand '
                                     'Junction transfer MMT2 wins'))
        self.assertTrue(has(s.flags, 'sender Grand Junction: MMT3 is 30/90'))

    def test_other_transfers_still_need_a_decision(self):
        d = data(stock=[(GW, 'T1217X', 100), (EA, 'T1217X', 0)],
                 setup=[(EA, 'T1217X', 5, 10), (GW, 'T1217X', 20, 60)],
                 planner=[(EA, 'T1217X', 6, 12, {}), (GW, 'T1217X', 20, 60, {})],
                 sales=[(EA, 'T1217X', 40)])
        s = xfer('T1217X', GW, EA, d, RULES)
        self.assertIsNone(s.qty)
        self.assertIn('transfer_minmax_override_vs_bistrack', s.decisions)

    def test_gj_transfer_without_sv893_is_flagged_not_stopped(self):
        s = xfer('T1217X', GJ, EA, self.gj(setup=None), RULES)
        self.assertEqual(s.qty, 12)
        self.assertTrue(has(s.flags, 'SV 893 min/max not loaded; on a Grand Junction transfer'))

    def test_container_keeps_bistrack_at_gj(self):
        rules = rules_with([override('MMT4', GJ, 'T1217CS', 500, 900), override('MMT5', EA, 'T1217CS', 6, 12)],
                           hub_items=[CONTAINER_ROW])
        d = self.gj('T1217CS', setup=((EA, 5, 10), (GJ, 95, 150)), planner=())
        s = xfer('T1217CS', GJ, EA, d, rules)
        self.assertEqual(s.figures['sender'], {'yard': GJ, 'free': 100, 'min': 95, 'max': 150, 'spare': 5})
        self.assertEqual(s.qty, 5)                            # Eagle wants 12; GJ spares 5 above BisTrack's min
        self.assertIn(SG.BISTRACK_SOURCE, s.rule_ids)
        self.assertTrue(has(s.reasons, "GJ's min/max covers all yards for this item (HBT1217"))
        self.assertTrue(has(s.flags, 'MMT4 is 500/900, BisTrack (SV 893) shows 95/150; BisTrack is used'))
        # The receiving yard still follows the override, flagged.
        self.assertTrue(has(s.flags, 'MMT5 is 6/12, BisTrack (SV 893) shows 5/10; on a Grand '
                                     'Junction transfer MMT5 wins'))

    def test_container_without_a_bistrack_row_needs_data(self):
        rules = rules_with(hub_items=[CONTAINER_ROW])
        d = self.gj('T1217CS', setup=((EA, 6, 12),), planner=((EA, 6, 12), (GJ, 20, 60)))
        s = xfer('T1217CS', GJ, EA, d, rules)
        self.assertIsNone(s.qty)
        self.assertEqual(s.status, 'needs_data')
        self.assertTrue(has(s.open, "no SV 893 min/max row for T1217CS at Grand Junction"))
        d = self.gj('T1217CS', setup=None, planner=((EA, 6, 12), (GJ, 20, 60)))
        self.assertEqual(xfer('T1217CS', GJ, EA, d, rules).status, 'needs_data')

    def test_container_with_no_need_is_zero_without_bistrack(self):
        """The receiving yard is above its min: 0 whatever GJ's min/max is, so the
        missing SV 893 row does not stop the line."""
        rules = rules_with(hub_items=[CONTAINER_ROW])
        d = self.gj('T1217CS', setup=None, planner=((EA, 6, 12), (GJ, 20, 60)))
        d['stock'] = [dict(r, on_hand=9) if r['yard'] == EA else r for r in d['stock']]
        s = xfer('T1217CS', GJ, EA, d, rules)
        self.assertEqual((s.qty, s.status), (0, 'zero'))
        self.assertTrue(has(s.reasons, "GJ's BisTrack min/max is not needed"))

    def test_exception_list_is_data(self):
        self.assertEqual(SG.gj_keeps_bistrack(RULES, 'CS114'), ['HB0005'])
        self.assertEqual(SG.gj_keeps_bistrack(RULES, 'SDZ114'), ['HB0012'])
        self.assertEqual(SG.gj_keeps_bistrack(RULES, 'WM48'), ['WM48 (Max 2026-12-17)'])
        self.assertEqual(SG.gj_keeps_bistrack(RULES, 'T1217X'), [])
        containers = sorted(r['rule_id'] for r in RULES['hub_items']
                            if r.get('source_ref') in SG.GJ_BISTRACK_SOURCE_REFS and r['status'] == 'active')
        self.assertEqual(containers, [f'HB{n:04d}' for n in range(5, 13)])
        self.assertEqual(O.HUB_MINMAX_COVERS_ALL_YARDS, SG.GJ_BISTRACK_SOURCE_REFS)

    def test_wm48_keeps_bistrack_at_gj(self):
        d = data(stock=[(GJ, 'WM48', 100), (EA, 'WM48', 0)],
                 setup=[(EA, 'WM48', 6, 12), (GJ, 'WM48', 80, 120)],
                 planner=[(EA, 'WM48', 6, 12, {})], sales=[(EA, 'WM48', 40)])
        s = xfer('WM48', GJ, EA, d, RULES)
        self.assertEqual((s.figures['sender']['min'], s.figures['sender']['max']), (80, 120))
        self.assertEqual(s.qty, 12)                           # GJ spare 20 above BisTrack's min 80
        self.assertIn(SG.BISTRACK_SOURCE, s.rule_ids)

    def test_gj_po_is_unchanged(self):
        """Only transfers out of GJ change: a PO at GJ still uses its override."""
        rules = rules_with([override('MMT4', GJ, 'T1217CS', 500, 900)], hub_items=[CONTAINER_ROW])
        d = data(stock=[(GJ, 'T1217CS', 100)], setup=[(GJ, 'T1217CS', 95, 150)])
        s = po('T1217CS', GJ, d, rules)
        self.assertEqual(s.figures['minmax_rule'], 'MMT4')
        self.assertEqual(s.qty, 800)


if __name__ == '__main__':
    unittest.main()
