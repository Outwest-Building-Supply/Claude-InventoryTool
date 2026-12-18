import { demandSeries, sparkPath } from '@/lib/sparkline.ts';

const W = 72;
const H = 20;

/** Inline SVG demand sparkline from the row's details JSON, or a flat dashed
 * line when no series is published. */
export default function Sparkline({ details }: { details: Record<string, unknown> }) {
  const series = demandSeries(details);
  if (!series) {
    return (
      <svg className="spark" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label="No demand series published">
        <line x1="2" y1={H / 2} x2={W - 2} y2={H / 2} />
      </svg>
    );
  }
  return (
    <svg className="spark" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Demand trend, ${series.length} points`}>
      <path d={sparkPath(series, W, H)} />
    </svg>
  );
}
