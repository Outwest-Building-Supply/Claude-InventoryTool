'use client';

// "Re-run Planner Now" bar at the top of the Rules tab (PR #37, Rules UI plan
// Phase 3). Editors (PLANNER_RULE_EDITORS) can start the publish-only job
// (bistrack-nightly-load.yml with publish_only, a real publish from the saved
// Supabase rules; no BisTrack pull). Everyone allowed sees the status of the
// latest run. Data comes from /api/rules/rerun; the GitHub token stays on
// the server.

import { useCallback, useEffect, useRef, useState } from 'react';

interface LatestRun {
  id: number;
  status: string;
  conclusion: string | null;
  createdAt: string;
  updatedAt: string;
  htmlUrl: string;
  event: string;
}

interface StatusPayload {
  configured: boolean;
  canRerun: boolean;
  latestRun: LatestRun | null;
  statusError?: string;
}

const POLL_MS = 5000;
const MAX_POLL_MS = 3 * 60 * 1000;
const BUSY = ['queued', 'in_progress', 'waiting', 'requested', 'pending'];
export const NOT_CONFIGURED_NOTE =
  'Needs GITHUB_ACTIONS_DISPATCH_TOKEN set in Vercel to trigger runs from here; edits still apply automatically at 3:11 AM ET.';
const CONFIRM_NOTE = 'Runs the ~35s publish job using your saved Supabase rules - does not re-pull BisTrack.';

function fmtLocal(iso: string): string {
  const d = new Date(iso);
  if (!iso || Number.isNaN(d.getTime())) return '';
  return d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', second: '2-digit' });
}

function runPill(run: LatestRun): { label: string; cls: string } {
  if (run.status === 'in_progress') return { label: 'Running (~35s)', cls: 'warn' };
  if (BUSY.includes(run.status)) return { label: 'Queued', cls: 'info' };
  if (run.status === 'completed') return run.conclusion === 'success' ? { label: 'Completed', cls: 'good' } : { label: 'Failed', cls: 'crit' };
  return { label: run.status || 'unknown', cls: 'plain' };
}

async function getStatus(): Promise<StatusPayload | null> {
  const r = await fetch('/api/rules/rerun', { cache: 'no-store' });
  if (r.status === 401) {
    window.location.assign('/login');
    return null;
  }
  if (!r.ok) return null;
  return (await r.json()) as StatusPayload;
}

export default function RerunPlannerBar({ onRefreshPlanner }: { onRefreshPlanner?: () => Promise<void> }) {
  const [status, setStatus] = useState<StatusPayload | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ text: string; tone: 'info' | 'warn' | 'crit' } | null>(null);
  // Set after a dispatch: runs with an id at or below this are older than ours.
  const [waitingAfter, setWaitingAfter] = useState<number | null | undefined>(undefined);
  const [tracking, setTracking] = useState(false);
  const [refreshNote, setRefreshNote] = useState<string | null>(null);
  // True once a run this page followed has finished successfully.
  const [justFinished, setJustFinished] = useState(false);
  const pollStart = useRef(0);
  const live = useRef(true);

  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);

  const refresh = useCallback(async () => {
    try {
      const s = await getStatus();
      if (live.current && s) setStatus(s);
      return s;
    } catch {
      return null;
    }
  }, []);

  // First load; follow a run that is already going (nightly or someone else's).
  useEffect(() => {
    void refresh().then((s) => {
      if (s && BUSY.includes(s.latestRun?.status ?? '')) {
        pollStart.current = Date.now();
        setTracking(true);
      }
    });
  }, [refresh]);

  const pending = waitingAfter !== undefined;
  const run = status?.latestRun ?? null;
  // Right after a dispatch GitHub can take a few seconds to list the new run:
  // until a newer run shows up, the previous one is not "ours".
  const ours = run && (!pending || waitingAfter === null || run.id > waitingAfter) ? run : null;
  const shown = pending ? ours : run;

  useEffect(() => {
    if (!tracking) return;
    const t = setInterval(() => {
      if (Date.now() - pollStart.current > MAX_POLL_MS) {
        setTracking(false);
        setWaitingAfter(undefined);
        setMsg({ text: 'Still not finished after 3 minutes. Open the GitHub run for details, or check back shortly.', tone: 'warn' });
        return;
      }
      void refresh();
    }, POLL_MS);
    return () => clearInterval(t);
  }, [tracking, refresh]);

  // Stop polling once the run we follow has finished.
  useEffect(() => {
    if (!tracking || !shown) return;
    if (shown.status === 'completed') {
      setTracking(false);
      setWaitingAfter(undefined);
      setMsg(null);
      setJustFinished(shown.conclusion === 'success');
    }
  }, [tracking, shown]);

  async function start() {
    setConfirming(false);
    setBusy(true);
    setMsg(null);
    setRefreshNote(null);
    setJustFinished(false);
    try {
      const r = await fetch('/api/rules/rerun', {
        method: 'POST',
        cache: 'no-store',
        headers: { 'Content-Type': 'application/json' },
        body: '{}',
      });
      if (r.status === 401) {
        window.location.assign('/login');
        return;
      }
      let body: Record<string, unknown> = {};
      try {
        body = (await r.json()) as Record<string, unknown>;
      } catch {
        body = {};
      }
      if (r.status === 202) {
        setMsg({ text: String(body.message ?? 'Planner refresh started (~35 seconds)'), tone: 'info' });
        setWaitingAfter(typeof body.previousRunId === 'number' ? body.previousRunId : null);
        pollStart.current = Date.now();
        setTracking(true);
        void refresh();
      } else if (r.status === 409) {
        setMsg({ text: 'A planner run is already going. Following it below.', tone: 'info' });
        if (body.latestRun) setStatus((s) => (s ? { ...s, latestRun: body.latestRun as LatestRun } : s));
        pollStart.current = Date.now();
        setTracking(true);
      } else if (r.status === 503) {
        setMsg({ text: NOT_CONFIGURED_NOTE, tone: 'warn' });
      } else if (r.status === 403) {
        setMsg({ text: 'Your account can view the planner status but not start a run.', tone: 'warn' });
      } else if (r.status === 502) {
        setMsg({ text: 'GitHub did not accept the request, so nothing was started. Try again in a minute.', tone: 'warn' });
      } else {
        setMsg({ text: `The run could not be started (${r.status}). Nothing was changed.`, tone: 'warn' });
      }
    } catch {
      setMsg({ text: 'The dashboard could not be reached. Nothing was started.', tone: 'warn' });
    } finally {
      if (live.current) setBusy(false);
    }
  }

  async function reloadPlanner() {
    if (!onRefreshPlanner) return;
    setRefreshNote('Refreshing…');
    try {
      await onRefreshPlanner();
      if (live.current) setRefreshNote('Planner and Buyer sheets now show the latest run.');
    } catch {
      if (live.current) setRefreshNote('Could not refresh just now. Reload the page.');
    }
  }

  if (!status) return null;
  const canRerun = status.configured && status.canRerun;
  const working = busy || tracking || pending || BUSY.includes(run?.status ?? '');
  const pill = shown ? runPill(shown) : pending ? { label: 'Starting…', cls: 'info' } : null;
  const done = shown?.status === 'completed';

  return (
    <section className="rerun" aria-label="Re-run planner">
      <div className="rerun-row">
        <div className="rerun-title">
          <span className="eyebrow">Planner run</span>
          {pill ? (
            <span className={`badge ${pill.cls}`} role="status" aria-live="polite">
              {pill.label}
            </span>
          ) : (
            <span className="muted">{status.statusError ? 'Status unavailable right now' : 'No run yet'}</span>
          )}
          {shown && done && <span className="muted">finished {fmtLocal(shown.updatedAt)}</span>}
          {shown && !done && shown.createdAt && <span className="muted">started {fmtLocal(shown.createdAt)}</span>}
          {shown?.htmlUrl && (
            <a href={shown.htmlUrl} target="_blank" rel="noreferrer noopener" className="linkish">
              View on GitHub
            </a>
          )}
        </div>
        <div className="rerun-actions">
          {done && justFinished && onRefreshPlanner && (
            <button className="btn ghost sm" onClick={reloadPlanner}>
              Refresh Planner Data
            </button>
          )}
          {(status.canRerun || !status.configured) && !confirming && (
            <button
              className="btn sm"
              disabled={!canRerun || working}
              onClick={() => setConfirming(true)}
              title={!status.configured ? NOT_CONFIGURED_NOTE : undefined}
            >
              Re-run Planner Now
            </button>
          )}
        </div>
      </div>
      {!status.configured && <p className="help">{NOT_CONFIGURED_NOTE}</p>}
      {confirming && (
        <div className="rerun-confirm" role="group" aria-label="Confirm re-run">
          <span>{CONFIRM_NOTE}</span>
          <button className="btn sm" onClick={start} disabled={busy} autoFocus>
            Start run
          </button>
          <button className="btn ghost sm" onClick={() => setConfirming(false)}>
            Cancel
          </button>
        </div>
      )}
      {msg && <p className={`rerun-msg ${msg.tone}`}>{msg.text}</p>}
      {refreshNote && <p className="help">{refreshNote}</p>}
    </section>
  );
}
