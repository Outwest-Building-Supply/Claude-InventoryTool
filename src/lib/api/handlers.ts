// /api/planner/* request handlers, free of Next.js and Supabase imports so
// they can be tested with plain Request objects and a fake store.
//
// Every handler: (1) configuration check (503 with the missing variable
// names), (2) signed-in user check (401), (3) optional email allowlist (403),
// (4) parameter validation (400), (5) read-only queries through PlannerStore
// (server side, service role). Responses are JSON with Cache-Control: no-store.
// Error bodies never echo row data or secrets.

import { parseRunId, resolveArtifact, SIGNED_URL_SECONDS } from '../artifacts.ts';
import { diffRuns } from '../diff.ts';
import { failedRunNotice } from '../runNotice.ts';
import type { MinmaxRow, OrderLine, PlannerRun, RunPayload, Section, SheetArtifact } from '../types.ts';
import { SECTIONS } from '../types.ts';

export interface AuthUser {
  id: string;
  email: string | null;
}

export interface OrderFilters {
  yard?: string;
  buyer_sheet?: string;
  section?: Section;
}

/** Read-only access to the publish tables. The real one is
 * src/lib/server/store.ts (supabase-js, service role, paged reads). */
export interface PlannerStore {
  latestGoodRun(): Promise<PlannerRun | null>;
  /** Newest run of any status (view latest_planner_run). */
  latestRun(): Promise<PlannerRun | null>;
  recentPassedRuns(limit: number): Promise<PlannerRun[]>;
  getRun(runId: number): Promise<PlannerRun | null>;
  minmaxRows(runId: number): Promise<MinmaxRow[]>;
  orderLines(runId: number, filters: OrderFilters): Promise<OrderLine[]>;
  artifacts(runId: number): Promise<SheetArtifact[]>;
  signedUrl(bucket: string, path: string, seconds: number, downloadName: string): Promise<string>;
}

export interface HandlerDeps {
  /** Names of missing environment variables ([] when configured). */
  missingConfig(): string[];
  /** The signed-in Supabase user from the request cookies, or null. */
  getUser(): Promise<AuthUser | null>;
  /** Whether this signed-in user may read the planner (email allowlist). */
  isAllowed(user: AuthUser): boolean;
  store(): PlannerStore;
}

const NO_STORE = { 'Cache-Control': 'no-store' };

export function json(body: unknown, status = 200): Response {
  return Response.json(body, { status, headers: NO_STORE });
}

type Guard = { ok: true; user: AuthUser } | { ok: false; res: Response };

export type GuardDeps = Pick<HandlerDeps, 'missingConfig' | 'getUser' | 'isAllowed'>;

export async function guard(deps: GuardDeps): Promise<Guard> {
  const missing = deps.missingConfig();
  if (missing.length) return { ok: false, res: json({ error: 'not_configured', missing }, 503) };
  let user: AuthUser | null = null;
  try {
    user = await deps.getUser();
  } catch {
    user = null;
  }
  if (!user) return { ok: false, res: json({ error: 'unauthenticated' }, 401) };
  if (!deps.isAllowed(user)) return { ok: false, res: json({ error: 'forbidden' }, 403) };
  return { ok: true, user };
}

function serverError(where: string): Response {
  return json({ error: 'server_error', where }, 500);
}

/** A run id that names a passed run, or an error response. */
async function passedRun(store: PlannerStore, raw: string | null, name = 'run_id'): Promise<{ run: PlannerRun } | { res: Response }> {
  const id = parseRunId(raw);
  if (id === null) return { res: json({ error: `invalid ${name}` }, 400) };
  const run = await store.getRun(id);
  if (!run || run.status !== 'passed') return { res: json({ error: `${name} is not a passed planner run` }, 404) };
  return { run };
}

const TEXT_FILTER = /^[A-Za-z0-9 _.&()\/-]{1,80}$/;

export async function handleRun(_req: Request, deps: HandlerDeps): Promise<Response> {
  const g = await guard(deps);
  if (!g.ok) return g.res;
  try {
    const store = deps.store();
    // latestRun() only feeds the failed-run notice: if it fails, the main
    // data still loads and the notice is left off.
    const [latest, recent, newest] = await Promise.all([
      store.latestGoodRun(),
      store.recentPassedRuns(30),
      (async () => store.latestRun())().catch(() => null),
    ]);
    const body: RunPayload = { latest, recent, latest_failed: failedRunNotice(newest, latest), user: { email: g.user.email } };
    return json(body);
  } catch {
    return serverError('run');
  }
}

export async function handleMinmax(req: Request, deps: HandlerDeps): Promise<Response> {
  const g = await guard(deps);
  if (!g.ok) return g.res;
  const url = new URL(req.url);
  try {
    const store = deps.store();
    const cur = await passedRun(store, url.searchParams.get('run_id'));
    if ('res' in cur) return cur.res;
    const prevRaw = url.searchParams.get('prev_run_id');
    const rows = await store.minmaxRows(cur.run.id);
    if (!prevRaw) return json({ run: cur.run, rows, count: rows.length });
    const prev = await passedRun(store, prevRaw, 'prev_run_id');
    if ('res' in prev) return prev.res;
    if (prev.run.id === cur.run.id) return json({ error: 'prev_run_id must differ from run_id' }, 400);
    const prevRows = await store.minmaxRows(prev.run.id);
    const d = diffRuns(rows, prevRows);
    return json({ run: cur.run, prev_run: prev.run, rows: d.rows, removed: d.removed, diff_summary: d.summary, count: d.rows.length });
  } catch {
    return serverError('minmax');
  }
}

export async function handleOrders(req: Request, deps: HandlerDeps): Promise<Response> {
  const g = await guard(deps);
  if (!g.ok) return g.res;
  const url = new URL(req.url);
  const filters: OrderFilters = {};
  for (const k of ['yard', 'buyer_sheet'] as const) {
    const v = url.searchParams.get(k);
    if (v) {
      if (!TEXT_FILTER.test(v)) return json({ error: `invalid ${k}` }, 400);
      filters[k] = v;
    }
  }
  const sec = url.searchParams.get('section');
  if (sec) {
    if (!(SECTIONS as readonly string[]).includes(sec)) return json({ error: 'invalid section' }, 400);
    filters.section = sec as Section;
  }
  try {
    const store = deps.store();
    const cur = await passedRun(store, url.searchParams.get('run_id'));
    if ('res' in cur) return cur.res;
    const lines = await store.orderLines(cur.run.id, filters);
    return json({ run: cur.run, lines, count: lines.length });
  } catch {
    return serverError('orders');
  }
}

export async function handleArtifacts(req: Request, deps: HandlerDeps): Promise<Response> {
  const g = await guard(deps);
  if (!g.ok) return g.res;
  const url = new URL(req.url);
  try {
    const store = deps.store();
    const cur = await passedRun(store, url.searchParams.get('run_id'));
    if ('res' in cur) return cur.res;
    const rows = await store.artifacts(cur.run.id);
    // storage_path and bucket stay server side.
    const artifacts = rows.map(({ run_id, file_name, artifact_type, buyer_sheet, byte_size, created_at }) => ({
      run_id,
      file_name,
      artifact_type,
      buyer_sheet,
      byte_size,
      created_at,
    }));
    return json({ run: cur.run, artifacts });
  } catch {
    return serverError('artifacts');
  }
}

export async function handleDownload(req: Request, deps: HandlerDeps): Promise<Response> {
  const g = await guard(deps);
  if (!g.ok) return g.res;
  const url = new URL(req.url);
  const runId = parseRunId(url.searchParams.get('run_id'));
  if (runId === null) return json({ error: 'invalid run_id' }, 400);
  const file = url.searchParams.get('file');
  try {
    const store = deps.store();
    const cur = await passedRun(store, String(runId));
    if ('res' in cur) return cur.res;
    const rows = await store.artifacts(runId);
    const check = resolveArtifact(rows, runId, file);
    if (!check.ok) return json({ error: check.error }, check.status);
    const a = check.artifact;
    const signed = await store.signedUrl(a.storage_bucket, a.storage_path, SIGNED_URL_SECONDS, a.file_name);
    return json({ url: signed, file_name: a.file_name, expires_in: SIGNED_URL_SECONDS });
  } catch {
    return serverError('download');
  }
}
