// Shown instead of the dashboard when required environment variables are
// missing. Lists variable names only, never values.

export default function ConfigStatus({ missing }: { missing: string[] }) {
  return (
    <main className="wrap">
      <header className="top">
        <div>
          <div className="eyebrow">Outwest Building Supply · Replenishment &amp; forecasting</div>
          <h1>Replenishment Planner</h1>
        </div>
      </header>
      <section className="panel warn" role="alert">
        <h2>Not configured</h2>
        <p>
          The dashboard needs these environment variables (set them in the Vercel project, then redeploy):
        </p>
        <ul>
          {missing.map((m) => (
            <li key={m} className="mono">
              {m}
            </li>
          ))}
        </ul>
        <p className="note">
          NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY are used for sign-in. SUPABASE_SERVICE_ROLE_KEY is
          read only on the server by the /api/planner routes and is never sent to the browser.
        </p>
      </section>
    </main>
  );
}
