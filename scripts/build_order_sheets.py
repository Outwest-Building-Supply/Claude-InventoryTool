#!/usr/bin/env python3
"""Build the weekly buyer order sheets from a local JSON input into a folder.

usage: python3 scripts/build_order_sheets.py INPUT.json --out DIR [--run-date YYYY-MM-DD]
       [--no-bistrack-review] [--planner-html PATH [--planner-packs PACKS.json]]

INPUT.json is one of two shapes (both already on disk; this script makes no
network, Supabase or BisTrack call):

  fixture:  {"run_date", "source"?, "datasets": {name: rows}, "items": {code: {...}}}
            datasets in planner/sheet.py DATASETS shapes (e.g. tests/fixtures/order_sheets/).
  staging:  {"run_date", "supabase": {"latest_good_night": [...], "staging": {"893": [...], ...}},
             "items": {...}}  rows someone already fetched from Supabase. latest_good_night
            empty (the latest night did not pass): the planner refuses, nothing is written,
            exit 2 (same rule as planner.sheet.inputs_from_staging).

items: {code: {"description", "vendor", "category" (gen.py cat() key), "hub_group",
"unit_cost" (one cost for every yard), "unit_cost_by_yard" {yard: cost}, "abc",
"vendor_rule"}}. An item with no entry is routed to the Unrouted
review file, never guessed. Staging input only: a blank or missing description or vendor
is filled from the latest good night's SV 894 rows (Description, Main Supplier); an
explicit items value wins, and 894 rows that disagree for a code leave the field blank
(counted, not printed). 894 has no category, unit cost or ABC, so those are never filled (--planner-html fills them).
Fixture input: items are used as given.

SmartViews 907 and 908 (2026-12-17; staging input only, optional): "supabase" may also hold
"load_log" (rows of public.load_log). staging["907"] / staging["908"] are used only when the
night's load_log row for that view passed with the same row count; otherwise they are treated
as not loaded (today's behaviour). 908: its Customer PO = Y lines become the customer PO list
(error 4); without usable 908 rows the list stays "not given", as before. 907: product group
fields (product_group, group_l1..l3, product_type, special_zz, product_deleted, ...) are filled
after the 894 and planner.html fills (explicit input > 894 > planner.html > 907); the routing
'category' and 'hub_group' are never filled by that step. Then the SV 907 fallback routing
(planner/sheet.py fill_categories_from_sv907): an item still with no category gets the
category of its 907 Product Group only when every routed item in that group has the same
category (and hub_group); split and unknown groups stay on the Unrouted review file.
planner.html and explicit input stay the primary routing. One counts-only line each; no codes,
POs, names or quantities.

--planner-html PATH (optional): Max's planner page (planner.html), outside this repository.
It is despiked (original/despike.py logic) and the planner's own min/max is computed
(planner/planner_minmax.py, the page engine with its default settings, as original/calc.js
runs it). Items with no active override then use the planner min/max (RULES.md 1.6), and blank
item 'category' / 'hub_group' / 'abc_by_yard' / 'unit_cost_by_yard' (the page's cost per yard; a
missing, zero or conflicting cost stays blank and is counted) are filled from it (explicit input and SV 894
fills stay as they are; yards that disagree leave the field blank). One counts-only line is
printed; no item code, number per item, name or dollar amount.

--planner-packs PACKS.json (optional, with --planner-html): the page's shared Firestore
document config/packs ({"rows": {"<yard>|<CODE>": {"q": n}}}), exported to a file outside this
repository. A pack set there replaces the pack count for everyone (Max 2026-12-17), so it feeds
the planner min/max (planner/planner_minmax.py) and the PO pack where no pack_sizes row applies.
Empty by default. Lead-time and safety-stock overrides are per-browser settings and stay ignored.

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
from planner import planner_minmax as PM  # noqa: E402
from planner import rules as R  # noqa: E402
from planner import sheet as S  # noqa: E402


def inside_repo(path):
    p = os.path.realpath(os.path.abspath(path))
    root = os.path.realpath(ROOT)
    return p == root or p.startswith(root + os.sep)


def category_counts(items, planner_g=None):
    """Counts only: routing category vs SV 907 product group per item code,
    after the pure-group fallback (planner/sheet.py fill_categories_from_sv907),
    so 'only_907' items are those still with no category (Unrouted). planner_g: optional
    {CODE: set of planner.html product groups 'g'}; then 907's product group is
    compared with it as a vocabulary check (not used for anything)."""
    out = {'with_category': 0, 'with_907_group': 0, 'both': 0,
           'only_907_no_category_left_blank': 0, 'category_no_907_group': 0}
    if planner_g is not None:
        out.update({'907_vs_planner_g_same': 0, '907_vs_planner_g_differ': 0})
    for code, d in items.items():
        cat = str(d.get('category') or '').strip()
        grp = str(d.get('product_group') or '').strip()
        out['with_category'] += bool(cat)
        out['with_907_group'] += bool(grp)
        out['both'] += bool(cat and grp)
        out['only_907_no_category_left_blank'] += bool(grp and not cat)
        out['category_no_907_group'] += bool(cat and not grp)
        if planner_g is not None and grp:
            gs = planner_g.get(str(code).strip().upper())
            if gs:
                out['907_vs_planner_g_same' if gs == {grp} else '907_vs_planner_g_differ'] += 1
    return out


def load_inputs(data):
    if 'supabase' in data:
        sb = data['supabase'] or {}
        staging = {int(k): v for k, v in (sb.get('staging') or {}).items()}
        return S.inputs_from_staging(sb.get('latest_good_night') or [], staging,
                                     R.load_table('yards'), load_log=sb.get('load_log'))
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
    ap.add_argument('--planner-html', default=None,
                    help="Max's planner page (outside the repository): use its min/max and item "
                         'categories for items with no override')
    ap.add_argument('--planner-packs', default=None,
                    help="the planner's shared config/packs document as JSON (outside the "
                         'repository); needs --planner-html')
    args = ap.parse_args(argv)

    if inside_repo(args.out):
        print('refusing to write order sheets inside the repository; choose an --out folder '
              'outside it', file=sys.stderr)
        return 2
    if args.planner_html and inside_repo(args.planner_html):
        print('refusing to read planner.html from inside the repository (Outwest data does not go '
              'into git); keep it outside and pass that path', file=sys.stderr)
        return 2
    if args.planner_packs and not args.planner_html:
        print('--planner-packs needs --planner-html', file=sys.stderr)
        return 2
    if args.planner_packs and inside_repo(args.planner_packs):
        print('refusing to read the planner packs file from inside the repository; keep it '
              'outside and pass that path', file=sys.stderr)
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
    c908 = inputs.counts.get('sv908')
    if c908 is not None:
        print('SV 908 customer PO lines: ' + ', '.join(f'{k}={v}' for k, v in c908.items()))
    elif 'supabase' in data and ((data['supabase'] or {}).get('staging') or {}).get('908'):
        print('SV 908 customer PO lines: not used for this night (see the "data: SV 908" sheet '
              'flag); customer PO list not given, as before')
    if 'supabase' in data:
        sb = data['supabase'] or {}
        staging = {int(k): v for k, v in (sb.get('staging') or {}).items()}
        items, counts = S.items_from_sv894(sb.get('latest_good_night') or [], staging, items)
        print('SV 894 item details: ' + ', '.join(f'{k}={v}' for k, v in counts.items()))
    prows_g = None
    if args.planner_html:
        pack_report = {}
        try:
            page = PM.load_planner_page(args.planner_html)
            report = PM.despike(page.data)
            packs = None
            if args.planner_packs:
                with open(args.planner_packs) as f:
                    packs = PM.parse_packs(json.load(f), pack_report)
            prows = PM.compute(page, packs=packs, report=pack_report)
        except PM.PlannerPageError as e:
            print(f'planner.html not used: {e}. Nothing written.', file=sys.stderr)
            return 2
        codes = {}
        for name in ('stock', 'setup', 'sales_12m'):
            for r in inputs.datasets.get(name, []):
                codes.setdefault(PM.code_key(r.get('item')), r.get('item'))
        inputs = S.add_dataset(inputs, 'planner_minmax', PM.planner_dataset(prows, codes))
        prows_g = {}
        for (_y, k), pr in prows.items():
            for p in [pr] + list(pr.dups):
                if p.g:
                    prows_g.setdefault(k, set()).add(p.g)
        items, icounts = PM.items_from_planner(prows, items, codes)
        pc = PM.counts(prows, report)
        print(f"planner.html: planner_rows={pc['planner_rows']} stocked={pc['stocked']} "
              f"synthetic_hub_rows={pc['synthetic_hub_rows']} despiked_rows={pc['despiked_rows']} "
              f"items_given_category={icounts['category_filled']} "
              f"category_conflicts={icounts['category_conflict']} "
              f"hub_group_filled={icounts['hub_group_filled']} "
              f"hub_group_conflicts={icounts['hub_group_conflict']} "
              f"unit_cost_filled={icounts['cost_filled']} unit_cost_missing={icounts['cost_missing']} "
              f"unit_cost_conflicts={icounts['cost_conflict']} "
              f"unit_cost_hub_borrowed={icounts['cost_hub_borrowed']}")
        if args.planner_packs:
            print('planner packs (config/packs): ' + ', '.join(
                f'{k}={pack_report.get(k, 0)}' for k in
                ('packs_given', 'packs_ignored', 'pack_rows_changed', 'packs_unmatched')))
    if 'supabase' in data:
        sb = data['supabase'] or {}
        staging = {int(k): v for k, v in (sb.get('staging') or {}).items()}
        if staging.get(S.SV907):
            notes907 = []
            items, c907 = S.items_from_sv907(sb.get('latest_good_night') or [], staging, items,
                                             sb.get('load_log'), notes907)
            print('SV 907 product groups: ' + ', '.join(
                f'{k}={v}' for k, v in c907.items()
                if not (k.startswith(('filled_', 'conflict_')) and not v)) +
                f', notes={len(notes907)}')
            items, cfb = S.fill_categories_from_sv907(items)
            print('SV 907 category fallback: ' + ', '.join(f'{k}={v}' for k, v in cfb.items()))
            print('categories: ' + ', '.join(f'{k}={v}' for k, v in
                                             category_counts(items, prows_g).items()))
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
              f"check_lines={s['check_lines']} po_dollars={s['po_dollars']:.0f} "
              f"po_costed={s['po_lines_costed']} po_no_cost={s['po_lines_no_cost']}{blocked}")
    print('not on a sheet: ' + ', '.join(f'{k}={v}' for k, v in summ['not_on_sheets'].items()))
    print(f'{len(names)} order sheets in {args.out}')
    print(f'summary page: {html_name}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
