// Server-side Supabase Auth (cookie session via @supabase/ssr, anon key) and
// the wiring of the real handler dependencies.

import { createServerClient } from '@supabase/ssr';
import { cookies } from 'next/headers';
import type { AuthUser, HandlerDeps } from '../api/handlers.ts';
import { emailAllowed, missingEnv, publicConfig } from '../env.ts';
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
