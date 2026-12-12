"""Live BisTrack connection test. Runs in GitHub Actions only
(.github/workflows/bistrack-connection-test.yml).

Prints booleans, HTTP status codes, counts, column names and item codes only.
Never prints secret values, tokens or row data. Exports go to $RUNNER_TEMP,
which is never uploaded and is discarded with the runner.

Exit codes: 0 all checks passed; 1 auth failed or a check failed.
"""
import csv
import os
import sys
import tempfile

from . import __version__
from .client import (BisTrackClient, BisTrackError, AuthError, PullTooLargeError,
                     EXPECTED_BASE_URL, choose_base_url, inspect_base_url)
from .export import run_export, summary_line
from .smartviews import default_filters, find_branch_column, find_item_code_column

SPOT_CHECK_ITEMS = ('W1', 'LSF25')  # decision record, Hugh's findings: W1 ~88,600, LSF25 ~9,600 sold in 12 months


class Report:
    def __init__(self):
        self.lines = []
        self.failed = False

    def out(self, text=''):
        print(text)
        self.lines.append(text)

    def check(self, label, ok, detail=''):
        if not ok:
            self.failed = True
        self.out(f'- {label}: {"PASS" if ok else "FAIL"}{(" (" + detail + ")") if detail else ""}')


def auth_attempts(env, base_info):
    """The ordered list of (label, callable(client)) to try. At most 3.

    Order: (a) if BISTRACK_CLIENT_SECRET is set; (c) if the BISTRACK_API_BASE_URL
    value is not a URL (the first live run: that secret holds the client secret
    and (c) is what worked); then (b). This avoids needless failed logins."""
    secret = env.get('BISTRACK_CLIENT_SECRET') or ''
    user = env.get('BISTRACK_API_USERNAME') or ''
    pw = env.get('BISTRACK_API_PASSWORD') or ''
    base_val = (env.get('BISTRACK_API_BASE_URL') or '').strip()
    attempts = []
    if secret:
        attempts.append(('a: authenticate_user, client_secret=BISTRACK_CLIENT_SECRET',
                         lambda c: c.authenticate_user(secret, user, pw)))
    if base_info['set'] and not base_info['is_url']:
        attempts.append(('c: authenticate_user, client_secret=BISTRACK_API_BASE_URL value',
                         lambda c: c.authenticate_user(base_val, user, pw)))
    if pw:
        attempts.append(('b: authenticate_app, client_secret=BISTRACK_API_PASSWORD',
                         lambda c: c.authenticate_app(pw)))
    return attempts[:3]


def main(env=None):
    env = os.environ if env is None else env
    r = Report()
    r.out(f'## BisTrack connection test (bistrack {__version__})')
    r.out()
    info = inspect_base_url(env.get('BISTRACK_API_BASE_URL', ''))
    r.out('### Base URL secret (booleans only)')
    r.out(f'- base_url_secret_set: {info["set"]}')
    r.out(f'- base_url_is_https_url: {info["is_https_url"]}')
    r.out(f'- base_url_host_matches_expected: {info["host_matches_expected"]}')
    r.out(f'- base_url_path_ok: {info["path_ok"]}')
    base, source = choose_base_url(env.get('BISTRACK_API_BASE_URL', ''))
    if source == 'secret':
        r.out('- base used: the BISTRACK_API_BASE_URL secret (valid https URL on the expected host)')
    elif source == 'local-test':
        r.out('- base used: local test server (127.0.0.1)')
    else:
        r.out(f'- base used: public expected base {EXPECTED_BASE_URL} (secret is not a usable URL)')
    r.out(f'- username_set: {bool(env.get("BISTRACK_API_USERNAME"))}, '
          f'password_set: {bool(env.get("BISTRACK_API_PASSWORD"))}, '
          f'client_secret_set: {bool(env.get("BISTRACK_CLIENT_SECRET"))}')
    r.out()

    client = BisTrackClient(base, timeout=float(env.get('BISTRACK_TIMEOUT', '60')))
    r.out('### Authentication attempts')
    attempts = auth_attempts(env, info)
    if not attempts:
        r.out('- no attempt possible: no client secret, password or non-URL base secret set')
    for label, fn in attempts:
        try:
            status = fn(client)
            r.out(f'- {label}: HTTP {status}, success True')
            break
        except AuthError as e:
            r.out(f'- {label}: HTTP {e.status if e.status is not None else "none"}, success False')
        except BisTrackError as e:
            r.out(f'- {label}: no HTTP status ({type(e).__name__}), success False')
    r.out(f'- authenticated: {client.authenticated}')
    r.out()
    if not client.authenticated:
        r.failed = True
        _finish(r, env)
        return 1

    tmp = env.get('RUNNER_TEMP') or tempfile.mkdtemp(prefix='bistrack-')
    r.out('### Exports (files in runner temp, never uploaded)')
    s894 = _export(r, client, 894, os.path.join(tmp, 'sv894.csv'))
    _export(r, client, 845, os.path.join(tmp, 'sv845.csv'))
    r.out()

    r.out('### Spot check: W1 and LSF25 in SmartView 894, distinct counts (counts only)')
    if s894:
        with open(os.path.join(tmp, 'sv894.csv'), newline='', encoding='utf-8') as f:
            rd = csv.reader(f)
            headers = next(rd, [])
            data = list(rd)
        idx, name = find_item_code_column(headers)
        b_idx, b_name = find_branch_column(headers)
        if idx is None:
            r.check('item-code column found by header name', False, 'no known header name')
        else:
            r.out(f'- item-code header used: {name}')
            codes = {row[idx].strip() for row in data if len(row) > idx}
            for item in SPOT_CHECK_ITEMS:
                r.check(f'{item} present', item in codes)
            r.out(f'- 894 distinct Product Codes: {len(codes)}')
        if b_idx is None:
            r.out('- 894 distinct Branch codes: branch header not found by name')
        else:
            branches = {row[b_idx].strip() for row in data if len(row) > b_idx}
            r.out(f'- 894 distinct Branch codes: {len(branches)} (header used: {b_name})')
    else:
        r.check('894 export available for spot check', False)
    r.out()

    r.out('### Oversized pull check (894 with max_rows 10)')
    try:
        run_export(client, 894, default_filters(894), os.path.join(tmp, 'sv894_small.csv'), max_rows=10)
        r.check('max_rows 10 fails with PullTooLargeError', False, 'export succeeded')
    except PullTooLargeError as e:
        r.check('max_rows 10 fails with PullTooLargeError', True, str(e))
    except BisTrackError as e:
        r.check('max_rows 10 fails with PullTooLargeError', False, f'{type(e).__name__}: {e}')
    _finish(r, env)
    return 1 if r.failed else 0


def _export(r, client, sv, path):
    try:
        s = run_export(client, sv, default_filters(sv), path)
    except BisTrackError as e:
        # HTTP status and content type only (never the body), plus the short cause.
        st = getattr(e, 'http_status', None) or getattr(e, 'status', None)
        ct = getattr(e, 'content_type', None)
        r.check(f'SmartView {sv} export', False,
                f'{type(e).__name__}, HTTP {st if st is not None else "none"}, '
                f'content-type {ct or "none"}')
        r.out(f'- SmartView {sv} error: {e}')
        return None
    r.out(f'- {summary_line(s)}')
    r.out(f'- SmartView {sv} columns: {", ".join(s["column_names"])}')
    r.out(f'- SmartView {sv}: rows={s["rows"]}, first-page TotalCount={s["total_count"]}, '
          f'max TotalCount={s["max_total_count"]}, total_count_reliable={s["total_count_reliable"]}, '
          f'pages={s["pages"]}, last page rows={s["last_page_rows"]} of page size {s["page_size"]}')
    r.check(f'SmartView {sv} complete (last page short)', s['complete'],
            f'last page {s["last_page_rows"]} rows < page size {s["page_size"]}')
    return s


def _finish(r, env):
    r.out()
    r.out(f'**Result: {"FAIL" if r.failed else "PASS"}**')
    path = env.get('GITHUB_STEP_SUMMARY')
    if path:
        with open(path, 'a', encoding='utf-8') as f:
            f.write('\n'.join(r.lines) + '\n')


if __name__ == '__main__':
    sys.exit(main())
