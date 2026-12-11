"""Integrity tests for the rules tables (Session 5).

These test the tables themselves, not the planner. Stdlib unittest only.
Run: python3 -m unittest discover -s tests -v
"""
import csv
import datetime as dt
import glob
import importlib.util
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES_DIR = os.path.join(ROOT, 'rules')
QUESTIONS = os.path.join(ROOT, 'docs', 'questions-for-max.md')
MIGRATION = os.path.join(ROOT, 'supabase', 'migrations', '20261211000000_rules_tables.sql')
SEED = os.path.join(ROOT, 'supabase', 'migrations', '20261211000001_rules_seed.sql')
RULES_MD = os.path.join(ROOT, 'original', 'RULES.md')
BUYERS = os.path.join(ROOT, 'original', 'buyers.json')

COMMON = ['source_file', 'source_ref', 'said_by', 'source_date', 'status', 'conflict_id', 'notes']
REQUIRED_NONBLANK = ['source_file', 'source_ref', 'said_by', 'source_date', 'status']
STATUSES = {'active', 'open_question'}
NEVER_OUT = {'2310', 'DGLW26', 'DGLW424', 'DX24', 'DX422', 'DX216', 'M7'}
REQUIRED_TABLES = {'vendor_minimums', 'pack_sizes', 'never_out', 'hub_items', 'email_routing', 'rule_inventory'}
REPO_ONLY = {'rule_inventory'}
DEST_RX = re.compile(r'^(table:[a-z_]+|conflict:Q\d+|check:session7|process|superseded)$')


def read(path):
    with open(path) as f:
        return f.read()


def load_tables():
    tables = {}
    for path in sorted(glob.glob(os.path.join(RULES_DIR, '*.csv'))):
        with open(path, newline='') as f:
            reader = csv.DictReader(f)
            tables[os.path.basename(path)[:-4]] = (reader.fieldnames, list(reader))
    return tables


def question_ids():
    text = read(QUESTIONS)
    return re.findall(r'^## (Q\d+)\.', text, re.M)


def migration_columns():
    """table name (without rules_ prefix) -> (ordered columns, set of NOT NULL columns)."""
    sql = read(MIGRATION)
    out = {}
    for m in re.finditer(r'create table public\.rules_(\w+) \((.*?)\n\);', sql, re.S):
        cols, notnull = [], set()
        for line in m.group(2).split('\n'):
            line = line.strip().rstrip(',')
            if not line or line.startswith('constraint'):
                continue
            name = line.split()[0]
            cols.append(name)
            if 'not null' in line or 'primary key' in line:
                notnull.add(name)
        out[m.group(1)] = (cols, notnull)
    return out


def parse_rules_refs():
    """Same reference scheme as scripts/session5_build_rules_csv.py."""
    refs, sec, last, sub, b = [], None, None, 0, 0
    for line in read(RULES_MD).split('\n'):
        m = re.match(r'^## (\d+)\. (.*)', line)
        if m:
            sec, b = m.group(1), 0
            refs.append(f'§{sec}')
            continue
        if not sec:
            continue
        m = re.match(r'^(\d+[a-z]?)\. ', line)
        if m:
            last, sub = m.group(1), 0
            refs.append(f'§{sec}.{last}')
            continue
        if re.match(r'^   - ', line):
            sub += 1
            refs.append(f'§{sec}.{last}.{sub}')
            continue
        if re.match(r'^- ', line):
            b += 1
            refs.append(f'§{sec}.b{b}')
            continue
        if line.strip():
            refs.append(f'§{sec}.intro')
    return refs


class RulesTablesTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tables = load_tables()

    def test_required_tables_exist(self):
        missing = REQUIRED_TABLES - set(self.tables)
        self.assertFalse(missing, f'missing tables: {missing}')

    def test_common_columns_on_every_table(self):
        for name, (header, _) in self.tables.items():
            self.assertEqual(header[0], 'rule_id', f'{name}: first column must be rule_id')
            for c in COMMON:
                self.assertIn(c, header, f'{name}: missing common column {c}')

    def test_no_blank_source_date_status(self):
        for name, (_, rows) in self.tables.items():
            for r in rows:
                for c in REQUIRED_NONBLANK + ['rule_id']:
                    self.assertTrue(r[c].strip(), f'{name} {r["rule_id"]}: blank {c}')

    def test_rule_ids_unique(self):
        for name, (_, rows) in self.tables.items():
            ids = [r['rule_id'] for r in rows]
            self.assertEqual(len(ids), len(set(ids)), f'{name}: duplicate rule_id')

    def test_dates_parse(self):
        for name, (_, rows) in self.tables.items():
            for r in rows:
                d = dt.date.fromisoformat(r['source_date'])
                self.assertLessEqual(d, dt.date(2026, 12, 11), f'{name} {r["rule_id"]}: date in the future')
                self.assertRegex(r['source_date'], r'^\d{4}-\d{2}-\d{2}$')

    def test_status_values_and_conflict_ids(self):
        for name, (_, rows) in self.tables.items():
            for r in rows:
                self.assertIn(r['status'], STATUSES, f'{name} {r["rule_id"]}')
                if r['status'] == 'open_question':
                    self.assertRegex(r['conflict_id'], r'^Q\d+$', f'{name} {r["rule_id"]}: open_question needs a Q id')
                else:
                    self.assertEqual(r['conflict_id'], '', f'{name} {r["rule_id"]}: active row has a conflict_id')

    def test_source_files_exist(self):
        for name, (_, rows) in self.tables.items():
            for r in rows:
                self.assertTrue(os.path.exists(os.path.join(ROOT, r['source_file'])), f'{name} {r["rule_id"]}: {r["source_file"]}')
                self.assertTrue(r['source_file'].startswith('original/'), f'{name} {r["rule_id"]}: source must be in original/')

    def test_conflict_ids_match_questions_file(self):
        qs = question_ids()
        self.assertEqual(len(qs), len(set(qs)), 'duplicate question number')
        self.assertEqual(qs, [f'Q{i}' for i in range(1, len(qs) + 1)], 'questions must be numbered Q1..Qn in order')
        used = set()
        for name, (_, rows) in self.tables.items():
            for r in rows:
                if r['conflict_id']:
                    self.assertIn(r['conflict_id'], qs, f'{name} {r["rule_id"]}: {r["conflict_id"]} not in questions file')
                    used.add(r['conflict_id'])
        self.assertEqual(set(qs) - used, set(), 'questions not referenced by any row')

    def test_email_draft_present(self):
        text = read(QUESTIONS)
        self.assertIn('To: Max', text)
        self.assertIn('Subject:', text)
        n = len(question_ids())
        for i in range(1, n + 1):
            self.assertRegex(text, rf'(?m)^{i}\. ', f'email body missing question {i}')

    def test_never_out_items_present(self):
        _, rows = self.tables['never_out']
        active = {r['item'] for r in rows if r['status'] == 'active'}
        self.assertEqual(active, NEVER_OUT)

    def test_inventory_covers_buyers_keys(self):
        keys = set(json.loads(read(BUYERS)).keys())
        _, rows = self.tables['rule_inventory']
        refs = {r['source_ref'] for r in rows if r['source_file'] == 'original/buyers.json'}
        self.assertEqual(keys - refs, set(), 'buyers.json keys missing from rule_inventory')

    def test_inventory_covers_every_rules_line(self):
        _, rows = self.tables['rule_inventory']
        refs = {r['source_ref'] for r in rows if r['source_file'] == 'original/RULES.md'}
        expected = parse_rules_refs()
        for n in range(1, 18):
            self.assertIn(f'§{n}', refs, f'RULES.md section {n} heading missing')
        self.assertEqual(set(expected) - refs, set(), 'RULES.md lines missing from rule_inventory')

    def test_inventory_destinations_valid(self):
        qs = set(question_ids())
        _, rows = self.tables['rule_inventory']
        for r in rows:
            d = r['destination']
            self.assertRegex(d, DEST_RX, f'{r["rule_id"]}: bad destination {d}')
            if d.startswith('table:'):
                self.assertIn(d[6:], self.tables, f'{r["rule_id"]}: table {d[6:]} does not exist')
            if d.startswith('conflict:'):
                self.assertIn(d[9:], qs, f'{r["rule_id"]}: {d} not in questions file')
                self.assertEqual(r['conflict_id'], d[9:])

    def test_headers_match_migration(self):
        cols = migration_columns()
        expected = set(self.tables) - REPO_ONLY
        self.assertEqual(set(cols), expected, 'migration tables differ from CSV files')
        for name in expected:
            header, rows = self.tables[name]
            mcols, notnull = cols[name]
            self.assertEqual([c for c in mcols if c != 'loaded_at'], header, f'{name}: CSV header != CREATE TABLE columns')
            for r in rows:
                for c in notnull - {'loaded_at'}:
                    self.assertTrue(r[c].strip(), f'{name} {r["rule_id"]}: {c} is NOT NULL in the migration but blank')

    def test_migration_has_rls_and_status_check(self):
        sql = read(MIGRATION)
        for name in set(self.tables) - REPO_ONLY:
            self.assertIn(f'alter table public.rules_{name} enable row level security;', sql)
            self.assertIn(f"constraint rules_{name}_status_chk check (status in ('active', 'open_question'))", sql)
        self.assertNotRegex(sql.lower(), r'\b(drop|truncate|delete|grant)\b')

    def test_numeric_columns_are_numeric(self):
        sql = read(MIGRATION)
        for m in re.finditer(r'create table public\.rules_(\w+) \((.*?)\n\);', sql, re.S):
            name = m.group(1)
            numeric = re.findall(r'^\s+(\w+) numeric', m.group(2), re.M)
            for r in self.tables[name][1]:
                for c in numeric:
                    if r[c] != '':
                        float(r[c])

    def test_seed_up_to_date(self):
        spec = importlib.util.spec_from_file_location('build_rules_seed', os.path.join(ROOT, 'scripts', 'build_rules_seed.py'))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(read(SEED), mod.build_seed(), 'seed file is stale: run python3 scripts/build_rules_seed.py')

    def test_no_secrets_in_tables(self):
        rx = re.compile(r'(sk-[A-Za-z0-9]{16,}|eyJ[A-Za-z0-9_-]{20,}|password\s*[:=]|api[_-]?key\s*[:=]|BEGIN [A-Z ]*PRIVATE KEY)', re.I)
        for path in glob.glob(os.path.join(RULES_DIR, '*.csv')) + [SEED, MIGRATION]:
            self.assertIsNone(rx.search(read(path)), f'possible secret in {path}')


if __name__ == '__main__':
    unittest.main()
