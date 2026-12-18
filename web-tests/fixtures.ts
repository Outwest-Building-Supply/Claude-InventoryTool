// Made-up placeholder data only (no Outwest codes, names or values).
import type { MinmaxRow, OrderLine, PlannerRun, SheetArtifact } from '../src/lib/types.ts';

export function run(id: number, status: PlannerRun['status'] = 'passed'): PlannerRun {
  return {
    id, night_id: 100 + id, run_date: '2026-01-0' + ((id % 9) + 1), started_at: '2026-01-01T03:00:00Z',
    finished_at: status === 'running' ? null : '2026-01-01T03:10:00Z', status, engine_mode: 'standalone_rules',
    github_run_id: null, minmax_rows: 2, po_lines: 1, transfer_lines: 0, check_lines: 0, hold_lines: 0, sheet_count: 1, note: null,
  };
}

export function mm(yard: string, item: string, min: number | null, max: number | null, extra: Partial<MinmaxRow> = {}): MinmaxRow {
  return {
    run_id: 1, yard, item_code: item, min_qty: min, max_qty: max, stocked: true, is_synthetic_hub: false,
    category: 'CAT-1', hub_group: null, abc_class: 'A', unit_cost: 1.5, sold_12m: 100, lead_time_days: 14,
    details: {}, ...extra,
  };
}

export function line(n: number, extra: Partial<OrderLine> = {}): OrderLine {
  return {
    run_id: 1, line_num: n, yard: 'YARD-A', section: 'ready_po', buyer_sheet: 'SHEET-1', supplier_code: 'SUP-01',
    item_code: `ITEM-00${n}`, on_hand: 1, allocated: 0, on_order: 0, transfers_in: 0, transfers_out: 0,
    suggested_qty: 10, unit_cost: 2, ext_cost: 20, applied_rules: ['RULE-1'], flags: [], explanation: {}, ...extra,
  };
}

export function artifact(runId: number, file: string, extra: Partial<SheetArtifact> = {}): SheetArtifact {
  return {
    run_id: runId, file_name: file, artifact_type: 'buyer_xlsx', buyer_sheet: 'SHEET-1', storage_bucket: 'planner-sheets',
    storage_path: `2026-01-02/${runId}/${file}`, byte_size: 1234, sha256: null, created_at: '2026-01-02T03:10:00Z', ...extra,
  };
}
