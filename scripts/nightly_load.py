"""Nightly BisTrack load into Supabase (Session 4). Counts only.

Runs in GitHub Actions (.github/workflows/bistrack-nightly-load.yml):

    python3 scripts/nightly_load.py                     # real load (schedule)
    python3 scripts/nightly_load.py --dry-run           # pull and count, write nothing
    python3 scripts/nightly_load.py --simulate-failure  # force one view to fail

What a real run does:
1. Inserts a load_night row with status 'running' (this also finds out whether
   the tables exist; if not it prints "tables missing, skipping load").
2. Logs in to BisTrack (read-only client in bistrack/) and pulls each SmartView
   in SMARTVIEWS with export.run_export into $RUNNER_TEMP (every page or an error).
3. For each view that pulled complete with rows, inserts the rows into
   bistrack_sv<ID> in batches (night_id, row_num, data jsonb keyed by header).
4. Inserts one load_log row per view (counts, pass/fail, error without data).
5. Sets the night to 'passed' only if every view in SMARTVIEWS pulled complete
   with >0 rows and every insert succeeded; otherwise 'failed'. A view that
   returns JSON null (filters not confirmed, like 845) is a failed pull, so the
   night fails.

Optional views (OPTIONAL_SMARTVIEWS: 907 and 908, added 2026-12-17) are pulled
after the six and never decide the night:
- Table missing (migration 20261217000000_sv907_sv908 not applied yet): the
  first insert gets PGRST205 / 42P01; the line says "sv907 table missing,
  skipped", no load_log row is written (the old load_log check would refuse
  907/908 anyway) and the night is decided by the six alone.
- Pull or insert failed with the table present: a load_log row with status
  'fail' (when the insert of that row works), an error line, and the night is
  NOT failed. Rows inserted before a failed batch may stay (nothing is ever
  deleted), so the planner uses an optional view's rows only when its load_log
  row for that night passed and its row_count equals the rows it reads
  (planner/sheet.py optional_view_rows); otherwise it treats the dataset as
  missing for that night, which is today's behaviour.

The planner reads public.latest_good_night and refuses to run when it is empty
(the latest night is running or failed). See the migration
supabase/migrations/20261212000000_nightly_load.sql.

Supabase is called through its REST API (PostgREST) with urllib: POST to insert,
PATCH load_night by id to finish. Nothing is ever deleted. The loader only talks
to the SUPABASE_URL host.

Environment (never put these in files):
    SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY   (not needed with --dry-run)
    BISTRACK_API_BASE_URL, BISTRACK_API_USERNAME, BISTRACK_API_PASSWORD,
    BISTRACK_CLIENT_SECRET (optional; see bistrack/export.py)
    GITHUB_EVENT_NAME, GITHUB_RUN_ID, RUNNER_TEMP, GITHUB_STEP_SUMMARY (Actions)

Output: one line per SmartView and one line for the night, to stdout and the
job summary. Error lines go to stderr. Never prints secret values, tokens, URLs
or row data. Supabase errors are reported as HTTP status and PostgREST/Postgres
error code only (an error body can quote a failing row).

Exit codes: 0 the night passed (or a dry run where every pull passed);
1 the night failed, or setup failed; tables missing exits 1 only on a
scheduled run, 0 otherwise (nothing to load into yet).
"""
import argparse
import csv
import datetime
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bistrack.client import BisTrackClient, BisTrackError, choose_base_url  # noqa: E402
from bistrack.export import authenticate, run_export  # noqa: E402
from bistrack.smartviews import default_filters  # noqa: E402

# Order of the nightly pulls. Every one must pass for the night to pass.
SMARTVIEWS = (893, 894, 846, 847, 837, 866)
# Pulled after SMARTVIEWS; their result never changes the night's pass/fail
# (module docstring). 907 product groups, 908 open customer PO lines.
OPTIONAL_SMARTVIEWS = (907, 908, 782, 785, 786)
# The view --simulate-failure forces to fail (no BisTrack call is made for it).
SIMULATED_FAILURE_VIEW = 866
BATCH_SIZE = 500
TABLES_MISSING_MSG = 'tables missing, skipping load'
# load_view() result when an optional view's staging table does not exist.
TABLE_MISSING = object()

_LOCAL_TEST_HOSTS = ('127.0.0.1', 'localhost')
_SAFE_CODE = re.compile(r'^[A-Za-z0-9_]{1,12}$')


def table_for(smartview_id):
    return f'bistrack_sv{smartview_id}'


class SupabaseError(Exception):
    """A PostgREST call failed. Message holds the HTTP status and error code only."""

    def __init__(self, message, status=None, code=None):
        super().__init__(message)
        self.status = status
        self.code = code


class TablesMissingError(SupabaseError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class SupabaseRest:
    """Minimal PostgREST writer: insert rows, update load_night. Never deletes."""

    def __init__(self, url, key, timeout=60.0):
        p = urllib.parse.urlsplit(url or '')
        local = p.scheme == 'http' and p.hostname in _LOCAL_TEST_HOSTS
        if not ((p.scheme == 'https' or local) and p.hostname and not p.username
                and not p.password and not p.query and not p.fragment):
            raise ValueError('SUPABASE_URL must be an https URL (value not shown)')
        if not key:
            raise ValueError('SUPABASE_SERVICE_ROLE_KEY is not set')
        self._base = url.rstrip('/') + '/rest/v1'
        self.__key = key
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirect)
        self.request_count = 0

    def __repr__(self):
        return 'SupabaseRest()'

    def _headers(self, prefer):
        h = {'apikey': self.__key, 'Content-Type': 'application/json',
             'Accept': 'application/json', 'Prefer': prefer}
        # Legacy service_role keys are JWTs and go in Authorization too. New
        # sb_secret_ keys are not JWTs and must only be sent as apikey.
        if self.__key.startswith('eyJ'):
            h['Authorization'] = 'Bearer ' + self.__key
        return h

    def _call(self, method, table, body, query='', prefer='return=minimal', label=None):
        if method not in ('POST', 'PATCH'):
            raise ValueError('only POST and PATCH are used')
        label = label or f'{method} {table}'
        url = f'{self._base}/{table}' + (f'?{query}' if query else '')
        data = json.dumps(body, separators=(',', ':')).encode('utf-8')
        req = urllib.request.Request(url, data=data, headers=self._headers(prefer), method=method)
        self.request_count += 1
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            code = None
            try:
                payload = json.loads(e.read().decode('utf-8'))
                c = payload.get('code') if isinstance(payload, dict) else None
                code = c if isinstance(c, str) and _SAFE_CODE.match(c) else None
            except Exception:  # body is never shown, whatever it holds
                pass
            finally:
                e.close()
            msg = f'{label}: HTTP {e.code}' + (f', code {code}' if code else '')
            if code in ('PGRST205', '42P01') or (e.code == 404 and code in (None, 'PGRST205')):
                raise TablesMissingError(msg, e.code, code) from None
            raise SupabaseError(msg, e.code, code) from None
        except (urllib.error.URLError, OSError) as e:
            reason = getattr(e, 'reason', e)
            raise SupabaseError(f'{label}: connection failed ({type(reason).__name__})') from None

    def insert(self, table, rows, returning=False):
        status, raw = self._call('POST', table, rows,
                                 prefer='return=representation' if returning else 'return=minimal')
        if returning:
            try:
                return json.loads(raw.decode('utf-8'))
            except (ValueError, UnicodeDecodeError):
                raise SupabaseError(f'POST {table}: HTTP {status}, response is not JSON') from None
        return None

    def update_by_id(self, table, row_id, values):
        self._call('PATCH', table, values, query=f'id=eq.{int(row_id)}', label=f'PATCH {table}')


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def read_csv(path):
    """Return (header, rows) of an export CSV written by run_export."""
    with open(path, newline='', encoding='utf-8') as f:
        r = csv.reader(f)
        header = next(r, None) or []
        rows = list(r)
    return header, rows


def pull_view(client, sv, out_dir):
    """Pull one view. Returns a result dict; never raises on a BisTrack error."""
    res = {'smartview': sv, 'rows': 0, 'total_count': None, 'pages': 0, 'complete': False,
           'columns': None, 'data': None, 'error': None}
    try:
        path = os.path.join(out_dir, f'sv{sv}.csv')
        s = run_export(client, sv, default_filters(sv), path)
        header, rows = read_csv(path)
    except (BisTrackError, ValueError, OSError) as e:
        res['error'] = f'{type(e).__name__}: {e}'
        return res
    res.update(rows=s['rows'], total_count=s['total_count'], pages=s['pages'],
               complete=bool(s['complete']), columns=list(header))
    if len(rows) != s['rows']:
        res['error'] = f'CSV read back {len(rows)} rows, pulled {s["rows"]}'
    elif len(set(header)) != len(header):
        res['error'] = 'duplicate column names (cannot key rows by header)'
    elif not s['complete']:
        res['error'] = 'pull incomplete (last page was not short)'
    elif s['rows'] == 0:
        res['error'] = 'pull returned 0 rows'
    else:
        res['data'] = rows
    return res


def view_line(r):
    line = (f"SmartView {r['smartview']} rows={r['rows']} pages={r['pages']} "
            f"complete={'PASS' if r['complete'] and r['rows'] > 0 else 'FAIL'} ")
    if r.get('skipped'):
        return line + f"load=SKIPPED (sv{r['smartview']} table missing, skipped; optional view)"
    line += f"load={'PASS' if r['ok'] else 'FAIL'}"
    if r.get('optional') and not r['ok']:
        line += ' (optional view: the night is not failed)'
    return line


def load_view(db, night_id, r, optional=False):
    """Insert the view's rows in batches. Returns an error string or None;
    TABLE_MISSING for an optional view whose staging table does not exist."""
    header = r['columns']
    table = table_for(r['smartview'])
    rows = r['data']
    for start in range(0, len(rows), BATCH_SIZE):
        batch = [{'night_id': night_id, 'row_num': start + i + 1,
                  'data': dict(zip(header, row))}
                 for i, row in enumerate(rows[start:start + BATCH_SIZE])]
        try:
            db.insert(table, batch)
        except TablesMissingError as e:
            if optional and start == 0:
                return TABLE_MISSING
            return f'{type(e).__name__}: {e} (batch starting at row {start + 1})'
        except SupabaseError as e:
            return f'{type(e).__name__}: {e} (batch starting at row {start + 1})'
    return None


def run(args, env, out):
    """Returns the exit code. `out` collects lines for stdout and the job summary."""
    event = env.get('GITHUB_EVENT_NAME', '')
    dry_run = args.dry_run or event == 'pull_request'  # pull requests never write
    db = None
    night_id = None

    if not dry_run:
        try:
            db = SupabaseRest(env.get('SUPABASE_URL', ''), env.get('SUPABASE_SERVICE_ROLE_KEY', ''))
            rec = db.insert('load_night', [{'status': 'running',
                                            'github_run_id': env.get('GITHUB_RUN_ID') or None}],
                            returning=True)
            night_id = int(rec[0]['id'])
        except TablesMissingError as e:
            out.append(TABLES_MISSING_MSG)
            print(f'ERROR: {e} (migration 20261212000000_nightly_load not applied?)', file=sys.stderr)
            return 1 if event == 'schedule' else 0
        except (SupabaseError, ValueError, KeyError, IndexError, TypeError) as e:
            out.append('Night status=failed (could not start the night in Supabase)')
            print(f'ERROR: {type(e).__name__}: {e}', file=sys.stderr)
            return 1

    out_dir = env.get('RUNNER_TEMP') or tempfile.mkdtemp(prefix='bistrack-')
    client = None
    login_error = None
    try:
        base, _source = choose_base_url(env.get('BISTRACK_API_BASE_URL', ''))
        client = BisTrackClient(base, timeout=float(env.get('BISTRACK_TIMEOUT', '60')))
        authenticate(client, 'user', env)
    except (BisTrackError, ValueError) as e:
        login_error = f'login failed: {type(e).__name__}: {e}'

    results = []
    for sv in SMARTVIEWS + OPTIONAL_SMARTVIEWS:
        optional = sv in OPTIONAL_SMARTVIEWS
        if args.simulate_failure and sv == SIMULATED_FAILURE_VIEW:
            r = {'smartview': sv, 'rows': 0, 'total_count': None, 'pages': 0, 'complete': False,
                 'columns': None, 'data': None, 'error': 'simulated failure (--simulate-failure)'}
        elif login_error:
            r = {'smartview': sv, 'rows': 0, 'total_count': None, 'pages': 0, 'complete': False,
                 'columns': None, 'data': None, 'error': login_error}
        else:
            r = pull_view(client, sv, out_dir)
        r['optional'] = optional
        if r['error'] is None and db is not None:
            r['error'] = load_view(db, night_id, r, optional)
            if r['error'] is TABLE_MISSING:
                r['error'], r['skipped'] = None, True
        r['data'] = None  # row data is not kept past the insert
        if db is not None and not r.get('skipped'):
            log = {'night_id': night_id, 'smartview_id': sv, 'pulled_at': _now(),
                   'row_count': r['rows'], 'total_count': r['total_count'], 'pages': r['pages'],
                   'complete': r['complete'], 'column_names': r['columns'],
                   'status': 'pass' if r['error'] is None else 'fail', 'error': r['error']}
            try:
                db.insert('load_log', [log])
            except SupabaseError as e:
                r['error'] = (r['error'] + '; ' if r['error'] else '') + f'load_log: {e}'
        r['ok'] = r['error'] is None
        results.append(r)
        out.append(view_line(r))
        if r['error']:
            kind = 'WARNING' if optional else 'ERROR'
            extra = ' (optional view: the night is not failed)' if optional else ''
            print(f"{kind}: SmartView {sv}: {r['error']}{extra}", file=sys.stderr)

    required = [r for r in results if not r['optional']]
    passed = all(r['ok'] for r in required)
    failed_views = [str(r['smartview']) for r in required if not r['ok']]
    note = (f'{len(required)} of {len(required)} views passed' if passed
            else f"{len(required) - len(failed_views)} of {len(required)} views passed; "
                 f"failed: {', '.join(failed_views)}")
    opt = [f"{r['smartview']} " + ('skipped (table missing)' if r.get('skipped')
                                   else 'passed' if r['ok'] else 'failed')
           for r in results if r['optional']]
    if opt:
        note += '; optional (not counted): ' + ', '.join(opt)
    if args.simulate_failure:
        note += ' (simulated failure run)'
    if dry_run:
        out.append(f"Night status={'passed' if passed else 'failed'} (dry run: nothing written to Supabase); {note}")
        return 0 if passed else 1
    try:
        db.update_by_id('load_night', night_id, {'status': 'passed' if passed else 'failed',
                                                  'finished_at': _now(), 'note': note})
    except SupabaseError as e:
        out.append(f'Night {night_id} status=running (could not finish the night: not passed); {note}')
        print(f'ERROR: {e}', file=sys.stderr)
        return 1
    out.append(f"Night {night_id} status={'passed' if passed else 'failed'}; {note}")
    return 0 if passed else 1


def main(argv=None, env=None):
    env = os.environ if env is None else env
    ap = argparse.ArgumentParser(prog='python3 scripts/nightly_load.py',
                                 description=__doc__.split('\n')[0])
    ap.add_argument('--dry-run', action='store_true',
                    help='pull and count every view; write nothing to Supabase')
    ap.add_argument('--simulate-failure', action='store_true',
                    help=f'force SmartView {SIMULATED_FAILURE_VIEW} to fail so the night is marked failed')
    args = ap.parse_args(argv)
    out = []
    code = run(args, env, out)
    for line in out:
        print(line)
    summary = env.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as f:
            f.write('\n'.join(out) + '\n')
    return code


if __name__ == '__main__':
    sys.exit(main())
