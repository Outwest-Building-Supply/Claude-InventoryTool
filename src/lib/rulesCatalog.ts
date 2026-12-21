// Rules UI catalog (PR #36, Rules UI plan Phase 2): the 16 public.rules_*
// tables and the read-only process rules, in five plain-English groups.
//
// Column lists are the rules/<table>.csv headers (column names only, in
// header order); web-tests/rules.test.ts checks them against the CSV headers.
// Required columns are the NOT NULL columns in the migrations. Enum values
// are the vocabulary the nightly engine understands (no Outwest data).
// Shared by the server (validation) and the browser (forms and tables).

export type ColumnType = 'text' | 'number' | 'date' | 'status' | 'enum';

export interface ColumnDef {
  name: string;
  label: string;
  type: ColumnType;
  required: boolean;
  /** Editable in the form. Provenance and rule_id are read-only there. */
  editable: boolean;
  /** Numbers that must be zero or more. */
  nonNegative?: boolean;
  options?: readonly string[];
  help?: string;
  /** Shown as a column in the rules table (others are in the editor only). */
  list?: boolean;
}

export interface TableDef {
  key: string; // e.g. 'rules_minmax_overrides'
  csv: string; // e.g. 'minmax_overrides' (rules/<csv>.csv)
  title: string;
  description: string;
  columns: ColumnDef[];
  /** Column used by the yard filter (single yard or a list of yards). */
  yardColumn?: string;
  /** False: shown read-only even for editors. */
  editable: boolean;
  readOnlyNote?: string;
  /** At most one active row per combination of these columns (exact
   * match, as tests/test_max_answers.py checks for the CSVs). */
  uniqueActive?: string[];
}

export interface GroupDef {
  key: string;
  title: string;
  description: string;
  tables: string[]; // TableDef keys, or PROCESS_RULES
}

export const PROCESS_RULES = 'process_rules';
export const PROCESS_RULES_BANNER = 'Read-only: changing formula logic requires a code PR';
export const STATUSES = ['active', 'pending', 'open_question', 'retired'] as const;
export type RuleStatus = (typeof STATUSES)[number];
export const CONFLICT_ID_RE = /^Q[0-9]+$/;
export const PROVENANCE = ['source_file', 'source_ref', 'said_by', 'source_date'] as const;
export const NIGHTLY_RUN_NOTE = 'Changes take effect on the next nightly run (3:11 AM ET).';

const MATCH_HELP =
  'How the item column is matched: code = one exact item code; code_regex / desc_regex = a pattern on the code or description; category and the others match a group.';

type Spec = [name: string, label: string, type?: ColumnType, extra?: Partial<ColumnDef>];

function col([name, label, type = 'text', extra = {}]: Spec): ColumnDef {
  return { name, label, type, required: false, editable: true, list: true, ...extra };
}

/** rule_id, the table's own columns, provenance, status, conflict_id, notes,
 * any columns that follow notes in the CSV, decision_ref, pending_on. */
function columns(own: Spec[], afterNotes: Spec[] = []): ColumnDef[] {
  return [
    col(['rule_id', 'Rule ID', 'text', { required: true, editable: false, help: 'Leave blank on a new rule to get one made for you.' }]),
    ...own.map(col),
    col(['source_file', 'Source file', 'text', { required: true, editable: false, list: false }]),
    col(['source_ref', 'Source reference', 'text', { required: true, editable: false, list: false }]),
    col(['said_by', 'Said by', 'text', { required: true, editable: false, list: false }]),
    col(['source_date', 'Source date', 'date', { required: true, editable: false, list: false }]),
    col(['status', 'Status', 'status', {
      required: true,
      help: 'active = used tonight. pending / open_question = not used yet and needs a question number (Q12). retired = kept for history, never used (needs a decision reference).',
    }]),
    col(['conflict_id', 'Question number', 'text', {
      help: 'Required for pending and open_question (format Q followed by digits, e.g. Q12). Leave blank for active and retired.',
    }]),
    col(['notes', 'Notes', 'text', { list: false }]),
    ...afterNotes.map(col),
    col(['decision_ref', 'Decision reference', 'text', { list: false, help: 'Who decided and when, e.g. "Name 2026-12-21". Required when retiring a rule.' }]),
    col(['pending_on', 'Waiting on', 'text', { list: false, help: 'What this rule still waits for, if anything.' }]),
  ];
}

const req = { required: true };
const num = { nonNegative: true };

const TABLE_LIST: TableDef[] = [
  {
    key: 'rules_minmax_overrides', csv: 'minmax_overrides', editable: true, yardColumn: 'yard', uniqueActive: ['yard', 'item'],
    title: 'Min / max overrides',
    description: 'Sets a fixed min and max for an item at a yard; the nightly engine uses these instead of its own calculated min and max.',
    columns: columns([
      ['yard', 'Yard', 'text', req], ['item', 'Item code', 'text', req],
      ['min_qty', 'Min qty', 'number', { ...num, help: 'Zero or more, and not above Max qty.' }],
      ['max_qty', 'Max qty', 'number', num], ['reason', 'Reason'],
    ]),
  },
  {
    key: 'rules_storage_caps', csv: 'storage_caps', editable: true, yardColumn: 'yard',
    title: 'Storage caps',
    description: 'Limits how much of an item or length a yard can hold; the nightly engine never suggests ordering above the cap.',
    columns: columns([
      ['yard', 'Yard', 'text', req], ['item_or_length', 'Item or length', 'text', req],
      ['cap_qty', 'Cap qty', 'number', { ...req, ...num }], ['cap_unit', 'Cap unit', 'text', req],
    ]),
  },
  {
    key: 'rules_never_out', csv: 'never_out', editable: true, yardColumn: 'scope',
    title: 'Never run out',
    description: 'Items that must always be in stock; the nightly engine flags them for review whenever they are at risk.',
    columns: columns([
      ['item', 'Item', 'text', req], ['scope', 'Yards (scope)', 'text', { help: 'Blank or "all" means every yard.' }],
      ['service_level', 'Service level'], ['check_rule', 'Check rule'],
    ]),
  },
  {
    key: 'rules_item_skips', csv: 'item_skips', editable: true, yardColumn: 'yard',
    title: 'Skips and holds',
    description: 'Items the nightly engine leaves off the buyer sheets at a yard: not stocked, on hold, sell down or leave alone.',
    columns: columns(
      [
        ['yard', 'Yard', 'text', req], ['item', 'Item or pattern', 'text', req],
        ['match_type', 'Match type', 'enum', { ...req, options: ['code', 'desc_regex', 'category', 'brand_name', 'line_group', 'product_group', 'supplier'], help: MATCH_HELP }],
        ['skip_type', 'Skip type', 'enum', { ...req, options: ['skip', 'hold', 'not_stocked', 'leave_alone', 'no_reorder', 'sell_down', 'exclude'] }],
        ['reason', 'Reason'],
      ],
      [
        ['skip_duration', 'Duration', 'enum', { options: ['permanent', 'one_time'], help: 'permanent wins over min/max. one_time is a hold that ends on the expiry date.' }],
        ['expires_on', 'Expires on', 'date', { help: 'When a one-time hold ends (YYYY-MM-DD).' }],
      ],
    ),
  },
  {
    key: 'rules_pack_sizes', csv: 'pack_sizes', editable: true, yardColumn: 'yard',
    title: 'Pack and pallet sizes',
    description: 'Rounds suggested order quantities up to whole packs, pallets or order-by units.',
    columns: columns([
      ['item', 'Item or pattern', 'text', req],
      ['match_type', 'Match type', 'enum', { ...req, options: ['code', 'code_regex', 'desc_regex', 'category'], help: MATCH_HELP }],
      ['yard', 'Yard'], ['pack_qty', 'Pack qty', 'number', num], ['pack_unit', 'Pack unit'],
      ['pallet_qty', 'Pallet qty', 'number', num], ['packs_per_pallet', 'Packs per pallet', 'number', num],
      ['order_by', 'Order by'], ['applies_to', 'Applies to'],
    ]),
  },
  {
    key: 'rules_vendor_minimums', csv: 'vendor_minimums', editable: true, yardColumn: 'applies_to_yards',
    title: 'Vendor minimums',
    description: 'Order, truck and weight minimums (and maximums) per vendor; the nightly engine checks each purchase order against them.',
    columns: columns([
      ['vendor', 'Vendor', 'text', req], ['limit_type', 'Limit type', 'text', req],
      ['minimum', 'Minimum', 'number', num], ['unit', 'Unit'], ['what_counts', 'What counts'],
      ['what_doesnt_count', "What doesn't count"], ['applies_to_yards', 'Yards'],
    ]),
  },
  {
    key: 'rules_supplier_overrides', csv: 'supplier_overrides', editable: true, yardColumn: 'yard',
    title: 'Supplier overrides',
    description: 'Which supplier an item is ordered from at a yard, until the supplier is set in BisTrack.',
    columns: columns([
      ['yard', 'Yard', 'text', req], ['item', 'Item', 'text', req],
      ['match_type', 'Match type', 'enum', { ...req, options: ['code', 'category'], help: MATCH_HELP }],
      ['supplier', 'Supplier', 'text', req],
    ]),
  },
  {
    key: 'rules_item_weights', csv: 'item_weights', editable: true,
    title: 'Item weights',
    description: 'Weight per unit, used to check truck weight minimums.',
    columns: columns([
      ['item', 'Item', 'text', req], ['weight_lb', 'Weight (lb)', 'number', { ...req, ...num }], ['per_unit', 'Per unit', 'text', req],
    ]),
  },
  {
    key: 'rules_jm_truck_factors', csv: 'jm_truck_factors', editable: true,
    title: 'Truck-load factors',
    description: 'Share of a full truck each unit takes, used to check that mill truck orders fill a truck.',
    columns: columns([
      ['item', 'Item', 'text', req], ['pct_of_truck_per_unit', '% of truck per unit', 'number', { ...req, ...num }],
      ['units_per_truck', 'Units per truck', 'number', num], ['uom', 'Unit of measure'], ['plant_status', 'Plant status'],
    ]),
  },
  {
    key: 'rules_vendor_notes', csv: 'vendor_notes', editable: true, yardColumn: 'applies_to_yards',
    title: 'Vendor notes',
    description: 'Prepaid-freight and free-freight amounts and vendor programs shown to buyers beside the order.',
    columns: columns([
      ['vendor', 'Vendor', 'text', req], ['note_type', 'Note type', 'text', req], ['amount', 'Amount', 'number', num],
      ['unit', 'Unit'], ['applies_to_yards', 'Yards'], ['note', 'Note', 'text', req],
    ]),
  },
  {
    key: 'rules_hub_items', csv: 'hub_items', editable: true, yardColumn: 'hub_yard',
    title: 'Hub items',
    description: 'Which yard buys an item for the network and which yards refill it by transfer.',
    columns: columns([
      ['hub_yard', 'Hub yard'], ['item', 'Item or pattern', 'text', req],
      ['match_type', 'Match type', 'enum', { ...req, options: ['code', 'code_regex', 'category'], help: MATCH_HELP }],
      ['category', 'Category'], ['spoke_yards', 'Spoke yards'],
      ['hub_role', 'Hub role', 'enum', { ...req, options: ['hub_buys_for_network', 'pass_through', 'rides_hub_order', 'transfer_source', 'stocked_at_yard', 'stocked_at_one_yard', 'not_hub', 'direct_ship_not_hub'] }],
      ['buyer', 'Buyer'],
    ]),
  },
  {
    key: 'rules_history_merges', csv: 'history_merges', editable: true, yardColumn: 'yard',
    title: 'History merges',
    description: 'Old item codes whose sales history counts toward a new code when the engine works out demand.',
    columns: columns([
      ['yard', 'Yard', 'text', req], ['item', 'New item code', 'text', req], ['history_from_item', 'Old item code', 'text', req],
    ]),
  },
  {
    key: 'rules_yards', csv: 'yards', editable: true, yardColumn: 'yard',
    title: 'Yards',
    description: 'Yard names, BisTrack yard codes and branch IDs the engine uses to match data to yards.',
    columns: columns([
      ['yard', 'Yard', 'text', req], ['short_name', 'Short name', 'text', req], ['yard_code', 'Yard code', 'text', req], ['branch_id', 'Branch ID', 'text', req],
    ]),
  },
  {
    key: 'rules_people', csv: 'people', editable: true,
    title: 'People',
    description: 'People named in the routing rules and their email addresses.',
    columns: columns([['person', 'Person', 'text', req], ['full_name', 'Full name'], ['email', 'Email'], ['role', 'Role']]),
  },
  {
    key: 'rules_email_routing', csv: 'email_routing', editable: true, yardColumn: 'yard',
    title: 'Email routing',
    description: 'Who gets each buyer sheet and message (To and Cc), by message type, yard, category or vendor.',
    columns: columns([
      ['message_type', 'Message type', 'text', req], ['yard', 'Yard'], ['category_or_vendor', 'Category or vendor'],
      ['to_people', 'To'], ['cc_people', 'Cc'], ['condition', 'Condition'],
    ]),
  },
  {
    key: 'rules_notes_archive', csv: 'notes_archive', editable: false, yardColumn: 'yard',
    title: 'Old notes archive',
    description: 'Old per-item buyer notes, retired and kept for history; the engine never shows them as current.',
    readOnlyNote: 'Archive: kept for history and read-only here.',
    columns: columns([
      ['yard', 'Yard', 'text', req], ['item', 'Item', 'text', req], ['note_key', 'Note key', 'text', req],
      ['note_location', 'Note location', 'text', req], ['note_date', 'Note date', 'date'],
      ['same_item_rule_ids', 'Same-item rules'], ['archived_on', 'Archived on', 'date', req],
    ]),
  },
];

export const RULES_TABLES: readonly TableDef[] = TABLE_LIST;
export const TABLE_KEYS: readonly string[] = TABLE_LIST.map((t) => t.key);
const BY_KEY = new Map(TABLE_LIST.map((t) => [t.key, t]));

export function tableDef(key: string | null | undefined): TableDef | null {
  return (key && BY_KEY.get(key)) || null;
}

export const GROUPS: readonly GroupDef[] = [
  {
    key: 'stocking', title: 'Stocking & Targets',
    description: 'How much of each item each yard keeps, and what is skipped.',
    tables: ['rules_minmax_overrides', 'rules_storage_caps', 'rules_never_out', 'rules_item_skips'],
  },
  {
    key: 'purchasing', title: 'Purchasing & Ordering',
    description: 'How suggested quantities become purchase orders.',
    tables: ['rules_pack_sizes', 'rules_vendor_minimums', 'rules_supplier_overrides', 'rules_item_weights', 'rules_jm_truck_factors', 'rules_vendor_notes'],
  },
  {
    key: 'hubs', title: 'Hubs & History',
    description: 'Hub buying and transfers, and sales history carried from old codes.',
    tables: ['rules_hub_items', 'rules_history_merges'],
  },
  {
    key: 'routing', title: 'Yards, People & Routing',
    description: 'Yards, people and who receives which sheet.',
    tables: ['rules_yards', 'rules_people', 'rules_email_routing', 'rules_notes_archive'],
  },
  {
    key: 'process', title: 'System Formulas & Process Rules (Read-Only)',
    description: 'Formulas and checks built into the planner code. Changing them needs a code pull request.',
    tables: [PROCESS_RULES],
  },
];

/** Columns of rules/rule_inventory.csv shown for process rules. */
export const PROCESS_COLUMNS: readonly { name: string; label: string }[] = [
  { name: 'rule_id', label: 'Rule ID' },
  { name: 'summary', label: 'Summary' },
  { name: 'destination', label: 'Where it lives' },
  { name: 'status', label: 'Status' },
  { name: 'source_ref', label: 'Source reference' },
  { name: 'source_date', label: 'Source date' },
];
export const DEFAULT_PROCESS_DESTINATIONS = ['process', 'check:session7'] as const;

export type Row = Record<string, unknown>;

export interface AuditEntry {
  id: number;
  table_name: string;
  rule_id: string;
  action: 'insert' | 'update' | 'delete' | 'revert';
  changed_by_email: string;
  reason: string | null;
  before_row: Row | null;
  after_row: Row | null;
  created_at: string;
}

/** Text form used to compare and show values (null / undefined -> ''). */
export function cellText(v: unknown): string {
  if (v === null || v === undefined) return '';
  return typeof v === 'string' ? v : String(v);
}

export interface FieldChange {
  column: string;
  before: string;
  after: string;
}

/** Column-by-column changes between two rows (catalog columns when the table
 * is known; loaded_at is never a change). */
export function rowChanges(table: string, before: Row | null, after: Row | null): FieldChange[] {
  const def = tableDef(table);
  const names = def
    ? def.columns.map((c) => c.name)
    : [...new Set([...Object.keys(before ?? {}), ...Object.keys(after ?? {})])].filter((n) => n !== 'loaded_at');
  const out: FieldChange[] = [];
  for (const n of names) {
    const b = cellText(before?.[n]);
    const a = cellText(after?.[n]);
    if (b !== a) out.push({ column: n, before: b, after: a });
  }
  return out;
}

/** Yard tokens in a yard-like cell ("A, B; C" -> ["A","B","C"]). */
export function yardTokens(v: unknown): string[] {
  return cellText(v)
    .split(/[,;/|]/)
    .map((s) => s.trim())
    .filter(Boolean);
}
