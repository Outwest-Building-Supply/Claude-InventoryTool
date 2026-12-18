"""Read-only probe of SmartViews 845, 893, 846, 847, 837, 866, 907, 908 (design input).

Prints per SmartView: rows, pages, complete PASS/FAIL, and the column names
(schema only). For 907 and 908 (Hugh, 2026-12-17; 908 pulled with Show "A",
bistrack/smartviews.py) it also prints COUNTS ONLY aggregates, and matches 908's
customer lines against 846's open PO lines. Never prints row data (no item
codes, names, PO numbers, quantities or dollars), secrets or tokens. The only
values printed are BisTrack's own short category labels for 908's "Customer PO
Reason" and "Linked Order Type" (needed to fix the planner's reason words),
and only when they look like labels (few distinct, short); otherwise only the
number of distinct values. CSVs go to $RUNNER_TEMP and are never uploaded.
Always exits 0 so every view is tried.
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

VIEWS = (845, 893, 846, 847, 837, 866, 907, 908, 782, 785, 786)
# Label values are printed only when there are at most this many distinct
# values, each at most LABEL_MAX_LEN characters (else only the distinct count).
LABEL_MAX_DISTINCT = 15
LABEL_MAX_LEN = 40

# Header names, as Hugh named them (2026-12-17). Looked up by name, never by position.
H908 = {'po': 'PO Number', 'branch_id': 'Branch ID', 'branch_code': 'Branch Code',
        'item': 'Product Code', 'open_qty': 'Open Qty', 'open_qty_stock': 'Open Qty Stock Units',
        'linked_type': 'Linked Order Type', 'reason': 'Customer PO Reason',
        'customer_po': 'Customer PO'}
H846 = {'po': 'PO Number', 'branch_id': 'Branch ID', 'item': 'Product Code'}


def _norm(h):
    return str(h).replace(' ', '').replace('_', '').lower()


def _col(header, name):
    """Index of a header (compared without case, spaces or underscores), or None."""
    n = [_norm(h) for h in header]
    return n.index(_norm(name)) if _norm(name) in n else None


def _num(v):
    try:
        return float(str(v).replace(',', '').strip())
    except ValueError:
        return None


def _key_part(v):
    """6, '6', '6.0', ' 6 ' all give '6' (PO numbers, branch IDs)."""
    t = str(v or '').strip()
    n = _num(t)
    return str(int(n)) if n is not None and n.is_integer() else t


def _yes(v):
    return str(v or '').strip().upper() in ('Y', 'YES', 'TRUE', '1')


def _labels(values):
    """'label=count|...' when the values look like category labels, else a count."""
    counts = {}
    for v in values:
        v = str(v or '').strip() or '(blank)'
        counts[v] = counts.get(v, 0) + 1
    if len(counts) <= LABEL_MAX_DISTINCT and all(len(k) <= LABEL_MAX_LEN for k in counts):
        return '|'.join(f'{k}={counts[k]}' for k in sorted(counts))
    return f'distinct={len(counts)} (values not shown)'


def aggregates_908(header, rows):
    """Counts-only lines for SV 908 (Show "A")."""
    c = {k: _col(header, h) for k, h in H908.items()}
    missing = [H908[k] for k, i in c.items() if i is None]
    out = [f'SV 908 headers missing: {"|".join(missing) if missing else "none"}']

    def get(r, k):
        i = c[k]
        return r[i] if i is not None and i < len(r) else ''

    if c['customer_po'] is None:
        return out + ['SV 908: no Customer PO column; aggregates skipped']
    ys = [r for r in rows if _yes(get(r, 'customer_po'))]
    out.append(f'SV 908 Customer PO: Y={len(ys)} N={len(rows) - len(ys)}')
    if c['reason'] is not None:
        out.append('SV 908 Customer PO Reason (Customer PO = Y): ' + _labels(get(r, 'reason') for r in ys))
    if c['linked_type'] is not None:
        out.append('SV 908 Linked Order Type (Customer PO = Y): ' + _labels(get(r, 'linked_type') for r in ys))
        if c['reason'] is not None:
            tr = [r for r in ys if str(get(r, 'linked_type')).strip().lower() == 'transfer']
            out.append('SV 908 Customer PO Reason where Linked Order Type = Transfer: '
                       + _labels(get(r, 'reason') for r in tr))
    if c['po'] is not None:
        po0 = [r for r in rows if _key_part(get(r, 'po')) in ('0', '')]
        out.append(f'SV 908 rows with PO Number 0 or blank: {len(po0)} '
                   f'(Customer PO = Y: {sum(1 for r in po0 if _yes(get(r, "customer_po")))}; '
                   f'distinct POs among the rest: '
                   f'{len({_key_part(get(r, "po")) for r in rows} - {"0", ""})})')
    if c['open_qty'] is not None and c['open_qty_stock'] is not None:
        fb = sum(1 for r in rows if (_num(get(r, 'open_qty_stock')) or 0) == 0
                 and (_num(get(r, 'open_qty')) or 0) > 0)
        out.append(f'SV 908 rows with Open Qty Stock Units 0 but Open Qty > 0: {fb}')
    for k in ('branch_id', 'branch_code'):
        if c[k] is not None:
            out.append(f'SV 908 distinct {H908[k]}: {len({_key_part(get(r, k)) for r in rows})}')
    return out


def match_908_846(h908, r908, h846, r846):
    """How many 908 Customer PO = Y lines match an 846 open PO line on
    (PO Number, Branch ID, Product Code), and how many 846 lines have one."""
    c8 = {k: _col(h908, H908[k]) for k in ('po', 'branch_id', 'item', 'customer_po')}
    c6 = {k: _col(h846, h) for k, h in H846.items()}
    if None in c8.values() or None in c6.values():
        return ['SV 908 vs 846: a key column is missing; not matched']

    def key(r, c):
        return tuple(_key_part(r[c[k]]) if c[k] < len(r) else '' for k in ('po', 'branch_id', 'item'))

    cust = [key(r, c8) for r in r908 if c8['customer_po'] < len(r) and _yes(r[c8['customer_po']])]
    cust_saved = sum(1 for k in cust if k[0] in ('0', ''))
    keys846 = [key(r, c6) for r in r846]
    set846, setc = set(keys846), set(cust)
    return [f'SV 908 vs 846: customer lines={len(cust)} matched_846={sum(1 for k in cust if k in set846)} '
            f'unmatched={sum(1 for k in cust if k not in set846)} (of which PO Number 0: {cust_saved}); '
            f'846 lines={len(keys846)} with_customer_line={sum(1 for k in keys846 if k in setc)}; '
            f'846 rows with PO Number 0 or blank={sum(1 for k in keys846 if k[0] in ("0", ""))}']


def aggregates_907(header, rows):
    """Counts-only lines for SV 907 (one row per product)."""
    from planner.sheet import SV907_COLUMNS, sv907_header_map  # the planner's one header table
    hm = sv907_header_map(header)
    idx = {f: header.index(h) for f, h in hm.items()}
    out = ['SV 907 header map: ' + '|'.join(f'{f}={"found" if f in hm else "MISSING"}'
                                            for f in ['_code'] + sorted(SV907_COLUMNS))]

    def get(r, f):
        i = idx.get(f)
        return str(r[i]).strip() if i is not None and i < len(r) else ''

    if '_code' not in idx:
        return out + ['SV 907: no Product Code column; aggregates skipped']
    codes = {}
    for r in rows:
        codes[get(r, '_code').upper()] = codes.get(get(r, '_code').upper(), 0) + 1
    out.append(f'SV 907 rows={len(rows)} distinct_codes={len(codes)} '
               f'duplicate_codes={sum(1 for n in codes.values() if n > 1)} '
               f'blank_code={codes.get("", 0)}')
    if 'product_group' in idx:
        out.append(f'SV 907 blank Product Group: {sum(1 for r in rows if not get(r, "product_group"))}; '
                   f'distinct product groups: {len({get(r, "product_group") for r in rows} - {""})}')
    for f in ('group_l1', 'group_l2', 'group_l3', 'product_type'):
        if f in idx:
            out.append(f'SV 907 distinct {f}: {len({get(r, f) for r in rows} - {""})}')
    for f, label in (('special_zz', 'Special zz = Y'), ('product_deleted', 'Product Deleted = Y')):
        if f in idx:
            out.append(f'SV 907 {label}: {sum(1 for r in rows if _yes(get(r, f)))}')
    if 'special_zz' in idx:
        out.append(f'SV 907 codes starting zz with Special zz != Y: '
                   f'{sum(1 for r in rows if get(r, "_code").lower().startswith("zz") and not _yes(get(r, "special_zz")))}')
    return out


EXPECTED_782 = ('Branch Code', 'Product Code', 'Actual', 'On Order', 'Min', 'Max', 'Average Cost')
EXPECTED_785 = (
    'Branch Code', 'Product Code', 'Description', 'Product Group', 'Stock Unit',
    'Units 52 Wk', 'Weekly Std Dev', 'Orders 52 Wk', 'Sales 52 Wk', 'Cost 52 Wk',
    'Units Last 13 Wk', 'Units Same 13 Wk LY', 'Last Sold',
    *(f'M-{k:02d}' for k in range(23, 0, -1)), 'M-00 (month to date)',
)
EXPECTED_786 = (
    'Branch Code', 'Product Code', 'Supplier', 'PO Lines Received', 'ASAP PO Lines',
    'Lead Days Median', 'Lead Days Slow 1 in 10', 'Usual Receipt Qty',
    'Order-Ahead PO Lines', 'Order-Ahead On Time',
)


def aggregates_rebuild_view(sv, expected_cols, header, rows):
    """Counts-only header and branch-count check for SV 782 / 785 / 786."""
    missing = [h for h in expected_cols if _col(header, h) is None]
    out = [f'SV {sv} expected headers: found={len(expected_cols) - len(missing)}/{len(expected_cols)} '
           f'missing={"|".join(missing) if missing else "none"}']
    bi = _col(header, 'Branch Code')
    if bi is not None:
        branches = {str(r[bi]).strip() for r in rows if bi < len(r) and str(r[bi]).strip()}
        out.append(f'SV {sv} rows={len(rows)} distinct_branch_codes={len(branches)}')
    else:
        out.append(f'SV {sv} rows={len(rows)} distinct_branch_codes=unknown')
    return out


def _read(path):
    if not os.path.exists(path):
        return [], []
    with open(path, newline='', encoding='utf-8') as f:
        r = csv.reader(f)
        header = next(r, []) or []
        return header, list(r)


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
    pulled = {}
    if client:
        for sv in VIEWS:
            path = os.path.join(out_dir, f'sv{sv}.csv')
            try:
                s = run_export(client, sv, default_filters(sv), path)
                header, rows = _read(path)
                ok = 'PASS' if s['complete'] else 'FAIL'
                lines.append(f'SmartView {sv} rows={s["rows"]} pages={s["pages"]} complete={ok} '
                             f'columns={len(header)}: {"|".join(header)}')
                if s['complete']:
                    pulled[sv] = (header, rows)
            except (BisTrackError, ValueError) as e:
                lines.append(f'SmartView {sv} FAIL {type(e).__name__}: {e}')
        for sv, cols in ((782, EXPECTED_782), (785, EXPECTED_785), (786, EXPECTED_786)):
            if sv in pulled:
                try:
                    lines.extend(aggregates_rebuild_view(sv, cols, *pulled[sv]))
                except Exception as e:
                    lines.append(f'SV {sv} aggregates FAIL {type(e).__name__}')
        for sv, fn in ((907, aggregates_907), (908, aggregates_908)):
            if sv in pulled:
                try:
                    lines.extend(fn(*pulled[sv]))
                except Exception as e:  # the probe always exits 0
                    lines.append(f'SV {sv} aggregates FAIL {type(e).__name__}')
        if 908 in pulled and 846 in pulled:
            try:
                lines.extend(match_908_846(*pulled[908], *pulled[846]))
            except Exception as e:
                lines.append(f'SV 908 vs 846 FAIL {type(e).__name__}')
    for line in lines:
        print(line)
    if summary:
        with open(summary, 'a', encoding='utf-8') as f:
            f.write('\n'.join('- ' + x for x in lines) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
