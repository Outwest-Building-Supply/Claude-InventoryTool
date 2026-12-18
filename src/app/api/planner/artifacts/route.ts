import { handleArtifacts } from '@/lib/api/handlers.ts';
import { realDeps } from '@/lib/server/auth.ts';

// Signed-in users only (401 otherwise); reads with the server-only service role.
export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';

export async function GET(request: Request): Promise<Response> {
  return handleArtifacts(request, realDeps());
}
