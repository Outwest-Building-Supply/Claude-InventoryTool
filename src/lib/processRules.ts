// Read-only process rules for the Rules tab (PR #36): rules/rule_inventory.csv
// rows whose destination is a formula or check in the planner code. The file
// is read on the server at run time (next.config.ts outputFileTracingIncludes
// bundles it with the /api/rules function); a missing file is reported calmly.

import { DEFAULT_PROCESS_DESTINATIONS } from './rulesCatalog.ts';

export type InventoryRow = Record<string, string>;

/** RFC 4180 CSV (quoted fields, doubled quotes, CRLF or LF) to header-keyed rows. */
export function parseCsv(text: string): InventoryRow[] {
  const records: string[][] = [];
  let field = '';
  let rec: string[] = [];
  let quoted = false;
  const s = text.charCodeAt(0) === 0xfeff ? text.slice(1) : text;
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    if (quoted) {
      if (ch === '"') {
        if (s[i + 1] === '"') {
          field += '"';
          i++;
        } else quoted = false;
      } else field += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ',') {
      rec.push(field);
      field = '';
    } else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && s[i + 1] === '\n') i++;
      rec.push(field);
      records.push(rec);
      rec = [];
      field = '';
    } else field += ch;
  }
  if (field !== '' || rec.length) {
    rec.push(field);
    records.push(rec);
  }
  const nonEmpty = records.filter((r) => !(r.length === 1 && r[0] === ''));
  if (!nonEmpty.length) return [];
  const [header, ...body] = nonEmpty;
  return body.map((r) => Object.fromEntries(header.map((h, j) => [h, r[j] ?? ''])));
}

export interface ProcessRulesResult {
  available: boolean;
  rows: InventoryRow[];
  destinations: { destination: string; count: number }[];
  destination: string;
}

/** 'default' (process + check:session7), 'all', or one destination. Rows that
 * live in a rules table (destination table:...) are listed too when asked for
 * by name or with 'all'. */
export function filterProcessRules(all: InventoryRow[], destination: string | null): ProcessRulesResult {
  const counts = new Map<string, number>();
  for (const r of all) counts.set(r.destination ?? '', (counts.get(r.destination ?? '') ?? 0) + 1);
  const destinations = [...counts.entries()]
    .map(([d, count]) => ({ destination: d, count }))
    .sort((a, b) => a.destination.localeCompare(b.destination));
  const want = destination && destination.trim() ? destination.trim() : 'default';
  const rows =
    want === 'all'
      ? all
      : want === 'default'
        ? all.filter((r) => (DEFAULT_PROCESS_DESTINATIONS as readonly string[]).includes(r.destination))
        : all.filter((r) => r.destination === want);
  return { available: true, rows, destinations, destination: want };
}

/** Read and filter; returns available=false when the file cannot be read. */
export async function loadProcessRules(read: () => Promise<string>, destination: string | null): Promise<ProcessRulesResult> {
  let text: string;
  try {
    text = await read();
  } catch {
    return { available: false, rows: [], destinations: [], destination: destination || 'default' };
  }
  return filterProcessRules(parseCsv(text), destination);
}
