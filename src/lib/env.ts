// Configuration status for the dashboard. Never returns or logs a secret
// value in a message: only the names of missing variables.

export const PUBLIC_ENV = ['NEXT_PUBLIC_SUPABASE_URL', 'NEXT_PUBLIC_SUPABASE_ANON_KEY'] as const;
export const SERVER_ENV = ['SUPABASE_SERVICE_ROLE_KEY'] as const;

export interface PublicConfig {
  url: string;
  anonKey: string;
}

export interface ConfigStatus {
  ok: boolean;
  missing: string[];
}

type Env = Record<string, string | undefined>;

function val(env: Env, name: string): string {
  return (env[name] ?? '').trim();
}

/** Names of required variables that are missing or blank. */
export function missingEnv(env: Env, names: readonly string[] = [...PUBLIC_ENV, ...SERVER_ENV]): string[] {
  return names.filter((n) => !val(env, n));
}

export function configStatus(env: Env = process.env): ConfigStatus {
  const missing = missingEnv(env);
  return { ok: missing.length === 0, missing };
}

/** The browser-safe part (URL and anon key), or null when either is missing. */
export function publicConfig(env: Env = process.env): PublicConfig | null {
  const url = val(env, 'NEXT_PUBLIC_SUPABASE_URL');
  const anonKey = val(env, 'NEXT_PUBLIC_SUPABASE_ANON_KEY');
  return url && anonKey ? { url, anonKey } : null;
}

/** Optional sign-in allowlist: PLANNER_ALLOWED_EMAILS (comma list) and
 * PLANNER_ALLOWED_EMAIL_DOMAINS (comma list, e.g. "example.com"). When both
 * are blank every signed-in Supabase user is allowed (so public sign-ups must
 * stay off in Supabase Auth). */
export function emailAllowed(email: string | null | undefined, env: Env = process.env): boolean {
  const emails = val(env, 'PLANNER_ALLOWED_EMAILS').toLowerCase().split(',').map((s) => s.trim()).filter(Boolean);
  const domains = val(env, 'PLANNER_ALLOWED_EMAIL_DOMAINS')
    .toLowerCase()
    .split(',')
    .map((s) => s.trim().replace(/^@/, ''))
    .filter(Boolean);
  if (!emails.length && !domains.length) return true;
  const e = (email ?? '').trim().toLowerCase();
  if (!e) return false;
  if (emails.includes(e)) return true;
  const at = e.lastIndexOf('@');
  return at > 0 && domains.includes(e.slice(at + 1));
}
