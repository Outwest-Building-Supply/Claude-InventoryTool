import { handleRulesCreate, handleRulesGet, handleRulesUpdate } from '@/lib/api/rulesHandlers.ts';
import { realRulesDeps } from '@/lib/server/auth.ts';
import { processRulesFromFile } from '@/lib/server/processRulesFile.ts';

// Rules tab (PR #36). Signed-in, allowlisted users may read; only
// PLANNER_RULE_EDITORS may create or edit. Server-only service role.
export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';

export async function GET(request: Request): Promise<Response> {
  return handleRulesGet(request, realRulesDeps(processRulesFromFile));
}

export async function POST(request: Request): Promise<Response> {
  return handleRulesCreate(request, realRulesDeps(processRulesFromFile));
}

export async function PATCH(request: Request): Promise<Response> {
  return handleRulesUpdate(request, realRulesDeps(processRulesFromFile));
}
