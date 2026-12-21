// Failed-run notice (PR #40). Since PR #39 a run whose buyer sheets fail a
// blocking check is published with status 'failed'. The dashboard keeps
// showing the last passed run and says, in a calm banner, that a newer run
// failed. Pure functions: used by /api/planner/run and the dashboard.

import type { FailedRunNotice, PlannerRun } from './types.ts';

/** The newest run's metadata when it failed and is newer than the last
 * passed run (none passed yet, or a higher id); otherwise null. */
export function failedRunNotice(newest: PlannerRun | null, good: PlannerRun | null): FailedRunNotice | null {
  if (!newest || newest.status !== 'failed') return null;
  if (good && newest.id <= good.id) return null;
  const { id, run_date, started_at, finished_at, status, note } = newest;
  return { id, run_date, started_at, finished_at, status, note };
}

/** Banner text for a failed newest run. `good` is the last passed run shown,
 * or null when none has passed yet. The run's note is shown separately. */
export function failedRunBannerText(failed: FailedRunNotice, good: Pick<PlannerRun, 'id' | 'run_date'> | null): string {
  const head = `The latest planner run (#${failed.id}, ${failed.run_date}) failed its checks`;
  if (!good) return `${head}. No passed planner run yet.`;
  return `${head}, so the dashboard is showing the last passed run (#${good.id}, ${good.run_date}).`;
}
