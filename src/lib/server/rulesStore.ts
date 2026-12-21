// The real RulesStore (PR #36): supabase-js with the service role key, server
// side only (route handlers). Reads are paged (fetchAllPages). Errors become
// RulesStoreError with a kind and the PostgREST / Postgres code only; the
// database message (which can quote row values) is never passed on.

import type { SupabaseClient } from '@supabase/supabase-js';
import { RulesStoreError, type NewAuditEntry, type RulesErrorKind, type RulesStore } from '../api/rulesHandlers.ts';
import { fetchAllPages, PaginationError } from '../paginate.ts';
import { TABLE_KEYS, type AuditEntry, type Row } from '../rulesCatalog.ts';
import { serviceClient } from './store.ts';

const AUDIT_TABLE = 'rules_audit_log';
const AUDIT_COLUMNS = 'id,table_name,rule_id,action,changed_by_email,reason,before_row,after_row,created_at';

interface PgError {
  code?: string;
  message?: string;
  status?: number;
}

export function classify(error: PgError | null | undefined, status?: number): RulesErrorKind {
  const code = error?.code ?? '';
  const st = status ?? error?.status;
  if (code === '42501' || st === 401 || st === 403) return 'permission';
  if (code === 'PGRST205' || code === '42P01' || st === 404) return 'missing';
  if (code === '23505') return 'duplicate';
  if (['23502', '23514', '22P02', '22007', '22008', '22003', '23503'].includes(code)) return 'constraint';
  return 'other';
}

function toError(error: PgError | null | undefined, status?: number): RulesStoreError {
  const code = error?.code && /^[A-Za-z0-9]{1,12}$/.test(error.code) ? error.code : null;
  return new RulesStoreError(classify(error, status), code);
}

function check(table: string): string {
  if (!TABLE_KEYS.includes(table)) throw new RulesStoreError('other', 'TABLE');
  return table;
}

export function supabaseRulesStore(client: SupabaseClient = serviceClient()): RulesStore {
  return {
    async countRows(table) {
      const { count, error, status } = await client.from(check(table)).select('rule_id', { count: 'exact', head: true });
      if (error) throw toError(error, status);
      return count ?? 0;
    },
    async listRows(table) {
      check(table);
      let firstError: RulesStoreError | null = null;
      try {
        return await fetchAllPages<Row>((from, to) =>
          client
            .from(table)
            .select('*')
            .order('rule_id', { ascending: true })
            .range(from, to)
            .then(({ data, error, status }) => {
              if (error && !firstError) firstError = toError(error, status);
              return { data: data as Row[] | null, error: error ? { message: 'page failed' } : null };
            }),
        );
      } catch (e) {
        if (firstError) throw firstError;
        if (e instanceof PaginationError) throw new RulesStoreError('other', 'PAGE');
        throw e;
      }
    },
    async getRow(table, ruleId) {
      const { data, error, status } = await client.from(check(table)).select('*').eq('rule_id', ruleId).limit(1);
      if (error) throw toError(error, status);
      return ((data ?? [])[0] as Row | undefined) ?? null;
    },
    async insertRow(table, row) {
      const { data, error, status } = await client.from(check(table)).insert(row).select('*');
      if (error) throw toError(error, status);
      const out = (data ?? [])[0] as Row | undefined;
      if (!out) throw new RulesStoreError('permission', 'NOROW');
      return out;
    },
    async updateRow(table, ruleId, values) {
      const { data, error, status } = await client.from(check(table)).update(values).eq('rule_id', ruleId).select('*');
      if (error) throw toError(error, status);
      const out = (data ?? [])[0] as Row | undefined;
      // No row back: the row is gone or the role cannot see it.
      if (!out) throw new RulesStoreError('missing', 'NOROW');
      return out;
    },
    async deleteRow(table, ruleId) {
      const { data, error, status } = await client.from(check(table)).delete().eq('rule_id', ruleId).select('rule_id');
      if (error) throw toError(error, status);
      if (!(data ?? []).length) throw new RulesStoreError('missing', 'NOROW');
    },
    async recentAudit(limit, table) {
      let q = client.from(AUDIT_TABLE).select(AUDIT_COLUMNS);
      if (table) q = q.eq('table_name', check(table));
      const { data, error, status } = await q.order('created_at', { ascending: false }).order('id', { ascending: false }).limit(limit);
      if (error) throw toError(error, status);
      return (data ?? []) as AuditEntry[];
    },
    async getAudit(id) {
      const { data, error, status } = await client.from(AUDIT_TABLE).select(AUDIT_COLUMNS).eq('id', id).limit(1);
      if (error) throw toError(error, status);
      return ((data ?? [])[0] as AuditEntry | undefined) ?? null;
    },
    async insertAudit(entry: NewAuditEntry) {
      // insert + select needs SELECT on the log too (granted with INSERT).
      const { data, error, status } = await client.from(AUDIT_TABLE).insert(entry).select(AUDIT_COLUMNS);
      if (error) throw toError(error, status);
      const out = (data ?? [])[0] as AuditEntry | undefined;
      if (!out) throw new RulesStoreError('other', 'NOROW');
      return out;
    },
  };
}
