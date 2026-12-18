"""Tests for scripts/nightly_load.py and the Session 4 migration (Session 4).

Uses the local fake BisTrack server from tests/test_bistrack_client.py and a
local fake PostgREST server, both on 127.0.0.1. No real BisTrack, no real
Supabase, made-up values only.
"""
import contextlib
import io
import json
import os
import re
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

import nightly_load  # noqa: E402
from test_bistrack_client import (  # noqa: E402
    CLIENT_SECRET, COLUMNS, PASSWORD, TOKEN, USERNAME, BisTrackTestBase, sv_payload)

MIGRATION = os.path.join(ROOT, 'supabase', 'migrations', '20261212000000_nightly_load.sql')
SERVICE_KEY = 'eyJFAKE-service-role-key-0000'
SB_SECRET_KEY = 'sb_secret_FAKE-0000'
# Made-up "row data" the fake PostgREST quotes in an error body; must never be printed.
ROW_DATA_IN_ERROR = 'Failing row contains (ITEM0042, SECRET-ROW)'
TOTALS = {893: 70, 894: 1203, 846: 12, 847: 9, 837: 28, 866: 501, 907: 1250, 908: 37, 782: 14, 785: 19, 786: 11}
ALL_VIEWS = nightly_load.SMARTVIEWS + nightly_load.OPTIONAL_SMARTVIEWS


class FakePostgREST:
    """Records every request. Stores rows per table. `fail` maps table -> status
    to return for POSTs to it; `missing` makes every request a PGRST205 404."""

    def __init__(self):
        self.requests = []
        self.tables = {}
        self.nights = {}
        self.fail = {}
        self.fail_patch = False
        self.missing = False
        # Per-table PGRST205 (a migration not applied yet), and load_log rows the
        # old check constraint refuses (smartview_id not in the Session 4 list).
        self.missing_tables = set()
        self.log_reject_svs = set()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _any(self):
                length = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                u = urllib.parse.urlsplit(self.path)
                table = u.path.replace('/rest/v1/', '', 1)
                fake.requests.append({'method': self.command, 'table': table, 'query': u.query,
                                      'headers': {k.lower(): v for k, v in self.headers.items()}, 'body': body})
                if fake.missing or table in fake.missing_tables:
                    return self._send(404, {'code': 'PGRST205', 'message':
                                            f"Could not find the table 'public.{table}'"})
                if (self.command == 'POST' and table == 'load_log'
                        and any(r.get('smartview_id') in fake.log_reject_svs for r in body)):
                    return self._send(400, {'code': '23514', 'message': 'check constraint',
                                            'details': ROW_DATA_IN_ERROR})
                if self.command == 'POST':
                    if table in fake.fail:
                        return self._send(fake.fail[table], {'code': '22P02', 'message': 'bad',
                                                             'details': ROW_DATA_IN_ERROR})
                    if table == 'load_night':
                        nid = len(fake.nights) + 1
                        fake.nights[nid] = dict(body[0], id=nid)
                        return self._send(201, [fake.nights[nid]])
                    fake.tables.setdefault(table, []).extend(body)
                    return self._send(201, None)
                if self.command == 'PATCH' and table == 'load_night':
                    if fake.fail_patch:
                        return self._send(500, {'code': 'XX000', 'details': ROW_DATA_IN_ERROR})
                    nid = int(u.query.split('id=eq.')[1])
                    fake.nights[nid].update(body)
                    return self._send(204, None)
                self._send(405, {'code': 'PGRST000'})

            do_POST = do_GET = do_PATCH = do_PUT = do_DELETE = _any

            def _send(self, status, obj):
                data = b'' if obj is None else json.dumps(obj).encode()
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

    def logs(self):
        return {r['smartview_id']: r for r in self.tables.get('load_log', [])}


class NightlyLoadBase(BisTrackTestBase):
    def setUp(self):
        super().setUp()
        self.db = FakePostgREST()
        self.addCleanup(self.db.close)
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name
        self.summary = os.path.join(self.dir, 'summary.md')
        self.special = {}  # smartview id -> function(page, size) -> (status, bytes, hdrs)

        def sv(page, size, n):
            sv_id = self.fake.requests[-1][2]['SmartViewID']
            if sv_id in self.special:
                return self.special[sv_id](page, size)
            return 200, json.dumps(sv_payload(TOTALS[sv_id], page, size)).encode(), {}
        self.fake.smartview = sv

    def env(self, **extra):
        e = {'BISTRACK_API_BASE_URL': self.fake.base, 'BISTRACK_API_USERNAME': USERNAME,
             'BISTRACK_API_PASSWORD': PASSWORD, 'BISTRACK_CLIENT_SECRET': CLIENT_SECRET,
             'SUPABASE_URL': self.db.url, 'SUPABASE_SERVICE_ROLE_KEY': SERVICE_KEY,
             'RUNNER_TEMP': self.dir, 'GITHUB_STEP_SUMMARY': self.summary,
             'GITHUB_EVENT_NAME': 'schedule', 'GITHUB_RUN_ID': '424242'}
        e.update(extra)
        return e

    def run_main(self, argv=(), env=None):
        env = self.env() if env is None else env
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = nightly_load.main(list(argv), env)
        md = ''
        if os.path.exists(self.summary):
            with open(self.summary, encoding='utf-8') as f:
                md = f.read()
        text = out.getvalue() + err.getvalue() + md
        # No secrets, URLs or row data in anything printed.
        for s in (TOKEN, CLIENT_SECRET, PASSWORD, USERNAME, SERVICE_KEY, SB_SECRET_KEY,
                  self.fake.base, self.db.url, '127.0.0.1', 'W1', 'LSF25', 'ITEM0',
                  'SECRET-ROW', 'Failing row'):
            self.assertNotIn(s, text)
        # No log line or error text stored in Supabase carries row data either.
        for r in self.db.tables.get('load_log', []):
            for s in ('W1', 'LSF25', 'ITEM0', 'SECRET-ROW', TOKEN, SERVICE_KEY):
                self.assertNotIn(s, json.dumps(r))
        return code, out.getvalue(), err.getvalue(), md

    def night(self):
        self.assertEqual(len(self.db.nights), 1)
        return self.db.nights[1]


class TestPassingNight(NightlyLoadBase):
    def test_passing_night(self):
        code, out, err, md = self.run_main()
        self.assertEqual(code, 0, err)
        self.assertEqual(err, '')
        lines = out.strip().split('\n')
        self.assertEqual(len(lines), 12)  # six views, five optional views, the night
        self.assertEqual(lines[1], 'SmartView 894 rows=1203 pages=3 complete=PASS load=PASS')
        self.assertTrue(lines[-1].startswith('Night 1 status=passed; 6 of 6 views passed'))
        self.assertIn('optional (not counted): 907 passed, 908 passed, 782 passed, 785 passed, 786 passed', lines[-1])
        self.assertEqual(md, out)
        n = self.night()
        self.assertEqual(n['status'], 'passed')
        self.assertEqual(n['github_run_id'], '424242')
        self.assertTrue(n['finished_at'])
        logs = self.db.logs()
        self.assertEqual(set(logs), set(ALL_VIEWS))
        for sv, total in TOTALS.items():
            log = logs[sv]
            self.assertEqual((log['status'], log['row_count'], log['complete'], log['error']),
                             ('pass', total, True, None))
            self.assertEqual(log['night_id'], 1)
            self.assertEqual(log['column_names'], COLUMNS)
            rows = self.db.tables[f'bistrack_sv{sv}']
            self.assertEqual(len(rows), total, f'row count for {sv} must match BisTrack')
            self.assertEqual([r['row_num'] for r in rows], list(range(1, total + 1)))
            self.assertEqual(set(rows[0]['data']), set(COLUMNS))
            self.assertTrue(all(r['night_id'] == 1 for r in rows))
        # 894 (1203 rows) went in three batches of at most 500.
        posts = [r for r in self.db.requests if r['table'] == 'bistrack_sv894']
        self.assertEqual([len(r['body']) for r in posts], [500, 500, 203])
        # Only POST and PATCH, and only PATCH on load_night by id.
        self.assertEqual({r['method'] for r in self.db.requests}, {'POST', 'PATCH'})
        patches = [r for r in self.db.requests if r['method'] == 'PATCH']
        self.assertEqual([(r['table'], r['query']) for r in patches], [('load_night', 'id=eq.1')])
        # JWT-style key goes in apikey and Authorization.
        h = self.db.requests[0]['headers']
        self.assertEqual(h.get('apikey'), SERVICE_KEY)
        self.assertEqual(h.get('authorization'), 'Bearer ' + SERVICE_KEY)
        # Exports stayed in RUNNER_TEMP.
        self.assertTrue(os.path.exists(os.path.join(self.dir, 'sv893.csv')))

    def test_new_style_secret_key_sent_as_apikey_only(self):
        code, _, err, _ = self.run_main(env=self.env(SUPABASE_SERVICE_ROLE_KEY=SB_SECRET_KEY))
        self.assertEqual(code, 0, err)
        h = self.db.requests[0]['headers']
        self.assertEqual(h.get('apikey'), SB_SECRET_KEY)
        self.assertNotIn('authorization', h)


class TestFailedNights(NightlyLoadBase):
    def assert_failed(self, out, failed_sv):
        n = self.night()
        self.assertEqual(n['status'], 'failed')
        self.assertTrue(n['finished_at'])
        self.assertIn(f'failed: {failed_sv}', n['note'])
        logs = self.db.logs()
        self.assertEqual(set(logs), set(ALL_VIEWS))
        self.assertEqual(logs[failed_sv]['status'], 'fail')
        self.assertTrue(logs[failed_sv]['error'])
        self.assertIn(f'SmartView {failed_sv} ', out)
        self.assertIn('Night 1 status=failed', out)
        return logs[failed_sv]

    def test_short_pull_marks_night_failed(self):
        def short(page, size):
            payload = sv_payload(1203, page, size)
            if page == 2:
                payload['Rows'] = payload['Rows'][:10]
            return 200, json.dumps(payload).encode(), {}
        self.special[894] = short
        code, out, err, _ = self.run_main()
        self.assertEqual(code, 1)
        log = self.assert_failed(out, 894)
        self.assertIn('IncompletePullError', log['error'])
        self.assertNotIn('bistrack_sv894', self.db.tables)
        self.assertIn('SmartView 894 rows=0 pages=0 complete=FAIL load=FAIL', out)
        # The other views still loaded and passed.
        self.assertEqual(self.db.logs()[893]['status'], 'pass')

    def test_bistrack_null_marks_night_failed(self):
        self.special[846] = lambda page, size: (200, b'null', {})
        code, out, err, _ = self.run_main()
        self.assertEqual(code, 1)
        log = self.assert_failed(out, 846)
        self.assertIn('got JSON null', log['error'])
        self.assertIn('got JSON null', err)

    def test_zero_rows_marks_night_failed(self):
        self.special[837] = lambda page, size: (200, json.dumps(sv_payload(0, page, size)).encode(), {})
        code, out, _, _ = self.run_main()
        self.assertEqual(code, 1)
        log = self.assert_failed(out, 837)
        self.assertIn('0 rows', log['error'])

    def test_insert_error_marks_night_failed(self):
        self.db.fail['bistrack_sv837'] = 400
        code, out, err, _ = self.run_main()
        self.assertEqual(code, 1)
        log = self.assert_failed(out, 837)
        self.assertIn('HTTP 400, code 22P02', log['error'])
        self.assertEqual(log['row_count'], 28)  # pulled fine; the insert failed
        self.assertIn('SmartView 837 rows=28 pages=1 complete=PASS load=FAIL', out)

    def test_load_log_insert_error_marks_night_failed(self):
        self.db.fail['load_log'] = 409
        code, out, _, _ = self.run_main()
        self.assertEqual(code, 1)
        self.assertEqual(self.night()['status'], 'failed')

    def test_simulate_failure_marks_night_failed(self):
        code, out, err, _ = self.run_main(['--simulate-failure'])
        self.assertEqual(code, 1)
        sv = nightly_load.SIMULATED_FAILURE_VIEW
        log = self.assert_failed(out, sv)
        self.assertIn('simulated failure', log['error'])
        self.assertIn('simulated failure run', self.night()['note'])
        pulled = {r[2]['SmartViewID'] for r in self.fake.smartview_calls()}
        self.assertNotIn(sv, pulled)

    def test_login_failure_marks_every_view_failed(self):
        self.fake.auth_status = 401
        code, out, _, _ = self.run_main()
        self.assertEqual(code, 1)
        self.assertEqual(self.night()['status'], 'failed')
        self.assertTrue(all(l['status'] == 'fail' for l in self.db.logs().values()))
        self.assertEqual(self.fake.smartview_calls(), [])

    def test_night_left_running_if_finish_fails(self):
        self.db.fail_patch = True
        code, out, err, _ = self.run_main()
        self.assertEqual(code, 1)
        self.assertEqual(self.night()['status'], 'running')
        self.assertIn('status=running', out)
        self.assertIn('HTTP 500', err)


class TestTablesMissing(NightlyLoadBase):
    def test_tables_missing_on_schedule_exits_nonzero(self):
        self.db.missing = True
        code, out, err, _ = self.run_main()
        self.assertEqual(code, 1)
        self.assertEqual(out, 'tables missing, skipping load\n')
        self.assertIn('PGRST205', err)
        self.assertEqual(self.fake.requests, [])  # BisTrack not called
        self.assertEqual(len(self.db.requests), 1)

    def test_tables_missing_manual_run_exits_zero(self):
        self.db.missing = True
        code, out, _, _ = self.run_main(env=self.env(GITHUB_EVENT_NAME='workflow_dispatch'))
        self.assertEqual(code, 0)
        self.assertEqual(out, 'tables missing, skipping load\n')


class TestDryRun(NightlyLoadBase):
    def test_dry_run_makes_zero_supabase_requests(self):
        code, out, err, _ = self.run_main(['--dry-run'])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.db.requests, [])
        self.assertIn('SmartView 866 rows=501 pages=2 complete=PASS load=PASS', out)
        self.assertIn('dry run: nothing written to Supabase', out)
        self.assertEqual(len(self.fake.smartview_calls()), 16)   # 9 for the six, 3 + 1 for 907 / 908, 1 each for 782 / 785 / 786

    def test_dry_run_needs_no_supabase_secrets(self):
        env = self.env()
        del env['SUPABASE_URL'], env['SUPABASE_SERVICE_ROLE_KEY']
        code, _, err, _ = self.run_main(['--dry-run'], env)
        self.assertEqual(code, 0, err)

    def test_pull_request_event_always_dry_run(self):
        code, out, _, _ = self.run_main([], self.env(GITHUB_EVENT_NAME='pull_request'))
        self.assertEqual(code, 0)
        self.assertEqual(self.db.requests, [])
        self.assertIn('dry run', out)

    def test_dry_run_failure_exits_nonzero_and_writes_nothing(self):
        self.special[866] = lambda page, size: (200, b'null', {})
        code, out, _, _ = self.run_main(['--dry-run', '--simulate-failure'])
        self.assertEqual(code, 1)
        self.assertEqual(self.db.requests, [])
        self.assertIn('Night status=failed (dry run', out)

    def test_missing_supabase_secrets_fail_without_requests(self):
        env = self.env()
        del env['SUPABASE_SERVICE_ROLE_KEY']
        code, out, err, _ = self.run_main([], env)
        self.assertEqual(code, 1)
        self.assertEqual(self.db.requests, [])
        self.assertEqual(self.fake.requests, [])
        self.assertIn('SUPABASE_SERVICE_ROLE_KEY is not set', err)

    def test_supabase_url_must_be_https(self):
        code, _, err, _ = self.run_main([], self.env(SUPABASE_URL='http://example.com'))
        self.assertEqual(code, 1)
        self.assertIn('value not shown', err)
        self.assertNotIn('example.com', err)


class TestOptionalViews(NightlyLoadBase):
    """SmartViews 907 and 908 (2026-12-17) are optional: they never decide the night."""

    def unapplied_migration(self):
        # 20261217000000_sv907_sv908.sql not applied: no staging tables, and the
        # Session 4 load_log check refuses 907 / 908.
        self.db.missing_tables = {nightly_load.table_for(sv) for sv in nightly_load.OPTIONAL_SMARTVIEWS}
        self.db.log_reject_svs = set(nightly_load.OPTIONAL_SMARTVIEWS)

    def test_tables_missing_skipped_night_still_passes(self):
        self.unapplied_migration()
        code, out, err, _ = self.run_main()
        self.assertEqual(code, 0, err)
        self.assertEqual(err, '')
        self.assertIn('SmartView 907 rows=1250 pages=3 complete=PASS load=SKIPPED '
                      '(sv907 table missing, skipped; optional view)', out)
        self.assertIn('sv908 table missing, skipped', out)
        n = self.night()
        self.assertEqual(n['status'], 'passed')
        self.assertEqual(n['note'], '6 of 6 views passed; optional (not counted): '
                                    '907 skipped (table missing), 908 skipped (table missing), 782 skipped (table missing), 785 skipped (table missing), 786 skipped (table missing)')
        logs = self.db.logs()
        self.assertEqual(set(logs), set(nightly_load.SMARTVIEWS))   # no load_log row for 907/908
        self.assertNotIn('bistrack_sv907', self.db.tables)
        # Only one POST tried per missing table (the first batch), nothing else.
        posts = [r for r in self.db.requests if r['table'] == 'bistrack_sv907']
        self.assertEqual(len(posts), 1)

    def test_the_six_are_unchanged_by_the_optional_views(self):
        self.unapplied_migration()
        self.run_main()
        with_opt = ({sv: {k: v for k, v in lg.items() if k != 'pulled_at'}
                     for sv, lg in self.db.logs().items()},
                    {t: rows for t, rows in self.db.tables.items() if t != 'load_log'})
        db2 = FakePostgREST()
        self.addCleanup(db2.close)
        self.db = db2
        old = nightly_load.OPTIONAL_SMARTVIEWS
        nightly_load.OPTIONAL_SMARTVIEWS = ()
        try:
            code, out, _, _ = self.run_main()
        finally:
            nightly_load.OPTIONAL_SMARTVIEWS = old
        self.assertEqual(code, 0)
        without = ({sv: {k: v for k, v in lg.items() if k != 'pulled_at'}
                    for sv, lg in self.db.logs().items()},
                   {t: rows for t, rows in self.db.tables.items() if t != 'load_log'})
        self.assertEqual(with_opt, without)
        self.assertEqual(self.night()['note'], '6 of 6 views passed')

    def test_failed_optional_pull_with_table_present_logged_not_fatal(self):
        self.special[908] = lambda page, size: (200, b'null', {})
        code, out, err, _ = self.run_main()
        self.assertEqual(code, 0)
        n = self.night()
        self.assertEqual(n['status'], 'passed')
        self.assertIn('908 failed', n['note'])
        log = self.db.logs()[908]
        self.assertEqual(log['status'], 'fail')
        self.assertIn('got JSON null', log['error'])
        self.assertIn('SmartView 908 rows=0 pages=0 complete=FAIL load=FAIL '
                      '(optional view: the night is not failed)', out)
        self.assertIn('WARNING: SmartView 908', err)
        self.assertNotIn('ERROR', err)
        self.assertEqual(self.db.logs()[907]['status'], 'pass')

    def test_failed_optional_insert_logged_not_fatal(self):
        self.db.fail['bistrack_sv907'] = 400
        code, out, err, _ = self.run_main()
        self.assertEqual(code, 0)
        self.assertEqual(self.night()['status'], 'passed')
        log = self.db.logs()[907]
        self.assertEqual((log['status'], log['row_count']), ('fail', 1250))
        self.assertIn('HTTP 400, code 22P02', log['error'])

    def test_optional_load_log_refused_not_fatal(self):
        # Table present but the load_log row refused: logged, night still passes,
        # and with no passing load_log row the planner will not use the rows.
        self.db.log_reject_svs = {908}
        code, out, err, _ = self.run_main()
        self.assertEqual(code, 0)
        self.assertEqual(self.night()['status'], 'passed')
        self.assertNotIn(908, self.db.logs())
        self.assertIn('load_log: POST load_log: HTTP 400, code 23514', err)

    def test_required_failure_still_fails_the_night(self):
        self.unapplied_migration()
        self.special[846] = lambda page, size: (200, b'null', {})
        code, out, _, _ = self.run_main()
        self.assertEqual(code, 1)
        n = self.night()
        self.assertEqual(n['status'], 'failed')
        self.assertTrue(n['note'].startswith('5 of 6 views passed; failed: 846'))

    def test_dry_run_optional_failure_does_not_fail(self):
        self.special[907] = lambda page, size: (200, b'null', {})
        code, out, _, _ = self.run_main(['--dry-run'])
        self.assertEqual(code, 0)
        self.assertEqual(self.db.requests, [])
        self.assertIn('Night status=passed (dry run', out)

    def test_optional_views_use_their_filters(self):
        self.run_main(['--dry-run'])
        sent = {}
        for r in self.fake.smartview_calls():
            sent[r[2]['SmartViewID']] = {f['FilterName']: f['FilterValue']
                                         for f in r[2]['SmartViewFilters']}
        self.assertEqual(sent[907], {'ProductCode': ''})
        self.assertEqual(sent[908], {'Branch': '', 'ProductCode': '', 'Show': 'A'})


MIGRATION_907_908 = os.path.join(ROOT, 'supabase', 'migrations', '20261217000000_sv907_sv908.sql')


class TestMigration907908(unittest.TestCase):
    def sql(self):
        with open(MIGRATION_907_908, encoding='utf-8') as f:
            return f.read()

    def test_header_says_not_applied(self):
        self.assertIn("-- Written as a file only. NOT applied. Needs Graham's approval.", self.sql())

    def test_tables_same_shape_rls_comments(self):
        sql = _strip_comments(self.sql())
        created = re.findall(r'create table public\.(\w+) \((.*?)\);', sql, re.S)
        self.assertEqual({t for t, _ in created},
                         {'bistrack_sv907', 'bistrack_sv908'})
        old = _strip_comments(_sql())
        shape = re.search(r'create table public\.bistrack_sv893 \((.*?)\);', old, re.S).group(1)
        for t, body in created:
            self.assertEqual(body, shape, f'{t} differs from the Session 4 staging shape')
            self.assertIn(f'alter table public.{t} enable row level security;', sql)
            self.assertRegex(sql, rf'comment on table public\.{t} is ')

    def test_load_log_check_allows_all_eight_and_nothing_destructive(self):
        sql = _strip_comments(self.sql()).lower()
        self.assertIn('check (smartview_id in (893, 894, 846, 847, 837, 866, 907, 908))', sql)
        self.assertEqual(re.findall(r'\bdrop\b[^,;]*', sql), ['drop constraint load_log_smartview_chk'])
        self.assertNotRegex(sql, r'\b(truncate|delete|create policy|drop table|drop view)\b')
        self.assertNotRegex(sql, r'create (or replace )?view')   # latest_good_night unchanged

    def test_grants_service_role_only(self):
        sql = _strip_comments(self.sql()).lower()
        grants = re.findall(r'grant (.*?)\s+to\s+(\w+);', sql, re.S)
        self.assertEqual([g[1] for g in grants], ['service_role'])
        self.assertIn('bistrack_sv907', grants[0][0])
        self.assertIn('bistrack_sv908', grants[0][0])
        self.assertNotRegex(sql, r'\b(anon|authenticated)\b')


def _sql():
    with open(MIGRATION, encoding='utf-8') as f:
        return f.read()


def _strip_comments(sql):
    return re.sub(r'--[^\n]*', '', sql)


class TestMigration(unittest.TestCase):
    def test_rls_enabled_on_every_table_created(self):
        sql = _strip_comments(_sql())
        created = re.findall(r'create table (public\.\w+)', sql, re.I)
        self.assertTrue(created)
        rls = set(re.findall(r'alter table (public\.\w+) enable row level security;', sql, re.I))
        for t in created:
            self.assertIn(t, rls, f'{t} has no RLS')

    def test_expected_tables(self):
        sql = _strip_comments(_sql())
        created = set(re.findall(r'create table public\.(\w+)', sql))
        expected = {'load_night', 'load_log'} | {nightly_load.table_for(sv) for sv in nightly_load.SMARTVIEWS}
        self.assertEqual(created, expected)
        self.assertEqual(set(nightly_load.SMARTVIEWS), {893, 894, 846, 847, 837, 866})

    def test_no_policies_grants_or_destructive_statements(self):
        sql = _strip_comments(_sql()).lower()
        self.assertNotRegex(sql, r'\b(drop|truncate|delete|grant|create policy)\b')

    def test_views_obey_rls_and_latest_good_night_requires_passed(self):
        sql = _strip_comments(_sql())
        views = re.findall(r'create view public\.(\w+) with \(security_invoker = true\)', sql)
        self.assertEqual(len(views), len(re.findall(r'create view', sql)))
        self.assertIn('latest_good_night', views)
        m = re.search(r'create view public\.latest_good_night.*?;', sql, re.S)
        self.assertIn("status = 'passed'", m.group(0))
        self.assertIn('from public.latest_night', m.group(0))

    def test_status_values(self):
        sql = _sql()
        self.assertIn("check (status in ('running', 'passed', 'failed'))", sql)
        self.assertIn("check (status in ('pass', 'fail'))", sql)


class TestWorkflow(unittest.TestCase):
    def test_pull_request_never_gets_supabase_secrets(self):
        path = os.path.join(ROOT, '.github', 'workflows', 'bistrack-nightly-load.yml')
        with open(path, encoding='utf-8') as f:
            wf = f.read()
        for line in wf.splitlines():
            if 'secrets.SUPABASE' in line:
                self.assertIn("github.event_name != 'pull_request'", line)
        self.assertIn("cron: '11 8 * * *'", wf)
        self.assertIn('contents: read', wf)
        self.assertNotIn('upload-artifact', wf)


if __name__ == '__main__':
    unittest.main()
