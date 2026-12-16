"""TEMPORARY read-only analysis (PR #19 follow-up): what does the 10% PO band cost?

Pulls SmartViews 894, 846, 837, 866 read-only (CSVs in $RUNNER_TEMP, never
uploaded), runs planner/suggest.py for every active min/max override as a PO
line, and prints AGGREGATES ONLY: counts and dollar totals. Never prints row
data, item costs, customer names, item codes or secrets. Not for merge.
"""
import csv
import datetime
import math
import os
import sys
import tempfile
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bistrack.client import BisTrackClient, BisTrackError, choose_base_url  # noqa: E402
from bistrack.export import authenticate, run_export  # noqa: E402
from bistrack.smartviews import default_filters  # noqa: E402
from planner import rules as R  # noqa: E402
from planner import suggest as S  # noqa: E402
from planner.sheet import SV_COLUMNS, _branch_key, _map_row, load_rules  # noqa: E402

EXACT = ('nearest_full_pallet_min_1', 'whole_truck_nearest_min_1', 'cap_per_order')
OUT = []


def say(line=''):
    OUT.append(line)
    print(line)


def money(x):
    return f'$' + f'{x:,.0f}'


def num(v):
    if v is None:
        return None
    t = str(v).replace('$', '').replace(',', '').strip()
    if not t:
        return None
    try:
        return float(t)
    except ValueError:
        return None


def parse_date(v):
    t = (v or '').strip()
    for fmt in ('%Y-%m-%dT%H:%M:%S', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d', '%m/%d/%Y %H:%M:%S',
                '%m/%d/%Y %I:%M:%S %p', '%m/%d/%Y', '%d/%m/%Y %H:%M:%S', '%d/%m/%Y'):
        try:
            return datetime.datetime.strptime(t[:19] if 'T' in t else t, fmt)
        except ValueError:
            continue
    return None


def read(path):
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def mapped(sv, rows, yards):
    active = [y for y in yards if R.is_active(y)]
    by_code = {str(y['yard_code']).strip(): y['yard'] for y in active}
    by_branch = {_branch_key(y.get('branch_id')): y['yard'] for y in active if _branch_key(y.get('branch_id'))}
    out, notes = {}, []
    for dataset, cols in SV_COLUMNS[sv]:
        out[dataset] = [r for r in (_map_row(d, cols, by_code, by_branch, sv, i, notes)
                                    for i, d in enumerate(rows)) if r is not None]
    return out, len(notes), by_code, by_branch


def main(env=None):
    env = os.environ if env is None else env
    tmp = env.get('RUNNER_TEMP') or tempfile.mkdtemp(prefix='bistrack-')
    base, _ = choose_base_url(env.get('BISTRACK_API_BASE_URL', ''))
    client = BisTrackClient(base, timeout=float(env.get('BISTRACK_TIMEOUT', '90')))
    authenticate(client, 'user', env)
    raw = {}
    for sv in (894, 846, 837, 866):
        path = os.path.join(tmp, f'sv{sv}.csv')
        s = run_export(client, sv, default_filters(sv), path)
        raw[sv] = read(path) if os.path.exists(path) else []
        say(f'SV {sv}: rows={s["rows"]} complete={"PASS" if s["complete"] else "FAIL"}')
        if sv == 894 and raw[sv]:
            say(f'SV 894 columns: {"|".join(raw[sv][0].keys())}')

    rules = load_rules()
    yards = rules['yards']
    data, dropped = {}, {}
    for sv in (894, 846, 837):
        d, n, by_code, by_branch = mapped(sv, raw[sv], yards)
        data.update(d)
        dropped[sv] = n
    say(f'rows not mapped (unknown yard / bad number): {dropped}')

    # Descriptions (pack rules can match on description).
    desc = {}
    for sv, ycol in ((866, 'Branch Code'), (846, None)):
        for r in raw[sv]:
            it = (r.get('Product Code') or '').strip()
            if it and r.get('Description'):
                desc.setdefault(it, r['Description'].strip())
    if raw[894] and 'Description' in raw[894][0]:
        for r in raw[894]:
            it = (r.get('Product Code') or '').strip()
            if it and r.get('Description'):
                desc[it] = r['Description'].strip()

    # Unit cost: latest receipt at the yard (landed, else cost per stock unit,
    # else yard average now); else latest receipt of the item at any yard.
    latest_yard, latest_any = {}, {}
    dates = []
    for r in raw[866]:
        y = by_code.get(str(r.get('Branch Code') or '').strip())
        it = (r.get('Product Code') or '').strip()
        c = num(r.get('Landed Cost per Stock Unit')) or num(r.get('Cost per Stock Unit')) or num(r.get('Yard Avg Cost Now'))
        d = parse_date(r.get('Receipt Date'))
        if d:
            dates.append(d)
        if not it or not c or c <= 0:
            continue
        key = d or datetime.datetime.min
        if y and ((y, it) not in latest_yard or key > latest_yard[(y, it)][0]):
            latest_yard[(y, it)] = (key, c)
        if it not in latest_any or key > latest_any[it][0]:
            latest_any[it] = (key, c)
    if dates:
        say(f'SV 866 receipt dates: {min(dates):%Y-%m-%d} to {max(dates):%Y-%m-%d} ({len(dates)} parsed of {len(raw[866])})')
    else:
        say('SV 866 receipt dates: none parsed')

    def cost(y, it):
        if (y, it) in latest_yard:
            return latest_yard[(y, it)][1], 'yard'
        if it in latest_any:
            return latest_any[it][1], 'other_yard'
        return None, 'none'

    run_date = datetime.date.today().isoformat()
    say(f'run date {run_date}')
    overrides = sorted({(r['yard'], r['item']) for r in rules['minmax_overrides'] if R.is_active(r)})
    ov_max = {}
    for r in rules['minmax_overrides']:
        if R.is_active(r):
            ov_max[(r['yard'], r['item'])] = R.number(r['max_qty']) or 0
    stock_keys = {(r['yard'], r['item']) for r in data['stock']}
    sold = {(r['yard'], r['item']): r['sold_12m'] for r in data['sales_12m']}
    say(f'active override item-yards: {len(overrides)}; with a stock row: {len(set(overrides) & stock_keys)}')
    no_ov = [k for k in stock_keys if k not in ov_max]
    say(f'SV 894 item-yards with NO override (no suggestion possible, planner min/max not rebuilt): '
        f'{len(no_ov)}; of those sold in 12M: {sum(1 for k in no_ov if (sold.get(k) or 0) > 0)}')

    linked = [{'po': p['po'], 'yard': p['yard'], 'item': p['item'], 'qty': p['qty']}
              for p, r in zip(*_pair_846(raw[846], data['open_pos'])) if (r.get('Linked Sales Order') or '').strip()]
    say(f'open PO lines: {len(data["open_pos"])}; with a Linked Sales Order: {len(linked)}')

    scenarios = (
        ('A: no customer PO list given (code as-is: items with open POs stop)', None, 1.1),
        ('B: customer list = empty (every open PO counts as stock)', [], 1.1),
        ('C: customer list = PO lines with a Linked Sales Order', linked, 1.1),
        ('C0: as C but band removed (tolerance 1.0)', linked, 1.0),
        ('B0: as B but band removed (tolerance 1.0)', [], 1.0),
    )
    for name, cust, tol in scenarios:
        S.PO_OVER_MAX_TOLERANCE = tol
        d = dict(data)
        d['customer_po_lines'] = cust
        report(name, overrides, d, rules, run_date, desc, cost, ov_max)
    S.PO_OVER_MAX_TOLERANCE = 1.1

    # Upper bounds over every override item-yard with max > 0 and a known cost.
    ub_all = ub_pack = 0.0
    n_all = n_cost = 0
    for (y, it) in overrides:
        mx = ov_max.get((y, it)) or 0
        if mx <= 0:
            continue
        n_all += 1
        c, _ = cost(y, it)
        if c is None:
            continue
        n_cost += 1
        ub_all += 0.1 * mx * c
        pk = S._pack_rule(rules, it, y, S.PO, '', desc.get(it, ''), '', S._Out(S.Suggestion(it, y, S.PO)))
        if pk and pk[0] not in EXACT and pk[1]:
            ub_pack += min(0.1 * mx, pk[1]) * c
    say('')
    say(f'UPPER BOUND, every override item-yard (max>0: {n_all}, with cost: {n_cost}) ordered at once '
        f'and each ending a full 10% over max: {money(ub_all)}')
    say(f'UPPER BOUND, same but only items whose pack rule rounds up (overage < 1 pack and <= 10% of max): {money(ub_pack)}')
    summary = env.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as f:
            f.write('\n'.join('    ' + x for x in OUT) + '\n')
    return 0


def _pair_846(raw_rows, mapped_rows):
    """Pair raw 846 rows with mapped rows (same order, unmapped rows dropped)."""
    keep, out = [], []
    it = iter(mapped_rows)
    cur = next(it, None)
    for r in raw_rows:
        if cur is not None and (r.get('PO Number') or '').strip() == cur['po'] and \
                (r.get('Product Code') or '').strip() == cur['item']:
            keep.append(cur)
            out.append(r)
            cur = next(it, None)
    return keep, out


def report(name, overrides, data, rules, run_date, desc, cost, ov_max):
    st, decisions, why = Counter(), Counter(), Counter()
    n_sugg = 0
    sugg_dollars = 0.0
    over = Counter()
    band = {'lines': 0, 'units': 0.0, 'dollars': 0.0, 'nocost': 0, 'down_saving': 0.0,
            'down_at_or_below_min': 0, 'other_yard_cost': 0}
    other_over = {'lines': 0, 'units': 0.0, 'dollars': 0.0}
    nocost_sugg = 0
    for (y, it) in overrides:
        s = S.suggest({'item': it, 'yard': y, 'kind': 'po', 'run_date': run_date,
                       'description': desc.get(it, '')}, data, rules)
        st[s.status] += 1
        for k in s.decisions:
            decisions[k] += 1
        for t in s.open:
            why[('customer PO list missing' if 'customer PO list' in t else
                 'no stock row' if 'no stock row' in t else
                 '12M sales missing' if '12-month sales' in t else
                 'rounding over max' if 'rounding up' in t else 'other')] += 1
        if s.status != 'suggested' or not s.qty:
            continue
        n_sugg += 1
        f = s.figures
        c, src = cost(y, it)
        if c is None:
            nocost_sugg += 1
        else:
            sugg_dollars += s.qty * c
        end, mx = f['position'] + s.qty, f['max']
        if end <= mx:
            over['at_or_under_max'] += 1
            continue
        pack = f.get('pack') or {}
        ob, m = pack.get('order_by'), pack.get('multiple')
        exact = ob in EXACT or any('full pallets of' in r for r in s.reasons)
        within = end <= mx * 1.1
        rounded_up = bool(m) and f.get('rounded', 0) > f.get('raw', 0)
        if within and not exact and rounded_up:
            over['over_within_10pct_band_dependent'] += 1
            band['lines'] += 1
            extra = end - mx
            band['units'] += extra
            down = S._floor_to(f['raw'], m)
            if f['position'] + down <= f['min']:
                band['down_at_or_below_min'] += 1
            if c is None:
                band['nocost'] += 1
            else:
                band['dollars'] += extra * c
                band['down_saving'] += (s.qty - down) * c
                if src == 'other_yard':
                    band['other_yard_cost'] += 1
        else:
            kind = ('over_within_10pct_exact_pack_rule' if within and exact else
                    'over_within_10pct_other' if within else
                    'over_beyond_10pct_exact_pack_rule' if exact else 'over_beyond_10pct_other')
            over[kind] += 1
            other_over['lines'] += 1
            other_over['units'] += end - mx
            if c is not None:
                other_over['dollars'] += (end - mx) * c
    say('')
    say(f'== {name}')
    say(f'status counts: {dict(sorted(st.items()))}')
    say(f'open decisions hit: {dict(sorted(decisions.items()))}')
    say(f'no-number reasons: {dict(sorted(why.items()))}')
    say(f'suggested PO lines: {n_sugg} (no cost: {nocost_sugg}); value of all suggested qty: {money(sugg_dollars)}')
    say(f'ending vs max: {dict(sorted(over.items()))}')
    say(f'10% BAND (kept only because of the band): lines={band["lines"]} extra units over max={band["units"]:g} '
        f'value of extra units={money(band["dollars"])} (no cost: {band["nocost"]}; cost from another yard: {band["other_yard_cost"]})')
    say(f'   if rounded down instead: value bought would drop by {money(band["down_saving"])}; '
        f'lines where rounding down leaves the yard at or below min: {band["down_at_or_below_min"]}')
    say(f'other over-max lines (exact pack rule or beyond-10% cases): lines={other_over["lines"]} '
        f'units over={other_over["units"]:g} value over={money(other_over["dollars"])}')


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (BisTrackError, ValueError, KeyError) as e:
        print(f'FAIL {type(e).__name__}')
        sys.exit(1)
