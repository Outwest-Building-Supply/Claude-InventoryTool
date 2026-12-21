'use client';

// Buyer sheets view: planner_order_lines and planner_sheet_artifacts for one
// run. Filters (buyer sheet, yard, section, search), KPI tiles, one-click
// downloads through the signed-URL endpoint, and expandable "why" rows.

import { Fragment, useEffect, useMemo, useState } from 'react';
import { toCsv, type CsvColumn } from '@/lib/csv.ts';
import { cmp, copyText, fmtBytes, fmtMoney, fmtNum } from '@/lib/format.ts';
import { SECTION_LABELS, SECTIONS, type OrderLine, type PlannerRun, type Section } from '@/lib/types.ts';

interface ArtifactInfo {
  file_name: string;
  artifact_type: 'buyer_xlsx' | 'summary_html' | 'planner_data_json';
  buyer_sheet: string | null;
  byte_size: number;
}

const SECTION_BADGE: Record<Section, string> = { ready_po: 'good', ready_transfer: 'info', check: 'warn', hold: 'plain' };

const EXPLAIN_LISTS: [keyof OrderLine['explanation'], string][] = [
  ['reasons', 'Why this quantity'],
  ['check_reasons', 'Why it needs a check'],
  ['hold_reasons', 'Why it is on hold (vendor minimum)'],
  ['decisions', 'Decisions it waits on'],
  ['open', 'Open items'],
  ['route_notes', 'Routing notes'],
];
const EXPLAIN_SKIP = new Set(['reasons', 'check_reasons', 'hold_reasons', 'decisions', 'open', 'route_notes', 'description']);

async function getJson<T>(url: string): Promise<T | null> {
  const r = await fetch(url, { cache: 'no-store' });
  if (r.status === 401) {
    window.location.assign('/login');
    return null;
  }
  if (!r.ok) throw new Error(`${url.split('?')[0]} failed (${r.status})`);
  return (await r.json()) as T;
}

function show(v: unknown): string {
  if (v === null || v === undefined || v === '') return '-';
  if (typeof v === 'number') return fmtNum(v, 2);
  if (typeof v === 'boolean') return v ? 'yes' : 'no';
  if (Array.isArray(v)) return v.map((x) => show(x)).join(', ');
  if (typeof v === 'object') return JSON.stringify(v);
  return String(v);
}

export default function BuyerSheetsView({ run }: { run: PlannerRun }) {
  const [lines, setLines] = useState<OrderLine[] | null>(null);
  const [files, setFiles] = useState<ArtifactInfo[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [sheet, setSheet] = useState('');
  const [yard, setYard] = useState('');
  const [section, setSection] = useState<Section | ''>('');
  const [q, setQ] = useState('');
  const [open, setOpen] = useState<Set<number>>(new Set());
  const [sort, setSort] = useState<{ k: keyof OrderLine; dir: 1 | -1 }>({ k: 'line_num', dir: 1 });
  const [toast, setToast] = useState<string | null>(null);
  const [busyFile, setBusyFile] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    const qs = `run_id=${run.id}`;
    Promise.all([
      getJson<{ lines: OrderLine[] }>(`/api/planner/orders?${qs}`),
      getJson<{ artifacts: ArtifactInfo[] }>(`/api/planner/artifacts?${qs}`),
    ])
      .then(([o, a]) => {
        if (!live) return;
        if (o) setLines(o.lines);
        if (a) setFiles(a.artifacts);
      })
      .catch((e: Error) => live && setErr(e.message));
    return () => {
      live = false;
    };
  }, [run.id]);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 2500);
    return () => clearTimeout(t);
  }, [toast]);

  const all = useMemo(() => lines ?? [], [lines]);
  const sheets = useMemo(() => [...new Set(all.map((l) => l.buyer_sheet ?? ''))].filter(Boolean).sort(), [all]);
  const yards = useMemo(() => [...new Set(all.map((l) => l.yard))].sort(), [all]);

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const out = all.filter((l) => {
      if (sheet && l.buyer_sheet !== sheet) return false;
      if (yard && l.yard !== yard) return false;
      if (section && l.section !== section) return false;
      if (needle) {
        const hay = `${l.item_code} ${l.supplier_code ?? ''} ${l.buyer_sheet ?? ''} ${l.explanation?.description ?? ''} ${l.flags.join(' ')} ${l.applied_rules.join(' ')}`.toLowerCase();
        if (!hay.includes(needle)) return false;
      }
      return true;
    });
    return out.sort((a, b) => cmp(a[sort.k], b[sort.k]) * sort.dir);
  }, [all, sheet, yard, section, q, sort]);

  const kpi = useMemo(() => {
    const k = { ready_po: 0, ready_transfer: 0, check: 0, hold: 0, ext: 0, noCost: 0 };
    for (const l of filtered) {
      k[l.section]++;
      if (l.ext_cost !== null) k.ext += l.ext_cost;
      else if (l.section === 'ready_po') k.noCost++;
    }
    return k;
  }, [filtered]);

  async function download(file: string) {
    setBusyFile(file);
    try {
      const qs = new URLSearchParams({ run_id: String(run.id), file });
      const r = await getJson<{ url: string }>(`/api/planner/artifacts/download?${qs}`);
      if (r?.url) window.location.assign(r.url);
    } catch (e) {
      setToast((e as Error).message);
    } finally {
      setBusyFile(null);
    }
  }

  async function copyCsv() {
    const cols: CsvColumn<OrderLine>[] = [
      { header: 'Line', value: (l) => l.line_num },
      { header: 'Yard', value: (l) => l.yard },
      { header: 'Section', value: (l) => SECTION_LABELS[l.section] },
      { header: 'Buyer sheet', value: (l) => l.buyer_sheet },
      { header: 'Supplier', value: (l) => l.supplier_code },
      { header: 'Item', value: (l) => l.item_code },
      { header: 'Description', value: (l) => l.explanation?.description },
      { header: 'On hand', value: (l) => l.on_hand },
      { header: 'Allocated', value: (l) => l.allocated },
      { header: 'On order', value: (l) => l.on_order },
      { header: 'Transfers in', value: (l) => l.transfers_in },
      { header: 'Transfers out', value: (l) => l.transfers_out },
      { header: 'Suggested', value: (l) => l.suggested_qty },
      { header: 'Unit cost', value: (l) => l.unit_cost },
      { header: 'Ext cost', value: (l) => l.ext_cost },
      { header: 'Rules', value: (l) => l.applied_rules.join('; ') },
      { header: 'Flags', value: (l) => l.flags.join('; ') },
    ];
    const ok = await copyText(toCsv(cols, filtered));
    setToast(ok ? `Copied ${filtered.length} lines as CSV` : 'Copy failed (clipboard not available)');
  }

  function toggle(n: number) {
    setOpen((s) => {
      const x = new Set(s);
      if (x.has(n)) x.delete(n);
      else x.add(n);
      return x;
    });
  }

  const th = (k: keyof OrderLine, t: string, r = false) => (
    <th className={r ? 'r' : ''}>
      <button
        className="th"
        data-dir={sort.k === k ? (sort.dir > 0 ? '▲' : '▼') : undefined}
        onClick={() => setSort((s) => (s.k === k ? { k, dir: s.dir > 0 ? -1 : 1 } : { k, dir: r ? -1 : 1 }))}
      >
        {t}
      </button>
    </th>
  );

  if (err) return <section className="panel crit" role="alert">{err}</section>;
  if (!lines) return <section className="panel">Loading buyer sheets…</section>;

  const xlsx = files.filter((f) => f.artifact_type === 'buyer_xlsx');
  const other = files.filter((f) => f.artifact_type !== 'buyer_xlsx');
  const COLS = 14;

  return (
    <>
      <section className="files" aria-label="Downloads">
        <span className="lbl">Workbooks</span>
        {xlsx.length === 0 && <span className="muted">No workbooks for this run.</span>}
        {xlsx.map((f) => (
          <button key={f.file_name} className="btn sm" disabled={busyFile === f.file_name} onClick={() => download(f.file_name)} title={f.file_name}>
            ⤓ {f.buyer_sheet ?? f.file_name} <span className="mono" style={{ opacity: 0.75 }}>.xlsx · {fmtBytes(f.byte_size)}</span>
          </button>
        ))}
        {other.map((f) => (
          <button key={f.file_name} className="btn ghost sm" disabled={busyFile === f.file_name} onClick={() => download(f.file_name)} title={f.file_name}>
            ⤓ {f.artifact_type === 'summary_html' ? 'Order summary (HTML)' : 'Planner data (JSON)'}{' '}
            <span className="mono" style={{ opacity: 0.75 }}>{fmtBytes(f.byte_size)}</span>
          </button>
        ))}
        <span className="note" style={{ margin: 0 }}>Links last 60 seconds.</span>
      </section>

      <section className="controls" aria-label="Filters">
        <div className="field">
          <label htmlFor="bq">Search item, supplier, flag or rule</label>
          <input id="bq" type="search" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="bs">Buyer sheet</label>
          <select id="bs" value={sheet} onChange={(e) => setSheet(e.target.value)}>
            <option value="">All sheets</option>
            {sheets.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="by">Yard</label>
          <select id="by" value={yard} onChange={(e) => setYard(e.target.value)}>
            <option value="">All yards</option>
            {yards.map((y) => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="bsec">Section</label>
          <select id="bsec" value={section} onChange={(e) => setSection(e.target.value as Section | '')}>
            <option value="">All sections</option>
            {SECTIONS.map((s) => (
              <option key={s} value={s}>
                {SECTION_LABELS[s]}
              </option>
            ))}
          </select>
        </div>
      </section>

      <section className="tiles" aria-label="Summary">
        <div className="tile hl">
          <span className="v">{fmtNum(kpi.ready_po)}</span>
          <span className="k">PO lines ready</span>
        </div>
        <div className="tile">
          <span className="v">{fmtNum(kpi.ready_transfer)}</span>
          <span className="k">Transfer lines ready</span>
        </div>
        <div className="tile warn">
          <span className="v">{fmtNum(kpi.check)}</span>
          <span className="k">Check lines</span>
        </div>
        <div className="tile">
          <span className="v">{fmtNum(kpi.hold)}</span>
          <span className="k">Hold lines</span>
        </div>
        <div className="tile">
          <span className="v mono">{fmtMoney(kpi.ext, 0)}</span>
          <span className="k">Extended cost in view{kpi.noCost ? ` (${kpi.noCost} PO lines without a cost)` : ''}</span>
        </div>
      </section>

      <div className="tablebar">
        <h2>
          Lines <span className="muted mono" style={{ fontSize: 15 }}>{fmtNum(filtered.length)}</span>
        </h2>
        <div className="pager">
          <button className="btn ghost sm" onClick={copyCsv}>
            Copy view as CSV
          </button>
        </div>
      </div>
      <div className="tscroll">
        <table>
          <thead>
            <tr>
              {th('line_num', '#', true)}
              {th('yard', 'Yard')}
              {th('section', 'Section')}
              {th('buyer_sheet', 'Buyer sheet')}
              {th('supplier_code', 'Supplier')}
              {th('item_code', 'Item')}
              {th('on_hand', 'On hand', true)}
              {th('allocated', 'Alloc', true)}
              {th('on_order', 'On order', true)}
              {th('transfers_in', 'Xfer in', true)}
              {th('transfers_out', 'Xfer out', true)}
              {th('suggested_qty', 'Suggested', true)}
              {th('ext_cost', 'Ext cost', true)}
              <th>Why</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((l) => {
              const isOpen = open.has(l.line_num);
              const ex = l.explanation ?? {};
              const extra = Object.entries(ex).filter(([k]) => !EXPLAIN_SKIP.has(k));
              return (
                <Fragment key={l.line_num}>
                  <tr
                    className={`row ${isOpen ? 'sel' : ''}`}
                    tabIndex={0}
                    aria-expanded={isOpen}
                    onClick={() => toggle(l.line_num)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        toggle(l.line_num);
                      }
                    }}
                  >
                    <td className="r">{l.line_num}</td>
                    <td>{l.yard}</td>
                    <td>
                      <span className={`badge ${SECTION_BADGE[l.section]}`}>{SECTION_LABELS[l.section]}</span>
                    </td>
                    <td>{l.buyer_sheet ?? '-'}</td>
                    <td className="mono">{l.supplier_code ?? '-'}</td>
                    <td className="item">
                      <span className="code">{l.item_code}</span>
                      {ex.description && <span className="desc">{ex.description}</span>}
                    </td>
                    <td className="r">{fmtNum(l.on_hand)}</td>
                    <td className="r">{fmtNum(l.allocated)}</td>
                    <td className="r">{fmtNum(l.on_order)}</td>
                    <td className="r">{fmtNum(l.transfers_in)}</td>
                    <td className="r">{fmtNum(l.transfers_out)}</td>
                    <td className="r">
                      <b>{fmtNum(l.suggested_qty)}</b>
                    </td>
                    <td className="r">{fmtMoney(l.ext_cost)}</td>
                    <td>
                      {l.flags.length > 0 && <span className="pill st-warn">{l.flags.length} flag{l.flags.length > 1 ? 's' : ''}</span>}{' '}
                      <span className="muted">{isOpen ? '▾' : '▸'}</span>
                    </td>
                  </tr>
                  {isOpen && (
                    <tr className="expand">
                      <td colSpan={COLS}>
                        <div className="why">
                          <div>
                            <h4>Rules applied</h4>
                            <div className="badges">
                              {l.applied_rules.length ? l.applied_rules.map((r) => <span key={r} className="badge info">{r}</span>) : <span className="muted">none</span>}
                            </div>
                            <h4 style={{ marginTop: 10 }}>Flags</h4>
                            {l.flags.length ? (
                              <ul>
                                {l.flags.map((f, i) => (
                                  <li key={i}>{f}</li>
                                ))}
                              </ul>
                            ) : (
                              <span className="muted">none</span>
                            )}
                          </div>
                          {EXPLAIN_LISTS.map(([k, label]) => {
                            const v = ex[k];
                            if (!Array.isArray(v) || v.length === 0) return null;
                            return (
                              <div key={String(k)}>
                                <h4>{label}</h4>
                                <ul>
                                  {v.map((x, i) => (
                                    <li key={i}>{show(x)}</li>
                                  ))}
                                </ul>
                              </div>
                            );
                          })}
                          {extra.length > 0 && (
                            <div>
                              <h4>Figures</h4>
                              <dl className="kv" style={{ marginTop: 0 }}>
                                {extra.map(([k, v]) => (
                                  <Fragment key={k}>
                                    <dt>{k.replace(/_/g, ' ')}</dt>
                                    <dd>{show(v)}</dd>
                                  </Fragment>
                                ))}
                                <dt>unit cost</dt>
                                <dd>{fmtMoney(l.unit_cost)}</dd>
                              </dl>
                            </div>
                          )}
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
            {filtered.length === 0 && (
              <tr>
                <td colSpan={COLS} className="muted">
                  No lines match these filters.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {toast && (
        <div className="toast" role="status">
          {toast}
        </div>
      )}
    </>
  );
}
