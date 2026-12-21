import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import {
  handleArtifacts, handleDownload, handleMinmax, handleOrders, handleRun,
  type AuthUser, type HandlerDeps, type OrderFilters, type PlannerStore,
} from '../src/lib/api/handlers.ts';
import { artifact, line, mm, run } from './fixtures.ts';

interface Calls { signed: { bucket: string; path: string; seconds: number }[]; orderFilters: OrderFilters[]; storeUsed: number }

function fakeStore(calls: Calls): PlannerStore {
  const runs = new Map([[1, run(1)], [2, run(2)], [3, run(3, 'failed')]]);
  return {
    latestGoodRun: async () => runs.get(2)!,
    latestRun: async () => runs.get(2)!,
    recentPassedRuns: async () => [runs.get(2)!, runs.get(1)!],
    getRun: async (id) => runs.get(id) ?? null,
    minmaxRows: async (id) => id === 2
      ? [mm('YARD-A', 'ITEM-001', 5, 10), mm('YARD-A', 'ITEM-002', 1, 2)]
      : [mm('YARD-A', 'ITEM-001', 4, 10), mm('YARD-B', 'ITEM-009', 1, 1)],
    orderLines: async (_id, f) => { calls.orderFilters.push(f); return [line(1), line(2, { section: 'check' })]; },
    artifacts: async (id) => [artifact(id, 'sheet_one.xlsx'), artifact(id, 'order_summary_2026-01-02.html', { artifact_type: 'summary_html' }),
      artifact(id, 'tampered.xlsx', { storage_path: `2026-01-02/${id}/../other/secret.xlsx` }),
      artifact(id, 'wrong_bucket.xlsx', { storage_bucket: 'other-bucket' })],
    signedUrl: async (bucket, path, seconds) => { calls.signed.push({ bucket, path, seconds }); return 'https://storage.example.test/signed?token=x'; },
  };
}

function deps(user: AuthUser | null, opts: { missing?: string[]; allowed?: boolean } = {}) {
  const calls: Calls = { signed: [], orderFilters: [], storeUsed: 0 };
  const d: HandlerDeps = {
    missingConfig: () => opts.missing ?? [],
    getUser: async () => user,
    isAllowed: () => opts.allowed ?? true,
    store: () => { calls.storeUsed++; return fakeStore(calls); },
  };
  return { d, calls };
}

const USER: AuthUser = { id: 'u-1', email: 'user@example.test' };
const req = (path: string) => new Request(`http://localhost${path}`);
const HANDLERS = [
  ['run', handleRun, '/api/planner/run'],
  ['minmax', handleMinmax, '/api/planner/minmax?run_id=2'],
  ['orders', handleOrders, '/api/planner/orders?run_id=2'],
  ['artifacts', handleArtifacts, '/api/planner/artifacts?run_id=2'],
  ['download', handleDownload, '/api/planner/artifacts/download?run_id=2&file=sheet_one.xlsx'],
] as const;

describe('auth gating', () => {
  for (const [name, h, path] of HANDLERS) {
    it(`${name}: 401 without a session and never touches the store`, async () => {
      const { d, calls } = deps(null);
      const res = await h(req(path), d);
      assert.equal(res.status, 401);
      assert.deepEqual(await res.json(), { error: 'unauthenticated' });
      assert.equal(calls.storeUsed, 0);
      assert.equal(res.headers.get('cache-control'), 'no-store');
    });
    it(`${name}: 401 when getUser throws`, async () => {
      const { d } = deps(null);
      d.getUser = async () => { throw new Error('bad cookie'); };
      assert.equal((await h(req(path), d)).status, 401);
    });
    it(`${name}: 403 when the user is not on the allowlist`, async () => {
      const { d, calls } = deps(USER, { allowed: false });
      assert.equal((await h(req(path), d)).status, 403);
      assert.equal(calls.storeUsed, 0);
    });
    it(`${name}: 503 naming missing env vars when not configured`, async () => {
      const { d } = deps(USER, { missing: ['SUPABASE_SERVICE_ROLE_KEY'] });
      const res = await h(req(path), d);
      assert.equal(res.status, 503);
      assert.deepEqual(await res.json(), { error: 'not_configured', missing: ['SUPABASE_SERVICE_ROLE_KEY'] });
    });
    it(`${name}: 200 when signed in`, async () => {
      const { d } = deps(USER);
      assert.equal((await h(req(path), d)).status, 200);
    });
  }
});

describe('handlers', () => {
  it('run returns latest and recent passed runs', async () => {
    const body = await (await handleRun(req('/api/planner/run'), deps(USER).d)).json();
    assert.equal(body.latest.id, 2);
    assert.deepEqual(body.recent.map((r: { id: number }) => r.id), [2, 1]);
  });
  it('minmax rejects bad, unknown and failed run ids', async () => {
    const { d } = deps(USER);
    assert.equal((await handleMinmax(req('/api/planner/minmax'), d)).status, 400);
    assert.equal((await handleMinmax(req('/api/planner/minmax?run_id=abc'), d)).status, 400);
    assert.equal((await handleMinmax(req('/api/planner/minmax?run_id=0'), d)).status, 400);
    assert.equal((await handleMinmax(req('/api/planner/minmax?run_id=99'), d)).status, 404);
    assert.equal((await handleMinmax(req('/api/planner/minmax?run_id=3'), d)).status, 404);
    assert.equal((await handleMinmax(req('/api/planner/minmax?run_id=2&prev_run_id=2'), d)).status, 400);
  });
  it('minmax with prev_run_id returns diffs', async () => {
    const body = await (await handleMinmax(req('/api/planner/minmax?run_id=2&prev_run_id=1'), deps(USER).d)).json();
    assert.equal(body.count, 2);
    assert.equal(body.rows[0].diff.status, 'changed');
    assert.equal(body.rows[0].diff.min_delta, 1);
    assert.equal(body.rows[1].diff.status, 'new');
    assert.equal(body.removed.length, 1);
    assert.deepEqual(body.diff_summary, { changed: 1, new: 1, removed: 1, same: 0, stocked_changed: 0 });
  });
  it('orders validates filters and passes them to the store', async () => {
    const { d, calls } = deps(USER);
    assert.equal((await handleOrders(req('/api/planner/orders?run_id=2&section=bogus'), d)).status, 400);
    assert.equal((await handleOrders(req('/api/planner/orders?run_id=2&yard=%27%3Bdrop'), d)).status, 400);
    const res = await handleOrders(req('/api/planner/orders?run_id=2&section=check&yard=YARD-A&buyer_sheet=SHEET-1'), d);
    assert.equal(res.status, 200);
    assert.deepEqual(calls.orderFilters.at(-1), { yard: 'YARD-A', buyer_sheet: 'SHEET-1', section: 'check' });
  });
  it('artifacts never exposes storage paths or buckets', async () => {
    const body = await (await handleArtifacts(req('/api/planner/artifacts?run_id=2'), deps(USER).d)).json();
    assert.equal(body.artifacts.length, 4);
    for (const a of body.artifacts) {
      assert.equal(a.storage_path, undefined);
      assert.equal(a.storage_bucket, undefined);
    }
  });
});

describe('download validation', () => {
  const dl = (q: string) => {
    const x = deps(USER);
    return handleDownload(req(`/api/planner/artifacts/download?${q}`), x.d).then((res) => ({ res, calls: x.calls }));
  };
  it('signs a 60-second URL for a file listed for the run', async () => {
    const { res, calls } = await dl('run_id=2&file=sheet_one.xlsx');
    assert.equal(res.status, 200);
    const body = await res.json();
    assert.equal(body.file_name, 'sheet_one.xlsx');
    assert.equal(body.expires_in, 60);
    assert.deepEqual(calls.signed, [{ bucket: 'planner-sheets', path: '2026-01-02/2/sheet_one.xlsx', seconds: 60 }]);
  });
  for (const bad of ['../2026-01-02/1/sheet_one.xlsx', '..%2F..%2Fsecret', '%2Fetc%2Fpasswd', 'a/b.xlsx', 'a%5Cb.xlsx', '.hidden', '', 'x%00.xlsx']) {
    it(`rejects path-like name ${JSON.stringify(bad)} with 400 and signs nothing`, async () => {
      const { res, calls } = await dl(`run_id=2&file=${bad}`);
      assert.equal(res.status, 400);
      assert.equal(calls.signed.length, 0);
    });
  }
  it('rejects a missing file parameter', async () => {
    const { res } = await dl('run_id=2');
    assert.equal(res.status, 400);
  });
  it('404 for a file not in planner_sheet_artifacts for the run', async () => {
    const { res, calls } = await dl('run_id=2&file=not_listed.xlsx');
    assert.equal(res.status, 404);
    assert.equal(calls.signed.length, 0);
  });
  it('404 when the row points outside its run folder or bucket', async () => {
    for (const f of ['tampered.xlsx', 'wrong_bucket.xlsx']) {
      const { res, calls } = await dl(`run_id=2&file=${f}`);
      assert.equal(res.status, 404, f);
      assert.equal(calls.signed.length, 0);
    }
  });
  it('404 for a failed run, 400 for a bad run id', async () => {
    assert.equal((await dl('run_id=3&file=sheet_one.xlsx')).res.status, 404);
    assert.equal((await dl('run_id=-1&file=sheet_one.xlsx')).res.status, 400);
  });
});
