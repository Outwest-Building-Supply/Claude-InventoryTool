# Status

**Session:** 1 (Foundation)
**Date:** 2026-12-11

## Done

- Repository initialized: empty `main` with one empty "Initial commit".
- `original/` added: 22 files from Max's 2026-12-01 session, copied unchanged. 5 spreadsheets excluded (they stay on SharePoint).
- `README.md`, `CLAUDE.md`, `STATUS.md` and `HUB_SETUP_LOG.md` written.
- Supabase project ref recorded in `supabase/README.md`.
- PR #1 merged into `main` with Graham's approval (2026-12-11).
- Repository linked to the Supabase project; it has no user tables and no migrations.

## Open items and blockers

**(a) Supabase: linked (2026-12-11).** The repository is linked to Supabase project `uftdmvotayinntcatudf` with `supabase link` from Graham's Mac mini, after Graham's Supabase CLI login gained access to the Outwest Building Supply organization. Read-only checks: `supabase inspect db table-stats --linked` returned no user tables, and `supabase migration list --linked` returned no migrations. Nothing was applied. Still open: Grok Bot's Supabase connector only sees the Tenexity organization and needs reconnecting with the Outwest organization included.

**(b) Vercel access.** Not linked yet. The Outwest Vercel team is not visible to Graham's Vercel connector. The Vercel CLI login on the Mac mini was started on 2026-12-11 and is waiting for Graham to approve it in the browser; then `vercel teams ls` will show whether his account is in the `outwest-building-supply` team. The Vercel GitHub app is installed on the Outwest GitHub organization with restricted repository access, so this repository must be added to it. Plan: preview builds only, no app, no production deploy.

**(c) Session 2 change (Graham's decision, 2026-12-11).** Instead of fixing Hugh's BisTrack connector, Session 2 builds the planner's own BisTrack API connection, using a read-only API user that Hugh creates through Swagger. Hugh was emailed on 2026-12-11 for the API user and the Swagger URL. Waiting on his reply.

**(d) Open items from the decision record.**
- Error 4: the customer PO convention.
- Vendor minimums table from Hugh. Known conflict: CertainTeed tile, 80 cartons vs 4 pallets.
- Hugh's match report (893 vs the planner).

## Next

Session 2, after Graham approves this summary.
