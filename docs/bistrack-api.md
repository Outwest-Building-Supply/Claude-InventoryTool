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

The spec says SmartViews run in a read-only mode that blocks updates, inserts and deletes. These SmartView IDs are allowed: **893, 894, 845, 846, 847, 837, 866, 907, 908** (907 and 908 added 2026-12-17; the endpoint list is unchanged). Any other ID raises an error. The client also never follows redirects.

All other requests use the token as `Authorization: Bearer <token>`. The token is held in memory and never printed.

## How a pull is checked

**`TotalCount` is not trusted on its own.** The first live run (2026-12-11) pulled SmartView 894 with the default filters and got rows=500, `TotalCount`=500, pages=1, page size 500. W1 was missing and LSF25 was present. 894 has one row per item per yard, so 500 rows is almost certainly one page, not everything: `TotalCount` appears to equal the rows in the returned page, not the full total. That is exactly error 13 (silent cut-off), and the old "rows = `TotalCount`" check wrongly passed it.

So the client now works like this:

- `PageNumber` is 1-based (spec: `WebApiPagingParameters2.PageNumber` has minimum 1).
- It keeps asking for the next page while the last page came back with exactly `page_size` rows. It stops only on a short page (fewer than `page_size` rows, including 0). "Complete" means the last page was short.
- It records the first page's `TotalCount` and the largest `TotalCount` seen. If it fetches more rows than the first `TotalCount`, the result says `total_count_reliable=False` (not an error). The row count is always the rows actually fetched.
- It raises `IncompletePullError` when: a response is cut off or is not valid JSON, `TotalCount` is missing, the columns change between pages, a page's rows are identical to an earlier page ("paging not advancing", so it never loops or double counts), it passes the hard cap of 2,000 pages, or a short page arrives before the largest `TotalCount` seen was reached. The message gives the SmartView, the expected `TotalCount`, the rows received and the page number.
- For a response that is not JSON (or JSON that is not an object), the error includes the HTTP status, the content type and the kind of JSON received (for example "got JSON string"). It never includes the body. HTTP errors also show the content type.
- It raises `PullTooLargeError` when the first `TotalCount` is over `max_rows` (default 200,000), or as soon as the rows fetched so far would go over `max_rows`. No data is returned.
- A page is retried once on a 5xx error or a timeout. It is never retried on a 4xx error.

SmartView 845 failed on the first live run with "response is not a JSON object" on page 1. The next run shows the HTTP status, content type and JSON kind so we can tell whether it is a filter-name problem (see Default filters) or an error message from BisTrack.
- Output (log lines, summaries, error messages) shows only HTTP status codes, row counts, `TotalCount`, page counts, column names, booleans, timings and at most item codes. It never shows secrets, tokens or row data.

These checks fix the old connector's cut-off. The old connector cut pulls off at about 80,000 characters, which was about 220 rows of 845 or about 60 rows of 894 (decision record, Hugh's findings).

## Default filters

From `bistrack/smartviews.py`:

- **894** "Planner - Item by Yard Summary v1": `Branch`, `Supplier`, `ProductCode`, all `""`. Hugh confirmed these: send all three, with `""` for blanks.
- **845**: all yards, using a blank `Branch` filter. **TODO: confirm the filter name with Hugh.**
- **893, 837, 846, 847, 866**: no filters yet. **TODO: confirm the filter names with Hugh.** (846, 847 and 866 were confirmed later; see `bistrack/smartviews.py`.)
- **907** "Planner - Product Group by Item v1" (Hugh, 2026-12-17): `ProductCode` (starts with), `""` = every product. One row per product (about 5,000; zz_ codes included and flagged; some with no product group). Columns Hugh named: ProductID, Product Code, Description, Product Group ID, Product Group, group level 1/2/3 IDs and names (exact headers not confirmed: the one table to fix is `planner/sheet.py` `SV907_COLUMNS`), Product Type Code, Product Type, Special zz, Product Deleted.
- **908** "Planner - Open Customer PO Lines v1" (Hugh, 2026-12-17): `Branch` (BranchID or branch code, `""` = all yards), `ProductCode` (starts with), `Show` (`"C"` or `""` = customer PO lines only; `"A"` = every open PO line with a "Customer PO" Y/N flag). All three must be sent. The planner sends `Show` = `"A"` so it can see transfer-linked lines and Saved POs itself. Open Stock, Direct and Stock Call Off PO lines with qty outstanding. Customer PO = Y when Direct, linked to a sales order, qty allocated to an order, or a zz_ special-order code ("Customer PO Reason" says which). Saved POs show PO Number 0 and Open Qty Stock Units 0. Header table: `planner/sheet.py` `SV908_COLUMNS`.
- Both are "paging off" in BisTrack (Hugh). The client still requests pages and stops on a short page; if BisTrack returned all rows on page 1 regardless of page size, page 2 would repeat them and the pull would fail with "paging not advancing" (never a double count). The probe (`scripts/probe_smartviews.py`, pages per view) shows which happens.

## Login: what the first live run found (2026-12-11)

- **Login worked only with attempt (c):** `authenticate_user` (username and password) with `client_secret` = the value in the GitHub secret named `BISTRACK_API_BASE_URL`. **That secret holds the client secret, not a URL.** The base URL used was the public Swagger base.
- `authenticate_app` with the password as the client secret returned HTTP 400.
- **Recommendation (Hugh or Graham):** add a GitHub secret `BISTRACK_CLIENT_SECRET` with the value now in `BISTRACK_API_BASE_URL`, then set `BISTRACK_API_BASE_URL` to the real base URL (`https://outwestsupplyportalsso.epicoranywhere.com/bistrackwebstoreapi`). The code supports both layouts: `BISTRACK_CLIENT_SECRET` is used when set; otherwise a non-URL `BISTRACK_API_BASE_URL` value is used as the client secret (connection test and `export.py`).
- The connection test now tries logins in this order, at most 3: (a) `BISTRACK_CLIENT_SECRET` if set; (c) the `BISTRACK_API_BASE_URL` value if it is not a URL; (b) application login with the password. This avoids needless failed logins.

## Login options in the spec (background)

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
   - (c) Only if the base-URL secret is not a URL: user login with that value as the client secret.
   - (b) Application login with the password as the client secret.

   For each attempt it prints the label, the HTTP status and whether it worked.

Once we know which attempt works, Session 3 should give that secret a clear name (for example `BISTRACK_CLIENT_SECRET`) and set `--auth` to match.

## The live connection test (GitHub Actions)

`.github/workflows/bistrack-connection-test.yml` runs when started by hand and on pull requests that change `bistrack/**` or the workflow itself. When a login works, it:

- Exports 894 (default filters) and 845 (all yards) to the runner's temp folder.
- For each export prints: rows, first-page `TotalCount`, largest `TotalCount`, `total_count_reliable`, pages, and PASS or FAIL for "complete" (last page short). If an export fails it prints the error type, HTTP status and content type only.
- Checks that W1 and LSF25 appear as item codes in 894. It finds the item-code column by header name and prints only the header it used.
- Prints the number of distinct Product Codes and distinct Branch codes in 894 (counts only; the branch column is found by header name).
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
- `--auth user` (what works today) needs a client secret, the username and the password. The client secret is `BISTRACK_CLIENT_SECRET`, or a non-URL `BISTRACK_API_BASE_URL` value. `--auth app` uses the same client secret, or the password if none is set (the password returned HTTP 400 on the live run).
- The command refuses to write the CSV inside this repository, so Outwest data never ends up in git. Write to `/tmp` or another folder outside the repo.
- It prints one line: file name, SmartView, rows, first-page TotalCount, total_count_reliable, pages, columns, seconds, version. On any failure it exits non-zero with the error and writes no file.

The tests (`tests/test_bistrack_client.py`) run the client against a fake server on 127.0.0.1. They make no real BisTrack calls.
