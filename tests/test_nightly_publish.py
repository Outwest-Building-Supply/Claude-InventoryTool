"""Tests for PR #32 (2026-12-18): the nightly planner compute and Supabase
publish layer (planner/publish.py, scripts/nightly_publish.py, migration
20261218000000_planner_publish.sql, workflow job nightly-publish).

Uses a local fake Supabase (PostgREST + Storage) on 127.0.0.1. No real
Supabase. All item codes, groups, suppliers and numbers are made up (the
staging input of tests/test_pr31_history_standalone.py).
"""
import contextlib
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import urllib.parse
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (ROOT, HERE, os.path.join(ROOT, 'scripts')):
    if p not in sys.path:
        sys.path.insert(0, p)

import nightly_publish as NP  # noqa: E402
from planner import publish as P  # noqa: E402
from planner.order_sheets import OrderLine, OrderSheets, BuyerSheet, Route, Tab  # noqa: E402
from planner.planner_minmax import PlannerRow  # noqa: E402
from test_pr31_history_standalone import NIGHT_ID, RUN, staging_input  # noqa: E402
from rules_supabase_fixture import dumps, supabase_rules_rows  # noqa: E402
from planner import rules as R  # noqa: E402

MIGRATION = os.path.join(ROOT, 'supabase', 'migrations', '20261218000000_planner_publish.sql')
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'bistrack-nightly-load.yml')
SERVICE_KEY = 'eyJFAKE-service-role-key-0000'
ROW_DATA_IN_ERROR = 'Failing row contains (TST-JT1, SECRET-ROW)'
# Made-up data that must never be printed (item codes, groups, supplier, PO numbers).
DATA_STRINGS = ('TST-', 'TSTLEAF', 'TST SUPPLIER', 'TSTPO', 'TSTSO', 'TSTT1', 'SECRET-ROW',
                'Failing row', 'Made up')
CORE = ('893', '894', '846', '847', '837', '866')


class FakeSupabase:
    """Records every request. GET reads `tables` (filters night_id=eq. and
    id=eq., limit/offset, and a server row cap `max_rows`). POST inserts,
    PATCH planner_run by id, POST /storage/v1/object/... stores bytes.
    `missing` tables answer 404 PGRST205; `fail` maps (method, table) to an
    HTTP status (the body quotes made-up row data, never to be printed)."""

    def __init__(self):
        self.requests = []
        self.tables = {}
        self.objects = {}
        self.runs = {}
        self.missing = set()
        self.fail = {}
        self.max_rows = None
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _any(self):
                length = int(self.headers.get('Content-Length') or 0)
                raw = self.rfile.read(length) if length else b''
                u = urllib.parse.urlsplit(self.path)
                headers = {k.lower(): v for k, v in self.headers.items()}
                if u.path.startswith('/storage/v1/object/'):
                    key = urllib.parse.unquote(u.path[len('/storage/v1/object/'):])
                    fake.requests.append({'method': self.command, 'table': 'storage', 'path': key,
                                          'query': u.query, 'headers': headers, 'body': raw})
                    if ('POST', 'storage') in fake.fail:
                        return self._send(fake.fail[('POST', 'storage')],
                                          {'error': 'Bad', 'message': ROW_DATA_IN_ERROR})
                    fake.objects[key] = raw
                    return self._send(200, {'Key': key})
                table = u.path.replace('/rest/v1/', '', 1)
                body = json.loads(raw) if raw else None
                fake.requests.append({'method': self.command, 'table': table, 'query': u.query,
                                      'headers': headers, 'body': body})
                if table in fake.missing:
                    return self._send(404, {'code': 'PGRST205',
                                            'message': f"Could not find the table 'public.{table}'"})
                if (self.command, table) in fake.fail:
                    return self._send(fake.fail[(self.command, table)],
                                      {'code': '22P02', 'details': ROW_DATA_IN_ERROR})
                q = urllib.parse.parse_qs(u.query)
                if self.command == 'GET':
                    rows = list(fake.tables.get(table, []))
                    for col in ('night_id', 'id'):
                        if col in q and q[col][0].startswith('eq.'):
                            v = int(q[col][0][3:])
                            rows = [r for r in rows if r.get(col) == v]
                    off = int(q.get('offset', ['0'])[0])
                    lim = int(q.get('limit', ['1000000'])[0])
                    if fake.max_rows is not None:
                        lim = min(lim, fake.max_rows)
                    return self._send(200, rows[off:off + lim])
                if self.command == 'POST':
                    if table == 'planner_run':
                        rid = len(fake.runs) + 1
                        fake.runs[rid] = dict(body[0], id=rid)
                        return self._send(201, [fake.runs[rid]])
                    fake.tables.setdefault(table, []).extend(body)
                    return self._send(201, None)
                if self.command == 'PATCH' and table == 'planner_run':
                    rid = int(q['id'][0][3:])
                    fake.runs[rid].update(body)
                    return self._send(204, None)
                self._send(405, {'code': 'PGRST000'})

            do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = _any

            def _send(self, status, obj):
                data = b'' if obj is None else dumps(obj).encode()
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

    def seed(self, data, night_status='passed'):
        sb = data['supabase']
        self.tables['latest_good_night'] = ([dict(sb['latest_good_night'][0], run_date=RUN)]
                                            if night_status == 'passed' else [])
        log = [dict(r) for r in sb['load_log']]
        for sv in CORE:
            log.append({'night_id': NIGHT_ID, 'smartview_id': int(sv), 'status': 'pass',
                        'row_count': len(sb['staging'][sv])})
        self.tables['load_log'] = log
        for sv, rows in sb['staging'].items():
            self.tables[f'bistrack_sv{sv}'] = list(rows)
        self.tables['planner_run'] = []
        # PR #35: the rules tables, as PostgREST gives them (from rules/*.csv at run time).
        for t in R.RULES_TABLES:
            self.tables[f'rules_{t}'] = supabase_rules_rows(t)

    def writes(self):
        return [r for r in self.requests if r['method'] != 'GET']


def make_line(item, kind='po', check=False, status='suggested', qty=4, cost=2.5, yard='Yard A'):
    return OrderLine(yard, item, Route('Buyer X', 'Tab', kind, 'Yard H' if kind == 'transfer' else '',
                                       rule_ids=['R1']),
                     raw_vendor='TST VENDOR', suggested=qty, unit_cost=cost,
                     check_reasons=['why'] if check else [], review=['flag one'],
                     suggestion={'status': status, 'rule_ids': ['R1', 'R2'], 'flags': ['flag two'],
                                 'reasons': ['r'], 'figures': {'on_hand': 3, 'allocated': 1,
                                                               'on_order': 2, 'transfers_in': 0,
                                                               'transfers_out': float('nan')}})


# ---------------------------------------------------------------------------
# 1. Migration
# ---------------------------------------------------------------------------

class TestMigration(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        with open(MIGRATION, encoding='utf-8') as f:
            cls.sql = f.read()
        cls.code = '\n'.join(l for l in cls.sql.splitlines() if not l.strip().startswith('--'))

    def test_header_says_not_applied(self):
        self.assertIn('NOT applied', self.sql.split('\n\n')[0])

    def test_four_tables_rls_on_each(self):
        tables = re.findall(r'create table public\.(\w+)', self.code)
        self.assertEqual(tables, ['planner_run', 'planner_minmax_rows', 'planner_order_lines',
                                  'planner_sheet_artifacts'])
        for t in tables:
            self.assertIn(f'alter table public.{t} enable row level security;', self.code)

    def test_no_policies_no_anon_no_destructive(self):
        low = self.code.lower()
        for bad in ('create policy', 'anon', 'authenticated', 'drop ', 'delete ', 'truncate',
                    'public = true'):
            self.assertNotIn(bad, low)

    def test_views_security_invoker(self):
        self.assertIn('create view public.latest_planner_run with (security_invoker = true) as\n'
                      '  select * from public.planner_run\n  order by started_at desc, id desc\n'
                      '  limit 1;', self.code)
        self.assertIn('create view public.latest_good_planner_run with (security_invoker = true) as\n'
                      "  select * from public.latest_planner_run\n  where status = 'passed';",
                      self.code)
        self.assertEqual(self.code.count('security_invoker = true'), 2)

    def test_grants_service_role_only(self):
        grants = re.findall(r'grant [^;]+;', self.code, re.S)
        norm = [' '.join(g.split()) for g in grants]
        self.assertEqual(norm, [
            'grant select, insert, update on table public.planner_run to service_role;',
            'grant select, insert on table public.planner_minmax_rows, public.planner_order_lines, '
            'public.planner_sheet_artifacts to service_role;',
            'grant select on table public.latest_planner_run, public.latest_good_planner_run '
            'to service_role;',
            'grant usage, select on sequence public.planner_run_id_seq to service_role;'])

    def test_storage_bucket_guarded_and_private(self):
        self.assertIn("if to_regclass('storage.buckets') is not null then", self.code)
        self.assertIn("insert into storage.buckets (id, name, public)\n    values ('planner-sheets', "
                      "'planner-sheets', false)\n    on conflict (id) do nothing;", self.code)

    def test_columns_and_checks(self):
        for text in (
                'id bigint generated always as identity primary key',
                'night_id bigint not null references public.load_night (id)',
                "status text not null default 'running'",
                "constraint planner_run_status_chk check (status in ('running', 'passed', 'failed'))",
                "constraint planner_run_finished_chk check ((status = 'running') = (finished_at is null))",
                "check (engine_mode in ('standalone_config', 'standalone_rules'))",
                'hold_lines integer not null default 0', 'sheet_count integer not null default 0',
                'is_synthetic_hub boolean not null default false',
                "details jsonb not null default '{}'::jsonb",
                'primary key (run_id, yard, item_code)', 'primary key (run_id, line_num)',
                "check (section in ('ready_po', 'ready_transfer', 'check', 'hold'))",
                "applied_rules text[] not null default '{}'", "flags text[] not null default '{}'",
                "explanation jsonb not null default '{}'::jsonb",
                "check (artifact_type in ('buyer_xlsx', 'summary_html', 'planner_data_json'))",
                "storage_bucket text not null default 'planner-sheets'",
                'byte_size integer not null', 'primary key (run_id, file_name)'):
            self.assertIn(text, self.code)
        for t in ('planner_minmax_rows', 'planner_order_lines', 'planner_sheet_artifacts'):
            self.assertRegex(self.code, rf'create table public\.{t} \(\n  run_id bigint not null '
                                        rf'references public\.planner_run \(id\)')

    def test_indexes(self):
        for cols, table in (('(run_id, yard, category)', 'planner_minmax_rows'),
                            ('(run_id, abc_class)', 'planner_minmax_rows'),
                            ('(run_id, yard, section)', 'planner_order_lines'),
                            ('(run_id, buyer_sheet)', 'planner_order_lines')):
            self.assertRegex(self.code, rf'create index \w+ on public\.{table} {re.escape(cols)};')

    def test_publish_columns_match_migration(self):
        for table, cols in (('planner_minmax_rows', P.MINMAX_COLUMNS),
                            ('planner_order_lines', P.ORDER_LINE_COLUMNS),
                            ('planner_sheet_artifacts', P.ARTIFACT_COLUMNS)):
            body = self.code.split(f'create table public.{table} (')[1].split('\n);')[0]
            names = [l.split()[0] for l in body.strip().splitlines()
                     if l.strip() and not l.strip().startswith(('primary', 'constraint'))]
            self.assertEqual(set(names) - {'created_at'}, set(cols), table)
            for col, required in cols.items():
                line = next(l for l in body.splitlines() if l.strip().startswith(col + ' '))
                if required:
                    self.assertIn('not null', line, col)


# ---------------------------------------------------------------------------
# 2. Payload builders and validation
# ---------------------------------------------------------------------------

class TestPayloads(unittest.TestCase):

    def test_build_minmax_rows(self):
        prows = {('Yard A', 'TST-1'): PlannerRow('Yard A', 'tst-1 ', 2, 6, True, abc='A', uc=1.5,
                                                  Lm=7.0, category='jt', hub_group='',
                                                  dwF=float('nan'), role='hub'),
                 ('Yard B', 'TST-1'): PlannerRow('Yard B', 'TST-1', None, float('nan'), False,
                                                  syn=True)}
        rows = P.build_minmax_rows(9, prows, {('Yard A', 'TST-1'): 12})
        self.assertEqual(len(rows), 2)
        a, b = rows
        self.assertEqual((a['run_id'], a['yard'], a['item_code'], a['min_qty'], a['max_qty']),
                         (9, 'Yard A', 'TST-1', 2, 6))
        self.assertEqual((a['stocked'], a['abc_class'], a['unit_cost'], a['sold_12m'],
                          a['lead_time_days'], a['category'], a['hub_group']),
                         (True, 'A', 1.5, 12, 7.0, 'jt', None))
        self.assertEqual(a['details'], {'role': 'hub'})          # NaN figures dropped
        self.assertEqual((b['max_qty'], b['is_synthetic_hub'], b['stocked']), (None, True, False))
        json.dumps(rows, allow_nan=False)

    def test_minmax_dedupe_and_conflict(self):
        r = {'yard': 'Yard A', 'code': 'TST-1', 'min': 1, 'max': 2, 'stock': True}
        self.assertEqual(len(P.build_minmax_rows(1, [r, dict(r)])), 1)
        with self.assertRaises(P.PublishError) as cm:
            P.build_minmax_rows(1, [r, dict(r, max=3)])
        self.assertNotIn('TST-1', str(cm.exception))
        with self.assertRaises(P.PublishError):
            P.build_minmax_rows(1, [{'yard': '', 'code': 'TST-1'}])

    def test_build_order_lines_sections_and_fields(self):
        lines = [('Buyer X', make_line('TST-1')),
                 ('Buyer X', make_line('TST-2', kind='transfer')),
                 ('Buyer X', make_line('TST-3', check=True)),
                 ('Buyer Y', make_line('TST-4', status='hold', qty=None))]
        rows = P.build_order_lines(5, lines)
        self.assertEqual([r['line_num'] for r in rows], [1, 2, 3, 4])
        self.assertEqual([r['section'] for r in rows], ['ready_po', 'ready_transfer', 'check', 'hold'])
        r = rows[0]
        self.assertEqual((r['run_id'], r['buyer_sheet'], r['supplier_code'], r['item_code'],
                          r['on_hand'], r['allocated'], r['on_order'], r['transfers_in'],
                          r['transfers_out'], r['suggested_qty'], r['unit_cost'], r['ext_cost']),
                         (5, 'Buyer X', 'TST VENDOR', 'TST-1', 3, 1, 2, 0, None, 4, 2.5, 10.0))
        self.assertEqual(r['applied_rules'], ['R1', 'R2'])
        self.assertEqual(r['flags'], ['flag one', 'flag two'])
        self.assertEqual(r['explanation']['status'], 'suggested')
        self.assertIsNone(rows[2]['ext_cost'])                  # check lines carry no amount
        self.assertEqual(rows[1]['explanation']['from_yard'], 'Yard H')
        json.dumps(rows, allow_nan=False)
        P.validate_publish_payload([], rows, [])

    def test_build_order_lines_from_order_sheets(self):
        bs = BuyerSheet('Buyer Z', 'Buyer Z', 'Order-Sheet_Z')
        bs.tabs = [Tab('T', 'Yard A', po={'V': [make_line('TST-1')]}, check=[make_line('TST-2', check=True)])]
        rows = P.build_order_lines(1, OrderSheets('2026-12-18', 'test', sheets=[bs]))
        self.assertEqual([(r['buyer_sheet'], r['section']) for r in rows],
                         [('Buyer Z', 'ready_po'), ('Buyer Z', 'check')])

    def test_build_sheet_artifacts(self):
        with tempfile.TemporaryDirectory() as d:
            files = {'Order-Sheet_A_2026-12-18.xlsx': b'xlsx-bytes',
                     'order_summary_2026-12-18.html': b'<html></html>',
                     'planner_data_2026-12-18.json': b'{}',
                     'planner_engine_config.json': b'{"hub_leaf": {}}', 'notes.txt': b'x'}
            for n, b in files.items():
                with open(os.path.join(d, n), 'wb') as f:
                    f.write(b)
            arts = P.build_sheet_artifacts(7, '2026-12-18', d,
                                           sheet_keys={'Order-Sheet_A_2026-12-18.xlsx': 'A'})
        by = {a['file_name']: a for a in arts}
        self.assertEqual(set(by), {'Order-Sheet_A_2026-12-18.xlsx', 'order_summary_2026-12-18.html',
                                   'planner_data_2026-12-18.json'})
        x = by['Order-Sheet_A_2026-12-18.xlsx']
        self.assertEqual((x['artifact_type'], x['buyer_sheet'], x['storage_bucket'], x['storage_path'],
                          x['byte_size'], x['sha256']),
                         ('buyer_xlsx', 'A', 'planner-sheets',
                          '2026-12-18/7/Order-Sheet_A_2026-12-18.xlsx', 10,
                          hashlib.sha256(b'xlsx-bytes').hexdigest()))
        self.assertEqual(by['order_summary_2026-12-18.html']['artifact_type'], 'summary_html')
        self.assertEqual(by['planner_data_2026-12-18.json']['artifact_type'], 'planner_data_json')
        self.assertIsNone(by['planner_data_2026-12-18.json']['buyer_sheet'])
        counts = P.validate_publish_payload([], [], arts)
        self.assertEqual(counts['sheet_count'], 1)

    def _valid(self):
        mm = P.build_minmax_rows(1, [{'yard': 'Y', 'code': 'TST-1', 'min': 1, 'max': 2, 'stock': True}])
        lines = P.build_order_lines(1, [('B', make_line('TST-1'))])
        arts = [{'run_id': 1, 'file_name': 'a.xlsx', 'artifact_type': 'buyer_xlsx', 'buyer_sheet': 'B',
                 'storage_bucket': 'planner-sheets', 'storage_path': 'd/1/a.xlsx', 'byte_size': 3,
                 'sha256': None}]
        return mm, lines, arts

    def test_validate_counts(self):
        mm, lines, arts = self._valid()
        self.assertEqual(P.validate_publish_payload(mm, lines, arts),
                         {'minmax_rows': 1, 'po_lines': 1, 'transfer_lines': 0, 'check_lines': 0,
                          'hold_lines': 0, 'sheet_count': 1})

    def assertRejected(self, mm, lines, arts, text):
        with self.assertRaises(P.PublishError) as cm:
            P.validate_publish_payload(mm, lines, arts)
        msg = str(cm.exception)
        self.assertIn(text, msg)
        for s in ('TST-1', 'TST VENDOR', 'a.xlsx', '2.5'):
            self.assertNotIn(s, msg)

    def test_validate_rejects(self):
        mm, lines, arts = self._valid()
        self.assertRejected(mm + [dict(mm[0])], lines, arts, 'duplicate primary key')
        self.assertRejected(mm, lines + [dict(lines[0])], arts, 'duplicate primary key')
        self.assertRejected(mm, lines, arts + [dict(arts[0])], 'duplicate primary key')
        self.assertRejected(mm, [dict(lines[0], section='urgent')], arts, 'section not allowed')
        self.assertRejected(mm, [dict(lines[0], line_num=0)], arts, 'line_num')
        self.assertRejected(mm, [dict(lines[0], flags='x')], arts, 'flags not a list')
        self.assertRejected(mm, lines, [dict(arts[0], artifact_type='pdf')], 'artifact_type not allowed')
        self.assertRejected(mm, lines, [dict(arts[0], byte_size=-1)], 'byte_size')
        self.assertRejected([dict(mm[0], item_code=None)], lines, arts, 'has no item_code')
        self.assertRejected([dict(mm[0], extra=1)], lines, arts, 'unknown column')
        self.assertRejected([dict(mm[0], run_id=-1)], lines, arts, 'run_id')
        self.assertRejected([dict(mm[0], run_id=2)], lines, arts, 'different run_id')
        self.assertRejected([dict(mm[0], details=[])], lines, arts, 'details not an object')


# ---------------------------------------------------------------------------
# Runner base
# ---------------------------------------------------------------------------

class PublishBase(unittest.TestCase):

    # The made-up staging night builds a hub sheet whose section is blocked by
    # the rules themselves (GJ hub min/max reference lines for CertainTeed
    # items vs HB0048 / HB0049, no stock rows for some). These tests are about
    # reads, writes and counts, so the blocking-check gate (Max 2026-12-21) is
    # stubbed to "nothing blocked"; TestBlockedGate runs it for real.
    gate_open = True

    def setUp(self):
        if self.gate_open:
            patcher = mock.patch.object(P, 'blocked_sections', return_value=(0, 0))
            patcher.start()
            self.addCleanup(patcher.stop)
        self.db = FakeSupabase()
        self.addCleanup(self.db.close)
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name
        self.summary = os.path.join(self.dir, 'summary.md')
        self.data = staging_input()
        self.db.seed(self.data)
        self.staging_path = os.path.join(self.dir, 'in.json')
        with open(self.staging_path, 'w') as f:
            json.dump(self.data, f)
        self.cfg = {'hub_leaf': {'Insulation': ['TSTLEAF-INS']}}

    def env(self, creds=True, **extra):
        e = {'RUNNER_TEMP': self.dir, 'GITHUB_STEP_SUMMARY': self.summary,
             'GITHUB_EVENT_NAME': 'schedule', 'GITHUB_RUN_ID': '777'}
        if creds:
            e.update(SUPABASE_URL=self.db.url, SUPABASE_SERVICE_ROLE_KEY=SERVICE_KEY)
        e.update(extra)
        return e

    def run_main(self, argv=(), env=None):
        env = self.env() if env is None else env
        if os.path.exists(self.summary):
            os.remove(self.summary)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = NP.main(list(argv), env)
        text = out.getvalue() + err.getvalue()
        if os.path.exists(self.summary):
            with open(self.summary, encoding='utf-8') as f:
                text += f.read()
        self.assertMNDAClean(text)
        for run in self.db.runs.values():
            self.assertMNDAClean(json.dumps(run))
        return code, out.getvalue(), err.getvalue()

    def assertMNDAClean(self, text):
        secrets = [SERVICE_KEY, self.db.url, '127.0.0.1', json.dumps(self.cfg)]
        for s in list(DATA_STRINGS) + secrets + ['.xlsx', '.html', 'planner_data_', '$']:
            self.assertNotIn(s, text)
        names = {r.get('buyer_sheet') for r in self.db.tables.get('planner_order_lines', [])}
        for n in names - {None}:
            self.assertNotIn(n, text)
        self.assertNotRegex(text, r'po_dollars|\d+\.\d\d\b')


# ---------------------------------------------------------------------------
# 3. latest_good_night gating, 4. planner_run missing
# ---------------------------------------------------------------------------

class TestGating(PublishBase):

    def test_refuses_when_latest_good_night_empty(self):
        self.db.seed(self.data, night_status='failed')
        code, out, _err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn(NP.REFUSAL_MSG, out)
        self.assertEqual(self.db.writes(), [])
        self.assertFalse(any(r['table'].startswith('bistrack_sv') for r in self.db.requests))

    def test_dry_run_with_supabase_also_refuses(self):
        self.db.seed(self.data, night_status='failed')
        code, out, _err = self.run_main(['--dry-run'], self.env(GITHUB_EVENT_NAME='workflow_dispatch'))
        self.assertEqual(code, 1)
        self.assertIn('refused', out)
        self.assertEqual(self.db.writes(), [])

    def test_staging_json_with_empty_night_refuses(self):
        self.data['supabase']['latest_good_night'] = []
        with open(self.staging_path, 'w') as f:
            json.dump(self.data, f)
        code, out, err = self.run_main(['--dry-run', '--staging-json', self.staging_path],
                                       self.env(creds=False))
        self.assertEqual(code, 1)
        self.assertIn('Dry run FAIL', out)
        self.assertIn('PipelineNotBuilt', out)

    def test_planner_run_missing_manual_exits_zero(self):
        self.db.missing.add('planner_run')
        code, out, _err = self.run_main(env=self.env(GITHUB_EVENT_NAME='workflow_dispatch'))
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), NP.TABLE_MISSING_MSG)
        self.assertEqual(out.strip(), 'planner_run table missing, skipping publish')
        self.assertEqual(self.db.writes(), [])

    def test_planner_run_missing_schedule_exits_nonzero(self):
        self.db.missing.add('planner_run')
        code, out, _err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn('planner_run table missing, skipping publish', out)
        self.assertEqual(self.db.writes(), [])

    def test_missing_credentials_live_fails(self):
        code, out, _err = self.run_main(env=self.env(creds=False))
        self.assertEqual(code, 1)
        self.assertIn('Supabase settings missing', out)
        self.assertEqual(self.db.requests, [])

    def test_staging_json_needs_dry_run(self):
        code, out, _err = self.run_main(['--staging-json', self.staging_path])
        self.assertEqual(code, 2)
        self.assertEqual(self.db.requests, [])

    def test_refuses_paths_inside_repo(self):
        code, _o, err = self.run_main(['--dry-run', '--out-dir', os.path.join(ROOT, 'tmp-out')],
                                      self.env(creds=False))
        self.assertEqual(code, 2)
        self.assertIn('inside the repository', err)
        self.assertFalse(os.path.exists(os.path.join(ROOT, 'tmp-out')))


# ---------------------------------------------------------------------------
# 5. Dry run
# ---------------------------------------------------------------------------

def counts_from(out):
    m = re.search(r'minmax_rows=(\d+) po_lines=(\d+) transfer_lines=(\d+) check_lines=(\d+) '
                  r'hold_lines=(\d+) sheet_count=(\d+)', out)
    return tuple(int(x) for x in m.groups())


class TestDryRun(PublishBase):

    def test_offline_staging_json_writes_files_and_nothing_else(self):
        out_dir = os.path.join(self.dir, 'out')
        code, out, err = self.run_main(['--dry-run', '--staging-json', self.staging_path,
                                        '--out-dir', out_dir], self.env(creds=False))
        self.assertEqual(code, 0, err)
        self.assertIn(f'Dry run PASS: night={NIGHT_ID} engine_mode=standalone_rules;', out)
        self.assertIn('nothing written to Supabase', out)
        self.assertEqual(self.db.requests, [])
        names = os.listdir(out_dir)
        self.assertTrue(any(n.endswith('.xlsx') for n in names))
        self.assertIn(f'order_summary_{RUN}.html', names)
        self.assertIn(f'planner_data_{RUN}.json', names)
        mm, po, xf, ck, hold, sheets = counts_from(out)
        self.assertGreater(mm, 0)
        self.assertEqual(sheets, sum(n.endswith('.xlsx') for n in names))
        self.assertIn(f'artifacts={sheets + 2}', out)

    def test_dry_run_with_supabase_reads_only(self):
        self.db.max_rows = 2      # a server row cap smaller than the client page: paging still complete
        code, out, err = self.run_main(['--dry-run'], self.env(GITHUB_EVENT_NAME='workflow_dispatch'))
        self.assertEqual(code, 0, err)
        self.assertIn(f'Dry run PASS: night={NIGHT_ID}', out)
        self.assertEqual(self.db.writes(), [])
        self.assertEqual({r['method'] for r in self.db.requests}, {'GET'})
        self.assertFalse(any(r['table'] == 'planner_run' for r in self.db.requests))
        # Same numbers as the offline build of the same rows.
        code2, out2, _e = self.run_main(['--dry-run', '--staging-json', self.staging_path],
                                        self.env(creds=False))
        self.assertEqual(code2, 0)
        self.assertEqual(counts_from(out), counts_from(out2))
        # Temporary folder removed.
        self.assertEqual([n for n in os.listdir(self.dir) if n.startswith('planner-publish-')], [])

    def test_optional_views_read_only_when_load_log_passed(self):
        self.db.tables['load_log'] = [r for r in self.db.tables['load_log']
                                      if r['smartview_id'] not in (782, 785, 786)]
        code, _out, err = self.run_main(['--dry-run'], self.env(GITHUB_EVENT_NAME='workflow_dispatch'))
        self.assertEqual(code, 0, err)
        read = {r['table'] for r in self.db.requests}
        self.assertTrue({f'bistrack_sv{sv}' for sv in CORE + ('907',)} <= read)
        self.assertFalse(read & {'bistrack_sv782', 'bistrack_sv785', 'bistrack_sv786', 'bistrack_sv908'})

    def test_optional_table_missing_is_skipped(self):
        self.db.tables['load_log'].append({'night_id': NIGHT_ID, 'smartview_id': 908,
                                           'status': 'pass', 'row_count': 1})
        self.db.missing.add('bistrack_sv908')
        code, out, err = self.run_main(['--dry-run'], self.env(GITHUB_EVENT_NAME='workflow_dispatch'))
        self.assertEqual(code, 0, err)
        self.assertIn('Dry run PASS', out)

    def test_pull_request_forces_dry_run(self):
        code, out, err = self.run_main([], self.env(GITHUB_EVENT_NAME='pull_request'))
        self.assertEqual(code, 0, err)
        self.assertIn('Dry run PASS', out)
        self.assertEqual(self.db.writes(), [])

    def test_pull_request_no_creds_self_check(self):
        code, out, err = self.run_main(['--dry-run'], self.env(creds=False,
                                                               GITHUB_EVENT_NAME='pull_request'))
        self.assertEqual(code, 0, err)
        self.assertIn('offline self-check of the payload builders PASS', out)
        self.assertIn('nothing written to Supabase', out)
        self.assertEqual(self.db.requests, [])
        code, out, _e = self.run_main([], self.env(creds=False, GITHUB_EVENT_NAME='pull_request'))
        self.assertEqual(code, 0)
        self.assertIn('self-check', out)


# ---------------------------------------------------------------------------
# 6. Live publish, 7. failure handling
# ---------------------------------------------------------------------------

class TestLivePublish(PublishBase):

    def test_happy_path_order_and_counts(self):
        # --run-date pinned: a live run otherwise uses today's date (UTC).
        code, out, err = self.run_main(['--run-date', RUN])
        self.assertEqual(code, 0, err)
        self.assertEqual(err, '')
        writes = self.db.writes()
        seq = [w['table'] for w in writes]
        # Compress repeats: running -> minmax -> lines -> storage -> artifacts -> passed.
        order = [t for i, t in enumerate(seq) if i == 0 or seq[i - 1] != t]
        self.assertEqual(order, ['planner_run', 'planner_minmax_rows', 'planner_order_lines',
                                 'storage', 'planner_sheet_artifacts', 'planner_run'])
        self.assertEqual(writes[0]['method'], 'POST')
        self.assertEqual(writes[0]['body'][0]['status'], 'running')
        self.assertEqual(writes[-1]['method'], 'PATCH')
        self.assertEqual(writes[-1]['query'], 'id=eq.1')
        run = self.db.runs[1]
        self.assertEqual((run['status'], run['night_id'], run['run_date'], run['engine_mode'],
                          run['github_run_id']), ('passed', NIGHT_ID, RUN, 'standalone_rules', '777'))
        self.assertTrue(run['finished_at'])
        mm = self.db.tables['planner_minmax_rows']
        lines = self.db.tables['planner_order_lines']
        arts = self.db.tables['planner_sheet_artifacts']
        self.assertEqual(run['minmax_rows'], len(mm))
        self.assertGreater(len(mm), 0)
        for col, sec in (('po_lines', 'ready_po'), ('transfer_lines', 'ready_transfer'),
                         ('check_lines', 'check'), ('hold_lines', 'hold')):
            self.assertEqual(run[col], sum(1 for r in lines if r['section'] == sec), col)
        self.assertEqual(run['sheet_count'], sum(1 for a in arts if a['artifact_type'] == 'buyer_xlsx'))
        self.assertEqual([r['line_num'] for r in lines], list(range(1, len(lines) + 1)))
        self.assertTrue(all(r['run_id'] == 1 for r in mm + lines + arts))
        # Every file uploaded once, to the private bucket, at <run_date>/<run_id>/<file>.
        uploads = [w for w in writes if w['table'] == 'storage']
        self.assertEqual(len(uploads), len(arts))
        for a in arts:
            key = f"planner-sheets/{RUN}/1/{a['file_name']}"
            self.assertEqual(a['storage_path'], f"{RUN}/1/{a['file_name']}")
            body = self.db.objects[key]
            self.assertEqual(len(body), a['byte_size'])
            self.assertEqual(hashlib.sha256(body).hexdigest(), a['sha256'])
        for u in uploads:
            self.assertEqual(u['headers']['x-upsert'], 'true')
            self.assertEqual(u['headers']['authorization'], 'Bearer ' + SERVICE_KEY)
        self.assertEqual({a['artifact_type'] for a in arts},
                         {'buyer_xlsx', 'summary_html', 'planner_data_json'})
        self.assertNotIn('planner_engine_config.json', {a['file_name'] for a in arts})
        # Never DELETE; output: the rules source line (PR #35), then one counts-only line.
        self.assertNotIn('DELETE', {r['method'] for r in self.db.requests})
        first, last = out.strip().split('\n')
        self.assertTrue(first.startswith('Rules source: supabase (16 tables, '), first)
        self.assertEqual(run['rules_source'], 'supabase')
        self.assertEqual(set(run['rules_snapshot']['counts']), set(R.RULES_TABLES))
        self.assertRegex(last, r'^Planner run 1 status=passed PASS; night=31 '
                                      r'engine_mode=standalone_rules; minmax_rows=\d+ po_lines=\d+ '
                                      r'transfer_lines=\d+ check_lines=\d+ hold_lines=0 '
                                      r'sheet_count=\d+ artifacts=\d+$')
        with open(self.summary, encoding='utf-8') as f:
            self.assertEqual(f.read(), out)

    def test_failure_mid_publish_marks_run_failed(self):
        self.db.fail[('POST', 'planner_order_lines')] = 500
        code, out, err = self.run_main()
        self.assertEqual(code, 1)
        run = self.db.runs[1]
        self.assertEqual(run['status'], 'failed')
        self.assertTrue(run['finished_at'])
        self.assertEqual(run['note'], 'failed at planner_order_lines: SupabaseError HTTP 500')
        self.assertIn('status=failed FAIL', out)
        self.assertFalse(any(w['table'] in ('storage', 'planner_sheet_artifacts')
                             for w in self.db.writes()))
        self.assertNotIn('minmax_rows', run)                    # counts set only on a pass

    def test_storage_failure_marks_run_failed(self):
        self.db.fail[('POST', 'storage')] = 403
        code, out, _err = self.run_main()
        self.assertEqual(code, 1)
        self.assertEqual(self.db.runs[1]['note'], 'failed at storage_upload: SupabaseError HTTP 403')
        self.assertNotIn('planner_sheet_artifacts', {w['table'] for w in self.db.writes()})

    def test_finish_failure_reported(self):
        self.db.fail[('PATCH', 'planner_run')] = 500
        code, out, _err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn('status=running (could not mark it failed)', out)

    def test_run_insert_failure_nothing_else_written(self):
        self.db.fail[('POST', 'planner_run')] = 500
        code, out, _err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn('could not start the planner run', out)
        self.assertEqual([w['table'] for w in self.db.writes()], ['planner_run'])


class TestBlockedGate(PublishBase):
    """Max 2026-12-21: a night whose buyer sheets have a blocked section is
    never published as passed."""

    gate_open = False

    def test_fixture_night_is_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            run = NP.build(staging_input(), d, RUN, None)
        n, sheets = P.blocked_sections(run.result)
        self.assertGreater(n, 0)
        self.assertGreater(sheets, 0)

    def test_live_blocked_run_marked_failed_not_passed(self):
        code, out, err = self.run_main(['--run-date', RUN])
        self.assertEqual(code, 1)
        run = self.db.runs[1]
        self.assertEqual(run['status'], 'failed')
        self.assertTrue(run['finished_at'])
        self.assertRegex(run['note'], r'^blocked: \d+ section\(s\) on \d+ sheet\(s\) failed a '
                                      r'blocking check; rows and files written for review, not '
                                      r'marked passed$')
        # Rows and files are written for review; the run is never set to passed.
        self.assertNotIn('passed', [w['body'].get('status') for w in self.db.writes()
                                    if w['table'] == 'planner_run' and w['method'] == 'PATCH'])
        self.assertTrue(self.db.tables.get('planner_order_lines'))
        self.assertIn('status=failed FAIL', out)
        self.assertNotIn('PASS', out)

    def test_dry_run_blocked_fails(self):
        code, out, _err = self.run_main(['--dry-run', '--staging-json', self.staging_path,
                                         '--run-date', RUN], env=self.env(creds=False))
        self.assertEqual(code, 1)
        self.assertIn('Dry run FAIL', out)
        self.assertIn('blocking check', out)
        self.assertEqual(self.db.writes(), [])

    def test_blocked_sections_counts(self):
        a = BuyerSheet('A', 'A', 'a', sections=[{'section': 'vendor_order', 'blocked': True},
                                               {'section': 'transfer', 'blocked': False}])
        b = BuyerSheet('B', 'B', 'b', sections=[{'section': 'hub', 'blocked': True}])
        c = BuyerSheet('C', 'C', 'c', sections=[{'section': 'transfer', 'blocked': False}])
        self.assertEqual(P.blocked_sections(OrderSheets('2026-01-01', 'x', sheets=[a, b, c])), (2, 2))
        self.assertEqual(P.blocked_sections(OrderSheets('2026-01-01', 'x', sheets=[c])), (0, 0))


# ---------------------------------------------------------------------------
# 9. Engine config
# ---------------------------------------------------------------------------

class TestEngineConfig(PublishBase):

    def test_resolve(self):
        self.assertEqual(P.resolve_engine_config(None, {}), (None, 'standalone_rules'))
        self.assertEqual(P.resolve_engine_config(None, {P.ENGINE_CONFIG_ENV: '  '}),
                         (None, 'standalone_rules'))
        cfg, mode = P.resolve_engine_config(None, {P.ENGINE_CONFIG_ENV: json.dumps(self.cfg)})
        self.assertEqual((cfg, mode), (self.cfg, 'standalone_config'))
        path = os.path.join(self.dir, 'cfg.json')
        with open(path, 'w') as f:
            json.dump({'hub': 'Yard F'}, f)
        cfg, mode = P.resolve_engine_config(path, {P.ENGINE_CONFIG_ENV: json.dumps(self.cfg)})
        self.assertEqual((cfg, mode), ({'hub': 'Yard F'}, 'standalone_config'))   # file wins
        for bad in ('{not json TSTLEAF', '{"TSTLEAF-KEY": 1}', '[1]', '{"hub_leaf": []}'):
            with self.assertRaises(P.PublishError) as cm:
                P.resolve_engine_config(None, {P.ENGINE_CONFIG_ENV: bad})
            self.assertNotIn('TSTLEAF', str(cm.exception))
            self.assertNotIn('hub_leaf', str(cm.exception))

    def test_env_config_used_and_never_logged(self):
        code, out, err = self.run_main(env=self.env(PLANNER_ENGINE_CONFIG_JSON=json.dumps(self.cfg)))
        self.assertEqual(code, 0, err)
        self.assertIn('engine_mode=standalone_config', out)
        self.assertEqual(self.db.runs[1]['engine_mode'], 'standalone_config')
        self.assertTrue(any(r['is_synthetic_hub'] for r in self.db.tables['planner_minmax_rows']))
        self.assertNotIn('planner_engine_config', json.dumps(self.db.tables['planner_sheet_artifacts']))
        # No temp copy of the config is left behind.
        for dirpath, _d, files in os.walk(self.dir):
            for n in files:
                with open(os.path.join(dirpath, n), 'rb') as f:
                    self.assertNotIn(b'"hub_leaf"', f.read(), n)

    def test_fallback_standalone_rules(self):
        code, out, err = self.run_main()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.db.runs[1]['engine_mode'], 'standalone_rules')
        self.assertFalse(any(r['is_synthetic_hub'] for r in self.db.tables['planner_minmax_rows']))

    def test_bad_env_config_fails_before_any_request(self):
        code, out, err = self.run_main(env=self.env(PLANNER_ENGINE_CONFIG_JSON='{"TSTLEAF-X": 1}'))
        self.assertEqual(code, 1)
        self.assertIn('engine config not usable', out)
        self.assertEqual(self.db.requests, [])

    def test_dry_run_offline_with_engine_config_file(self):
        path = os.path.join(self.dir, 'cfg.json')
        with open(path, 'w') as f:
            json.dump(self.cfg, f)
        code, out, err = self.run_main(['--dry-run', '--staging-json', self.staging_path,
                                        '--engine-config', path], self.env(creds=False))
        self.assertEqual(code, 0, err)
        self.assertIn('engine_mode=standalone_config', out)


# ---------------------------------------------------------------------------
# 10. Workflow
# ---------------------------------------------------------------------------

class TestWorkflow(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        with open(WORKFLOW, encoding='utf-8') as f:
            cls.wf = f.read()
        cls.publish = cls.wf.split('\n  nightly-publish:\n')[1]
        cls.load = cls.wf.split('\n  nightly-load:\n')[1].split('\n  nightly-publish:\n')[0]

    def test_cron_untouched(self):
        self.assertIn("    - cron: '11 8 * * *'", self.wf)
        self.assertEqual(self.wf.count('cron:'), 1)

    def test_publish_only_input(self):
        self.assertIn("      publish_only:\n        description: 'Skip BisTrack pull and publish from "
                      "latest_good_night only'\n        type: boolean\n        default: false\n", self.wf)

    def test_pr_paths(self):
        paths = self.wf.split('  pull_request:\n    paths:\n')[1].split('\n\n')[0]
        for p in ("'scripts/nightly_publish.py'", "'planner/publish.py'", "'scripts/nightly_load.py'"):
            self.assertIn(p, paths)

    def test_nightly_load_gated(self):
        self.assertIn("    if: github.event_name != 'workflow_dispatch' || inputs.publish_only != true\n",
                      self.load)

    def test_nightly_publish_job(self):
        for text in ('    needs: nightly-load\n', '    runs-on: ubuntu-latest\n',
                     '    timeout-minutes: 30\n', 'always() && (',
                     "github.event_name == 'pull_request' ||",
                     "(github.event_name == 'schedule' && needs.nightly-load.result == 'success')",
                     "(github.event_name == 'workflow_dispatch' && inputs.publish_only == true)",
                     "inputs.dry_run != true && inputs.simulate_failure != true",
                     'python3 scripts/nightly_publish.py $args'):
            self.assertIn(text, self.publish)

    def test_pull_request_gets_no_secrets(self):
        secret_lines = [l for l in self.wf.splitlines() if 'secrets.' in l]
        for l in secret_lines:
            if 'SUPABASE' in l or 'PLANNER_ENGINE_CONFIG_JSON' in l:
                self.assertIn("github.event_name != 'pull_request'", l)
        for name in ('SUPABASE_URL', 'SUPABASE_SERVICE_ROLE_KEY', 'PLANNER_ENGINE_CONFIG_JSON'):
            self.assertTrue(any(l.strip().startswith(name + ':') for l in self.publish.splitlines()), name)
        # PR #35: pull requests stay on the offline csv rules source.
        self.assertIn('if [ "$EVENT_NAME" = "pull_request" ]; then\n'
                      '            args="--dry-run --rules-source csv"', self.publish)
        self.assertNotIn('BISTRACK', self.publish)
        self.assertNotIn('upload-artifact', self.wf)
        self.assertIn('contents: read', self.wf)


if __name__ == '__main__':
    unittest.main()
