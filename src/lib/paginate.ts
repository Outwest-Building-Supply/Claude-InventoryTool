// PostgREST returns at most db-max-rows (1000 on Supabase) per request, so
// every table read goes through fetchAllPages: ranges of pageSize until a
// short page. A page that errors stops the read (never a partial result).

export interface PageResult<T> {
  data: T[] | null;
  error: { message: string } | null;
}

export type PageFetcher<T> = (from: number, to: number) => PromiseLike<PageResult<T>>;

export class PaginationError extends Error {}

export const PAGE_SIZE = 1000;
export const MAX_ROWS = 200_000;

export async function fetchAllPages<T>(
  fetchPage: PageFetcher<T>,
  pageSize: number = PAGE_SIZE,
  maxRows: number = MAX_ROWS,
): Promise<T[]> {
  if (!Number.isInteger(pageSize) || pageSize < 1) throw new PaginationError('pageSize must be a positive integer');
  const out: T[] = [];
  for (let from = 0; ; from += pageSize) {
    if (from >= maxRows) throw new PaginationError(`more than ${maxRows} rows; refusing a partial read`);
    const { data, error } = await fetchPage(from, from + pageSize - 1);
    if (error) throw new PaginationError(`page starting at row ${from} failed: ${error.message}`);
    const rows = data ?? [];
    if (rows.length > pageSize) throw new PaginationError(`page starting at row ${from} returned more rows than asked`);
    out.push(...rows);
    if (rows.length < pageSize) return out;
  }
}
