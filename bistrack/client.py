"""Read-only client for BisTrack's hosted Web Store API (stdlib only).

Spec: ~/Developer/outwest/bistrack-spec/swagger-v1.json
(Epicor.BisTrack.WebStoreAPI.Catalog v1, server path /bistrackwebstoreapi).

Hard rules enforced here (CLAUDE.md rule 1, BisTrack is read-only):
- Only the three (method, path) pairs in ALLOWED_ENDPOINTS may be called.
  Anything else raises DisallowedRequestError before any network call.
- Only the SmartViews in ALLOWED_SMARTVIEW_IDS may be run.
- Redirects are never followed (a redirect could point at another path).
- Error messages carry status codes, counts and page numbers only: never
  tokens, secrets, the base URL value or response bodies (which hold data).
- A pull returns every row or raises. It never returns partial data.
"""
import hashlib
import http.client
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

ALLOWED_ENDPOINTS = frozenset({
    ('POST', '/api/authenticate'),
    ('POST', '/api/authenticate/customer'),
    ('POST', '/api/businessintelligence/smartview'),
})

# 907 and 908 added 2026-12-17 (Hugh: read-only SmartViews, live for the API user).
# SmartView IDs only: the endpoint list above is never widened.
# 782, 785 and 786 added 2026-12-17 (Max's refresh.py / rebuild_data.py;
# filters not yet live-confirmed).
ALLOWED_SMARTVIEW_IDS = frozenset({782, 785, 786, 893, 894, 845, 846, 847, 837, 866, 907, 908})

# Public Swagger host (not a secret).
EXPECTED_BASE_URL = 'https://outwestsupplyportalsso.epicoranywhere.com/bistrackwebstoreapi'
EXPECTED_HOST = 'outwestsupplyportalsso.epicoranywhere.com'
EXPECTED_PATH = '/bistrackwebstoreapi'

_LOCAL_TEST_HOSTS = ('127.0.0.1', 'localhost')

# Hard cap on pages per pull, whatever page_size and max_rows allow.
MAX_PAGES = 2000


def _safe_content_type(value):
    """Media type only (no parameters), limited to safe characters. Never a body."""
    v = (value or '').split(';')[0].strip().lower()
    v = re.sub(r'[^a-z0-9.+/-]', '', v)[:80]
    return v or 'none'


def _json_kind(value):
    return {dict: 'object', list: 'array', str: 'string', bool: 'boolean',
            type(None): 'null'}.get(type(value), 'number')


class BisTrackError(Exception):
    """Base class. Messages never contain secrets, tokens or row data."""


class DisallowedRequestError(BisTrackError):
    """A request outside the read-only allowlist was attempted (no network call made)."""


class BisTrackHTTPError(BisTrackError):
    def __init__(self, message, status=None, content_type=None):
        super().__init__(message)
        self.status = status
        self.content_type = content_type


class AuthError(BisTrackHTTPError):
    """Authentication failed. .status holds the HTTP status (None if no response)."""


class IncompletePullError(BisTrackError):
    """A SmartView pull did not return every row (short page, cut-off, invalid
    response, paging not advancing, page cap). .reason is the short cause;
    .http_status and .content_type describe the failing response (never its body)."""

    def __init__(self, message, reason=None, http_status=None, content_type=None):
        super().__init__(message)
        self.reason = reason or message
        self.http_status = http_status
        self.content_type = content_type


class PullTooLargeError(BisTrackError):
    """The first TotalCount, or the rows fetched so far, would exceed max_rows.
    No data is returned."""


class SmartViewResult:
    """A complete SmartView pull: columns (names), rows (lists of str), counts.

    total_count is the first page's TotalCount; max_total_count the largest seen.
    total_count_reliable is False when more rows were fetched than the first
    TotalCount (BisTrack was seen returning TotalCount = rows in that page).
    The row count is always len(rows). complete is True when the last page was
    short (fewer than page_size rows), which is how a pull is known to be done."""

    def __init__(self, smartview_id, columns, rows, total_count, pages, seconds,
                 max_total_count=None, total_count_reliable=True, page_size=None,
                 last_page_rows=None):
        self.smartview_id = smartview_id
        self.columns = columns
        self.rows = rows
        self.total_count = total_count
        self.max_total_count = total_count if max_total_count is None else max_total_count
        self.total_count_reliable = total_count_reliable
        self.pages = pages
        self.page_size = page_size
        self.last_page_rows = last_page_rows
        self.seconds = seconds

    @property
    def complete(self):
        return (self.page_size is not None and self.last_page_rows is not None
                and self.last_page_rows < self.page_size)

    def __repr__(self):  # counts only, never data
        return (f'SmartViewResult(smartview={self.smartview_id}, rows={len(self.rows)}, '
                f'total_count={self.total_count}, total_count_reliable={self.total_count_reliable}, '
                f'pages={self.pages}, columns={len(self.columns)})')


def inspect_base_url(value):
    """Booleans about a base URL value. Never returns or echoes the value."""
    v = (value or '').strip()
    info = {'set': bool(v), 'is_url': False, 'is_https_url': False,
            'host_matches_expected': False, 'path_ok': False}
    if not v or any(c.isspace() for c in v):
        return info
    try:
        p = urllib.parse.urlsplit(v)
    except ValueError:
        return info
    if p.scheme in ('http', 'https') and p.hostname:
        info['is_url'] = True
        info['is_https_url'] = p.scheme == 'https' and not p.username and not p.password
        info['host_matches_expected'] = (p.hostname or '').lower() == EXPECTED_HOST
        info['path_ok'] = p.path.rstrip('/').lower() == EXPECTED_PATH and not p.query and not p.fragment
    return info


def choose_base_url(value):
    """Return (base_url, source). Uses the value only if it is a valid https URL on
    the expected host and path; otherwise the public expected base. A plain-http
    URL on 127.0.0.1/localhost is accepted for local tests with a fake server."""
    info = inspect_base_url(value)
    if info['is_https_url'] and info['host_matches_expected'] and info['path_ok']:
        return value.strip().rstrip('/'), 'secret'
    if info['is_url']:
        p = urllib.parse.urlsplit(value.strip())
        if p.scheme == 'http' and p.hostname in _LOCAL_TEST_HOSTS:
            return value.strip().rstrip('/'), 'local-test'
    return EXPECTED_BASE_URL, 'public-expected'


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # urllib then raises HTTPError with the 3xx status


class BisTrackClient:
    def __init__(self, base_url, timeout=60.0):
        p = urllib.parse.urlsplit(base_url or '')
        local = p.scheme == 'http' and p.hostname in _LOCAL_TEST_HOSTS
        if not ((p.scheme == 'https' or local) and p.hostname
                and not p.username and not p.password and not p.query and not p.fragment):
            # Do not echo the value: it may be a secret placed in the wrong variable.
            raise ValueError('base_url must be an https URL (value not shown)')
        self._base = base_url.rstrip('/')
        self.timeout = timeout
        self.__token = None
        self._opener = urllib.request.build_opener(_NoRedirect)
        self.request_count = 0

    def __repr__(self):
        return f'BisTrackClient(authenticated={self.__token is not None})'

    @property
    def authenticated(self):
        return self.__token is not None

    # ---- low level -------------------------------------------------------

    def _request(self, method, path, body, label='request'):
        """Send one allowlisted JSON request. Returns (status, raw bytes, content type).
        At most 1 retry on 5xx or timeout; none on 4xx."""
        if (method, path) not in ALLOWED_ENDPOINTS:
            raise DisallowedRequestError(
                f'{method} {path} is not on the read-only allowlist; no request sent')
        data = json.dumps(body).encode('utf-8')
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json'}
        if self.__token and path != '/api/authenticate' and path != '/api/authenticate/customer':
            headers['Authorization'] = 'Bearer ' + self.__token
        last = None
        for attempt in (1, 2):
            req = urllib.request.Request(self._base + path, data=data, headers=headers, method=method)
            self.request_count += 1
            try:
                with self._opener.open(req, timeout=self.timeout) as resp:
                    ctype = _safe_content_type(resp.headers.get('Content-Type'))
                    try:
                        raw = resp.read()
                    except http.client.IncompleteRead:
                        raise IncompletePullError(
                            f'{label}: HTTP {resp.status}, content-type {ctype}: response body cut off '
                            f'(fewer bytes than Content-Length)',
                            reason='response body cut off', http_status=resp.status,
                            content_type=ctype)
                    return resp.status, raw, ctype
            except urllib.error.HTTPError as e:
                ctype = _safe_content_type(e.headers.get('Content-Type') if e.headers else None)
                e.close()
                msg = f'{label}: HTTP {e.code}, content-type {ctype}'
                if 500 <= e.code < 600 and attempt == 1:
                    last = BisTrackHTTPError(msg, e.code, ctype)
                    continue
                if 500 <= e.code < 600:
                    raise BisTrackHTTPError(f'{msg} (after 1 retry)', e.code, ctype) from None
                raise BisTrackHTTPError(msg, e.code, ctype) from None
            except (TimeoutError, socket.timeout) as e:
                last = e
            except urllib.error.URLError as e:
                if isinstance(e.reason, (TimeoutError, socket.timeout)):
                    last = e
                else:
                    raise BisTrackHTTPError(
                        f'{label}: connection failed ({type(e.reason).__name__})') from None
            except (OSError, http.client.HTTPException) as e:
                raise BisTrackHTTPError(f'{label}: connection failed ({type(e).__name__})') from None
        if isinstance(last, BisTrackHTTPError):
            raise BisTrackHTTPError(f'{str(last)} (after 1 retry)', last.status, last.content_type)
        raise BisTrackHTTPError(f'{label}: timed out after {self.timeout}s (after 1 retry)')

    # ---- authentication --------------------------------------------------

    def _auth(self, path, body, label):
        try:
            status, raw, ctype = self._request('POST', path, body, label=label)
        except AuthError:
            raise
        except BisTrackHTTPError as e:
            raise AuthError(f'{label} failed: {e}', e.status, e.content_type) from None
        except IncompletePullError as e:
            raise AuthError(f'{label} failed: response cut off', e.http_status, e.content_type) from None
        try:
            payload = json.loads(raw.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            raise AuthError(f'{label} failed: HTTP {status}, content-type {ctype}, response is not JSON',
                            status, ctype) from None
        token = payload.get('AccessToken') if isinstance(payload, dict) else None
        if not isinstance(token, str) or not token:
            raise AuthError(f'{label} failed: HTTP {status}, no AccessToken in response', status)
        self.__token = token
        return status

    def authenticate_app(self, client_secret):
        """POST /api/authenticate {client_secret}. Returns the HTTP status; keeps the token."""
        return self._auth('/api/authenticate', {'client_secret': client_secret or ''},
                          'authenticate_app')

    def authenticate_user(self, client_secret, username, password):
        """POST /api/authenticate/customer. Returns the HTTP status; keeps the token."""
        return self._auth('/api/authenticate/customer',
                          {'client_secret': client_secret or '', 'username': username or '',
                           'password': password or '', 'encrypted': False},
                          'authenticate_user')

    # ---- smart views -----------------------------------------------------

    def run_smartview_all(self, smartview_id, filters=None, page_size=500, max_rows=200000):
        """Fetch every page of a SmartView, or raise. Never returns partial data.

        PageNumber is 1-based (spec: WebApiPagingParameters2.PageNumber minimum 1).
        TotalCount is not trusted on its own: BisTrack was seen returning
        TotalCount = rows in the returned page. So pages are requested while the
        last page had exactly page_size rows, and the pull stops only on a short
        page (fewer than page_size rows, including 0). Raises:
        - PullTooLargeError: first TotalCount, or rows fetched so far, over max_rows.
        - IncompletePullError: cut-off or invalid response, columns changing, a page
          identical to an earlier page (paging not advancing), more than MAX_PAGES
          pages, or a short page before the largest TotalCount seen was reached.
        """
        if isinstance(smartview_id, bool) or smartview_id not in ALLOWED_SMARTVIEW_IDS:
            raise DisallowedRequestError(
                f'SmartView {smartview_id} is not on the allowlist; no request sent')
        if not self.authenticated:
            raise BisTrackError('not authenticated; call authenticate_app or authenticate_user first')
        if page_size < 1 or max_rows < 0:
            raise ValueError('page_size must be >= 1 and max_rows >= 0')
        sv_filters = [{'FilterName': str(k), 'FilterValue': '' if v is None else str(v)}
                      for k, v in (filters or {}).items()]
        sv = smartview_id
        started = time.monotonic()
        columns = None
        col_numbers = None
        index = None
        rows = []
        first_total = None
        max_total = None
        seen_pages = set()
        page = 0
        status = ctype = None

        def incomplete(reason, with_response=False):
            resp = f'HTTP {status}, content-type {ctype}: ' if with_response else ''
            return IncompletePullError(
                f'SmartView {sv}: incomplete pull, no data returned: {resp}{reason} '
                f'(expected TotalCount {max_total}, rows received {len(rows)}, page {page})',
                reason=reason, http_status=status if with_response else None,
                content_type=ctype if with_response else None)

        while True:
            page += 1
            if page > MAX_PAGES:
                raise incomplete(f'more than {MAX_PAGES} pages (hard page cap)')
            body = {'SmartViewID': sv, 'SmartViewFilters': sv_filters,
                    'PagingParameters': {'PageNumber': page, 'PageSize': page_size}}
            status = ctype = None
            try:
                status, raw, ctype = self._request('POST', '/api/businessintelligence/smartview', body,
                                                   label=f'SmartView {sv} page {page}')
            except IncompletePullError as e:
                status, ctype = e.http_status, e.content_type
                raise incomplete(e.reason, with_response=True) from None
            try:
                payload = json.loads(raw.decode('utf-8'))
            except (ValueError, UnicodeDecodeError):
                raise incomplete('response is cut off or not valid JSON', with_response=True) from None
            if not isinstance(payload, dict):
                raise incomplete(f'response is not a JSON object (got JSON {_json_kind(payload)})',
                                 with_response=True)
            tc = payload.get('TotalCount')
            if isinstance(tc, bool) or not isinstance(tc, int) or tc < 0:
                raise incomplete('TotalCount missing or invalid', with_response=True)
            if first_total is None:
                first_total = max_total = tc
                if first_total > max_rows:
                    raise PullTooLargeError(
                        f'SmartView {sv}: TotalCount {first_total} is over max_rows {max_rows}; '
                        f'stopped after page 1, no data returned')
            max_total = max(max_total, tc)
            headers = payload.get('ColumnHeaders')
            page_rows = payload.get('Rows')
            if not isinstance(headers, list) or not isinstance(page_rows, list):
                raise incomplete('ColumnHeaders or Rows missing', with_response=True)
            try:
                hdr = sorted(((int(h['ColumnNumber']), str(h.get('ColumnName') or ''))
                              for h in headers), key=lambda x: x[0])
            except (TypeError, KeyError, ValueError, AttributeError):
                raise incomplete('ColumnHeaders malformed', with_response=True) from None
            if columns is None:
                columns = [name for _, name in hdr]
                col_numbers = [n for n, _ in hdr]
                index = {n: i for i, n in enumerate(col_numbers)}
            elif [n for n, _ in hdr] != col_numbers or [name for _, name in hdr] != columns:
                raise incomplete('ColumnHeaders changed between pages')
            if len(rows) + len(page_rows) > max_rows:
                raise PullTooLargeError(
                    f'SmartView {sv}: rows fetched would reach {len(rows) + len(page_rows)} on page '
                    f'{page}, over max_rows {max_rows}; no data returned')
            parsed = []
            for r in page_rows:
                cells = r.get('ColumnData') if isinstance(r, dict) else None
                if not isinstance(cells, list):
                    raise incomplete('a row has no ColumnData')
                out = [''] * len(columns)
                for c in cells:
                    try:
                        i = index[int(c['ColumnNumber'])]
                    except (TypeError, KeyError, ValueError, AttributeError):
                        raise incomplete('a row has a cell outside ColumnHeaders') from None
                    v = c.get('Value')
                    out[i] = '' if v is None else str(v)
                parsed.append(out)
            if parsed:
                digest = hashlib.sha256(
                    json.dumps(parsed, separators=(',', ':')).encode('utf-8')).hexdigest()
                if digest in seen_pages:
                    raise incomplete('paging not advancing (page rows identical to an earlier page)')
                seen_pages.add(digest)
            rows.extend(parsed)
            if len(page_rows) < page_size:
                break
        if len(rows) < max_total:
            raise incomplete(f'short page ({len(page_rows)} rows, page size {page_size}) '
                             f'before TotalCount was reached')
        return SmartViewResult(sv, columns, rows, first_total, page,
                               round(time.monotonic() - started, 2),
                               max_total_count=max_total,
                               total_count_reliable=len(rows) <= first_total,
                               page_size=page_size, last_page_rows=len(page_rows))
