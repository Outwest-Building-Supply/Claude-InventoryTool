// PR #37 "Re-run Planner Now": gating, status, dispatch, GitHub client and
// env validation. Made-up placeholder data only (fake run ids, fake URLs,
// a fake token); no network calls.
import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import type { AuthUser } from '../src/lib/api/handlers.ts';
import { BUSY_STATUSES, handleRerunGet, handleRerunPost, type RerunDeps } from '../src/lib/api/rerunHandlers.ts';
import { DEFAULT_GITHUB_REPO, githubRepo, githubRerunRef, rerunConfig } from '../src/lib/env.ts';
import {
  dispatchPayload, GitHubError, githubActionsClient, type GitHubActionsClient, type LatestRun,
} from '../src/lib/server/githubActions.ts';

const TOKEN = 'fake-token-DO-NOT-LEAK-0123456789';
const EDITOR: AuthUser = { id: 'u-1', email: 'editor@example.test' };
const VIEWER: AuthUser = { id: 'u-2', email: 'viewer@example.test' };
const NOW = new Date('2026-01-02T03:04:05.000Z');

function run(over: Partial<LatestRun> = {}): LatestRun {
  return {
    id: 1001,
    status: 'completed',
    conclusion: 'success',
    createdAt: '2026-01-01T08:11:00Z',
    updatedAt: '2026-01-01T08:12:00Z',
    htmlUrl: 'https://github.example/fake-owner/fake-repo/actions/runs/1001',
    event: 'schedule',
    ...over,
  };
}

class FakeGitHub implements GitHubActionsClient {
  ref = 'main';
  latest: LatestRun | null = run();
  failLatest = false;
  failDispatch = false;
  dispatched = 0;
  async latestRun() {
    if (this.failLatest) throw new GitHubError('unauthorized', 401);
    return this.latest;
  }
  async dispatch() {
    if (this.failDispatch) throw new GitHubError('rejected', 422);
    this.dispatched += 1;
  }
}

interface Opts {
  user?: AuthUser | null;
  allowed?: boolean;
  editors?: string[];
  gh?: GitHubActionsClient | null;
  missing?: string[];
}

function deps(o: Opts = {}): RerunDeps {
  const editors = o.editors ?? [EDITOR.email!];
  return {
    missingConfig: () => o.missing ?? [],
    getUser: async () => (o.user === undefined ? EDITOR : o.user),
    isAllowed: () => o.allowed ?? true,
    canEdit: (u) => !!u.email && editors.includes(u.email),
    github: () => (o.gh === undefined ? new FakeGitHub() : o.gh),
    now: () => NOW,
  };
}

const URL_ = 'https://dash.example/api/rules/rerun';
const get = () => new Request(URL_);
const post = (body: string | null = '{}', type = 'application/json') =>
  new Request(URL_, { method: 'POST', headers: type ? { 'content-type': type } : {}, body });

async function read(res: Response) {
  const text = await res.text();
  assert.ok(!text.includes(TOKEN), 'token must never appear in a response');
  assert.equal(res.headers.get('cache-control'), 'no-store');
  return { status: res.status, body: JSON.parse(text) as Record<string, unknown> };
}

// ---------------------------------------------------------------- GET

describe('GET /api/rules/rerun', () => {
  it('503 when Supabase config is missing', async () => {
    const r = await read(await handleRerunGet(get(), deps({ missing: ['SUPABASE_SERVICE_ROLE_KEY'] })));
    assert.equal(r.status, 503);
  });
  it('401 signed out', async () => {
    const r = await read(await handleRerunGet(get(), deps({ user: null })));
    assert.equal(r.status, 401);
  });
  it('403 when not on the allowlist', async () => {
    const r = await read(await handleRerunGet(get(), deps({ allowed: false })));
    assert.equal(r.status, 403);
    assert.equal(r.body.error, 'forbidden');
  });
  it('200 configured:false when the token is unset', async () => {
    const r = await read(await handleRerunGet(get(), deps({ gh: null })));
    assert.equal(r.status, 200);
    assert.deepEqual(r.body, { configured: false, canRerun: false, latestRun: null });
  });
  it('200 with the latest run; canRerun follows the editor role', async () => {
    const gh = new FakeGitHub();
    gh.latest = run({ id: 2002, status: 'in_progress', conclusion: null });
    const ed = await read(await handleRerunGet(get(), deps({ gh })));
    assert.equal(ed.status, 200);
    assert.equal(ed.body.configured, true);
    assert.equal(ed.body.canRerun, true);
    assert.deepEqual(ed.body.latestRun, gh.latest);
    const vw = await read(await handleRerunGet(get(), deps({ gh, user: VIEWER })));
    assert.equal(vw.body.canRerun, false);
    assert.deepEqual(vw.body.latestRun, gh.latest);
  });
  it('GitHub unreachable or rejecting the token is a calm 200, not a 500', async () => {
    const gh = new FakeGitHub();
    gh.failLatest = true;
    const r = await read(await handleRerunGet(get(), deps({ gh })));
    assert.equal(r.status, 200);
    assert.deepEqual(r.body, { configured: true, canRerun: true, latestRun: null, statusError: 'github_unavailable' });
  });
});

// ---------------------------------------------------------------- POST

describe('POST /api/rules/rerun', () => {
  it('401 signed out', async () => {
    const r = await read(await handleRerunPost(post(), deps({ user: null })));
    assert.equal(r.status, 401);
  });
  it('403 not allowlisted', async () => {
    const r = await read(await handleRerunPost(post(), deps({ allowed: false })));
    assert.equal(r.status, 403);
    assert.equal(r.body.error, 'forbidden');
  });
  it('403 forbidden_editor for a viewer, and when PLANNER_RULE_EDITORS is unset', async () => {
    const gh = new FakeGitHub();
    const a = await read(await handleRerunPost(post(), deps({ gh, user: VIEWER })));
    assert.equal(a.status, 403);
    assert.equal(a.body.error, 'forbidden_editor');
    const b = await read(await handleRerunPost(post(), deps({ gh, editors: [] })));
    assert.equal(b.status, 403);
    assert.equal(b.body.error, 'forbidden_editor');
    assert.equal(gh.dispatched, 0);
  });
  it('400 without a JSON body (cross-site form posts are refused)', async () => {
    const gh = new FakeGitHub();
    const r = await read(await handleRerunPost(post('publish=1', 'application/x-www-form-urlencoded'), deps({ gh })));
    assert.equal(r.status, 400);
    assert.equal(gh.dispatched, 0);
  });
  it('503 rerun_not_configured when the token is unset', async () => {
    const r = await read(await handleRerunPost(post(), deps({ gh: null })));
    assert.equal(r.status, 503);
    assert.equal(r.body.error, 'rerun_not_configured');
  });
  for (const status of BUSY_STATUSES) {
    it(`409 rerun_already_running when the latest run is ${status}`, async () => {
      const gh = new FakeGitHub();
      gh.latest = run({ id: 3003, status, conclusion: null });
      const r = await read(await handleRerunPost(post(), deps({ gh })));
      assert.equal(r.status, 409);
      assert.equal(r.body.error, 'rerun_already_running');
      assert.deepEqual(r.body.latestRun, gh.latest);
      assert.equal(gh.dispatched, 0);
    });
  }
  it('202 happy path (latest completed, or no run yet)', async () => {
    for (const latest of [run({ conclusion: 'failure' }), null]) {
      const gh = new FakeGitHub();
      gh.latest = latest;
      const r = await read(await handleRerunPost(post(), deps({ gh })));
      assert.equal(r.status, 202);
      assert.equal(r.body.ok, true);
      assert.equal(r.body.dispatchedAt, NOW.toISOString());
      assert.equal(r.body.message, 'Planner refresh started (~35 seconds)');
      assert.equal(r.body.previousRunId, latest?.id ?? null);
      assert.equal(gh.dispatched, 1);
    }
  });
  it('502 rerun_dispatch_failed when GitHub refuses the dispatch or the status check', async () => {
    const a = new FakeGitHub();
    a.failDispatch = true;
    const r = await read(await handleRerunPost(post(), deps({ gh: a })));
    assert.equal(r.status, 502);
    assert.equal(r.body.error, 'rerun_dispatch_failed');
    const b = new FakeGitHub();
    b.failLatest = true;
    const s = await read(await handleRerunPost(post(), deps({ gh: b })));
    assert.equal(s.status, 502);
    assert.equal(b.dispatched, 0);
  });
});

// ---------------------------------------------------------------- real client, mocked fetch

interface Call {
  url: string;
  init: RequestInit;
}

function mockFetch(responses: (() => Response | Promise<Response>)[]) {
  const calls: Call[] = [];
  const f = (async (url: string | URL | Request, init?: RequestInit) => {
    calls.push({ url: String(url), init: init ?? {} });
    const next = responses.shift();
    if (!next) throw new Error('unexpected call');
    return next();
  }) as typeof fetch;
  return { f, calls };
}

const runsBody = (runs: unknown[]) => Response.json({ total_count: runs.length, workflow_runs: runs });
const rawRun = (id: number, event: string, status = 'completed', conclusion: string | null = 'success') => ({
  id, event, status, conclusion,
  created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:01:00Z',
  html_url: `https://github.example/fake-owner/fake-repo/actions/runs/${id}`,
  head_sha: 'not-returned', actor: { login: 'not-returned' }, name: 'not-returned',
});

describe('GitHub Actions client (mocked fetch)', () => {
  const cfg = { token: TOKEN, repo: 'fake-owner/fake-repo', ref: 'release-test' };

  it('202 path sends the exact dispatch payload to the configured repo and ref', async () => {
    const { f, calls } = mockFetch([() => runsBody([rawRun(11, 'schedule')]), () => new Response(null, { status: 204 })]);
    const gh = githubActionsClient(cfg, f);
    const r = await read(await handleRerunPost(post(), deps({ gh })));
    assert.equal(r.status, 202);
    assert.equal(calls.length, 2);
    assert.equal(calls[0].url, 'https://api.github.com/repos/fake-owner/fake-repo/actions/workflows/bistrack-nightly-load.yml/runs?per_page=10');
    assert.equal(calls[1].url, 'https://api.github.com/repos/fake-owner/fake-repo/actions/workflows/bistrack-nightly-load.yml/dispatches');
    assert.equal(calls[1].init.method, 'POST');
    assert.deepEqual(JSON.parse(String(calls[1].init.body)), { ref: 'release-test', inputs: { publish_only: 'true', dry_run: 'false' } });
    const h = calls[1].init.headers as Record<string, string>;
    assert.equal(h.Authorization, `Bearer ${TOKEN}`);
    assert.equal(h['X-GitHub-Api-Version'], '2022-11-28');
    assert.ok(h['User-Agent']);
    assert.ok(calls[1].init.signal, 'requests have a timeout');
  });

  it('default payload is { ref: "main", inputs: { publish_only: "true", dry_run: "false" } }', () => {
    const c = rerunConfig({ GITHUB_ACTIONS_DISPATCH_TOKEN: TOKEN });
    assert.ok(c);
    assert.equal(c.repo, DEFAULT_GITHUB_REPO);
    assert.deepEqual(dispatchPayload(c.ref), { ref: 'main', inputs: { publish_only: 'true', dry_run: 'false' } });
  });

  it('latestRun skips pull_request runs (always dry runs) and returns only the safe fields', async () => {
    const { f } = mockFetch([() => runsBody([rawRun(23, 'pull_request', 'in_progress', null), rawRun(22, 'workflow_dispatch')])]);
    const latest = await githubActionsClient(cfg, f).latestRun();
    assert.deepEqual(latest, {
      id: 22, status: 'completed', conclusion: 'success', createdAt: '2026-01-01T00:00:00Z', updatedAt: '2026-01-01T00:01:00Z',
      htmlUrl: 'https://github.example/fake-owner/fake-repo/actions/runs/22', event: 'workflow_dispatch',
    });
  });

  it('latestRun is null when only pull_request runs exist', async () => {
    const { f } = mockFetch([() => runsBody([rawRun(5, 'pull_request')])]);
    assert.equal(await githubActionsClient(cfg, f).latestRun(), null);
  });

  it('errors carry a kind only: no token, no GitHub body', async () => {
    const leaky = () => new Response(`bad credentials for ${TOKEN}`, { status: 401 });
    const cases: [() => Response | Promise<Response>, string][] = [
      [leaky, 'unauthorized'],
      [() => new Response('nope', { status: 404 }), 'not_found'],
      [() => new Response('{"message":"x"}', { status: 422 }), 'rejected'],
      [() => new Response('not json', { status: 200 }), 'bad_response'],
      [() => { throw new TypeError(`connect failed ${TOKEN}`); }, 'network'],
      [() => { throw Object.assign(new Error('t'), { name: 'TimeoutError' }); }, 'timeout'],
    ];
    for (const [resp, kind] of cases) {
      const { f } = mockFetch([resp]);
      await assert.rejects(githubActionsClient(cfg, f).latestRun(), (e: unknown) => {
        assert.ok(e instanceof GitHubError);
        assert.equal(e.kind, kind);
        assert.ok(!e.message.includes(TOKEN));
        assert.ok(!e.message.includes('bad credentials'));
        return true;
      });
    }
    const { f } = mockFetch([() => runsBody([]), leaky]);
    const gh = githubActionsClient(cfg, f);
    const r = await read(await handleRerunPost(post(), deps({ gh })));
    assert.equal(r.status, 502);
  });

  it('a dispatch answered with anything but 204 fails', async () => {
    const { f } = mockFetch([() => new Response('{}', { status: 422 })]);
    await assert.rejects(githubActionsClient(cfg, f).dispatch(), GitHubError);
  });
});

// ---------------------------------------------------------------- env validation

describe('Re-run env validation', () => {
  it('GITHUB_REPO: default, valid owner/repo, invalid values', () => {
    assert.equal(githubRepo({}), 'Outwest-Building-Supply/Claude-InventoryTool');
    assert.equal(githubRepo({ GITHUB_REPO: '  ' }), DEFAULT_GITHUB_REPO);
    assert.equal(githubRepo({ GITHUB_REPO: 'fake-owner/fake.repo_1' }), 'fake-owner/fake.repo_1');
    for (const bad of ['owner', 'owner/repo/extra', '../repo', 'owner/..', 'own er/repo', 'owner/repo?x=1', 'https://github.com/a/b', '-owner/repo', 'owner/']) {
      assert.equal(githubRepo({ GITHUB_REPO: bad }), null, bad);
    }
  });
  it('GITHUB_RERUN_REF: default main, valid branches, invalid values', () => {
    assert.equal(githubRerunRef({}), 'main');
    for (const ok of ['main', 'release/2026-01', 'feat_x.y']) assert.equal(githubRerunRef({ GITHUB_RERUN_REF: ok }), ok);
    for (const bad of ['../main', 'a..b', 'a//b', 'main/', 'x.lock', '-main', 'main branch', 'main;rm', 'a/.hidden', 'refs~1', 'x'.repeat(101)]) {
      assert.equal(githubRerunRef({ GITHUB_RERUN_REF: bad }), null, bad);
    }
  });
  it('rerunConfig: null without a token or with an invalid repo / ref', () => {
    assert.equal(rerunConfig({}), null);
    assert.equal(rerunConfig({ GITHUB_ACTIONS_DISPATCH_TOKEN: TOKEN, GITHUB_REPO: 'bad' }), null);
    assert.equal(rerunConfig({ GITHUB_ACTIONS_DISPATCH_TOKEN: TOKEN, GITHUB_RERUN_REF: '../x' }), null);
    assert.deepEqual(rerunConfig({ GITHUB_ACTIONS_DISPATCH_TOKEN: ` ${TOKEN} `, GITHUB_REPO: 'fake-owner/fake-repo', GITHUB_RERUN_REF: 'dev' }), {
      token: TOKEN, repo: 'fake-owner/fake-repo', ref: 'dev',
    });
  });
});
