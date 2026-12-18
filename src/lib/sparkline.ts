// Inline SVG sparkline helpers. The PR #32 details JSON has no demand series
// today; when a later publish adds one (monthly or weekly numbers) under one of
// SERIES_KEYS it is drawn, otherwise the row shows a flat "no series" mark.

export const SERIES_KEYS = ['m', 'monthly', 'weekly', 'demand', 'plan_weeks', 'series'] as const;

export function demandSeries(details: Record<string, unknown> | null | undefined): number[] | null {
  if (!details) return null;
  for (const k of SERIES_KEYS) {
    const v = details[k];
    if (Array.isArray(v) && v.length >= 2 && v.every((x) => typeof x === 'number' && Number.isFinite(x))) {
      return v as number[];
    }
  }
  return null;
}

/** SVG path "M x,y L ..." for values in a w x h box (pad px inside). */
export function sparkPath(values: number[], w: number, h: number, pad = 1.5): string {
  if (values.length === 0) return '';
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const span = hi - lo || 1;
  const step = values.length > 1 ? (w - 2 * pad) / (values.length - 1) : 0;
  return values
    .map((v, i) => {
      const x = pad + i * step;
      const y = hi === lo ? h / 2 : h - pad - ((v - lo) / span) * (h - 2 * pad);
      return `${i ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');
}
