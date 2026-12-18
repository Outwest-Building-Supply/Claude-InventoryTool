"""Tests for bistrack/ (Session 2) against a local fake server on 127.0.0.1.

No real BisTrack, no network beyond localhost. All values are made up.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bistrack import __version__, export, smartviews  # noqa: E402
from bistrack.client import (  # noqa: E402
    ALLOWED_SMARTVIEW_IDS, AuthError, BisTrackClient, BisTrackHTTPError,
    DisallowedRequestError, IncompletePullError, PullTooLargeError,
    choose_base_url, inspect_base_url, EXPECTED_BASE_URL)

TOKEN = 'tok-FAKE-9f8e7d6c5b4a'
CLIENT_SECRET = 'cs-FAKE-1234'
USERNAME = 'fake-user'
PASSWORD = 'pw-FAKE-5678'
COLUMNS = ['ProductCode', 'Branch', 'QtySold12M']


def make_rows(n, start=0):
    rows = []
    for i in range(start, start + n):
        code = ['W1', 'LSF25'][i] if i < 2 else f'ITEM{i:04d}'
        rows.append({'RowNumber': i + 1, 'ColumnData': [
            {'ColumnNumber': 1, 'Value': code},
            {'ColumnNumber': 2, 'Value': ''},
            {'ColumnNumber': 3, 'Value': str(100 + i)}]})
    return rows


def sv_payload(total, page, page_size, rows_override=None):
    start = (page - 1) * page_size
    n = max(0, min(page_size, total - start))
    rows = make_rows(n, start) if rows_override is None else rows_override
    return {'ColumnHeaders': [{'ColumnNumber': i + 1, 'ColumnName': c, 'ColumnDataType': 'String'}
                              for i, c in enumerate(COLUMNS)],
            'Rows': rows, 'TotalCount': total}


class FakeBisTrack:
    """Fake server. `smartview` is a function(page, page_size, call_no) -> (status, body bytes, headers)."""

    def __init__(self):
        self.requests = []
        self.smartview = lambda page, size, n: (200, json.dumps(sv_payload(7, page, size)).encode(), {})
        self.auth_status = 200
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _any(self):
                length = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(length) or b'{}') if length else {}
                path = self.path.replace('/bistrackwebstoreapi', '', 1)
                fake.requests.append((self.command, path, body, self.headers.get('Authorization')))
                if path in ('/api/authenticate', '/api/authenticate/customer'):
                    if fake.auth_status != 200:
                        return self._send(fake.auth_status, b'{"error":"bad credentials ' + TOKEN.encode() + b'"}')
                    return self._send(200, json.dumps({'AccessToken': TOKEN}).encode())
                if path == '/api/businessintelligence/smartview':
                    if self.headers.get('Authorization') != 'Bearer ' + TOKEN:
                        return self._send(401, b'{}')
                    n = sum(1 for r in fake.requests if r[1] == path)
                    pp = body.get('PagingParameters', {})
                    status, data, hdrs = fake.smartview(pp.get('PageNumber'), pp.get('PageSize'), n)
                    return self._send(status, data, hdrs)
                self._send(404, b'{}')

            do_POST = do_GET = do_PUT = do_DELETE = _any

            def _send(self, status, data, hdrs=None):
                hdrs = hdrs or {}
                if hdrs.get('sleep'):
                    time.sleep(hdrs['sleep'])
                try:
                    self.send_response(status)
                    self.send_header('Content-Type', hdrs.get('ctype', 'application/json'))
                    self.send_header('Content-Length', str(hdrs.get('length', len(data))))
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.base = f'http://127.0.0.1:{self.server.server_address[1]}/bistrackwebstoreapi'
        threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.05},
                         daemon=True).start()

    def smartview_calls(self):
        return [r for r in self.requests if r[1] == '/api/businessintelligence/smartview']

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class BisTrackTestBase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeBisTrack()
        self.addCleanup(self.fake.close)
        self.client = BisTrackClient(self.fake.base, timeout=5)

    def authed(self):
        self.client.authenticate_user(CLIENT_SECRET, USERNAME, PASSWORD)
        return self.client


class TestAllowlist(BisTrackTestBase):
    def test_disallowed_path_raises_before_any_request(self):
        for path in ('/api/product/updateProduct', '/api/order', '/api/authenticate/encrypt',
                     '/api/businessintelligence/smartview?x=1', '/api/authenticate/../order'):
            with self.assertRaises(DisallowedRequestError):
                self.client._request('POST', path, {})
        self.assertEqual(self.fake.requests, [])
        self.assertEqual(self.client.request_count, 0)

    def test_disallowed_method_raises_before_any_request(self):
        for method in ('GET', 'PUT', 'DELETE', 'PATCH', 'post'):
            with self.assertRaises(DisallowedRequestError):
                self.client._request(method, '/api/businessintelligence/smartview', {})
        self.assertEqual(self.fake.requests, [])

    def test_disallowed_smartview_id_raises(self):
        self.authed()
        before = len(self.fake.requests)
        for sv in (1, 892, 999, '894', True):
            with self.assertRaises(DisallowedRequestError):
                self.client.run_smartview_all(sv, {})
        self.assertEqual(len(self.fake.requests), before)

    def test_allowlists_match_spec_brief(self):
        self.assertEqual(ALLOWED_SMARTVIEW_IDS, {782, 785, 786, 893, 894, 845, 846, 847, 837, 866, 907, 908})
        self.assertEqual(set(smartviews.SMARTVIEWS), set(ALLOWED_SMARTVIEW_IDS))
        self.assertEqual(smartviews.default_filters(894), {'Branch': '', 'Supplier': '', 'ProductCode': ''})
        self.assertEqual(smartviews.default_filters(845), {'Branch': '', 'ProductCode': '', 'Months': ''})
        self.assertEqual(smartviews.default_filters(846), {'Branch': '', 'ProductCode': '', 'Supplier': ''})
        self.assertEqual(smartviews.default_filters(847), {'Branch': '', 'ProductCode': '', 'Customer': ''})
        self.assertEqual(set(smartviews.default_filters(866)),
                         {'DateFrom', 'DateTo', 'Branch', 'Supplier', 'ProductCode', 'LatestOnly'})
        for sv in (845, 846, 847, 866, 907, 908):
            self.assertTrue(smartviews.SMARTVIEWS[sv]['filters_confirmed'])
        # Hugh 2026-12-17: 907 takes ProductCode only; 908 takes all three, and
        # the planner pulls Show "A" (every open PO line with its Customer PO flag).
        self.assertEqual(smartviews.default_filters(907), {'ProductCode': ''})
        self.assertEqual(smartviews.default_filters(908), {'Branch': '', 'ProductCode': '', 'Show': 'A'})
        self.assertEqual(smartviews.SMARTVIEWS[907]['name'], 'Planner - Product Group by Item v1')
        self.assertEqual(smartviews.SMARTVIEWS[908]['name'], 'Planner - Open Customer PO Lines v1')

    def test_new_smartviews_907_908_allowed_endpoints_unchanged(self):
        # Adding SmartViews never widens the endpoint allowlist (read-only).
        from bistrack.client import ALLOWED_ENDPOINTS
        self.assertEqual(ALLOWED_ENDPOINTS, {
            ('POST', '/api/authenticate'), ('POST', '/api/authenticate/customer'),
            ('POST', '/api/businessintelligence/smartview')})
        self.authed()
        before = len(self.fake.requests)
        for sv in (906, 909, '907', '908'):
            with self.assertRaises(DisallowedRequestError):
                self.client.run_smartview_all(sv, {})
        self.assertEqual(len(self.fake.requests), before)

    def test_base_url_must_be_https_and_is_never_echoed(self):
        for bad in ('not-a-url-SECRETVALUE', 'http://example.com/x', 'ftp://h/x', ''):
            with self.assertRaises(ValueError) as cm:
                BisTrackClient(bad)
            if bad:
                self.assertNotIn(bad, str(cm.exception))

    def test_base_url_choice(self):
        good = EXPECTED_BASE_URL + '/'
        self.assertEqual(choose_base_url(good), (EXPECTED_BASE_URL, 'secret'))
        self.assertEqual(choose_base_url('abc123secret')[1], 'public-expected')
        self.assertEqual(choose_base_url('https://other.example.com/bistrackwebstoreapi'),
                         (EXPECTED_BASE_URL, 'public-expected'))
        info = inspect_base_url('abc123secret')
        self.assertEqual(info, {'set': True, 'is_url': False, 'is_https_url': False,
                                'host_matches_expected': False, 'path_ok': False})
        self.assertTrue(all(inspect_base_url(EXPECTED_BASE_URL).values()))


class TestAuth(BisTrackTestBase):
    def test_user_auth_sends_spec_body_and_uses_bearer(self):
        self.assertEqual(self.client.authenticate_user(CLIENT_SECRET, USERNAME, PASSWORD), 200)
        method, path, body, auth = self.fake.requests[0]
        self.assertEqual((method, path), ('POST', '/api/authenticate/customer'))
        self.assertEqual(body, {'client_secret': CLIENT_SECRET, 'username': USERNAME,
                                'password': PASSWORD, 'encrypted': False})
        self.assertIsNone(auth)
        self.client.run_smartview_all(894, {})
        self.assertEqual(self.fake.smartview_calls()[0][3], 'Bearer ' + TOKEN)

    def test_app_auth_body(self):
        self.client.authenticate_app(CLIENT_SECRET)
        self.assertEqual(self.fake.requests[0][1:3], ('/api/authenticate', {'client_secret': CLIENT_SECRET}))

    def test_auth_failure_has_status_and_no_secrets(self):
        self.fake.auth_status = 401
        with self.assertRaises(AuthError) as cm:
            self.client.authenticate_user(CLIENT_SECRET, USERNAME, PASSWORD)
        self.assertEqual(cm.exception.status, 401)
        msg = str(cm.exception)
        for s in (TOKEN, CLIENT_SECRET, PASSWORD, USERNAME):
            self.assertNotIn(s, msg)
        self.assertEqual(len(self.fake.requests), 1)   # no retry on 4xx
        self.assertFalse(self.client.authenticated)

    def test_smartview_needs_auth(self):
        with self.assertRaises(Exception):
            self.client.run_smartview_all(894, {})
        self.assertEqual(self.fake.requests, [])


class TestPaging(BisTrackTestBase):
    def test_pagination_reaches_total_count(self):
        self.authed()
        self.fake.smartview = lambda p, s, n: (200, json.dumps(sv_payload(7, p, s)).encode(), {})
        res = self.client.run_smartview_all(894, {'Branch': '', 'Supplier': '', 'ProductCode': ''}, page_size=3)
        self.assertEqual((len(res.rows), res.total_count, res.pages), (7, 7, 3))
        self.assertEqual(res.columns, COLUMNS)
        self.assertEqual(res.rows[0], ['W1', '', '100'])
        calls = self.fake.smartview_calls()
        self.assertEqual([c[2]['PagingParameters'] for c in calls],
                         [{'PageNumber': i, 'PageSize': 3} for i in (1, 2, 3)])
        self.assertEqual(calls[0][2]['SmartViewFilters'],
                         [{'FilterName': 'Branch', 'FilterValue': ''},
                          {'FilterName': 'Supplier', 'FilterValue': ''},
                          {'FilterName': 'ProductCode', 'FilterValue': ''}])
        self.assertEqual(calls[0][2]['SmartViewID'], 894)

    def test_zero_rows(self):
        self.authed()
        self.fake.smartview = lambda p, s, n: (200, json.dumps(sv_payload(0, p, s)).encode(), {})
        res = self.client.run_smartview_all(894, {})
        self.assertEqual((len(res.rows), res.total_count, res.pages), (0, 0, 1))

    def test_short_page_raises(self):
        self.authed()

        def sv(p, s, n):
            pl = sv_payload(7, p, s)
            if p == 2:
                pl['Rows'] = pl['Rows'][:1]   # 1 row instead of 3
            return 200, json.dumps(pl).encode(), {}
        self.fake.smartview = sv
        with self.assertRaises(IncompletePullError) as cm:
            self.client.run_smartview_all(894, {}, page_size=3)
        msg = str(cm.exception)
        for part in ('SmartView 894', 'TotalCount 7', 'rows received 4', 'page 2'):
            self.assertIn(part, msg)

    def test_empty_page_before_total_raises(self):
        self.authed()
        self.fake.smartview = lambda p, s, n: (200, json.dumps(
            sv_payload(7, p, s, rows_override=[] if p == 2 else None)).encode(), {})
        with self.assertRaises(IncompletePullError):
            self.client.run_smartview_all(894, {}, page_size=3)

    def test_cut_off_json_raises(self):
        self.authed()

        def sv(p, s, n):
            data = json.dumps(sv_payload(7, p, s)).encode()
            return 200, data[:len(data) // 2], {}   # valid Content-Length, cut mid-row
        self.fake.smartview = sv
        with self.assertRaises(IncompletePullError) as cm:
            self.client.run_smartview_all(894, {}, page_size=3)
        self.assertIn('not valid JSON', str(cm.exception))

    def test_body_shorter_than_content_length_raises(self):
        self.authed()

        def sv(p, s, n):
            data = json.dumps(sv_payload(7, p, s)).encode()
            return 200, data[:40], {'length': len(data)}
        self.fake.smartview = sv
        with self.assertRaises(IncompletePullError):
            self.client.run_smartview_all(894, {}, page_size=3)

    def test_total_count_missing_raises(self):
        self.authed()

        def sv(p, s, n):
            pl = sv_payload(7, p, s)
            del pl['TotalCount']
            return 200, json.dumps(pl).encode(), {}
        self.fake.smartview = sv
        with self.assertRaises(IncompletePullError) as cm:
            self.client.run_smartview_all(894, {})
        self.assertIn('TotalCount missing', str(cm.exception))

    def test_rows_exceed_total_count_flagged_unreliable(self):
        # More rows than TotalCount no longer raises: TotalCount is not trusted.
        self.authed()
        self.fake.smartview = lambda p, s, n: (200, json.dumps(
            sv_payload(2, p, s, rows_override=make_rows(3))).encode(), {})
        res = self.client.run_smartview_all(894, {}, page_size=5)
        self.assertEqual((len(res.rows), res.total_count, res.total_count_reliable), (3, 2, False))

    def test_total_count_equal_to_page_size_fetches_all_pages(self):
        # Live finding (894): TotalCount = rows in the returned page, not the full total.
        self.authed()
        all_rows = make_rows(12)

        def sv(p, s, n):
            page_rows = all_rows[(p - 1) * s:p * s]
            pl = sv_payload(0, p, s, rows_override=page_rows)
            pl['TotalCount'] = len(page_rows)
            return 200, json.dumps(pl).encode(), {}
        self.fake.smartview = sv
        res = self.client.run_smartview_all(894, {}, page_size=5)
        self.assertEqual(len(res.rows), 12)
        self.assertEqual(res.pages, 3)
        self.assertEqual(res.total_count, 5)            # first-page TotalCount
        self.assertFalse(res.total_count_reliable)
        self.assertTrue(res.complete)
        self.assertEqual(res.last_page_rows, 2)
        self.assertEqual(res.rows[-1][0], 'ITEM0011')
        self.assertEqual([c[2]['PagingParameters']['PageNumber'] for c in self.fake.smartview_calls()],
                         [1, 2, 3])

    def test_total_count_equal_to_page_size_exact_multiple_ends_on_empty_page(self):
        self.authed()
        all_rows = make_rows(10)

        def sv(p, s, n):
            page_rows = all_rows[(p - 1) * s:p * s]
            pl = sv_payload(0, p, s, rows_override=page_rows)
            pl['TotalCount'] = len(page_rows)
            return 200, json.dumps(pl).encode(), {}
        self.fake.smartview = sv
        res = self.client.run_smartview_all(894, {}, page_size=5)
        self.assertEqual((len(res.rows), res.pages, res.last_page_rows), (10, 3, 0))
        self.assertTrue(res.complete)

    def test_reliable_total_count_flagged_reliable(self):
        self.authed()
        self.fake.smartview = lambda p, s, n: (200, json.dumps(sv_payload(7, p, s)).encode(), {})
        res = self.client.run_smartview_all(894, {}, page_size=3)
        self.assertTrue(res.total_count_reliable)
        self.assertEqual(res.max_total_count, 7)

    def test_duplicate_page_raises_paging_not_advancing(self):
        # Server ignores PageNumber and always returns the same full page.
        self.authed()
        self.fake.smartview = lambda p, s, n: (200, json.dumps(sv_payload(5, 1, s)).encode(), {})
        with self.assertRaises(IncompletePullError) as cm:
            self.client.run_smartview_all(894, {}, page_size=5)
        self.assertIn('paging not advancing', str(cm.exception))
        self.assertEqual(len(self.fake.smartview_calls()), 2)

    def test_max_rows_raises_on_rows_fetched(self):
        # TotalCount always looks small (page size), but rows keep coming.
        self.authed()

        def sv(p, s, n):
            pl = sv_payload(0, p, s, rows_override=make_rows(s, (p - 1) * s))
            pl['TotalCount'] = s
            return 200, json.dumps(pl).encode(), {}
        self.fake.smartview = sv
        with self.assertRaises(PullTooLargeError) as cm:
            self.client.run_smartview_all(894, {}, page_size=5, max_rows=12)
        self.assertIn('max_rows 12', str(cm.exception))
        self.assertEqual(len(self.fake.smartview_calls()), 3)   # 5 + 5 + 5 > 12 on page 3

    def test_hard_page_cap_raises(self):
        from bistrack import client as client_mod
        self.authed()
        old = client_mod.MAX_PAGES
        client_mod.MAX_PAGES = 3
        self.addCleanup(setattr, client_mod, 'MAX_PAGES', old)

        def sv(p, s, n):
            pl = sv_payload(0, p, s, rows_override=make_rows(s, (p - 1) * s))
            pl['TotalCount'] = s
            return 200, json.dumps(pl).encode(), {}
        self.fake.smartview = sv
        with self.assertRaises(IncompletePullError) as cm:
            self.client.run_smartview_all(894, {}, page_size=2)
        self.assertIn('hard page cap', str(cm.exception))
        self.assertEqual(len(self.fake.smartview_calls()), 3)

    def test_non_json_error_has_status_and_content_type_not_body(self):
        self.authed()
        body = b'<html><body>SECRET-BODY-TEXT ITEM0001 W1</body></html>'
        self.fake.smartview = lambda p, s, n: (200, body, {'ctype': 'text/html; charset=utf-8'})
        with self.assertRaises(IncompletePullError) as cm:
            self.client.run_smartview_all(845, {})
        msg = str(cm.exception)
        self.assertIn('HTTP 200', msg)
        self.assertIn('content-type text/html', msg)
        self.assertEqual((cm.exception.http_status, cm.exception.content_type), (200, 'text/html'))
        for s in ('SECRET-BODY-TEXT', 'ITEM0001', '<html', 'charset'):
            self.assertNotIn(s, msg)

    def test_json_not_object_reports_kind_status_and_content_type(self):
        self.authed()
        self.fake.smartview = lambda p, s, n: (200, b'"An error has occurred SECRET-BODY"',
                                               {'ctype': 'text/plain'})
        with self.assertRaises(IncompletePullError) as cm:
            self.client.run_smartview_all(845, {})
        msg = str(cm.exception)
        for part in ('not a JSON object (got JSON string)', 'HTTP 200', 'content-type text/plain'):
            self.assertIn(part, msg)
        self.assertNotIn('SECRET-BODY', msg)

    def test_http_error_has_content_type_not_body(self):
        self.authed()
        self.fake.smartview = lambda p, s, n: (400, b'SECRET-BODY', {'ctype': 'text/html'})
        with self.assertRaises(BisTrackHTTPError) as cm:
            self.client.run_smartview_all(845, {})
        self.assertIn('HTTP 400, content-type text/html', str(cm.exception))
        self.assertEqual(cm.exception.content_type, 'text/html')
        self.assertNotIn('SECRET-BODY', str(cm.exception))

    def test_total_over_max_rows_raises_before_page_2(self):
        self.authed()
        self.fake.smartview = lambda p, s, n: (200, json.dumps(sv_payload(50, p, s)).encode(), {})
        with self.assertRaises(PullTooLargeError) as cm:
            self.client.run_smartview_all(894, {}, page_size=5, max_rows=10)
        self.assertEqual(len(self.fake.smartview_calls()), 1)
        self.assertIn('TotalCount 50', str(cm.exception))
        self.assertIn('max_rows 10', str(cm.exception))


class TestRetries(BisTrackTestBase):
    def test_5xx_retried_once_then_error(self):
        self.authed()
        self.fake.smartview = lambda p, s, n: (500, b'{"boom": true}', {})
        with self.assertRaises(BisTrackHTTPError) as cm:
            self.client.run_smartview_all(894, {})
        self.assertEqual(cm.exception.status, 500)
        self.assertEqual(len(self.fake.smartview_calls()), 2)

    def test_5xx_then_success(self):
        self.authed()
        self.fake.smartview = lambda p, s, n: ((503, b'{}', {}) if n == 1
                                               else (200, json.dumps(sv_payload(4, p, s)).encode(), {}))
        res = self.client.run_smartview_all(894, {}, page_size=10)
        self.assertEqual(len(res.rows), 4)
        self.assertEqual(len(self.fake.smartview_calls()), 2)

    def test_4xx_not_retried(self):
        self.authed()
        self.fake.smartview = lambda p, s, n: (400, b'{}', {})
        with self.assertRaises(BisTrackHTTPError) as cm:
            self.client.run_smartview_all(894, {})
        self.assertEqual(cm.exception.status, 400)
        self.assertEqual(len(self.fake.smartview_calls()), 1)

    def test_timeout_retried_once(self):
        self.authed()
        self.client.timeout = 0.3
        self.fake.smartview = lambda p, s, n: ((200, b'{}', {'sleep': 0.8}) if n == 1
                                               else (200, json.dumps(sv_payload(2, p, s)).encode(), {}))
        res = self.client.run_smartview_all(894, {})
        self.assertEqual(len(res.rows), 2)
        self.assertEqual(len(self.fake.smartview_calls()), 2)


class TestNoSecretsLeak(BisTrackTestBase):
    def test_token_never_in_exception_messages_or_repr(self):
        self.authed()
        self.assertNotIn(TOKEN, repr(self.client))
        scenarios = [
            lambda p, s, n: (500, TOKEN.encode(), {}),
            lambda p, s, n: (400, TOKEN.encode(), {}),
            lambda p, s, n: (200, b'{"Rows": [' + TOKEN.encode(), {}),
            lambda p, s, n: (200, json.dumps(sv_payload(50, p, s)).encode(), {}),
        ]
        for sc in scenarios:
            self.fake.smartview = sc
            with self.assertRaises(Exception) as cm:
                self.client.run_smartview_all(894, {}, page_size=5, max_rows=10)
            for s in (TOKEN, CLIENT_SECRET, PASSWORD):
                self.assertNotIn(s, str(cm.exception))
                self.assertNotIn(s, repr(cm.exception))


class TestExport(BisTrackTestBase):
    def env(self, **extra):
        e = {'BISTRACK_API_BASE_URL': self.fake.base, 'BISTRACK_API_USERNAME': USERNAME,
             'BISTRACK_API_PASSWORD': PASSWORD, 'BISTRACK_CLIENT_SECRET': CLIENT_SECRET}
        e.update(extra)
        return e

    def run_main(self, argv, env):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = export.main(argv, env=env)
        return code, out.getvalue(), err.getvalue()

    def test_export_csv_row_count_equals_total_count(self):
        self.fake.smartview = lambda p, s, n: (200, json.dumps(sv_payload(1203, p, s)).encode(), {})
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'sv894.csv')
            code, out, err = self.run_main(['--smartview', '894', '--out', path], self.env())
            self.assertEqual(code, 0, err)
            with open(path, newline='', encoding='utf-8') as f:
                lines = list(__import__('csv').reader(f))
            self.assertEqual(lines[0], COLUMNS)
            self.assertEqual(len(lines) - 1, 1203)
            self.assertFalse(os.path.exists(path + '.partial'))
        self.assertEqual(out.strip(), f'export file=sv894.csv smartview=894 rows=1203 total_count=1203 '
                                      f'total_count_reliable=True pages=3 columns=3 seconds={out.split("seconds=")[1].split()[0]} '
                                      f'version={__version__}')
        for s in (TOKEN, CLIENT_SECRET, PASSWORD, USERNAME, 'W1', 'ITEM0'):
            self.assertNotIn(s, out + err)
        # 894 default filters were sent (all three, "" for blanks)
        self.assertEqual(self.fake.smartview_calls()[0][2]['SmartViewFilters'],
                         [{'FilterName': n, 'FilterValue': ''} for n in ('Branch', 'Supplier', 'ProductCode')])

    def test_export_filter_override(self):
        with tempfile.TemporaryDirectory() as d:
            code, _, err = self.run_main(['--smartview', '894', '--filter', 'Branch=12',
                                          '--out', os.path.join(d, 'x.csv')], self.env())
        self.assertEqual(code, 0, err)
        self.assertIn({'FilterName': 'Branch', 'FilterValue': '12'},
                      self.fake.smartview_calls()[0][2]['SmartViewFilters'])

    def test_export_failure_writes_no_file_and_exits_nonzero(self):
        self.fake.smartview = lambda p, s, n: (200, json.dumps(sv_payload(50, p, s)).encode(), {})
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'sv894.csv')
            code, out, err = self.run_main(['--smartview', '894', '--out', path, '--max-rows', '10'], self.env())
            self.assertNotEqual(code, 0)
            self.assertIn('PullTooLargeError', err)
            self.assertEqual(out, '')
            self.assertEqual(os.listdir(d), [])
        for s in (TOKEN, CLIENT_SECRET, PASSWORD):
            self.assertNotIn(s, err)

    def test_export_auth_failure(self):
        self.fake.auth_status = 401
        with tempfile.TemporaryDirectory() as d:
            code, out, err = self.run_main(['--smartview', '894', '--out', os.path.join(d, 'x.csv')], self.env())
        self.assertEqual(code, 2)
        self.assertIn('HTTP 401', err)
        for s in (TOKEN, CLIENT_SECRET, PASSWORD, USERNAME):
            self.assertNotIn(s, out + err)

    def test_export_uses_non_url_base_secret_as_client_secret(self):
        # The fake base must stay a URL for the client, so test the helper directly.
        env = {'BISTRACK_API_BASE_URL': 'cs-FAKE-in-base-url-secret'}
        self.assertEqual(export.client_secret_from_env(env), 'cs-FAKE-in-base-url-secret')
        env['BISTRACK_CLIENT_SECRET'] = CLIENT_SECRET
        self.assertEqual(export.client_secret_from_env(env), CLIENT_SECRET)
        self.assertEqual(export.client_secret_from_env({'BISTRACK_API_BASE_URL': EXPECTED_BASE_URL}), '')

    def test_export_refuses_to_write_inside_repo(self):
        path = os.path.join(export.REPO_ROOT, 'sv894_should_not_exist.csv')
        code, _, err = self.run_main(['--smartview', '894', '--out', path], self.env())
        self.assertEqual(code, 2)
        self.assertIn('inside the repository', err)
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.fake.smartview_calls(), [])


class TestConnectionTest(BisTrackTestBase):
    def test_connection_test_end_to_end_prints_no_secrets(self):
        from bistrack import connection_test
        self.fake.smartview = lambda p, s, n: (200, json.dumps(sv_payload(30, p, s)).encode(), {})
        with tempfile.TemporaryDirectory() as d:
            summary = os.path.join(d, 'summary.md')
            env = {'BISTRACK_API_BASE_URL': self.fake.base, 'BISTRACK_API_USERNAME': USERNAME,
                   'BISTRACK_API_PASSWORD': PASSWORD, 'BISTRACK_CLIENT_SECRET': CLIENT_SECRET,
                   'RUNNER_TEMP': d, 'GITHUB_STEP_SUMMARY': summary}
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = connection_test.main(env)
            with open(summary, encoding='utf-8') as f:
                md = f.read()
        text = out.getvalue()
        # A local http base is not the expected host, so the public base would be
        # chosen in real use; here choose_base_url accepts localhost for tests.
        self.assertEqual(code, 0, text)
        self.assertIn('W1 present: PASS', text)
        self.assertIn('LSF25 present: PASS', text)
        self.assertIn('item-code header used: ProductCode', text)
        self.assertIn('max_rows 10 fails with PullTooLargeError: PASS', text)
        self.assertIn('success True', text)
        self.assertIn('SmartView 894 complete (last page short): PASS', text)
        self.assertIn('first-page TotalCount=30', text)
        self.assertIn('total_count_reliable=True', text)
        self.assertIn('894 distinct Product Codes: 30', text)
        self.assertIn('894 distinct Branch codes: 1 (header used: Branch)', text)
        self.assertEqual(md.strip(), text.strip())
        for s in (TOKEN, CLIENT_SECRET, PASSWORD, USERNAME, self.fake.base, 'ITEM0'):
            self.assertNotIn(s, text)

    def test_auth_attempt_order_and_cap(self):
        from bistrack.connection_test import auth_attempts
        env = {'BISTRACK_CLIENT_SECRET': 'x', 'BISTRACK_API_PASSWORD': 'y',
               'BISTRACK_API_USERNAME': 'u', 'BISTRACK_API_BASE_URL': 'notaurl'}
        labels = [l for l, _ in auth_attempts(env, inspect_base_url('notaurl'))]
        self.assertEqual([l[0] for l in labels], ['a', 'c', 'b'])
        no_secret = {k: v for k, v in env.items() if k != 'BISTRACK_CLIENT_SECRET'}
        labels = [l for l, _ in auth_attempts(no_secret, inspect_base_url('notaurl'))]
        self.assertEqual([l[0] for l in labels], ['c', 'b'])
        env['BISTRACK_API_BASE_URL'] = EXPECTED_BASE_URL
        labels = [l for l, _ in auth_attempts(env, inspect_base_url(EXPECTED_BASE_URL))]
        self.assertEqual([l[0] for l in labels], ['a', 'b'])
        labels = [l for l, _ in auth_attempts({'BISTRACK_API_PASSWORD': 'y'}, inspect_base_url(''))]
        self.assertEqual([l[0] for l in labels], ['b'])


if __name__ == '__main__':
    unittest.main()
