import { handleRulesRevert } from '@/lib/api/rulesHandlers.ts';
import { realRulesDeps } from '@/lib/server/auth.ts';

// Revert one rules_audit_log entry (PR #36). PLANNER_RULE_EDITORS only.
// Appends a new 'revert' audit entry; never changes or deletes audit rows.
export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';

export async function POST(request: Request): Promise<Response> {
  return handleRulesRevert(request, realRulesDeps());
}
