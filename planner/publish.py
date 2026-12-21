"""Payloads for the nightly planner publish (PR #32, 2026-12-18).

Turns one planner build (scripts/build_order_sheets.py run_pipeline(): the
PR #31 standalone pipeline) into rows for the tables of
supabase/migrations/20261218000000_planner_publish.sql:

    build_minmax_rows(run_id, minmax_records)      -> public.planner_minmax_rows
    build_order_lines(run_id, sheets_or_lines)     -> public.planner_order_lines
    build_sheet_artifacts(run_id, run_date, dir)   -> public.planner_sheet_artifacts
    validate_publish_payload(minmax, lines, files) -> counts, or PublishError

and resolves the engine config (--engine-config FILE or the environment
variable PLANNER_ENGINE_CONFIG_JSON; its contents are never logged).

Pure functions, no network. The network side is scripts/nightly_publish.py.
Error messages hold counts and column names only, never values (no item
codes, names, quantities or dollars), so they are safe to print and to store
in planner_run.note.
"""
import hashlib
import json
import math
import os

from . import planner_minmax as PM

BUCKET = 'planner-sheets'
SECTIONS = ('ready_po', 'ready_transfer', 'check', 'hold')
ARTIFACT_TYPES = ('buyer_xlsx', 'summary_html', 'planner_data_json')
ENGINE_MODES = ('standalone_config', 'standalone_rules')
ENGINE_CONFIG_ENV = 'PLANNER_ENGINE_CONFIG_JSON'

# Column -> required (not null). Matches the migration exactly.
MINMAX_COLUMNS = {
    'run_id': True, 'yard': True, 'item_code': True, 'min_qty': False, 'max_qty': False,
    'stocked': False, 'is_synthetic_hub': True, 'category': False, 'hub_group': False,
    'abc_class': False, 'unit_cost': False, 'sold_12m': False, 'lead_time_days': False,
    'details': True}
ORDER_LINE_COLUMNS = {
    'run_id': True, 'line_num': True, 'yard': True, 'section': True, 'buyer_sheet': False,
    'supplier_code': False, 'item_code': True, 'on_hand': False, 'allocated': False,
    'on_order': False, 'transfers_in': False, 'transfers_out': False, 'suggested_qty': False,
    'unit_cost': False, 'ext_cost': False, 'applied_rules': True, 'flags': True,
    'explanation': True}
ARTIFACT_COLUMNS = {
    'run_id': True, 'file_name': True, 'artifact_type': True, 'buyer_sheet': False,
    'storage_bucket': True, 'storage_path': True, 'byte_size': True, 'sha256': False}
PRIMARY_KEYS = {
    'planner_minmax_rows': ('run_id', 'yard', 'item_code'),
    'planner_order_lines': ('run_id', 'line_num'),
    'planner_sheet_artifacts': ('run_id', 'file_name'),
}
CONTENT_TYPES = {
    'buyer_xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'summary_html': 'text/html; charset=utf-8',
    'planner_data_json': 'application/json',
}


class PublishError(ValueError):
    """A payload or config problem. The message never quotes a value."""


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _num(v):
    """A finite number, or None (NaN, blanks and text are not numbers)."""
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return int(f) if f.is_integer() and isinstance(v, int) else f


def _text(v):
    s = '' if v is None else str(v).strip()
    return s or None


def _json_safe(v):
    """Plain JSON (NaN / inf become null, unknown objects become text)."""
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, dict):
        return {str(k): _json_safe(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [_json_safe(x) for x in v]
    if v is None or isinstance(v, (str, int, bool)):
        return v
    return str(v)


def _strs(*lists):
    out = []
    for ls in lists:
        for x in ls or ():
            s = _text(x)
            if s and s not in out:
                out.append(s)
    return out


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


# ---------------------------------------------------------------------------
# planner_minmax_rows
# ---------------------------------------------------------------------------

def demand_series(v):
    """The monthly demand series for details['m'] (sparklines), or None.

    v: the PlannerRow 'm' list (monthly units, oldest first). Values are
    rounded to 2 decimals and whole numbers become ints (compact JSON). None
    when there is no usable series: not a list, fewer than 2 values, any value
    that is not a finite number (bools included), or all zeros (no history),
    so the dashboard shows its flat "no series" mark instead."""
    if not isinstance(v, (list, tuple)) or len(v) < 2:
        return None
    out = []
    for x in v:
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
            return None
        x = round(float(x), 2)
        out.append(int(x) if x.is_integer() else x)
    if not any(out):
        return None
    return out


def sold_12m_index(rows):
    """{(yard, CODE): sold_12m} from the inputs' sales_12m dataset rows."""
    out = {}
    for r in rows or ():
        out[(str(r.get('yard') or '').strip(), PM.code_key(r.get('item')))] = r.get('sold_12m')
    return out


def _minmax_records(minmax_records):
    if isinstance(minmax_records, dict):
        return list(minmax_records.values())
    return list(minmax_records or ())


def build_minmax_rows(run_id, minmax_records, sold_12m=None):
    """Rows for public.planner_minmax_rows.

    minmax_records: planner_minmax.compute() output ({(yard, CODE): PlannerRow}),
    or any iterable of PlannerRow-like objects or dicts with yard, code (or
    item_code), min, max, stock, abc, syn, category, hub_group, uc, Lm, ...
    sold_12m: optional {(yard, CODE): qty} (sold_12m_index()).
    details['m'] is the record's monthly series ('m', PR #34) through
    demand_series(), left out when there is none.
    One row per (run_id, yard, item_code), item_code upper-cased as the
    planner keys it. An exact repeat is dropped; two different records for one
    key raise PublishError (rule 11: never pick one)."""
    rows, seen = [], {}
    sold_12m = sold_12m or {}
    for p in _minmax_records(minmax_records):
        yard = _text(_get(p, 'yard'))
        code = _get(p, 'code', _get(p, 'item_code'))
        item = PM.code_key(code) if code is not None else ''
        if not yard or not item:
            raise PublishError('planner_minmax_rows: a min/max record has no yard or item code')
        dups = _get(p, 'dups') or []
        details = {k: _get(p, k) for k in ('role', 'hub', 'g', 'lg', 'dwF', 'ss', 'lot',
                                            'pack_set', 'pack_unit')}
        details = {k: v for k, v in _json_safe(details).items() if v not in (None, '')}
        if dups:
            details['duplicate_page_rows'] = len(dups)
        series = demand_series(_get(p, 'm'))
        if series is not None:
            details['m'] = series
        row = {
            'run_id': run_id, 'yard': yard, 'item_code': item,
            'min_qty': _num(_get(p, 'min', _get(p, 'min_qty'))),
            'max_qty': _num(_get(p, 'max', _get(p, 'max_qty'))),
            'stocked': None if _get(p, 'stock', _get(p, 'stocked')) is None
            else bool(_get(p, 'stock', _get(p, 'stocked'))),
            'is_synthetic_hub': bool(_get(p, 'syn', _get(p, 'is_synthetic_hub', False))),
            'category': _text(_get(p, 'category')),
            'hub_group': _text(_get(p, 'hub_group')),
            'abc_class': _text(_get(p, 'abc', _get(p, 'abc_class'))),
            'unit_cost': _num(_get(p, 'uc', _get(p, 'unit_cost'))),
            'sold_12m': _num(sold_12m.get((yard, item), _get(p, 'sold_12m'))),
            'lead_time_days': _num(_get(p, 'Lm', _get(p, 'lead_time_days'))),
            'details': _json_safe(details),
        }
        key = (run_id, yard, item)
        if key in seen:
            if seen[key] != row:
                raise PublishError('planner_minmax_rows: two different min/max records for one '
                                   'yard and item (left for review, not published)')
            continue
        seen[key] = row
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# planner_order_lines
# ---------------------------------------------------------------------------

def _sheet_lines(sheets_or_lines):
    """Yield (buyer_sheet, line) from an OrderSheets result, BuyerSheets,
    (buyer_sheet, line) pairs or bare lines."""
    if hasattr(sheets_or_lines, 'sheets'):
        sheets_or_lines = sheets_or_lines.sheets
    for x in sheets_or_lines or ():
        if hasattr(x, 'lines') and callable(x.lines):
            for ln in x.lines():
                yield x.key, ln
        elif isinstance(x, tuple) and len(x) == 2:
            yield x
        else:
            yield None, x


def section_for(line):
    """ready_po / ready_transfer / check / hold for one buyer-sheet line
    (same split as planner/order_sheets.py sheet_counts())."""
    s = line.suggestion or {}
    if line.in_check:
        return 'check'
    if getattr(line, 'on_hold', False) or s.get('status') == 'hold':
        return 'hold'   # under a vendor minimum (Max 2026-12-21), never a ready PO
    return 'ready_transfer' if line.kind == 'transfer' else 'ready_po'


def build_order_lines(run_id, sheets_or_lines):
    """Rows for public.planner_order_lines, line_num 1, 2, 3, ... in sheet order.

    sheets_or_lines: planner.order_sheets.OrderSheets, a list of BuyerSheet,
    (buyer_sheet, OrderLine) pairs, or OrderLine objects."""
    rows = []
    for buyer_sheet, ln in _sheet_lines(sheets_or_lines):
        s = ln.suggestion or {}
        f = s.get('figures') or {}
        rt = ln.route
        explanation = {
            'kind': ln.kind, 'tab': rt.tab, 'from_yard': rt.from_yard or None,
            'rides_hub': rt.rides_hub or None, 'status': s.get('status'),
            'min': ln.min, 'max': ln.max, 'days_left': ln.days_left, 'pack': ln.pack,
            'hub_on_hand': ln.hub_on_hand, 'category': ln.category or None,
            'line_category': ln.line_category or None, 'seller': ln.seller or None,
            'vendor_rule': ln.vendor_rule or None, 'description': ln.description or None,
            'check_reasons': list(ln.check_reasons),
            'hold_reasons': list(getattr(ln, 'hold_reasons', None) or []),
            'reasons': list(s.get('reasons') or []),
            'open': list(s.get('open') or []), 'decisions': list(s.get('decisions') or []),
            'route_notes': list(rt.notes), 'position': f.get('position'),
        }
        rows.append({
            'run_id': run_id, 'line_num': len(rows) + 1,
            'yard': _text(ln.yard), 'section': section_for(ln),
            'buyer_sheet': _text(buyer_sheet), 'supplier_code': _text(ln.raw_vendor),
            'item_code': _text(ln.item),
            'on_hand': _num(f.get('on_hand', ln.on_hand)), 'allocated': _num(f.get('allocated')),
            'on_order': _num(f.get('on_order')), 'transfers_in': _num(f.get('transfers_in')),
            'transfers_out': _num(f.get('transfers_out')), 'suggested_qty': _num(ln.suggested),
            'unit_cost': _num(ln.unit_cost), 'ext_cost': _num(ln.line_amount),
            'applied_rules': _strs(rt.rule_ids, s.get('rule_ids')),
            'flags': _strs(ln.review, ln.item_flags, s.get('flags')),
            'explanation': _json_safe({k: v for k, v in explanation.items()
                                       if v not in (None, '', [])}),
        })
    return rows


# ---------------------------------------------------------------------------
# planner_sheet_artifacts
# ---------------------------------------------------------------------------

def artifact_type(file_name):
    """The artifact type of a built file, or None (not published)."""
    if file_name.endswith('.xlsx'):
        return 'buyer_xlsx'
    if file_name.startswith('order_summary_') and file_name.endswith('.html'):
        return 'summary_html'
    if file_name.startswith('planner_data_') and file_name.endswith('.json'):
        return 'planner_data_json'
    return None


def storage_path(run_date, run_id, file_name):
    return f'{run_date}/{run_id}/{file_name}'


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 16), b''):
            h.update(chunk)
    return h.hexdigest()


def build_sheet_artifacts(run_id, run_date, out_dir, bucket=BUCKET, sheet_keys=None):
    """Rows for public.planner_sheet_artifacts: every .xlsx (buyer_xlsx), the
    order_summary_*.html page (summary_html) and planner_data_*.json
    (planner_data_json) in out_dir, sorted by name. Anything else (for example
    planner_engine_config.json) is not published. sheet_keys: optional
    {file_name: buyer sheet key} for buyer_sheet."""
    rows = []
    for name in sorted(os.listdir(out_dir)):
        path = os.path.join(out_dir, name)
        kind = artifact_type(name)
        if kind is None or not os.path.isfile(path):
            continue
        rows.append({
            'run_id': run_id, 'file_name': name, 'artifact_type': kind,
            'buyer_sheet': (sheet_keys or {}).get(name) if kind == 'buyer_xlsx' else None,
            'storage_bucket': bucket, 'storage_path': storage_path(run_date, run_id, name),
            'byte_size': os.path.getsize(path), 'sha256': _sha256(path)})
    return rows


def sheet_keys(result, run_date):
    """{xlsx file name: buyer sheet key} for an OrderSheets result."""
    from .order_sheets import file_name
    return {file_name(bs, run_date): bs.key for bs in getattr(result, 'sheets', ())}


# ---------------------------------------------------------------------------
# Validation and counts
# ---------------------------------------------------------------------------

def _check_rows(table, rows, columns, problems):
    for i, r in enumerate(rows):
        if not isinstance(r, dict):
            problems.append(f'{table}: row {i + 1} is not an object')
            continue
        extra = sorted(set(r) - set(columns))
        if extra:
            problems.append(f'{table}: unknown column(s) {", ".join(extra)}')
        for col, required in columns.items():
            if required and r.get(col) in (None, ''):
                problems.append(f'{table}: row {i + 1} has no {col}')
        if not isinstance(r.get('run_id'), int) or isinstance(r.get('run_id'), bool) \
                or r.get('run_id', -1) < 0:
            problems.append(f'{table}: row {i + 1} run_id is not a non-negative integer')
    pk = PRIMARY_KEYS[table]
    keys = [tuple(r.get(c) for c in pk) for r in rows if isinstance(r, dict)]
    dups = len(keys) - len(set(keys))
    if dups:
        problems.append(f'{table}: {dups} duplicate primary key(s) ({", ".join(pk)})')


def validate_publish_payload(minmax_rows, order_lines, artifacts):
    """Check the three payloads against the migration: columns, required
    values, enum values, non-negative counts and primary key uniqueness.
    Returns summary_counts(); raises PublishError listing every problem
    (column names and counts only)."""
    problems = []
    _check_rows('planner_minmax_rows', minmax_rows, MINMAX_COLUMNS, problems)
    _check_rows('planner_order_lines', order_lines, ORDER_LINE_COLUMNS, problems)
    _check_rows('planner_sheet_artifacts', artifacts, ARTIFACT_COLUMNS, problems)
    bad = sum(1 for r in order_lines if isinstance(r, dict) and r.get('section') not in SECTIONS)
    if bad:
        problems.append(f'planner_order_lines: {bad} row(s) with a section not allowed')
    bad = sum(1 for r in order_lines if isinstance(r, dict)
              and (not isinstance(r.get('line_num'), int) or r.get('line_num') < 1))
    if bad:
        problems.append(f'planner_order_lines: {bad} row(s) with line_num not a positive integer')
    for col in ('applied_rules', 'flags'):
        bad = sum(1 for r in order_lines if isinstance(r, dict)
                  and (not isinstance(r.get(col), list)
                       or not all(isinstance(x, str) for x in r[col])))
        if bad:
            problems.append(f'planner_order_lines: {bad} row(s) with {col} not a list of text')
    for table, rows, col in (('planner_minmax_rows', minmax_rows, 'details'),
                             ('planner_order_lines', order_lines, 'explanation')):
        bad = sum(1 for r in rows if isinstance(r, dict) and not isinstance(r.get(col), dict))
        if bad:
            problems.append(f'{table}: {bad} row(s) with {col} not an object')
    bad = sum(1 for r in artifacts if isinstance(r, dict) and r.get('artifact_type') not in ARTIFACT_TYPES)
    if bad:
        problems.append(f'planner_sheet_artifacts: {bad} row(s) with an artifact_type not allowed')
    bad = sum(1 for r in artifacts if isinstance(r, dict)
              and (not isinstance(r.get('byte_size'), int) or r.get('byte_size') < 0))
    if bad:
        problems.append(f'planner_sheet_artifacts: {bad} row(s) with byte_size not a '
                        f'non-negative integer')
    run_ids = {r.get('run_id') for rows in (minmax_rows, order_lines, artifacts)
               for r in rows if isinstance(r, dict)}
    if len(run_ids) > 1:
        problems.append(f'payload holds {len(run_ids)} different run_id values')
    if problems:
        raise PublishError('payload not valid: ' + '; '.join(problems))
    return summary_counts(minmax_rows, order_lines, artifacts)


def blocked_sections(result):
    """(blocked sections, sheets with one) of an OrderSheets result: sections
    where a check BLOCKed (planner/order_sheets.py moves their lines to "Check
    before ordering"). Counts only. A run with any is never published as
    passed (Max 2026-12-21)."""
    sheets = [bs for bs in getattr(result, 'sheets', None) or ()
              if any(sec.get('blocked') for sec in getattr(bs, 'sections', ()) or ())]
    n = sum(1 for bs in sheets for sec in bs.sections if sec.get('blocked'))
    return n, len(sheets)


def blocked_note(n_sections, n_sheets):
    """planner_run.note for a blocked run (counts only)."""
    return (f'blocked: {n_sections} section(s) on {n_sheets} sheet(s) failed a blocking check; '
            f'rows and files written for review, not marked passed')


def summary_counts(minmax_rows, order_lines, artifacts):
    """The planner_run summary columns (counts only)."""
    by = {s: 0 for s in SECTIONS}
    for r in order_lines:
        by[r['section']] = by.get(r['section'], 0) + 1
    return {'minmax_rows': len(minmax_rows), 'po_lines': by['ready_po'],
            'transfer_lines': by['ready_transfer'], 'check_lines': by['check'],
            'hold_lines': by['hold'],
            'sheet_count': sum(1 for a in artifacts if a['artifact_type'] == 'buyer_xlsx')}


# ---------------------------------------------------------------------------
# Engine config
# ---------------------------------------------------------------------------

def resolve_engine_config(path=None, env=None):
    """(config dict or None, engine_mode). --engine-config FILE wins over the
    PLANNER_ENGINE_CONFIG_JSON environment variable; neither: (None,
    'standalone_rules'). The JSON is parsed in memory and checked with
    planner_minmax.validate_engine_config(); errors say what kind of problem,
    never the contents."""
    env = env or {}
    raw = env.get(ENGINE_CONFIG_ENV) or ''
    try:
        if path:
            cfg = PM.load_engine_config(path)
        elif raw.strip():
            cfg = PM.validate_engine_config(json.loads(raw))
        else:
            return None, 'standalone_rules'
    except (ValueError, OSError) as e:   # PlannerPageError and JSONDecodeError are ValueErrors
        src = 'file' if path else ENGINE_CONFIG_ENV
        raise PublishError(f'engine config ({src}) not usable: {type(e).__name__}') from None
    return cfg, 'standalone_config'
