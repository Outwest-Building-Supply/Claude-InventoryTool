"""Tests for scripts/scheduled_pull.py (Session 3) against the local fake server
from tests/test_bistrack_client.py (127.0.0.1 only, made-up values)."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (ROOT, HERE, os.path.join(ROOT, 'scripts')):
    if p not in sys.path:
        sys.path.insert(0, p)

import scheduled_pull  # noqa: E402
from test_bistrack_client import (  # noqa: E402
    CLIENT_SECRET, PASSWORD, TOKEN, USERNAME, BisTrackTestBase, sv_payload)


class TestScheduledPull(BisTrackTestBase):
    def setUp(self):
        super().setUp()
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name
        self.summary = os.path.join(self.dir, 'summary.md')

    def env(self, **extra):
        e = {'BISTRACK_API_BASE_URL': self.fake.base, 'BISTRACK_API_USERNAME': USERNAME,
             'BISTRACK_API_PASSWORD': PASSWORD, 'BISTRACK_CLIENT_SECRET': CLIENT_SECRET,
             'RUNNER_TEMP': self.dir, 'GITHUB_STEP_SUMMARY': self.summary}
        e.update(extra)
        return e

    def run_main(self, env):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = scheduled_pull.main(env)
        with open(self.summary, encoding='utf-8') as f:
            md = f.read()
        text = out.getvalue() + err.getvalue() + md
        for s in (TOKEN, CLIENT_SECRET, PASSWORD, USERNAME, self.fake.base, 'W1', 'LSF25', 'ITEM0'):
            self.assertNotIn(s, text)
        return code, out.getvalue(), err.getvalue(), md

    def serve(self, total):
        self.fake.smartview = lambda p, s, n: (200, json.dumps(sv_payload(total, p, s)).encode(), {})

    def test_success_prints_one_count_line(self):
        self.serve(1203)
        code, out, err, md = self.run_main(self.env())
        self.assertEqual(code, 0, err)
        self.assertEqual(out, 'SmartView 894 rows=1203 pages=3 complete=PASS\n')
        self.assertEqual(md, out)
        self.assertEqual(err, '')
        # 894 default filters were sent; export stayed in RUNNER_TEMP.
        self.assertEqual(self.fake.smartview_calls()[0][2]['SmartViewFilters'],
                         [{'FilterName': n, 'FilterValue': ''} for n in ('Branch', 'Supplier', 'ProductCode')])
        self.assertTrue(os.path.exists(os.path.join(self.dir, 'sv894.csv')))

    def test_missing_client_secret_fails_before_any_request(self):
        # The BISTRACK_API_BASE_URL-holds-the-client-secret fallback is tested in
        # test_bistrack_client.py (export.client_secret_from_env). Here the base is
        # a real URL and no BISTRACK_CLIENT_SECRET is set, so login cannot start.
        self.serve(5)
        env = self.env()
        del env['BISTRACK_CLIENT_SECRET']
        code, out, err, _ = self.run_main(env)
        self.assertEqual(code, 1)
        self.assertIn('complete=FAIL', out)
        self.assertIn('ExportError', err)
        self.assertEqual(self.fake.requests, [])

    def test_zero_rows_fails(self):
        self.serve(0)
        code, out, err, md = self.run_main(self.env())
        self.assertEqual(code, 1)
        self.assertEqual(out, 'SmartView 894 rows=0 pages=1 complete=FAIL\n')
        self.assertEqual(md, out)
        self.assertIn('0 rows', err)

    def test_cut_off_pull_fails(self):
        # Page 2 is short of a full page before TotalCount: IncompletePullError.
        def sv(p, s, n):
            payload = sv_payload(1203, p, s)
            if p == 2:
                payload['Rows'] = payload['Rows'][:10]
            return 200, json.dumps(payload).encode(), {}
        self.fake.smartview = sv
        code, out, err, md = self.run_main(self.env())
        self.assertEqual(code, 1)
        self.assertEqual(out, 'SmartView 894 rows=0 pages=0 complete=FAIL\n')
        self.assertEqual(md, out)
        self.assertIn('IncompletePullError', err)
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'sv894.csv')))

    def test_auth_failure_fails(self):
        self.fake.auth_status = 401
        code, out, err, _ = self.run_main(self.env())
        self.assertEqual(code, 1)
        self.assertEqual(out, 'SmartView 894 rows=0 pages=0 complete=FAIL\n')
        self.assertIn('HTTP 401', err)
        self.assertEqual(self.fake.smartview_calls(), [])

    def test_server_error_fails(self):
        self.fake.smartview = lambda p, s, n: (500, b'{}', {})
        code, out, _, _ = self.run_main(self.env())
        self.assertEqual(code, 1)
        self.assertIn('complete=FAIL', out)


if __name__ == '__main__':
    unittest.main()
