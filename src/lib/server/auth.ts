// Server-side Supabase Auth (cookie session via @supabase/ssr, anon key) and
// the wiring of the real handler dependencies.

import { createServerClient } from '@supabase/ssr';
import { cookies } from 'next/headers';
import { randomBytes } from 'node:crypto';
import type { AuthUser, HandlerDeps } from '../api/handlers.ts';
import type { RerunDeps } from '../api/rerunHandlers.ts';
import type { RulesDeps } from '../api/rulesHandlers.ts';
import type { ProcessRulesResult } from '../processRules.ts';
import { canEditRules, emailAllowed, missingEnv, publicConfig, rerunConfig } from '../env.ts';
import { githubActionsClient } from './githubActions.ts';
import { supabaseRulesStore } from './rulesStore.ts';
import { supabaseStore } from './store.ts';


export async function serverAuthClient() {
  const cfg = publicConfig();
  if (!cfg) return null;
  const store = await cookies();
  return createServerClient(cfg.url, cfg.anonKey, {
    cookies: {
      getAll() {
        return store.getAll();
      },
      setAll(list) {
        try {
          list.forEach(({ name, value, options }) => store.set(name, value, options));
        } catch {
          // Called from a Server Component: the proxy refreshes the session.
        }
      },
    },
  });
}

/** The signed-in user, verified with Supabase Auth (getUser), or null. */
export async function currentUser(): Promise<AuthUser | null> {
  const client = await serverAuthClient();
  if (!client) return null;
  const { data, error } = await client.auth.getUser();
  if (error || !data.user) return null;
  return { id: data.user.id, email: data.user.email ?? null };
}

export function realDeps(): HandlerDeps {
  return {
    missingConfig: () => missingEnv(process.env),
    getUser: currentUser,
    isAllowed: (u) => emailAllowed(u.email),
    store: () => supabaseStore(),
  };
}

const NO_PROCESS_RULES = async (destination: string | null): Promise<ProcessRulesResult> => ({
  available: false,
  rows: [],
  destinations: [],
  destination: destination || 'default',
});

/** processRules is passed by /api/rules only (src/lib/server/processRulesFile.ts),
 * so rules/rule_inventory.csv is bundled with that one function. */
export function realRulesDeps(processRules: RulesDeps['processRules'] = NO_PROCESS_RULES): RulesDeps {
  return {
    missingConfig: () => missingEnv(process.env),
    getUser: currentUser,
    isAllowed: (u) => emailAllowed(u.email),
    canEdit: (u) => canEditRules(u.email),
    store: () => supabaseRulesStore(),
    processRules,
    now: () => new Date(),
    random: () => randomBytes(3).toString('hex'),
  };
}

/** /api/rules/rerun (PR #37). The token stays inside the GitHub client. */
export function realRerunDeps(): RerunDeps {
  return {
    missingConfig: () => missingEnv(process.env),
    getUser: currentUser,
    isAllowed: (u) => emailAllowed(u.email),
    canEdit: (u) => canEditRules(u.email),
    github: () => {
      const cfg = rerunConfig();
      return cfg ? githubActionsClient(cfg) : null;
    },
    now: () => new Date(),
  };
}
