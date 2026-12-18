// Night-over-night min/max diff between two planner runs, keyed by
// (yard, item_code). Pure: no network.

import type { MinmaxDiff, MinmaxRow, MinmaxRowWithDiff } from './types.ts';

export function rowKey(r: Pick<MinmaxRow, 'yard' | 'item_code'>): string {
  return `${r.yard}|${r.item_code}`;
}

function delta(a: number | null, b: number | null): number | null {
  return a === null || b === null ? null : a - b;
}

export function diffRow(curr: MinmaxRow, prev: MinmaxRow | undefined): MinmaxDiff {
  if (!prev) {
    return { status: 'new', prev_min: null, prev_max: null, prev_stocked: null, min_delta: null, max_delta: null, stocked_changed: false };
  }
  const min_delta = delta(curr.min_qty, prev.min_qty);
  const max_delta = delta(curr.max_qty, prev.max_qty);
  const stocked_changed = (curr.stocked ?? null) !== (prev.stocked ?? null);
  const nullChanged = (curr.min_qty === null) !== (prev.min_qty === null) || (curr.max_qty === null) !== (prev.max_qty === null);
  const changed = stocked_changed || nullChanged || (min_delta ?? 0) !== 0 || (max_delta ?? 0) !== 0;
  return {
    status: changed ? 'changed' : 'same',
    prev_min: prev.min_qty,
    prev_max: prev.max_qty,
    prev_stocked: prev.stocked,
    min_delta,
    max_delta,
    stocked_changed,
  };
}

export interface DiffSummary {
  changed: number;
  new: number;
  removed: number;
  same: number;
  stocked_changed: number;
}

export interface DiffResult {
  rows: MinmaxRowWithDiff[];
  removed: MinmaxRow[];
  summary: DiffSummary;
}

export function diffRuns(curr: MinmaxRow[], prev: MinmaxRow[]): DiffResult {
  const prevMap = new Map(prev.map((r) => [rowKey(r), r]));
  const seen = new Set<string>();
  const summary: DiffSummary = { changed: 0, new: 0, removed: 0, same: 0, stocked_changed: 0 };
  const rows = curr.map((r) => {
    const k = rowKey(r);
    seen.add(k);
    const d = diffRow(r, prevMap.get(k));
    summary[d.status] += 1;
    if (d.stocked_changed) summary.stocked_changed += 1;
    return { ...r, diff: d };
  });
  const removed = prev.filter((r) => !seen.has(rowKey(r)));
  summary.removed = removed.length;
  return { rows, removed, summary };
}
