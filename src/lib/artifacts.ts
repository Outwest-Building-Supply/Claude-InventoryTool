// Download validation for planner_sheet_artifacts. A download is allowed only
// for a file name that is a plain name (no path parts) and that is a row of
// planner_sheet_artifacts for that run, in the planner-sheets bucket, at the
// path the publisher writes (<run_date>/<run_id>/<file_name>).

import type { SheetArtifact } from './types.ts';

export const ARTIFACT_BUCKET = 'planner-sheets';
export const SIGNED_URL_SECONDS = 60;

const SAFE_NAME = /^[A-Za-z0-9][A-Za-z0-9._ ()-]{0,199}$/;

export function isSafeFileName(name: unknown): name is string {
  if (typeof name !== 'string') return false;
  if (!SAFE_NAME.test(name)) return false;
  if (name.includes('..')) return false;
  return true;
}

export function parseRunId(v: unknown): number | null {
  if (typeof v !== 'string' || !/^[1-9]\d{0,15}$/.test(v)) return null;
  const n = Number(v);
  return Number.isSafeInteger(n) ? n : null;
}

export type ArtifactCheck =
  | { ok: true; artifact: SheetArtifact }
  | { ok: false; status: 400 | 404; error: string };

/** Picks the artifact for (runId, fileName) from the rows read for that run
 * and checks its bucket and storage path. */
export function resolveArtifact(rows: SheetArtifact[], runId: number, fileName: unknown): ArtifactCheck {
  if (!isSafeFileName(fileName)) return { ok: false, status: 400, error: 'invalid file name' };
  const hit = rows.find((r) => r.run_id === runId && r.file_name === fileName);
  if (!hit) return { ok: false, status: 404, error: 'file not found for this run' };
  if (hit.storage_bucket !== ARTIFACT_BUCKET) return { ok: false, status: 404, error: 'file not found for this run' };
  const parts = hit.storage_path.split('/');
  const pathOk =
    parts.length === 3 &&
    /^\d{4}-\d{2}-\d{2}$/.test(parts[0]) &&
    parts[1] === String(runId) &&
    parts[2] === fileName;
  if (!pathOk) return { ok: false, status: 404, error: 'file not found for this run' };
  return { ok: true, artifact: hit };
}
