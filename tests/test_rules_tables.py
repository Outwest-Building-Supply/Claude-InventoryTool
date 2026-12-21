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
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES_DIR = os.path.join(ROOT, 'rules')
QUESTIONS = os.path.join(ROOT, 'docs', 'questions-for-max.md')
MIGRATION = os.path.join(ROOT, 'supabase', 'migrations', '20261211000000_rules_tables.sql')
SEED = os.path.join(ROOT, 'supabase', 'migrations', '20261211000001_rules_seed.sql')
MAX_ANSWERS = os.path.join(ROOT, 'supabase', 'migrations', '20261214000000_max_answers.sql')   # applied, frozen
Q18_FIX = os.path.join(ROOT, 'supabase', 'migrations', '20261215000000_q18_notes_fix.sql')      # applied, frozen
RULES_DELTA_1215 = os.path.join(ROOT, 'supabase', 'migrations', '20261215000001_rules_delta.sql')   # applied, frozen
RULES_DELTA_1217 = os.path.join(ROOT, 'supabase', 'migrations', '20261215000002_rules_delta.sql')   # applied, frozen
RULES_DELTA_PAIRS = os.path.join(ROOT, 'supabase', 'migrations', '20261217000002_rules_delta.sql')   # applied, frozen
RULES_DELTA_DEC21 = os.path.join(ROOT, 'supabase', 'migrations', '20261221000002_rules_delta_max_dec21.sql')   # frozen predecessor of NEW_DELTA (PR #40)
NEW_DELTA = os.path.join(ROOT, 'supabase', 'migrations', '20261221000003_pr40_rules_and_run_fallback.sql')     # write target (may not exist)
APPLIED_DELTAS = [MAX_ANSWERS, Q18_FIX, RULES_DELTA_1215, RULES_DELTA_1217, RULES_DELTA_PAIRS, RULES_DELTA_DEC21]   # frozen data deltas on top of the seed, in apply order
# Data deltas on top of the seed, in apply order (the new delta only once it has been written).
DELTAS = APPLIED_DELTAS + ([NEW_DELTA] if os.path.exists(NEW_DELTA) else [])
RULES_MIGRATIONS = [MIGRATION] + DELTAS   # schema, in apply order
Q18_NOTES_IDS = ['SK0298', 'SK0299', 'SK0300', 'SK0301', 'SK0302', 'SK0303', 'SK0307', 'SK0308']
RULES_MD = os.path.join(ROOT, 'original', 'RULES.md')
BUYERS = os.path.join(ROOT, 'original', 'buyers.json')

COMMON = ['source_file', 'source_ref', 'said_by', 'source_date', 'status', 'conflict_id', 'notes',
          'decision_ref', 'pending_on']
REQUIRED_NONBLANK = ['source_file', 'source_ref', 'said_by', 'source_date', 'status']
# active: used. open_question: waits on Max, never used. pending: answered, but a value or an
# outside load is still missing, never used. retired: kept for history, never used.
STATUSES = {'active', 'open_question', 'pending', 'retired'}
WITH_Q = {'open_question', 'pending'}
LATEST_DATE = dt.date(2026, 12, 21)   # Max's answers (12/14), follow-ups (12/15, 12/17) and his 12/21 order sheet review
# 2026-12-14: the answers to the 22 questions. 2026-12-15: Max's follow-up reply; each of its answers
# cites the original question it follows up. 2026-12-17: Max's rules of that day (SK0238 re-tagged
# to a hold, rule 4), citing the question it follows up (Q18). 2026-12-21: Max's order sheet review
# follow-up (PR #40: GJ hub defaults MM0665..MM0669 retired), citing the question it follows up (Q6).
DECISION_RX = r'^Max 2026-12-(1[457]|21) Q\d+$'
ANSWER_SOURCE = 'docs/questions-for-max.md'   # rows created from an answer cite the question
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
    """table name (without rules_ prefix) -> (ordered columns, set of NOT NULL columns),
    after every rules migration in order (create table, then alter table ... add column)."""
    out = {}
    for path in RULES_MIGRATIONS:
        sql = read(path)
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
        for m in re.finditer(r'^alter table public\.rules_(\w+) add column (\w+) ([^;]*);', sql, re.M):
            cols, notnull = out[m.group(1)]
            cols.append(m.group(2))
            if 'not null' in m.group(3):
                notnull.add(m.group(2))
    return out


def load_builder(root=ROOT):
    spec = importlib.util.spec_from_file_location('build_rules_seed', os.path.join(root, 'scripts', 'build_rules_seed.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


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
                self.assertLessEqual(d, LATEST_DATE, f'{name} {r["rule_id"]}: date in the future')
                self.assertRegex(r['source_date'], r'^\d{4}-\d{2}-\d{2}$')

    def test_status_values_and_conflict_ids(self):
        for name, (_, rows) in self.tables.items():
            for r in rows:
                self.assertIn(r['status'], STATUSES, f'{name} {r["rule_id"]}')
                if r['status'] in WITH_Q:
                    self.assertRegex(r['conflict_id'], r'^Q\d+$', f'{name} {r["rule_id"]}: {r["status"]} needs a Q id')
                else:
                    self.assertEqual(r['conflict_id'], '', f'{name} {r["rule_id"]}: {r["status"]} row has a conflict_id')
                if r['status'] == 'retired':
                    self.assertTrue(r['decision_ref'], f'{name} {r["rule_id"]}: retired row needs a decision_ref')
                if r['status'] == 'pending':
                    self.assertTrue(r['pending_on'], f'{name} {r["rule_id"]}: pending row needs pending_on')
                if r['decision_ref']:
                    self.assertRegex(r['decision_ref'], DECISION_RX, f'{name} {r["rule_id"]}')

    def test_source_files_exist(self):
        for name, (_, rows) in self.tables.items():
            for r in rows:
                self.assertTrue(os.path.exists(os.path.join(ROOT, r['source_file'])), f'{name} {r["rule_id"]}: {r["source_file"]}')
                if r['source_file'] == ANSWER_SOURCE:
                    # A row created from Max's answer cites the question it answers; a later
                    # follow-up on the same question may update its decision_ref date.
                    self.assertRegex(r['source_ref'], r'^Q\d+$', f'{name} {r["rule_id"]}')
                    m = re.match(r'^Max (\d{4}-\d{2}-\d{2}) (Q\d+)$', r['decision_ref'])
                    self.assertIsNotNone(m, f'{name} {r["rule_id"]}')
                    self.assertEqual(m.group(2), r['source_ref'], f'{name} {r["rule_id"]}')
                    self.assertGreaterEqual(m.group(1), r['source_date'], f'{name} {r["rule_id"]}')
                else:
                    self.assertTrue(r['source_file'].startswith('original/') or r['source_file'] == 'STATUS.md', f'{name} {r["rule_id"]}: source must be in original/ or STATUS.md')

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
                if r['decision_ref']:
                    q = r['decision_ref'].rsplit(' ', 1)[1]
                    self.assertIn(q, qs, f'{name} {r["rule_id"]}: {q} not in questions file')
                    used.add(q)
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
            if f'create table public.rules_{name} ' in sql:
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

    def test_applied_seed_frozen(self):
        # 20261211000001_rules_seed.sql was applied to production on 2026-12-11: never edit it.
        mod = load_builder()
        text = read(SEED)
        self.assertEqual(mod.seed_sha256(text), mod.SEED_SHA256, 'the applied seed migration changed')
        self.assertEqual(mod.format_seed(mod.parse_seed(text)), text, 'seed parser does not round-trip')

    def test_applied_deltas_frozen(self):
        # 20261214000000_max_answers.sql, 20261215000000_q18_notes_fix.sql and
        # 20261215000001_rules_delta.sql are applied to production: never edit or regenerate them.
        # All three are pinned, in apply order.
        mod = load_builder()
        self.assertEqual(mod.seed_sha256(read(MAX_ANSWERS)), mod.MAX_ANSWERS_SHA256,
                         'the applied max_answers migration changed')
        self.assertEqual(mod.seed_sha256(read(Q18_FIX)), mod.Q18_NOTES_FIX_SHA256,
                         'the applied q18_notes_fix migration changed')
        self.assertEqual(mod.seed_sha256(read(RULES_DELTA_1215)), mod.RULES_DELTA_1215_SHA256,
                         'the applied 20261215000001 rules_delta migration changed')
        self.assertEqual(mod.seed_sha256(read(RULES_DELTA_1217)), mod.RULES_DELTA_1217_SHA256,
                         'the applied 20261215000002 rules_delta migration changed')
        self.assertEqual(mod.seed_sha256(read(RULES_DELTA_PAIRS)), mod.RULES_DELTA_PAIRS_SHA256,
                         'the applied 20261217000002 rules_delta migration changed')
        self.assertEqual(mod.seed_sha256(read(RULES_DELTA_DEC21)), mod.RULES_DELTA_DEC21_SHA256,
                         'the frozen 20261221000002 rules_delta_max_dec21 migration changed')
        self.assertEqual(mod.APPLIED_DELTAS, [(MAX_ANSWERS, mod.MAX_ANSWERS_SHA256),
                                              (Q18_FIX, mod.Q18_NOTES_FIX_SHA256),
                                              (RULES_DELTA_1215, mod.RULES_DELTA_1215_SHA256),
                                              (RULES_DELTA_1217, mod.RULES_DELTA_1217_SHA256),
                                              (RULES_DELTA_PAIRS, mod.RULES_DELTA_PAIRS_SHA256),
                                              (RULES_DELTA_DEC21, mod.RULES_DELTA_DEC21_SHA256)])
        self.assertEqual(mod.applied_files(), [(SEED, mod.SEED_SHA256)] + mod.APPLIED_DELTAS)
        self.assertEqual(mod.DELTA_PATH, NEW_DELTA)
        self.assertNotIn(mod.DELTA_PATH, [p for p, _ in mod.applied_files()])
        self.assertFalse(os.path.exists(mod.DELTA_PATH) and mod.file_sha256(mod.DELTA_PATH) in {h for _, h in mod.applied_files()})
        self.assertEqual(mod.frozen_problems(), [])
        self.assertIn('NOT applied', mod.DELTA_HEADER)

    def test_delta_migration_up_to_date(self):
        mod = load_builder()
        # New delta: if the CSVs equal the applied state there is no file and none is needed;
        # otherwise it must exist and match what the generator produces in memory.
        expected = mod.build_delta_file()
        if os.path.exists(NEW_DELTA):
            self.assertEqual(read(NEW_DELTA), expected,
                             'delta migration is stale: run python3 scripts/build_rules_seed.py')
        else:
            self.assertIsNone(expected, 'CSVs changed but no new delta: run python3 scripts/build_rules_seed.py')
        self.assertTrue(mod.check()[0], mod.check()[1])
        # Applied deltas: the generator still reproduces each data block from the state before it
        # to the state after it, so the replay in baseline() is faithful.
        state = mod.parse_seed(read(SEED))
        for path in APPLIED_DELTAS:
            _, data, _ = mod.split_delta(read(path))
            after = mod.apply_delta_data(state, data)
            regenerated = '\n' + mod.build_delta_data(state, after)
            if path in (RULES_DELTA_1215, RULES_DELTA_DEC21):
                # Frozen as written. 1215: its SET clauses list columns in CSV header order;
                # DEC21: its INSERT column list is in CSV header order (item_skips expires_on
                # before decision_ref). The generator lists them in table order after a replay,
                # so compare what the statements do.
                self.assertEqual(mod.apply_delta_data(state, regenerated), after,
                                 f'{os.path.basename(path)} does not replay to the same state')
            else:
                self.assertEqual(data, regenerated,
                                 f'{os.path.basename(path)} data block does not round-trip through apply_delta_data')
            state = after
        self.assertEqual(state, mod.baseline())

    def test_delta_replayed_on_seed_equals_csvs(self):
        """Independent of the generator: replay the SQL in both delta files, in order,
        on the applied seed and compare with the CSVs, row by row and column by column."""
        mod = load_builder()
        base = mod.parse_seed(read(SEED))
        db = {n: {r[0]: dict(zip(h, r)) for r in rows} for n, (h, rows) in base.items()}
        for path in DELTAS:
            _, data, _ = mod.split_delta(read(path))
            self._replay(mod, db, data)
        for name, (header, rows) in self.tables.items():
            if name in REPO_ONLY:
                continue
            got = db.get(name, {})
            self.assertEqual(sorted(got), sorted(r['rule_id'] for r in rows), f'{name}: rule_ids differ after replay')
            for r in rows:
                for c in header:
                    self.assertEqual(got[r['rule_id']].get(c, ''), r[c], f'{name} {r["rule_id"]} {c}')

    def _replay(self, mod, db, text):
        pos = 0
        ins = re.compile(r'insert into public\.rules_(\w+) \(([^)]*)\) values\n')
        upd = re.compile(r"update public\.rules_(\w+) set (.*) where rule_id = '([^']*)';$", re.M)
        dele = re.compile(r'delete from public\.rules_(\w+) where rule_id in \((.*)\);$', re.M)
        for line_m in re.finditer(r'^(insert|update|delete) .*$', text, re.M):
            if line_m.start() < pos:
                continue
            kind = line_m.group(1)
            if kind == 'insert':
                m = ins.match(text, line_m.start())
                cols = [c.strip() for c in m.group(2).split(',')]
                rows, pos = mod._parse_tuples(text, m.end())
                for r in rows:
                    self.assertNotIn(r[0], db.setdefault(m.group(1), {}), f'insert of existing {r[0]}')
                    db[m.group(1)][r[0]] = dict(zip(cols, r))
            elif kind == 'update':
                m = upd.match(text, line_m.start())
                self.assertIsNotNone(m, line_m.group(0)[:80])
                row = db[m.group(1)][m.group(3)]
                sets = m.group(2)
                for cm in re.finditer(r"(\w+) = (NULL|'(?:[^']|'')*')(?:, |$)", sets):
                    v = cm.group(2)
                    row[cm.group(1)] = '' if v == 'NULL' else v[1:-1].replace("''", "'")
            else:
                m = dele.match(text, line_m.start())
                for rid in re.findall(r"'([^']*)'", m.group(2)):
                    del db[m.group(1)][rid]

    def test_delta_migration_safe(self):
        sql = read(MAX_ANSWERS)
        low = sql.lower()
        # Applied state: the file is byte-for-byte the one applied to production (its pin).
        mod = load_builder()
        self.assertEqual(mod.file_sha256(MAX_ANSWERS), mod.MAX_ANSWERS_SHA256)
        self.assertNotRegex(low, r'\b(truncate|grant|drop table|drop column|alter table [^;]* rename)\b')
        for m in re.finditer(r'^\s*drop\b.*$', low, re.M):
            self.fail(f'unexpected drop: {m.group(0)}')
        for m in re.finditer(r'\bdrop\b[^;]*;', low):
            self.assertRegex(m.group(0), r'^drop constraint rules_\w+_(status|conflict)_chk;$')
        # The only deletes are rows moved to rules_vendor_notes (Q3 STI, Q21 Wind-Lock).
        deletes = re.findall(r'^delete from public\.rules_(\w+) where rule_id in \((.*)\);$', sql, re.M)
        self.assertEqual(sorted(deletes), [('item_skips', "'SK0444'"), ('vendor_minimums', "'VM0012', 'VM0013'")])
        for name in ('vendor_notes', 'notes_archive'):
            self.assertIn(f'alter table public.rules_{name} enable row level security;', sql)

    def test_q18_notes_fix_only_updates_notes(self):
        # 20261215000000_q18_notes_fix.sql: no schema change, no deletes, no inserts; exactly one
        # UPDATE per listed rule_id in rules_item_skips, and it sets notes only.
        mod = load_builder()
        sql = read(Q18_FIX)
        # Applied state: the file is byte-for-byte the one applied to production (its pin).
        self.assertEqual(mod.file_sha256(Q18_FIX), mod.Q18_NOTES_FIX_SHA256)
        head, data, tail = mod.split_delta(sql)
        stmts = [line for line in data.split('\n') if line and not line.startswith('--')]
        rx = re.compile(r"^update public\.rules_item_skips set notes = '(?:[^']|'')*' where rule_id = '(SK\d{4})';$")
        ids = []
        for line in stmts:
            m = rx.match(line)
            self.assertIsNotNone(m, f'unexpected statement: {line[:80]}')
            ids.append(m.group(1))
        self.assertEqual(ids, Q18_NOTES_IDS)
        code = [line for line in (head + tail).split('\n') if line.strip() and not line.startswith('--')]
        self.assertEqual(code, [], 'the hand-written part must hold comments only')

    def test_rules_delta_1215_updates_and_inserts_only(self):
        # 20261215000001_rules_delta.sql (Max's 2026-12-15 reply): applied to production, frozen.
        # Data only: UPDATEs and INSERTs into rules tables, no deletes, no schema change; the
        # hand-written head and tail hold comments only. (Its own header still says NOT applied;
        # the file is frozen, so that text is not edited.)
        self.assertTrue(os.path.exists(RULES_DELTA_1215), 'the 2026-12-15 delta must exist')
        mod = load_builder()
        sql = read(RULES_DELTA_1215)
        head, data, tail = mod.split_delta(sql)
        code = [line for line in (head + tail).split('\n') if line.strip() and not line.startswith('--')]
        self.assertEqual(code, [], 'the hand-written part must hold comments only')
        for line in data.split('\n'):
            if not line or line.startswith('--') or line.startswith('  ('):
                continue
            self.assertRegex(line, r'^(update public\.rules_\w+ set |insert into public\.rules_\w+ \()',
                             f'unexpected statement: {line[:80]}')
        self.assertNotRegex(sql.lower(), r'\b(delete from|drop|alter table|truncate|grant|create)\b')

    def test_no_secrets_in_tables(self):
        rx = re.compile(r'(sk-[A-Za-z0-9]{16,}|eyJ[A-Za-z0-9_-]{20,}|password\s*[:=]|api[_-]?key\s*[:=]|BEGIN [A-Z ]*PRIVATE KEY)', re.I)
        for path in glob.glob(os.path.join(RULES_DIR, '*.csv')) + [SEED, MIGRATION] + DELTAS:
            self.assertIsNone(rx.search(read(path)), f'possible secret in {path}')


class WriteModeTest(unittest.TestCase):
    """scripts/build_rules_seed.py write mode never touches an applied migration.
    Runs against a temporary copy of rules/, supabase/migrations/ and the script, so the
    real repository is never written."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='rules_seed_test_')
        self.addCleanup(shutil.rmtree, self.tmp)
        shutil.copytree(RULES_DIR, os.path.join(self.tmp, 'rules'))
        shutil.copytree(os.path.join(ROOT, 'supabase', 'migrations'), os.path.join(self.tmp, 'supabase', 'migrations'))
        os.makedirs(os.path.join(self.tmp, 'scripts'))
        shutil.copy2(os.path.join(ROOT, 'scripts', 'build_rules_seed.py'), os.path.join(self.tmp, 'scripts'))
        self.mod = load_builder(self.tmp)
        self.migrations = os.path.join(self.tmp, 'supabase', 'migrations')
        self.assertTrue(self.mod.DELTA_PATH.startswith(self.tmp))
        # Start from the applied state: if a not-yet-applied delta exists, drop it from the temp
        # copy and write the applied state (baseline) into the temp CSVs. The real repo is untouched.
        if os.path.exists(self.mod.DELTA_PATH):
            os.remove(self.mod.DELTA_PATH)
            for name, (header, rows) in self.mod.baseline().items():
                with open(os.path.join(self.tmp, 'rules', f'{name}.csv'), 'w', newline='') as f:
                    w = csv.writer(f, lineterminator='\n')
                    w.writerow(header)
                    w.writerows(rows)

    def run_script(self, *args):
        return subprocess.run([sys.executable, '-I', os.path.join(self.tmp, 'scripts', 'build_rules_seed.py'), *args],
                              capture_output=True, text=True, cwd=self.tmp)

    def snapshot(self):
        """name -> bytes for every migration file in the temp copy."""
        out = {}
        for name in sorted(os.listdir(self.migrations)):
            with open(os.path.join(self.migrations, name), 'rb') as f:
                out[name] = f.read()
        return out

    def edit_csv_cell(self, table, column, value):
        """Change one cell of the first row of rules/<table>.csv in the temp copy. Returns its rule_id."""
        path = os.path.join(self.tmp, 'rules', f'{table}.csv')
        with open(path, newline='') as f:
            rows = list(csv.reader(f))
        col = rows[0].index(column)
        self.assertNotEqual(rows[1][col], value)
        rows[1][col] = value
        with open(path, 'w', newline='') as f:
            csv.writer(f, lineterminator='\n').writerows(rows)
        return rows[1][0]

    def test_no_change_writes_nothing(self):
        before = self.snapshot()
        r = self.run_script('--check')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.snapshot(), before, 'write mode changed or created a file with no CSV change')
        self.assertFalse(os.path.exists(self.mod.DELTA_PATH))

    def test_csv_change_writes_only_new_delta(self):
        before = self.snapshot()
        rid = self.edit_csv_cell('item_skips', 'notes', "test note, with 'quotes'")
        r = self.run_script('--check')
        self.assertEqual(r.returncode, 1, '--check must fail until the new delta is written')
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        after = self.snapshot()
        new_name = os.path.basename(self.mod.DELTA_PATH)
        self.assertEqual(set(after) - set(before), {new_name}, 'write mode must create only the new delta')
        for name, data in before.items():
            self.assertEqual(after[name], data, f'{name} changed: applied files must stay byte-identical')
        r = self.run_script('--check')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # Second run is a no-op on the written file.
        self.assertEqual(self.run_script().returncode, 0)
        self.assertEqual(self.snapshot(), after)
        text = after[new_name].decode()
        self.assertTrue(text.startswith(self.mod.DELTA_HEADER))
        _, data, _ = self.mod.split_delta(text)
        stmts = [line for line in data.split('\n') if line and not line.startswith('--')]
        self.assertEqual(stmts, [f"update public.rules_item_skips set notes = 'test note, with ''quotes''' "
                                 f"where rule_id = '{rid}';"])

    def test_in_memory_change_produces_only_that_delta(self):
        before = self.snapshot()
        base = self.mod.baseline()
        current = {n: (list(h), [list(r) for r in rows]) for n, (h, rows) in self.mod.read_csv_tables().items()}
        self.assertFalse(self.mod.has_statements(self.mod.build_delta_data(base, current)),
                         'CSVs should equal the applied state')
        header, rows = current['never_out']
        col = header.index('notes')
        rows[0][col] = 'changed in memory'
        data = self.mod.build_delta_data(base, current)
        stmts = [line for line in data.split('\n') if line and not line.startswith('--')]
        self.assertEqual(stmts, [f"update public.rules_never_out set notes = 'changed in memory' "
                                 f"where rule_id = '{rows[0][0]}';"])
        replayed = self.mod.apply_delta_data(base, data)
        r_header, r_rows = replayed['never_out']
        got = {r[0]: dict(zip(r_header, r)) for r in r_rows}
        self.assertEqual(sorted(got), sorted(r[0] for r in rows))
        for r in rows:
            for c, v in zip(header, r):
                self.assertEqual(got[r[0]].get(c, ''), v, f'never_out {r[0]} {c}')
        self.assertEqual(self.snapshot(), before, 'building a delta in memory must write nothing')

    def test_refuses_applied_target(self):
        self.edit_csv_cell('item_skips', 'notes', 'would be written')
        before = self.snapshot()
        for path, _ in self.mod.applied_files():
            self.mod.DELTA_PATH = path
            with self.assertRaises(self.mod.RefuseWrite):
                self.mod.write_delta()
            self.assertFalse(self.mod.check()[0])
        self.assertEqual(self.snapshot(), before)

    def test_refuses_target_matching_a_pin(self):
        # A differently named file whose content is an applied migration is refused too.
        self.edit_csv_cell('item_skips', 'notes', 'would be written')
        shutil.copy2(os.path.join(self.migrations, os.path.basename(Q18_FIX)), self.mod.DELTA_PATH)
        before = self.snapshot()
        with self.assertRaises(self.mod.RefuseWrite):
            self.mod.write_delta()
        r = self.run_script()
        self.assertEqual(r.returncode, 1)
        self.assertIn('refusing', r.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_check_detects_changed_applied_file(self):
        path = os.path.join(self.migrations, os.path.basename(Q18_FIX))
        with open(path, 'a') as f:
            f.write('-- tampered\n')
        before = self.snapshot()
        self.assertEqual(self.mod.frozen_problems(), [os.path.basename(Q18_FIX)])
        self.assertEqual(self.run_script('--check').returncode, 1)
        r = self.run_script()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.snapshot(), before)


if __name__ == '__main__':
    unittest.main()
