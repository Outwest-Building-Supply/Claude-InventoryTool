"""Tests for PR #35 (2026-12-21): Rules UI plan, Phase 1. The nightly planner
reads its rules from Supabase (planner/rules_supabase.py, the planner.rules
override, scripts/nightly_publish.py --rules-source, scripts/check_rules_parity.py,
migration 20261221000000_rules_audit_and_version.sql).

No network: a local fake PostgREST on 127.0.0.1. Rows written in this file are
made up (TST-/Yard X values). The equivalence tests read rules/*.csv at run
time (as every pipeline test does) and copy nothing from them.
"""
import contextlib
import datetime
import decimal
import io
import json
import os
import random
import sys
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (ROOT, HERE, os.path.join(ROOT, 'scripts')):
    if p not in sys.path:
        sys.path.insert(0, p)

import build_order_sheets as B  # noqa: E402
import check_rules_parity as CP  # noqa: E402
import nightly_publish as NP  # noqa: E402
from nightly_load import SupabaseError  # noqa: E402
from planner import checks as C  # noqa: E402
from planner import history as H  # noqa: E402
from planner import publish as P  # noqa: E402
from planner import rules as R  # noqa: E402
from planner import rules_supabase as RS  # noqa: E402
from planner import sheet as S  # noqa: E402
from rules_supabase_fixture import dumps, supabase_rules_rows  # noqa: E402
from test_nightly_publish import PublishBase  # noqa: E402
from test_pr31_history_standalone import RUN, staging_input  # noqa: E402

MIGRATION = os.path.join(ROOT, 'supabase', 'migrations',
                         '20261221000000_rules_audit_and_version.sql')
KEY = 'eyJFAKE-pr35-key-0000'
ROW_SECRET = 'TST-SECRET-ROW-VALUE'


class FakeRest:
    """A tiny PostgREST for RulesRest: GET only. tables: {name: rows (may hold
    Decimal)}; raw: {name: JSON text}; max_rows caps every page; missing tables
    answer 404 PGRST205; fail maps table -> HTTP status (body quotes made-up
    row data that must never be shown)."""

    def __init__(self):
        self.tables, self.raw, self.missing, self.fail = {}, {}, set(), {}
        self.max_rows = None
        self.requests = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _any(self):
                u = urllib.parse.urlsplit(self.path)
                table = u.path.replace('/rest/v1/', '', 1)
                fake.requests.append({'method': self.command, 'table': table, 'query': u.query,
                                      'headers': {k.lower(): v for k, v in self.headers.items()}})
                if self.command != 'GET':
                    return self._send(405, '{"code":"PGRST000"}')
                if table in fake.missing:
                    return self._send(404, '{"code":"PGRST205","message":"missing"}')
                if table in fake.fail:
                    return self._send(fake.fail[table], json.dumps(
                        {'code': '22P02', 'details': ROW_SECRET}))
                if table in fake.raw:
                    return self._send(200, fake.raw[table])
                q = urllib.parse.parse_qs(u.query)
                rows = list(fake.tables.get(table, []))
                off = int(q.get('offset', ['0'])[0])
                lim = int(q.get('limit', ['1000000'])[0])
                if fake.max_rows is not None:
                    lim = min(lim, fake.max_rows)
                return self._send(200, dumps(rows[off:off + lim]))

            do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = _any

            def _send(self, status, text):
                data = text.encode()
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{self.server.server_address[1]}'
        threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.05},
                         daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def seed_rules(self):
        for t in R.RULES_TABLES:
            self.tables[f'rules_{t}'] = supabase_rules_rows(t)


class FakeRestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeRest()
        self.addCleanup(self.fake.close)
        self.client = RS.RulesRest(self.fake.url, KEY)
        self.addCleanup(R.clear_rules_override)

    def assertSafe(self, text):
        for s in (KEY, self.fake.url, '127.0.0.1', ROW_SECRET):
            self.assertNotIn(s, text)


def header(table):
    return RS.csv_header(table)


def synth_row(table, rule_id, **values):
    """A made-up Supabase row for `table` (every CSV column, plus loaded_at)."""
    row = {c: None for c in header(table)}
    row.update(rule_id=rule_id, status='active', source_date='2026-01-01',
               loaded_at='2026-01-02T03:04:05+00:00')
    row.update(values)
    return row


def synth_rules():
    """Made-up rules for every table (normalized), for the injection tests."""
    out = {t: [RS.normalize_row(synth_row(t, f'ZZ{t[:3].upper()}1'), header(t))]
           for t in R.RULES_TABLES}
    out['yards'] = [RS.normalize_row(synth_row('yards', 'YD9001', yard='Yard X', short_name='X',
                                               yard_code='99', branch_id='9'), header('yards'))]
    return out


# ---------------------------------------------------------------------------
# 1. Paging
# ---------------------------------------------------------------------------

class TestPaging(FakeRestCase):

    def test_pages_until_empty(self):
        self.fake.tables['rules_people'] = [synth_row('people', f'PP{i:04d}') for i in range(25)]
        rows = self.client.select('rules_people', 'select=*&order=rule_id.asc', page_size=10)
        self.assertEqual(len(rows), 25)
        gets = [r for r in self.fake.requests if r['table'] == 'rules_people']
        self.assertEqual(len(gets), 4)                      # 10 + 10 + 5 + empty
        self.assertEqual([urllib.parse.parse_qs(r['query'])['offset'][0] for r in gets],
                         ['0', '10', '20', '25'])
        self.assertTrue(all('order=rule_id.asc' in r['query'] for r in gets))

    def test_server_cap_smaller_than_page_size(self):
        self.fake.max_rows = 7
        self.fake.tables['rules_people'] = [synth_row('people', f'PP{i:04d}') for i in range(1500)]
        rows = self.client.select('rules_people', page_size=1000)
        self.assertEqual(len(rows), 1500)
        self.assertEqual(len({r['rule_id'] for r in rows}), 1500)

    def test_get_only_and_headers(self):
        self.fake.tables['rules_people'] = [synth_row('people', 'PP0001')]
        self.client.select('rules_people')
        self.assertEqual({r['method'] for r in self.fake.requests}, {'GET'})
        h = self.fake.requests[0]['headers']
        self.assertEqual(h['apikey'], KEY)
        self.assertEqual(h['authorization'], 'Bearer ' + KEY)
        self.assertFalse(hasattr(self.client, 'insert'))
        self.assertNotIn(KEY, repr(self.client))

    def test_url_must_be_https_or_local(self):
        for bad in ('', 'ftp://x', 'http://example.com', 'https://u:p@example.com'):
            with self.assertRaises(ValueError) as cm:
                RS.RulesRest(bad, KEY)
            self.assertNotIn(bad or 'x', str(cm.exception) if bad else '')
        with self.assertRaises(ValueError):
            RS.RulesRest('https://example.com', '')

    def test_long_decimals_parsed_as_decimal(self):
        self.fake.raw['rules_jm_truck_factors'] = (
            '[{"rule_id":"JT9001","pct_of_truck_per_unit":0.00303030303030303030,'
            '"units_per_truck":330.0}]')
        page = self.client.get_page('rules_jm_truck_factors', 'select=*')
        self.assertIsInstance(page[0]['pct_of_truck_per_unit'], decimal.Decimal)
        self.assertEqual(RS.text_value(page[0]['pct_of_truck_per_unit']),
                         '0.00303030303030303030')
        self.assertEqual(RS.text_value(page[0]['units_per_truck']), '330')

    def test_errors_hold_status_and_code_only(self):
        self.fake.fail['rules_people'] = 500
        with self.assertRaises(RS.RulesLoadError) as cm:
            self.client.select('rules_people')
        self.assertEqual(str(cm.exception), 'GET rules_people: HTTP 500, code 22P02')
        self.assertSafe(str(cm.exception))
        self.fake.missing.add('rules_yards')
        with self.assertRaises(RS.RulesTableMissing) as cm:
            self.client.select('rules_yards')
        self.assertSafe(str(cm.exception))

    def test_not_json_or_not_list(self):
        self.fake.raw['rules_people'] = 'not json ' + ROW_SECRET
        with self.assertRaises(RS.RulesLoadError) as cm:
            self.client.select('rules_people')
        self.assertSafe(str(cm.exception))
        self.fake.raw['rules_people'] = '{"a": 1}'
        with self.assertRaises(RS.RulesLoadError):
            self.client.select('rules_people')

    def test_connection_failure(self):
        url = self.fake.url
        self.fake.close()
        client = RS.RulesRest(url, KEY, timeout=2)
        with self.assertRaises(RS.RulesLoadError) as cm:
            client.select('rules_people')
        self.assertIn('connection failed', str(cm.exception))
        self.assertNotIn(url, str(cm.exception))


# ---------------------------------------------------------------------------
# 2. Normalization
# ---------------------------------------------------------------------------

class TestNormalize(unittest.TestCase):

    def test_values(self):
        D = decimal.Decimal
        cases = [(None, ''), (80, '80'), (0, '0'), (D('80'), '80'), (D('80.000'), '80'),
                 (D('-3'), '-3'), (D('39.85'), '39.85'), (D('0.125'), '0.125'),
                 (D('0.00303030303030303'), '0.00303030303030303'),
                 (D('1E-7'), '0.0000001'), (D('1.5E+3'), '1500'), (D('2.50'), '2.50'),
                 ('2026-01-31', '2026-01-31'), (datetime.date(2026, 1, 31), '2026-01-31'),
                 ('text, with comma', 'text, with comma'), ('', ''), (True, 'true'),
                 (False, 'false'), (12.5, '12.5')]
        for v, want in cases:
            with self.subTest(v=v):
                got = RS.text_value(v)
                self.assertEqual(got, want)
                self.assertIsInstance(got, str)
        with self.assertRaises(ValueError):
            RS.text_value(D('NaN'))
        with self.assertRaises(ValueError):
            RS.text_value({'a': 1})

    def test_row_shape_matches_csv_header(self):
        h = header('minmax_overrides')
        raw = synth_row('minmax_overrides', 'MM9001', yard='Yard X', item='TST-1',
                        min_qty=decimal.Decimal('4'), max_qty=decimal.Decimal('10.5'),
                        extra_new_column='x')
        raw = dict(reversed(list(raw.items())))          # server column order differs
        row = RS.normalize_row(raw, h)
        self.assertEqual(list(row), h)                    # header order, exactly the header
        self.assertNotIn('loaded_at', row)
        self.assertNotIn('extra_new_column', row)
        self.assertTrue(all(isinstance(v, str) for v in row.values()))
        self.assertEqual((row['min_qty'], row['max_qty'], row['notes'], row['source_date']),
                         ('4', '10.5', '', '2026-01-01'))

    def test_every_table_round_trips_to_the_csv_rows(self):
        """CSV -> Supabase JSON (numbers, nulls, loaded_at) -> normalize == csv.DictReader."""
        for t in R.RULES_TABLES:
            with self.subTest(table=t):
                raw = json.loads(dumps(supabase_rules_rows(t)), parse_float=decimal.Decimal)
                random.Random(7).shuffle(raw)
                got = RS.load_table(lambda _t, _q, _r=raw: _r, t)
                self.assertEqual(got, R._csv_rows(t))


# ---------------------------------------------------------------------------
# 3. Loud failures (no silent empty or CSV fallback)
# ---------------------------------------------------------------------------

class TestLoudFailure(FakeRestCase):

    def setUp(self):
        super().setUp()
        self.fake.seed_rules()

    def test_all_tables_load(self):
        rules = RS.load_rules(self.client.select)
        self.assertEqual(list(rules), list(R.RULES_TABLES))
        self.assertEqual(rules, S.load_rules())
        self.assertNotIn('rules_rule_inventory', {r['table'] for r in self.fake.requests})

    def _fails(self, exc=RS.RulesLoadError):
        with self.assertRaises(exc) as cm:
            RS.load_rules(self.client.select)
        self.assertSafe(str(cm.exception))
        return str(cm.exception)

    def test_missing_table(self):
        self.fake.missing.add('rules_hub_items')
        msg = self._fails(RS.RulesTableMissing)
        self.assertIn('rules_hub_items: table missing', msg)

    def test_http_error(self):
        self.fake.fail['rules_people'] = 503
        self.assertIn('HTTP 503', self._fails())

    def test_empty_table(self):
        self.fake.tables['rules_never_out'] = []
        self.assertIn('rules_never_out: no rows', self._fails())

    def test_missing_column(self):
        rows = self.fake.tables['rules_yards']
        self.fake.tables['rules_yards'] = [{k: v for k, v in r.items() if k != 'branch_id'}
                                           for r in rows]
        self.assertIn('missing column(s) branch_id', self._fails())

    def test_blank_rule_id_or_status(self):
        self.fake.tables['rules_people'] = [synth_row('people', 'PP0001', status=None),
                                            synth_row('people', ' ')]
        msg = self._fails()
        self.assertIn('1 row(s) with no rule_id', msg)
        self.assertIn('1 row(s) with no status', msg)

    def test_duplicate_rule_id(self):
        self.fake.tables['rules_people'] = [synth_row('people', 'PP0001'),
                                            synth_row('people', 'PP0001')]
        self.assertIn('1 duplicate rule_id(s)', self._fails())

    def test_blank_optional_fields_are_fine(self):
        self.fake.tables['rules_people'] = [synth_row('people', 'PP0001')]   # all else null
        rules = RS.load_rules(self.client.select)
        self.assertEqual(rules['people'][0]['email'], '')

    def test_latest_audit_id(self):
        self.fake.missing.add('rules_audit_log')
        self.assertIsNone(RS.latest_audit_id(self.client.get_page))
        self.fake.missing.discard('rules_audit_log')
        self.fake.tables['rules_audit_log'] = []
        self.assertIsNone(RS.latest_audit_id(self.client.get_page))
        self.fake.tables['rules_audit_log'] = [{'id': 42}]
        self.assertEqual(RS.latest_audit_id(self.client.get_page), 42)
        q = [r['query'] for r in self.fake.requests if r['table'] == 'rules_audit_log'][-1]
        self.assertEqual(q, 'select=id&order=id.desc&limit=1')


# ---------------------------------------------------------------------------
# 4. The override reaches sheet.load_rules() and every rules reader
# ---------------------------------------------------------------------------

class TestInjection(unittest.TestCase):

    def tearDown(self):
        R.clear_rules_override()

    def test_default_is_csv(self):
        self.assertFalse(R.rules_override_active())
        self.assertEqual(S.load_rules(), {t: R._csv_rows(t) for t in R.RULES_TABLES})

    def test_override_used_then_cleared(self):
        rules = synth_rules()
        csv_rules = S.load_rules()
        with R.rules_override(rules):
            self.assertTrue(R.rules_override_active())
            self.assertEqual(S.load_rules(), rules)
            self.assertEqual([y['yard'] for y in R.load_table('yards', status=R.ACTIVE)],
                             ['Yard X'])
            self.assertEqual(R.load_table('yards', status='retired'), [])
            # rule_inventory is repo-only: always the CSV.
            self.assertEqual(R.load_table('rule_inventory'), R._csv_rows('rule_inventory'))
            # Callers get copies: changing one does not change the override.
            R.load_table('yards')[0]['yard'] = 'changed'
            self.assertEqual(R.load_table('yards')[0]['yard'], 'Yard X')
        self.assertFalse(R.rules_override_active())
        self.assertEqual(S.load_rules(), csv_rules)

    def test_cleared_on_error(self):
        with self.assertRaises(RuntimeError):
            with R.rules_override(synth_rules()):
                raise RuntimeError('boom')
        self.assertFalse(R.rules_override_active())

    def test_partial_override_refused(self):
        rules = synth_rules()
        del rules['people']
        with self.assertRaises(ValueError) as cm:
            R.set_rules_override(rules)
        self.assertIn('people', str(cm.exception))
        self.assertFalse(R.rules_override_active())

    def test_override_rows_are_copied(self):
        rules = synth_rules()
        with R.rules_override(rules):
            rules['yards'][0]['yard'] = 'changed later'
            self.assertEqual(R.load_table('yards')[0]['yard'], 'Yard X')

    def test_checks_default_yards_come_from_override(self):
        load = [{'BranchCode': '99', 'ProductCode': 'TST-1', 'StockLevelMin': '1',
                 'StockLevelMax': '2', 'Stocked': 'Y'}]
        mm = [{'rule_id': 'MM9001', 'yard': 'Yard X', 'item': 'TST-1', 'min_qty': '1',
               'max_qty': '2', 'status': 'active', 'pending_on': ''}]
        bt = [{'yard': 'Yard X', 'item': 'TST-1', 'min': 1, 'max': 2, 'stocked': 'Y'}]
        with R.rules_override(synth_rules()):
            with_override = C.check_load_line_by_line(load, mm, bt)
        csv_result = C.check_load_line_by_line(load, mm, bt)
        # Yard code 99 exists only in the made-up override: with the CSV yards the line
        # has no yard and is blocked; with the override it matches the approved row.
        self.assertFalse(with_override.blocked)
        self.assertTrue(csv_result.blocked)


# ---------------------------------------------------------------------------
# 5. Supabase-normalized rules give the same pipeline result as the CSVs
# ---------------------------------------------------------------------------

def supabase_normalized_rules(shuffle_seed=None):
    out = {}
    for t in R.RULES_TABLES:
        raw = json.loads(dumps(supabase_rules_rows(t)), parse_float=decimal.Decimal)
        if shuffle_seed is not None:
            random.Random(shuffle_seed).shuffle(raw)
        out[t] = RS.load_table(lambda _t, _q, _r=raw: _r, t)
    return out


class TestSameResult(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.sb_rules = supabase_normalized_rules(shuffle_seed=11)

    def tearDown(self):
        R.clear_rules_override()

    def test_rules_dict_identical(self):
        self.assertEqual(self.sb_rules, S.load_rules())

    def test_history_merges_same(self):
        a = H.build(history_merges=S.load_rules()['history_merges'], exclude=S.UNDECIDED_MERGES)
        with R.rules_override(self.sb_rules):
            b = H.build(history_merges=S.load_rules()['history_merges'],
                        exclude=S.UNDECIDED_MERGES)
        self.assertEqual(repr(a), repr(b))

    def _pipeline(self, rules=None):
        with tempfile.TemporaryDirectory() as d:
            quiet = []
            if rules is None:
                run = B.run_pipeline(staging_input(), d, RUN, log=quiet.append, err=quiet.append)
            else:
                with R.rules_override(rules):
                    run = B.run_pipeline(staging_input(), d, RUN, log=quiet.append,
                                         err=quiet.append)
            self.assertEqual(run.code, 0)
            lines = P.build_order_lines(0, run.result)
            mm = P.build_minmax_rows(0, run.prows or {})
            return lines, mm, sorted(run.files)

    def test_pipeline_same_result(self):
        """Order sheets, suggestions, checks and history merges: CSV vs Supabase rows."""
        csv_lines, csv_mm, csv_files = self._pipeline()
        sb_lines, sb_mm, sb_files = self._pipeline(self.sb_rules)
        self.assertTrue(csv_lines)
        self.assertEqual(json.dumps(csv_lines, sort_keys=True, default=str),
                         json.dumps(sb_lines, sort_keys=True, default=str))
        self.assertEqual(json.dumps(csv_mm, sort_keys=True, default=str),
                         json.dumps(sb_mm, sort_keys=True, default=str))
        self.assertEqual(csv_files, sb_files)


# ---------------------------------------------------------------------------
# 6. --rules-source and the planner_run stamp (scripts/nightly_publish.py)
# ---------------------------------------------------------------------------

class TestRulesSource(PublishBase):

    def tearDown(self):
        R.clear_rules_override()

    def test_resolve(self):
        both = {'SUPABASE_URL': 'u', 'SUPABASE_SERVICE_ROLE_KEY': 'k'}
        self.assertEqual(NP.resolve_rules_source('auto', both), 'supabase')
        self.assertEqual(NP.resolve_rules_source(None, both), 'supabase')
        self.assertEqual(NP.resolve_rules_source('auto', {'SUPABASE_URL': 'u'}), 'csv')
        self.assertEqual(NP.resolve_rules_source('auto', {}), 'csv')
        self.assertEqual(NP.resolve_rules_source('csv', both), 'csv')
        self.assertEqual(NP.resolve_rules_source('supabase', {}), 'supabase')
        with self.assertRaises(ValueError):
            NP.resolve_rules_source('other', {})

    def test_bad_choice_rejected_by_argparse(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                NP.main(['--rules-source', 'other'], self.env())

    def test_explicit_supabase_without_credentials_fails(self):
        code, out, _e = self.run_main(['--dry-run', '--rules-source', 'supabase'],
                                      self.env(creds=False, GITHUB_EVENT_NAME='workflow_dispatch'))
        self.assertEqual(code, 1)
        self.assertIn('no CSV fallback', out)
        self.assertEqual(self.db.requests, [])

    def test_pull_request_self_check_stays_csv(self):
        code, out, _e = self.run_main([], self.env(creds=False, GITHUB_EVENT_NAME='pull_request'))
        self.assertEqual(code, 0)
        self.assertIn('self-check', out)
        self.assertIn('rules_source=csv', out)
        self.assertEqual(self.db.requests, [])

    def test_auto_with_credentials_reads_supabase(self):
        code, out, err = self.run_main(['--dry-run'],
                                       self.env(GITHUB_EVENT_NAME='workflow_dispatch'))
        self.assertEqual(code, 0, err)
        self.assertIn('Rules source: supabase (16 tables, ', out)
        read = {r['table'] for r in self.db.requests}
        self.assertTrue({f'rules_{t}' for t in R.RULES_TABLES} <= read)
        self.assertEqual({r['method'] for r in self.db.requests}, {'GET'})
        self.assertFalse(R.rules_override_active())

    def test_csv_with_credentials_reads_no_rules_table(self):
        code, out, err = self.run_main(['--dry-run', '--rules-source', 'csv'],
                                       self.env(GITHUB_EVENT_NAME='workflow_dispatch'))
        self.assertEqual(code, 0, err)
        self.assertIn('Rules source: csv (16 tables, ', out)
        self.assertFalse(any(r['table'].startswith('rules_') for r in self.db.requests))

    def test_supabase_failure_is_loud_and_writes_nothing(self):
        for broken in ('missing', 'empty', 'http'):
            with self.subTest(broken=broken):
                self.db.requests.clear()
                self.db.missing.discard('rules_yards')
                self.db.fail.pop(('GET', 'rules_yards'), None)
                self.db.seed(self.data)
                if broken == 'missing':
                    self.db.missing.add('rules_yards')
                elif broken == 'empty':
                    self.db.tables['rules_yards'] = []
                else:
                    self.db.fail[('GET', 'rules_yards')] = 500
                code, out, err = self.run_main(['--rules-source', 'supabase'])
                self.assertEqual(code, 1)
                self.assertIn('rules not loaded from supabase', out)
                self.assertIn('no CSV fallback', out)
                self.assertIn('rules_yards', err)
                self.assertEqual(self.db.writes(), [])
                self.assertEqual(self.db.runs, {})
                self.assertFalse(R.rules_override_active())

    def test_live_run_stamps_rules_source_and_snapshot(self):
        self.db.tables['rules_audit_log'] = [{'id': 9}, {'id': 8}]
        code, out, err = self.run_main(['--run-date', RUN, '--rules-source', 'supabase'])
        self.assertEqual(code, 0, err)
        run = self.db.runs[1]
        self.assertEqual(run['status'], 'passed')
        self.assertEqual(run['rules_source'], 'supabase')
        snap = run['rules_snapshot']
        self.assertEqual(set(snap), {'counts', 'latest_audit_id', 'loaded_at'})
        self.assertEqual(snap['latest_audit_id'], 9)
        self.assertEqual(snap['counts'], {t: len(R._csv_rows(t)) for t in R.RULES_TABLES})
        datetime.datetime.fromisoformat(snap['loaded_at'])
        self.assertNotIn('notice', out)

    def test_audit_table_missing_gives_null(self):
        self.db.missing.add('rules_audit_log')
        code, _out, err = self.run_main(['--run-date', RUN])
        self.assertEqual(code, 0, err)
        self.assertIsNone(self.db.runs[1]['rules_snapshot']['latest_audit_id'])

    def test_csv_run_stamps_csv(self):
        code, _out, err = self.run_main(['--run-date', RUN, '--rules-source', 'csv'])
        self.assertEqual(code, 0, err)
        run = self.db.runs[1]
        self.assertEqual(run['rules_source'], 'csv')
        self.assertIsNone(run['rules_snapshot']['latest_audit_id'])

    def test_pre_migration_schema_retries_without_rules_columns(self):
        real_insert = NP.PublishRest.insert
        calls = []

        def insert(db, table, rows, returning=False):
            calls.append((table, sorted(rows[0]) if table == 'planner_run' else None))
            if table == 'planner_run' and 'rules_source' in rows[0]:
                raise SupabaseError('POST planner_run: HTTP 400, code PGRST204', 400, 'PGRST204')
            return real_insert(db, table, rows, returning)

        NP.PublishRest.insert = insert
        self.addCleanup(setattr, NP.PublishRest, 'insert', real_insert)
        code, out, err = self.run_main(['--run-date', RUN])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.count(NP.RULES_COLUMNS_MISSING_MSG), 1)
        self.assertIn('20261221000000', NP.RULES_COLUMNS_MISSING_MSG)
        run = self.db.runs[1]
        self.assertEqual(run['status'], 'passed')
        self.assertNotIn('rules_source', run)
        self.assertNotIn('rules_snapshot', run)
        runs = [c for c in calls if c[0] == 'planner_run']
        self.assertEqual(len(runs), 2)
        self.assertIn('rules_source', runs[0][1])
        self.assertNotIn('rules_source', runs[1][1])


class TestInsertRunRow(unittest.TestCase):

    class DB:
        def __init__(self, exc):
            self.exc, self.bodies = exc, []

        def insert(self, table, rows, returning=False):
            self.bodies.append(rows[0])
            if self.exc and len(self.bodies) == 1:
                raise self.exc
            return [dict(rows[0], id=1)]

    META = {'rules_source': 'supabase', 'rules_snapshot': {'counts': {}}}

    def test_other_errors_are_not_retried(self):
        db = self.DB(SupabaseError('POST planner_run: HTTP 409, code 23505', 409, '23505'))
        with self.assertRaises(SupabaseError):
            NP.insert_run_row(db, {'status': 'running'}, self.META, [])
        self.assertEqual(len(db.bodies), 1)

    def test_undefined_column_code_also_retried(self):
        db = self.DB(SupabaseError('POST planner_run: HTTP 400, code 42703', 400, '42703'))
        out = []
        NP.insert_run_row(db, {'status': 'running'}, self.META, out)
        self.assertEqual(len(db.bodies), 2)
        self.assertEqual(out, [NP.RULES_COLUMNS_MISSING_MSG])

    def test_no_meta_plain_insert(self):
        db = self.DB(None)
        NP.insert_run_row(db, {'status': 'running'}, None, [])
        self.assertEqual(db.bodies, [{'status': 'running'}])


# ---------------------------------------------------------------------------
# 7. Parity script (read-only, counts only)
# ---------------------------------------------------------------------------

class TestParity(FakeRestCase):

    def setUp(self):
        super().setUp()
        self.fake.seed_rules()

    def test_identical_passes(self):
        out = []
        self.assertEqual(CP.run(self.client.select, out), 0)
        self.assertEqual(len(out), len(R.RULES_TABLES) + 2)
        self.assertTrue(all('identical=yes' in l for l in out[:len(R.RULES_TABLES)]))
        self.assertIn('pipeline rules dict identical: yes (order-independent: yes)', out)
        self.assertTrue(out[-1].startswith('Rules parity PASS'))
        self.assertEqual({r['method'] for r in self.fake.requests}, {'GET'})

    def test_differences_counted_without_values(self):
        rows = self.fake.tables['rules_people']
        changed = dict(rows[0], notes=ROW_SECRET, new_col='x')
        self.fake.tables['rules_people'] = [changed] + rows[2:] + [
            synth_row('people', 'ZZ-EXTRA-1')]
        out = []
        self.assertEqual(CP.run(self.client.select, out), 1)
        line = next(l for l in out if l.startswith('people:'))
        self.assertIn('identical=no', line)
        self.assertIn('missing_ids=1 extra_ids=1', line)
        self.assertIn('diff_columns=notes', line)
        self.assertIn('extra_columns=new_col', line)
        text = '\n'.join(out)
        self.assertNotIn(ROW_SECRET, text)
        self.assertNotIn('ZZ-EXTRA-1', text)
        self.assertNotIn(rows[1]['rule_id'], text)
        self.assertTrue(out[-1].startswith('Rules parity FAIL'))

    def test_read_failure_fails(self):
        self.fake.missing.add('rules_yards')
        out = []
        self.assertEqual(CP.run(self.client.select, out), 1)
        self.assertIn('read failed', next(l for l in out if l.startswith('yards:')))
        self.assertSafe('\n'.join(out))

    def test_main_needs_settings(self):
        with contextlib.redirect_stderr(io.StringIO()) as e:
            self.assertEqual(CP.main([], {}), 2)
        self.assertNotIn(KEY, e.getvalue())


# ---------------------------------------------------------------------------
# 8. Migration file
# ---------------------------------------------------------------------------

class TestMigration(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        with open(MIGRATION, encoding='utf-8') as f:
            cls.sql = f.read()
        cls.code = '\n'.join(l for l in cls.sql.splitlines() if not l.strip().startswith('--'))

    def test_header_says_not_applied(self):
        head = self.sql.split('\n\n')[0]
        self.assertIn('NOT applied', head)
        self.assertIn("Graham's approval", head)

    def test_audit_table(self):
        c = self.code
        self.assertIn('create table public.rules_audit_log (', c)
        for col in ('id bigserial primary key', 'table_name text not null',
                    'rule_id text not null', 'action text not null',
                    'changed_by_email text not null', 'reason text', 'before_row jsonb',
                    'after_row jsonb', 'created_at timestamptz not null default now()'):
            self.assertIn(col, c)
        self.assertIn("check (action in ('insert', 'update', 'delete', 'revert'))", c)
        self.assertIn('alter table public.rules_audit_log enable row level security;', c)
        self.assertIn('on public.rules_audit_log (table_name, rule_id, created_at desc)', c)
        self.assertIn('on public.rules_audit_log (created_at desc)', c)

    def test_no_policies_and_service_role_only(self):
        c = self.code.lower()
        self.assertNotIn('create policy', c)
        self.assertNotIn('anon', c)
        self.assertNotIn('authenticated', c)
        self.assertIn('grant select, insert on table public.rules_audit_log to service_role;', c)
        self.assertNotIn('update on table public.rules_audit_log', c)
        self.assertIn('grant usage, select on sequence public.rules_audit_log_id_seq to '
                      'service_role;', c)
        self.assertNotIn('drop ', c)
        self.assertNotIn('delete ', c)

    def test_planner_run_columns(self):
        c = self.code
        self.assertIn('alter table public.planner_run', c)
        self.assertIn('add column rules_source text,', c)
        self.assertIn('add column rules_snapshot jsonb,', c)
        self.assertIn("check (rules_source is null or rules_source in ('supabase', 'csv'))", c)
        self.assertNotIn('not null', c.split('alter table public.planner_run')[1].split(';')[0])

    def test_views_recreated_with_new_columns(self):
        c = self.code
        for v in ('latest_planner_run', 'latest_good_planner_run'):
            self.assertIn(f'create or replace view public.{v} with (security_invoker = true) as', c)
            self.assertIn(f'comment on view public.{v} is', c)
        self.assertIn('grant select on table public.latest_planner_run, '
                      'public.latest_good_planner_run to service_role;', c)
        # The views must come after the column change.
        self.assertLess(c.index('add column rules_source'),
                        c.index('create or replace view public.latest_planner_run'))
        self.assertLess(c.index('create or replace view public.latest_planner_run'),
                        c.index('create or replace view public.latest_good_planner_run'))


if __name__ == '__main__':
    unittest.main()
