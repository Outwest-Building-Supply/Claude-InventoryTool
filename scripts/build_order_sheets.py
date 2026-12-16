#!/usr/bin/env python3
"""Build the weekly buyer order sheets from a local JSON input into a folder.

usage: python3 scripts/build_order_sheets.py INPUT.json --out DIR [--run-date YYYY-MM-DD]
       [--no-bistrack-review]

INPUT.json is one of two shapes (both already on disk; this script makes no
network, Supabase or BisTrack call):

  fixture:  {"run_date", "source"?, "datasets": {name: rows}, "items": {code: {...}}}
            datasets in planner/sheet.py DATASETS shapes (e.g. tests/fixtures/order_sheets/).
  staging:  {"run_date", "supabase": {"latest_good_night": [...], "staging": {"893": [...], ...}},
             "items": {...}}  rows someone already fetched from Supabase. latest_good_night
            empty (the latest night did not pass): the planner refuses, nothing is written,
            exit 2 (same rule as planner.sheet.inputs_from_staging).

items: {code: {"description", "vendor", "category" (gen.py cat() key), "hub_group",
"unit_cost", "abc", "vendor_rule"}}. An item with no entry is routed to the Unrouted
review file, never guessed. Staging input only: a blank or missing description or vendor
is filled from the latest good night's SV 894 rows (Description, Main Supplier); an
explicit items value wins, and 894 rows that disagree for a code leave the field blank
(counted, not printed). 894 has no category, unit cost or ABC, so those are never filled.
Fixture input: items are used as given.

Writes one .xlsx per sheet (buyers, hub, colorists, unrouted review) into DIR and prints
one line per file (counts only). Also writes order_summary_<run_date>.html into DIR: one
static review page (planner/order_summary.py; inline CSS, no script, no external links). DIR must be outside this repository (Outwest data does
not go into git). No drafts.json, no email, nothing sent.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from planner import order_sheets as O  # noqa: E402
from planner import order_summary as OS  # noqa: E402
from planner import rules as R  # noqa: E402
from planner import sheet as S  # noqa: E402


def inside_repo(path):
    p = os.path.realpath(os.path.abspath(path))
    root = os.path.realpath(ROOT)
    return p == root or p.startswith(root + os.sep)


def load_inputs(data):
    if 'supabase' in data:
        sb = data['supabase'] or {}
        staging = {int(k): v for k, v in (sb.get('staging') or {}).items()}
        return S.inputs_from_staging(sb.get('latest_good_night') or [], staging,
                                     R.load_table('yards'))
    if 'datasets' in data:
        return S.inputs_from_fixture(data)
    raise ValueError('input has neither "datasets" (fixture) nor "supabase" (staging rows)')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('input')
    ap.add_argument('--out', required=True)
    ap.add_argument('--run-date', default=None)
    ap.add_argument('--no-bistrack-review', action='store_true',
                    help='do not list no-override items that SV 893 shows at or below its min')
    args = ap.parse_args(argv)

    if inside_repo(args.out):
        print('refusing to write order sheets inside the repository; choose an --out folder '
              'outside it', file=sys.stderr)
        return 2
    with open(args.input) as f:
        data = json.load(f)
    run_date = args.run_date or data.get('run_date')
    if not run_date:
        print('no run date: pass --run-date or put run_date in the input', file=sys.stderr)
        return 2
    inputs = load_inputs(data)
    if inputs.refusal:
        print(f'refused: {inputs.refusal}. Nothing written.', file=sys.stderr)
        return 2
    items = data.get('items') or {}
    if 'supabase' in data:
        sb = data['supabase'] or {}
        staging = {int(k): v for k, v in (sb.get('staging') or {}).items()}
        items, counts = S.items_from_sv894(sb.get('latest_good_night') or [], staging, items)
        print('SV 894 item details: ' + ', '.join(f'{k}={v}' for k, v in counts.items()))
    result = O.build_order_sheets(inputs, items, run_date,
                                  review_bistrack_below_min=not args.no_bistrack_review)
    names = O.write_sheets(result, args.out)
    html_name = f'order_summary_{result.run_date}.html'
    with open(os.path.join(args.out, html_name), 'w', encoding='utf-8') as f:
        f.write(OS.render_summary_html(result, sample=OS.is_sample(result)))
    summ = O.summary(result)
    for s in summ['sheets']:
        blocked = f" BLOCKED: {', '.join(s['blocked_sections'])}" if s['blocked_sections'] else ''
        print(f"{s['file']}: po_lines={s['po_lines']} transfer_lines={s['transfer_lines']} "
              f"check_lines={s['check_lines']} po_dollars={s['po_dollars']:.0f}{blocked}")
    print('not on a sheet: ' + ', '.join(f'{k}={v}' for k, v in summ['not_on_sheets'].items()))
    print(f'{len(names)} order sheets in {args.out}')
    print(f'summary page: {html_name}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
