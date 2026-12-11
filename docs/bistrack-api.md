# BisTrack API connection (Session 2)

## What it does

The planner has its own read-only connection to BisTrack's hosted API (Epicor Web Store API). It logs in, runs a SmartView, fetches every page of the results and writes them to a CSV file. It either gets every row or stops with an error. It never hands back a partial pull.

Decision (Graham, 2026-12-11): the planner calls BisTrack's hosted API directly instead of fixing Hugh's desktop connector. **Nothing gets installed on Hugh's or Max's PCs.** This replaces the brief's earlier plan to install one connector version on both PCs.

The code is in `bistrack/`:

- `client.py`: the API client (logs in, runs SmartViews, pages through results).
- `export.py`: a command that exports one SmartView to CSV.
- `smartviews.py`: the default filters for each SmartView.
- `connection_test.py`: the live test. It runs in GitHub Actions only.

The API spec is `~/Developer/outwest/bistrack-spec/swagger-v1.json` (OpenAPI 3, "Epicor.BisTrack.WebStoreAPI.Catalog" v1). The public Swagger base is `https://outwestsupplyportalsso.epicoranywhere.com/bistrackwebstoreapi`. That address is not a secret.

## Read-only allowlist

The client can call only these three endpoints. Any other path or method raises an error before anything goes over the network:

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/authenticate` | Application token (body: `client_secret`) |
| POST | `/api/authenticate/customer` | User token (body: `client_secret`, `username`, `password`, `encrypted`) |
| POST | `/api/businessintelligence/smartview` | Run a SmartView (body: `SmartViewID`, `SmartViewFilters`, `PagingParameters`) |

The spec says SmartViews run in a read-only mode that blocks updates, inserts and deletes. These SmartView IDs are allowed: **893, 894, 845, 846, 847, 837, 866**. Any other ID raises an error. The client also never follows redirects.

All other requests use the token as `Authorization: Bearer <token>`. The token is held in memory and never printed.

## How a pull is checked

- The client fetches pages until the rows received equal `TotalCount`.
- It raises `IncompletePullError` when any of these happens: a page comes back short before the end, `TotalCount` is missing, there are more rows than `TotalCount`, `TotalCount` or the columns change between pages, or a response is cut off or is not valid JSON. The message gives the SmartView, the expected `TotalCount`, the rows received and the page number.
- It raises `PullTooLargeError` when `TotalCount` is over `max_rows` (default 200,000). That happens after page 1, before any further page.
- A page is retried once on a 5xx error or a timeout. It is never retried on a 4xx error.
- Output (log lines, summaries, error messages) shows only HTTP status codes, row counts, `TotalCount`, page counts, column names, booleans, timings and at most item codes. It never shows secrets, tokens or row data.

These checks fix the old connector's cut-off. The old connector cut pulls off at about 80,000 characters, which was about 220 rows of 845 or about 60 rows of 894 (decision record, Hugh's findings).

## Default filters

From `bistrack/smartviews.py`:

- **894** "Planner - Item by Yard Summary v1": `Branch`, `Supplier`, `ProductCode`, all `""`. Hugh confirmed these: send all three, with `""` for blanks.
- **845**: all yards, using a blank `Branch` filter. **TODO: confirm the filter name with Hugh.**
- **893, 837, 846, 847, 866**: no filters yet. **TODO: confirm the filter names with Hugh.**

## Login options in the spec, and what is still unknown

The spec offers two ways to log in:

1. **Application token:** `POST /api/authenticate` with a `client_secret`.
2. **User token:** `POST /api/authenticate/customer` with `client_secret` plus `username` and `password` (we send `encrypted: false`).

Both need a `client_secret`. Still unknown:

- **Is a separate client secret needed, and where is it?** GitHub has three secrets: `BISTRACK_API_USERNAME`, `BISTRACK_API_PASSWORD` and `BISTRACK_API_BASE_URL`. None of them is named as a client secret. Hugh's note suggests `BISTRACK_API_BASE_URL` may hold a secret value rather than a URL.
- **Which credential Hugh's API user maps to.** Is it a user login (username and password plus a client secret) or a client secret on its own?

The connection test answers both questions without printing any value:

1. It reports four booleans about `BISTRACK_API_BASE_URL`: set, valid https URL, expected host, expected path. It uses the secret as the base only if it is a valid https URL on the expected host. Otherwise it uses the public base and says so.
2. It tries at most three logins, in order, and stops at the first that works:
   - (a) User login with `BISTRACK_CLIENT_SECRET`, if that secret exists.
   - (b) Application login with the password as the client secret.
   - (c) Only if the base-URL secret is not a URL: user login with that value as the client secret.

   For each attempt it prints the label, the HTTP status and whether it worked.

Once we know which attempt works, Session 3 should give that secret a clear name (for example `BISTRACK_CLIENT_SECRET`) and set `--auth` to match.

## The live connection test (GitHub Actions)

`.github/workflows/bistrack-connection-test.yml` runs when started by hand and on pull requests that change `bistrack/**` or the workflow itself. When a login works, it:

- Exports 894 (default filters) and 845 (all yards) to the runner's temp folder.
- Prints each summary line and PASS or FAIL for "row count = TotalCount".
- Checks that W1 and LSF25 appear as item codes in 894. It finds the item-code column by header name and prints only the header it used.
- Exports 894 with `max_rows 10` and expects `PullTooLargeError`. PASS means it failed clearly.

The booleans and counts also go to the job summary. The job fails if every login attempt fails or if any check fails. Nothing is uploaded: BisTrack data never leaves the runner, and the runner is thrown away when the job ends.

## Running an export locally (only with credentials in environment variables)

Never put credentials in a file, including `.env` files in this repo. Set them in your shell session only:

```bash
export BISTRACK_API_USERNAME=...      # type these in, don't save them
export BISTRACK_API_PASSWORD=...
export BISTRACK_CLIENT_SECRET=...     # if needed (see above)
# optional; used only if it is the https Swagger base:
# export BISTRACK_API_BASE_URL=https://outwestsupplyportalsso.epicoranywhere.com/bistrackwebstoreapi

python3 -m bistrack.export --smartview 894 --out /tmp/sv894.csv --auth user
python3 -m bistrack.export --smartview 845 --out /tmp/sv845.csv --auth app --max-rows 50000
```

- `--filter Name=Value` overrides a default filter. It can be repeated. `--filter Branch=` sends a blank.
- `--auth user` needs `BISTRACK_CLIENT_SECRET`, the username and the password. `--auth app` uses `BISTRACK_CLIENT_SECRET`, or the password if no client secret is set.
- The command refuses to write the CSV inside this repository, so Outwest data never ends up in git. Write to `/tmp` or another folder outside the repo.
- It prints one line: file name, SmartView, rows, TotalCount, pages, columns, seconds, version. On any failure it exits non-zero with the error and writes no file.

The tests (`tests/test_bistrack_client.py`) run the client against a fake server on 127.0.0.1. They make no real BisTrack calls.
