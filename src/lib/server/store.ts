// The real PlannerStore: supabase-js with the service role key, server side
// only (route handlers). Reads only (select and Storage signed URLs). Every
// table read is paged in chunks of 1000 (fetchAllPages).

import { createClient, type SupabaseClient } from '@supabase/supabase-js';
import type { OrderFilters, PlannerStore } from '../api/handlers.ts';
import { fetchAllPages } from '../paginate.ts';
import type { MinmaxRow, OrderLine, PlannerRun, SheetArtifact } from '../types.ts';

const RUN_COLUMNS =
  'id,night_id,run_date,started_at,finished_at,status,engine_mode,github_run_id,minmax_rows,po_lines,transfer_lines,check_lines,hold_lines,sheet_count,note';
const MINMAX_COLUMNS =
  'run_id,yard,item_code,min_qty,max_qty,stocked,is_synthetic_hub,category,hub_group,abc_class,unit_cost,sold_12m,lead_time_days,details';
const ORDER_COLUMNS =
  'run_id,line_num,yard,section,buyer_sheet,supplier_code,item_code,on_hand,allocated,on_order,transfers_in,transfers_out,suggested_qty,unit_cost,ext_cost,applied_rules,flags,explanation';
const ARTIFACT_COLUMNS = 'run_id,file_name,artifact_type,buyer_sheet,storage_bucket,storage_path,byte_size,sha256,created_at';

export function serviceClient(): SupabaseClient {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL ?? '';
  const key = process.env.SUPABASE_SERVICE_ROLE_KEY ?? '';
  return createClient(url, key, {
    auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
  });
}

function fail(what: string, error: { message: string } | null): never {
  // Message is the PostgREST error text only (no row data).
  throw new Error(`${what}: ${error?.message ?? 'unknown error'}`);
}

export function supabaseStore(client: SupabaseClient = serviceClient()): PlannerStore {
  return {
    async latestGoodRun() {
      const { data, error } = await client.from('latest_good_planner_run').select(RUN_COLUMNS).limit(1);
      if (error) fail('latest_good_planner_run', error);
      return ((data ?? [])[0] as PlannerRun | undefined) ?? null;
    },
    async latestRun() {
      const { data, error } = await client.from('latest_planner_run').select(RUN_COLUMNS).limit(1);
      if (error) fail('latest_planner_run', error);
      return ((data ?? [])[0] as PlannerRun | undefined) ?? null;
    },
    async recentPassedRuns(limit) {
      const { data, error } = await client
        .from('planner_run')
        .select(RUN_COLUMNS)
        .eq('status', 'passed')
        .order('started_at', { ascending: false })
        .order('id', { ascending: false })
        .limit(limit);
      if (error) fail('planner_run', error);
      return (data ?? []) as PlannerRun[];
    },
    async getRun(runId) {
      const { data, error } = await client.from('planner_run').select(RUN_COLUMNS).eq('id', runId).limit(1);
      if (error) fail('planner_run', error);
      return ((data ?? [])[0] as PlannerRun | undefined) ?? null;
    },
    async minmaxRows(runId) {
      return fetchAllPages<MinmaxRow>((from, to) =>
        client
          .from('planner_minmax_rows')
          .select(MINMAX_COLUMNS)
          .eq('run_id', runId)
          .order('yard', { ascending: true })
          .order('item_code', { ascending: true })
          .range(from, to)
          .then(({ data, error }) => ({ data: data as MinmaxRow[] | null, error })),
      );
    },
    async orderLines(runId, filters: OrderFilters) {
      return fetchAllPages<OrderLine>((from, to) => {
        let q = client.from('planner_order_lines').select(ORDER_COLUMNS).eq('run_id', runId);
        if (filters.yard) q = q.eq('yard', filters.yard);
        if (filters.buyer_sheet) q = q.eq('buyer_sheet', filters.buyer_sheet);
        if (filters.section) q = q.eq('section', filters.section);
        return q
          .order('line_num', { ascending: true })
          .range(from, to)
          .then(({ data, error }) => ({ data: data as OrderLine[] | null, error }));
      });
    },
    async artifacts(runId) {
      return fetchAllPages<SheetArtifact>((from, to) =>
        client
          .from('planner_sheet_artifacts')
          .select(ARTIFACT_COLUMNS)
          .eq('run_id', runId)
          .order('file_name', { ascending: true })
          .range(from, to)
          .then(({ data, error }) => ({ data: data as SheetArtifact[] | null, error })),
      );
    },
    async signedUrl(bucket, path, seconds, downloadName) {
      const { data, error } = await client.storage.from(bucket).createSignedUrl(path, seconds, { download: downloadName });
      if (error || !data?.signedUrl) fail('signed url', error ?? { message: 'no url' });
      return data.signedUrl;
    },
  };
}
