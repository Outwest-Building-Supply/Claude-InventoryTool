"""Scheduled BisTrack pull of SmartView 894 (Session 3). Counts only.

Runs in GitHub Actions (.github/workflows/bistrack-scheduled-pull.yml):

    python3 scripts/scheduled_pull.py

Reuses bistrack/ as is: the read-only client, export.authenticate (user login,
including the BISTRACK_API_BASE_URL-holds-the-client-secret fallback) and
export.run_export (every page, or an error and no file).

The CSV goes to $RUNNER_TEMP (a fresh temp folder if it is not set), never
inside the repository, and is never uploaded. Prints and appends to
$GITHUB_STEP_SUMMARY exactly one line:

    SmartView 894 rows=N pages=P complete=PASS|FAIL

On an error it also prints the error type (and its message, which the client
keeps free of secrets, tokens and row data) to stderr.

Exit codes: 0 the pull is complete and has rows; 1 it failed, is incomplete,
or returned 0 rows.
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bistrack.client import BisTrackClient, BisTrackError, choose_base_url  # noqa: E402
from bistrack.export import authenticate, run_export  # noqa: E402
from bistrack.smartviews import default_filters  # noqa: E402

SMARTVIEW = 894


def result_line(rows, pages, ok):
    return f'SmartView {SMARTVIEW} rows={rows} pages={pages} complete={"PASS" if ok else "FAIL"}'


def pull(env):
    """Return (rows, pages, ok, error_text). Never raises on a BisTrack error."""
    out_dir = env.get('RUNNER_TEMP') or tempfile.mkdtemp(prefix='bistrack-')
    try:
        base, _source = choose_base_url(env.get('BISTRACK_API_BASE_URL', ''))
        client = BisTrackClient(base, timeout=float(env.get('BISTRACK_TIMEOUT', '60')))
        authenticate(client, 'user', env)
        s = run_export(client, SMARTVIEW, default_filters(SMARTVIEW),
                       os.path.join(out_dir, f'sv{SMARTVIEW}.csv'))
    except (BisTrackError, ValueError) as e:
        return 0, 0, False, f'{type(e).__name__}: {e}'
    ok = bool(s['complete']) and s['rows'] > 0
    err = None
    if not s['complete']:
        err = 'pull incomplete (last page was not short)'
    elif s['rows'] == 0:
        err = 'pull returned 0 rows'
    return s['rows'], s['pages'], ok, err


def main(env=None):
    env = os.environ if env is None else env
    rows, pages, ok, err = pull(env)
    line = result_line(rows, pages, ok)
    print(line)
    if err:
        print(f'ERROR: {err}', file=sys.stderr)
    summary = env.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
