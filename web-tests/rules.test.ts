// PR #36 Rules tab: catalog, gating, validation, writes with audit, revert,
// permission errors and process rules. Made-up placeholder data only; the
// real rules/*.csv files are read for their header line (column names) only.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, it } from 'node:test';
import type { AuthUser } from '../src/lib/api/handlers.ts';
import {
  handleRulesCreate, handleRulesGet, handleRulesRevert, handleRulesUpdate, localDate, RulesStoreError,
  type NewAuditEntry, type RulesDeps, type RulesErrorKind, type RulesStore,
} from '../src/lib/api/rulesHandlers.ts';
import { canEditRules, ruleEditors } from '../src/lib/env.ts';
import { filterProcessRules, loadProcessRules, parseCsv } from '../src/lib/processRules.ts';
import {
  GROUPS, PROCESS_RULES, RULES_TABLES, TABLE_KEYS, rowChanges, tableDef, yardTokens, type AuditEntry, type Row,
} from '../src/lib/rulesCatalog.ts';
import { isIsoDate, validateRow } from '../src/lib/rulesValidate.ts';
import { classify } from '../src/lib/server/rulesStore.ts';

const ROOT = path.resolve(import.meta.dirname, '..');
const EXPECTED_TABLES = [
  'email_routing', 'history_merges', 'hub_items', 'item_skips', 'item_weights', 'jm_truck_factors', 'minmax_overrides',
  'never_out', 'notes_archive', 'pack_sizes', 'people', 'storage_caps', 'supplier_overrides', 'vendor_minimums',
  'vendor_notes', 'yards',
].map((t) => `rules_${t}`);

// ---------------------------------------------------------------- fake store

type Fail = Partial<Record<keyof RulesStore, RulesErrorKind>>;

class FakeStore implements RulesStore {
  tables = new Map<string, Map<string, Row>>();
  audit: AuditEntry[] = [];
  fail: Fail = {};
  calls: string[] = [];
  constructor() {
    for (const k of TABLE_KEYS) this.tables.set(k, new Map());
  }
  private t(table: string) {
    const m = this.tables.get(table);
    if (!m) throw new RulesStoreError('missing');
    return m;
  }
  private maybe(op: keyof RulesStore) {
    this.calls.push(op);
    const k = this.fail[op];
    if (k) throw new RulesStoreError(k, k === 'permission' ? '42501' : null);
  }
  seed(table: string, row: Row) {
    this.t(table).set(String(row.rule_id), { ...row, loaded_at: '2026-01-01T00:00:00Z' });
  }
  async countRows(table: string) { this.maybe('countRows'); return this.t(table).size; }
  async listRows(table: string) { this.maybe('listRows'); return [...this.t(table).values()]; }
  async getRow(table: string, id: string) { this.maybe('getRow'); const r = this.t(table).get(id); return r ? { ...r } : null; }
  async insertRow(table: string, row: Row) {
    this.maybe('insertRow');
    const m = this.t(table);
    if (m.has(String(row.rule_id))) throw new RulesStoreError('duplicate', '23505');
    const out = { ...row, loaded_at: '2026-01-02T00:00:00Z' };
    m.set(String(row.rule_id), out);
    return { ...out };
  }
  async updateRow(table: string, id: string, values: Row) {
    this.maybe('updateRow');
    const m = this.t(table);
    const cur = m.get(id);
    if (!cur) throw new RulesStoreError('missing', 'NOROW');
    const out = { ...cur, ...values };
    m.set(id, out);
    return { ...out };
  }
  async deleteRow(table: string, id: string) {
    this.maybe('deleteRow');
    if (!this.t(table).delete(id)) throw new RulesStoreError('missing', 'NOROW');
  }
  async recentAudit(limit: number, table?: string) {
    this.maybe('recentAudit');
    return this.audit.filter((a) => !table || a.table_name === table).slice().reverse().slice(0, limit);
  }
  async getAudit(id: number) { this.maybe('getAudit'); return this.audit.find((a) => a.id === id) ?? null; }
  async insertAudit(e: NewAuditEntry) {
    this.maybe('insertAudit');
    const saved: AuditEntry = { ...e, id: this.audit.length + 1, created_at: `2026-01-02T00:00:0${this.audit.length}Z` };
    this.audit.push(saved);
    return saved;
  }
}

const VIEWER: AuthUser = { id: 'u-1', email: 'viewer@example.test' };
const EDITOR: AuthUser = { id: 'u-2', email: 'Editor@Example.test' };
const EDITOR_EMAIL = 'editor@example.test';

function deps(user: AuthUser | null, opts: { missing?: string[]; allowed?: boolean; editors?: string; store?: FakeStore } = {}) {
  const store = opts.store ?? new FakeStore();
  const env = { PLANNER_RULE_EDITORS: opts.editors };
  let used = 0;
  const d: RulesDeps = {
    missingConfig: () => opts.missing ?? [],
    getUser: async () => user,
    isAllowed: () => opts.allowed ?? true,
    canEdit: (u) => canEditRules(u.email, env),
    store: () => { used++; return store; },
    processRules: async (dest) => filterProcessRules(parseCsv(INVENTORY), dest),
    now: () => new Date('2026-01-02T18:00:00Z'),
    random: () => 'abc123',
  };
  return { d, store, used: () => used };
}

const INVENTORY = [
  'rule_id,summary,destination,source_file,source_ref,said_by,source_date,status,conflict_id,notes,decision_ref,pending_on',
  'PR-1,"Formula one, with a comma",process,f.md,s1,Person A,2026-01-01,active,,,,',
  'PR-2,"A check ""quoted""",check:session7,f.md,s2,Person B,2026-01-01,active,,,,',
  'PR-3,Lives in a table,table:pack_sizes,f.md,s3,Person A,2026-01-01,active,,,,',
  'PR-4,Old one,superseded,f.md,s4,Person A,2026-01-01,retired,,,D-1,',
].join('\n');

const url = (q = '') => `http://localhost/api/rules${q}`;
const get = (q = '') => new Request(url(q));
const send = (method: string, body: unknown, p = '/api/rules', type = 'application/json') =>
  new Request(`http://localhost${p}`, { method, headers: { 'content-type': type }, body: JSON.stringify(body) });

const MM = 'rules_minmax_overrides';
function mmRow(id: string, extra: Row = {}): Row {
  return {
    rule_id: id, yard: 'YARD-A', item: 'ITEM-001', min_qty: 2, max_qty: 6, reason: null, source_file: 'f.csv', source_ref: 'r',
    said_by: 'Person A', source_date: '2026-01-01', status: 'active', conflict_id: null, notes: null, decision_ref: null, pending_on: null,
    ...extra,
  };
}
const newMm = (extra: Row = {}) => ({ yard: 'YARD-B', item: 'ITEM-002', min_qty: 1, max_qty: 4, status: 'active', ...extra });

// ---------------------------------------------------------------- catalog

describe('catalog', () => {
  it('has exactly the 16 rules tables', () => {
    assert.deepEqual([...TABLE_KEYS].sort(), EXPECTED_TABLES);
  });
  it('maps every table and process rules exactly once across the 5 groups', () => {
    assert.equal(GROUPS.length, 5);
    const all = GROUPS.flatMap((g) => g.tables);
    assert.equal(all.length, 17);
    assert.deepEqual([...new Set(all)].sort(), [...EXPECTED_TABLES, PROCESS_RULES].sort());
    assert.deepEqual(GROUPS[4].tables, [PROCESS_RULES]);
  });
  for (const t of RULES_TABLES) {
    it(`${t.key}: columns match rules/${t.csv}.csv header (names only)`, () => {
      const header = readFileSync(path.join(ROOT, 'rules', `${t.csv}.csv`), 'utf8').split(/\r?\n/, 1)[0].split(',');
      assert.deepEqual(t.columns.map((c) => c.name), header);
      assert.equal(t.key, `rules_${t.csv}`);
      if (t.yardColumn) assert.ok(header.includes(t.yardColumn));
      for (const c of t.columns) if (['source_file', 'source_ref', 'said_by', 'source_date', 'rule_id'].includes(c.name)) assert.equal(c.editable, false);
      assert.ok(t.title && t.description);
    });
  }
  it('rule_inventory.csv has the columns the process view shows', () => {
    const header = readFileSync(path.join(ROOT, 'rules', 'rule_inventory.csv'), 'utf8').split(/\r?\n/, 1)[0].split(',');
    for (const c of ['rule_id', 'summary', 'destination', 'status']) assert.ok(header.includes(c));
  });
  it('rowChanges and yardTokens', () => {
    assert.deepEqual(rowChanges(MM, mmRow('X'), mmRow('X', { max_qty: 8 })), [{ column: 'max_qty', before: '6', after: '8' }]);
    assert.equal(rowChanges(MM, null, mmRow('X')).length > 3, true);
    assert.deepEqual(yardTokens('A, B; C'), ['A', 'B', 'C']);
  });
});

// ---------------------------------------------------------------- env

describe('PLANNER_RULE_EDITORS', () => {
  it('is a case-insensitive comma list; unset or blank means nobody', () => {
    assert.deepEqual(ruleEditors({ PLANNER_RULE_EDITORS: ' A@x.test , b@x.test,' }), ['a@x.test', 'b@x.test']);
    assert.equal(canEditRules('a@X.TEST', { PLANNER_RULE_EDITORS: 'a@x.test' }), true);
    assert.equal(canEditRules('c@x.test', { PLANNER_RULE_EDITORS: 'a@x.test' }), false);
    assert.equal(canEditRules('a@x.test', {}), false);
    assert.equal(canEditRules('a@x.test', { PLANNER_RULE_EDITORS: '  ' }), false);
    assert.equal(canEditRules(null, { PLANNER_RULE_EDITORS: 'a@x.test' }), false);
  });
});

// ---------------------------------------------------------------- gating

const WRITES = [
  ['POST', (d: RulesDeps) => handleRulesCreate(send('POST', { table: MM, row: newMm(), reason: 'r' }), d)],
  ['PATCH', (d: RulesDeps) => handleRulesUpdate(send('PATCH', { table: MM, rule_id: 'MM-1', changes: { max_qty: 9 }, reason: 'r' }), d)],
  ['revert', (d: RulesDeps) => handleRulesRevert(send('POST', { audit_id: 1 }, '/api/rules/revert'), d)],
] as const;

describe('auth gating', () => {
  for (const [name, call] of [['GET', (d: RulesDeps) => handleRulesGet(get(), d)] as const, ...WRITES]) {
    it(`${name}: 401 signed out, 403 not allowlisted, 503 not configured; store untouched`, async () => {
      let x = deps(null, { editors: EDITOR_EMAIL });
      let res = await call(x.d);
      assert.equal(res.status, 401);
      assert.equal(res.headers.get('cache-control'), 'no-store');
      assert.equal(x.used(), 0);
      x = deps(EDITOR, { allowed: false, editors: EDITOR_EMAIL });
      res = await call(x.d);
      assert.equal(res.status, 403);
      assert.deepEqual(await res.json(), { error: 'forbidden' });
      assert.equal(x.used(), 0);
      x = deps(EDITOR, { missing: ['SUPABASE_SERVICE_ROLE_KEY'], editors: EDITOR_EMAIL });
      res = await call(x.d);
      assert.equal(res.status, 503);
      assert.equal(x.used(), 0);
    });
  }
  for (const [name, call] of WRITES) {
    it(`${name}: 403 forbidden_editor when not an editor or PLANNER_RULE_EDITORS is unset`, async () => {
      for (const [user, editors] of [[VIEWER, EDITOR_EMAIL], [EDITOR, undefined], [EDITOR, '']] as const) {
        const x = deps(user, { editors });
        const res = await call(x.d);
        assert.equal(res.status, 403);
        assert.equal((await res.json()).error, 'forbidden_editor');
        assert.equal(x.used(), 0);
      }
    });
  }
  it('GET is allowed for viewers with canEdit false', async () => {
    const x = deps(VIEWER, { editors: EDITOR_EMAIL });
    const res = await handleRulesGet(get(), x.d);
    assert.equal(res.status, 200);
    const b = await res.json();
    assert.equal(b.canEdit, false);
    assert.equal(b.rulesAccess, 'ok');
  });
  it('GET says canEdit true for an editor (case-insensitive)', async () => {
    const b = await (await handleRulesGet(get(), deps(EDITOR, { editors: EDITOR_EMAIL.toUpperCase() }).d)).json();
    assert.equal(b.canEdit, true);
  });
});

// ---------------------------------------------------------------- validation

async function post(body: unknown, x = deps(EDITOR, { editors: EDITOR_EMAIL })) {
  const res = await handleRulesCreate(send('POST', body), x.d);
  return { res, b: await res.json(), x };
}

describe('validation', () => {
  const cases: [string, unknown, string][] = [
    ['unknown table', { table: 'rules_nope', row: newMm(), reason: 'r' }, 'unknown_table'],
    ['process_rules write', { table: PROCESS_RULES, row: {}, reason: 'r' }, 'read_only_table'],
    ['read-only archive', { table: 'rules_notes_archive', row: {}, reason: 'r' }, 'read_only_table'],
    ['missing reason', { table: MM, row: newMm() }, 'reason_required'],
    ['blank reason', { table: MM, row: newMm(), reason: '   ' }, 'reason_required'],
    ['unknown column', { table: MM, row: newMm({ secret_col: 1 }), reason: 'r' }, 'unknown_column'],
    ['loaded_at is not writable', { table: MM, row: newMm({ loaded_at: 'x' }), reason: 'r' }, 'unknown_column'],
  ];
  for (const [name, body, code] of cases) {
    it(`400 ${name}`, async () => {
      const { res, b, x } = await post(body);
      assert.equal(res.status, 400);
      assert.equal(b.error, code);
      assert.equal(x.store.audit.length, 0);
    });
  }
  const rowCases: [string, Row, string, string][] = [
    ['min_qty > max_qty', newMm({ min_qty: 9, max_qty: 3 }), 'min_qty', 'min_above_max'],
    ['invalid status', newMm({ status: 'maybe' }), 'status', 'invalid_status'],
    ['pending without Q conflict_id', newMm({ status: 'pending' }), 'conflict_id', 'conflict_id_required'],
    ['open_question with a non-Q id', newMm({ status: 'open_question', conflict_id: 'X12' }), 'conflict_id', 'conflict_id_required'],
    ['active with a Q conflict_id', newMm({ conflict_id: 'Q4' }), 'conflict_id', 'conflict_id_not_allowed'],
    ['retired without decision_ref', newMm({ status: 'retired' }), 'decision_ref', 'decision_ref_required'],
    ['negative number', newMm({ min_qty: -1 }), 'min_qty', 'negative'],
    ['not a number', newMm({ max_qty: 'lots' }), 'max_qty', 'not_a_number'],
    ['missing required yard', newMm({ yard: '' }), 'yard', 'required'],
    ['bad rule_id', newMm({ rule_id: 'bad id!' }), 'rule_id', 'invalid_rule_id'],
  ];
  for (const [name, row, column, code] of rowCases) {
    it(`400 ${name}`, async () => {
      const { res, b, x } = await post({ table: MM, row, reason: 'r' });
      assert.equal(res.status, 400);
      assert.equal(b.error, 'invalid_row');
      assert.ok(b.errors.some((e: { column: string; code: string }) => e.column === column && e.code === code), JSON.stringify(b.errors));
      assert.equal(x.store.tables.get(MM)!.size, 0);
    });
  }
  it('enum, date and regex checks', () => {
    const skips = tableDef('rules_item_skips')!;
    const base = { rule_id: 'S-1', yard: 'Y', item: 'I', match_type: 'code', skip_type: 'skip', source_file: 'f', source_ref: 'r', said_by: 's', source_date: '2026-01-01', status: 'active' };
    assert.deepEqual(validateRow(skips, base).errors, []);
    assert.equal(validateRow(skips, { ...base, skip_duration: 'forever' }).errors[0].code, 'invalid_option');
    assert.equal(validateRow(skips, { ...base, expires_on: '2026-02-30' }).errors[0].code, 'invalid_date');
    assert.equal(validateRow(skips, { ...base, match_type: 'desc_regex', item: '([' }).errors[0].code, 'invalid_pattern');
    assert.equal(isIsoDate('2024-02-29'), true);
    assert.equal(isIsoDate('2026-1-01'), false);
  });
  it('error bodies never echo submitted values', async () => {
    const { b } = await post({ table: MM, row: newMm({ min_qty: 99999, max_qty: 11111, yard: '' }), reason: 'r' });
    const s = JSON.stringify(b);
    assert.ok(!s.includes('99999') && !s.includes('11111'));
  });
  it('rejects a non-JSON content type (no form posts)', async () => {
    const x = deps(EDITOR, { editors: EDITOR_EMAIL });
    const res = await handleRulesCreate(send('POST', { table: MM, row: newMm(), reason: 'r' }, '/api/rules', 'text/plain'), x.d);
    assert.equal(res.status, 400);
    assert.equal((await res.json()).error, 'invalid_json');
  });
  it('PATCH validates the merged row and locks rule_id and provenance', async () => {
    const x = deps(EDITOR, { editors: EDITOR_EMAIL });
    x.store.seed(MM, mmRow('MM-1'));
    const patch = (changes: Row) => handleRulesUpdate(send('PATCH', { table: MM, rule_id: 'MM-1', changes, reason: 'r' }), x.d);
    let res = await patch({ min_qty: 10 });
    assert.equal(res.status, 400);
    assert.equal((await res.json()).errors[0].code, 'min_above_max');
    res = await patch({ said_by: 'Someone else' });
    assert.deepEqual(await res.json(), { error: 'read_only_column', columns: ['said_by'] });
    res = await patch({ rule_id: 'MM-2' });
    assert.equal((await res.json()).error, 'read_only_column');
    res = await patch({ max_qty: 6 });
    assert.equal((await res.json()).error, 'no_changes');
    res = await patch({ nope: 1 });
    assert.equal((await res.json()).error, 'unknown_column');
    res = await handleRulesUpdate(send('PATCH', { table: MM, rule_id: 'MM-404', changes: { max_qty: 9 }, reason: 'r' }), x.d);
    assert.equal(res.status, 404);
    assert.equal(x.store.audit.length, 0);
  });
  it('409 conflicting_rule: one active min/max per yard and item', async () => {
    const x = deps(EDITOR, { editors: EDITOR_EMAIL });
    x.store.seed(MM, mmRow('MM-1', { yard: 'YARD-B', item: 'ITEM-002' }));
    let r = await post({ table: MM, row: newMm(), reason: 'r' }, x);
    assert.equal(r.res.status, 409);
    assert.equal(r.b.error, 'conflicting_rule');
    assert.equal(r.b.conflict_rule_id, 'MM-1');
    r = await post({ table: MM, row: newMm({ status: 'retired', decision_ref: 'D-1' }), reason: 'r' }, x);
    assert.equal(r.res.status, 201);
    x.store.seed(MM, mmRow('MM-3', { yard: 'YARD-C', item: 'ITEM-002' }));
    const res = await handleRulesUpdate(send('PATCH', { table: MM, rule_id: 'MM-3', changes: { yard: 'YARD-B' }, reason: 'r' }), x.d);
    assert.equal(res.status, 409);
    assert.equal(x.store.audit.length, 1);
  });
  it('409 on a duplicate rule_id', async () => {
    const x = deps(EDITOR, { editors: EDITOR_EMAIL });
    x.store.seed(MM, mmRow('MM-1'));
    const { res, b } = await post({ table: MM, row: newMm({ rule_id: 'MM-1' }), reason: 'r' }, x);
    assert.equal(res.status, 409);
    assert.equal(b.error, 'duplicate_rule_id');
  });
});

// ---------------------------------------------------------------- happy paths

describe('GET', () => {
  it('overview: 5 groups, counts per table, recent audit', async () => {
    const x = deps(VIEWER, { editors: EDITOR_EMAIL });
    x.store.seed(MM, mmRow('MM-1'));
    x.store.seed(MM, mmRow('MM-2'));
    const b = await (await handleRulesGet(get(), x.d)).json();
    assert.equal(b.groups.length, 5);
    assert.equal(b.counts[MM], 2);
    assert.equal(Object.keys(b.counts).length, 16);
    assert.deepEqual(b.audit, []);
  });
  it('?table= returns all rows and that table\'s audit', async () => {
    const x = deps(VIEWER, { editors: EDITOR_EMAIL });
    x.store.seed(MM, mmRow('MM-1'));
    const res = await handleRulesGet(get(`?table=${MM}`), x.d);
    const b = await res.json();
    assert.equal(res.status, 200);
    assert.equal(b.count, 1);
    assert.equal(b.rulesAccess, 'ok');
    assert.equal(b.editable, true);
  });
  it('400 for an unknown table', async () => {
    const res = await handleRulesGet(get('?table=rules_nope'), deps(VIEWER).d);
    assert.equal(res.status, 400);
  });
});

describe('writes with audit', () => {
  it('POST creates a row with provenance and an insert audit entry (session email)', async () => {
    const x = deps(EDITOR, { editors: EDITOR_EMAIL });
    const { res, b } = await post({ table: MM, row: newMm(), reason: 'New yard target' }, x);
    assert.equal(res.status, 201);
    assert.equal(b.rule_id, 'UI-minmax_overrides-20260102180000-abc123');
    const row = x.store.tables.get(MM)!.get(b.rule_id)!;
    assert.equal(row.source_file, 'dashboard:rules-ui');
    assert.equal(row.source_ref, 'rules-ui: New yard target');
    assert.equal(row.said_by, EDITOR_EMAIL);
    assert.equal(row.source_date, '2026-01-02');
    assert.equal(row.min_qty, 1);
    assert.equal(x.store.audit.length, 1);
    const a = x.store.audit[0];
    assert.equal(a.action, 'insert');
    assert.equal(a.changed_by_email, EDITOR_EMAIL);
    assert.equal(a.reason, 'New yard target');
    assert.equal(a.before_row, null);
    assert.equal(a.after_row!.rule_id, b.rule_id);
  });
  it('POST keeps a given rule_id and given provenance', async () => {
    const x = deps(EDITOR, { editors: EDITOR_EMAIL });
    const { res } = await post({ table: MM, row: newMm({ rule_id: 'MM-9', said_by: 'Person B', source_date: '2025-12-01' }), reason: 'r' }, x);
    assert.equal(res.status, 201);
    const row = x.store.tables.get(MM)!.get('MM-9')!;
    assert.equal(row.said_by, 'Person B');
    assert.equal(row.source_date, '2025-12-01');
  });
  it('POST pending with a Q number is fine', async () => {
    const { res } = await post({ table: MM, row: newMm({ status: 'pending', conflict_id: 'Q7' }), reason: 'r' });
    assert.equal(res.status, 201);
  });
  it('PATCH updates only changed columns with an update audit entry', async () => {
    const x = deps(EDITOR, { editors: EDITOR_EMAIL });
    x.store.seed(MM, mmRow('MM-1'));
    const res = await handleRulesUpdate(send('PATCH', { table: MM, rule_id: 'MM-1', changes: { max_qty: '8', notes: 'n' }, reason: 'Bigger max' }), x.d);
    const b = await res.json();
    assert.equal(res.status, 200);
    assert.deepEqual(b.changed.sort(), ['max_qty', 'notes']);
    assert.equal(x.store.tables.get(MM)!.get('MM-1')!.max_qty, 8);
    const a = x.store.audit[0];
    assert.equal(a.action, 'update');
    assert.equal(a.changed_by_email, EDITOR_EMAIL);
    assert.equal(a.before_row!.max_qty, 6);
    assert.equal(a.after_row!.max_qty, 8);
  });
  it('localDate uses the yards\' local date', () => {
    assert.equal(localDate(new Date('2026-01-03T03:00:00Z')), '2026-01-02');
  });
});

describe('revert', () => {
  async function setup() {
    const x = deps(EDITOR, { editors: EDITOR_EMAIL });
    return x;
  }
  const revert = (x: Awaited<ReturnType<typeof setup>>, id: number) => handleRulesRevert(send('POST', { audit_id: id }, '/api/rules/revert'), x.d);

  it('reverts an update (restores before_row) and appends a revert entry', async () => {
    const x = await setup();
    x.store.seed(MM, mmRow('MM-1'));
    await handleRulesUpdate(send('PATCH', { table: MM, rule_id: 'MM-1', changes: { max_qty: 8 }, reason: 'r' }), x.d);
    const res = await revert(x, 1);
    assert.equal(res.status, 200);
    assert.equal(x.store.tables.get(MM)!.get('MM-1')!.max_qty, 6);
    assert.equal(x.store.audit.length, 2);
    assert.equal(x.store.audit[0].action, 'update');
    assert.equal(x.store.audit[1].action, 'revert');
    assert.equal(x.store.audit[1].changed_by_email, EDITOR_EMAIL);
    assert.equal(x.store.audit[1].reason, 'Revert of change #1');
  });
  it('reverts an insert (deletes the row)', async () => {
    const x = await setup();
    const { b } = await post({ table: MM, row: newMm({ rule_id: 'MM-5' }), reason: 'r' }, x);
    assert.equal(b.ok, true);
    const res = await revert(x, 1);
    assert.equal(res.status, 200);
    assert.equal(x.store.tables.get(MM)!.has('MM-5'), false);
    assert.equal(x.store.audit[1].after_row, null);
  });
  it('reverts a delete (re-inserts before_row)', async () => {
    const x = await setup();
    const before = mmRow('MM-7');
    x.store.audit.push({ id: 1, table_name: MM, rule_id: 'MM-7', action: 'delete', changed_by_email: 'someone@example.test', reason: 'r', before_row: before, after_row: null, created_at: '2026-01-01T00:00:00Z' });
    const res = await revert(x, 1);
    assert.equal(res.status, 200);
    assert.equal(x.store.tables.get(MM)!.get('MM-7')!.max_qty, 6);
    assert.equal(x.store.audit[1].action, 'revert');
    assert.equal(x.store.audit[1].before_row, null);
  });
  it('409 when the rule changed again after the entry; audit log is never deleted', async () => {
    const x = await setup();
    x.store.seed(MM, mmRow('MM-1'));
    await handleRulesUpdate(send('PATCH', { table: MM, rule_id: 'MM-1', changes: { max_qty: 8 }, reason: 'r' }), x.d);
    await handleRulesUpdate(send('PATCH', { table: MM, rule_id: 'MM-1', changes: { max_qty: 9 }, reason: 'r' }), x.d);
    const res = await revert(x, 1);
    assert.equal(res.status, 409);
    assert.equal((await res.json()).error, 'changed_since');
    assert.equal(x.store.audit.length, 2);
    assert.equal((await revert(x, 2)).status, 200);
    assert.equal((await revert(x, 99)).status, 404);
    assert.equal((await handleRulesRevert(send('POST', { audit_id: 'x' }, '/api/rules/revert'), x.d)).status, 400);
    assert.equal(x.store.audit.length, 3);
    assert.ok(!x.store.calls.some((c) => c === 'deleteRow'));
  });
});

// ---------------------------------------------------------------- permission errors

describe('database permission errors', () => {
  it('classify maps PostgREST / Postgres codes', () => {
    assert.equal(classify({ code: '42501' }), 'permission');
    assert.equal(classify({}, 403), 'permission');
    assert.equal(classify({ code: 'PGRST205' }), 'missing');
    assert.equal(classify({ code: '23505' }), 'duplicate');
    assert.equal(classify({ code: '23514' }), 'constraint');
    assert.equal(classify({ code: 'XX000' }), 'other');
  });
  it('overview answers 200 with rulesAccess unavailable and a calm message', async () => {
    const x = deps(VIEWER);
    x.store.fail = { countRows: 'permission' };
    const res = await handleRulesGet(get(), x.d);
    assert.equal(res.status, 200);
    const b = await res.json();
    assert.equal(b.rulesAccess, 'unavailable');
    assert.equal(b.reason, 'permission');
    assert.match(b.message, /not readable by the dashboard yet/);
    assert.match(b.message, /Nothing is broken in the Planner/);
    assert.equal(b.counts[MM], null);
  });
  it('table read answers 200 unavailable; audit read failure is separate', async () => {
    const x = deps(VIEWER);
    x.store.fail = { listRows: 'permission' };
    let b = await (await handleRulesGet(get(`?table=${MM}`), x.d)).json();
    assert.equal(b.rulesAccess, 'unavailable');
    assert.deepEqual(b.rows, []);
    x.store.fail = { recentAudit: 'permission' };
    b = await (await handleRulesGet(get(`?table=${MM}`), x.d)).json();
    assert.equal(b.rulesAccess, 'ok');
    assert.equal(b.auditAccess, 'unavailable');
  });
  it('writes answer 503 rules_write_unavailable, never 500', async () => {
    for (const op of ['getRow', 'insertRow'] as const) {
      const x = deps(EDITOR, { editors: EDITOR_EMAIL });
      x.store.fail = { [op]: 'permission' };
      const { res, b } = await post({ table: MM, row: newMm({ rule_id: 'MM-1' }), reason: 'r' }, x);
      assert.equal(res.status, 503, op);
      assert.equal(b.error, 'rules_write_unavailable');
      assert.equal(x.store.audit.length, 0);
    }
  });
  it('revert of an insert without DELETE privilege answers 503 and writes no audit row', async () => {
    const x = deps(EDITOR, { editors: EDITOR_EMAIL });
    await post({ table: MM, row: newMm({ rule_id: 'MM-5' }), reason: 'r' }, x);
    x.store.fail = { deleteRow: 'permission' };
    const res = await handleRulesRevert(send('POST', { audit_id: 1 }, '/api/rules/revert'), x.d);
    assert.equal(res.status, 503);
    assert.equal((await res.json()).reason, 'permission');
    assert.equal(x.store.audit.length, 1);
    assert.equal(x.store.tables.get(MM)!.has('MM-5'), true);
  });
  it('audit insert failure undoes the change and says so', async () => {
    const x = deps(EDITOR, { editors: EDITOR_EMAIL });
    x.store.fail = { insertAudit: 'permission' };
    const { res, b } = await post({ table: MM, row: newMm({ rule_id: 'MM-1' }), reason: 'r' }, x);
    assert.equal(res.status, 500);
    assert.equal(b.error, 'audit_failed');
    assert.equal(b.rolledBack, true);
    assert.equal(x.store.tables.get(MM)!.size, 0);
  });
  it('audit insert failure with a failed undo reports rolledBack false', async () => {
    const x = deps(EDITOR, { editors: EDITOR_EMAIL });
    x.store.fail = { insertAudit: 'other', deleteRow: 'permission' };
    const { b } = await post({ table: MM, row: newMm({ rule_id: 'MM-1' }), reason: 'r' }, x);
    assert.equal(b.error, 'audit_failed');
    assert.equal(b.rolledBack, false);
    assert.equal(b.rule_id, 'MM-1');
  });
});

// ---------------------------------------------------------------- process rules

describe('process rules', () => {
  it('parses quoted CSV fields', () => {
    const rows = parseCsv(INVENTORY);
    assert.equal(rows.length, 4);
    assert.equal(rows[0].summary, 'Formula one, with a comma');
    assert.equal(rows[1].summary, 'A check "quoted"');
  });
  it('defaults to process + check:session7; all and one destination work', () => {
    const rows = parseCsv(INVENTORY);
    assert.deepEqual(filterProcessRules(rows, null).rows.map((r) => r.rule_id), ['PR-1', 'PR-2']);
    assert.equal(filterProcessRules(rows, 'all').rows.length, 4);
    assert.deepEqual(filterProcessRules(rows, 'superseded').rows.map((r) => r.rule_id), ['PR-4']);
    assert.equal(filterProcessRules(rows, null).destinations.length, 4);
  });
  it('a missing file is reported as unavailable, not an error', async () => {
    const p = await loadProcessRules(async () => { throw Object.assign(new Error('nope'), { code: 'ENOENT' }); }, null);
    assert.equal(p.available, false);
    assert.deepEqual(p.rows, []);
    const x = deps(VIEWER);
    x.d.processRules = (dest) => loadProcessRules(async () => { throw new Error('ENOENT'); }, dest);
    const res = await handleRulesGet(get(`?table=${PROCESS_RULES}`), x.d);
    assert.equal(res.status, 200);
    const b = await res.json();
    assert.equal(b.available, false);
    assert.equal(b.readOnly, true);
    assert.match(b.message, /not available/);
  });
  it('GET process_rules is read-only with the banner and never touches the store', async () => {
    const x = deps(EDITOR, { editors: EDITOR_EMAIL });
    const res = await handleRulesGet(get(`?table=${PROCESS_RULES}&destination=all`), x.d);
    const b = await res.json();
    assert.equal(b.banner, 'Read-only: changing formula logic requires a code PR');
    assert.equal(b.canEdit, false);
    assert.equal(b.count, 4);
    assert.equal(x.used(), 0);
    assert.equal((await handleRulesGet(get(`?table=${PROCESS_RULES}&destination=${encodeURIComponent('<x>')}`), x.d)).status, 400);
  });
  it('the real rule_inventory.csv parses (counts only)', async () => {
    const p = await loadProcessRules(async () => readFileSync(path.join(ROOT, 'rules', 'rule_inventory.csv'), 'utf8'), null);
    assert.equal(p.available, true);
    assert.ok(p.rows.length > 0);
    assert.ok(p.rows.every((r) => r.destination === 'process' || r.destination === 'check:session7'));
  });
});
