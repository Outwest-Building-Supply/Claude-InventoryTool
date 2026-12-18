'use client';

// Item detail panel (planner.html's #detail): the pre-computed breakdown
// from the row's details JSON, the night-over-night change when a comparison
// run is picked, and the what-if estimate when tuning is on.

import { Fragment } from 'react';
import Sparkline from './Sparkline';
import { fmtDelta, fmtMoney, fmtNum } from '@/lib/format.ts';
import type { MinmaxRowWithDiff } from '@/lib/types.ts';
import type { WhatIfResult } from '@/lib/whatif.ts';

const KNOWN = new Set(['role', 'hub', 'g', 'lg', 'dwF', 'ss', 'lot', 'pack_set', 'pack_unit', 'duplicate_page_rows', 'm']);

function num(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null;
}

function show(v: unknown): string {
  if (v === null || v === undefined || v === '') return '-';
  if (typeof v === 'number') return fmtNum(v, 2);
  if (typeof v === 'boolean') return v ? 'yes' : 'no';
  if (Array.isArray(v)) return v.length > 12 ? `${v.length} values` : v.map((x) => show(x)).join(', ');
  if (typeof v === 'object') return JSON.stringify(v);
  return String(v);
}

export default function ItemDetail({
  row,
  whatIf,
  onClose,
}: {
  row: MinmaxRowWithDiff;
  whatIf: WhatIfResult | null;
  onClose: () => void;
}) {
  const d = row.details ?? {};
  const dwF = num(d.dwF);
  const ss = num(d.ss);
  const lot = num(d.lot);
  const lead = row.lead_time_days;
  const ltd = dwF !== null && lead !== null ? (dwF * lead) / 7 : null;
  const extra = Object.entries(d).filter(([k]) => !KNOWN.has(k));
  const role = d.role === 'hub' ? 'Hub (plans network demand)' : d.role === 'spoke' ? 'Spoke (refilled from its hub)' : 'Regular yard item';

  return (
    <section className="detail" aria-live="polite">
      <button className="btn ghost sm close" onClick={onClose} aria-label="Close item detail">
        Close
      </button>
      <div>
        <h3 className="mono">{row.item_code}</h3>
        <div className="sub">
          {row.yard} · {row.category ?? 'no category'}
          {row.hub_group ? ` · hub group ${row.hub_group}` : ''} · ABC {row.abc_class ?? '-'}
          {row.is_synthetic_hub ? ' · synthetic hub row' : ''}
        </div>
        <div className="math">
          <span className="lbl">Plan demand / week</span>
          <span className="f">dwF</span>
          <span className="val">{fmtNum(dwF, 2)}</span>
          <span className="lbl">Lead time</span>
          <span className="f">days</span>
          <span className="val">{fmtNum(lead, 1)}</span>
          <span className="lbl">Demand over lead time</span>
          <span className="f">dwF × days ÷ 7</span>
          <span className="val">{fmtNum(ltd, 2)}</span>
          <span className="lbl">Safety stock</span>
          <span className="f">ss</span>
          <span className="val">{fmtNum(ss, 2)}</span>
          <span className="lbl tot">Min (reorder point)</span>
          <span className="f tot">⌈lead demand + ss⌉, rounded to pack</span>
          <span className="val tot">{fmtNum(row.min_qty)}</span>
          <span className="lbl">Order lot</span>
          <span className="f">one order cycle, rounded</span>
          <span className="val">{fmtNum(lot, 2)}</span>
          <span className="lbl tot">Max</span>
          <span className="f tot">min + lot</span>
          <span className="val tot">{fmtNum(row.max_qty)}</span>
        </div>
        <p className="note">
          Stocked: <b>{row.stocked === null ? 'unknown' : row.stocked ? 'yes' : 'no (order on demand)'}</b> · 12-month sales{' '}
          {fmtNum(row.sold_12m)} · unit cost {fmtMoney(row.unit_cost)}
        </p>
        {row.diff && (
          <dl className="kv" aria-label="Night-over-night change">
            <dt>Vs compared run</dt>
            <dd>
              <span className={`badge ${row.diff.status === 'same' ? 'plain' : row.diff.status === 'new' ? 'info' : 'warn'}`}>{row.diff.status}</span>
            </dd>
            {row.diff.status !== 'new' && (
              <>
                <dt>Min</dt>
                <dd>
                  {fmtNum(row.diff.prev_min)} → {fmtNum(row.min_qty)} <span className={(row.diff.min_delta ?? 0) > 0 ? 'up' : 'dn'}>{fmtDelta(row.diff.min_delta)}</span>
                </dd>
                <dt>Max</dt>
                <dd>
                  {fmtNum(row.diff.prev_max)} → {fmtNum(row.max_qty)} <span className={(row.diff.max_delta ?? 0) > 0 ? 'up' : 'dn'}>{fmtDelta(row.diff.max_delta)}</span>
                </dd>
                <dt>Stocked</dt>
                <dd>
                  {show(row.diff.prev_stocked)} → {show(row.stocked)}
                </dd>
              </>
            )}
          </dl>
        )}
      </div>
      <div>
        <div className="eyebrow">Monthly demand, oldest to newest</div>
        <Sparkline details={d} />
        {row.is_synthetic_hub && Array.isArray(d.m) && <p className="note">Sum of the yards this hub refills.</p>}
        <dl className="kv">
          <dt>Role</dt>
          <dd>{role}</dd>
          <dt>Hub department</dt>
          <dd>{show(d.hub)}</dd>
          <dt>Product group (g)</dt>
          <dd>{show(d.g)}</dd>
          <dt>Line group (lg)</dt>
          <dd>{show(d.lg)}</dd>
          <dt>Shared pack</dt>
          <dd>{d.pack_set !== undefined ? `${show(d.pack_set)} per ${show(d.pack_unit ?? 'pack')}` : '-'}</dd>
          {d.duplicate_page_rows !== undefined && (
            <>
              <dt>Duplicate source rows</dt>
              <dd>{show(d.duplicate_page_rows)}</dd>
            </>
          )}
          {extra.map(([k, v]) => (
            <Fragment key={k}>
              <dt>{k}</dt>
              <dd>{show(v)}</dd>
            </Fragment>
          ))}
        </dl>
        {whatIf && (
          <dl className="kv" aria-label="What-if estimate">
            <dt>What-if min / max</dt>
            <dd>
              {fmtNum(whatIf.min)} / {fmtNum(whatIf.max)}{' '}
              <span className="muted">
                ({fmtDelta(whatIf.dMin) || '±0'} / {fmtDelta(whatIf.dMax) || '±0'})
              </span>
            </dd>
            <dt>What-if ss / lot / lead</dt>
            <dd>
              {fmtNum(whatIf.ss, 2)} / {fmtNum(whatIf.lot, 2)} / {fmtNum(whatIf.leadDays, 1)} d
            </dd>
            {whatIf.notes.length > 0 && (
              <>
                <dt>Notes</dt>
                <dd>{whatIf.notes.join('; ')}</dd>
              </>
            )}
          </dl>
        )}
      </div>
    </section>
  );
}
