// Validation for Rules UI writes (PR #36). Mirrors the database constraints of
// the public.rules_* tables so a save never fails on a constraint by surprise:
// NOT NULL columns, status in (active, pending, open_question, retired),
// (status in (open_question, pending)) = (conflict_id ~ '^Q[0-9]+$'),
// retired needs a decision_ref, skip_duration in (permanent, one_time). Adds
// guardrails of its own: numbers are zero or more, min_qty <= max_qty, dates
// are real YYYY-MM-DD dates, enum columns use the engine's vocabulary and
// regex match patterns must compile. Error messages name columns only, never
// the submitted values.

import { CONFLICT_ID_RE, STATUSES, type Row, type TableDef } from './rulesCatalog.ts';

export interface FieldError {
  column: string;
  code: string;
  message: string;
}

export const MAX_TEXT = 2000;
export const MAX_REASON = 1000;
export const RULE_ID_RE = /^[A-Za-z0-9_.:-]{1,80}$/;
const DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;

export function isIsoDate(s: string): boolean {
  const m = DATE_RE.exec(s);
  if (!m) return false;
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
  return d.getUTCFullYear() === Number(m[1]) && d.getUTCMonth() === Number(m[2]) - 1 && d.getUTCDate() === Number(m[3]);
}

/** Column names in obj that the table does not have. */
export function unknownColumns(def: TableDef, obj: Row): string[] {
  const known = new Set(def.columns.map((c) => c.name));
  return Object.keys(obj).filter((k) => !known.has(k));
}

function blank(v: unknown): boolean {
  return v === null || v === undefined || (typeof v === 'string' && v.trim() === '');
}

/**
 * Normalize and check a full row (every catalog column; missing ones are
 * null). Returns the row as it would be written: trimmed text, blank -> null,
 * numbers as numbers. rule_id is checked for format here; uniqueness is the
 * handler's job.
 */
export function validateRow(def: TableDef, input: Row): { row: Row; errors: FieldError[] } {
  const errors: FieldError[] = [];
  const row: Row = {};
  const err = (column: string, code: string, message: string) => errors.push({ column, code, message });

  for (const c of def.columns) {
    const raw = input[c.name];
    if (blank(raw)) {
      row[c.name] = null;
      if (c.required) err(c.name, 'required', `${c.label} is required.`);
      continue;
    }
    if (c.type === 'number') {
      const n = typeof raw === 'number' ? raw : typeof raw === 'string' ? Number(raw.trim()) : NaN;
      if (typeof raw === 'boolean' || !Number.isFinite(n)) {
        err(c.name, 'not_a_number', `${c.label} must be a number.`);
        row[c.name] = null;
        continue;
      }
      if (c.nonNegative && n < 0) err(c.name, 'negative', `${c.label} cannot be negative.`);
      row[c.name] = n;
      continue;
    }
    if (typeof raw !== 'string' && typeof raw !== 'number') {
      err(c.name, 'invalid', `${c.label} must be text.`);
      row[c.name] = null;
      continue;
    }
    const s = String(raw).trim();
    if (s.length > MAX_TEXT) err(c.name, 'too_long', `${c.label} is longer than ${MAX_TEXT} characters.`);
    if (c.type === 'date' && !isIsoDate(s)) err(c.name, 'invalid_date', `${c.label} must be a date as YYYY-MM-DD.`);
    if (c.type === 'status' && !(STATUSES as readonly string[]).includes(s))
      err(c.name, 'invalid_status', `${c.label} must be one of ${STATUSES.join(', ')}.`);
    if (c.type === 'enum' && c.options && !c.options.includes(s))
      err(c.name, 'invalid_option', `${c.label} must be one of ${c.options.join(', ')}.`);
    row[c.name] = s;
  }

  const ruleId = row.rule_id;
  if (typeof ruleId === 'string' && !RULE_ID_RE.test(ruleId))
    err('rule_id', 'invalid_rule_id', 'Rule ID may use letters, digits and _ . : - only (up to 80 characters).');

  const status = typeof row.status === 'string' ? row.status : '';
  const conflict = typeof row.conflict_id === 'string' ? row.conflict_id : '';
  const needsQ = status === 'pending' || status === 'open_question';
  if (needsQ && !CONFLICT_ID_RE.test(conflict))
    err('conflict_id', 'conflict_id_required', 'Pending and open-question rules need a question number like Q12.');
  if (!needsQ && status && CONFLICT_ID_RE.test(conflict))
    err('conflict_id', 'conflict_id_not_allowed', 'Clear the question number (Q…) for active and retired rules, or set the status to pending.');
  if (status === 'retired' && blank(row.decision_ref))
    err('decision_ref', 'decision_ref_required', 'A retired rule needs a decision reference (who decided and when).');

  if (typeof row.min_qty === 'number' && typeof row.max_qty === 'number' && row.min_qty > row.max_qty)
    err('min_qty', 'min_above_max', 'Min qty cannot be above Max qty.');

  const mt = row.match_type;
  if ((mt === 'code_regex' || mt === 'desc_regex') && typeof row.item === 'string') {
    try {
      new RegExp(row.item);
    } catch {
      err('item', 'invalid_pattern', 'The item pattern is not a valid regular expression.');
    }
  }
  return { row, errors };
}

export function validReason(reason: unknown): string | null {
  if (typeof reason !== 'string') return null;
  const r = reason.trim();
  return r && r.length <= MAX_REASON ? r : null;
}
