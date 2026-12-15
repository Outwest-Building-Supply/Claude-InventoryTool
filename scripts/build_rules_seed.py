#!/usr/bin/env python3
"""Keep the Supabase rules migrations in step with rules/*.csv.

Stdlib only. rules/*.csv is the source of truth. rules/rule_inventory.csv is
NOT loaded: it is a repo-only coverage map.

Two migrations hold the rules data:

1. supabase/migrations/20261211000001_rules_seed.sql (Session 5). It was
   APPLIED to production on 2026-12-11, so it is frozen: never regenerated or
   edited. SEED_SHA256 pins its exact content, and parse_seed() reads it back
   as the baseline the database holds today.
2. supabase/migrations/20261214000000_max_answers.sql (Max's answers,
   2026-12-14). Its schema part (new columns, new tables, constraints) is
   written by hand. Its data part, between the BEGIN/END GENERATED DATA
   markers, is generated here: the difference between the baseline (the
   applied seed) and the CSVs, as DELETE / UPDATE / INSERT statements keyed
   on rule_id. Applying the seed and then this migration gives exactly the
   CSVs.

Empty CSV cells become NULL. Every other value is a quoted SQL string literal
(single quotes doubled); Postgres casts the literals to numeric/date columns.
Output is deterministic, so tests can regenerate it in memory and compare.

When this delta migration has been applied, a later change to the CSVs needs
a new delta migration with this one's result as its baseline (extend
baseline() to apply this file's generated statements first).

Usage:
    python3 scripts/build_rules_seed.py          # rewrite the generated part of the delta migration
    python3 scripts/build_rules_seed.py --check  # exit 1 if it is out of date
"""
import csv
import glob
import hashlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES_DIR = os.path.join(ROOT, 'rules')
MIGRATIONS = os.path.join(ROOT, 'supabase', 'migrations')
SEED_PATH = os.path.join(MIGRATIONS, '20261211000001_rules_seed.sql')
DELTA_PATH = os.path.join(MIGRATIONS, '20261214000000_max_answers.sql')
# sha256 of the seed as applied to production on 2026-12-11. Never change it.
SEED_SHA256 = 'b3101477baffd52be0d48d1d9d75fcc05b45348a385ddf773d8db3eed014b8e3'
REPO_ONLY = {'rule_inventory'}
BATCH = 200
BEGIN = '-- BEGIN GENERATED DATA (scripts/build_rules_seed.py; do not edit by hand)'
END = '-- END GENERATED DATA'


def sql_literal(value):
    if value == '':
        return 'NULL'
    if '\x00' in value:
        raise ValueError('NUL character in CSV value')
    return "'" + value.replace("'", "''") + "'"


def table_files():
    files = sorted(glob.glob(os.path.join(RULES_DIR, '*.csv')))
    return [f for f in files if os.path.basename(f)[:-4] not in REPO_ONLY]


def read_csv_tables():
    """name -> (header, rows as lists), loaded tables only, sorted by name."""
    out = {}
    for path in table_files():
        with open(path, newline='') as f:
            reader = csv.reader(f)
            header = next(reader)
            rows = list(reader)
        name = os.path.basename(path)[:-4]
        for r in rows:
            if len(r) != len(header):
                raise ValueError(f'{name}.csv: row has {len(r)} cells, header has {len(header)}')
        out[name] = (header, rows)
    return out


# ---------------------------------------------------------------- frozen seed

def seed_text():
    with open(SEED_PATH) as f:
        return f.read()


def seed_sha256(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _parse_tuples(text, pos):
    """Parse '(v, v, ...), (...);' from text[pos:]. Returns (rows, end_pos)."""
    rows = []
    n = len(text)
    while True:
        while pos < n and text[pos] in ' \n,':
            pos += 1
        if text[pos] == ';':
            return rows, pos + 1
        if text[pos] != '(':
            raise ValueError(f'seed parse: expected ( at {pos}')
        pos += 1
        row = []
        while True:
            while text[pos] == ' ':
                pos += 1
            if text.startswith('NULL', pos):
                row.append('')
                pos += 4
            elif text[pos] == "'":
                pos += 1
                buf = []
                while True:
                    ch = text[pos]
                    if ch == "'":
                        if pos + 1 < n and text[pos + 1] == "'":
                            buf.append("'")
                            pos += 2
                            continue
                        pos += 1
                        break
                    buf.append(ch)
                    pos += 1
                row.append(''.join(buf))
            else:
                raise ValueError(f'seed parse: bad value at {pos}')
            while text[pos] == ' ':
                pos += 1
            if text[pos] == ',':
                pos += 1
                continue
            if text[pos] == ')':
                pos += 1
                break
            raise ValueError(f'seed parse: expected , or ) at {pos}')
        rows.append(row)


def parse_seed(text):
    """Read the applied seed back into name -> (header, rows)."""
    out = {}
    rx = re.compile(r'insert into public\.rules_(\w+) \(([^)]*)\) values\n')
    pos = 0
    while True:
        m = rx.search(text, pos)
        if not m:
            break
        name, header = m.group(1), [c.strip() for c in m.group(2).split(',')]
        rows, pos = _parse_tuples(text, m.end())
        if name in out:
            if out[name][0] != header:
                raise ValueError(f'seed parse: header changed within {name}')
            out[name][1].extend(rows)
        else:
            out[name] = (header, rows)
    return out


def format_seed(tables):
    """The exact Session 5 seed format (used to prove parse_seed round-trips)."""
    out = [
        '-- GENERATED by scripts/build_rules_seed.py from rules/*.csv. Do not edit by hand.',
        '-- Session 5 (2026-12-11). Written as a file only; NOT applied. Needs Graham\'s approval.',
        '-- rules/rule_inventory.csv is repo-only and is not loaded.',
        '',
    ]
    for name in sorted(tables):
        header, rows = tables[name]
        out.append(f'-- rules/{name}.csv: {len(rows)} rows')
        cols = ', '.join(header)
        for start in range(0, len(rows), BATCH):
            chunk = rows[start:start + BATCH]
            out.append(f'insert into public.rules_{name} ({cols}) values')
            out.append(',\n'.join('  (' + ', '.join(sql_literal(v) for v in r) + ')' for r in chunk) + ';')
        out.append('')
    return '\n'.join(out)


def baseline():
    """What the database holds before the delta migration: the applied seed."""
    return parse_seed(seed_text())


# ---------------------------------------------------------------- delta

def build_delta_data(base=None, current=None):
    """Generated DELETE/UPDATE/INSERT statements: baseline -> CSVs."""
    base = baseline() if base is None else base
    current = read_csv_tables() if current is None else current
    out = []
    for name in sorted(current):
        header, rows = current[name]
        b_header, b_rows = base.get(name, ([], []))
        b_map = {r[0]: dict(zip(b_header, r)) for r in b_rows}
        c_map = {r[0]: dict(zip(header, r)) for r in rows}
        deleted = [r[0] for r in b_rows if r[0] not in c_map]
        inserted = [r for r in rows if r[0] not in b_map]
        updates = []
        for r in rows:
            if r[0] not in b_map:
                continue
            old = b_map[r[0]]
            changed = [(c, v) for c, v in zip(header, r) if c != 'rule_id' and v != old.get(c, '')]
            if changed:
                updates.append((r[0], changed))
        missing_cols = set(b_header) - set(header)
        if missing_cols:
            raise ValueError(f'{name}: columns dropped from CSV: {sorted(missing_cols)}')
        out.append(f'-- rules/{name}.csv: {len(rows)} rows '
                   f'({len(inserted)} inserted, {len(updates)} updated, {len(deleted)} deleted)')
        if deleted:
            ids = ', '.join(sql_literal(i) for i in deleted)
            out.append(f'delete from public.rules_{name} where rule_id in ({ids});')
        for rid, changed in updates:
            sets = ', '.join(f'{c} = {sql_literal(v)}' for c, v in changed)
            out.append(f'update public.rules_{name} set {sets} where rule_id = {sql_literal(rid)};')
        cols = ', '.join(header)
        for start in range(0, len(inserted), BATCH):
            chunk = inserted[start:start + BATCH]
            out.append(f'insert into public.rules_{name} ({cols}) values')
            out.append(',\n'.join('  (' + ', '.join(sql_literal(v) for v in r) + ')' for r in chunk) + ';')
        out.append('')
    return '\n'.join(out)


def split_delta(text):
    """(hand-written head, generated data, hand-written tail)."""
    i, j = text.index(BEGIN), text.index(END)
    return text[:i + len(BEGIN)], text[i + len(BEGIN):j], text[j:]


def build_delta_file():
    with open(DELTA_PATH) as f:
        head, _, tail = split_delta(f.read())
    return head + '\n' + build_delta_data() + tail


def main():
    if seed_sha256(seed_text()) != SEED_SHA256:
        print('the applied seed migration 20261211000001_rules_seed.sql has changed; it must stay frozen')
        sys.exit(1)
    text = build_delta_file()
    current = open(DELTA_PATH).read()
    if '--check' in sys.argv:
        if current != text:
            print('delta migration is out of date; run python3 scripts/build_rules_seed.py')
            sys.exit(1)
        print('delta migration is up to date')
        return
    with open(DELTA_PATH, 'w') as f:
        f.write(text)
    print(f'wrote generated data in {os.path.relpath(DELTA_PATH, ROOT)} ({len(table_files())} tables)')


if __name__ == '__main__':
    main()
