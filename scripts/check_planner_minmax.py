#!/usr/bin/env python3
"""Compare the rebuilt planner min/max with a reference dump (counts only).

usage: python3 scripts/check_planner_minmax.py --html PATH --ref REF.json [--despiked]

--html: the planner page (planner.html). --ref: a JSON list of
{y, c, min, max, stock, abc, role, syn}, for example original/calc.js output
(calc.js dumps these fields, among others). --despiked: run despike() on the
page before computing (use it when the reference came from calc.js on
despike.py's output, as RULES.md 2.7 runs them; leave it off when the page
given is already despiked or the reference was made without despiking).

Prints counts only: rows compared, min / max / stock / abc / role / syn
mismatches, rows missing on either side. No item code, number per item, name
or dollar amount. Exit 1 on any mismatch or missing row, 2 if the page cannot
be read. Reads local files only (no network, Supabase or BisTrack).
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from planner import planner_minmax as PM  # noqa: E402

FIELDS = ('min', 'max', 'stock', 'abc', 'role', 'syn')


def _norm(field, v):
    if field in ('stock', 'syn'):
        return bool(v)
    if field in ('min', 'max'):
        if v is None:
            return None
        v = float(v)
        return int(v) if v.is_integer() else v
    return v or None


def compare(prows, ref):
    """Counts of differences between compute() rows and reference rows."""
    mine = {}
    for (yard, k), pr in prows.items():
        for p in [pr] + list(pr.dups):
            mine.setdefault((yard, k), []).append(p)
    theirs = {}
    for r in ref:
        theirs.setdefault((r.get('y'), PM.code_key(r.get('c'))), []).append(r)
    out = {'rows_compared': 0, **{f'{f}_mismatch': 0 for f in FIELDS},
           'missing_in_ref': 0, 'missing_in_compute': 0, 'duplicate_keys': 0}
    for key in sorted(set(mine) | set(theirs), key=str):
        a, b = mine.get(key, []), theirs.get(key, [])
        if len(a) > 1 or len(b) > 1:
            out['duplicate_keys'] += 1
        n = min(len(a), len(b))
        out['missing_in_ref'] += len(a) - n
        out['missing_in_compute'] += len(b) - n
        for p, r in zip(a, b):
            out['rows_compared'] += 1
            for f in FIELDS:
                if _norm(f, getattr(p, f)) != _norm(f, r.get(f)):
                    out[f'{f}_mismatch'] += 1
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--html', required=True)
    ap.add_argument('--ref', required=True)
    ap.add_argument('--despiked', action='store_true',
                    help='run despike() on the page first (reference made from despike.py output)')
    args = ap.parse_args(argv)
    try:
        page = PM.load_planner_page(args.html)
        if args.despiked:
            PM.despike(page.data)
        prows = PM.compute(page)
    except PM.PlannerPageError as e:
        print(f'cannot compute: {e}', file=sys.stderr)
        return 2
    with open(args.ref) as f:
        ref = json.load(f)
    out = compare(prows, ref)
    print(' '.join(f'{k}={v}' for k, v in out.items()))
    bad = sum(v for k, v in out.items() if k not in ('rows_compared', 'duplicate_keys'))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
