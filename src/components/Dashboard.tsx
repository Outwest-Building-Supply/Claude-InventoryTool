'use client';

// Dashboard shell: header (title, freshness stamp, run / diff selector, user,
// sign out) and the three views (Planner, Buyer sheets, Rules). Data comes
// from /api/planner/* (signed-in, read-only) and /api/rules (signed-in;
// edits for PLANNER_RULE_EDITORS only); nothing is cached in the browser
// beyond this page's memory.

import { createBrowserClient } from '@supabase/ssr';
import { useCallback, useEffect, useState } from 'react';
import BuyerSheetsView from './BuyerSheetsView';
import PlannerView from './PlannerView';
import RulesView from './RulesView';
import { fmtDateTime } from '@/lib/format.ts';
import { failedRunBannerText } from '@/lib/runNotice.ts';
import type { PlannerRun, RunPayload } from '@/lib/types.ts';

interface Props {
  email: string;
  supabaseUrl: string;
  supabaseAnonKey: string;
}

type Tab = 'planner' | 'sheets' | 'rules';

function runLabel(r: PlannerRun): string {
  return `${r.run_date} · run ${r.id}`;
}

export default function Dashboard({ email, supabaseUrl, supabaseAnonKey }: Props) {
  const [tab, setTab] = useState<Tab>('planner');
  const [runs, setRuns] = useState<RunPayload | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [runId, setRunId] = useState<number | null>(null);
  const [prevRunId, setPrevRunId] = useState<number | null>(null);

  const fetchRuns = useCallback(async (): Promise<RunPayload | null> => {
    const r = await fetch('/api/planner/run', { cache: 'no-store' });
    if (r.status === 401) {
      window.location.assign('/login');
      return null;
    }
    if (!r.ok) throw new Error(`run list failed (${r.status})`);
    const p = (await r.json()) as RunPayload;
    return { ...p, latest_failed: p.latest_failed ?? null };
  }, []);

  useEffect(() => {
    let live = true;
    fetchRuns()
      .then((p) => {
        if (!live || !p) return;
        setRuns(p);
        setRunId(p.latest?.id ?? null);
      })
      .catch((e: Error) => live && setErr(e.message));
    return () => {
      live = false;
    };
  }, [fetchRuns]);

  // "Refresh Planner Data" in the Rules tab (PR #37): reload the run list and
  // switch to the newest passed run so Planner and Buyer sheets show it.
  const refreshPlanner = useCallback(async () => {
    const p = await fetchRuns();
    if (!p) return;
    setRuns(p);
    setErr(null);
    if (p.latest) {
      setRunId(p.latest.id);
      setPrevRunId((prev) => (prev === p.latest!.id ? null : prev));
    }
  }, [fetchRuns]);

  async function signOut() {
    const supabase = createBrowserClient(supabaseUrl, supabaseAnonKey);
    await supabase.auth.signOut();
    window.location.assign('/login');
  }

  const run = runs?.recent.find((r) => r.id === runId) ?? (runs?.latest?.id === runId ? runs?.latest : null) ?? null;
  const isLatest = !!run && run.id === runs?.latest?.id;
  const prevChoices = (runs?.recent ?? []).filter((r) => r.id !== runId);

  return (
    <main className="wrap">
      <header className="top">
        <div>
          <div className="eyebrow">Outwest Building Supply · Replenishment &amp; forecasting</div>
          <h1>Replenishment Planner</h1>
          <p>
            Nightly min and max for every item at every yard, and the buyer sheets built from them, read from the planner
            publish tables. Read only. Click any row to see the breakdown.
          </p>
        </div>
        <div className="stamp">
          {run ? (
            <>
              <div>
                Run date <b>{run.run_date}</b> · night {run.night_id} · run {run.id}
              </div>
              <div>
                {run.engine_mode} · finished {fmtDateTime(run.finished_at)}{' '}
                <span className={`badge ${run.status}`}>{run.status}</span>
                {!isLatest && <span className="badge warn" style={{ marginLeft: 6 }}>older run</span>}
              </div>
            </>
          ) : (
            <div>{runs ? 'No passed planner run yet' : 'Loading runs…'}</div>
          )}
          {runs && runs.recent.length > 0 && (
            <div className="runsel">
              <label htmlFor="runSel" className="eyebrow">
                Run
              </label>
              <select
                id="runSel"
                value={runId ?? ''}
                onChange={(e) => {
                  const v = Number(e.target.value);
                  setRunId(v);
                  if (prevRunId === v) setPrevRunId(null);
                }}
              >
                {runs.recent.map((r) => (
                  <option key={r.id} value={r.id}>
                    {runLabel(r)}
                    {r.id === runs.latest?.id ? ' (latest)' : ''}
                  </option>
                ))}
              </select>
              <label htmlFor="prevSel" className="eyebrow">
                Compare to
              </label>
              <select id="prevSel" value={prevRunId ?? ''} onChange={(e) => setPrevRunId(e.target.value ? Number(e.target.value) : null)}>
                <option value="">No comparison</option>
                {prevChoices.map((r) => (
                  <option key={r.id} value={r.id}>
                    {runLabel(r)}
                  </option>
                ))}
              </select>
            </div>
          )}
          <div className="who">
            <span>{email}</span>
            <button className="btn ghost sm" onClick={signOut}>
              Sign out
            </button>
          </div>
        </div>
      </header>

      {err && (
        <section className="panel crit" role="alert">
          {err}
        </section>
      )}
      {runs?.latest_failed && (
        <section className="panel warn failed-run" role="status">
          <div>{failedRunBannerText(runs.latest_failed, runs.latest)}</div>
          {runs.latest_failed.note && <p className="note">Run note: {runs.latest_failed.note}</p>}
        </section>
      )}
      {runs && !runs.latest && (
        <section className="panel warn" role="status">
          No planner run has passed yet, so there is nothing to show. The dashboard shows the most recent passed run as
          soon as there is one.
        </section>
      )}

      <nav className="tabs" role="tablist" aria-label="View">
        <button className="tab" role="tab" aria-selected={tab === 'planner'} onClick={() => setTab('planner')}>
          Planner (min/max &amp; reporting)
        </button>
        <button className="tab" role="tab" aria-selected={tab === 'sheets'} onClick={() => setTab('sheets')}>
          Buyer sheets
        </button>
        <button className="tab" role="tab" aria-selected={tab === 'rules'} onClick={() => setTab('rules')}>
          Rules
        </button>
      </nav>

      {runId !== null && tab === 'planner' && <PlannerView runId={runId} prevRunId={prevRunId} />}
      {runId !== null && tab === 'sheets' && run && <BuyerSheetsView key={runId} run={run} />}
      {tab === 'rules' && <RulesView onRefreshPlanner={refreshPlanner} />}
    </main>
  );
}
