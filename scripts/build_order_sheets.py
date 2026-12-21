#!/usr/bin/env python3
"""Build the weekly buyer order sheets from a local JSON input into a folder.

usage: python3 scripts/build_order_sheets.py INPUT.json --out DIR [--run-date YYYY-MM-DD]
       [--no-bistrack-review] [--planner-html PATH] [--planner-packs PACKS.json]
       [--engine-config CONFIG.json] [--prior-data DATA.json] [--save-engine-config]
       [--no-rebuild] [--no-history-merges]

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

--planner-packs PACKS.json (optional, with --planner-html or the rebuilt min/max): the page's shared Firestore
document config/packs ({"rows": {"<yard>|<CODE>": {"q": n}}}), exported to a file outside this
repository. A pack set there replaces the pack count for everyone (Max 2026-12-17), so it feeds
the planner min/max (planner/planner_minmax.py) and the PO pack where no pack_sizes row applies.
Empty by default. Lead-time and safety-stock overrides are per-browser settings and stay ignored.

Planner min/max with no planner.html (2026-12-18, standalone; staging input only): when
--planner-html is not given and the latest good night's SV 782 / 785 / 786 are usable
(load_log passed, same row count), the planner data is rebuilt from them
(planner/rebuild_minmax_data.py: active, decided rules/history_merges.csv rows applied,
HM0002 / HM0003 left out; top group 'g' from --prior-data, else the SV 907 Group L1; leaf
group 'lg' from the SV 785 / 907 Product Group), despiked, and run through the same engine
(planner/planner_minmax.py) with a standalone engine config: rules tables and engine
defaults (engine_config_from_rules: hub yard from hub_items, bunk counts from pack_sizes
order_by bunk rows), overlaid by --engine-config CONFIG.json when given (a file kept outside
the repository, e.g. written once from planner.html with --save-engine-config). The hub
departments (which product groups are hub rows, so synthetic hub rows) come only from that
file: no rules table maps product groups to hub departments yet. Items then get category,
hub_group, abc_by_yard and unit_cost_by_yard from the rebuilt rows exactly as from
planner.html. The rebuilt data is written to planner_data_<run_date>.json in DIR (pass it as
--prior-data next time). --no-rebuild keeps the old behaviour (no planner min/max).
With --planner-html the page stays the min/max source (override); when 782 / 785 / 786 are
usable, a counts-only line compares the rebuilt min/max (with the page as template) with it.
--save-engine-config writes planner_engine_config.json into DIR (from planner.html when
given, else the config used).

History merges (2026-12-18): the active, decided rules/history_merges.csv rows are applied to
the 12-month sales before the sheets are built (planner/history.py; old-code sales at a yard
add to the new code's), so the transfer check, days left and suggested quantities read the
merged number. --no-history-merges turns that off. One counts-only line.

Writes one .xlsx per sheet (buyers, hub, colorists, unrouted review) into DIR and prints
one line per file (counts only). Also writes order_summary_<run_date>.html into DIR: one
static review page (planner/order_summary.py; inline CSS, no script, no external links). DIR must be outside this repository (Outwest data does
not go into git). No drafts.json, no email, nothing sent.
"""
import argparse
import json
import os
import sys
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from planner import order_sheets as O  # noqa: E402
from planner import order_summary as OS  # noqa: E402
from planner import planner_minmax as PM  # noqa: E402
from planner import rebuild_minmax_data as RB  # noqa: E402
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


def rebuild_planner_data(data, rules, run_date, prior_path=None):
    """(rebuilt planner data or None, report) from the staging input's SV 782 /
    785 / 786 for the latest good night (planner/rebuild_minmax_data.py).
    Active, decided history merges are applied; HM0002 / HM0003 left out."""
    sb = data.get('supabase') or {}
    lgn = sb.get('latest_good_night') or []
    if len(lgn) != 1 or lgn[0].get('status') != 'passed':
        return None, None
    staging = {int(k): v for k, v in (sb.get('staging') or {}).items()}
    prior = None
    if prior_path:
        with open(prior_path, encoding='utf-8') as f:
            prior = json.load(f)
    return RB.rebuild_from_staging(staging, lgn[0]['id'], sb.get('load_log'),
                                   history_merges=rules.get('history_merges', []),
                                   merge_exclude=S.UNDECIDED_MERGES, prior_data=prior,
                                   today=run_date)


def compare_minmax(a, b):
    """Counts only: rows of a (rebuilt) vs b (planner.html) by (yard, CODE)."""
    both = set(a) & set(b)
    same = sum(1 for k in both if (a[k].min, a[k].max) == (b[k].min, b[k].max))
    return {'rebuilt_rows': len(a), 'page_rows': len(b), 'overlap': len(both),
            'minmax_same': same, 'minmax_differ': len(both) - same,
            'rebuilt_synthetic': sum(1 for p in a.values() if p.syn),
            'page_synthetic': sum(1 for p in b.values() if p.syn)}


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
                         'repository)')
    ap.add_argument('--engine-config', default=None,
                    help='standalone engine config JSON (outside the repository): hub '
                         'departments, packs, lifts; overlays the rules-table config')
    ap.add_argument('--prior-data', default=None,
                    help='an earlier planner data JSON (planner_data_<date>.json, outside the '
                         'repository): top groups and lead-time fallback for the rebuild')
    ap.add_argument('--save-engine-config', action='store_true',
                    help='write planner_engine_config.json into --out')
    ap.add_argument('--no-rebuild', action='store_true',
                    help='do not rebuild the planner min/max from SV 782/785/786')
    ap.add_argument('--no-history-merges', action='store_true',
                    help='do not apply rules/history_merges.csv to 12-month sales')
    args = ap.parse_args(argv)

    if inside_repo(args.out):
        print('refusing to write order sheets inside the repository; choose an --out folder '
              'outside it', file=sys.stderr)
        return 2
    if args.planner_html and inside_repo(args.planner_html):
        print('refusing to read planner.html from inside the repository (Outwest data does not go '
              'into git); keep it outside and pass that path', file=sys.stderr)
        return 2
    for flag, path in (('planner packs file', args.planner_packs),
                       ('engine config', args.engine_config), ('prior data', args.prior_data)):
        if path and inside_repo(path):
            print(f'refusing to read the {flag} from inside the repository (Outwest data does '
                  f'not go into git); keep it outside and pass that path', file=sys.stderr)
            return 2
    with open(args.input) as f:
        data = json.load(f)
    if args.planner_packs and not args.planner_html and ('supabase' not in data or args.no_rebuild):
        print('--planner-packs needs --planner-html (or a staging input whose min/max is rebuilt)',
              file=sys.stderr)
        return 2
    return run_pipeline(data, args.out, args.run_date, planner_html=args.planner_html,
                        planner_packs=args.planner_packs, engine_config=args.engine_config,
                        prior_data=args.prior_data, save_engine_config=args.save_engine_config,
                        no_rebuild=args.no_rebuild, no_history_merges=args.no_history_merges,
                        no_bistrack_review=args.no_bistrack_review).code


@dataclass
class PipelineRun:
    """What run_pipeline() built. code: 0 built, 2 refused or not built (nothing
    useful written). files: names written into the out folder."""
    code: int
    run_date: str = None
    result: object = None          # planner.order_sheets.OrderSheets
    inputs: object = None          # planner.sheet inputs (with planner_minmax when built)
    items: dict = None
    prows: dict = None             # {(yard, CODE): PlannerRow} or None
    minmax_label: str = None       # 'planner.html' / 'rebuilt min/max (no planner.html)' / None
    files: list = field(default_factory=list)


def _stderr(msg):
    print(msg, file=sys.stderr)


def run_pipeline(data, out, run_date=None, *, planner_html=None, planner_packs=None,
                 engine_config=None, prior_data=None, save_engine_config=False, no_rebuild=False,
                 no_history_merges=False, no_bistrack_review=False, log=print, err=_stderr):
    """The whole build (PR #31 standalone pipeline) for an input already read:
    inputs, item fills, planner min/max (planner.html or rebuilt from SV
    782/785/786), order sheets, .xlsx files and the summary page into `out`.
    engine_config: a file path or an already-parsed dict (never logged).
    log / err: where the lines go (scripts/nightly_publish.py keeps them quiet:
    some name files or dollars). Path checks (outside the repository) are the
    caller's job. Returns a PipelineRun."""
    run_date = run_date or data.get('run_date')
    if not run_date:
        err('no run date: pass --run-date or put run_date in the input')
        return PipelineRun(2)
    inputs = load_inputs(data)
    if inputs.refusal:
        err(f'refused: {inputs.refusal}. Nothing written.')
        return PipelineRun(2, run_date)
    files = []
    items = data.get('items') or {}
    c908 = inputs.counts.get('sv908')
    if c908 is not None:
        log('SV 908 customer PO lines: ' + ', '.join(f'{k}={v}' for k, v in c908.items()))
    elif 'supabase' in data and ((data['supabase'] or {}).get('staging') or {}).get('908'):
        log('SV 908 customer PO lines: not used for this night (see the "data: SV 908" sheet '
            'flag); customer PO list not given, as before')
    if 'supabase' in data:
        sb = data['supabase'] or {}
        staging = {int(k): v for k, v in (sb.get('staging') or {}).items()}
        items, counts = S.items_from_sv894(sb.get('latest_good_night') or [], staging, items)
        log('SV 894 item details: ' + ', '.join(f'{k}={v}' for k, v in counts.items()))
    rules = S.load_rules()
    prows_g = None
    pack_report = {}
    packs = None
    prows, label, cfg = None, None, None
    guard_rows = []
    try:
        if planner_packs:
            with open(planner_packs) as f:
                packs = PM.parse_packs(json.load(f), pack_report)
        page = PM.load_planner_page(planner_html) if planner_html else None
        rebuilt, rb_report = (None, None)
        if 'supabase' in data and not no_rebuild:
            rebuilt, rb_report = rebuild_planner_data(data, rules, run_date, prior_data)
        if page is not None:
            cfg = PM.engine_config_from_page(page)
            if rebuilt is not None:
                cmp_page = PM.page_with_data(json.loads(json.dumps(rebuilt)), template=page)
                PM.despike(cmp_page.data)
                rb_rows = PM.compute(cmp_page, packs=packs)
            report = PM.despike(page.data)
            prows = PM.compute(page, packs=packs, report=pack_report)
            guard_rows = page.data.get('rows') or []
            label = 'planner.html'
            if rebuilt is not None:
                log('rebuilt vs planner.html: ' + ', '.join(
                    f'{k}={v}' for k, v in compare_minmax(rb_rows, prows).items()))
        elif rebuilt is not None:
            cfg_report = {}
            cfg = PM.engine_config_from_rules(rules, cfg_report)
            if engine_config is not None:
                extra = (PM.load_engine_config(engine_config) if isinstance(engine_config, str)
                         else PM.validate_engine_config(engine_config))
                cfg = PM.merge_engine_config(cfg, extra)
            spage = PM.page_with_data(rebuilt, config=cfg)
            report = PM.despike(spage.data)
            prows = PM.compute(spage, packs=packs, report=pack_report)
            guard_rows = spage.data.get('rows') or []
            label = 'rebuilt min/max (no planner.html)'
            os.makedirs(out, exist_ok=True)
            name = f'planner_data_{run_date}.json'
            with open(os.path.join(out, name), 'w') as f:
                json.dump(rebuilt, f)
            files.append(name)
            log('engine config: ' + ', '.join(
                [f'source={"rules+file" if engine_config is not None else "rules"}',
                 f"hub_departments={len(cfg.get('hub_leaf') or {})}",
                 f"bunk={len(cfg.get('bunk') or {})}", f"box={len(cfg.get('box') or {})}",
                 f"lift={len(cfg.get('lift') or {})}"] +
                [f'{k}={v}' for k, v in cfg_report.items()]))
            if not cfg.get('hub_leaf'):
                log('engine config: no hub departments (no rules table maps product groups to '
                    'them; pass --engine-config); no synthetic hub rows built')
        elif rb_report is not None and not no_rebuild:
            log('rebuild: SV 782/785/786 not usable for this night ('
                + ', '.join(f"{sv}={'ready' if v['ready'] else 'not ready'}"
                            for sv, v in sorted(rb_report['views'].items()))
                + '); no planner min/max')
        if save_engine_config and cfg is not None:
            os.makedirs(out, exist_ok=True)
            with open(os.path.join(out, 'planner_engine_config.json'), 'w') as f:
                json.dump(cfg, f, sort_keys=True)
            files.append('planner_engine_config.json')
            log('engine config written: planner_engine_config.json')
    except PM.PlannerPageError as e:
        err(f'planner min/max not used: {e}. Nothing written.')
        return PipelineRun(2, run_date, files=files)
    if prows is not None:
        # PR #40: items stocked at one yard (hub_items stocked_at_one_yard, e.g.
        # HB0048 / HB0049) stay 0/0 at the hub whatever its history says.
        guard_report = {}
        PM.apply_one_yard_guard(prows, rules, PM.suppliers_by_code(guard_rows, items),
                                (cfg or {}).get('hub') or PM.DEFAULT_HUB, guard_report)
        log('one-yard stocking guard: ' + ', '.join(f'{k}={v}' for k, v in guard_report.items()))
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
        log(f"{label}: planner_rows={pc['planner_rows']} stocked={pc['stocked']} "
            f"synthetic_hub_rows={pc['synthetic_hub_rows']} despiked_rows={pc['despiked_rows']} "
            f"categories={len({p.category for pr in prows.values() for p in [pr] + pr.dups})} "
            f"items_given_category={icounts['category_filled']} "
            f"category_conflicts={icounts['category_conflict']} "
            f"hub_group_filled={icounts['hub_group_filled']} "
            f"hub_group_conflicts={icounts['hub_group_conflict']} "
            f"abc_filled={icounts['abc_filled']} "
            f"unit_cost_filled={icounts['cost_filled']} unit_cost_missing={icounts['cost_missing']} "
            f"unit_cost_conflicts={icounts['cost_conflict']} "
            f"unit_cost_hub_borrowed={icounts['cost_hub_borrowed']}")
        if planner_packs:
            log('planner packs (config/packs): ' + ', '.join(
                f'{k}={pack_report.get(k, 0)}' for k in
                ('packs_given', 'packs_ignored', 'pack_rows_changed', 'packs_unmatched')))
    if 'supabase' in data:
        sb = data['supabase'] or {}
        staging = {int(k): v for k, v in (sb.get('staging') or {}).items()}
        if staging.get(S.SV907):
            notes907 = []
            items, c907 = S.items_from_sv907(sb.get('latest_good_night') or [], staging, items,
                                             sb.get('load_log'), notes907)
            log('SV 907 product groups: ' + ', '.join(
                f'{k}={v}' for k, v in c907.items()
                if not (k.startswith(('filled_', 'conflict_')) and not v)) +
                f', notes={len(notes907)}')
            items, cfb = S.fill_categories_from_sv907(items)
            log('SV 907 category fallback: ' + ', '.join(f'{k}={v}' for k, v in cfb.items()))
            log('categories: ' + ', '.join(f'{k}={v}' for k, v in
                                           category_counts(items, prows_g).items()))
    result = O.build_order_sheets(inputs, items, run_date, rules=rules,
                                  review_bistrack_below_min=not no_bistrack_review,
                                  apply_history=not no_history_merges)
    if result.history:
        log('history merges: ' + ', '.join(f'{k}={v}' for k, v in result.history.items()))
    names = O.write_sheets(result, out)
    html_name = f'order_summary_{result.run_date}.html'
    with open(os.path.join(out, html_name), 'w', encoding='utf-8') as f:
        f.write(OS.render_summary_html(result, sample=OS.is_sample(result)))
    files = list(names) + [html_name] + files
    summ = O.summary(result)
    for s in summ['sheets']:
        blocked = f" BLOCKED: {', '.join(s['blocked_sections'])}" if s['blocked_sections'] else ''
        log(f"{s['file']}: po_lines={s['po_lines']} transfer_lines={s['transfer_lines']} "
            f"check_lines={s['check_lines']} hold_lines={s['hold_lines']} "
            f"po_dollars={s['po_dollars']:.0f} "
            f"po_costed={s['po_lines_costed']} po_no_cost={s['po_lines_no_cost']}{blocked}")
    log('not on a sheet: ' + ', '.join(f'{k}={v}' for k, v in summ['not_on_sheets'].items()))
    log(f'{len(names)} order sheets in {out}')
    log(f'summary page: {html_name}')
    return PipelineRun(0, run_date, result, inputs, items, prows, label, files)

if __name__ == '__main__':
    sys.exit(main())
