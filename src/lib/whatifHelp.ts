// "How What-If works" pop-up: the words and the first-time prompt rule.
// No React and no window access at import time, so it is safe in server
// render and easy to test. The component (src/components/WhatIfPanel.tsx)
// passes in the session store it gets from browserSessionStore().

/** sessionStorage key: set once the explanation was shown in this tab. */
export const WHATIF_HELP_SESSION_KEY = 'planner.whatifHelpShown';

export interface SessionStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

/** window.sessionStorage, or null in server render or when the browser
 * blocks it (some private modes throw on access). */
export function browserSessionStore(): SessionStore | null {
  if (typeof window === 'undefined') return null;
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

export function helpShown(store: SessionStore | null): boolean {
  if (!store) return false;
  try {
    return store.getItem(WHATIF_HELP_SESSION_KEY) === '1';
  } catch {
    return false;
  }
}

export function markHelpShown(store: SessionStore | null): void {
  if (!store) return;
  try {
    store.setItem(WHATIF_HELP_SESSION_KEY, '1');
  } catch {
    // Storage full or blocked: the component's in-memory flag still holds.
  }
}

/** True when switching What-If on should first show the explanation as a
 * confirmation: only when turning it on, and only the first time this
 * session (alreadyShown covers both sessionStorage and the in-memory flag). */
export function shouldConfirmTurnOn(turningOn: boolean, alreadyShown: boolean): boolean {
  return turningOn && !alreadyShown;
}

export interface HelpSection {
  id: 'on' | 'untouched' | 'official' | 'glossary';
  title: string;
  paragraphs?: string[];
  items?: { term?: string; text: string }[];
}

export const WHATIF_HELP_TITLE = 'How What-If works';

export const WHATIF_HELP: HelpSection[] = [
  {
    id: 'on',
    title: 'What happens when you turn it on',
    paragraphs: [
      'What-If lets you try different settings and see what the Min and Max would look like, before anyone changes the real plan. It works out new estimated Min, Max and safety stock right here in your browser, using the settings you pick on the bar.',
    ],
    items: [
      { text: 'The table gets two extra columns: the what-if Min / Max, and how far each moves from tonight’s numbers.' },
      { text: 'A summary tile counts how many rows in view would change. The other tiles keep showing the nightly figures.' },
      { text: 'Click a row to see its what-if safety stock, order quantity and lead time beside the nightly ones.' },
      { text: 'Only the rows that match your current filters are recalculated. Rows with no weekly plan show “no plan”.' },
      {
        text: 'These are estimates. Safety stock is scaled from the nightly figure, because the week-to-week demand swing is not published. Orders per year are not published either, so each item keeps its nightly stocked or on-demand status. With the nightly settings the estimates match the nightly numbers exactly.',
      },
    ],
  },
  {
    id: 'untouched',
    title: 'What it does not touch',
    paragraphs: ['What-If is a sandbox on your screen only. It is completely read-only:'],
    items: [
      { text: 'Nothing is saved. Reloading the page puts everything back.' },
      { text: 'Nothing is sent to BisTrack or to the planner database.' },
      { text: 'Tonight’s automatic planner run is not changed.' },
      { text: 'The Buyer sheets and the downloadable .xlsx files are not changed.' },
      { text: '“Copy view as CSV” adds What-if min and What-if max columns while What-If is on, so you can share what you tried. The nightly Min and Max columns stay in the copy too.' },
    ],
  },
  {
    id: 'official',
    title: 'Getting back to the official numbers',
    items: [
      { text: 'Switch What-If back to Off. The table goes straight back to the nightly numbers.' },
      { text: 'Or click “Reset to nightly settings” to keep What-If on but put every setting back to what the nightly run uses.' },
    ],
  },
  {
    id: 'glossary',
    title: 'What the settings mean',
    items: [
      {
        term: 'Service level A / B / C',
        text: 'How often you want to have the item on the shelf when a customer asks, by ABC class (A = the busiest items). Higher means more safety stock.',
      },
      {
        term: 'Safety stock method',
        text: 'How the extra buffer is worked out: from the service level, as a set number of weeks of demand, or the calculated figure adjusted up or down by a percentage.',
      },
      {
        term: 'Safety stock weeks / adjust %',
        text: 'Weeks: hold this many weeks of demand as a buffer, by class. Adjust %: 100% keeps the calculated buffer, 120% adds a fifth, 80% trims a fifth.',
      },
      {
        term: 'Safety stock cap, weeks',
        text: 'The most buffer any item can carry, in weeks of demand, by class. Stops slow, lumpy items from getting a huge buffer.',
      },
      {
        term: 'Order cycle weeks (drywall / steel / other)',
        text: 'How often you reorder each kind of item. A longer cycle means bigger orders and a higher Max.',
      },
      {
        term: 'Hub transfers and Hub on',
        text: 'Some yards are refilled from a hub yard instead of the vendor. The settings are the typical and slow transfer times in days and how often the hub refills them, in weeks. Hub on uses the hub settings for those yards. The estimate here uses the typical days and the refill weeks.',
      },
      {
        term: 'Stock it if sold on at least (orders / yr)',
        text: 'The number of orders a year an item needs before it is kept in stock rather than ordered on demand. Orders per year are not published yet, so for now changing this does not change the stocked status.',
      },
    ],
  },
];
