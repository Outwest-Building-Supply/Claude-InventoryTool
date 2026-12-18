"""Port of Max's rebuild_data.py: build planner min/max input data from
SmartViews 782 (stock), 785 (demand) and 786 (lead time) plus legacy-to-canonical
item code merges (rules/history_merges.csv or pairs.txt).

Produces the exact {"asof", "months", "seas", "rows", "ann"} payload expected
by planner.planner_minmax.PlannerPage.data, so min/max can self-refresh from
nightly BisTrack staging tables without needing a manual planner.html export.

Stdlib only. Never reads credentials or writes files.
"""
import collections
import csv
import datetime
import math

from planner import history as H
from planner.sheet import optional_view_rows

BRANCH_TO_YARD = {
    '11': 'Glenwood Springs',
    '13': 'Eagle',
    '17': 'Durango',
    '18': 'Montrose',
    '19': 'Grand Junction',
}
KNOWN_YARDS = set(BRANCH_TO_YARD.values())
MONTH_COLS = [f'M-{k:02d}' for k in range(23, 0, -1)] + ['M-00 (month to date)']


def _float(v):
    if v is None or v == '':
        return None
    try:
        return float(str(v).replace(',', '').strip())
    except (ValueError, TypeError):
        return None


def _int(v):
    x = _float(v)
    return int(x) if x is not None else 0


def _yard_name(raw):
    s = str(raw or '').strip()
    if s in BRANCH_TO_YARD:
        return BRANCH_TO_YARD[s]
    if s in KNOWN_YARDS:
        return s
    return None


def _parse_last_sold(raw):
    s = str(raw or '').strip()
    if not s:
        return None
    part = s.split()[0]
    for fmt in ('%m/%d/%Y', '%Y-%m-%d'):
        try:
            return datetime.datetime.strptime(part, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def load_pairs_file(path):
    """Read Max's pairs.txt ('CANONICAL,LEGACY' per line) into [(new, old), ...]."""
    out = []
    with open(path, encoding='utf-8') as f:
        for ln in f:
            ln = ln.strip()
            if not ln or ln.startswith('#'):
                continue
            a, b = ln.split(',', 1)
            out.append((a.strip().upper(), b.strip().upper()))
    return out


def load_history_merges_csv(path):
    """Read active rows from rules/history_merges.csv."""
    with open(path, newline='', encoding='utf-8') as f:
        return [r for r in csv.DictReader(f)
                if str(r.get('status', 'active')).strip().lower() == 'active']


def build_merge_maps(pairs=None, history_merges=None, exclude=()):
    """(global_map, yard_map): old_code -> canonical new_code, one step.
    Same semantics as planner/history.py build() (active rows, upper-case
    codes, conflicting rows left out); rebuild_minmax_data() itself follows
    chains through history.MergeMap.canon()."""
    return H.build(history_merges, pairs=pairs, exclude=exclude).as_maps()


def product_groups_from_sv907(rows):
    """{CODE: {'g', 'lg'}} from SV 907 rows (each row the BisTrack data dict,
    or a staging row with 'data'): 'g' is the Group L1 name ('Steel - New'
    read as 'Steel', as Max's rebuild_data.py does), 'lg' the Product Group
    (the leaf group, the same name SV 785 carries). Codes whose rows disagree
    are left out (never picked). Used for the planner's top group when no
    earlier planner data gives one (standalone mode)."""
    seen = {}
    for r in rows or []:
        d = r.get('data') if isinstance(r.get('data'), dict) else r
        c = str(d.get('Product Code') or '').strip().upper()
        if not c:
            continue
        g = str(d.get('Group L1') or '').strip()
        g = 'Steel' if g == 'Steel - New' else g
        lg = str(d.get('Product Group') or '').strip()
        seen.setdefault(c, set()).add((g, lg))
    return {c: {'g': next(iter(v))[0], 'lg': next(iter(v))[1]}
            for c, v in seen.items() if len(v) == 1}


def _ltstats(recs):
    """ASAP-PO-weighted median and p90 lead days across matching SV 786 records."""
    n = sum(_int(x.get('ASAP PO Lines')) for x in recs if _float(x.get('Lead Days Median')) is not None)
    if n <= 0:
        return None
    md = sum(_float(x.get('Lead Days Median')) * _int(x.get('ASAP PO Lines'))
             for x in recs if _float(x.get('Lead Days Median')) is not None) / n
    p9 = sum((_float(x.get('Lead Days Slow 1 in 10'))
              if _float(x.get('Lead Days Slow 1 in 10')) is not None
              else _float(x.get('Lead Days Median'))) * _int(x.get('ASAP PO Lines'))
             for x in recs if _float(x.get('Lead Days Median')) is not None) / n
    return md, p9, n


def _seasonality_index(rs, months, full):
    acc = [0.0] * 12
    ws = 0.0
    for r in rs:
        mm = [max(0.0, v) for v in r['m']]
        avg = sum(mm[k] for k in full) / len(full)
        w = max(r['sal'], 0.0)
        if avg <= 0 or w <= 0:
            continue
        per = [[] for _ in range(12)]
        for k in full:
            per[int(months[k][5:]) - 1].append(mm[k] / avg)
        for c_ in range(12):
            if per[c_]:
                acc[c_] += w * (sum(per[c_]) / len(per[c_]))
        ws += w
    if ws <= 0:
        return None
    v = [x / ws for x in acc]
    mn = sum(v) / 12.0
    if mn <= 0:
        return None
    return [x / mn for x in v]


def rebuild_minmax_data(stock_rows, demand_rows, lead_time_rows, *,
                        pairs=None, history_merges=None, prior_data=None,
                        today=None, product_groups=None, merge_exclude=()):
    """Rebuild planner {"asof", "months", "seas", "rows", "ann"} from SV 782/785/786.

    history_merges / pairs: planner/history.py semantics (chains followed,
    yard rows before all-yards rows, conflicts left out); merge_exclude: rule
    ids not applied. product_groups: optional {CODE: {'g', 'lg'}}
    (product_groups_from_sv907) for the top group 'g' when prior_data has
    none for the code: prior 'g' > SV 907 Group L1 > the prior 'g' most
    common in the code's SV 785 Product Group > 'Other'. Without prior data
    and SV 907 every row reads 'Other' (one category)."""
    if today is None:
        today_date = datetime.date.today()
    elif isinstance(today, datetime.date):
        today_date = today
    else:
        today_date = datetime.date.fromisoformat(str(today))

    prior = prior_data or {}
    prior_rows = prior.get('rows') or []
    oldrows = {(r['y'], str(r['c']).upper()): r for r in prior_rows if r.get('y') and r.get('c')}
    gold = {str(r['c']).upper(): r['g'] for r in prior_rows if r.get('c') and r.get('g')}
    mm = H.build(history_merges, pairs=pairs, exclude=merge_exclude)
    pgroups = {str(k).strip().upper(): v for k, v in (product_groups or {}).items()}

    def canon(yard, code):
        return mm.canon(yard, code)

    low_votes = collections.defaultdict(collections.Counter)
    for r in demand_rows:
        c = str(r.get('Product Code') or '').strip().upper()
        if c in gold:
            low_votes[str(r.get('Product Group') or '')][gold[c]] += 1

    def topg(yard, code, low):
        g = gold.get(code) or gold.get(canon(yard, code))
        if not g:
            g = (pgroups.get(code) or {}).get('g')
        if not g:
            g = low_votes[low].most_common(1)[0][0] if low_votes.get(low) else 'Other'
        return 'Steel' if g == 'Steel - New' else g

    stock = {}
    for r in stock_rows:
        y = _yard_name(r.get('Branch Code'))
        c = str(r.get('Product Code') or '').strip().upper()
        if y and c:
            stock[(y, c)] = r

    lt_by_key = collections.defaultdict(list)
    for r in lead_time_rows:
        y = _yard_name(r.get('Branch Code'))
        if y:
            c = canon(y, r.get('Product Code'))
            if c:
                lt_by_key[(y, c)].append(r)

    bysupyard = collections.defaultdict(list)
    byitem = collections.defaultdict(list)
    for (y, c), recs in lt_by_key.items():
        for x in recs:
            bysupyard[(y, str(x.get('Supplier') or ''))].append(x)
            byitem[c].append(x)

    agg = {}
    for r in demand_rows:
        y = _yard_name(r.get('Branch Code'))
        raw_code = str(r.get('Product Code') or '').strip().upper()
        if not y or not raw_code:
            continue
        c = canon(y, raw_code)
        a = agg.setdefault((y, c), {
            'q': 0.0, 'var': 0.0, 'h': 0, 'sal': 0.0, 'cost': 0.0,
            't13': 0.0, 't13p': 0.0, 'ls': None, 'm': [0.0] * 24,
            'd': None, 'low': str(r.get('Product Group') or ''),
            'u': str(r.get('Stock Unit') or ''),
        })
        if c == raw_code or a['d'] is None:
            a['d'] = r.get('Description')
            a['low'] = str(r.get('Product Group') or '')
            a['u'] = str(r.get('Stock Unit') or '') or a['u']
        a['q'] += _float(r.get('Units 52 Wk')) or 0.0
        a['var'] += (_float(r.get('Weekly Std Dev')) or 0.0) ** 2
        a['h'] += _int(r.get('Orders 52 Wk'))
        a['sal'] += _float(r.get('Sales 52 Wk')) or 0.0
        a['cost'] += _float(r.get('Cost 52 Wk')) or 0.0
        a['t13'] += _float(r.get('Units Last 13 Wk')) or 0.0
        a['t13p'] += _float(r.get('Units Same 13 Wk LY')) or 0.0
        dd = _parse_last_sold(r.get('Last Sold'))
        if dd:
            a['ls'] = max(a['ls'] or '', dd)
        for k, col in enumerate(MONTH_COLS):
            a['m'][k] += _float(r.get(col)) or 0.0

    rows = []
    prior_asof = str(prior.get('asof') or '')
    for (y, c), a in agg.items():
        if a['q'] <= 0 and a['h'] == 0:
            continue
        recs = lt_by_key.get((y, c), [])
        top = max(recs, key=lambda x: _int(x.get('PO Lines Received'))) if recs else None
        st = stock.get((y, c))
        o = oldrows.get((y, c))
        sup = ((top.get('Supplier') if top else None)
               or (st.get('Main Supplier') if st else None)
               or (o or {}).get('s') or 'Unknown')
        own = [x for x in recs if str(x.get('Supplier') or '') == str(sup)]
        ls_, lb = None, None
        for recs2, label, minn in (
            (own, 'Item from this supplier at this yard', 5),
            (byitem.get(c, []), 'Item, all yards', 5),
            (bysupyard.get((y, str(sup)), []), 'Supplier at this yard', 5),
            (own, 'Item from this supplier at this yard (few POs)', 1),
            (bysupyard.get((y, str(sup)), []), 'Supplier at this yard (few POs)', 1),
        ):
            st_ = _ltstats(recs2)
            if st_ and st_[2] >= minn:
                ls_, lb = st_, label
                break
        if ls_:
            lm = max(1, round(ls_[0] - 1))
            lp = max(lm, round(ls_[1] - 1))
            ln = ls_[2]
        elif o:
            lm, lp, ln = o['lm'], o['lp'], o['ln']
            prev_lb = str(o.get('lb') or '')
            lb = (prev_lb if prev_lb.startswith(('Earlier', 'Sep 2026', 'Default'))
                  else f'Earlier planner data ({prior_asof})')
        else:
            lm, lp, ln, lb = 7, 14, 0, 'Default 7 days (no PO history)'
        lot = _float(top.get('Usual Receipt Qty')) if top else (o.get('lot') if o else None)
        avg_cost = _float(st.get('Average Cost')) if st else None
        if avg_cost:
            uc = avg_cost
        elif a['q'] > 0 and a['cost'] > 0:
            uc = a['cost'] / a['q']
        elif o:
            uc = o.get('uc')
        else:
            uc = None
        unit = a['u'] or ((str(st.get('Stock Unit') or '') if st else '') or (o or {}).get('u', ''))
        rows.append({
            'y': y, 'c': c, 'd': a['d'], 'g': topg(y, c, a['low']), 'u': unit, 's': sup,
            'h': a['h'], 'dw': round(a['q'] / 52.0, 3), 'sd': round(math.sqrt(a['var']), 3),
            'sal': round(a['sal'], 2), 't13': a['t13'], 't13p': a['t13p'],
            'lm': lm, 'lp': lp, 'lb': lb, 'ln': ln,
            'uc': round(uc, 4) if uc is not None else None,
            'lot': lot, 'ls': a['ls'], 'm': [round(v, 2) for v in a['m']],
            'lg': a['low'] or (pgroups.get(c) or {}).get('lg') or '',
            'gm': round(a['sal'] - a['cost'], 2),
        })

    months = []
    for k in range(23, -1, -1):
        yy, mm = today_date.year, today_date.month - k
        while mm <= 0:
            mm += 12
            yy -= 1
        months.append(f'{yy}-{mm:02d}')

    ann = {}
    for y in sorted({r['y'] for r in rows}):
        tm = [sum(r['m'][k] for r in rows if r['y'] == y) for k in range(24)]
        first = next((k for k, v in enumerate(tm) if v > 0), 0)
        wks = (today_date - datetime.date.fromisoformat(months[first] + '-01')).days / 7.0
        if wks < 50:
            ann[y] = {'since': months[first], 'wks': round(wks, 1), 'k': round(52.0 / max(wks, 4.0), 4)}
    for r in rows:
        if r['y'] in ann:
            kf = ann[r['y']]['k']
            r['ann'] = kf
            r['dw'] = round(r['dw'] * kf, 3)
            r['h'] = int(round(r['h'] * kf))
            r['sal'] = round(r['sal'] * kf, 2)
            r['gm'] = round(r['gm'] * kf, 2)

    full = list(range(23))
    seas = {}
    non_ann = [r for r in rows if r['y'] not in ann]
    comp = _seasonality_index(non_ann, months, full) or _seasonality_index(rows, months, full) or [1.0] * 12
    seas['_company'] = [round(x, 3) for x in comp]
    byk = collections.defaultdict(list)
    for r in non_ann:
        byk[r['y'] + '|' + r['g']].append(r)
    for k, rs in byk.items():
        rs_pos = [r for r in rs if r['sal'] > 0]
        g = _seasonality_index(rs_pos, months, full)
        if not g:
            continue
        w = len(rs_pos) / (len(rs_pos) + 10.0)
        seas[k] = [round(w * a_ + (1.0 - w) * b_, 3) for a_, b_ in zip(g, comp)]

    return {'asof': today_date.isoformat(), 'months': months, 'seas': seas, 'rows': rows, 'ann': ann}


def rebuild_from_staging(staging, night, load_log=None, *, pairs=None,
                         history_merges=None, prior_data=None, today=None,
                         product_groups=None, merge_exclude=()):
    """Build planner data from staging tables 782, 785, 786 for night, gated by load_log.
    product_groups: None reads SV 907 from staging when that night's 907 is usable
    (optional_view_rows); pass {} to use none."""
    views = {}
    notes = []
    report = {'ready': False, 'night': night, 'views': {}, 'notes': notes}
    for sv in (782, 785, 786):
        rows = optional_view_rows(sv, staging, night, load_log, notes)
        report['views'][sv] = {'ready': rows is not None, 'rows': len(rows) if rows is not None else 0}
        views[sv] = [r.get('data') or {} for r in rows] if rows is not None else None
    if any(views[sv] is None for sv in (782, 785, 786)):
        return None, report
    if product_groups is None:
        rows907 = optional_view_rows(907, staging, night, load_log, notes)
        product_groups = product_groups_from_sv907(rows907) if rows907 else {}
    report['product_groups'] = len(product_groups)
    data = rebuild_minmax_data(
        views[782], views[785], views[786],
        pairs=pairs, history_merges=history_merges, prior_data=prior_data, today=today,
        product_groups=product_groups, merge_exclude=merge_exclude,
    )
    report['ready'] = True
    report['rows'] = len(data['rows'])
    report['stocked'] = sum(1 for r in data['rows'] if r['h'] >= 6)
    report['annualized_yards'] = sorted(data['ann'])
    return data, report
