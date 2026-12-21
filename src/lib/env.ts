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

/** Optional PLANNER_RULE_EDITORS (comma list of emails, case-insensitive):
 * who may change rules in the Rules tab. Blank or unset means nobody can
 * (every allowed user can still view the rules). */
export function ruleEditors(env: Env = process.env): string[] {
  return val(env, 'PLANNER_RULE_EDITORS').toLowerCase().split(',').map((s) => s.trim()).filter(Boolean);
}

export function canEditRules(email: string | null | undefined, env: Env = process.env): boolean {
  const e = (email ?? '').trim().toLowerCase();
  return !!e && ruleEditors(env).includes(e);
}

// ---------------------------------------------------------------- Re-run Planner Now (PR #37)
// Server-only, optional. GITHUB_ACTIONS_DISPATCH_TOKEN is a fine-grained token
// (Actions: Read & Write on this one repository). It is never sent to the
// browser, put in a response or error, or logged.

export const DEFAULT_GITHUB_REPO = 'Outwest-Building-Supply/Claude-InventoryTool';
export const DEFAULT_RERUN_REF = 'main';

const REPO_RE = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})\/[A-Za-z0-9._-]{1,100}$/;
const REF_RE = /^[A-Za-z0-9][A-Za-z0-9._\/-]{0,99}$/;

/** GITHUB_REPO (owner/repo), the default when blank, or null when set to
 * anything that is not a plain owner/repo name. */
export function githubRepo(env: Env = process.env): string | null {
  const v = val(env, 'GITHUB_REPO');
  if (!v) return DEFAULT_GITHUB_REPO;
  const name = v.split('/')[1] ?? '';
  return REPO_RE.test(v) && name !== '.' && name !== '..' ? v : null;
}

/** GITHUB_RERUN_REF (a branch name), "main" when blank, or null when set to
 * anything that is not a safe branch name. */
export function githubRerunRef(env: Env = process.env): string | null {
  const v = val(env, 'GITHUB_RERUN_REF');
  if (!v) return DEFAULT_RERUN_REF;
  const bad = v.includes('..') || v.includes('//') || v.endsWith('/') || v.endsWith('.') || v.endsWith('.lock') || v.includes('/.');
  return REF_RE.test(v) && !bad ? v : null;
}

export interface RerunConfig {
  token: string;
  repo: string;
  ref: string;
}

/** Everything needed to dispatch the publish job, or null when the token is
 * unset or GITHUB_REPO / GITHUB_RERUN_REF are invalid. Server side only. */
export function rerunConfig(env: Env = process.env): RerunConfig | null {
  const token = val(env, 'GITHUB_ACTIONS_DISPATCH_TOKEN');
  const repo = githubRepo(env);
  const ref = githubRerunRef(env);
  return token && repo && ref ? { token, repo, ref } : null;
}
