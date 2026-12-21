'use client';

// Rules tab (PR #36, Rules UI plan Phase 2). Browse the 16 rules tables in
// five plain-English groups, edit them (PLANNER_RULE_EDITORS only) with a
// required reason and a review step, see recent changes and revert one.
// Process rules (formulas and checks in code) are read-only. All data comes
// from /api/rules (signed in, server-side service role).

import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  cellText, GROUPS, NIGHTLY_RUN_NOTE, PROCESS_COLUMNS, PROCESS_RULES, PROCESS_RULES_BANNER, PROVENANCE, rowChanges,
  STATUSES, tableDef, yardTokens, type AuditEntry, type ColumnDef, type Row, type TableDef,
} from '@/lib/rulesCatalog.ts';
import { validateRow, type FieldError } from '@/lib/rulesValidate.ts';
import RerunPlannerBar from './RerunPlannerBar';

interface Overview {
  counts: Record<string, number | null>;
  canEdit: boolean;
  audit: AuditEntry[];
  auditAccess?: 'ok' | 'unavailable';
  rulesAccess: 'ok' | 'partial' | 'unavailable';
  message?: string;
}

interface TablePayload {
  table: string;
  rows: Row[];
  canEdit: boolean;
  editable: boolean;
  audit: AuditEntry[];
  auditAccess?: 'ok' | 'unavailable';
  rulesAccess: 'ok' | 'unavailable';
  message?: string;
}

interface ProcessPayload {
  available: boolean;
  rows: Record<string, string>[];
  destinations: { destination: string; count: number }[];
  destination: string;
  message?: string;
}

const PAGE = 100;

async function api<T>(path: string, init?: RequestInit): Promise<{ status: number; body: T }> {
  const r = await fetch(path, { cache: 'no-store', ...init });
  if (r.status === 401) {
    window.location.assign('/login');
    throw new Error('signed out');
  }
  let body: unknown = null;
  try {
    body = await r.json();
  } catch {
    body = null;
  }
  return { status: r.status, body: body as T };
}

function fmtWhen(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
}

function StatusPill({ status }: { status: unknown }) {
  const s = cellText(status);
  const label = s === 'open_question' ? 'open question' : s;
  return <span className={`pill rs-${s || 'none'}`}>{label || 'none'}</span>;
}

function Calm({ message }: { message: string }) {
  return (
    <section className="panel" role="status">
      {message}
    </section>
  );
}

// ------------------------------------------------------------------ main

export default function RulesView({ onRefreshPlanner }: { onRefreshPlanner?: () => Promise<void> } = {}) {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [selected, setSelected] = useState<string>('overview');

  const loadOverview = useCallback(async () => {
    try {
      const { status, body } = await api<Overview & { error?: string }>('/api/rules');
      if (status !== 200) throw new Error(`Rules could not be loaded (${status}).`);
      setOverview(body);
      setErr(null);
    } catch (e) {
      if ((e as Error).message !== 'signed out') setErr((e as Error).message);
    }
  }, []);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  return (
    <>
    <RerunPlannerBar onRefreshPlanner={onRefreshPlanner} />
    <div className="rules-layout">
      <nav className="rules-nav" aria-label="Rules groups">
        <button className="navitem" aria-current={selected === 'overview' ? 'page' : undefined} onClick={() => setSelected('overview')}>
          All groups &amp; recent changes
        </button>
        {GROUPS.map((g) => (
          <div key={g.key} className="rules-group">
            <div className="eyebrow">{g.title}</div>
            {g.tables.map((k) => {
              const def = tableDef(k);
              const n = overview?.counts?.[k];
              return (
                <button key={k} className="navitem" aria-current={selected === k ? 'page' : undefined} onClick={() => setSelected(k)}>
                  <span>{def ? def.title : 'Process rules'}</span>
                  {def && <span className="n">{n === null || n === undefined ? 'n/a' : n.toLocaleString()}</span>}
                </button>
              );
            })}
          </div>
        ))}
      </nav>
      <div className="rules-main">
        {err && (
          <section className="panel crit" role="alert">
            {err}
          </section>
        )}
        {overview && overview.rulesAccess !== 'ok' && overview.message && <Calm message={overview.message} />}
        {overview && !overview.canEdit && (
          <section className="panel" role="note">
            You can view the rules. Changes are made by the rule editors; ask Graham if you need edit access.
          </section>
        )}
        {selected === 'overview' && <OverviewPanel overview={overview} onPick={setSelected} onChanged={loadOverview} />}
        {selected === PROCESS_RULES && <ProcessRules />}
        {tableDef(selected) && (
          <TableView key={selected} def={tableDef(selected)!} canEditAll={!!overview?.canEdit} onChanged={loadOverview} />
        )}
      </div>
    </div>
    </>
  );
}

// ------------------------------------------------------------------ overview

function OverviewPanel({ overview, onPick, onChanged }: { overview: Overview | null; onPick: (k: string) => void; onChanged: () => void }) {
  return (
    <>
      <section className="panel">
        <h2>Rules</h2>
        <p className="muted" style={{ margin: '6px 0 0' }}>
          The day-to-day rules the nightly planner follows: overrides, skips, pack sizes, vendor minimums, hubs and routing.
          {' '}
          {NIGHTLY_RUN_NOTE}
        </p>
      </section>
      <div className="rules-cards">
        {GROUPS.map((g) => (
          <section key={g.key} className="panel rules-card">
            <h3>{g.title}</h3>
            <p className="note">{g.description}</p>
            <ul>
              {g.tables.map((k) => {
                const def = tableDef(k);
                const n = overview?.counts?.[k];
                return (
                  <li key={k}>
                    <button className="linkish" onClick={() => onPick(k)}>
                      {def ? def.title : 'Process rules (read-only)'}
                    </button>
                    {def && <span className="num muted"> · {n === null || n === undefined ? 'n/a' : n.toLocaleString()}</span>}
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </div>
      <RecentChanges
        entries={overview?.audit ?? []}
        unavailable={overview?.auditAccess === 'unavailable'}
        canEdit={!!overview?.canEdit}
        onReverted={onChanged}
        showTable
      />
    </>
  );
}

// ------------------------------------------------------------------ table

function TableView({ def, canEditAll, onChanged }: { def: TableDef; canEditAll: boolean; onChanged: () => void }) {
  const [data, setData] = useState<TablePayload | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('all');
  const [yard, setYard] = useState('all');
  const [page, setPage] = useState(0);
  const [editing, setEditing] = useState<{ mode: 'add' | 'edit'; row: Row | null } | null>(null);

  const load = useCallback(async () => {
    try {
      const { status: st, body } = await api<TablePayload>(`/api/rules?table=${encodeURIComponent(def.key)}`);
      if (st !== 200) throw new Error(`This table could not be loaded (${st}).`);
      setData(body);
      setErr(null);
    } catch (e) {
      if ((e as Error).message !== 'signed out') setErr((e as Error).message);
    }
  }, [def.key]);

  useEffect(() => {
    void load();
  }, [load]);

  const listCols = def.columns.filter((c) => c.list);
  const yards = useMemo(() => {
    if (!def.yardColumn || !data) return [];
    const s = new Set<string>();
    for (const r of data.rows) for (const t of yardTokens(r[def.yardColumn])) s.add(t);
    return [...s].sort();
  }, [data, def.yardColumn]);

  const filtered = useMemo(() => {
    if (!data) return [];
    const needle = q.trim().toLowerCase();
    return data.rows.filter((r) => {
      if (status !== 'all' && cellText(r.status) !== status) return false;
      if (yard !== 'all' && def.yardColumn && !yardTokens(r[def.yardColumn]).includes(yard)) return false;
      if (needle && !def.columns.some((c) => cellText(r[c.name]).toLowerCase().includes(needle))) return false;
      return true;
    });
  }, [data, q, status, yard, def]);

  useEffect(() => setPage(0), [q, status, yard]);

  const canEdit = canEditAll && !!data?.canEdit && def.editable && data?.rulesAccess === 'ok';
  const pages = Math.max(1, Math.ceil(filtered.length / PAGE));
  const shown = filtered.slice(page * PAGE, page * PAGE + PAGE);

  async function changed() {
    await load();
    onChanged();
  }

  return (
    <>
      <section className="panel">
        <div className="tablebar">
          <div>
            <h2>{def.title}</h2>
            <p className="muted" style={{ margin: '4px 0 0' }}>
              {def.description}
            </p>
            <p className="note mono">public.{def.key}</p>
          </div>
          {canEdit && (
            <button className="btn" onClick={() => setEditing({ mode: 'add', row: null })}>
              + Add Rule
            </button>
          )}
        </div>
        {def.readOnlyNote && <p className="note">{def.readOnlyNote}</p>}
      </section>

      {err && (
        <section className="panel crit" role="alert">
          {err}
        </section>
      )}
      {data && data.rulesAccess !== 'ok' && data.message && <Calm message={data.message} />}

      <div className="controls">
        <div className="field">
          <label htmlFor="rq">Search</label>
          <input id="rq" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Any column" />
        </div>
        <div className="field">
          <label htmlFor="rs">Status</label>
          <select id="rs" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="all">All</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {s === 'open_question' ? 'open question' : s}
              </option>
            ))}
          </select>
        </div>
        {def.yardColumn && (
          <div className="field">
            <label htmlFor="ry">Yard</label>
            <select id="ry" value={yard} onChange={(e) => setYard(e.target.value)}>
              <option value="all">All</option>
              {yards.map((y) => (
                <option key={y} value={y}>
                  {y}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      <div className="tablebar">
        <span className="muted">
          {data ? `${filtered.length.toLocaleString()} of ${data.rows.length.toLocaleString()} rules` : 'Loading…'}
        </span>
        {pages > 1 && (
          <div className="pager">
            <button className="pg" disabled={page === 0} onClick={() => setPage(page - 1)}>
              Previous
            </button>
            <span className="num">
              {page + 1} / {pages}
            </span>
            <button className="pg" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>
              Next
            </button>
          </div>
        )}
      </div>
      <div className="tscroll">
        <table>
          <thead>
            <tr>
              {listCols.map((c) => (
                <th key={c.name} className={c.type === 'number' ? 'r' : undefined}>
                  {c.label}
                </th>
              ))}
              {canEdit && <th aria-label="Actions" />}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={cellText(r.rule_id)}>
                {listCols.map((c) => (
                  <td key={c.name} className={c.type === 'number' ? 'r' : c.type === 'text' ? 'cellwrap' : undefined}>
                    {c.type === 'status' ? <StatusPill status={r[c.name]} /> : cellText(r[c.name])}
                  </td>
                ))}
                {canEdit && (
                  <td>
                    <button className="btn ghost sm" onClick={() => setEditing({ mode: 'edit', row: r })}>
                      Edit
                    </button>
                  </td>
                )}
              </tr>
            ))}
            {data && !shown.length && (
              <tr>
                <td colSpan={listCols.length + 1} className="muted">
                  No rules match.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <RecentChanges
        entries={data?.audit ?? []}
        unavailable={data?.auditAccess === 'unavailable'}
        canEdit={canEdit}
        onReverted={changed}
      />

      {editing && (
        <RuleEditor
          def={def}
          mode={editing.mode}
          row={editing.row}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            setEditing(null);
            await changed();
          }}
        />
      )}
    </>
  );
}

// ------------------------------------------------------------------ editor

function initialDraft(def: TableDef, row: Row | null): Record<string, string> {
  const d: Record<string, string> = {};
  for (const c of def.columns) d[c.name] = row ? cellText(row[c.name]) : c.name === 'status' ? 'active' : '';
  return d;
}

function RuleEditor({
  def, mode, row, onClose, onSaved,
}: { def: TableDef; mode: 'add' | 'edit'; row: Row | null; onClose: () => void; onSaved: () => void }) {
  const [draft, setDraft] = useState<Record<string, string>>(() => initialDraft(def, row));
  const [reason, setReason] = useState('');
  const [step, setStep] = useState<'form' | 'confirm'>('form');
  const [errors, setErrors] = useState<FieldError[]>([]);
  const [serverMsg, setServerMsg] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const original = useMemo(() => initialDraft(def, row), [def, row]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !saving) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [saving, onClose]);

  const changes = useMemo(
    () => rowChanges(def.key, mode === 'add' ? null : original, draft).filter((c) => !(mode === 'add' && !c.after)),
    [def.key, mode, original, draft],
  );

  function check(): FieldError[] {
    const probe: Row = { ...draft };
    if (mode === 'add') {
      // Filled in by the server when blank.
      for (const k of [...PROVENANCE, 'rule_id']) if (!probe[k]) probe[k] = k === 'source_date' ? '2000-01-01' : 'auto';
    }
    const errs = validateRow(def, probe).errors;
    if (!reason.trim()) errs.push({ column: 'reason', code: 'reason_required', message: 'Say why you are making this change.' });
    if (mode === 'edit' && !changes.length) errs.push({ column: '', code: 'no_changes', message: 'Nothing has changed yet.' });
    return errs;
  }

  async function save() {
    setSaving(true);
    setServerMsg(null);
    try {
      const payload =
        mode === 'add'
          ? { table: def.key, reason, row: Object.fromEntries(Object.entries(draft).filter(([k, v]) => v !== '' || k === 'rule_id')) }
          : { table: def.key, reason, rule_id: cellText(row?.rule_id), changes: Object.fromEntries(changes.map((c) => [c.column, c.after])) };
      const { status, body } = await api<{ ok?: boolean; error?: string; message?: string; errors?: FieldError[]; columns?: string[] }>('/api/rules', {
        method: mode === 'add' ? 'POST' : 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (body?.ok) {
        onSaved();
        return;
      }
      setErrors(body?.errors ?? []);
      setServerMsg(body?.message ?? (body?.columns ? `${body.error}: ${body.columns.join(', ')}` : `The change was not saved (${body?.error ?? status}).`));
      setStep('form');
    } catch (e) {
      setServerMsg((e as Error).message);
    } finally {
      setSaving(false);
    }
  }

  const errFor = (name: string) => errors.filter((e) => e.column === name);

  function input(c: ColumnDef) {
    const id = `f-${c.name}`;
    const v = draft[c.name] ?? '';
    const set = (x: string) => setDraft({ ...draft, [c.name]: x });
    const locked = (PROVENANCE as readonly string[]).includes(c.name) || (c.name === 'rule_id' && mode === 'edit');
    if (locked) {
      return <div className="ro mono">{v || (mode === 'add' ? 'Filled in automatically' : '(blank)')}</div>;
    }
    if (c.type === 'status' || c.type === 'enum') {
      const opts = c.type === 'status' ? STATUSES : c.options ?? [];
      return (
        <select id={id} value={v} onChange={(e) => set(e.target.value)}>
          {(!c.required || !v) && <option value="">{c.required ? 'Choose…' : '(none)'}</option>}
          {opts.map((o) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
        </select>
      );
    }
    if (c.type === 'number')
      return <input id={id} type="number" step="any" min={c.nonNegative ? 0 : undefined} value={v} onChange={(e) => set(e.target.value)} />;
    if (c.type === 'date') return <input id={id} type="date" value={v} onChange={(e) => set(e.target.value)} />;
    if (c.name === 'notes' || c.name === 'note') return <textarea id={id} rows={2} value={v} onChange={(e) => set(e.target.value)} />;
    return <input id={id} type="text" value={v} onChange={(e) => set(e.target.value)} placeholder={c.name === 'rule_id' ? 'Leave blank to make one' : undefined} />;
  }

  return (
    <div className="modal-back" role="presentation" onClick={(e) => e.target === e.currentTarget && !saving && onClose()}>
      <div className="modal slide" role="dialog" aria-modal="true" aria-labelledby="ed-title">
        <div className="modal-head">
          <h2 id="ed-title">
            {mode === 'add' ? 'Add rule' : 'Edit rule'} · {def.title}
          </h2>
          <button className="btn ghost sm" onClick={onClose} disabled={saving}>
            Close
          </button>
        </div>
        <div className="modal-body">
          {step === 'form' ? (
            <div className="form-grid">
              {def.columns.map((c) => (
                <div key={c.name} className="field">
                  <label htmlFor={`f-${c.name}`}>
                    {c.label}
                    {c.required && !(PROVENANCE as readonly string[]).includes(c.name) && c.name !== 'rule_id' ? ' *' : ''}
                  </label>
                  {input(c)}
                  {c.help && <span className="help">{c.help}</span>}
                  {errFor(c.name).map((e) => (
                    <span key={e.code} className="err">
                      {e.message}
                    </span>
                  ))}
                </div>
              ))}
              <div className="field full">
                <label htmlFor="f-reason">Why are you making this change? *</label>
                <textarea id="f-reason" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />
                <span className="help">Saved in the change history with your email.</span>
                {errFor('reason').map((e) => (
                  <span key={e.code} className="err">
                    {e.message}
                  </span>
                ))}
              </div>
            </div>
          ) : (
            <div>
              <h3>Review the change</h3>
              <p>
                {mode === 'add' ? 'New rule in' : 'Rule'} <b>{def.title}</b>
                {mode === 'edit' && (
                  <>
                    {' '}
                    · <span className="mono">{cellText(row?.rule_id)}</span>
                  </>
                )}
              </p>
              <table className="diff">
                <thead>
                  <tr>
                    <th>Field</th>
                    <th>Before</th>
                    <th>After</th>
                  </tr>
                </thead>
                <tbody>
                  {changes.map((c) => (
                    <tr key={c.column}>
                      <td>{def.columns.find((d) => d.name === c.column)?.label ?? c.column}</td>
                      <td className="old">{c.before || '(blank)'}</td>
                      <td className="new">{c.after || '(blank)'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p>
                <b>Reason:</b> {reason}
              </p>
              <p className="note">{NIGHTLY_RUN_NOTE} Every change is kept in the change history and can be reverted.</p>
            </div>
          )}
          {errors.some((e) => !e.column) && <p className="err">{errors.find((e) => !e.column)?.message}</p>}
          {serverMsg && (
            <p className="err" role="alert">
              {serverMsg}
            </p>
          )}
        </div>
        <div className="modal-foot">
          {step === 'form' ? (
            <button
              className="btn"
              onClick={() => {
                const errs = check();
                setErrors(errs);
                setServerMsg(null);
                if (!errs.length) setStep('confirm');
              }}
            >
              Review change
            </button>
          ) : (
            <>
              <button className="btn ghost" onClick={() => setStep('form')} disabled={saving}>
                Back
              </button>
              <button className="btn" onClick={save} disabled={saving}>
                {saving ? 'Saving…' : 'Save change'}
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ audit

function RecentChanges({
  entries, unavailable, canEdit, onReverted, showTable = false,
}: { entries: AuditEntry[]; unavailable: boolean; canEdit: boolean; onReverted: () => void; showTable?: boolean }) {
  const [confirming, setConfirming] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  async function revert(id: number) {
    setBusy(true);
    setMsg(null);
    try {
      const { body } = await api<{ ok?: boolean; error?: string; message?: string }>('/api/rules/revert', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ audit_id: id }),
      });
      if (body?.ok) {
        setMsg(`Change #${id} reverted. ${NIGHTLY_RUN_NOTE}`);
        onReverted();
      } else setMsg(body?.message ?? `Revert failed (${body?.error ?? 'error'}).`);
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(false);
      setConfirming(null);
    }
  }

  return (
    <section className="panel">
      <h3>Recent changes</h3>
      {unavailable && <p className="note">The change history is not readable right now.</p>}
      {!unavailable && !entries.length && <p className="note">No changes made in the dashboard yet.</p>}
      {msg && (
        <p className="note" role="status">
          {msg}
        </p>
      )}
      <ul className="audit">
        {entries.map((e) => {
          const def = tableDef(e.table_name);
          const diffs = rowChanges(e.table_name, e.before_row, e.after_row);
          const revertable = canEdit && !!def?.editable;
          return (
            <li key={e.id}>
              <div className="audit-head">
                <span className={`badge ${e.action === 'revert' ? 'warn' : e.action === 'insert' ? 'good' : 'info'}`}>{e.action}</span>
                <span>
                  {showTable && <b>{def?.title ?? e.table_name} · </b>}
                  <span className="mono">{e.rule_id}</span>
                </span>
                <span className="muted">
                  {e.changed_by_email} · {fmtWhen(e.created_at)} · #{e.id}
                </span>
                {revertable &&
                  (confirming === e.id ? (
                    <span className="confirm">
                      Undo this change?{' '}
                      <button className="btn sm" disabled={busy} onClick={() => revert(e.id)}>
                        Yes, revert
                      </button>{' '}
                      <button className="btn ghost sm" disabled={busy} onClick={() => setConfirming(null)}>
                        No
                      </button>
                    </span>
                  ) : (
                    <button className="btn ghost sm" onClick={() => setConfirming(e.id)}>
                      Revert
                    </button>
                  ))}
              </div>
              {e.reason && <div className="audit-reason">“{e.reason}”</div>}
              {diffs.length > 0 && (
                <ul className="audit-diff">
                  {diffs.slice(0, 8).map((d) => (
                    <li key={d.column}>
                      <span className="mono">{def?.columns.find((c) => c.name === d.column)?.label ?? d.column}</span>:{' '}
                      <span className="old">{d.before || '(blank)'}</span> → <span className="new">{d.after || '(blank)'}</span>
                    </li>
                  ))}
                  {diffs.length > 8 && <li className="muted">and {diffs.length - 8} more</li>}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// ------------------------------------------------------------------ process rules

function ProcessRules() {
  const [dest, setDest] = useState('default');
  const [data, setData] = useState<ProcessPayload | null>(null);
  const [q, setQ] = useState('');
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    api<ProcessPayload>(`/api/rules?table=${PROCESS_RULES}&destination=${encodeURIComponent(dest)}`)
      .then(({ status, body }) => {
        if (!live) return;
        if (status !== 200) throw new Error(`Process rules could not be loaded (${status}).`);
        setData(body);
        setErr(null);
      })
      .catch((e: Error) => live && e.message !== 'signed out' && setErr(e.message));
    return () => {
      live = false;
    };
  }, [dest]);

  const rows = useMemo(() => {
    const n = q.trim().toLowerCase();
    return (data?.rows ?? []).filter((r) => !n || PROCESS_COLUMNS.some((c) => (r[c.name] ?? '').toLowerCase().includes(n)));
  }, [data, q]);

  return (
    <>
      <section className="panel warn" role="note">
        <b>{PROCESS_RULES_BANNER}.</b> These are formulas and checks built into the planner code. To change one, open a pull request
        (see the edit guide); the Rules tables are for day-to-day overrides.
      </section>
      {err && (
        <section className="panel crit" role="alert">
          {err}
        </section>
      )}
      {data && !data.available && <Calm message={data.message ?? 'The process rules list is not available.'} />}
      <div className="controls">
        <div className="field">
          <label htmlFor="pq">Search</label>
          <input id="pq" type="search" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="pd">Where it lives</label>
          <select id="pd" value={dest} onChange={(e) => setDest(e.target.value)}>
            <option value="default">Formulas and checks (default)</option>
            <option value="all">Everything</option>
            {(data?.destinations ?? []).map((d) => (
              <option key={d.destination} value={d.destination}>
                {d.destination} ({d.count})
              </option>
            ))}
          </select>
        </div>
      </div>
      <div className="tablebar">
        <span className="muted">{data ? `${rows.length.toLocaleString()} process rules` : 'Loading…'}</span>
      </div>
      <div className="tscroll">
        <table>
          <thead>
            <tr>
              {PROCESS_COLUMNS.map((c) => (
                <th key={c.name}>{c.label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={`${r.rule_id}-${i}`}>
                {PROCESS_COLUMNS.map((c) => (
                  <td key={c.name} className={c.name === 'summary' ? 'cellwrap' : undefined}>
                    {c.name === 'status' ? <StatusPill status={r.status} /> : r[c.name]}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
