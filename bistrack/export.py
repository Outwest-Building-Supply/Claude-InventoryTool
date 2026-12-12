"""Export one SmartView to CSV, every page, or fail with no data.

    python3 -m bistrack.export --smartview 894 --out /tmp/sv894.csv
    python3 -m bistrack.export --smartview 894 --filter Branch= --filter Supplier= \
        --filter ProductCode= --out /tmp/sv894.csv --max-rows 200000 --auth user

Environment (never put these in files):
    BISTRACK_API_BASE_URL   used only if it is an https URL on the expected host;
                            otherwise the public Swagger base is used
    BISTRACK_API_USERNAME, BISTRACK_API_PASSWORD
    BISTRACK_CLIENT_SECRET  the client secret. If it is not set and
                            BISTRACK_API_BASE_URL is not a URL, that value is used
                            as the client secret (the first live run found the
                            client secret stored under that name). For --auth app,
                            BISTRACK_API_PASSWORD is the last fallback.

Prints one summary line (file name, SmartView, rows fetched, first-page
TotalCount, whether TotalCount was reliable, pages, columns, version). Never prints secrets, tokens or row data. Exits non-zero
with the error message on an incomplete or oversized pull or an auth failure.
The output file is written only after the whole pull succeeded, and never
inside this repository (Outwest data does not go into git).
"""
import argparse
import csv
import os
import sys

from . import __version__
from .client import (BisTrackClient, BisTrackError, choose_base_url, inspect_base_url)
from .smartviews import default_filters

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ExportError(BisTrackError):
    pass


def _inside_repo(path):
    p = os.path.realpath(os.path.abspath(path))
    root = os.path.realpath(REPO_ROOT)
    return p == root or p.startswith(root + os.sep)


def run_export(client, smartview_id, filters, out_path, max_rows=200000, page_size=500):
    """Pull every row, then write the CSV. Returns a summary dict (counts only)."""
    if _inside_repo(out_path):
        raise ExportError('refusing to write BisTrack data inside the repository; '
                          'choose an --out path outside it')
    result = client.run_smartview_all(smartview_id, filters, page_size=page_size, max_rows=max_rows)
    tmp = out_path + '.partial'
    try:
        with open(tmp, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(result.columns)
            w.writerows(result.rows)
        os.replace(tmp, out_path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return {'file': os.path.basename(out_path), 'smartview': smartview_id,
            'rows': len(result.rows), 'total_count': result.total_count,
            'max_total_count': result.max_total_count,
            'total_count_reliable': result.total_count_reliable,
            'pages': result.pages, 'page_size': result.page_size,
            'last_page_rows': result.last_page_rows, 'complete': result.complete,
            'columns': len(result.columns),
            'column_names': list(result.columns), 'seconds': result.seconds,
            'version': __version__}


def summary_line(s):
    return (f"export file={s['file']} smartview={s['smartview']} rows={s['rows']} "
            f"total_count={s['total_count']} total_count_reliable={s['total_count_reliable']} "
            f"pages={s['pages']} columns={s['columns']} "
            f"seconds={s['seconds']} version={s['version']}")


def parse_filters(items, smartview_id):
    """Defaults for the SmartView, overridden by --filter Name=Value."""
    filters = default_filters(smartview_id)
    for item in items or []:
        if '=' not in item:
            raise ExportError(f'--filter must be Name=Value (got a value without "=")')
        name, value = item.split('=', 1)
        if not name:
            raise ExportError('--filter name is empty')
        filters[name] = value
    return filters


def client_secret_from_env(env):
    """BISTRACK_CLIENT_SECRET, else the BISTRACK_API_BASE_URL value if it is not a URL
    (the first live run found the client secret stored under that name)."""
    secret = env.get('BISTRACK_CLIENT_SECRET') or ''
    if secret:
        return secret
    base_val = env.get('BISTRACK_API_BASE_URL') or ''
    info = inspect_base_url(base_val)
    return base_val.strip() if info['set'] and not info['is_url'] else ''


def authenticate(client, mode, env):
    """Authenticate with credentials from env. Raises AuthError/ExportError."""
    secret = client_secret_from_env(env)
    user = env.get('BISTRACK_API_USERNAME') or ''
    pw = env.get('BISTRACK_API_PASSWORD') or ''
    if mode == 'user':
        if not (secret and user and pw):
            raise ExportError('--auth user needs a client secret (BISTRACK_CLIENT_SECRET, or a '
                              'non-URL BISTRACK_API_BASE_URL), BISTRACK_API_USERNAME and '
                              'BISTRACK_API_PASSWORD set')
        return client.authenticate_user(secret, user, pw)
    if not (secret or pw):
        raise ExportError('--auth app needs BISTRACK_CLIENT_SECRET (or BISTRACK_API_PASSWORD) set')
    return client.authenticate_app(secret or pw)


def main(argv=None, env=None):
    env = os.environ if env is None else env
    ap = argparse.ArgumentParser(prog='python3 -m bistrack.export', description=__doc__.split('\n')[0])
    ap.add_argument('--smartview', type=int, required=True)
    ap.add_argument('--filter', action='append', default=[], metavar='NAME=VALUE')
    ap.add_argument('--out', required=True)
    ap.add_argument('--max-rows', type=int, default=200000)
    ap.add_argument('--page-size', type=int, default=500)
    ap.add_argument('--auth', choices=('app', 'user'), default='user')
    ap.add_argument('--timeout', type=float, default=60.0)
    args = ap.parse_args(argv)
    try:
        filters = parse_filters(args.filter, args.smartview)
        base, _source = choose_base_url(env.get('BISTRACK_API_BASE_URL', ''))
        client = BisTrackClient(base, timeout=args.timeout)
        authenticate(client, args.auth, env)
        s = run_export(client, args.smartview, filters, args.out,
                       max_rows=args.max_rows, page_size=args.page_size)
    except (BisTrackError, ValueError) as e:
        print(f'ERROR: {type(e).__name__}: {e}', file=sys.stderr)
        return 2
    print(summary_line(s))
    return 0


if __name__ == '__main__':
    sys.exit(main())
