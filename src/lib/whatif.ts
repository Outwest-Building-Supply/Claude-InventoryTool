// Read-only what-if min/max on the loaded rows (the planner.html tuning bar).
//
// The nightly engine (planner/planner_minmax.py) is the authority. The
// published rows carry the engine's plan per week (details.dwF), safety stock
// (details.ss), order lot (details.lot) and lead time (lead_time_days), but
// not the weekly demand spread or the slow lead time, so the calculated
// safety stock is rescaled from the live figure by the change in z (safety
// stock is linear in z). With the default settings the estimate reproduces
// the live min/max (min = ceil(plan/wk x lead weeks + ss), max = ceil(min + lot)).
// Nothing is written anywhere.

import type { MinmaxRow } from './types.ts';

export type Abc = 'A' | 'B' | 'C';
export type SsMode = 'calc' | 'weeks' | 'units';

export interface WhatIfSettings {
  sl: Record<Abc, number>; // service level %, per ABC class
  ssMode: SsMode;
  sw: Record<Abc, number>; // safety stock weeks (weeks mode)
  ssPct: number; // adjust calculated safety stock % (units mode)
  cap: Record<Abc, number>; // safety stock cap, weeks of plan demand
  cyc: { dw: number; st: number; ot: number }; // order cycle weeks: drywall / steel / other
  hub: { on: boolean; lt: number; lp: number; cyc: number }; // hub transfer days typical / slow, refill weeks
  minHits: number; // stock it if sold on at least N orders / yr
}

/** Same values as planner/planner_minmax.py DEFAULTS (the engine's settings). */
export const DEFAULT_SETTINGS: WhatIfSettings = {
  sl: { A: 99.5, B: 99, C: 90 },
  ssMode: 'calc',
  sw: { A: 1, B: 1, C: 0.5 },
  ssPct: 100,
  cap: { A: 3, B: 3, C: 1 },
  cyc: { dw: 1, st: 2, ot: 2 },
  hub: { on: true, lt: 2, lp: 5, cyc: 1 },
  minHits: 6,
};

export function cloneSettings(s: WhatIfSettings = DEFAULT_SETTINGS): WhatIfSettings {
  return JSON.parse(JSON.stringify(s)) as WhatIfSettings;
}

/** Inverse normal CDF (Acklam), clamped to 50% to 99.9% as in the planner. */
export function zOf(pct: number): number {
  const p = Math.min(0.999, Math.max(0.5, pct / 100));
  const a = [-39.6968302866538, 220.946098424521, -275.928510446969, 138.357751867269, -30.6647980661472, 2.50662827745924];
  const b = [-54.4760987982241, 161.585836858041, -155.698979859887, 66.8013118877197, -13.2806815528857];
  const c = [-0.00778489400243029, -0.322396458041136, -2.40075827716184, -2.54973253934373, 4.37466414146497, 2.93816398269878];
  const d = [0.00778469570904146, 0.32246712907004, 2.445134137143, 3.75440866190742];
  const pl = 0.02425;
  if (p <= 1 - pl) {
    const q = p - 0.5;
    const r = q * q;
    return ((((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q) /
      (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
  }
  const q = Math.sqrt(-2 * Math.log(1 - p));
  return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) /
    ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1);
}

export type ItemKind = 'drywall' | 'steel' | 'other';

export function itemKind(row: Pick<MinmaxRow, 'category' | 'details'>): ItemKind {
  const unit = String(row.details?.pack_unit ?? '').toLowerCase();
  if (unit === 'lift') return 'steel';
  if (unit === 'bunk') return 'drywall';
  const cat = String(row.category ?? '').toLowerCase();
  if (/steel/.test(cat)) return 'steel';
  if (/drywall/.test(cat)) return 'drywall';
  return 'other';
}

function abcOf(v: string | null): Abc {
  return v === 'A' || v === 'B' || v === 'C' ? v : 'C';
}

function num(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null;
}

export interface WhatIfResult {
  min: number;
  max: number;
  ss: number;
  lot: number;
  leadDays: number;
  stock: boolean;
  dMin: number | null;
  dMax: number | null;
  notes: string[];
}

/** Estimated min/max for one row under settings s, or null when the row has
 * no plan per week (nothing to recalculate). */
export function whatIfRow(row: MinmaxRow, s: WhatIfSettings): WhatIfResult | null {
  const det = row.details ?? {};
  const dwF = num(det.dwF);
  if (dwF === null) return null;
  const notes: string[] = [];
  const abc = abcOf(row.abc_class);
  const kind = itemKind(row);
  const steel = kind === 'steel';
  const spoke = det.role === 'spoke';
  const ssLive = num(det.ss) ?? 0;
  const liveLead = num(row.lead_time_days) ?? 0;

  // Lead time: spokes use the hub transfer days while the hub is on.
  let lead = liveLead;
  if (spoke && s.hub.on) lead = s.hub.lt;
  if (spoke && !s.hub.on) notes.push('hub off: vendor lead time not published, kept the live lead time');

  // Safety stock.
  const zLive = zOf(steel ? 99.9 : DEFAULT_SETTINGS.sl[abc]);
  const zNew = zOf(steel ? 99.9 : s.sl[abc]);
  const ssCalc = zLive > 0 ? (ssLive * zNew) / zLive : ssLive;
  let ss: number;
  if (s.ssMode === 'weeks') ss = dwF * s.sw[abc];
  else if (s.ssMode === 'units') ss = (ssCalc * s.ssPct) / 100;
  else ss = ssCalc;
  if (s.ssMode !== 'weeks') {
    const cap = dwF * (steel ? 4 : s.cap[abc]);
    if (ss > cap) {
      ss = cap;
      notes.push('safety stock capped');
    }
  }
  if (steel && ss < dwF) ss = dwF;

  // Order lot over one cycle. Same cycle as the engine: keep the live lot (it
  // carries the engine's own pack / lift rounding). Otherwise scale it and
  // round to the shared pack (or 10s for steel with no pack).
  const cycOf = (x: WhatIfSettings, hubOn: boolean) =>
    spoke && hubOn ? x.hub.cyc : kind === 'drywall' ? x.cyc.dw : steel ? x.cyc.st : x.cyc.ot;
  const cyc = cycOf(s, s.hub.on);
  const cycLive = cycOf(DEFAULT_SETTINGS, DEFAULT_SETTINGS.hub.on);
  const lotLive = num(det.lot);
  const pack = num(det.pack_set);
  let lot: number;
  if (lotLive !== null && cyc === cycLive) lot = lotLive;
  else {
    lot = Math.max(1, lotLive !== null && lotLive > 0 && cycLive > 0 ? (lotLive * cyc) / cycLive : dwF * cyc);
    if (steel && !pack) lot = Math.ceil(Math.max(lot, 10) / 10) * 10;
    else if (pack && pack > 0 && !(spoke && s.hub.on)) lot = Math.ceil(lot / pack) * pack;
    else lot = Math.ceil(lot);
  }

  // Stocked: from orders per year when published, else the live flag.
  const hits = num(det.h) ?? num(det.hits);
  const stock = hits !== null ? hits >= s.minHits : row.stocked === true;
  if (hits === null && s.minHits !== DEFAULT_SETTINGS.minHits) notes.push('orders/yr not published: stocked flag kept');
  const liveStock = row.stocked === true;

  // Min / max. Where nothing behind a figure moved, the live figure stands
  // (so the defaults reproduce the nightly numbers exactly).
  const ltd = (dwF * lead) / 7;
  let min: number;
  if (stock === liveStock && lead === liveLead && Math.abs(ss - ssLive) < 1e-9 && row.min_qty !== null) min = row.min_qty;
  else {
    min = stock ? Math.ceil(ltd + ss - 1e-9) : 0;
    if (steel && min > 0) min = Math.ceil(min / 10) * 10;
    if (kind === 'drywall' && pack && pack > 0 && min > 0 && !spoke) min = Math.ceil(min / pack) * pack;
  }
  let max: number;
  if (stock === liveStock && min === row.min_qty && lot === lotLive && row.max_qty !== null) max = row.max_qty;
  else max = stock ? Math.ceil(min + lot - 1e-9) : 0;
  return {
    min,
    max,
    ss,
    lot,
    leadDays: lead,
    stock,
    dMin: row.min_qty === null ? null : min - row.min_qty,
    dMax: row.max_qty === null ? null : max - row.max_qty,
    notes,
  };
}

export function settingsEqual(a: WhatIfSettings, b: WhatIfSettings): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}
