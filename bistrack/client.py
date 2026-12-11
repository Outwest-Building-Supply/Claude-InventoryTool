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
import http.client
import json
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

ALLOWED_SMARTVIEW_IDS = frozenset({893, 894, 845, 846, 847, 837, 866})

# Public Swagger host (not a secret).
EXPECTED_BASE_URL = 'https://outwestsupplyportalsso.epicoranywhere.com/bistrackwebstoreapi'
EXPECTED_HOST = 'outwestsupplyportalsso.epicoranywhere.com'
EXPECTED_PATH = '/bistrackwebstoreapi'

_LOCAL_TEST_HOSTS = ('127.0.0.1', 'localhost')


class BisTrackError(Exception):
    """Base class. Messages never contain secrets, tokens or row data."""


class DisallowedRequestError(BisTrackError):
    """A request outside the read-only allowlist was attempted (no network call made)."""


class BisTrackHTTPError(BisTrackError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class AuthError(BisTrackHTTPError):
    """Authentication failed. .status holds the HTTP status (None if no response)."""


class IncompletePullError(BisTrackError):
    """A SmartView pull did not return every row (short page, cut-off or invalid response)."""


class PullTooLargeError(BisTrackError):
    """TotalCount is over max_rows; raised before any further page is fetched."""


class SmartViewResult:
    """A complete SmartView pull: columns (names), rows (lists of str), counts."""

    def __init__(self, smartview_id, columns, rows, total_count, pages, seconds):
        self.smartview_id = smartview_id
        self.columns = columns
        self.rows = rows
        self.total_count = total_count
        self.pages = pages
        self.seconds = seconds

    def __repr__(self):  # counts only, never data
        return (f'SmartViewResult(smartview={self.smartview_id}, rows={len(self.rows)}, '
                f'total_count={self.total_count}, pages={self.pages}, columns={len(self.columns)})')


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
        """Send one allowlisted JSON request. Returns (status, raw bytes).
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
                    try:
                        raw = resp.read()
                    except http.client.IncompleteRead:
                        raise IncompletePullError(
                            f'{label}: response body cut off (fewer bytes than Content-Length)')
                    return resp.status, raw
            except urllib.error.HTTPError as e:
                e.close()
                if 500 <= e.code < 600 and attempt == 1:
                    last = BisTrackHTTPError(f'{label}: HTTP {e.code}', e.code)
                    continue
                if 500 <= e.code < 600:
                    raise BisTrackHTTPError(f'{label}: HTTP {e.code} (after 1 retry)', e.code) from None
                raise BisTrackHTTPError(f'{label}: HTTP {e.code}', e.code) from None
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
            raise BisTrackHTTPError(f'{str(last)} (after 1 retry)', last.status)
        raise BisTrackHTTPError(f'{label}: timed out after {self.timeout}s (after 1 retry)')

    # ---- authentication --------------------------------------------------

    def _auth(self, path, body, label):
        try:
            status, raw = self._request('POST', path, body, label=label)
        except AuthError:
            raise
        except BisTrackHTTPError as e:
            raise AuthError(f'{label} failed: {e}', e.status) from None
        except IncompletePullError:
            raise AuthError(f'{label} failed: response cut off', None) from None
        try:
            payload = json.loads(raw.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            raise AuthError(f'{label} failed: HTTP {status}, response is not JSON', status) from None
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
        """Fetch every page of a SmartView. Returns a SmartViewResult with
        len(rows) == TotalCount, or raises. Never returns partial data."""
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
        rows = []
        total = None
        page = 0
        max_pages = max_rows // page_size + 2

        def incomplete(reason):
            got = len(rows)
            return IncompletePullError(
                f'SmartView {sv}: incomplete pull, no data returned: {reason} '
                f'(expected TotalCount {total}, rows received {got}, page {page})')

        while True:
            page += 1
            if page > max_pages:
                raise incomplete('more pages than TotalCount allows')
            body = {'SmartViewID': sv, 'SmartViewFilters': sv_filters,
                    'PagingParameters': {'PageNumber': page, 'PageSize': page_size}}
            try:
                status, raw = self._request('POST', '/api/businessintelligence/smartview', body,
                                            label=f'SmartView {sv} page {page}')
            except IncompletePullError as e:
                raise incomplete(str(e)) from None
            try:
                payload = json.loads(raw.decode('utf-8'))
            except (ValueError, UnicodeDecodeError):
                raise incomplete('response is cut off or not valid JSON') from None
            if not isinstance(payload, dict):
                raise incomplete('response is not a JSON object')
            tc = payload.get('TotalCount')
            if isinstance(tc, bool) or not isinstance(tc, int) or tc < 0:
                raise incomplete('TotalCount missing or invalid')
            if total is None:
                total = tc
                if total > max_rows:
                    raise PullTooLargeError(
                        f'SmartView {sv}: TotalCount {total} is over max_rows {max_rows}; '
                        f'stopped after page 1, no data returned')
            elif tc != total:
                raise incomplete(f'TotalCount changed between pages (now {tc})')
            headers = payload.get('ColumnHeaders')
            page_rows = payload.get('Rows')
            if not isinstance(headers, list) or not isinstance(page_rows, list):
                raise incomplete('ColumnHeaders or Rows missing')
            try:
                hdr = sorted(((int(h['ColumnNumber']), str(h.get('ColumnName') or ''))
                              for h in headers), key=lambda x: x[0])
            except (TypeError, KeyError, ValueError):
                raise incomplete('ColumnHeaders malformed') from None
            if columns is None:
                columns = [name for _, name in hdr]
                col_numbers = [n for n, _ in hdr]
                index = {n: i for i, n in enumerate(col_numbers)}
            elif [n for n, _ in hdr] != col_numbers or [name for _, name in hdr] != columns:
                raise incomplete('ColumnHeaders changed between pages')
            for r in page_rows:
                cells = r.get('ColumnData') if isinstance(r, dict) else None
                if not isinstance(cells, list):
                    raise incomplete('a row has no ColumnData')
                out = [''] * len(columns)
                for c in cells:
                    try:
                        i = index[int(c['ColumnNumber'])]
                    except (TypeError, KeyError, ValueError):
                        raise incomplete('a row has a cell outside ColumnHeaders') from None
                    v = c.get('Value')
                    out[i] = '' if v is None else str(v)
                rows.append(out)
            if len(rows) > total:
                raise incomplete('more rows than TotalCount')
            if len(rows) == total:
                break
            if len(page_rows) < page_size:
                raise incomplete(f'short page ({len(page_rows)} rows, page size {page_size}) '
                                 f'before TotalCount was reached')
        return SmartViewResult(sv, columns, rows, total, page, round(time.monotonic() - started, 2))
