'use client';

// Email and password sign-in with Supabase Auth. There is no sign-up here:
// accounts are created by an admin (Supabase Auth > Users > Invite).

import { createBrowserClient } from '@supabase/ssr';
import { useState, type FormEvent } from 'react';

interface Props {
  supabaseUrl: string;
  supabaseAnonKey: string;
  forbidden?: boolean;
}

export default function LoginForm({ supabaseUrl, supabaseAnonKey, forbidden }: Props) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(forbidden ? 'This account is not allowed to view the planner.' : null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    const supabase = createBrowserClient(supabaseUrl, supabaseAnonKey);
    if (forbidden) await supabase.auth.signOut();
    const { error } = await supabase.auth.signInWithPassword({ email: email.trim(), password });
    setBusy(false);
    if (error) {
      setErr('Sign-in failed. Check the email and password.');
      return;
    }
    window.location.assign('/');
  }

  return (
    <main className="wrap">
      <div className="login">
        <div>
          <div className="eyebrow">Outwest Building Supply · Replenishment &amp; forecasting</div>
          <h1>Replenishment Planner</h1>
        </div>
        <section className="panel">
          <form onSubmit={submit}>
            <div className="field">
              <label htmlFor="email">Email</label>
              <input id="email" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="password">Password</label>
              <input
                id="password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>
            {err && (
              <p className="err" role="alert">
                {err}
              </p>
            )}
            <button className="btn" type="submit" disabled={busy}>
              {busy ? 'Signing in…' : 'Sign in'}
            </button>
          </form>
          <p className="note">Read only. Accounts are set up by an administrator; ask for an invite if you need access.</p>
        </section>
      </div>
    </main>
  );
}
