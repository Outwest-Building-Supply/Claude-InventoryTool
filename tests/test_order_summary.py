"""Browser summary page (planner/order_summary.py) for the weekly buyer order sheets.

Uses the made-up fixture tests/fixtures/order_sheets/weekly.json. No network.
Run: python3 -m unittest discover -s tests -v
"""
import copy
import html
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from planner import order_sheets as O  # noqa: E402
from planner import order_summary as OS  # noqa: E402
from planner import sheet as S  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    'build_order_sheets_for_summary', os.path.join(ROOT, 'scripts', 'build_order_sheets.py'))
CLI = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CLI)

FIXTURE = os.path.join(ROOT, 'tests', 'fixtures', 'order_sheets', 'weekly.json')
SAMPLE_WORDS = ('Draft for Graham only', 'made-up test data', 'Sample data only', 'sample costs')
NOTHING_SENT = 'Nothing has been ordered or sent.'


def fixture():
    with open(FIXTURE) as f:
        return json.load(f)


def build(data=None):
    data = data or fixture()
    return O.build_order_sheets(S.inputs_from_fixture(data), data['items'], data['run_date'],
                                S.load_rules())


_RESULT = None


def result():
    global _RESULT
    if _RESULT is None:
        _RESULT = build()
    return _RESULT


def page(res=None):
    res = res or result()
    return OS.render_summary_html(res, sample=OS.is_sample(res))


def cards(text):
    return re.findall(r'<div class="n">(.*?)</div><div class="l">(.*?)</div>', text)


def table_rows(text, heading):
    part = text.split(f'<h2>{heading}</h2>', 1)[1].split('</table>', 1)[0]
    rows = re.findall(r'<tr>(.*?)</tr>', part, re.S)[1:]   # skip the header row
    return [[html.unescape(re.sub(r'<[^>]+>', '', c)) for c in re.findall(r'<td[^>]*>(.*?)</td>', r, re.S)]
            for r in rows]


class TestNumbers(unittest.TestCase):

    def test_cards_equal_summary_sums(self):
        sheets = O.summary(result())['sheets']
        got = cards(page())
        self.assertEqual(len(got), 4)
        self.assertEqual(int(got[0][0]), sum(s['po_lines'] for s in sheets))
        self.assertEqual(int(got[1][0]), sum(s['transfer_lines'] for s in sheets))
        self.assertEqual(int(got[2][0]), sum(s['check_lines'] for s in sheets))
        self.assertEqual(got[3][0], f"${sum(s['po_dollars'] for s in sheets):,.0f}")
        self.assertEqual(got[3][1], 'Suggested purchase total, sample costs')

    def test_each_table_row_matches_its_summary_sheet(self):
        sheets = O.summary(result())['sheets']
        rows = table_rows(page(), 'By sheet')
        self.assertEqual(len(rows), len(sheets))
        for row, s, bs in zip(rows, sheets, result().sheets):
            who, _yard, po, xf, ck, dollars, status = row
            self.assertEqual(who, bs.who)
            self.assertEqual((int(po), int(xf), int(ck)),
                             (s['po_lines'], s['transfer_lines'], s['check_lines']))
            self.assertEqual(dollars, f"${s['po_dollars']:,.0f}")
            if s['blocked_sections']:
                self.assertEqual(status, 'Blocked')
            elif s['sheet'] == O.UNROUTED:
                self.assertEqual(status, 'Needs a buyer')
            elif s['check_lines']:
                self.assertEqual(status, f"{s['check_lines']} to check")
            else:
                self.assertEqual(status, 'Ready to review')

    def test_yard_column(self):
        rows = {r[0]: r[1] for r in table_rows(page(), 'By sheet')}
        self.assertEqual(rows['Colorists'], 'Stucco and plaster')
        self.assertEqual(rows['Hugh'], 'Hub')
        self.assertEqual(rows['Unrouted review'], 'No buyer')
        self.assertEqual(rows['Edwin'], 'Glenwood')

    def test_every_check_line_appears(self):
        text = page()
        rows = table_rows(text, 'Check before ordering')
        checks = [ln for bs in result().sheets for ln in bs.lines() if ln.in_check]
        self.assertEqual(len(rows), len(checks))
        self.assertEqual(len(rows), sum(s['check_lines'] for s in O.summary(result())['sheets']))
        for ln, row in zip(checks, rows):
            self.assertTrue(row[0].startswith(ln.item), (ln.item, row))
            self.assertTrue(row[2].strip())

    def test_unmapped_reason_shown_raw(self):
        raw = 'made-up reason with no plain wording yet'
        self.assertEqual(OS.plain_reason(raw), raw)
        # A skip-vs-override stop joined with another part is not cut short.
        joined = ('no suggested quantity (needs_decision): SK0001 (skip, no skip_duration) and an '
                  'active non-zero min/max override both cover X at Y; other open item')
        self.assertEqual(OS.plain_reason(joined), joined)

    def test_dvtf_hold_is_not_a_check_line(self):
        """GJ DVTF: SK0238 is a hold since 2026-12-17 (Max, rule 4), not a skip that
        conflicts with its override; it is counted off the sheets in plain words."""
        text = page()
        self.assertFalse([r for r in table_rows(text, 'Check before ordering') if r[0].startswith('DVTF')])
        self.assertIn(OS.NOT_ON_SHEET[O.HOLD_COUNT], text)

    def test_no_internal_labels_in_check_reasons(self):
        for row in table_rows(page(), 'Check before ordering'):
            for raw in ('needs_decision', 'needs_data', 'skip_duration', 'no suggested quantity ('):
                self.assertNotIn(raw, row[2], row)


def blocked_result():
    """The fixture with a made-up hub conflict (PR #40 retired the MM0665..MM0669
    one): an item stocked at another yard that also has a GJ hub default."""
    rules = S.load_rules()
    rules['hub_items'].append({
        'rule_id': 'HBZQ1', 'hub_yard': 'Montrose', 'item': '^ZQ-CT', 'match_type': 'code_regex',
        'category': 'Testvendor grid', 'spoke_yards': '', 'hub_role': 'stocked_at_one_yard',
        'buyer': '', 'source_file': 'STATUS.md', 'source_ref': 'test', 'said_by': 'test',
        'source_date': '2026-12-15', 'status': 'active', 'conflict_id': '', 'notes': '',
        'decision_ref': '', 'pending_on': ''})
    rules['minmax_overrides'].append({
        'rule_id': 'MMZQ1', 'yard': 'Grand Junction', 'item': 'ZQ-CT1', 'min_qty': '0',
        'max_qty': '0', 'reason': 'made up', 'source_file': 'STATUS.md',
        'source_ref': 'gj_hub_defaults.set.ZQ-CT1', 'said_by': 'test', 'source_date': '2026-12-15',
        'status': 'active', 'conflict_id': '', 'notes': '', 'decision_ref': '', 'pending_on': ''})
    data = fixture()
    return O.build_order_sheets(S.inputs_from_fixture(data), data['items'], data['run_date'], rules)


class TestHubBlock(unittest.TestCase):

    def test_hub_not_blocked_on_the_fixture(self):
        hub = next(bs for bs in result().sheets if bs.key == O.HUB_SHEET)
        self.assertFalse(hub.blocks)
        self.assertNotIn('Hub is blocked', page())

    def test_hub_block_section(self):
        res = blocked_result()
        text = page(res)
        hub = next(bs for bs in res.sheets if bs.key == O.HUB_SHEET)
        self.assertTrue(hub.blocks)
        self.assertIn('<h2>Hub is blocked</h2>', text)
        self.assertIn(f'{len(hub.blocks)} blocks', text)
        for b in hub.blocks:
            self.assertIn(html.escape(b['message'].split(': ', 1)[-1]), text)
            self.assertIn(html.escape(b['item']), text)

    def test_page_does_not_pick_a_rule(self):
        text = page(blocked_result())
        self.assertIn('Two rules disagree', text)
        self.assertIn('Max has to pick', text)
        section = text.split('<h2>Hub is blocked</h2>', 1)[1].split('<h2>', 1)[0]
        prose = re.sub(r'<li>.*?</li>', '', section, flags=re.S)   # outside the raw block messages
        self.assertNotRegex(prose, r'HB\d{4}')
        for word in ('we chose', 'we picked', 'using rule', 'applied rule', 'wins'):
            self.assertNotIn(word, prose.lower())

    def test_no_hub_section_without_blocks(self):
        res = copy.deepcopy(result())
        for bs in res.sheets:
            bs.sections = [{**s, 'blocked': False} for s in bs.sections]
            bs.blocks = []
        self.assertNotIn('is blocked</h2>', page(res))


class TestWording(unittest.TestCase):

    def test_sample_banner_for_fixture(self):
        self.assertTrue(OS.is_sample(result()))
        text = page()
        self.assertIn('Draft for Graham only. Built from made-up test data, not a real week. '
                      'Nothing has been ordered or sent.', text)
        self.assertIn('This page is the review view. Sample data only.</footer>', text)
        self.assertIn('Week of December 15, 2026.', text)

    def test_real_source_has_no_sample_wording(self):
        res = copy.copy(result())
        res.source = 'staging latest_good_night'
        self.assertFalse(OS.is_sample(res))
        text = page(res)
        for w in SAMPLE_WORDS:
            self.assertNotIn(w, text)
        self.assertIn(NOTHING_SENT, text)
        self.assertIn('Suggested quantities are drafts for the buyers to review.', text)
        self.assertIn('This page is the review view.</footer>', text)

    def test_not_on_sheet_counts(self):
        text = page()
        section = text.split('<h2>Not on any sheet</h2>', 1)[1]
        items = re.findall(r'<li>(.*?)</li>', section)
        self.assertEqual(len(items), len(result().counts))
        for key, n in result().counts.items():
            self.assertIn(f'{html.escape(OS._sentence(key))}: {n}', items)

    def test_escaping(self):
        res = copy.deepcopy(result())
        bad = '<script>alert(1)</script>'
        ln = next(ln for bs in res.sheets for ln in bs.lines() if ln.in_check)
        ln.description = 'desc ' + bad
        ln.check_reasons.append('odd reason ' + bad)
        text = page(res)
        self.assertNotIn(bad, text)
        self.assertNotIn('<script', text)
        self.assertIn('desc &lt;script&gt;alert(1)&lt;/script&gt;', text)
        self.assertIn('odd reason &lt;script&gt;alert(1)&lt;/script&gt;', text)


class TestCli(unittest.TestCase):

    def test_cli_writes_html_next_to_xlsx(self):
        with tempfile.TemporaryDirectory() as d:
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = CLI.main([FIXTURE, '--out', d])
            self.assertEqual(code, 0)
            files = os.listdir(d)
            self.assertTrue(any(f.endswith('.xlsx') for f in files))
            name = 'order_summary_2026-12-15.html'
            self.assertIn(name, files)
            self.assertIn(f'summary page: {name}', out.getvalue())
            with open(os.path.join(d, name), encoding='utf-8') as f:
                text = f.read()
            self.assertNotRegex(text, r'(?i)https?://|//[a-z0-9.-]+\.[a-z]{2,}/')
            self.assertNotRegex(text, r'(?i)<script|<link|<img|@import|url\(')
            self.assertEqual(text, page())


if __name__ == '__main__':
    unittest.main()
