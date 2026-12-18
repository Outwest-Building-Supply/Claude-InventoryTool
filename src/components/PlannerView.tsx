'use client';

// Planner (min/max & reporting) view, mirroring planner.html: yard chips,
// KPI tiles, search and filters, the what-if bar, the item detail panel and
// a paginated sortable table with sparklines and "Copy view as CSV".

import { useEffect, useMemo, useState } from 'react';
import ItemDetail from './ItemDetail';
import Sparkline from './Sparkline';
import WhatIfPanel from './WhatIfPanel';
import { toCsv, type CsvColumn } from '@/lib/csv.ts';
import { rowKey, type DiffSummary } from '@/lib/diff.ts';
import { cmp, copyText, fmtDelta, fmtMoney, fmtNum } from '@/lib/format.ts';
import type { MinmaxRowWithDiff, PlannerRun } from '@/lib/types.ts';
import { cloneSettings, DEFAULT_SETTINGS, whatIfRow, type WhatIfResult, type WhatIfSettings } from '@/lib/whatif.ts';

const PAGE = 100;

interface Payload {
  run: PlannerRun;
  prev_run?: PlannerRun;
  rows: MinmaxRowWithDiff[];
  removed?: MinmaxRowWithDiff[];
  diff_summary?: DiffSummary;
}

type Row = MinmaxRowWithDiff;
type SortKey = 'item' | 'yard' | 'abc' | 'category' | 'sold' | 'lead' | 'cost' | 'min' | 'max' | 'stocked' | 'dmin' | 'wmin' | 'wdelta';

interface Col {
  k: SortKey | 'spark';
  t: string;
  r?: boolean;
  grp?: boolean;
  sort?: (r: Row, w: WhatIfResult | null | undefined) => unknown;
}

function hubKind(r: Row): 'synthetic' | 'hub' | 'spoke' | 'regular' {
  if (r.is_synthetic_hub) return 'synthetic';
  if (r.details?.role === 'hub') return 'hub';
  if (r.details?.role === 'spoke') return 'spoke';
  return 'regular';
}

export default function PlannerView({ runId, prevRunId }: { runId: number; prevRunId: number | null }) {
  const [data, setData] = useState<Payload | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [yard, setYard] = useState('All');
  const [q, setQ] = useState('');
  const [cat, setCat] = useState('');
  const [stockF, setStockF] = useState<'all' | 'stocked' | 'not'>('stocked');
  const [abcF, setAbcF] = useState('');
  const [hubF, setHubF] = useState('');
  const [changedOnly, setChangedOnly] = useState(false);
  const [sort, setSort] = useState<{ k: SortKey; dir: 1 | -1 }>({ k: 'sold', dir: -1 });
  const [page, setPage] = useState(0);
  const [sel, setSel] = useState<string | null>(null);
  const [whatIfOn, setWhatIfOn] = useState(false);
  const [settings, setSettings] = useState<WhatIfSettings>(() => cloneSettings(DEFAULT_SETTINGS));
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    setLoading(true);
    setErr(null);
    const qs = new URLSearchParams({ run_id: String(runId) });
    if (prevRunId !== null) qs.set('prev_run_id', String(prevRunId));
    fetch(`/api/planner/minmax?${qs}`, { cache: 'no-store' })
      .then(async (r) => {
        if (r.status === 401) {
          window.location.assign('/login');
          return null;
        }
        if (!r.ok) throw new Error(`min/max load failed (${r.status})`);
        return (await r.json()) as Payload;
      })
      .then((p) => live && p && setData(p))
      .catch((e: Error) => live && setErr(e.message))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [runId, prevRunId]);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 2200);
    return () => clearTimeout(t);
  }, [toast]);

  const rows = useMemo(() => data?.rows ?? [], [data]);
  const hasDiff = !!data?.diff_summary;
  const yards = useMemo(() => [...new Set(rows.map((r) => r.yard))].sort(), [rows]);
  const cats = useMemo(() => [...new Set(rows.map((r) => r.category ?? ''))].filter(Boolean).sort(), [rows]);

  const yardRows = useMemo(() => (yard === 'All' ? rows : rows.filter((r) => r.yard === yard)), [rows, yard]);

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return yardRows.filter((r) => {
      if (cat && r.category !== cat) return false;
      if (stockF === 'stocked' && r.stocked !== true) return false;
      if (stockF === 'not' && r.stocked === true) return false;
      if (abcF && (r.abc_class ?? '') !== abcF) return false;
      if (hubF && hubKind(r) !== hubF) return false;
      if (changedOnly && hasDiff && r.diff?.status !== 'changed' && r.diff?.status !== 'new') return false;
      if (needle) {
        const hay = `${r.item_code} ${r.category ?? ''} ${r.hub_group ?? ''} ${r.details?.g ?? ''} ${r.details?.lg ?? ''}`.toLowerCase();
        if (!hay.includes(needle)) return false;
      }
      return true;
    });
  }, [yardRows, q, cat, stockF, abcF, hubF, changedOnly, hasDiff]);

  // What-if runs only when switched on, and only over the rows in view.
  const whatIf = useMemo(() => {
    if (!whatIfOn) return null;
    const m = new Map<string, WhatIfResult | null>();
    for (const r of filtered) m.set(rowKey(r), whatIfRow(r, settings));
    return m;
  }, [whatIfOn, filtered, settings]);

  const whatIfChanged = useMemo(() => {
    if (!whatIf) return null;
    let n = 0;
    for (const w of whatIf.values()) if (w && ((w.dMin ?? 0) !== 0 || (w.dMax ?? 0) !== 0)) n++;
    return n;
  }, [whatIf]);

  const cols: Col[] = useMemo(() => {
    const c: Col[] = [
      { k: 'item', t: 'Item', sort: (r) => r.item_code },
      ...(yard === 'All' ? [{ k: 'yard', t: 'Yard', sort: (r: Row) => r.yard } as Col] : []),
      { k: 'abc', t: 'ABC', sort: (r) => r.abc_class },
      { k: 'category', t: 'Category', sort: (r) => r.category },
      { k: 'spark', t: 'Trend' },
      { k: 'sold', t: '12-mo sales', r: true, sort: (r) => r.sold_12m },
      { k: 'lead', t: 'Lead days', r: true, grp: true, sort: (r) => r.lead_time_days },
      { k: 'cost', t: 'Unit cost', r: true, sort: (r) => r.unit_cost },
      { k: 'min', t: 'Min', r: true, grp: true, sort: (r) => r.min_qty },
      { k: 'max', t: 'Max', r: true, sort: (r) => r.max_qty },
      { k: 'stocked', t: 'Stocked', sort: (r) => r.stocked },
    ];
    if (hasDiff) c.push({ k: 'dmin', t: 'Δ vs compared', r: true, grp: true, sort: (r) => Math.abs(r.diff?.min_delta ?? 0) + Math.abs(r.diff?.max_delta ?? 0) });
    if (whatIfOn) {
      c.push({ k: 'wmin', t: 'What-if min / max', r: true, grp: true, sort: (_r, w) => w?.min });
      c.push({ k: 'wdelta', t: 'What-if Δ', r: true, sort: (_r, w) => (w ? Math.abs(w.dMin ?? 0) + Math.abs(w.dMax ?? 0) : null) });
    }
    return c;
  }, [yard, hasDiff, whatIfOn]);

  const sorted = useMemo(() => {
    const sc = cols.find((c) => c.k === sort.k && c.sort) ?? cols.find((c) => c.k === 'sold')!;
    const get = (r: Row) => sc.sort!(r, whatIf?.get(rowKey(r)));
    return [...filtered].sort((a, b) => {
      const x = get(a);
      const y = get(b);
      const blank = (v: unknown) => v === null || v === undefined || v === '';
      if (blank(x) || blank(y)) return cmp(x, y); // blanks last either way
      return cmp(x, y) * sort.dir;
    });
  }, [filtered, cols, sort, whatIf]);

  const pages = Math.max(1, Math.ceil(sorted.length / PAGE));
  const pg = Math.min(page, pages - 1);
  const shown = sorted.slice(pg * PAGE, pg * PAGE + PAGE);
  const selRow = sel ? rows.find((r) => rowKey(r) === sel) ?? null : null;

  useEffect(() => setPage(0), [yard, q, cat, stockF, abcF, hubF, changedOnly, sort]);

  // KPI tiles over the rows in view.
  const kpi = useMemo(() => {
    const k = { total: filtered.length, stocked: 0, syn: 0, A: 0, B: 0, C: 0 };
    for (const r of filtered) {
      if (r.stocked) k.stocked++;
      if (r.is_synthetic_hub) k.syn++;
      if (r.abc_class === 'A' || r.abc_class === 'B' || r.abc_class === 'C') k[r.abc_class]++;
    }
    return k;
  }, [filtered]);
  const yardDiff = useMemo(() => {
    if (!hasDiff) return null;
    let changed = 0;
    let added = 0;
    for (const r of yardRows) {
      if (r.diff?.status === 'changed') changed++;
      if (r.diff?.status === 'new') added++;
    }
    const removed = (data?.removed ?? []).filter((r) => yard === 'All' || r.yard === yard).length;
    return { changed, added, removed };
  }, [hasDiff, yardRows, data, yard]);

  async function copyCsv() {
    const csvCols: CsvColumn<Row>[] = [
      { header: 'Yard', value: (r) => r.yard },
      { header: 'Item', value: (r) => r.item_code },
      { header: 'ABC', value: (r) => r.abc_class },
      { header: 'Category', value: (r) => r.category },
      { header: 'Hub group', value: (r) => r.hub_group },
      { header: 'Role', value: (r) => hubKind(r) },
      { header: '12-mo sales', value: (r) => r.sold_12m },
      { header: 'Lead days', value: (r) => r.lead_time_days },
      { header: 'Unit cost', value: (r) => r.unit_cost },
      { header: 'Min', value: (r) => r.min_qty },
      { header: 'Max', value: (r) => r.max_qty },
      { header: 'Stocked', value: (r) => r.stocked },
    ];
    if (hasDiff) {
      csvCols.push({ header: 'Compared min', value: (r) => r.diff?.prev_min });
      csvCols.push({ header: 'Compared max', value: (r) => r.diff?.prev_max });
      csvCols.push({ header: 'Change', value: (r) => r.diff?.status });
    }
    if (whatIf) {
      csvCols.push({ header: 'What-if min', value: (r) => whatIf.get(rowKey(r))?.min });
      csvCols.push({ header: 'What-if max', value: (r) => whatIf.get(rowKey(r))?.max });
    }
    const ok = await copyText(toCsv(csvCols, sorted));
    setToast(ok ? `Copied ${sorted.length} rows as CSV` : 'Copy failed (clipboard not available)');
  }

  function cell(c: Col, r: Row) {
    const w = whatIf?.get(rowKey(r));
    switch (c.k) {
      case 'item':
        return (
          <td className="item" key={c.k}>
            <span className="code">{r.item_code}</span>
            {(r.is_synthetic_hub || r.details?.role) && (
              <span className="desc">{r.is_synthetic_hub ? 'synthetic hub row' : `${r.details?.role} · ${r.details?.hub ?? ''}`}</span>
            )}
          </td>
        );
      case 'yard':
        return <td key={c.k}>{r.yard}</td>;
      case 'abc':
        return <td key={c.k}>{r.abc_class ? <span className={`pill abc-${r.abc_class}`}>{r.abc_class}</span> : '-'}</td>;
      case 'category':
        return <td key={c.k}>{r.category ?? '-'}</td>;
      case 'spark':
        return (
          <td key={c.k}>
            <Sparkline details={r.details ?? {}} />
          </td>
        );
      case 'sold':
        return <td className="r" key={c.k}>{fmtNum(r.sold_12m)}</td>;
      case 'lead':
        return <td className="r grp" key={c.k}>{fmtNum(r.lead_time_days, 1)}</td>;
      case 'cost':
        return <td className="r" key={c.k}>{fmtMoney(r.unit_cost)}</td>;
      case 'min':
        return <td className="r grp" key={c.k}>{fmtNum(r.min_qty)}</td>;
      case 'max':
        return <td className="r" key={c.k}>{fmtNum(r.max_qty)}</td>;
      case 'stocked':
        return (
          <td key={c.k}>
            {r.stocked === null ? '-' : <span className={`pill ${r.stocked ? 'st-ok' : 'st-od'}`}>{r.stocked ? 'Stocked' : 'On demand'}</span>}
          </td>
        );
      case 'dmin': {
        const d = r.diff;
        if (!d) return <td className="r grp" key={c.k} />;
        if (d.status === 'new') return <td className="r grp" key={c.k}><span className="pill st-warn">new</span></td>;
        if (d.status === 'same') return <td className="r grp muted" key={c.k}>·</td>;
        return (
          <td className="r grp" key={c.k}>
            {d.stocked_changed && <span className="pill st-warn" style={{ marginRight: 4 }}>stock</span>}
            <span className={(d.min_delta ?? 0) > 0 ? 'up' : 'dn'}>{fmtDelta(d.min_delta) || '±0'}</span> /{' '}
            <span className={(d.max_delta ?? 0) > 0 ? 'up' : 'dn'}>{fmtDelta(d.max_delta) || '±0'}</span>
          </td>
        );
      }
      case 'wmin':
        return (
          <td className="r grp" key={c.k}>
            {w ? `${fmtNum(w.min)} / ${fmtNum(w.max)}` : <span className="muted">no plan</span>}
          </td>
        );
      case 'wdelta':
        if (!w) return <td className="r" key={c.k} />;
        return (
          <td className="r" key={c.k}>
            <span className={(w.dMin ?? 0) > 0 ? 'up' : (w.dMin ?? 0) < 0 ? 'dn' : 'muted'}>{fmtDelta(w.dMin) || '±0'}</span> /{' '}
            <span className={(w.dMax ?? 0) > 0 ? 'up' : (w.dMax ?? 0) < 0 ? 'dn' : 'muted'}>{fmtDelta(w.dMax) || '±0'}</span>
          </td>
        );
    }
  }

  if (err) return <section className="panel crit" role="alert">{err}</section>;
  if (loading && !data) return <section className="panel">Loading min/max rows…</section>;
  if (!data) return null;

  const countByYard = (y: string) => rows.filter((r) => r.yard === y).length;

  return (
    <>
      <div className="yards" role="group" aria-label="Yard">
        {['All', ...yards].map((y) => (
          <button key={y} className="chip" aria-pressed={yard === y} onClick={() => setYard(y)}>
            {y}
            <span className="n">{y === 'All' ? rows.length : countByYard(y)}</span>
          </button>
        ))}
      </div>

      <section className="controls" aria-label="Filters">
        <div className="field">
          <label htmlFor="q">Search item or code</label>
          <input id="q" type="search" placeholder="code, category, group" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="fc">Category / group</label>
          <select id="fc" value={cat} onChange={(e) => setCat(e.target.value)}>
            <option value="">All categories</option>
            {cats.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="fs">Stock status</label>
          <select id="fs" value={stockF} onChange={(e) => setStockF(e.target.value as 'all' | 'stocked' | 'not')}>
            <option value="stocked">Stocked items</option>
            <option value="not">Order-on-demand only</option>
            <option value="all">All items</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="fa">ABC class</label>
          <select id="fa" value={abcF} onChange={(e) => setAbcF(e.target.value)}>
            <option value="">All classes</option>
            <option value="A">A</option>
            <option value="B">B</option>
            <option value="C">C</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="fh">Hub / regular</label>
          <select id="fh" value={hubF} onChange={(e) => setHubF(e.target.value)}>
            <option value="">All rows</option>
            <option value="hub">Hub rows</option>
            <option value="synthetic">Synthetic hub rows</option>
            <option value="spoke">Spoke rows (refilled from a hub)</option>
            <option value="regular">Regular rows</option>
          </select>
        </div>
        {hasDiff && (
          <div className="field">
            <span className="lbl">Night over night</span>
            <label className="tog">
              <input type="checkbox" checked={changedOnly} onChange={(e) => setChangedOnly(e.target.checked)} /> Changed or new only
            </label>
          </div>
        )}
      </section>

      <section className="tiles" aria-label="Summary">
        <div className="tile hl">
          <span className="v">{fmtNum(kpi.stocked)}</span>
          <span className="k">Stocked items in view</span>
        </div>
        <div className="tile">
          <span className="v">{fmtNum(kpi.total)}</span>
          <span className="k">Rows in view (of {fmtNum(rows.length)})</span>
        </div>
        <div className="tile">
          <span className="v">{fmtNum(kpi.syn)}</span>
          <span className="k">Synthetic hub rows</span>
        </div>
        <div className="tile">
          <span className="v">
            {kpi.A} / {kpi.B} / {kpi.C}
          </span>
          <span className="k">A / B / C mix</span>
        </div>
        {yardDiff && (
          <div className="tile warn">
            <span className="v">{fmtNum(yardDiff.changed)}</span>
            <span className="k">
              Changed vs run {data.prev_run?.id} · {yardDiff.added} new · {yardDiff.removed} gone
            </span>
          </div>
        )}
        {whatIfOn && (
          <div className="tile warn">
            <span className="v">{fmtNum(whatIfChanged)}</span>
            <span className="k">What-if rows that differ</span>
          </div>
        )}
      </section>

      <WhatIfPanel on={whatIfOn} onToggle={setWhatIfOn} settings={settings} onChange={setSettings} changed={whatIfChanged} />

      {selRow && <ItemDetail row={selRow} whatIf={whatIf?.get(rowKey(selRow)) ?? (whatIfOn ? whatIfRow(selRow, settings) : null)} onClose={() => setSel(null)} />}

      <div className="tablebar">
        <h2>
          Items <span className="muted mono" style={{ fontSize: 15 }}>{fmtNum(sorted.length)}</span>
        </h2>
        <div className="pager">
          <button className="btn ghost sm" onClick={copyCsv}>
            Copy view as CSV
          </button>
          <button className="pg" aria-label="Previous page" disabled={pg === 0} onClick={() => setPage(pg - 1)}>
            ‹
          </button>
          <span className="mono">
            {pg + 1} / {pages}
          </span>
          <button className="pg" aria-label="Next page" disabled={pg >= pages - 1} onClick={() => setPage(pg + 1)}>
            ›
          </button>
        </div>
      </div>
      <div className="tscroll">
        <table>
          <thead>
            <tr>
              {cols.map((c) => (
                <th key={c.k} className={`${c.r ? 'r' : ''} ${c.grp ? 'grp' : ''}`}>
                  {c.sort ? (
                    <button
                      className="th"
                      data-dir={sort.k === c.k ? (sort.dir > 0 ? '▲' : '▼') : undefined}
                      onClick={() => setSort((s) => (s.k === c.k ? { k: s.k, dir: s.dir > 0 ? -1 : 1 } : { k: c.k as SortKey, dir: c.r ? -1 : 1 }))}
                    >
                      {c.t}
                    </button>
                  ) : (
                    c.t
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => {
              const k = rowKey(r);
              return (
                <tr
                  key={k}
                  className={`row ${sel === k ? 'sel' : ''}`}
                  tabIndex={0}
                  onClick={() => setSel(sel === k ? null : k)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      setSel(sel === k ? null : k);
                    }
                  }}
                >
                  {cols.map((c) => cell(c, r))}
                </tr>
              );
            })}
            {shown.length === 0 && (
              <tr>
                <td colSpan={cols.length} className="muted">
                  No rows match these filters.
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
