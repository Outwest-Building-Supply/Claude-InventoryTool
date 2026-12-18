import { demandSeries, seriesLabel, sparkPath } from '@/lib/sparkline.ts';

const W = 72;
const H = 20;

/** Inline SVG demand sparkline from the row's details JSON (details.m, the
 * monthly series), or a flat dashed line when no series is published. */
export default function Sparkline({ details }: { details: Record<string, unknown> }) {
  const series = demandSeries(details);
  if (!series) {
    return (
      <svg className="spark" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label="No demand history published">
        <title>No demand history published</title>
        <line x1="2" y1={H / 2} x2={W - 2} y2={H / 2} />
      </svg>
    );
  }
  const label = seriesLabel(series);
  return (
    <svg className="spark" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label}>
      <title>{label}</title>
      <path d={sparkPath(series, W, H)} />
    </svg>
  );
}
