// /api/rules/rerun request handlers (PR #37, Rules UI plan Phase 3): the
// editor-only "Re-run Planner Now" button. Free of Next.js imports so they
// can be tested with plain Request objects and a fake GitHub client.
//
// Gating, as /api/rules: (1) configuration (503), (2) signed in (401),
// (3) email allowlist (403 forbidden); POST also needs (4)
// PLANNER_RULE_EDITORS (403 forbidden_editor). Every response is JSON with
// Cache-Control: no-store. GitHub problems never become a 500 and never echo
// GitHub's response or the token.

import type { GitHubActionsClient, LatestRun } from '../server/githubActions.ts';
import { guard, json, type AuthUser, type GuardDeps } from './handlers.ts';

export interface RerunDeps extends GuardDeps {
  /** PLANNER_RULE_EDITORS: may this signed-in user start a run? */
  canEdit(user: AuthUser): boolean;
  /** The GitHub client, or null when GITHUB_ACTIONS_DISPATCH_TOKEN (or the
   * repo / ref settings) are not usable. */
  github(): GitHubActionsClient | null;
  now(): Date;
}

/** GitHub run statuses that mean a run has not finished. */
export const BUSY_STATUSES = ['queued', 'in_progress', 'waiting', 'requested', 'pending'] as const;

export function isBusy(run: LatestRun | null): boolean {
  return !!run && (BUSY_STATUSES as readonly string[]).includes(run.status);
}

export const STARTED_MESSAGE = 'Planner refresh started (~35 seconds)';

export async function handleRerunGet(_req: Request, deps: RerunDeps): Promise<Response> {
  const g = await guard(deps);
  if (!g.ok) return g.res;
  const gh = deps.github();
  if (!gh) return json({ configured: false, canRerun: false, latestRun: null });
  const canRerun = deps.canEdit(g.user);
  try {
    const latestRun = await gh.latestRun();
    return json({ configured: true, canRerun, latestRun });
  } catch {
    return json({ configured: true, canRerun, latestRun: null, statusError: 'github_unavailable' });
  }
}

async function jsonBody(req: Request): Promise<boolean> {
  // JSON only, as the other rules writes: a cross-site HTML form cannot send
  // application/json without a CORS preflight, which this app never allows.
  if (!(req.headers.get('content-type') ?? '').toLowerCase().startsWith('application/json')) return false;
  try {
    const b = await req.json();
    return !!b && typeof b === 'object' && !Array.isArray(b);
  } catch {
    return false;
  }
}

export async function handleRerunPost(req: Request, deps: RerunDeps): Promise<Response> {
  const g = await guard(deps);
  if (!g.ok) return g.res;
  if (!deps.canEdit(g.user))
    return json({ error: 'forbidden_editor', message: 'Your account can view the planner status but not start a run.' }, 403);
  if (!(await jsonBody(req))) return json({ error: 'invalid_body', message: 'Send a JSON object.' }, 400);
  const gh = deps.github();
  if (!gh)
    return json({ error: 'rerun_not_configured', message: 'Running the planner from here is not set up yet. Edits still apply at 3:11 AM ET.' }, 503);

  let latest: LatestRun | null;
  try {
    latest = await gh.latestRun();
  } catch {
    return json({ error: 'rerun_dispatch_failed', message: 'GitHub could not be reached, so nothing was started. Try again shortly.' }, 502);
  }
  if (isBusy(latest))
    return json({ error: 'rerun_already_running', message: 'A planner run is already going. Wait for it to finish.', latestRun: latest }, 409);

  try {
    await gh.dispatch();
  } catch {
    return json({ error: 'rerun_dispatch_failed', message: 'GitHub did not accept the request, so nothing was started. Try again shortly.' }, 502);
  }
  return json({ ok: true, dispatchedAt: deps.now().toISOString(), message: STARTED_MESSAGE, previousRunId: latest?.id ?? null }, 202);
}
