// Inline SVG sparkline helpers. Since PR #34 the nightly publish writes
// details.m: monthly units sold, oldest first (planner/publish.py
// demand_series(); whole numbers as ints, others to 2 decimals). It is left
// out when there is no usable history (too short, not numeric or all zeros),
// and then the row shows a flat "no series" mark. The other SERIES_KEYS are
// accepted for older or future payloads.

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

/** Screen-reader / tooltip text for a series, e.g.
 * "Monthly demand, last 24 months, low 0 to high 120". */
export function seriesLabel(values: number[]): string {
  const fmt = (v: number) => (Number.isInteger(v) ? String(v) : v.toFixed(2).replace(/0+$/, '').replace(/\.$/, ''));
  return `Monthly demand, last ${values.length} months, low ${fmt(Math.min(...values))} to high ${fmt(Math.max(...values))}`;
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
