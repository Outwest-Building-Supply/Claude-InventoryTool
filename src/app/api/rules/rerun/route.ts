import { handleRerunGet, handleRerunPost } from '@/lib/api/rerunHandlers.ts';
import { realRerunDeps } from '@/lib/server/auth.ts';

// "Re-run Planner Now" (PR #37). GET: status of the latest non-pull-request
// run of bistrack-nightly-load.yml (any allowed user). POST: dispatch the
// publish-only job (PLANNER_RULE_EDITORS only). Server-only GitHub token.
export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';

export async function GET(request: Request): Promise<Response> {
  return handleRerunGet(request, realRerunDeps());
}

export async function POST(request: Request): Promise<Response> {
  return handleRerunPost(request, realRerunDeps());
}
