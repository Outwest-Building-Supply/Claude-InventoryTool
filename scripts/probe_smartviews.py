"""Read-only probe of SmartViews 845, 893, 846, 847, 837, 866 (Session 4 design input).

Prints per SmartView: rows, pages, complete PASS/FAIL, and the column names
(schema only). Never prints row data, secrets or tokens. CSVs go to
$RUNNER_TEMP and are never uploaded. Always exits 0 so every view is tried.
"""
import csv
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bistrack.client import BisTrackClient, BisTrackError, choose_base_url  # noqa: E402
from bistrack.export import authenticate, run_export  # noqa: E402
from bistrack.smartviews import default_filters  # noqa: E402

VIEWS = (845, 893, 846, 847, 837, 866)


def main(env=None):
    env = os.environ if env is None else env
    out_dir = env.get('RUNNER_TEMP') or tempfile.mkdtemp(prefix='bistrack-')
    summary = env.get('GITHUB_STEP_SUMMARY')
    lines = []
    try:
        base, _ = choose_base_url(env.get('BISTRACK_API_BASE_URL', ''))
        client = BisTrackClient(base, timeout=float(env.get('BISTRACK_TIMEOUT', '60')))
        authenticate(client, 'user', env)
    except (BisTrackError, ValueError) as e:
        lines.append(f'login FAIL {type(e).__name__}')
        client = None
    if client:
        for sv in VIEWS:
            path = os.path.join(out_dir, f'sv{sv}.csv')
            try:
                s = run_export(client, sv, default_filters(sv), path)
                cols = []
                if os.path.exists(path):
                    with open(path, newline='', encoding='utf-8') as f:
                        cols = next(csv.reader(f), [])
                ok = 'PASS' if s['complete'] else 'FAIL'
                lines.append(f'SmartView {sv} rows={s["rows"]} pages={s["pages"]} complete={ok} columns={len(cols)}: {"|".join(cols)}')
            except (BisTrackError, ValueError) as e:
                lines.append(f'SmartView {sv} FAIL {type(e).__name__}: {e}')
    for line in lines:
        print(line)
    if summary:
        with open(summary, 'a', encoding='utf-8') as f:
            f.write('\n'.join('- ' + x for x in lines) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
