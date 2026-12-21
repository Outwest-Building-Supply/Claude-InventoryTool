"""Nightly planner compute and Supabase publish (PR #32). Counts only.

Runs in GitHub Actions after the nightly load (.github/workflows/bistrack-nightly-load.yml,
job nightly-publish):

    python3 scripts/nightly_publish.py                       # live publish (schedule)
    python3 scripts/nightly_publish.py --dry-run             # build and check, write nothing
    python3 scripts/nightly_publish.py --dry-run --staging-json IN.json [--out-dir DIR]

What a live run does:
1. Checks that public.planner_run exists (migration
   20261218000000_planner_publish.sql). Missing: prints "planner_run table
   missing, skipping publish"; exit 1 on a scheduled run, 0 otherwise (same
   convention as scripts/nightly_load.py).
2. Reads public.latest_good_night. No row (the latest night is running or
   failed): refuses and exits 1. It never falls back to an older night.
3. Reads that night's staging rows with paging: the core views 893, 894, 846,
   847, 837, 866, plus the optional views 782, 785, 786, 907, 908 only when
   their load_log row for the night passed (the builder also checks the row
   count; planner/sheet.py optional_view_rows).
4. Runs the PR #31 standalone pipeline (scripts/build_order_sheets.py
   run_pipeline(): rebuilt min/max from SV 782/785/786, history merges, buyer
   sheets, summary page) into a temporary folder (or --out-dir).
5. Builds and checks the payloads (planner/publish.py), then inserts
   planner_run ('running'), planner_minmax_rows, planner_order_lines, uploads
   each file to the private Storage bucket planner-sheets at
   <run_date>/<run_id>/<file>, inserts planner_sheet_artifacts and sets the
   run to 'passed' with its counts.
6. Any failure after the planner_run row exists sets it to 'failed' with a
   note holding the stage and the error type / HTTP status only; exit 1.
7. Blocking checks (Max 2026-12-21): if any buyer-sheet section failed a
   blocking check, the rows and files are still written (for review) but the
   run is set to 'failed' with a counts-only note, never 'passed'; exit 1. A
   dry run with a blocked section reports FAIL and exits 1.

Engine config (hub departments and so on): --engine-config FILE (outside the
repository) or the environment variable PLANNER_ENGINE_CONFIG_JSON. Given:
engine_mode 'standalone_config'; neither: 'standalone_rules'. The JSON is
parsed in memory and never printed.

--dry-run never writes to Supabase (GET requests only), and a pull_request
event is always a dry run:
- with --staging-json: the whole build offline from that file (the
  build_order_sheets.py staging shape), payloads checked, counts printed;
- without it and with SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY: reads the
  latest good night from Supabase, builds and checks, writes nothing;
- without either (a pull request run has no secrets): an offline self-check
  of the payload builders on made-up rows.

Rules source (PR #35): --rules-source {supabase,csv,auto} (default auto).
auto = supabase when SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are both set,
else csv (the pull request self-check has no secrets). supabase reads the 16
public.rules_* tables (planner/rules_supabase.py, GET only, paged) and the
build uses them instead of rules/*.csv (planner.rules.rules_override). If
supabase is chosen and any table is missing, unreachable, empty or not valid,
the run fails (exit 1) before anything is written: never a silent fallback to
the CSVs or to empty rules. A live run stamps planner_run.rules_source and
rules_snapshot (per-table counts, latest rules_audit_log id, load time); if
those columns do not exist yet (migration 20261221000000 not applied) the row
is written without them and a one-line notice is printed.

Output: counts, run and night ids, engine_mode and PASS/FAIL only. Never item
codes, names, PO numbers, file names, dollars, URLs or secret values. The
pipeline's own lines (which name files and dollars) are not printed.

Environment: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, PLANNER_ENGINE_CONFIG_JSON,
GITHUB_EVENT_NAME, GITHUB_RUN_ID, RUNNER_TEMP, GITHUB_STEP_SUMMARY.

Exit codes: 0 published (or a dry run that built and checked); 1 refused or
failed; table missing exits 1 only on a scheduled run.
"""
import argparse
import datetime
import json
import os
import shutil
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import build_order_sheets as B  # noqa: E402
from nightly_load import (OPTIONAL_SMARTVIEWS, SMARTVIEWS, SupabaseError,  # noqa: E402
                          SupabaseRest, TablesMissingError, _SAFE_CODE)
from planner import publish as P  # noqa: E402
from planner import rules as R  # noqa: E402
from planner import rules_supabase as RS  # noqa: E402

TABLE_MISSING_MSG = 'planner_run table missing, skipping publish'
REFUSAL_MSG = ('refused: latest_good_night returned no passed night (the latest nightly load '
               'is running or failed); nothing built, nothing published')
BATCH_SIZE = 500
RULES_SOURCES = ('supabase', 'csv', 'auto')
RULES_MIGRATION = '20261221000000_rules_audit_and_version'
RULES_COLUMNS_MISSING_MSG = (f'notice: planner_run has no rules_source / rules_snapshot columns '
                             f'(migration {RULES_MIGRATION} not applied); run row written '
                             f'without them')
# PostgREST "column not in schema cache" / Postgres "undefined column".
_MISSING_COLUMN_CODES = ('PGRST204', '42703')
PAGE_SIZE = 1000


class PublishRest(SupabaseRest):
    """SupabaseRest (POST / PATCH, never DELETE) plus paged GET and Storage
    upload. Same host only, no redirects, errors as HTTP status and code only."""

    def __init__(self, url, key, timeout=60.0):
        super().__init__(url, key, timeout)
        self._root = url.rstrip('/')

    def _open(self, req, label):
        self.request_count += 1
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            code = None
            try:
                payload = json.loads(e.read().decode('utf-8'))
                c = None
                if isinstance(payload, dict):
                    c = payload.get('code') or payload.get('error')
                code = c if isinstance(c, str) and _SAFE_CODE.match(c) else None
            except Exception:  # the body is never shown
                pass
            finally:
                e.close()
            msg = f'{label}: HTTP {e.code}' + (f', code {code}' if code else '')
            if code in ('PGRST205', '42P01') or (e.code == 404 and code in (None, 'PGRST205')):
                raise TablesMissingError(msg, e.code, code) from None
            raise SupabaseError(msg, e.code, code) from None
        except (urllib.error.URLError, OSError) as e:
            reason = getattr(e, 'reason', e)
            raise SupabaseError(f'{label}: connection failed ({type(reason).__name__})') from None

    def select(self, table, query='', page_size=PAGE_SIZE):
        """Every row of a GET, paged with limit/offset until an empty page
        (so a server row cap smaller than page_size cannot cut it short)."""
        rows, offset = [], 0
        while True:
            q = '&'.join(x for x in (query, f'limit={page_size}', f'offset={offset}') if x)
            req = urllib.request.Request(f'{self._base}/{table}?{q}',
                                         headers=self._headers('count=none'), method='GET')
            status, raw = self._open(req, f'GET {table}')
            try:
                page = json.loads(raw.decode('utf-8'))
            except (ValueError, UnicodeDecodeError):
                raise SupabaseError(f'GET {table}: HTTP {status}, response is not JSON') from None
            if not isinstance(page, list):
                raise SupabaseError(f'GET {table}: HTTP {status}, response is not a list')
            if not page:
                return rows
            rows.extend(page)
            offset += len(page)

    def probe(self, table):
        """One GET with limit 1 (raises TablesMissingError when the table is missing)."""
        req = urllib.request.Request(f'{self._base}/{table}?select=id&limit=1',
                                     headers=self._headers('count=none'), method='GET')
        self._open(req, f'GET {table}')

    def upload(self, bucket, path, data, content_type):
        """POST one file to Storage (x-upsert: true). path is never printed."""
        quoted = '/'.join(urllib.parse.quote(part, safe='') for part in path.split('/'))
        h = self._headers('return=minimal')
        h.pop('Prefer', None)
        h.update({'Content-Type': content_type, 'x-upsert': 'true'})
        req = urllib.request.Request(f'{self._root}/storage/v1/object/{bucket}/{quoted}',
                                     data=data, headers=h, method='POST')
        self._open(req, f'upload to {bucket}')


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _today():
    return datetime.datetime.now(datetime.timezone.utc).date().isoformat()


def fetch_staging(db, night):
    """The build_order_sheets.py staging input for one passed night, read
    with GET only. Optional views are read only when their load_log row for
    the night passed; a missing optional table is skipped."""
    night_id = int(night['id'])
    log = db.select('load_log', f'select=night_id,smartview_id,status,row_count'
                                f'&night_id=eq.{night_id}&order=smartview_id.asc')
    passed = {int(r['smartview_id']) for r in log if r.get('status') == 'pass'}
    staging = {}
    q = f'select=night_id,row_num,data&night_id=eq.{night_id}&order=row_num.asc'
    for sv in SMARTVIEWS:
        staging[str(sv)] = db.select(f'bistrack_sv{sv}', q)
    for sv in OPTIONAL_SMARTVIEWS:
        if sv not in passed:
            continue
        try:
            staging[str(sv)] = db.select(f'bistrack_sv{sv}', q)
        except TablesMissingError:
            continue
    return {'items': {}, 'supabase': {'latest_good_night': [night], 'staging': staging,
                                      'load_log': log}}


def payloads(run, out_dir, run_id):
    """The three payloads for one built PipelineRun, checked. Returns
    (minmax_rows, order_lines, artifacts, counts) or raises PublishError."""
    sales = P.sold_12m_index((run.inputs.datasets or {}).get('sales_12m'))
    mm = P.build_minmax_rows(run_id, run.prows or {}, sales)
    lines = P.build_order_lines(run_id, run.result)
    arts = P.build_sheet_artifacts(run_id, run.run_date, out_dir,
                                   sheet_keys=P.sheet_keys(run.result, run.run_date))
    counts = P.validate_publish_payload(mm, lines, arts)
    return mm, lines, arts, counts


def build(data, out_dir, run_date, engine_cfg):
    """Run the PR #31 pipeline quietly (its lines name files and dollars).
    Returns the PipelineRun, or raises PipelineNotBuilt."""
    quiet = []
    run = B.run_pipeline(data, out_dir, run_date, engine_config=engine_cfg,
                         log=quiet.append, err=quiet.append)
    if run.code != 0:
        raise PipelineNotBuilt(len(quiet))
    return run


class PipelineNotBuilt(Exception):
    def __init__(self, n):
        super().__init__(f'pipeline refused or not built ({n} message line(s) not shown)')


def counts_text(counts, artifacts=None):
    keys = ('minmax_rows', 'po_lines', 'transfer_lines', 'check_lines', 'hold_lines', 'sheet_count')
    s = ' '.join(f'{k}={counts[k]}' for k in keys)
    if artifacts is not None:
        s += f' artifacts={len(artifacts)}'
    return s


def self_check():
    """Offline check of the builders and the validator on made-up rows
    (no Outwest data). Returns the counts or raises."""
    from planner.order_sheets import OrderLine, Route
    from planner.planner_minmax import PlannerRow
    prows = {('Yard A', 'TST-1'): PlannerRow('Yard A', 'TST-1', 2, 6, True, abc='A', uc=1.5, Lm=7),
             ('Yard B', 'TST-1'): PlannerRow('Yard B', 'TST-1', 1, 3, True, syn=True)}
    mm = P.build_minmax_rows(0, prows, {('Yard A', 'TST-1'): 12})
    lines = P.build_order_lines(0, [
        ('sample', OrderLine('Yard A', 'TST-1', Route('sample', 'A', 'po'), suggested=4,
                             unit_cost=1.5, suggestion={'status': 'suggested', 'figures': {}})),
        ('sample', OrderLine('Yard B', 'TST-1', Route('sample', 'B', 'transfer', 'Yard A'),
                             suggested=2, suggestion={'status': 'suggested'})),
        ('sample', OrderLine('Yard B', 'TST-2', Route('sample', 'B', 'po'),
                             check_reasons=['sample'], suggestion={'status': 'needs_data'}))])
    arts = [{'run_id': 0, 'file_name': 'sample.xlsx', 'artifact_type': 'buyer_xlsx',
             'buyer_sheet': 'sample', 'storage_bucket': P.BUCKET,
             'storage_path': P.storage_path('2026-01-01', 0, 'sample.xlsx'),
             'byte_size': 1, 'sha256': None}]
    counts = P.validate_publish_payload(mm, lines, arts)
    for bad in ([dict(lines[0])] + lines, [dict(lines[0], section='other')]):
        try:
            P.validate_publish_payload(mm, bad, arts)
        except P.PublishError:
            continue
        raise P.PublishError('self-check: the validator accepted a bad payload')
    return counts


def resolve_rules_source(choice, env):
    """'supabase' or 'csv'. auto = supabase only when both credentials are set."""
    choice = choice or 'auto'
    if choice not in RULES_SOURCES:
        raise ValueError('rules source must be supabase, csv or auto')
    if choice != 'auto':
        return choice
    return 'supabase' if (env.get('SUPABASE_URL') and env.get('SUPABASE_SERVICE_ROLE_KEY')) \
        else 'csv'


class RulesNotLoaded(Exception):
    """The chosen rules source could not be used. Message is safe to print."""


def load_rules(source, env, client=None):
    """(rules {table: rows}, meta {'rules_source', 'rules_snapshot', 'notes'}).
    source 'csv': rules/*.csv (planner/sheet.py load_rules). source 'supabase':
    the 16 public.rules_* tables (GET only); any problem raises RulesNotLoaded.
    client: a RulesRest (tests pass a fake); built from env when None."""
    loaded_at = _now()
    notes = []
    if source == 'csv':
        from planner import sheet as S
        rules = S.load_rules()
        return rules, {'rules_source': 'csv', 'notes': notes,
                       'rules_snapshot': RS.snapshot(rules, None, loaded_at)}
    if client is None:
        if not (env.get('SUPABASE_URL') and env.get('SUPABASE_SERVICE_ROLE_KEY')):
            raise RulesNotLoaded('rules source supabase needs SUPABASE_URL and '
                                 'SUPABASE_SERVICE_ROLE_KEY')
        try:
            client = RS.RulesRest(env.get('SUPABASE_URL', ''),
                                  env.get('SUPABASE_SERVICE_ROLE_KEY', ''))
        except ValueError as e:
            raise RulesNotLoaded(str(e)) from None
    try:
        rules = RS.load_rules(client.select)
    except RS.RulesLoadError as e:
        raise RulesNotLoaded(str(e)) from None
    try:
        audit_id = RS.latest_audit_id(client.get_page)
    except RS.RulesLoadError as e:
        audit_id = None
        notes.append(f'notice: latest rules_audit_log id not read ({e}); recorded as null')
    return rules, {'rules_source': 'supabase', 'notes': notes,
                   'rules_snapshot': RS.snapshot(rules, audit_id, loaded_at)}


def rules_text(meta):
    snap = meta['rules_snapshot']
    c = snap['counts']
    return (f"Rules source: {meta['rules_source']} ({len(c)} tables, {sum(c.values())} rows; "
            + ' '.join(f'{t}={n}' for t, n in c.items()) + ')')


def insert_run_row(db, row, rules_meta, out):
    """Insert the planner_run row with rules_source / rules_snapshot. If those
    columns do not exist yet (pre-migration schema), insert it again without
    them and add a one-line notice. Returns the inserted rows."""
    if not rules_meta:
        return db.insert('planner_run', [row], returning=True)
    full = dict(row, rules_source=rules_meta['rules_source'],
                rules_snapshot=rules_meta['rules_snapshot'])
    try:
        return db.insert('planner_run', [full], returning=True)
    except TablesMissingError:
        raise
    except SupabaseError as e:
        if getattr(e, 'code', None) not in _MISSING_COLUMN_CODES:
            raise
    out.append(RULES_COLUMNS_MISSING_MSG)
    return db.insert('planner_run', [row], returning=True)


def _publish(db, night_id, run_date, engine_mode, data, out_dir, engine_cfg, env, out,
             rules_meta=None):
    """Build, then insert and upload. Returns the exit code."""
    try:
        built = build(data, out_dir, run_date, engine_cfg)
        payloads(built, out_dir, 0)   # checked before any write
    except (PipelineNotBuilt, P.PublishError) as e:
        out.append(f'Planner publish FAIL: night={night_id} engine_mode={engine_mode}; nothing '
                   f'published ({type(e).__name__})')
        print(f'ERROR: {e}', file=sys.stderr)
        return 1
    except Exception as e:  # noqa: BLE001  never print an unexpected message (may quote data)
        out.append(f'Planner publish FAIL: night={night_id} engine_mode={engine_mode}; nothing '
                   f'published (build error {type(e).__name__})')
        print(f'ERROR: build failed: {type(e).__name__}', file=sys.stderr)
        return 1
    try:
        rec = insert_run_row(db, {'night_id': night_id, 'run_date': run_date,
                                  'status': 'running', 'engine_mode': engine_mode,
                                  'github_run_id': env.get('GITHUB_RUN_ID') or None},
                             rules_meta, out)
        run_id = int(rec[0]['id'])
    except TablesMissingError as e:
        out.append(TABLE_MISSING_MSG)
        print(f'ERROR: {e} (migration 20261218000000_planner_publish not applied?)', file=sys.stderr)
        return 1 if env.get('GITHUB_EVENT_NAME') == 'schedule' else 0
    except (SupabaseError, ValueError, KeyError, IndexError, TypeError) as e:
        out.append(f'Planner publish FAIL: night={night_id}; could not start the planner run')
        print(f'ERROR: {type(e).__name__}: {e if isinstance(e, SupabaseError) else ""}',
              file=sys.stderr)
        return 1

    stage = 'payload'
    try:
        mm, lines, arts, counts = payloads(built, out_dir, run_id)
        stage = 'planner_minmax_rows'
        for i in range(0, len(mm), BATCH_SIZE):
            db.insert('planner_minmax_rows', mm[i:i + BATCH_SIZE])
        stage = 'planner_order_lines'
        for i in range(0, len(lines), BATCH_SIZE):
            db.insert('planner_order_lines', lines[i:i + BATCH_SIZE])
        stage = 'storage_upload'
        for a in arts:
            with open(os.path.join(out_dir, a['file_name']), 'rb') as f:
                db.upload(a['storage_bucket'], a['storage_path'], f.read(),
                          P.CONTENT_TYPES[a['artifact_type']])
        stage = 'planner_sheet_artifacts'
        if arts:
            db.insert('planner_sheet_artifacts', arts)
        stage = 'planner_run'
        n_blocked, n_sheets = P.blocked_sections(built.result)
        if n_blocked:
            note = P.blocked_note(n_blocked, n_sheets)
            db.update_by_id('planner_run', run_id, dict(counts, status='failed',
                                                        finished_at=_now(), note=note))
            out.append(f'Planner run {run_id} status=failed FAIL; night={night_id} '
                       f'engine_mode={engine_mode}; {note}; {counts_text(counts, arts)}')
            return 1
        note = f"published: {counts['sheet_count']} sheets, {len(arts)} files"
        db.update_by_id('planner_run', run_id, dict(counts, status='passed', finished_at=_now(),
                                                    note=note))
    except Exception as e:  # noqa: BLE001  every failure marks the run failed
        status = getattr(e, 'status', None)
        note = f'failed at {stage}: {type(e).__name__}' + (f' HTTP {status}' if status else '')
        print(f'ERROR: {note}', file=sys.stderr)
        try:
            db.update_by_id('planner_run', run_id, {'status': 'failed', 'finished_at': _now(),
                                                    'note': note})
        except SupabaseError as e2:
            out.append(f'Planner run {run_id} status=running (could not mark it failed); '
                       f'night={night_id} engine_mode={engine_mode}')
            print(f'ERROR: {e2}', file=sys.stderr)
            return 1
        out.append(f'Planner run {run_id} status=failed FAIL; night={night_id} '
                   f'engine_mode={engine_mode}; {note}')
        return 1
    out.append(f'Planner run {run_id} status=passed PASS; night={night_id} '
               f'engine_mode={engine_mode}; {counts_text(counts, arts)}')
    return 0


def run(args, env, out):
    """Returns the exit code. `out` collects lines for stdout and the job summary."""
    event = env.get('GITHUB_EVENT_NAME', '')
    dry_run = args.dry_run or event == 'pull_request'   # pull requests never write
    run_date = args.run_date or _today()
    if args.staging_json and not dry_run:
        out.append('Planner publish FAIL: --staging-json is for --dry-run only (nothing published)')
        return 2
    for flag, path in (('--out-dir', args.out_dir), ('--engine-config', args.engine_config),
                       ('--staging-json', args.staging_json)):
        if path and B.inside_repo(path):
            print(f'refusing {flag} inside the repository (Outwest data does not go into git)',
                  file=sys.stderr)
            return 2
    try:
        engine_cfg, engine_mode = P.resolve_engine_config(args.engine_config, env)
    except P.PublishError as e:
        out.append('Planner publish FAIL: engine config not usable')
        print(f'ERROR: {e}', file=sys.stderr)
        return 1

    has_creds = bool(env.get('SUPABASE_URL') and env.get('SUPABASE_SERVICE_ROLE_KEY'))
    try:
        rules_source = resolve_rules_source(getattr(args, 'rules_source', 'auto'), env)
    except ValueError as e:
        out.append(f'Planner publish FAIL: {e}')
        return 2
    if rules_source == 'supabase' and not has_creds:
        out.append('Planner publish FAIL: --rules-source supabase needs SUPABASE_URL and '
                   'SUPABASE_SERVICE_ROLE_KEY; nothing built, nothing published (no CSV fallback)')
        return 1
    if dry_run and not args.staging_json and not has_creds:
        try:
            counts = self_check()
        except Exception as e:  # noqa: BLE001
            out.append(f'Dry run self-check FAIL ({type(e).__name__})')
            return 1
        out.append('Dry run (no staging input, no Supabase credentials): offline self-check of '
                   f'the payload builders PASS ({counts_text(counts)} on made-up rows); '
                   f'engine_mode={engine_mode}; rules_source={rules_source}; nothing written '
                   'to Supabase')
        return 0

    db = None
    night_id = None
    if args.staging_json:
        with open(args.staging_json, encoding='utf-8') as f:
            data = json.load(f)
        lgn = ((data.get('supabase') or {}).get('latest_good_night') or [])
        night_id = lgn[0].get('id') if len(lgn) == 1 else None
        run_date = args.run_date or data.get('run_date') or run_date
    if not args.staging_json or not dry_run:
        try:
            db = PublishRest(env.get('SUPABASE_URL', ''), env.get('SUPABASE_SERVICE_ROLE_KEY', ''))
        except ValueError as e:
            out.append('Planner publish FAIL: Supabase settings missing or not valid')
            print(f'ERROR: {e}', file=sys.stderr)
            return 1
        try:
            if not dry_run:
                db.probe('planner_run')
        except TablesMissingError as e:
            out.append(TABLE_MISSING_MSG)
            print(f'ERROR: {e} (migration 20261218000000_planner_publish not applied?)',
                  file=sys.stderr)
            return 1 if event == 'schedule' else 0
        except SupabaseError as e:
            out.append('Planner publish FAIL: could not read planner_run')
            print(f'ERROR: {e}', file=sys.stderr)
            return 1
        try:
            lgn = db.select('latest_good_night', 'select=id,status,run_date')
            if len(lgn) != 1 or lgn[0].get('status') != 'passed':
                out.append(REFUSAL_MSG)
                return 1
            night_id = int(lgn[0]['id'])
            if not args.staging_json:
                data = fetch_staging(db, lgn[0])
        except SupabaseError as e:
            out.append('Planner publish FAIL: could not read the latest good night')
            print(f'ERROR: {e}', file=sys.stderr)
            return 1

    # After the planner_run / latest_good_night checks, before any build or write.
    try:
        rules, rules_meta = load_rules(rules_source, env)
    except RulesNotLoaded as e:
        out.append(f'Planner publish FAIL: rules not loaded from {rules_source}; nothing built, '
                   'nothing published (no CSV fallback)')
        print(f'ERROR: {e}', file=sys.stderr)
        return 1
    except Exception as e:  # noqa: BLE001  never print an unexpected message
        out.append(f'Planner publish FAIL: rules not loaded from {rules_source} '
                   f'({type(e).__name__}); nothing built, nothing published')
        return 1
    out.append(rules_text(rules_meta))
    out.extend(rules_meta['notes'])

    tmp = None
    out_dir = args.out_dir
    if not out_dir:
        tmp = tempfile.mkdtemp(prefix='planner-publish-', dir=env.get('RUNNER_TEMP') or None)
        out_dir = tmp
    os.makedirs(out_dir, exist_ok=True)
    try:
        with R.rules_override(rules):
            return _build_or_publish(dry_run, db, night_id, run_date, engine_mode, data,
                                     out_dir, engine_cfg, env, out, rules_meta)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def _build_or_publish(dry_run, db, night_id, run_date, engine_mode, data, out_dir, engine_cfg,
                      env, out, rules_meta):
    """The dry-run build, or the live publish. Runs inside rules_override()."""
    if dry_run:
        try:
            built = build(data, out_dir, run_date, engine_cfg)
            _mm, _l, arts, counts = payloads(built, out_dir, 0)
        except (PipelineNotBuilt, P.PublishError) as e:
            out.append(f'Dry run FAIL: night={night_id} engine_mode={engine_mode}; '
                       f'nothing written to Supabase ({type(e).__name__})')
            print(f'ERROR: {e}', file=sys.stderr)
            return 1
        except Exception as e:  # noqa: BLE001
            out.append(f'Dry run FAIL: night={night_id} engine_mode={engine_mode}; '
                       f'build error {type(e).__name__}')
            return 1
        n_blocked, n_sheets = P.blocked_sections(built.result)
        if n_blocked:
            out.append(f'Dry run FAIL: night={night_id} engine_mode={engine_mode}; '
                       f'{P.blocked_note(n_blocked, n_sheets)}; {counts_text(counts, arts)}; '
                       f'nothing written to Supabase')
            return 1
        out.append(f'Dry run PASS: night={night_id} engine_mode={engine_mode}; '
                   f'{counts_text(counts, arts)}; nothing written to Supabase')
        return 0
    return _publish(db, night_id, run_date, engine_mode, data, out_dir, engine_cfg, env, out,
                    rules_meta)


def main(argv=None, env=None):
    env = os.environ if env is None else env
    ap = argparse.ArgumentParser(prog='python3 scripts/nightly_publish.py',
                                 description=__doc__.split('\n')[0])
    ap.add_argument('--dry-run', action='store_true',
                    help='build and check the payloads; write nothing to Supabase')
    ap.add_argument('--staging-json', default=None,
                    help='with --dry-run: build offline from this staging input (outside the '
                         'repository)')
    ap.add_argument('--engine-config', default=None,
                    help='engine config JSON (outside the repository); else '
                         'PLANNER_ENGINE_CONFIG_JSON')
    ap.add_argument('--out-dir', default=None,
                    help='keep the built files here (outside the repository); default a '
                         'temporary folder that is removed')
    ap.add_argument('--run-date', default=None, help='YYYY-MM-DD (default: today, UTC)')
    ap.add_argument('--rules-source', choices=RULES_SOURCES, default='auto',
                    help='where the rules tables come from: supabase (public.rules_*), csv '
                         '(rules/*.csv) or auto (supabase when SUPABASE_URL and '
                         'SUPABASE_SERVICE_ROLE_KEY are set, else csv). Default auto')
    args = ap.parse_args(argv)
    if args.run_date:
        try:
            datetime.date.fromisoformat(args.run_date)
        except ValueError:
            print('--run-date must be YYYY-MM-DD', file=sys.stderr)
            return 2
    out = []
    code = run(args, env, out)
    for line in out:
        print(line)
    summary = env.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as f:
            f.write('\n'.join(out) + '\n')
    return code


if __name__ == '__main__':
    sys.exit(main())
