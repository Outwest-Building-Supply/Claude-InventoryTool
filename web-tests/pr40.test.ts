// PR #40: /api/planner/run reports a newer failed run (latest_failed) while
// the data stays on the last passed run. Made-up data only.
import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { handleRun, type HandlerDeps, type PlannerStore } from '../src/lib/api/handlers.ts';
import { failedRunBannerText, failedRunNotice } from '../src/lib/runNotice.ts';
import type { PlannerRun, RunPayload } from '../src/lib/types.ts';
import { run } from './fixtures.ts';

const NOTE = 'blocked: 1 section(s) on 1 sheet(s) failed a blocking check; see SHEET-1';

function failed(id: number, note: string | null = NOTE): PlannerRun {
  return { ...run(id, 'failed'), note };
}

function store(good: PlannerRun | null, newest: PlannerRun | null | (() => Promise<PlannerRun | null>)): PlannerStore {
  const nope = async () => { throw new Error('not used'); };
  return {
    latestGoodRun: async () => good,
    latestRun: typeof newest === 'function' ? newest : async () => newest,
    recentPassedRuns: async () => (good ? [good] : []),
    getRun: nope, minmaxRows: nope, orderLines: nope, artifacts: nope, signedUrl: nope,
  };
}

function deps(s: PlannerStore): HandlerDeps {
  return {
    missingConfig: () => [],
    getUser: async () => ({ id: 'u-1', email: 'user@example.test' }),
    isAllowed: () => true,
    store: () => s,
  };
}

async function call(s: PlannerStore): Promise<{ status: number; body: RunPayload }> {
  const res = await handleRun(new Request('http://localhost/api/planner/run'), deps(s));
  return { status: res.status, body: (await res.json()) as RunPayload };
}

describe('handleRun latest_failed', () => {
  it('newest run is the passed run: latest_failed is null, data populated', async () => {
    const good = run(5);
    const { status, body } = await call(store(good, good));
    assert.equal(status, 200);
    assert.equal(body.latest_failed, null);
    assert.equal(body.latest?.id, 5);
    assert.deepEqual(body.recent.map((r) => r.id), [5]);
  });

  it('newer failed run after a passed run: notice set, data stays on the passed run', async () => {
    const good = run(5);
    const bad = failed(6);
    const { status, body } = await call(store(good, bad));
    assert.equal(status, 200);
    assert.deepEqual(body.latest_failed, {
      id: 6, run_date: bad.run_date, started_at: bad.started_at, finished_at: bad.finished_at, status: 'failed', note: NOTE,
    });
    assert.equal(body.latest?.id, 5);
    assert.equal(body.latest?.status, 'passed');
    assert.deepEqual(body.recent.map((r) => r.id), [5]);
    assert.equal(body.user.email, 'user@example.test');
  });

  it('no passed run and no runs at all: 200 with empty data', async () => {
    const { status, body } = await call(store(null, null));
    assert.equal(status, 200);
    assert.equal(body.latest, null);
    assert.deepEqual(body.recent, []);
    assert.equal(body.latest_failed, null);
  });

  it('no passed run but a failed newest run: 200 with the notice', async () => {
    const { status, body } = await call(store(null, failed(1)));
    assert.equal(status, 200);
    assert.equal(body.latest, null);
    assert.deepEqual(body.recent, []);
    assert.equal(body.latest_failed?.id, 1);
    assert.equal(body.latest_failed?.status, 'failed');
  });

  it('older failed run (id below the passed run): null', async () => {
    const { body } = await call(store(run(5), failed(4)));
    assert.equal(body.latest_failed, null);
    assert.equal(body.latest?.id, 5);
  });

  it('latestRun throwing: still 200, notice left off, data loads', async () => {
    const { status, body } = await call(store(run(5), async () => { throw new Error('view missing'); }));
    assert.equal(status, 200);
    assert.equal(body.latest_failed, null);
    assert.equal(body.latest?.id, 5);
  });

  it('latestRun throwing synchronously: still 200', async () => {
    const s = store(run(5), null);
    s.latestRun = () => { throw new Error('boom'); };
    const { status, body } = await call(s);
    assert.equal(status, 200);
    assert.equal(body.latest_failed, null);
  });

  it('latestGoodRun throwing is still a 500 (unchanged)', async () => {
    const s = store(run(5), null);
    s.latestGoodRun = async () => { throw new Error('boom'); };
    const res = await handleRun(new Request('http://localhost/api/planner/run'), deps(s));
    assert.equal(res.status, 500);
    assert.deepEqual(await res.json(), { error: 'server_error', where: 'run' });
  });
});

describe('failedRunNotice', () => {
  it('null when there is no newest run', () => assert.equal(failedRunNotice(null, run(1)), null));
  it('null when the newest run passed or is running', () => {
    assert.equal(failedRunNotice(run(3), run(3)), null);
    assert.equal(failedRunNotice(run(4, 'running'), run(3)), null);
  });
  it('null when the failed run is not newer than the passed run', () => {
    assert.equal(failedRunNotice(failed(2), run(3)), null);
    assert.equal(failedRunNotice(failed(3), run(3)), null);
  });
  it('metadata only, from the failed run', () => {
    const n = failedRunNotice({ ...failed(7), minmax_rows: 99 }, run(3));
    assert.deepEqual(Object.keys(n ?? {}).sort(), ['finished_at', 'id', 'note', 'run_date', 'started_at', 'status']);
    assert.equal(n?.id, 7);
    assert.equal(n?.note, NOTE);
  });
  it('set when no passed run exists', () => assert.equal(failedRunNotice(failed(1, null), null)?.note, null));
});

describe('failedRunBannerText', () => {
  it('names both runs when a passed run is shown', () => {
    const f = failedRunNotice(failed(6), run(5))!;
    assert.equal(
      failedRunBannerText(f, { id: 5, run_date: '2026-01-06' }),
      `The latest planner run (#6, ${f.run_date}) failed its checks, so the dashboard is showing the last passed run (#5, 2026-01-06).`,
    );
  });
  it('empty state when no run has passed', () => {
    const f = failedRunNotice(failed(1), null)!;
    assert.equal(failedRunBannerText(f, null), `The latest planner run (#1, ${f.run_date}) failed its checks. No passed planner run yet.`);
  });
  it('never uses an em dash', () => {
    const f = failedRunNotice(failed(6), null)!;
    assert.ok(!/\u2014/.test(failedRunBannerText(f, null) + failedRunBannerText(f, run(5))));
  });
});
