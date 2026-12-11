# Status

**Session:** 1 (Foundation)
**Date:** 2026-12-11

## Done

- Repository initialized: empty `main` with one empty "Initial commit".
- `original/` added: 22 files from Max's 2026-12-01 session, copied unchanged. 5 spreadsheets excluded (they stay on SharePoint).
- `README.md`, `CLAUDE.md`, `STATUS.md` and `HUB_SETUP_LOG.md` written.
- Supabase project ref recorded in `supabase/README.md`.

## Open items and blockers

**(a) Supabase access.** The Supabase project `uftdmvotayinntcatudf` is not visible to Graham's Supabase CLI login or to Grok Bot's Supabase connector. Both only see the Tenexity organization. CLI linking and the "project is empty" check are pending until the Outwest Supabase organization grants that account access.

**(b) Vercel access.** The Outwest Vercel team is not visible to Graham's Vercel connector, and the Vercel CLI on the Mac mini is not logged in. The Vercel GitHub app is installed on the Outwest GitHub organization with restricted repository access, so this repository must be added to it. The repository is not yet linked to Vercel. Plan: preview builds only, no app.

**(c) Session 2 change (Graham's decision, 2026-12-11).** Instead of fixing Hugh's BisTrack connector, Session 2 builds the planner's own BisTrack API connection, using a read-only API user that Hugh creates through Swagger. Hugh was emailed on 2026-12-11 for the API user and the Swagger URL. Waiting on his reply.

**(d) Open items from the decision record.**
- Error 4: the customer PO convention.
- Vendor minimums table from Hugh. Known conflict: CertainTeed tile, 80 cartons vs 4 pallets.
- Hugh's match report (893 vs the planner).

## Next

Session 2, after Graham approves this summary.
