// Shapes of the PR #32 publish tables
// (supabase/migrations/20261218000000_planner_publish.sql). Column names match
// the migration exactly. numeric columns arrive from PostgREST as numbers.

export type RunStatus = 'running' | 'passed' | 'failed';
export type EngineMode = 'standalone_config' | 'standalone_rules';
export type Section = 'ready_po' | 'ready_transfer' | 'check' | 'hold';
export type ArtifactType = 'buyer_xlsx' | 'summary_html' | 'planner_data_json';

export const SECTIONS: readonly Section[] = ['ready_po', 'ready_transfer', 'check', 'hold'];

export const SECTION_LABELS: Record<Section, string> = {
  ready_po: 'Ready to order (PO)',
  ready_transfer: 'Ready transfer',
  check: 'Check',
  hold: 'Hold',
};

export interface PlannerRun {
  id: number;
  night_id: number;
  run_date: string;
  started_at: string;
  finished_at: string | null;
  status: RunStatus;
  engine_mode: EngineMode;
  github_run_id: string | null;
  minmax_rows: number;
  po_lines: number;
  transfer_lines: number;
  check_lines: number;
  hold_lines: number;
  sheet_count: number;
  note: string | null;
}

/** /api/planner/run `latest_failed`: the newest planner run when it failed
 * and is newer than the last passed run (src/lib/runNotice.ts). Metadata
 * only; the dashboard data stays on the last passed run. */
export type FailedRunNotice = Pick<PlannerRun, 'id' | 'run_date' | 'started_at' | 'finished_at' | 'status' | 'note'>;

/** /api/planner/run response body. */
export interface RunPayload {
  latest: PlannerRun | null;
  recent: PlannerRun[];
  latest_failed: FailedRunNotice | null;
  user: { email: string | null };
}

/** planner_minmax_rows.details (planner/publish.py build_minmax_rows): role,
 * hub, g, lg, dwF, ss, lot, pack_set, pack_unit, duplicate_page_rows. Blank
 * keys are left out. Other keys may be added later; readers must not assume. */
export interface MinmaxDetails {
  role?: 'hub' | 'spoke' | string;
  hub?: string;
  g?: string;
  lg?: string;
  dwF?: number;
  ss?: number;
  lot?: number;
  pack_set?: number;
  pack_unit?: string;
  duplicate_page_rows?: number;
  [key: string]: unknown;
}

export interface MinmaxRow {
  run_id: number;
  yard: string;
  item_code: string;
  min_qty: number | null;
  max_qty: number | null;
  stocked: boolean | null;
  is_synthetic_hub: boolean;
  category: string | null;
  hub_group: string | null;
  abc_class: string | null;
  unit_cost: number | null;
  sold_12m: number | null;
  lead_time_days: number | null;
  details: MinmaxDetails;
}

/** planner_order_lines.explanation (planner/publish.py build_order_lines). */
export interface OrderExplanation {
  kind?: string;
  tab?: string;
  from_yard?: string;
  rides_hub?: string;
  status?: string;
  min?: number;
  max?: number;
  days_left?: number;
  pack?: number;
  hub_on_hand?: number;
  category?: string;
  line_category?: string;
  seller?: string;
  vendor_rule?: string;
  description?: string;
  check_reasons?: string[];
  hold_reasons?: string[];
  reasons?: string[];
  open?: string[];
  decisions?: string[];
  route_notes?: string[];
  position?: number;
  [key: string]: unknown;
}

export interface OrderLine {
  run_id: number;
  line_num: number;
  yard: string;
  section: Section;
  buyer_sheet: string | null;
  supplier_code: string | null;
  item_code: string;
  on_hand: number | null;
  allocated: number | null;
  on_order: number | null;
  transfers_in: number | null;
  transfers_out: number | null;
  suggested_qty: number | null;
  unit_cost: number | null;
  ext_cost: number | null;
  applied_rules: string[];
  flags: string[];
  explanation: OrderExplanation;
}

export interface SheetArtifact {
  run_id: number;
  file_name: string;
  artifact_type: ArtifactType;
  buyer_sheet: string | null;
  storage_bucket: string;
  storage_path: string;
  byte_size: number;
  sha256: string | null;
  created_at: string;
}

export interface MinmaxDiff {
  status: 'new' | 'removed' | 'changed' | 'same';
  prev_min: number | null;
  prev_max: number | null;
  prev_stocked: boolean | null;
  min_delta: number | null;
  max_delta: number | null;
  stocked_changed: boolean;
}

export type MinmaxRowWithDiff = MinmaxRow & { diff?: MinmaxDiff };
