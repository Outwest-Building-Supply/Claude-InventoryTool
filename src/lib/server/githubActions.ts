// Minimal GitHub REST client for "Re-run Planner Now" (PR #37). Two calls
// only, both on one workflow file: list its recent runs, and dispatch it.
// Uses global fetch (injectable for tests). Failures become a GitHubError
// with a short kind; GitHub response bodies and the token never reach an
// error message, a response or a log.

import type { RerunConfig } from '../env.ts';

export const WORKFLOW_FILE = 'bistrack-nightly-load.yml';
export const GITHUB_API = 'https://api.github.com';
export const GITHUB_API_VERSION = '2022-11-28';
export const TIMEOUT_MS = 8000;
/** Runs listed per status check; pull_request runs (always dry runs) are skipped. */
export const RUNS_PAGE = 10;

export interface LatestRun {
  id: number;
  status: string;
  conclusion: string | null;
  createdAt: string;
  updatedAt: string;
  htmlUrl: string;
  event: string;
}

export type GitHubErrorKind = 'network' | 'timeout' | 'unauthorized' | 'not_found' | 'rejected' | 'bad_response';

export class GitHubError extends Error {
  kind: GitHubErrorKind;
  status: number | null;
  constructor(kind: GitHubErrorKind, status: number | null = null) {
    super(`github actions error: ${kind}${status ? ` (${status})` : ''}`);
    this.kind = kind;
    this.status = status;
  }
}

export interface GitHubActionsClient {
  /** The newest run of the workflow that was not started by a pull request, or null. */
  latestRun(): Promise<LatestRun | null>;
  /** workflow_dispatch with publish_only=true and dry_run=false (a real publish). */
  dispatch(): Promise<void>;
  /** The configured ref (branch) the dispatch runs on. */
  readonly ref: string;
}

type Fetch = typeof fetch;

/** The exact dispatch body. dry_run must be sent as "false": the workflow's
 * dry_run input defaults to true, and the publish step adds --dry-run when a
 * workflow_dispatch run has dry_run true, so publish_only alone writes nothing. */
export function dispatchPayload(ref: string) {
  return { ref, inputs: { publish_only: 'true', dry_run: 'false' } };
}

function statusKind(status: number): GitHubErrorKind {
  if (status === 401 || status === 403) return 'unauthorized';
  if (status === 404) return 'not_found';
  return 'rejected';
}

function str(v: unknown): string {
  return typeof v === 'string' ? v : '';
}

/** Keep only the fields the dashboard shows. */
export function pickRun(raw: unknown): LatestRun | null {
  if (!raw || typeof raw !== 'object') return null;
  const r = raw as Record<string, unknown>;
  if (typeof r.id !== 'number' || !Number.isSafeInteger(r.id)) return null;
  const url = str(r.html_url);
  return {
    id: r.id,
    status: str(r.status),
    conclusion: typeof r.conclusion === 'string' ? r.conclusion : null,
    createdAt: str(r.created_at),
    updatedAt: str(r.updated_at),
    htmlUrl: url.startsWith('https://') ? url : '',
    event: str(r.event),
  };
}

export function githubActionsClient(cfg: RerunConfig, fetchImpl: Fetch = fetch, timeoutMs = TIMEOUT_MS): GitHubActionsClient {
  const base = `${GITHUB_API}/repos/${cfg.repo}/actions/workflows/${WORKFLOW_FILE}`;
  const headers = (): Record<string, string> => ({
    Accept: 'application/vnd.github+json',
    Authorization: `Bearer ${cfg.token}`,
    'X-GitHub-Api-Version': GITHUB_API_VERSION,
    'User-Agent': 'replenishment-planner-dashboard',
  });

  async function call(url: string, init: RequestInit): Promise<Response> {
    try {
      return await fetchImpl(url, { ...init, cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(timeoutMs) });
    } catch (e) {
      const name = (e as { name?: string } | null)?.name;
      throw new GitHubError(name === 'TimeoutError' || name === 'AbortError' ? 'timeout' : 'network');
    }
  }

  return {
    ref: cfg.ref,
    async latestRun() {
      const res = await call(`${base}/runs?per_page=${RUNS_PAGE}`, { method: 'GET', headers: headers() });
      if (!res.ok) throw new GitHubError(statusKind(res.status), res.status);
      let body: unknown;
      try {
        body = await res.json();
      } catch {
        throw new GitHubError('bad_response', res.status);
      }
      const runs = (body as { workflow_runs?: unknown } | null)?.workflow_runs;
      if (!Array.isArray(runs)) throw new GitHubError('bad_response', res.status);
      for (const raw of runs) {
        const run = pickRun(raw);
        if (run && run.event !== 'pull_request' && run.event !== 'pull_request_target') return run;
      }
      return null;
    },
    async dispatch() {
      const res = await call(`${base}/dispatches`, {
        method: 'POST',
        headers: { ...headers(), 'Content-Type': 'application/json' },
        body: JSON.stringify(dispatchPayload(cfg.ref)),
      });
      if (res.status !== 204 && res.status !== 200) throw new GitHubError(statusKind(res.status), res.status);
    },
  };
}
