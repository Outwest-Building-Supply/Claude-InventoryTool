#!/usr/bin/env python3
"""Read-only parity check: rules in Supabase vs rules/*.csv (PR #35). Counts only.

    SUPABASE_URL=... SUPABASE_SERVICE_ROLE_KEY=... python3 scripts/check_rules_parity.py

Reads the 16 public.rules_* tables with GET requests only (paged; never a
write), normalizes each row to the csv.DictReader shape
(planner/rules_supabase.py) and compares with rules/<table>.csv by rule_id and
column. Per table it prints: csv rows, supabase rows, identical yes/no, and the
number of missing rule_ids (in the CSV, not in Supabase), extra rule_ids (in
Supabase, not in the CSV), duplicate rule_ids, differing cells and the column
names that differ. Columns Supabase has beyond the CSV header (other than
loaded_at) are named. Then it compares the whole pipeline-facing rules dict
(what planner/sheet.py load_rules() returns from each source), both as loaded
and with rows sorted by rule_id (order-independent).

Never prints a value, a rule_id, a URL or a key. Exit 0 when everything is
identical, 1 on any difference or a read failure, 2 on bad settings.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from planner import rules as R  # noqa: E402
from planner import rules_supabase as RS  # noqa: E402

IGNORED_EXTRA = ('loaded_at',)


def compare_table(table, csv_rows, raw_rows, header):
    """Counts-only comparison of one table. Returns a dict."""
    sb_rows = [RS.normalize_row(r, header) for r in raw_rows if isinstance(r, dict)]
    extra_cols = sorted({c for r in raw_rows if isinstance(r, dict) for c in r}
                        - set(header) - set(IGNORED_EXTRA))
    missing_cols = sorted({c for r in raw_rows if isinstance(r, dict) for c in header
                           if c not in r})
    csv_by = {r['rule_id']: r for r in csv_rows}
    sb_ids = [r['rule_id'] for r in sb_rows]
    sb_by = {r['rule_id']: r for r in sb_rows}
    missing = len(set(csv_by) - set(sb_by))
    extra = len(set(sb_by) - set(csv_by))
    dup = len(sb_ids) - len(set(sb_ids))
    diff_cells, diff_cols = 0, set()
    for rid in set(csv_by) & set(sb_by):
        for c in header:
            if csv_by[rid].get(c) != sb_by[rid].get(c):
                diff_cells += 1
                diff_cols.add(c)
    identical = (not missing and not extra and not dup and not diff_cells and not extra_cols
                 and not missing_cols and len(csv_rows) == len(sb_rows))
    return {'table': table, 'csv_rows': len(csv_rows), 'supabase_rows': len(sb_rows),
            'identical': identical, 'missing_ids': missing, 'extra_ids': extra,
            'duplicate_ids': dup, 'diff_cells': diff_cells, 'diff_columns': sorted(diff_cols),
            'extra_columns': extra_cols, 'missing_columns': missing_cols}


def table_line(r):
    s = (f"{r['table']}: csv_rows={r['csv_rows']} supabase_rows={r['supabase_rows']} "
         f"identical={'yes' if r['identical'] else 'no'}")
    if not r['identical']:
        s += (f" missing_ids={r['missing_ids']} extra_ids={r['extra_ids']} "
              f"duplicate_ids={r['duplicate_ids']} diff_cells={r['diff_cells']}")
        for k in ('diff_columns', 'extra_columns', 'missing_columns'):
            if r[k]:
                s += f" {k}={','.join(r[k])}"
    return s


def _sorted_rules(rules):
    return {t: sorted(rows, key=lambda r: r.get('rule_id', '')) for t, rows in rules.items()}


def run(select, out):
    """Compare every table. select: callable(table, query) -> raw rows.
    Returns the exit code; lines go to `out`."""
    results, sb_rules, failed = [], {}, False
    for t in R.RULES_TABLES:
        header = RS.csv_header(t)
        csv_rows = R._csv_rows(t)
        try:
            raw = select(f'rules_{t}', 'select=*&order=rule_id.asc')
        except RS.RulesLoadError as e:
            out.append(f'{t}: csv_rows={len(csv_rows)} supabase_rows=? identical=no '
                       f'(read failed: {e})')
            failed = True
            continue
        r = compare_table(t, csv_rows, raw, header)
        results.append(r)
        out.append(table_line(r))
        try:
            sb_rules[t] = RS.load_table(lambda _t, _q, _raw=raw: _raw, t)
        except RS.RulesLoadError as e:
            out.append(f'{t}: not usable by the planner ({e})')
            failed = True
    from planner import sheet as S
    csv_rules = S.load_rules()            # no override active: the CSVs
    if failed or set(sb_rules) != set(csv_rules):
        out.append('pipeline rules dict identical: no (a table could not be loaded)')
        same = same_unordered = False
    else:
        same = sb_rules == csv_rules
        same_unordered = _sorted_rules(sb_rules) == _sorted_rules(csv_rules)
        out.append(f"pipeline rules dict identical: {'yes' if same else 'no'} "
                   f"(order-independent: {'yes' if same_unordered else 'no'})")
    n_diff = sum(1 for r in results if not r['identical'])
    ok = not failed and n_diff == 0 and same and same_unordered
    out.append(f"Rules parity {'PASS' if ok else 'FAIL'}: {len(R.RULES_TABLES)} tables, "
               f'{n_diff + (len(R.RULES_TABLES) - len(results))} differ')
    return 0 if ok else 1


def main(argv=None, env=None):
    env = os.environ if env is None else env
    if argv:
        print(__doc__.split('\n\n')[0])
        return 2
    try:
        client = RS.RulesRest(env.get('SUPABASE_URL', ''), env.get('SUPABASE_SERVICE_ROLE_KEY', ''))
    except ValueError as e:
        print(f'ERROR: {e}', file=sys.stderr)
        return 2
    out = []
    code = run(client.select, out)
    for line in out:
        print(line)
    return code


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
