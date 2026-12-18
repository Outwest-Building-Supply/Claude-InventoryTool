// PR #34: the published monthly series (details.m) and the What-If help pop-up
// helpers. Made-up data only.
import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { demandSeries, seriesLabel, sparkPath } from '../src/lib/sparkline.ts';
import {
  browserSessionStore,
  helpShown,
  markHelpShown,
  shouldConfirmTurnOn,
  WHATIF_HELP,
  WHATIF_HELP_SESSION_KEY,
  WHATIF_HELP_TITLE,
  type SessionStore,
} from '../src/lib/whatifHelp.ts';

function memStore(): SessionStore & { data: Map<string, string> } {
  const data = new Map<string, string>();
  return { data, getItem: (k) => data.get(k) ?? null, setItem: (k, v) => void data.set(k, v) };
}

const throwing: SessionStore = {
  getItem() {
    throw new Error('blocked');
  },
  setItem() {
    throw new Error('blocked');
  },
};

describe('demandSeries with the published details.m', () => {
  it('reads details.m exactly as publish writes it (ints and 2-decimal floats)', () => {
    // As planner/publish.py demand_series() serialises it: whole numbers are ints.
    const details = JSON.parse('{"role":"hub","dwF":1.5,"m":[0,1.25,10,3.46,7]}') as Record<string, unknown>;
    assert.deepEqual(demandSeries(details), [0, 1.25, 10, 3.46, 7]);
    assert.ok(sparkPath(demandSeries(details)!, 72, 20).startsWith('M'));
  });

  it('returns null when the key is omitted, empty or invalid', () => {
    assert.equal(demandSeries({ role: 'spoke', dwF: 2 }), null);
    assert.equal(demandSeries({ m: [] }), null);
    assert.equal(demandSeries({ m: [4] }), null);
    assert.equal(demandSeries({ m: ['a', 'b'] }), null);
    assert.equal(demandSeries({ m: [1, null] }), null);
    assert.equal(demandSeries({ m: 'not a list' }), null);
    assert.equal(demandSeries(null), null);
  });

  it('labels the series for the tooltip and screen readers', () => {
    assert.equal(seriesLabel([0, 1.25, 10, 3.46]), 'Monthly demand, last 4 months, low 0 to high 10');
    assert.equal(seriesLabel([0.5, 2.25]), 'Monthly demand, last 2 months, low 0.5 to high 2.25');
  });
});

describe('what-if help helpers', () => {
  it('prompts only when turning on and not yet shown this session', () => {
    assert.equal(shouldConfirmTurnOn(true, false), true);
    assert.equal(shouldConfirmTurnOn(true, true), false);
    assert.equal(shouldConfirmTurnOn(false, false), false);
    assert.equal(shouldConfirmTurnOn(false, true), false);
  });

  it('remembers it was shown in the session store under a fixed key', () => {
    const s = memStore();
    assert.equal(helpShown(s), false);
    markHelpShown(s);
    assert.equal(s.data.get(WHATIF_HELP_SESSION_KEY), '1');
    assert.equal(helpShown(s), true);
    assert.equal(WHATIF_HELP_SESSION_KEY, 'planner.whatifHelpShown');
  });

  it('survives a missing or blocked store (server render, private mode)', () => {
    assert.equal(browserSessionStore(), null); // no window under node
    assert.equal(helpShown(null), false);
    assert.doesNotThrow(() => markHelpShown(null));
    assert.equal(helpShown(throwing), false);
    assert.doesNotThrow(() => markHelpShown(throwing));
  });

  it('covers turning on, what is not touched, getting back, and the glossary', () => {
    assert.equal(WHATIF_HELP_TITLE, 'How What-If works');
    assert.deepEqual(
      WHATIF_HELP.map((s) => s.id),
      ['on', 'untouched', 'official', 'glossary'],
    );
    const text = (id: string) => {
      const s = WHATIF_HELP.find((x) => x.id === id)!;
      return [s.title, ...(s.paragraphs ?? []), ...(s.items ?? []).map((i) => `${i.term ?? ''} ${i.text}`)].join(' ');
    };
    const on = text('on');
    for (const w of ['Min', 'Max', 'safety stock', 'browser', 'estimates', 'not published']) assert.ok(on.includes(w), w);
    const untouched = text('untouched');
    for (const w of ['read-only', 'saved', 'BisTrack', 'database', 'Tonight', 'Buyer sheets', '.xlsx', 'Copy view as CSV']) {
      assert.ok(untouched.includes(w), w);
    }
    const official = text('official');
    assert.ok(official.includes('Off'));
    assert.ok(official.includes('Reset to nightly settings'));
    const terms = WHATIF_HELP.find((x) => x.id === 'glossary')!.items!.map((i) => i.term);
    for (const t of [
      'Service level A / B / C',
      'Safety stock method',
      'Safety stock weeks / adjust %',
      'Safety stock cap, weeks',
      'Order cycle weeks (drywall / steel / other)',
      'Hub transfers and Hub on',
      'Stock it if sold on at least (orders / yr)',
    ]) {
      assert.ok(terms.includes(t), t);
    }
  });

  it('uses no em dashes in the help text', () => {
    assert.ok(!JSON.stringify(WHATIF_HELP).includes('\u2014'));
  });
});
