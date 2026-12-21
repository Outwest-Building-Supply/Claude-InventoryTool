"""Load the rules tables from Supabase (PR #35, Phase 1 of the Rules UI plan).

Standard library only. GET requests only: this module never writes.

    client = RulesRest(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
    rules = load_rules(client.select)        # {table: [row, ...]} for R.RULES_TABLES
    with planner.rules.rules_override(rules):
        ...                                  # sheet.load_rules() now returns these rows

Each public.rules_<table> is read with paging (limit/offset until an empty
page, so no table is cut short by a server row cap) in rule_id order, and
every row is normalized to exactly what csv.DictReader gives for
rules/<table>.csv: the CSV header's columns in header order (loaded_at and any
other extra column dropped), every value a str, None -> '', numbers in their
CSV text form (80 -> '80', 0.125 -> '0.125', never an exponent), dates as
ISO text. Numbers are parsed with decimal.Decimal, never float, so long
decimals keep every digit.

Validation is basic and loud: a missing or unreachable table, an HTTP error, an
empty table, a row without a CSV column, a blank rule_id or status, or a
duplicate rule_id raises RulesLoadError. There is no fallback to the CSVs or
to empty rules. Messages hold table names, column names, counts, HTTP status
and PostgREST code only: never URLs, keys or row values.

rules/<table>.csv is still read for its header line (the column list), never
for rows.
"""
import csv
import datetime
import decimal
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from . import rules as R

PAGE_SIZE = 1000
AUDIT_TABLE = 'rules_audit_log'
REQUIRED_VALUES = ('rule_id', 'status')
_SAFE_CODE = re.compile(r'^[A-Za-z0-9_]{1,12}$')
_LOCAL_TEST_HOSTS = ('127.0.0.1', 'localhost')
_MISSING_CODES = ('PGRST205', '42P01')


class RulesLoadError(Exception):
    """Loading or checking a rules table failed. Message is safe to print."""

    def __init__(self, message, status=None, code=None):
        super().__init__(message)
        self.status = status
        self.code = code


class RulesTableMissing(RulesLoadError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class RulesRest:
    """GET-only PostgREST reader. Same host only, no redirects. JSON numbers
    are parsed as Decimal. The key is never shown (repr, errors)."""

    def __init__(self, url, key, timeout=60.0, opener=None):
        p = urllib.parse.urlsplit(url or '')
        local = p.scheme == 'http' and p.hostname in _LOCAL_TEST_HOSTS
        if not ((p.scheme == 'https' or local) and p.hostname and not p.username
                and not p.password and not p.query and not p.fragment):
            raise ValueError('SUPABASE_URL must be an https URL (value not shown)')
        if not key:
            raise ValueError('SUPABASE_SERVICE_ROLE_KEY is not set')
        self._base = url.rstrip('/') + '/rest/v1'
        self.__key = key
        self.timeout = timeout
        self._opener = opener or urllib.request.build_opener(_NoRedirect)
        self.request_count = 0

    def __repr__(self):
        return 'RulesRest()'

    def _headers(self):
        h = {'apikey': self.__key, 'Accept': 'application/json', 'Prefer': 'count=none'}
        if self.__key.startswith('eyJ'):   # legacy JWT keys also go in Authorization
            h['Authorization'] = 'Bearer ' + self.__key
        return h

    def get_page(self, table, query):
        """One GET, one page (no paging added)."""
        return self._get(table, query)

    def _get(self, table, query):
        req = urllib.request.Request(f'{self._base}/{table}?{query}', headers=self._headers(),
                                     method='GET')
        self.request_count += 1
        label = f'GET {table}'
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                status, raw = resp.status, resp.read()
        except urllib.error.HTTPError as e:
            code = None
            try:
                payload = json.loads(e.read().decode('utf-8'))
                c = payload.get('code') if isinstance(payload, dict) else None
                code = c if isinstance(c, str) and _SAFE_CODE.match(c) else None
            except Exception:  # noqa: BLE001  the body is never shown
                pass
            finally:
                e.close()
            msg = f'{label}: HTTP {e.code}' + (f', code {code}' if code else '')
            if code in _MISSING_CODES or (e.code == 404 and code is None):
                raise RulesTableMissing(msg, e.code, code) from None
            raise RulesLoadError(msg, e.code, code) from None
        except (urllib.error.URLError, OSError) as e:
            reason = getattr(e, 'reason', e)
            raise RulesLoadError(f'{label}: connection failed ({type(reason).__name__})') from None
        try:
            page = json.loads(raw.decode('utf-8'), parse_float=decimal.Decimal)
        except (ValueError, UnicodeDecodeError):
            raise RulesLoadError(f'{label}: HTTP {status}, response is not JSON') from None
        if not isinstance(page, list):
            raise RulesLoadError(f'{label}: HTTP {status}, response is not a list')
        return page

    def select(self, table, query='', page_size=PAGE_SIZE):
        """Every row of a GET, paged with limit/offset until an empty page
        (a server cap smaller than page_size cannot cut it short)."""
        rows, offset = [], 0
        while True:
            q = '&'.join(x for x in (query, f'limit={int(page_size)}', f'offset={offset}') if x)
            page = self._get(table, q)
            if not page:
                return rows
            rows.extend(page)
            offset += len(page)


# ---------------------------------------------------------------------------
# Normalization (to the csv.DictReader shape)
# ---------------------------------------------------------------------------

def csv_header(table):
    """The column list of rules/<table>.csv (its header line only)."""
    with open(os.path.join(R.RULES_DIR, table + '.csv'), newline='') as f:
        return next(csv.reader(f), [])


def text_value(v):
    """One Supabase JSON value as the CSV text the planner reads."""
    if v is None:
        return ''
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):   # only when a caller parsed without Decimal
        v = decimal.Decimal(repr(v))
    if isinstance(v, decimal.Decimal):
        if not v.is_finite():
            raise ValueError('number is not finite')
        if v == v.to_integral_value():
            return str(int(v))
        return format(v, 'f')
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.isoformat()
    if isinstance(v, str):
        return v
    raise ValueError(f'unexpected value type {type(v).__name__}')


def normalize_row(row, header):
    """{column: str} in header order. Columns not in the header (loaded_at,
    anything newer) are dropped; a header column missing from the row is ''
    (validate_rows() reports it first when strict)."""
    return {c: text_value(row.get(c)) for c in header}


def validate_rows(table, raw_rows, header):
    """Raise RulesLoadError if the rows of one table are not usable. Blank
    optional values are fine."""
    if not raw_rows:
        raise RulesLoadError(f'rules_{table}: no rows (an empty rules table is never used)')
    problems = []
    bad = sum(1 for r in raw_rows if not isinstance(r, dict))
    if bad:
        raise RulesLoadError(f'rules_{table}: {bad} row(s) are not objects')
    missing = sorted({c for r in raw_rows for c in header if c not in r})
    if missing:
        problems.append('missing column(s) ' + ', '.join(missing))
    for col in REQUIRED_VALUES:
        if col not in header:
            problems.append(f'CSV header has no {col}')
            continue
        n = sum(1 for r in raw_rows if r.get(col) is None or str(r.get(col)).strip() == '')
        if n:
            problems.append(f'{n} row(s) with no {col}')
    ids = [r.get('rule_id') for r in raw_rows]
    dups = len(ids) - len(set(ids))
    if dups:
        problems.append(f'{dups} duplicate rule_id(s)')
    if problems:
        raise RulesLoadError(f'rules_{table}: ' + '; '.join(problems))


def _sort_key(row):
    return row['rule_id']


def load_table(select, table, strict=True):
    """Normalized rows of public.rules_<table>, sorted by rule_id (the CSV
    order). select: callable(table, query) -> raw rows (RulesRest.select)."""
    header = csv_header(table)
    raw = select(f'rules_{table}', 'select=*&order=rule_id.asc')
    if not isinstance(raw, list):
        raise RulesLoadError(f'rules_{table}: response is not a list')
    if strict:
        validate_rows(table, raw, header)
    try:
        rows = [normalize_row(r, header) for r in raw if isinstance(r, dict)]
    except ValueError as e:
        raise RulesLoadError(f'rules_{table}: {e}') from None
    rows.sort(key=_sort_key)
    return rows


def load_rules(select, tables=None):
    """{table: rows} for every rules table the planner reads (R.RULES_TABLES).
    Any failure raises RulesLoadError naming the table; nothing is guessed."""
    out = {}
    for t in tables or R.RULES_TABLES:
        try:
            out[t] = load_table(select, t)
        except RulesTableMissing as e:
            raise RulesTableMissing(f'rules_{t}: table missing ({e})', e.status, e.code) from None
    return out


def latest_audit_id(get_page):
    """max(id) of public.rules_audit_log, None when the table does not exist
    yet (migration 20261221000000 not applied) or is empty. Other errors raise.
    get_page: callable(table, query) -> one page of rows (RulesRest.get_page)."""
    try:
        rows = get_page(AUDIT_TABLE, 'select=id&order=id.desc&limit=1')
    except RulesTableMissing:
        return None
    if not rows:
        return None
    v = rows[0].get('id') if isinstance(rows[0], dict) else None
    return int(v) if v is not None else None


def counts(rules):
    return {t: len(rows) for t, rows in rules.items()}


def snapshot(rules, audit_id, loaded_at):
    """The planner_run.rules_snapshot value (counts only)."""
    return {'counts': counts(rules), 'latest_audit_id': audit_id, 'loaded_at': loaded_at}
