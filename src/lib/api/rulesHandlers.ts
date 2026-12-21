// /api/rules request handlers (PR #36, Rules UI plan Phase 2). Free of
// Next.js and Supabase imports so they can be tested with plain Request
// objects and a fake store.
//
// Gating: (1) configuration (503), (2) signed in (401), (3) email allowlist
// (403 forbidden), then for writes (4) PLANNER_RULE_EDITORS (403
// forbidden_editor). Every response is JSON with Cache-Control: no-store.
//
// Database permission problems (the service role may not have privileges on
// the rules tables yet) never become a 500: reads answer 200 with
// rulesAccess "unavailable" and a calm message, writes answer 503. Error
// bodies hold codes, column names and counts, never row data, database
// error text or secrets.
//
// Every write is followed by an append-only rules_audit_log row (who, why,
// before / after). If the audit row cannot be written the data change is
// undone when possible, and the response says exactly what happened.

import { loadProcessRules, type ProcessRulesResult } from '../processRules.ts';
import {
  GROUPS, PROCESS_COLUMNS, PROCESS_RULES, PROCESS_RULES_BANNER, PROVENANCE, RULES_TABLES, tableDef, cellText,
  type AuditEntry, type Row, type TableDef,
} from '../rulesCatalog.ts';
import { unknownColumns, validateRow, validReason, RULE_ID_RE } from '../rulesValidate.ts';
import { guard, json, type AuthUser, type GuardDeps } from './handlers.ts';

export type RulesErrorKind = 'permission' | 'missing' | 'duplicate' | 'constraint' | 'other';

/** Thrown by a RulesStore. code is a PostgREST / Postgres code (safe to log). */
export class RulesStoreError extends Error {
  kind: RulesErrorKind;
  code: string | null;
  constructor(kind: RulesErrorKind, code: string | null = null) {
    super(`rules store error: ${kind}${code ? ` (${code})` : ''}`);
    this.kind = kind;
    this.code = code;
  }
}

export type NewAuditEntry = Omit<AuditEntry, 'id' | 'created_at'>;

/** Access to public.rules_* and public.rules_audit_log. The real one is
 * src/lib/server/rulesStore.ts (supabase-js, service role, paged reads). */
export interface RulesStore {
  countRows(table: string): Promise<number>;
  listRows(table: string): Promise<Row[]>;
  getRow(table: string, ruleId: string): Promise<Row | null>;
  insertRow(table: string, row: Row): Promise<Row>;
  updateRow(table: string, ruleId: string, values: Row): Promise<Row>;
  deleteRow(table: string, ruleId: string): Promise<void>;
  recentAudit(limit: number, table?: string): Promise<AuditEntry[]>;
  getAudit(id: number): Promise<AuditEntry | null>;
  insertAudit(entry: NewAuditEntry): Promise<AuditEntry>;
}

export interface RulesDeps extends GuardDeps {
  /** PLANNER_RULE_EDITORS: may this signed-in user change rules? */
  canEdit(user: AuthUser): boolean;
  store(): RulesStore;
  processRules(destination: string | null): Promise<ProcessRulesResult>;
  now(): Date;
  /** Short random text for generated rule IDs. */
  random(): string;
}

export const AUDIT_LIMIT = 50;
export const RULES_SOURCE_FILE = 'dashboard:rules-ui';
/** "Today" for source_date on new rules (the yards' local date). */
export const RULES_TIME_ZONE = 'America/Denver';

const MESSAGES: Record<RulesErrorKind, string> = {
  permission: 'The Rules tables are not readable by the dashboard yet (database permissions). Nothing is broken in the Planner.',
  missing: 'The Rules tables are not set up in the database yet. Nothing is broken in the Planner.',
  duplicate: 'The Rules tables could not be read just now. Nothing is broken in the Planner; try again shortly.',
  constraint: 'The Rules tables could not be read just now. Nothing is broken in the Planner; try again shortly.',
  other: 'The Rules tables could not be read just now. Nothing is broken in the Planner; try again shortly.',
};
const WRITE_PERMISSION_MESSAGE =
  'The dashboard is not allowed to change the Rules tables yet (database permissions). Nothing was changed.';

export function errorKind(e: unknown): RulesErrorKind {
  return e instanceof RulesStoreError ? e.kind : 'other';
}

function unavailable(e: unknown) {
  const kind = errorKind(e);
  const reason = kind === 'permission' || kind === 'missing' ? kind : 'error';
  return { rulesAccess: 'unavailable' as const, reason, message: MESSAGES[kind] };
}

/** Response for a failed data write (nothing was written). */
function writeError(e: unknown, where: string): Response {
  const kind = errorKind(e);
  if (kind === 'permission' || kind === 'missing')
    return json({ error: 'rules_write_unavailable', reason: kind, message: kind === 'permission' ? WRITE_PERMISSION_MESSAGE : MESSAGES.missing }, 503);
  if (kind === 'duplicate') return json({ error: 'duplicate_rule_id', message: 'A rule with this Rule ID already exists.' }, 409);
  if (kind === 'constraint')
    return json({ error: 'db_constraint', message: 'The database refused this change (a rule check failed). Nothing was changed.' }, 400);
  return json({ error: 'server_error', where }, 500);
}

function editableTable(name: unknown): { def: TableDef } | { res: Response } {
  if (name === PROCESS_RULES) return { res: json({ error: 'read_only_table', message: 'Process rules are read-only: changing formula logic requires a code PR.' }, 400) };
  const def = typeof name === 'string' ? tableDef(name) : null;
  if (!def) return { res: json({ error: 'unknown_table' }, 400) };
  if (!def.editable) return { res: json({ error: 'read_only_table', message: def.readOnlyNote ?? 'This table is read-only.' }, 400) };
  return { def };
}

async function body(req: Request): Promise<Record<string, unknown> | null> {
  // JSON only: a cross-site HTML form cannot send application/json without a
  // CORS preflight, which this app never allows.
  if (!(req.headers.get('content-type') ?? '').toLowerCase().startsWith('application/json')) return null;
  try {
    const b = await req.json();
    return b && typeof b === 'object' && !Array.isArray(b) ? (b as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

function isObj(v: unknown): v is Row {
  return !!v && typeof v === 'object' && !Array.isArray(v);
}

/** Catalog columns only (drops loaded_at and anything else). */
function pick(def: TableDef, row: Row, names: string[] = def.columns.map((c) => c.name)): Row {
  return Object.fromEntries(names.map((n) => [n, row[n] ?? null]));
}

function sameRow(def: TableDef, a: Row | null, b: Row | null): boolean {
  if (!a || !b) return a === b;
  return def.columns.every((c) => cellText(a[c.name]) === cellText(b[c.name]));
}

export function localDate(d: Date, timeZone = RULES_TIME_ZONE): string {
  // en-CA formats as YYYY-MM-DD.
  return new Intl.DateTimeFormat('en-CA', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(d);
}

function stamp(d: Date): string {
  return d.toISOString().replace(/[-:]/g, '').replace(/\..*$/, '').replace('T', '');
}

/** Another active row with the same uniqueActive key (rule 11: never two
 * active answers), or null. */
async function activeConflict(store: RulesStore, def: TableDef, row: Row, ruleId: string): Promise<string | null> {
  if (!def.uniqueActive || row.status !== 'active') return null;
  const key = (r: Row) => def.uniqueActive!.map((k) => cellText(r[k])).join('\u0000');
  const mine = key(row);
  const other = (await store.listRows(def.key)).find(
    (r) => cellText(r.rule_id) !== ruleId && cellText(r.status) === 'active' && key(r) === mine,
  );
  return other ? cellText(other.rule_id) : null;
}

function conflictResponse(def: TableDef, other: string): Response {
  const cols = def.uniqueActive!.map((k) => def.columns.find((c) => c.name === k)?.label ?? k).join(' and ');
  return json(
    {
      error: 'conflicting_rule',
      conflict_rule_id: other,
      message: `Another active rule (${other}) already covers this ${cols.toLowerCase()}. Edit or retire that rule instead.`,
    },
    409,
  );
}

async function editorGuard(deps: RulesDeps): Promise<{ user: AuthUser } | { res: Response }> {
  const g = await guard(deps);
  if (!g.ok) return { res: g.res };
  if (!deps.canEdit(g.user)) return { res: json({ error: 'forbidden_editor', message: 'Your account can view rules but not change them.' }, 403) };
  return { user: g.user };
}

/**
 * Data write, then the audit row. If the audit row fails, undo the write
 * (best effort) and say so; never report success without an audit row.
 */
async function writeThenAudit(
  store: RulesStore,
  where: string,
  write: () => Promise<Row | null>,
  undo: () => Promise<void>,
  audit: (after: Row | null) => NewAuditEntry,
  ok: (after: Row | null, auditId: number) => Response,
): Promise<Response> {
  let after: Row | null;
  try {
    after = await write();
  } catch (e) {
    return writeError(e, where);
  }
  const entry = audit(after);
  try {
    const saved = await store.insertAudit(entry);
    return ok(after, saved.id);
  } catch {
    let rolledBack = false;
    try {
      await undo();
      rolledBack = true;
    } catch {
      rolledBack = false;
    }
    return json(
      {
        error: 'audit_failed',
        rolledBack,
        table: entry.table_name,
        rule_id: entry.rule_id,
        message: rolledBack
          ? 'The change was undone because the change history could not be written. Nothing was changed.'
          : 'The change was saved, but the change history could not be written and undoing it failed. Please tell Graham the table and Rule ID shown here.',
      },
      500,
    );
  }
}

// ---------------------------------------------------------------- GET

export async function handleRulesGet(req: Request, deps: RulesDeps): Promise<Response> {
  const g = await guard(deps);
  if (!g.ok) return g.res;
  const canEdit = deps.canEdit(g.user);
  const url = new URL(req.url);
  const table = url.searchParams.get('table');

  if (table === PROCESS_RULES) {
    const dest = url.searchParams.get('destination');
    if (dest && !/^[A-Za-z0-9_:.-]{1,60}$/.test(dest)) return json({ error: 'invalid destination' }, 400);
    try {
      const p = await deps.processRules(dest);
      return json({
        table: PROCESS_RULES, readOnly: true, banner: PROCESS_RULES_BANNER, canEdit: false, columns: PROCESS_COLUMNS,
        available: p.available, destination: p.destination, destinations: p.destinations, rows: p.rows, count: p.rows.length,
        ...(p.available ? {} : { message: 'The process rules list is not available on this server. Nothing is broken in the Planner.' }),
      });
    } catch {
      return json({ error: 'server_error', where: 'process_rules' }, 500);
    }
  }

  if (table !== null) {
    const def = tableDef(table);
    if (!def) return json({ error: 'unknown_table' }, 400);
    const store = deps.store();
    let rows: Row[];
    try {
      rows = await store.listRows(def.key);
    } catch (e) {
      return json({ table: def.key, rows: [], count: 0, canEdit, editable: def.editable, audit: [], ...unavailable(e) });
    }
    let audit: AuditEntry[] = [];
    let auditAccess: 'ok' | 'unavailable' = 'ok';
    try {
      audit = await store.recentAudit(AUDIT_LIMIT, def.key);
    } catch {
      auditAccess = 'unavailable';
    }
    return json({ table: def.key, rows, count: rows.length, canEdit, editable: def.editable, rulesAccess: 'ok', audit, auditAccess });
  }

  const store = deps.store();
  const results = await Promise.all(
    RULES_TABLES.map(async (t) => {
      try {
        return { key: t.key, count: await store.countRows(t.key), error: null as unknown };
      } catch (e) {
        return { key: t.key, count: null as number | null, error: e };
      }
    }),
  );
  const counts: Record<string, number | null> = {};
  for (const r of results) counts[r.key] = r.count;
  const failed = results.filter((r) => r.error !== null);
  let audit: AuditEntry[] = [];
  let auditAccess: 'ok' | 'unavailable' = 'ok';
  try {
    audit = await store.recentAudit(AUDIT_LIMIT);
  } catch {
    auditAccess = 'unavailable';
  }
  const groups = GROUPS.map((gr) => ({
    key: gr.key,
    title: gr.title,
    description: gr.description,
    tables: gr.tables.map((k) => {
      const d = tableDef(k);
      return d
        ? { key: k, title: d.title, description: d.description, count: counts[k], editable: d.editable }
        : { key: k, title: 'Process rules', description: PROCESS_RULES_BANNER, count: null, editable: false };
    }),
  }));
  const access =
    failed.length === 0
      ? { rulesAccess: 'ok' as const }
      : failed.length === results.length
        ? unavailable(failed[0].error)
        : { ...unavailable(failed[0].error), rulesAccess: 'partial' as const, unavailableTables: failed.map((f) => f.key) };
  return json({ groups, counts, canEdit, audit, auditAccess, user: { email: g.user.email }, ...access });
}

// ---------------------------------------------------------------- POST (create)

export async function handleRulesCreate(req: Request, deps: RulesDeps): Promise<Response> {
  const eg = await editorGuard(deps);
  if ('res' in eg) return eg.res;
  const b = await body(req);
  if (!b) return json({ error: 'invalid_json' }, 400);
  const t = editableTable(b.table);
  if ('res' in t) return t.res;
  const { def } = t;
  const reason = validReason(b.reason);
  if (!reason) return json({ error: 'reason_required', message: 'Say why you are making this change.' }, 400);
  if (!isObj(b.row)) return json({ error: 'invalid_row', errors: [] }, 400);
  const unknown = unknownColumns(def, b.row);
  if (unknown.length) return json({ error: 'unknown_column', columns: unknown.slice(0, 20) }, 400);

  const now = deps.now();
  const input: Row = { ...b.row };
  const fill = (k: string, v: string) => {
    if (cellText(input[k]).trim() === '') input[k] = v;
  };
  fill('source_file', RULES_SOURCE_FILE);
  fill('source_ref', `rules-ui: ${reason}`.slice(0, 200));
  fill('said_by', g_email(eg.user));
  fill('source_date', localDate(now));

  const store = deps.store();
  try {
    const given = cellText(input.rule_id).trim();
    if (given) {
      if (!RULE_ID_RE.test(given)) return json({ error: 'invalid_row', errors: [{ column: 'rule_id', code: 'invalid_rule_id', message: 'Rule ID may use letters, digits and _ . : - only (up to 80 characters).' }] }, 400);
      if (await store.getRow(def.key, given)) return json({ error: 'duplicate_rule_id', message: 'A rule with this Rule ID already exists.' }, 409);
      input.rule_id = given;
    } else {
      let id = '';
      for (let i = 0; i < 5 && !id; i++) {
        const cand = `UI-${def.csv}-${stamp(now)}-${deps.random()}`.slice(0, 80);
        if (!(await store.getRow(def.key, cand))) id = cand;
      }
      if (!id) return json({ error: 'rule_id_unavailable', message: 'Could not make a unique Rule ID; try again.' }, 409);
      input.rule_id = id;
    }
  } catch (e) {
    return writeError(e, 'create');
  }

  const v = validateRow(def, input);
  if (v.errors.length) return json({ error: 'invalid_row', errors: v.errors }, 400);
  const ruleId = String(v.row.rule_id);
  try {
    const other = await activeConflict(store, def, v.row, ruleId);
    if (other) return conflictResponse(def, other);
  } catch (e) {
    return writeError(e, 'create');
  }

  return writeThenAudit(
    store,
    'create',
    () => store.insertRow(def.key, v.row),
    () => store.deleteRow(def.key, ruleId),
    (after) => ({ table_name: def.key, rule_id: ruleId, action: 'insert', changed_by_email: g_email(eg.user), reason, before_row: null, after_row: after }),
    (after, auditId) => json({ ok: true, table: def.key, rule_id: ruleId, row: after, audit_id: auditId }, 201),
  );
}

function g_email(u: AuthUser): string {
  return (u.email ?? '').trim().toLowerCase();
}

// ---------------------------------------------------------------- PATCH (edit)

export async function handleRulesUpdate(req: Request, deps: RulesDeps): Promise<Response> {
  const eg = await editorGuard(deps);
  if ('res' in eg) return eg.res;
  const b = await body(req);
  if (!b) return json({ error: 'invalid_json' }, 400);
  const t = editableTable(b.table);
  if ('res' in t) return t.res;
  const { def } = t;
  const ruleId = typeof b.rule_id === 'string' ? b.rule_id.trim() : '';
  if (!RULE_ID_RE.test(ruleId)) return json({ error: 'invalid rule_id' }, 400);
  const reason = validReason(b.reason);
  if (!reason) return json({ error: 'reason_required', message: 'Say why you are making this change.' }, 400);
  if (!isObj(b.changes) || !Object.keys(b.changes).length) return json({ error: 'no_changes' }, 400);
  const unknown = unknownColumns(def, b.changes);
  if (unknown.length) return json({ error: 'unknown_column', columns: unknown.slice(0, 20) }, 400);

  const store = deps.store();
  let before: Row | null;
  try {
    before = await store.getRow(def.key, ruleId);
  } catch (e) {
    return writeError(e, 'update');
  }
  if (!before) return json({ error: 'not_found' }, 404);

  const locked = ['rule_id', ...PROVENANCE].filter(
    (k) => k in (b.changes as Row) && cellText((b.changes as Row)[k]).trim() !== cellText(before[k]),
  );
  if (locked.length) return json({ error: 'read_only_column', columns: locked }, 400);

  const v = validateRow(def, { ...pick(def, before), ...(b.changes as Row), rule_id: ruleId });
  if (v.errors.length) return json({ error: 'invalid_row', errors: v.errors }, 400);
  const changed = def.columns.map((c) => c.name).filter((n) => cellText(v.row[n]) !== cellText(before[n]));
  if (!changed.length) return json({ error: 'no_changes' }, 400);
  const prior = before;
  try {
    const other = await activeConflict(store, def, v.row, ruleId);
    if (other) return conflictResponse(def, other);
  } catch (e) {
    return writeError(e, 'update');
  }

  return writeThenAudit(
    store,
    'update',
    () => store.updateRow(def.key, ruleId, pick(def, v.row, changed)),
    async () => {
      await store.updateRow(def.key, ruleId, pick(def, prior, changed));
    },
    (after) => ({ table_name: def.key, rule_id: ruleId, action: 'update', changed_by_email: g_email(eg.user), reason, before_row: prior, after_row: after }),
    (after, auditId) => json({ ok: true, table: def.key, rule_id: ruleId, row: after, changed, audit_id: auditId }),
  );
}

// ---------------------------------------------------------------- POST /revert

export async function handleRulesRevert(req: Request, deps: RulesDeps): Promise<Response> {
  const eg = await editorGuard(deps);
  if ('res' in eg) return eg.res;
  const b = await body(req);
  if (!b) return json({ error: 'invalid_json' }, 400);
  const auditId = typeof b.audit_id === 'number' ? b.audit_id : Number(b.audit_id);
  if (!Number.isSafeInteger(auditId) || auditId < 1) return json({ error: 'invalid audit_id' }, 400);
  const reasonIn = b.reason === undefined || b.reason === null || b.reason === '' ? `Revert of change #${auditId}` : b.reason;
  const reason = validReason(reasonIn);
  if (!reason) return json({ error: 'reason_required' }, 400);

  const store = deps.store();
  let entry: AuditEntry | null;
  let current: Row | null;
  try {
    entry = await store.getAudit(auditId);
    if (!entry) return json({ error: 'not_found' }, 404);
    const t = editableTable(entry.table_name);
    if ('res' in t) return t.res;
    current = await store.getRow(entry.table_name, entry.rule_id);
  } catch (e) {
    return writeError(e, 'revert');
  }
  const def = tableDef(entry.table_name)!;
  const target = entry.before_row ? pick(def, entry.before_row) : null;
  const expected = entry.after_row;
  // Only undo the latest state: if the rule changed again since, stop.
  if (!sameRow(def, current, expected))
    return json({ error: 'changed_since', message: 'This rule was changed again after that entry. Revert the newer change first.' }, 409);

  const ruleId = entry.rule_id;
  const cur = current;
  if (target) {
    try {
      const other = await activeConflict(store, def, target, ruleId);
      if (other) return conflictResponse(def, other);
    } catch (e) {
      return writeError(e, 'revert');
    }
  }
  const cols = def.columns.map((c) => c.name).filter((n) => n !== 'rule_id');
  let write: () => Promise<Row | null>;
  let undo: () => Promise<void>;
  if (!target) {
    write = async () => {
      await store.deleteRow(def.key, ruleId);
      return null;
    };
    undo = async () => {
      await store.insertRow(def.key, pick(def, cur!));
    };
  } else if (cur) {
    write = () => store.updateRow(def.key, ruleId, pick(def, target, cols));
    undo = async () => {
      await store.updateRow(def.key, ruleId, pick(def, cur, cols));
    };
  } else {
    write = () => store.insertRow(def.key, { ...target, rule_id: ruleId });
    undo = () => store.deleteRow(def.key, ruleId);
  }
  return writeThenAudit(
    store,
    'revert',
    write,
    undo,
    (after) => ({ table_name: def.key, rule_id: ruleId, action: 'revert', changed_by_email: g_email(eg.user), reason, before_row: cur, after_row: after }),
    (after, newId) => json({ ok: true, table: def.key, rule_id: ruleId, reverted_audit_id: auditId, audit_id: newId, row: after }),
  );
}

/** Default process-rules reader wiring (the route passes a file reader). */
export function processRulesFrom(read: () => Promise<string>) {
  return (destination: string | null) => loadProcessRules(read, destination);
}
