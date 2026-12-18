import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { isSafeFileName, parseRunId, resolveArtifact } from '../src/lib/artifacts.ts';
import { csvCell, toCsv } from '../src/lib/csv.ts';
import { diffRow, diffRuns } from '../src/lib/diff.ts';
import { configStatus, emailAllowed, publicConfig } from '../src/lib/env.ts';
import { fetchAllPages, PaginationError } from '../src/lib/paginate.ts';
import { demandSeries, sparkPath } from '../src/lib/sparkline.ts';
import { cloneSettings, DEFAULT_SETTINGS, whatIfRow, zOf } from '../src/lib/whatif.ts';
import { artifact, mm } from './fixtures.ts';

describe('csv', () => {
  it('quotes commas, quotes and newlines', () => {
    assert.equal(csvCell('a,b'), '"a,b"');
    assert.equal(csvCell('say "hi"'), '"say ""hi"""');
    assert.equal(csvCell('two\nlines'), '"two\nlines"');
    assert.equal(csvCell(null), '');
    assert.equal(csvCell(undefined), '');
    assert.equal(csvCell(true), 'Y');
    assert.equal(csvCell(NaN), '');
    assert.equal(csvCell(-3.5), '-3.5');
  });
  it('neutralises spreadsheet formulas but keeps negative numbers', () => {
    assert.equal(csvCell('=SUM(A1)'), "'=SUM(A1)");
    assert.equal(csvCell('+1+1'), "'+1+1");
    assert.equal(csvCell('@cmd'), "'@cmd");
    assert.equal(csvCell('-12'), '-12');
    assert.equal(csvCell('=a,b'), `"'=a,b"`);
  });
  it('builds rows with CRLF', () => {
    const out = toCsv([{ header: 'Item', value: (r: { c: string }) => r.c }, { header: 'Qty', value: () => 2 }], [{ c: 'ITEM-001' }, { c: 'X,Y' }]);
    assert.equal(out, 'Item,Qty\r\nITEM-001,2\r\n"X,Y",2\r\n');
  });
});

describe('fetchAllPages', () => {
  const source = (n: number) => Array.from({ length: n }, (_, i) => i);
  function pager(n: number, log: [number, number][]) {
    const all = source(n);
    return async (from: number, to: number) => { log.push([from, to]); return { data: all.slice(from, to + 1), error: null }; };
  }
  it('reads every row in chunks of 1000 (4,022 rows)', async () => {
    const log: [number, number][] = [];
    const rows = await fetchAllPages(pager(4022, log));
    assert.equal(rows.length, 4022);
    assert.deepEqual(rows.slice(-2), [4020, 4021]);
    assert.deepEqual(log, [[0, 999], [1000, 1999], [2000, 2999], [3000, 3999], [4000, 4999]]);
  });
  it('asks one more page when the count is an exact multiple', async () => {
    const log: [number, number][] = [];
    assert.equal((await fetchAllPages(pager(2000, log))).length, 2000);
    assert.equal(log.length, 3);
  });
  it('handles empty and null data', async () => {
    assert.deepEqual(await fetchAllPages(async () => ({ data: null, error: null })), []);
  });
  it('fails on an error page instead of returning a partial read', async () => {
    let i = 0;
    await assert.rejects(fetchAllPages(async () => (i++ === 0 ? { data: source(1000), error: null } : { data: null, error: { message: 'timeout' } })), PaginationError);
  });
  it('refuses more than maxRows and oversized pages', async () => {
    await assert.rejects(fetchAllPages(pager(50, []), 10, 20), PaginationError);
    await assert.rejects(fetchAllPages(async () => ({ data: source(11), error: null }), 10), PaginationError);
    await assert.rejects(fetchAllPages(pager(5, []), 0), PaginationError);
  });
});

describe('artifact validation', () => {
  it('accepts plain names, rejects path parts', () => {
    for (const ok of ['sheet_one.xlsx', 'order_summary_2026-01-02.html', 'Sheet A (1).xlsx']) assert.ok(isSafeFileName(ok), ok);
    for (const bad of ['../x.xlsx', 'a/b.xlsx', 'a\\b.xlsx', '.env', '', 'x..y', 'x\u0000.xlsx', 'a'.repeat(201), 5, null]) assert.ok(!isSafeFileName(bad), String(bad));
  });
  it('parses run ids strictly', () => {
    assert.equal(parseRunId('12'), 12);
    for (const bad of ['0', '-1', '1.5', '1e3', ' 1', 'abc', null, '99999999999999999']) assert.equal(parseRunId(bad), null, String(bad));
  });
  it('matches only rows of the run with the expected storage path', () => {
    const rows = [artifact(7, 'a.xlsx'), artifact(8, 'b.xlsx'), artifact(7, 'c.xlsx', { storage_path: '2026-01-02/8/c.xlsx' })];
    assert.equal(resolveArtifact(rows, 7, 'a.xlsx').ok, true);
    assert.deepEqual(resolveArtifact(rows, 7, 'b.xlsx'), { ok: false, status: 404, error: 'file not found for this run' });
    assert.equal(resolveArtifact(rows, 7, 'c.xlsx').ok, false);
    assert.equal(resolveArtifact(rows, 7, '../a.xlsx').ok, false);
  });
});

describe('night-over-night diff', () => {
  it('classifies changed, same, new and removed', () => {
    const prev = [mm('YARD-A', 'ITEM-001', 5, 10), mm('YARD-A', 'ITEM-002', 1, 2), mm('YARD-B', 'ITEM-003', 3, 6)];
    const curr = [mm('YARD-A', 'ITEM-001', 7, 9), mm('YARD-A', 'ITEM-002', 1, 2), mm('YARD-C', 'ITEM-004', 1, 1)];
    const d = diffRuns(curr, prev);
    assert.deepEqual(d.rows.map((r) => r.diff?.status), ['changed', 'same', 'new']);
    assert.equal(d.rows[0].diff?.min_delta, 2);
    assert.equal(d.rows[0].diff?.max_delta, -1);
    assert.deepEqual(d.removed.map((r) => r.item_code), ['ITEM-003']);
    assert.deepEqual(d.summary, { changed: 1, new: 1, removed: 1, same: 1, stocked_changed: 0 });
  });
  it('flags stocked changes and null min/max changes', () => {
    const a = diffRow(mm('Y', 'I', 1, 2, { stocked: false }), mm('Y', 'I', 1, 2, { stocked: true }));
    assert.equal(a.status, 'changed');
    assert.equal(a.stocked_changed, true);
    const b = diffRow(mm('Y', 'I', null, null), mm('Y', 'I', 1, 2));
    assert.equal(b.status, 'changed');
    assert.equal(b.min_delta, null);
  });
  it('keys on yard and item together', () => {
    const d = diffRuns([mm('YARD-A', 'ITEM-001', 1, 2)], [mm('YARD-B', 'ITEM-001', 1, 2)]);
    assert.equal(d.rows[0].diff?.status, 'new');
    assert.equal(d.summary.removed, 1);
  });
});

describe('what-if', () => {
  // plan 10/wk, 14 lead days -> lead demand 20; ss 5 -> min 25; lot 20 -> max 45
  const base = () => mm('YARD-A', 'ITEM-001', 25, 45, { abc_class: 'B', details: { dwF: 10, ss: 5, lot: 20 } });
  it('zOf matches the standard normal quantiles', () => {
    assert.ok(Math.abs(zOf(50)) < 1e-9);
    assert.ok(Math.abs(zOf(90) - 1.2816) < 1e-3);
    assert.ok(Math.abs(zOf(99) - 2.3263) < 1e-3);
    assert.ok(Math.abs(zOf(99.9) - 3.0902) < 1e-3);
    assert.equal(zOf(100), zOf(99.9));
  });
  it('default settings reproduce the live min/max', () => {
    const w = whatIfRow(base(), DEFAULT_SETTINGS)!;
    assert.equal(w.min, 25);
    assert.equal(w.max, 45);
    assert.equal(w.dMin, 0);
    assert.equal(w.dMax, 0);
  });
  it('a higher service level raises safety stock and min', () => {
    const s = cloneSettings();
    s.sl.B = 99.9;
    const w = whatIfRow(base(), s)!;
    assert.ok(w.ss > 5);
    assert.equal(w.min, Math.ceil(20 + (5 * zOf(99.9)) / zOf(99)));
    assert.ok((w.dMin ?? 0) > 0);
  });
  it('weeks mode uses weeks of plan demand', () => {
    const s = cloneSettings();
    s.ssMode = 'weeks';
    s.sw.B = 2;
    const w = whatIfRow(base(), s)!;
    assert.equal(w.ss, 20);
    assert.equal(w.min, 40);
    assert.equal(w.max, 60);
  });
  it('the cap limits safety stock', () => {
    const s = cloneSettings();
    s.ssMode = 'units';
    s.ssPct = 300;
    s.cap.B = 1;
    const w = whatIfRow(base(), s)!;
    assert.equal(w.ss, 10);
    assert.ok(w.notes.includes('safety stock capped'));
  });
  it('a longer order cycle scales the lot and rounds to the shared pack', () => {
    const s = cloneSettings();
    s.cyc.ot = 3;
    const r = base();
    r.details.pack_set = 7;
    const w = whatIfRow(r, s)!;
    assert.equal(w.lot, 35); // 20 * 3/2 = 30 -> 35 in packs of 7
    assert.equal(w.max, 25 + 35);
  });
  it('spokes use the hub transfer days', () => {
    const r = mm('YARD-B', 'ITEM-002', 7, 17, { abc_class: 'C', lead_time_days: 2, details: { dwF: 10, ss: 4, lot: 10, role: 'spoke' } });
    assert.equal(whatIfRow(r, DEFAULT_SETTINGS)!.min, 7);
    const s = cloneSettings();
    s.hub.lt = 7;
    const w = whatIfRow(r, s)!;
    assert.equal(w.leadDays, 7);
    assert.equal(w.min, 14); // 10 + 4
  });
  it('not stocked gives 0/0; no plan gives null', () => {
    const r = mm('YARD-A', 'ITEM-003', 0, 0, { stocked: false, details: { dwF: 3, ss: 1, lot: 6 } });
    const s = cloneSettings();
    s.sl.A = 99.9;
    const w = whatIfRow(r, s)!;
    assert.equal(w.min, 0);
    assert.equal(w.max, 0);
    assert.equal(whatIfRow(mm('YARD-A', 'ITEM-004', 1, 2), DEFAULT_SETTINGS), null);
  });
  it('minHits applies only when orders per year are published', () => {
    const s = cloneSettings();
    s.minHits = 10;
    const withHits = mm('YARD-A', 'ITEM-005', 25, 45, { abc_class: 'B', details: { dwF: 10, ss: 5, lot: 20, h: 8 } });
    assert.equal(whatIfRow(withHits, s)!.min, 0);
    assert.equal(whatIfRow(base(), s)!.min, 25);
  });
});

describe('sparkline', () => {
  it('finds a numeric series or returns null', () => {
    assert.deepEqual(demandSeries({ monthly: [1, 2, 3] }), [1, 2, 3]);
    assert.equal(demandSeries({ dwF: 3 }), null);
    assert.equal(demandSeries({ m: [1, 'x'] }), null);
    assert.equal(demandSeries(null), null);
  });
  it('draws a path inside the box', () => {
    const p = sparkPath([0, 10, 5], 72, 20);
    assert.match(p, /^M1\.5,18\.5 L36\.0,1\.5 L70\.5,10\.0$/);
    assert.equal(sparkPath([4, 4], 72, 20), 'M1.5,10.0 L70.5,10.0');
  });
});

describe('env', () => {
  it('names missing variables only', () => {
    assert.deepEqual(configStatus({}).missing, ['NEXT_PUBLIC_SUPABASE_URL', 'NEXT_PUBLIC_SUPABASE_ANON_KEY', 'SUPABASE_SERVICE_ROLE_KEY']);
    assert.equal(configStatus({ NEXT_PUBLIC_SUPABASE_URL: 'https://x.example.test', NEXT_PUBLIC_SUPABASE_ANON_KEY: 'a', SUPABASE_SERVICE_ROLE_KEY: 's' }).ok, true);
    assert.equal(publicConfig({ NEXT_PUBLIC_SUPABASE_URL: ' ', NEXT_PUBLIC_SUPABASE_ANON_KEY: 'a' }), null);
  });
  it('email allowlist', () => {
    assert.equal(emailAllowed('a@example.test', {}), true);
    const env = { PLANNER_ALLOWED_EMAIL_DOMAINS: '@example.test', PLANNER_ALLOWED_EMAILS: 'guest@other.test' };
    assert.equal(emailAllowed('A@Example.test', env), true);
    assert.equal(emailAllowed('guest@other.test', env), true);
    assert.equal(emailAllowed('x@other.test', env), false);
    assert.equal(emailAllowed('x@evil-example.test', env), false);
    assert.equal(emailAllowed(null, env), false);
  });
});
