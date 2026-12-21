"""Sheet builder: run every applicable pre-draft check on one sheet.

A sheet (vendor order, transfer or hub sheet) is a list of DraftLine rows
plus, optionally, the draft email. build_sheet() runs every check in
planner/checks.py that applies to the sheet type (CHECKS below, the one
table that says which check runs where), and returns a SheetResult:

- Any BLOCK finding from any check: no draft (result.draft is None,
  result.blocked is True, result.blocks lists every block). CLAUDE.md rule 10.
- FLAG findings go in the review column of the line they are about
  (DraftLine.review); flags about no single line go in result.review.
- Same input, same output: lines and data rows are sorted before use, and
  nothing reads the clock, the network or a random source (error 10).

What the builder does NOT do (open items, STATUS.md "Sheet builder"):
- It does not set order quantities. Lines come in from the caller. With
  build_sheet(..., suggest=True) each line also gets a suggested quantity
  from planner/suggest.py beside the buyer's qty (a review flag when they
  differ or there is no number); qty itself is never changed.
- It does not guess. Input data that is missing (a SmartView not loaded or
  empty, the customer PO list not given) means the checks that
  need it are not run, and every line they would cover is FLAGged "not
  checked" with the reason. Rows that are pending stay flagged.
- It does not apply sales-history merges (history_merges.csv) itself. The
  caller can (apply_history_merges() below; planner/order_sheets.py does, so
  the order sheets read merged 12-month sales). Where 12-month sales are used,
  lines whose items have a merge are flagged: applied (with the old code's
  number) or not applied; HM0002 and HM0003 are undecided
  (docs/pending-answers.md), never applied, and flagged as such.
- It never calls BisTrack or Supabase. inputs_from_staging() is a pure
  function over rows someone else already fetched.

The check functions are called unchanged; small adapters turn DraftLines into
each check's own input shape.
"""
import copy
import json
from dataclasses import asdict, dataclass, field

from . import checks as C
from . import history as H
from . import rules as R

VENDOR_ORDER = 'vendor_order'
TRANSFER = 'transfer'
HUB = 'hub'
SHEET_TYPES = (VENDOR_ORDER, TRANSFER, HUB)
ALL_SHEETS = SHEET_TYPES

GJ_HUB = 'Grand Junction'
# Undecided history merges (docs/pending-answers.md, "Open, recorded here only").
UNDECIDED_MERGES = H.UNDECIDED_MERGES


# ---------------------------------------------------------------------------
# Input data: datasets and where each comes from
# ---------------------------------------------------------------------------

# dataset -> (source, row shape). The builder reads only these keys.
DATASETS = {
    'stock': ('SV 894 (Item by Yard Summary)', "{'yard', 'item', 'on_hand', 'allocated'}"),
    'setup': ('SV 893 (MinMax Setup Check by Yard)', "{'yard', 'item', 'stocked', 'min', 'max'}"),
    'open_pos': ('SV 846 (Open PO Lines)', "{'po', 'yard', 'item', 'qty'}"),
    'open_sos': ('SV 847 (Open Sales Orders)', "{'so', 'yard', 'item', 'qty'}"),
    'open_transfers': ('SV 837 (open transfers)', "{'transfer', 'item', 'from', 'to', 'qty'}"),
    'receipt_costs': ('SV 866 (Receipt Cost History)',
                      "{'yard', 'item', 'po', 'receipt', 'receipt_date', 'qty_received'} "
                      '(no check reads them yet)'),
    'sales_12m': ('SV 894 (Item by Yard Summary, Qty Sold 12M)', "{'yard', 'item', 'sold_12m'}"),
    # Source: SV 908 Customer PO = Y lines (staging input, 2026-12-17;
    # customer_po_lines_from_sv908) or a list given in a fixture. The source
    # text is kept as it was so inputs without 908 give exactly the same output.
    'customer_po_lines': ("buyer-maintained customer PO list (error 4)",
                          "{'po', 'yard', 'item', 'qty'} (+ SV 908: 'source', 'reason', "
                          "'linked_type', 'saved', 'qty_in_po_unit', 'keep_on_order')"),
    'planner_minmax': ("planner.html min/max (planner/planner_minmax.py; RULES.md 1.6)",
                       "{'yard', 'item', 'min', 'max', 'stock', 'source', 'figures'?}"),
    # Open vendor stock POs with their supplier (Max 2026-12-21): SV 846 rows
    # that carry a Supplier column, plus SV 908 Customer PO = N lines when 908
    # has one (open_stock_pos_from_staging). Notes only: never changes a number.
    'open_stock_pos': ('SV 846 / SV 908 open stock POs with supplier',
                       "{'po', 'yard', 'item', 'supplier', 'source'}"),
}
# Optional datasets: absent means "not given" (not listed as missing), and the
# builder behaves exactly as it did before they existed.
OPTIONAL = ('planner_minmax', 'open_stock_pos')
# An empty list from a SmartView means the pull is missing (a passed night
# never has an empty view). An empty customer PO list is a real answer: none.
EMPTY_ALLOWED = ('customer_po_lines', 'planner_minmax', 'open_stock_pos')

# How staging rows (bistrack_sv<ID>.data, keyed by BisTrack header) map to
# datasets. Headers for 893 and 837 are the ones recorded in
# supabase/migrations/20261212000000_nightly_load.sql; 894, 846, 847 and 866
# are the headers the live read-only probe returned (2026-12-15). SV 845 is
# not loaded nightly, so 12-month sales come from 894's 'Qty Sold 12M'.
# Keys ending in _code are BisTrack yard codes (yards.csv yard_code); the key
# 'branch_id' is a BisTrack Branch ID (yards.csv branch_id). Never use the
# 'Branch' name column as a yard. A map of None leaves the dataset missing.
SV_COLUMNS = {
    893: (('setup', {'yard_code': 'Branch Code', 'item': 'Product Code', 'stocked': 'Stocked',
                     'min': 'StockLevelMin', 'max': 'StockLevelMax'}),),
    837: (('open_transfers', {'transfer': 'Transfer Number', 'item': 'Product Code',
                              'from_code': 'From Branch Code', 'to_code': 'To Branch Code',
                              'qty': 'Qty'}),),
    894: (('stock', {'yard_code': 'Branch Code', 'item': 'Product Code', 'on_hand': 'On Hand',
                     'allocated': 'Allocated'}),
          ('sales_12m', {'yard_code': 'Branch Code', 'item': 'Product Code',
                         'sold_12m': 'Qty Sold 12M'})),
    846: (('open_pos', {'po': 'PO Number', 'branch_id': 'Branch ID', 'item': 'Product Code',
                        'qty': 'Stock Qty Outstanding'}),),
    847: (('open_sos', {'so': 'Order Number', 'branch_id': 'Branch ID', 'item': 'Product Code',
                        'qty': 'Qty Outstanding'}),),
    866: (('receipt_costs', {'yard_code': 'Branch Code', 'item': 'Product Code', 'po': 'PO Number',
                             'receipt': 'Receipt Number', 'receipt_date': 'Receipt Date',
                             'qty_received': 'Qty Received (Stock UOM)'}),),
}
_NUMERIC = ('on_hand', 'allocated', 'min', 'max', 'qty', 'sold_12m', 'qty_received')


@dataclass
class SheetInputs:
    datasets: dict                         # dataset -> list of rows (present ones only)
    missing: dict = field(default_factory=dict)   # dataset -> why it is missing
    source: str = ''
    refusal: str = ''                      # set: the planner must not run (no good night)
    notes: list = field(default_factory=list)     # loader warnings, shown as sheet flags
    counts: dict = field(default_factory=dict)    # loader counts (e.g. 'sv908'); counts only

    def has(self, name):
        return name in self.datasets


def _finish_inputs(datasets, source, notes=None, refusal='', reasons=None, counts=None):
    present, missing = {}, {}
    for name, (src, _shape) in DATASETS.items():
        rows = datasets.get(name)
        if rows is None and name in OPTIONAL:
            continue
        if rows is None:
            missing[name] = f'{src}: {(reasons or {}).get(name, "not loaded")}'
        elif not rows and name not in EMPTY_ALLOWED:
            missing[name] = f'{src}: empty'
        else:
            present[name] = sorted((dict(r) for r in rows),
                                   key=lambda r: json.dumps(r, sort_keys=True, default=str))
    return SheetInputs(present, missing, source, refusal, list(notes or []), dict(counts or {}))


def inputs_from_fixture(data):
    """Inputs from a saved fixture: {'source', 'datasets': {name: rows or null}}.
    Rows are already in the dataset shapes above (DATASETS)."""
    return _finish_inputs(data.get('datasets') or {}, data.get('source', 'fixture'))


def add_dataset(inputs, name, rows):
    """A copy of inputs with one more dataset (for example the optional
    planner_minmax rows), sorted the same way as the loaded ones."""
    if name not in DATASETS:
        raise ValueError(f'unknown dataset {name!r}')
    datasets = dict(inputs.datasets)
    datasets[name] = sorted((dict(r) for r in rows),
                            key=lambda r: json.dumps(r, sort_keys=True, default=str))
    missing = {k: v for k, v in inputs.missing.items() if k != name}
    return SheetInputs(datasets, missing, inputs.source, inputs.refusal, list(inputs.notes),
                       dict(inputs.counts))


def apply_history_merges(inputs, rules):
    """SheetInputs with the active, decided history merges (planner/history.py;
    UNDECIDED_MERGES left out) applied to 'sales_12m': each old code's
    12-month sales at a yard are added to its new code's row there. Pure:
    returns (new inputs, counts). No sales_12m: unchanged. Counts only."""
    counts = {'merge_rules': 0, 'conflicts': 0}
    mm = H.build(rules.get('history_merges', []), exclude=UNDECIDED_MERGES)
    counts['merge_rules'] = len(mm.global_map) + len(mm.yard_map)
    counts['conflicts'] = len(mm.conflicts)
    if not inputs.has('sales_12m'):
        return inputs, counts
    rows, c = H.apply_to_sales_12m(inputs.datasets['sales_12m'], mm)
    counts.update(c)
    datasets = dict(inputs.datasets)
    datasets['sales_12m'] = rows
    return SheetInputs(datasets, dict(inputs.missing), inputs.source, inputs.refusal,
                       list(inputs.notes), dict(inputs.counts)), counts


def inputs_from_staging(latest_good_night, staging, yards, column_maps=None, load_log=None):
    """Inputs from already-fetched Supabase rows (no network here).

    latest_good_night: rows of the public.latest_good_night view (0 or 1).
    No row means the latest night did not pass: the planner refuses to run
    (migration 20261212000000 rule) and never falls back to an older night.
    staging: {smartview_id: rows of bistrack_sv<ID>} with night_id, row_num,
    data (a dict keyed by BisTrack header). Rows of other nights are ignored.
    yards: rows of rules/yards.csv (yard_code or branch_id -> yard).
    column_maps: optional {smartview_id: ((dataset, {key: header}), ...)} to
    replace SV_COLUMNS entries (for example if a view's headers change).
    load_log: rows of public.load_log (optional). Needed only for the
    optional views (907, 908): their rows are used only when that night's
    load_log row passed with the same row count (optional_view_rows).

    SV 908 (open customer PO lines, optional): when usable, its Customer PO = Y
    lines become the customer_po_lines dataset (customer_po_lines_from_sv908).
    No 908 rows for the night: customer_po_lines stays missing, exactly as
    before 908 existed (suggest gives "customer PO list not given")."""
    maps = dict(SV_COLUMNS)
    maps.update(column_maps or {})
    if len(latest_good_night) != 1 or latest_good_night[0].get('status') != 'passed':
        why = ('latest_good_night is empty: the latest nightly load did not pass'
               if not latest_good_night else 'latest_good_night did not return one passed night')
        return _finish_inputs({}, 'supabase', refusal=f'{why}; the planner refuses to run')
    night = latest_good_night[0]['id']
    active = [y for y in yards if R.is_active(y)]
    yard_by_code = {str(y['yard_code']).strip(): y['yard'] for y in active}
    yard_by_branch = {_branch_key(y.get('branch_id')): y['yard'] for y in active
                      if _branch_key(y.get('branch_id'))}
    datasets, notes, reasons = {}, [], {}
    for sv in sorted(maps):
        rows = sorted((r for r in (staging.get(sv) or []) if r.get('night_id') == night),
                      key=lambda r: r.get('row_num', 0))
        for dataset, columns in maps[sv]:
            if columns is None:
                reasons[dataset] = f'SV {sv} has no column map'
                continue
            if not rows:
                datasets.setdefault(dataset, [])
                continue
            out = datasets.setdefault(dataset, [])
            for r in rows:
                rec = _map_row(r.get('data') or {}, columns, yard_by_code, yard_by_branch,
                               sv, r.get('row_num'), notes)
                if rec is not None:
                    out.append(rec)
    counts = {}
    rows908 = optional_view_rows(SV908, staging, night, load_log, notes)
    stock_pos = open_stock_pos_from_staging(
        sorted((r for r in _staging_rows(staging, 846) if r.get('night_id') == night),
               key=lambda r: r.get('row_num', 0)), rows908, yards)
    if stock_pos is not None:
        datasets['open_stock_pos'] = stock_pos
    if rows908 is not None:
        lines, c908, why = customer_po_lines_from_sv908(rows908, yards)
        counts['sv908'] = c908
        if why:
            reasons['customer_po_lines'] = why
            notes.append(f'customer PO list not loaded: {why}')
        else:
            datasets['customer_po_lines'] = lines
            if datasets.get('open_pos'):
                c908.update(sv908_match_counts(lines, datasets['open_pos']))
    return _finish_inputs(datasets, f'supabase night {night}', notes, reasons=reasons,
                          counts=counts)


# ---------------------------------------------------------------------------
# Optional SmartViews (907, 908): used only when their load passed that night
# ---------------------------------------------------------------------------

# Open vendor stock POs (Max 2026-12-21): which yard already has an open stock
# PO with a supplier. Optional headers: rows of a view without a Supplier
# column give nothing (the dataset is left out, never guessed).
OPEN_PO_SUPPLIER = 'Supplier'
OPEN_PO_STATUS = 'PO Status'
OPEN_PO_TYPE = 'PO Type'
# PO statuses that are not open (anything else counts as open).
OPEN_PO_CLOSED_STATUSES = ('complete', 'completed', 'closed', 'cancelled', 'canceled', 'received')
# PO types that are vendor stock orders (a row with no PO Type column counts).
OPEN_PO_STOCK_TYPES = ('stock', 'stock call off')


def _open_stock_po(d, yard, source):
    supplier = str(d.get(OPEN_PO_SUPPLIER) or '').strip()
    po = str(d.get('PO Number') or '').strip()
    item = str(d.get('Product Code') or '').strip()
    if not supplier or not po or _is_saved_po(po) or yard is None:
        return None
    status = str(d.get(OPEN_PO_STATUS) or '').strip().lower()
    if status in OPEN_PO_CLOSED_STATUSES:
        return None
    ptype = d.get(OPEN_PO_TYPE)
    if ptype is not None and str(ptype).strip().lower() not in OPEN_PO_STOCK_TYPES:
        return None
    return {'po': po, 'yard': yard, 'item': item, 'supplier': supplier, 'source': source}


def open_stock_pos_from_staging(rows846, rows908, yards):
    """Open vendor stock POs with their supplier: SV 846 rows (Branch ID) and
    SV 908 Customer PO = N rows (Branch ID, else Branch Code), one row per
    (po, yard, item). Rows with no Supplier, no PO number (or a Saved PO 0), a
    closed status or a non-stock PO Type are left out. None when neither view
    has a Supplier column (the dataset stays not given)."""
    active = [y for y in yards if R.is_active(y)]
    by_branch = {_branch_key(y.get('branch_id')): y['yard'] for y in active
                 if _branch_key(y.get('branch_id'))}
    by_code = {str(y['yard_code']).strip(): y['yard'] for y in active}
    seen, out, any_supplier = set(), [], False
    for sv, rows in ((846, rows846 or []), (908, rows908 or [])):
        for r in rows:
            d = r.get('data') or {}
            if OPEN_PO_SUPPLIER not in d:
                continue
            any_supplier = True
            if sv == 908 and _yes_no(d.get(SV908_COLUMNS['customer_po'])) is not False:
                continue
            if 'Branch ID' in d:
                yard = by_branch.get(_branch_key(d.get('Branch ID')))
            else:
                yard = by_code.get(str(d.get('Branch Code') or '').strip())
            rec = _open_stock_po(d, yard, f'SV {sv}')
            if rec is None:
                continue
            key = (rec['po'], rec['yard'], rec['item'])
            if key not in seen:
                seen.add(key)
                out.append(rec)
    return out if any_supplier else None

SV907 = 907
SV908 = 908


def _staging_rows(staging, sv):
    return (staging or {}).get(sv) or (staging or {}).get(str(sv)) or []


def optional_view_rows(sv, staging, night, load_log, notes):
    """Rows of an optional SmartView (907, 908) for `night`, sorted by row_num,
    or None when the view must be treated as missing for that night.

    The nightly load never fails a night for an optional view
    (scripts/nightly_load.py), and a failed load can leave some rows behind
    (nothing is deleted). So the rows are used only when load_log has a row for
    (night, sv) with status 'pass' and row_count equal to the rows given.
    No rows for the night: None with no note (the view is simply not loaded,
    as on every night before 2026-12-17). Rows but no passing load_log row:
    None with a note (counts only)."""
    rows = sorted((r for r in _staging_rows(staging, sv) if r.get('night_id') == night),
                  key=lambda r: r.get('row_num', 0))
    if not rows:
        return None
    logs = [lg for lg in (load_log or []) if lg.get('night_id') == night
            and str(lg.get('smartview_id')) == str(sv)]
    if not logs:
        notes.append(f'SV {sv}: {len(rows)} rows for night {night} but no load_log row for it '
                     f'given; not used (an optional view is used only when its load passed)')
        return None
    log = logs[-1]
    if log.get('status') != 'pass':
        notes.append(f'SV {sv}: load_log says the pull failed for night {night}; not used '
                     f'(treated as not loaded)')
        return None
    if log.get('row_count') != len(rows):
        notes.append(f"SV {sv}: {len(rows)} rows for night {night} but load_log row_count is "
                     f"{log.get('row_count')}; not used")
        return None
    return rows


# SV 908 "Planner - Open Customer PO Lines v1" (Hugh 2026-12-17), pulled with
# Show "A": every open Stock / Direct / Stock Call Off PO line with qty
# outstanding, and a "Customer PO" Y/N flag. The one table of headers the
# mapping reads (Hugh's names; confirm from the probe and fix here if they
# differ). Every header here is needed: if one is missing from the view, the
# customer PO list is treated as not loaded (today's behaviour), never guessed.
# 'branch_id' is tried first (yards.branch_id, like 846); 'branch_code'
# (yards.yard_code) only when the view has no Branch ID column.
SV908_COLUMNS = {
    'po': 'PO Number',
    'branch_id': 'Branch ID',
    'branch_code': 'Branch Code',
    'item': 'Product Code',
    'open_qty': 'Open Qty',                    # in the PO unit
    'open_qty_stock': 'Open Qty Stock Units',  # in the stock unit (846 'Stock Qty Outstanding')
    'linked_type': 'Linked Order Type',
    'reason': 'Customer PO Reason',
    'customer_po': 'Customer PO',              # Y / N
}
_SV908_NEEDED = ('po', 'item', 'open_qty', 'open_qty_stock', 'linked_type', 'reason',
                 'customer_po')

# Hugh's question (2026-12-17): should PO lines flagged Customer PO = Y only
# because they are linked to a TRANSFER order (stock bought at one yard for
# another yard) count as customer orders? The rules read as stock (STATUS.md
# "SmartViews 907 and 908": RULES.md 6.4, 7.9, 8.5 and 17), so the default
# keeps them in on order and flags them. Set True to exclude them like other
# customer lines. Open question for Max/Hugh until confirmed.
SV908_TRANSFER_LINKED_IS_CUSTOMER = False
# A line is "transfer-linked only" when Linked Order Type is this value and the
# reason names nothing else. Reason words that mean another reason (drop-ship,
# special-order code) keep it a customer line. Hugh's reason labels are not
# confirmed: the probe prints their counts; fix these words after it.
SV908_TRANSFER_TYPE = 'transfer'
SV908_OTHER_REASON_WORDS = ('direct', 'drop', 'special', 'zz')
SAVED_PO_UNIT_FLAG = 'Saved PO: quantity in PO unit, may differ from stock unit'
_YES = ('Y', 'YES', 'TRUE', '1')
_NO = ('N', 'NO', 'FALSE', '0', '')


def _yes_no(value):
    v = '' if value is None else str(value).strip().upper()
    if v in _YES:
        return True
    if v in _NO:
        return False
    return None


def _num_or_none(value):
    try:
        return R.number(value)
    except (ValueError, TypeError):
        return None


def _is_saved_po(po):
    """Saved POs show PO Number 0 (Hugh 2026-12-17); blank is read the same way."""
    n = _num_or_none(po)
    return str(po or '').strip() == '' or n == 0


def customer_po_lines_from_sv908(rows, yards):
    """SV 908 rows (one night, already passed optional_view_rows) to the
    customer_po_lines dataset: {'po', 'yard', 'item', 'qty'} plus, for the
    check's wording and handling, 'source' ('SV 908'), 'reason',
    'linked_type', 'saved', 'qty_in_po_unit', 'keep_on_order'.

    - Only Customer PO = Y lines are customer lines; N lines are counted.
    - Yard: Branch ID through yards.branch_id (as 846), else Branch Code
      through yards.yard_code. Unknown: row not used, counted and noted.
    - Quantity: Open Qty Stock Units (the unit SV 846 uses). When it is 0 or
      blank and Open Qty > 0 (Saved POs), Open Qty is used and the line says
      so (SAVED_PO_UNIT_FLAG). No quantity: not used, counted.
    - Saved PO (PO Number 0 or blank): every Saved PO shows 0, so the line
      gets its own key ('saved PO, SV 908 row N') and never merges with
      another Saved PO's line. SV 846 lists open (issued) POs only (RULES.md
      section 3 item 2: "846, plus 820 for saved/stale POs"), so a Saved
      customer line has nothing on order to come off: check_customer_po flags
      it and excludes nothing (no stale-list noise, no wrong exclusion).
    - Linked Order Type = Transfer with no other reason: keep_on_order True
      unless SV908_TRANSFER_LINKED_IS_CUSTOMER (flagged by the check).
    Returns (lines, counts, why): why is set (and lines is None) when a needed
    header is missing; counts only, no codes, POs, names or quantities."""
    counts = {'rows': len(rows), 'customer_y': 0, 'customer_n': 0, 'flag_unreadable': 0,
              'customer_lines': 0, 'transfer_linked_kept': 0, 'transfer_linked_excluded': 0,
              'saved_po_lines': 0, 'saved_fallback_qty': 0, 'no_qty': 0, 'no_item': 0,
              'unknown_branch': 0,
              'excluded_lines': 0}
    headers = set()
    for r in rows:
        headers.update((r.get('data') or {}).keys())
    lacking = [SV908_COLUMNS[k] for k in _SV908_NEEDED if SV908_COLUMNS[k] not in headers]
    use_id = SV908_COLUMNS['branch_id'] in headers
    if not use_id and SV908_COLUMNS['branch_code'] not in headers:
        lacking.append(f"{SV908_COLUMNS['branch_id']} or {SV908_COLUMNS['branch_code']}")
    if lacking:
        counts['missing_columns'] = len(lacking)
        return None, counts, 'SV 908 has no ' + ', '.join(repr(h) for h in lacking) + ' column'
    active = [y for y in yards if R.is_active(y)]
    by_branch = {_branch_key(y.get('branch_id')): y['yard'] for y in active
                 if _branch_key(y.get('branch_id'))}
    by_code = {str(y['yard_code']).strip(): y['yard'] for y in active}
    lines = []
    for r in rows:
        d = r.get('data') or {}
        flag = _yes_no(d.get(SV908_COLUMNS['customer_po']))
        if flag is None:
            counts['flag_unreadable'] += 1
            continue
        if not flag:
            counts['customer_n'] += 1
            continue
        counts['customer_y'] += 1
        if use_id:
            yard = by_branch.get(_branch_key(d.get(SV908_COLUMNS['branch_id'])))
        else:
            yard = by_code.get(str(d.get(SV908_COLUMNS['branch_code']) or '').strip())
        if yard is None:
            counts['unknown_branch'] += 1
            continue
        item = str(d.get(SV908_COLUMNS['item']) or '').strip()
        stock_qty = _num_or_none(d.get(SV908_COLUMNS['open_qty_stock']))
        po_qty = _num_or_none(d.get(SV908_COLUMNS['open_qty']))
        in_po_unit = False
        if stock_qty is not None and stock_qty > 0:
            qty = stock_qty
        elif po_qty is not None and po_qty > 0:
            qty, in_po_unit = po_qty, True
            counts['saved_fallback_qty'] += 1
        else:
            counts['no_qty'] += 1
            continue
        if not item:
            counts['no_item'] += 1
            continue
        po_raw = d.get(SV908_COLUMNS['po'])
        saved = _is_saved_po(po_raw)
        reason = str(d.get(SV908_COLUMNS['reason']) or '').strip()
        linked = str(d.get(SV908_COLUMNS['linked_type']) or '').strip()
        transfer_only = (linked.lower() == SV908_TRANSFER_TYPE
                         and not item.lower().startswith('zz')
                         and not any(w in reason.lower() for w in SV908_OTHER_REASON_WORDS))
        keep = transfer_only and not SV908_TRANSFER_LINKED_IS_CUSTOMER
        if transfer_only:
            counts['transfer_linked_kept' if keep else 'transfer_linked_excluded'] += 1
        if saved:
            counts['saved_po_lines'] += 1
            po = f"saved PO, SV 908 row {r.get('row_num')}"
        else:
            n = _num_or_none(po_raw)
            po = str(int(n)) if n is not None and float(n).is_integer() else str(po_raw).strip()
        counts['customer_lines'] += 1
        if not keep and not saved:
            counts['excluded_lines'] += 1
        lines.append({'po': po, 'yard': yard, 'item': item, 'qty': qty, 'source': 'SV 908',
                      'reason': reason, 'linked_type': linked, 'saved': saved,
                      'qty_in_po_unit': in_po_unit, 'keep_on_order': keep})
    return lines, counts, ''


def sv908_match_counts(customer_lines, open_pos):
    """How many customer lines (not saved, not kept in on order) find an open
    PO line in SV 846 on (PO, yard, item), and how many 846 lines have a
    customer line. Counts only."""
    pos = {(str(p['po']).strip(), p['yard'], p['item']) for p in open_pos}
    cust = {(str(c['po']).strip(), c['yard'], c['item']) for c in customer_lines
            if not c.get('saved') and not c.get('keep_on_order')}
    return {'matched_846': len(cust & pos), 'unmatched_846': len(cust - pos),
            'open_po_lines_with_customer_line': len(pos & cust)}


# SV 907 "Planner - Product Group by Item v1" (Hugh 2026-12-17), one row per
# product. The one table of item fields filled from it: field -> header names
# tried in order (compared without case, spaces or underscores). The group
# level headers are NOT confirmed: fix them here after the probe. A field whose
# header is missing is counted and left unfilled (never guessed).
SV907_CODE_HEADERS = ('Product Code',)
SV907_COLUMNS = {
    'product_id': ('ProductID', 'Product ID'),
    'description': ('Description',),
    'product_group_id': ('Product Group ID',),
    'product_group': ('Product Group', 'Product Group Name'),
    'group_l1_id': ('Group L1 ID', 'Product Group L1 ID', 'Level 1 ID', 'L1 ID'),
    'group_l1': ('Group L1', 'Group L1 Name', 'Product Group L1', 'Level 1', 'L1 Name', 'L1'),
    'group_l2_id': ('Group L2 ID', 'Product Group L2 ID', 'Level 2 ID', 'L2 ID'),
    'group_l2': ('Group L2', 'Group L2 Name', 'Product Group L2', 'Level 2', 'L2 Name', 'L2'),
    'group_l3_id': ('Group L3 ID', 'Product Group L3 ID', 'Level 3 ID', 'L3 ID'),
    'group_l3': ('Group L3', 'Group L3 Name', 'Product Group L3', 'Level 3', 'L3 Name', 'L3'),
    'product_type_code': ('Product Type Code',),
    'product_type': ('Product Type',),
    'special_zz': ('Special zz', 'Special ZZ', 'SpecialZZ'),
    'product_deleted': ('Product Deleted',),
}
# Never filled from 907 (routing keys). original/gen.py cat() needs the
# planner's line group and hub department, which 907 does not carry, so no
# exact map from a 907 product group to a routing category exists (STATUS.md).
SV907_NEVER_FILLS = ('category', 'hub_group')


def _norm_header(h):
    return str(h).replace(' ', '').replace('_', '').lower()


def sv907_header_map(headers):
    """{field: header found} for SV907_COLUMNS (+ '_code'), missing fields left out."""
    norm = {_norm_header(h): h for h in headers}
    out = {}
    for fld, cands in (('_code', SV907_CODE_HEADERS),) + tuple(SV907_COLUMNS.items()):
        for c in cands:
            if _norm_header(c) in norm:
                out[fld] = norm[_norm_header(c)]
                break
    return out


def items_from_sv907(latest_good_night, staging, items, load_log=None, notes=None):
    """Fill blank or missing product group fields (SV907_COLUMNS) per item
    code from the latest good night's SV 907 rows (pure; no network).

    Precedence: an explicit non-blank value in `items` always wins, so the
    caller runs this AFTER the SV 894 and planner.html fills (description:
    input > 894 > 907). 'category' and 'hub_group' are never filled
    (SV907_NEVER_FILLS). Codes match on strip().upper() to an existing key;
    new entries use 907's spelling. Rows of one code that disagree on a field
    leave it blank (rule 11) and are counted. A header that is missing is
    counted per field and nothing is guessed. Optional view: used only when
    optional_view_rows() accepts it. Returns (items, counts); counts only."""
    out = {code: dict(d or {}) for code, d in (items or {}).items()}
    counts = {'rows': 0, 'codes': 0, 'duplicate_codes': 0, 'missing_headers': 0,
              'with_product_group': 0, 'special_zz': 0, 'product_deleted': 0}
    for fld in SV907_COLUMNS:
        counts[f'filled_{fld}'] = 0
        counts[f'conflict_{fld}'] = 0
    notes = notes if notes is not None else []
    if len(latest_good_night) != 1 or latest_good_night[0].get('status') != 'passed':
        return out, counts
    night = latest_good_night[0]['id']
    rows = optional_view_rows(SV907, staging, night, load_log, notes)
    if rows is None:
        return out, counts
    counts['rows'] = len(rows)
    headers = set()
    for r in rows:
        headers.update((r.get('data') or {}).keys())
    hmap = sv907_header_map(headers)
    if '_code' not in hmap:
        counts['missing_headers'] = 1 + sum(1 for f in SV907_COLUMNS if f not in hmap)
        notes.append('SV 907 has no Product Code column; product groups not filled')
        return out, counts
    for fld in SV907_COLUMNS:
        if fld not in hmap:
            counts['missing_headers'] += 1
            notes.append(f'SV 907: no header for {fld} (tried {", ".join(SV907_COLUMNS[fld])}); '
                         f'not filled')
    seen, nrows = {}, {}
    for r in rows:
        d = r.get('data') or {}
        code = str(d.get(hmap['_code']) or '').strip()
        if not code:
            continue
        key = code.upper()
        nrows[key] = nrows.get(key, 0) + 1
        ent = seen.setdefault(key, {'_spelling': code})
        for fld, header in hmap.items():
            if fld == '_code':
                continue
            v = str(d.get(header) or '').strip()
            if v:
                ent.setdefault(fld, set()).add(v)
    counts['codes'] = len(seen)
    counts['duplicate_codes'] = sum(1 for n in nrows.values() if n > 1)
    index = {str(c).strip().upper(): c for c in out}
    for key in sorted(seen):
        ent = seen[key]
        code = index.get(key) or ent['_spelling']
        d = out.setdefault(code, {})
        index[key] = code
        for fld in SV907_COLUMNS:
            values = ent.get(fld)
            if not values or str(d.get(fld) or '').strip():
                continue   # nothing in 907, or the explicit / earlier value wins
            if len(values) > 1:
                counts[f'conflict_{fld}'] += 1
                continue
            d[fld] = next(iter(values))
            counts[f'filled_{fld}'] += 1
        if str(d.get('product_group') or '').strip():
            counts['with_product_group'] += 1
        if _yes_no(d.get('special_zz')):
            counts['special_zz'] += 1
        if _yes_no(d.get('product_deleted')):
            counts['product_deleted'] += 1
    return out, counts


# Routing keys (original/gen.py cat()); planner/order_sheets.py CATEGORIES.
ROUTING_CATEGORIES = ('board', 'steel', 'trim', 'jt', 'fast', 'mask', 'seal', 'arch', 'tools', 'other',
                      'stucco', 'hub')
# SV 907 Product Group fallback routing (2026-12-17). planner.html (and an
# explicit items category / hub_group) stays the primary routing. An item
# with no category but a 907 Product Group gets the category of that group
# only when every known item in the group routes the same way (a PURE group).
SV907_CATEGORY_SOURCE = 'sv907_product_group'
SV907_CATEGORY_NOTE = ('category from the SV 907 Product Group (every routed item in that group '
                       'has this category); check the buyer')


def _routing_key(d):
    """(category, hub_group) when the item has a known routing key, else None.
    category 'hub' needs a hub_group; other categories ignore hub_group."""
    cat = str(d.get('category') or '').strip()
    if cat not in ROUTING_CATEGORIES:
        return None
    if cat == 'hub':
        hg = str(d.get('hub_group') or '').strip()
        return (cat, hg) if hg else None
    return (cat, '')


def fill_categories_from_sv907(items):
    """Fallback routing from SV 907's Product Group (pure; counts only).

    Builds Product Group -> routing key (category, hub_group) from the items
    that already have both a known routing key (planner.html, explicit input)
    and a non-blank product_group (items_from_sv907). Groups compare on
    strip().upper(). Then, for each item with a blank category and a
    product_group:
    - PURE group (all known items in it share one routing key): category is
      filled (and hub_group when the category is 'hub' and hub_group is
      blank), with category_source = SV907_CATEGORY_SOURCE;
    - SPLIT group (2+ routing keys) or unknown group: left blank, so the item
      stays on the Unrouted review file (never guessed, rule 11).
    Items filled here are never used to build the lookup. Returns
    (new items map, counts); no codes, groups or names."""
    out = {code: dict(d or {}) for code, d in (items or {}).items()}
    by_group = {}
    for d in out.values():
        grp = str(d.get('product_group') or '').strip().upper()
        key = _routing_key(d)
        if grp and key:
            by_group.setdefault(grp, set()).add(key)
    counts = {'known_items_with_group': sum(1 for d in out.values()
                                            if str(d.get('product_group') or '').strip()
                                            and _routing_key(d)),
              'groups_pure': sum(1 for ks in by_group.values() if len(ks) == 1),
              'groups_split': sum(1 for ks in by_group.values() if len(ks) > 1),
              'uncategorized_with_group': 0, 'routed_pure_group': 0,
              'left_split_group': 0, 'left_unknown_group': 0}
    for code in sorted(out, key=str):
        d = out[code]
        grp = str(d.get('product_group') or '').strip().upper()
        if not grp or str(d.get('category') or '').strip():
            continue
        counts['uncategorized_with_group'] += 1
        keys = by_group.get(grp)
        if not keys:
            counts['left_unknown_group'] += 1
            continue
        if len(keys) > 1:
            counts['left_split_group'] += 1
            continue
        cat, hg = next(iter(keys))
        d['category'] = cat
        if cat == 'hub' and not str(d.get('hub_group') or '').strip():
            d['hub_group'] = hg
        d['category_source'] = SV907_CATEGORY_SOURCE
        counts['routed_pure_group'] += 1
    return out, counts


def is_yes(value):
    """True for a Y / Yes / True / 1 flag value (SV 907 / 908 flags)."""
    return bool(_yes_no(value))


# Item details SV 894 carries (staging data headers). 894 has no category,
# product group, unit cost or ABC, so only these two are filled from it.
# vendor is the supplier name (Main Supplier), because routing matches names.
SV894_ITEM_FIELDS = {'description': 'Description', 'vendor': 'Main Supplier'}


def items_from_sv894(latest_good_night, staging, items):
    """Fill blank or missing description and vendor in `items` from the SV 894
    rows of the latest good night (pure; no network).

    An explicit non-blank value in `items` always wins. 894 has one row per
    yard, so a code can have several rows: if their non-blank values for a
    field disagree, the field stays blank (rule 11: never pick) and is
    counted. Category, hub_group, unit_cost and ABC are never invented, so an
    item with no category still goes to the Unrouted review file.
    Returns (new items map, counts). Counts only: no codes or names."""
    out = {code: dict(d or {}) for code, d in (items or {}).items()}
    counts = {f'{k}_{f}': 0 for k in ('filled', 'conflict') for f in SV894_ITEM_FIELDS}
    if len(latest_good_night) != 1 or latest_good_night[0].get('status') != 'passed':
        return out, counts
    night = latest_good_night[0]['id']
    seen = {}   # code -> field -> set of non-blank values
    for r in (staging.get(894) or staging.get('894') or []):
        if r.get('night_id') != night:
            continue
        data = r.get('data') or {}
        code = str(data.get('Product Code') or '').strip()
        if not code:
            continue
        for field_name, header in SV894_ITEM_FIELDS.items():
            value = str(data.get(header) or '').strip()
            if value:
                seen.setdefault(code, {}).setdefault(field_name, set()).add(value)
    for code in sorted(seen):
        for field_name, values in seen[code].items():
            if str(out.get(code, {}).get(field_name) or '').strip():
                continue   # explicit input value wins
            if len(values) > 1:
                counts[f'conflict_{field_name}'] += 1
                continue
            out.setdefault(code, {})[field_name] = next(iter(values))
            counts[f'filled_{field_name}'] += 1
    return out, counts


def _branch_key(value):
    """BisTrack Branch ID as a lookup key: 6, '6', '6.0' and ' 6 ' all give '6'."""
    text = '' if value is None else str(value).strip()
    try:
        n = float(text)
    except ValueError:
        return text
    return str(int(n)) if n.is_integer() else text


def _map_row(data, columns, yard_by_code, yard_by_branch, sv, row_num, notes):
    rec = {}
    for key, header in columns.items():
        if header not in data:
            notes.append(f'SV {sv} row {row_num}: no {header!r} column; row not used')
            return None
        value = data[header]
        if key == 'branch_id':
            yard = yard_by_branch.get(_branch_key(value))
            if yard is None:
                notes.append(f'SV {sv} row {row_num}: unknown branch id {value!r}; row not used')
                return None
            rec['yard'] = yard
        elif key.endswith('_code'):
            yard = yard_by_code.get(str(value).strip())
            if yard is None:
                notes.append(f'SV {sv} row {row_num}: unknown yard code {value!r}; row not used')
                return None
            rec[{'yard_code': 'yard', 'from_code': 'from', 'to_code': 'to'}[key]] = yard
        elif key in _NUMERIC:
            try:
                rec[key] = R.number(value)
            except ValueError:
                rec[key] = None
            if rec[key] is None:
                notes.append(f'SV {sv} row {row_num}: {header} {value!r} is not a number; row not used')
                return None
        else:
            rec[key] = '' if value is None else str(value).strip()
    return rec


# ---------------------------------------------------------------------------
# The sheet
# ---------------------------------------------------------------------------

@dataclass
class DraftLine:
    """One sheet line. Every check reads its input from these fields.

    yard is where the stock lands (the ordering yard on a PO; the receiving
    yard on a transfer). from_yard is set only on transfers. Fields below the
    first five exist because an existing check needs them (named per field)."""
    sheet_type: str            # vendor_order / transfer / hub
    item: str
    yard: str
    qty: float
    unit: str = ''             # vendor_minimum (counting unit)
    vendor: str = ''           # pending sweep (vendor_notes, vendor_minimums)
    category: str = ''         # hub_items (lines with no code row), category rule rows
    from_yard: str = ''        # transfer_sense, pack_size (kind), hub_items (to_yard)
    vendor_rule: str = ''      # vendor_minimum (vendor_minimums.rule_id)
    amount: float = None       # vendor_minimum ($ minimums)
    counted: float = None      # vendor_minimum (the line in the rule's unit, converted by the caller)
    description: str = ''      # pack_size (desc_regex rows)
    stock_used: float = None   # free_stock (the stock figure the sheet relied on)
    network_supply: float = None  # transfers_not_stock (the network supply the sheet shows)
    sheet_min: float = None    # gj_hub_minmax (min/max the hub sheet shows)
    sheet_max: float = None
    notes: list = field(default_factory=list)   # note_currency: [{'note_date', 'source', 'text'}]
    review: list = field(default_factory=list)  # FLAG messages (output)
    suggested_qty: float = None  # output of build_sheet(suggest=True); beside qty, never replaces it
    suggestion: dict = None      # planner/suggest.py Suggestion.as_dict() (output)

    @property
    def is_transfer(self):
        return bool(self.from_yard)

    def sort_key(self):
        return (self.yard, self.from_yard, self.vendor, self.item, str(self.qty), self.unit,
                json.dumps(asdict(self), sort_keys=True, default=str))


@dataclass
class Sheet:
    sheet_type: str
    run_date: str              # ISO date; note_currency and skip expiry
    lines: list
    hub_yard: str = ''         # hub sheets only
    email: dict = None         # draft email for check_email_recipients, or None
    # gj_hub_minmax: the GJ hub default items this sheet must show (None: all of
    # them). A split hub workbook checks only its own scope (PR #40).
    gj_hub_scope: frozenset = None


def sheet_from_dict(data):
    lines = [DraftLine(**{**ln, 'sheet_type': ln.get('sheet_type', data['sheet_type'])})
             for ln in data.get('lines', [])]
    return Sheet(data['sheet_type'], data['run_date'], lines, data.get('hub_yard', ''),
                 data.get('email'))


def _validate(sheet):
    if sheet.sheet_type not in SHEET_TYPES:
        raise ValueError(f'unknown sheet type {sheet.sheet_type!r}; one of {SHEET_TYPES}')
    if sheet.sheet_type == HUB and not sheet.hub_yard:
        raise ValueError('a hub sheet needs hub_yard')
    if not sheet.run_date:
        raise ValueError('run_date is required')
    for ln in sheet.lines:
        if ln.sheet_type != sheet.sheet_type:
            raise ValueError(f'{ln.item}: line sheet_type {ln.sheet_type!r} on a {sheet.sheet_type} sheet')
        if not ln.item or not ln.yard or not isinstance(ln.qty, (int, float)):
            raise ValueError(f'line needs item, yard and a numeric qty: {ln!r}')
        if sheet.sheet_type == TRANSFER and not ln.from_yard:
            raise ValueError(f'{ln.item}: a transfer line needs from_yard')
        if sheet.sheet_type == VENDOR_ORDER and ln.from_yard:
            raise ValueError(f'{ln.item}: a vendor order line has no from_yard')
        if ln.from_yard and ln.from_yard == ln.yard:
            raise ValueError(f'{ln.item}: transfer from and to the same yard')


# ---------------------------------------------------------------------------
# Which check runs on which sheet (the one table)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CheckSpec:
    name: str
    sheets: tuple       # sheet types it runs on
    lines: str          # which lines it covers: 'po', 'transfer', 'any', 'network_supply'
                        # (lines that show one), 'notes' (lines with notes) or 'email'
    needs: tuple        # datasets it cannot run without
    why: str            # where the scope comes from


CHECKS = (
    CheckSpec('vendor_minimum', (VENDOR_ORDER, HUB), 'po', (),
              'vendor truck/order minimums apply to vendor POs; the hub sheet carries the USG hub '
              'orders (error 1 test lines are GJ hub lines). Lines with no vendor_rule are flagged.'),
    CheckSpec('pack_size', ALL_SHEETS, 'any', (),
              'whole packs on POs and transfers (pack_sizes.applies_to po / transfer)'),
    CheckSpec('free_stock', ALL_SHEETS, 'any', ('stock',),
              'RULES.md 3.1: every quantity judged on free stock'),
    CheckSpec('customer_po', ALL_SHEETS, 'any', ('open_pos', 'customer_po_lines'),
              'error 4: customer PO lines leave on order (SV 908 Customer PO = Y lines, or a '
              'list given in the input)'),
    CheckSpec('transfers_not_stock', ALL_SHEETS, 'network_supply',
              ('stock', 'open_pos', 'open_transfers', 'customer_po_lines'),
              'error 3: lines that show a network supply must equal free + open POs'),
    CheckSpec('transfer_sense', (TRANSFER, HUB), 'transfer', ('stock', 'sales_12m'),
              'RULES.md 3.8: every transfer (transfer sheet, GJ hub transfers on the hub sheet)'),
    CheckSpec('hub_items', (HUB,), 'any', (),
              'error 6: only the hub\'s items on its hub sheet'),
    CheckSpec('gj_hub_minmax', (HUB,), 'any', (),
              'error 11: the GJ hub sheet only (hub_yard Grand Junction)'),
    CheckSpec('stocked_zero_minmax', ALL_SHEETS, 'any', ('setup',),
              'decision 3: Stocked Y with 0/0 at any yard on the sheet'),
    CheckSpec('note_currency', ALL_SHEETS, 'notes', (),
              'error 9 / RULES.md 3.14: any note shown on a line'),
    CheckSpec('deterministic', ALL_SHEETS, 'any', ('stock',),
              'error 10: the stock plan for each item on the sheet'),
    CheckSpec('email_recipients', ALL_SHEETS, 'email', (),
              'error 7 / RULES.md 3.13: the draft email that goes with the sheet'),
)
# Checks in planner/checks.py the sheet builder does not run, and why.
NOT_RUN = {
    'load_line_by_line': "Hugh's load file is not a sheet; run it on the load file",
    'pull_complete': 'pull completeness is the nightly load\'s job (load_log, latest_good_night); '
                     'the builder reads only a passed night or saved fixtures',
}


def checks_for(sheet_type, hub_yard=''):
    """Names of the checks that run on this sheet type, in run order."""
    out = []
    for spec in CHECKS:
        if sheet_type not in spec.sheets:
            continue
        if spec.name == 'gj_hub_minmax' and hub_yard != GJ_HUB:
            continue
        out.append(spec.name)
    return out


# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------

@dataclass
class SheetResult:
    sheet_type: str
    lines: list                 # DraftLines with review filled in
    review: list                # sheet-level FLAG messages
    blocks: list                # every BLOCK finding, as dicts
    checks_run: list
    checks_not_run: dict        # check -> reason
    draft: dict = None          # None when blocked

    @property
    def blocked(self):
        return bool(self.blocks)

    def as_json(self):
        return json.dumps({
            'sheet_type': self.sheet_type, 'blocked': self.blocked, 'blocks': self.blocks,
            'review': self.review, 'lines': [asdict(ln) for ln in self.lines],
            'checks_run': self.checks_run, 'checks_not_run': self.checks_not_run,
            'draft': self.draft}, sort_keys=True, default=str)


def load_rules():
    """Every rules table except the repo-only coverage map, as {table: rows}."""
    names = R.RULES_TABLES   # rules/*.csv, or the planner.rules override (PR #35)
    return {n: R.load_table(n) for n in names}


# ---------------------------------------------------------------------------
# The builder
# ---------------------------------------------------------------------------

class _Collector:
    """Routes findings to lines (review), the sheet (review) or the block list."""

    def __init__(self, sheet):
        self.sheet = sheet
        self.review = []
        self.blocks = []
        self.flagged_rules = {}   # line index -> rule_ids already flagged by a check

    def _touches(self, ln, yard):
        if not yard:
            return True
        yards = {ln.yard, ln.from_yard}
        if self.sheet.sheet_type == HUB:
            yards.add(self.sheet.hub_yard)
        return yard in yards

    def lines_for(self, item, yard):
        return [i for i, ln in enumerate(self.sheet.lines)
                if item and ln.item == item and self._touches(ln, yard)]

    def flag_line(self, i, msg, rule_id=''):
        if msg not in self.sheet.lines[i].review:
            self.sheet.lines[i].review.append(msg)
        if rule_id:
            self.flagged_rules.setdefault(i, set()).add(rule_id)

    def flag_sheet(self, msg):
        if msg not in self.review:
            self.review.append(msg)

    def add_result(self, result, only=None):
        """only: line indexes this check covered (findings about an item go to
        those lines first)."""
        for f in result.findings:
            idx = self.lines_for(f.item, f.yard)
            if only is not None and [i for i in idx if i in only]:
                idx = [i for i in idx if i in only]
            msg = f'{f.check}: {f.message}'
            if f.severity == C.BLOCK:
                self.blocks.append({'check': f.check, 'item': f.item, 'yard': f.yard,
                                    'message': f.message,
                                    'detail': json.loads(json.dumps(f.detail, default=str))})
                continue
            if idx:
                for i in idx:
                    self.flag_line(i, msg, f.detail.get('rule_id', ''))
            else:
                self.flag_sheet(msg)


def build_sheet(sheet, inputs, rules=None, suggest=False):
    """Run every applicable check on `sheet` and return a SheetResult.
    Pure: same sheet, inputs and rules give the same result.

    suggest=True also fills each line's suggested_qty and suggestion
    (planner/suggest.py) BESIDE the buyer's qty, and adds a review flag when
    there is no suggested number or it differs from qty. It never changes qty,
    and never adds a block."""
    sheet = copy.deepcopy(sheet)
    _validate(sheet)
    rules = rules if rules is not None else load_rules()
    for ln in sheet.lines:
        ln.review = []
        ln.suggested_qty, ln.suggestion = None, None
    sheet.lines.sort(key=DraftLine.sort_key)
    out = _Collector(sheet)
    names = checks_for(sheet.sheet_type, sheet.hub_yard)

    if inputs.refusal:
        out.blocks.append({'check': 'inputs', 'item': '', 'yard': '', 'message': inputs.refusal,
                           'detail': {}})
        return SheetResult(sheet.sheet_type, sheet.lines, out.review, out.blocks, [],
                           {n: inputs.refusal for n in names})

    for note in inputs.notes:
        out.flag_sheet(f'data: {note}')
    _flag_missing_unchecked_sources(sheet, inputs, out)

    run, not_run = [], {}
    state = {}
    for spec in CHECKS:
        if spec.name not in names:
            continue
        covered = _covered(sheet, spec)
        lacking = [d for d in spec.needs if not inputs.has(d)]
        if lacking:
            why = '; '.join(inputs.missing[d] for d in lacking)
            not_run[spec.name] = why
            for i in covered:
                out.flag_line(i, f'{spec.name}: not checked, data missing ({why})')
            continue
        did_run = _RUNNERS[spec.name](sheet, inputs, rules, out, covered, state)
        if did_run:
            run.append(spec.name)
        else:
            not_run[spec.name] = state.pop('_why_not_run', 'nothing on this sheet for it')

    _pending_sweep(sheet, rules, out)
    _skip_flags(sheet, rules, out)
    if suggest:
        _suggestions(sheet, inputs, rules, out)

    result = SheetResult(sheet.sheet_type, sheet.lines, out.review, out.blocks, run, not_run)
    if not result.blocked:
        result.draft = {
            'sheet_type': sheet.sheet_type, 'hub_yard': sheet.hub_yard, 'run_date': sheet.run_date,
            'lines': [asdict(ln) for ln in sheet.lines], 'review': list(out.review),
            'email': copy.deepcopy(sheet.email), 'source': inputs.source,
        }
    return result


def _covered(sheet, spec):
    if spec.lines == 'po':
        return [i for i, ln in enumerate(sheet.lines) if not ln.is_transfer]
    if spec.lines == 'transfer':
        return [i for i, ln in enumerate(sheet.lines) if ln.is_transfer]
    if spec.lines == 'network_supply':
        return [i for i, ln in enumerate(sheet.lines) if ln.network_supply is not None]
    if spec.lines == 'notes':
        return [i for i, ln in enumerate(sheet.lines) if ln.notes]
    return list(range(len(sheet.lines)))


def _flag_missing_unchecked_sources(sheet, inputs, out):
    """SmartViews no check reads yet: say on the affected lines that they are missing."""
    if not inputs.has('open_sos'):
        for i in range(len(sheet.lines)):
            out.flag_line(i, f"data: open sales orders not seen, job demand (RULES.md 3.3) not "
                             f"shown ({inputs.missing['open_sos']})")
    if not inputs.has('receipt_costs'):
        for i, ln in enumerate(sheet.lines):
            if not ln.is_transfer:
                out.flag_line(i, f'data: price vs cheapest recent receipt (RULES.md 3.15c) not '
                                 f"checked ({inputs.missing['receipt_costs']})")


def _sheet_items(sheet):
    return {ln.item for ln in sheet.lines}


def _rows_for_items(rows, items):
    return [r for r in rows if r.get('item') in items]


# --- adapters: one per check; each returns True if the check ran ------------

def _run_vendor_minimum(sheet, inputs, rules, out, covered, state):
    order_lines, used = [], []
    for i in covered:
        ln = sheet.lines[i]
        if not ln.vendor_rule:
            out.flag_line(i, 'vendor_minimum: no vendor_rule on the line; vendor minimum not '
                             'checked (a person names the vendor_minimums rule)')
            continue
        line = {'vendor_rule': ln.vendor_rule, 'item': ln.item, 'yard': ln.yard,
                'qty': ln.qty, 'unit': ln.unit}
        if ln.amount is not None:
            line['amount'] = ln.amount
        if ln.counted is not None:
            line['counted'] = ln.counted
        order_lines.append(line)
        used.append(i)
    if not order_lines:
        state['_why_not_run'] = 'no PO line carries a vendor_rule'
        return False
    out.add_result(C.check_vendor_minimum(order_lines, rules['vendor_minimums'],
                                          rules['item_weights'],
                                          rules.get('jm_truck_factors', [])), used)
    return True


def _run_pack_size(sheet, inputs, rules, out, covered, state):
    lines = [{'kind': 'transfer' if sheet.lines[i].is_transfer else 'po',
              'item': sheet.lines[i].item, 'yard': sheet.lines[i].yard,
              'qty': sheet.lines[i].qty, 'description': sheet.lines[i].description}
             for i in covered]
    out.add_result(C.check_pack_size(lines, rules['pack_sizes']), covered)
    return True


def _run_free_stock(sheet, inputs, rules, out, covered, state):
    lines = [{'yard': sheet.lines[i].yard, 'item': sheet.lines[i].item,
              'stock_used': sheet.lines[i].stock_used} for i in covered]
    stock = _rows_for_items(inputs.datasets['stock'], _sheet_items(sheet))
    out.add_result(C.check_free_stock(lines, stock), covered)
    return True


def _run_customer_po(sheet, inputs, rules, out, covered, state):
    items = _sheet_items(sheet)
    pos = _rows_for_items(inputs.datasets['open_pos'], items)
    cust = _rows_for_items(inputs.datasets['customer_po_lines'], items)
    result = C.check_customer_po(pos, cust)
    state['on_order'] = result.values['on_order']
    out.add_result(result, covered)
    return True


def _open_pos_after_exclusion(state, item):
    return [{'yard': y, 'item': it, 'qty': q}
            for (y, it), q in sorted(state.get('on_order', {}).items()) if it == item]


def _run_transfers_not_stock(sheet, inputs, rules, out, covered, state):
    by_item = {}
    for i in covered:
        by_item.setdefault(sheet.lines[i].item, []).append(i)
    if not by_item:
        state['_why_not_run'] = 'no line shows a network supply'
        return False
    for item in sorted(by_item):
        free = {r['yard']: C.free_stock(r.get('on_hand'), r.get('allocated'))
                for r in inputs.datasets['stock'] if r['item'] == item}
        transfers = [t for t in inputs.datasets['open_transfers'] if t['item'] == item]
        for ns in sorted({sheet.lines[i].network_supply for i in by_item[item]}):
            out.add_result(C.check_transfers_not_stock(
                item, free, _open_pos_after_exclusion(state, item), transfers,
                sheet_network_supply=ns), by_item[item])
    return True


def _run_transfer_sense(sheet, inputs, rules, out, covered, state):
    if not covered:
        state['_why_not_run'] = 'no transfer lines'
        return False
    items = {sheet.lines[i].item for i in covered}
    sales = {(r['yard'], r['item']): r.get('sold_12m') for r in inputs.datasets['sales_12m']}
    setup = ({(r['yard'], r['item']): r for r in inputs.datasets['setup']}
             if inputs.has('setup') else None)
    overrides = C._active_by_key(rules['minmax_overrides'])
    yard_rows = []
    for r in _rows_for_items(inputs.datasets['stock'], items):
        key = (r['yard'], r['item'])
        row = {'yard': r['yard'], 'item': r['item'], 'on_hand': r.get('on_hand'),
               'allocated': r.get('allocated'), 'sold_12m': sales.get(key)}
        if setup is not None and key in setup:
            row['min'], row['max'] = setup[key].get('min'), setup[key].get('max')
        yard_rows.append(row)
    transfers = [{'item': sheet.lines[i].item, 'from': sheet.lines[i].from_yard,
                  'to': sheet.lines[i].yard, 'qty': sheet.lines[i].qty} for i in covered]
    out.add_result(C.check_transfer_sense(transfers, yard_rows), covered)

    for i in covered:
        ln = sheet.lines[i]
        if setup is None:
            out.flag_line(i, f"transfer_sense: min/max not checked ({inputs.missing['setup']})")
        for yard in (ln.from_yard, ln.yard):
            bt = setup.get((yard, ln.item)) if setup is not None else None
            for o in overrides.get((yard, ln.item), []):
                rule = (R.number(o['min_qty']), R.number(o['max_qty']))
                if bt is not None and (bt.get('min'), bt.get('max')) != rule:
                    out.flag_line(i, f"transfer_sense: {yard} min/max checked on BisTrack "
                                     f"{bt.get('min')}/{bt.get('max')} (SV 893); active rule "
                                     f"{o['rule_id']} is {rule[0]}/{rule[1]}", o['rule_id'])
        _history_merge_flags(sheet, rules, out, i, inputs)
    return True


def _history_merge_flags(sheet, rules, out, i, inputs=None):
    """12-month sales were used for this line: flag history merges that touch it.
    A merge already applied to the receiving yard's 12-month sales
    (apply_history_merges) says so with the old code's number; HM0002 / HM0003
    are undecided and never applied."""
    ln = sheet.lines[i]
    srow = None
    if inputs is not None and inputs.has('sales_12m'):
        srow = next((r for r in inputs.datasets['sales_12m']
                     if r.get('yard') == ln.yard and r.get('item') == ln.item), None)
    applied = (srow or {}).get('history_applied')
    for m in rules['history_merges']:
        if not R.is_active(m) or not R.yard_in_scope(m.get('yard'), ln.yard):
            continue
        if H.code_key(ln.item) not in (H.code_key(m['item']), H.code_key(m['history_from_item'])):
            continue
        if applied is not None and m['rule_id'] in applied:
            msg = (f"history: {m['rule_id']} ({m['history_from_item']} into {m['item']}) applied: "
                   f"{ln.yard} 12-month sales {srow.get('sold_12m')} include the old code "
                   f"(own {srow.get('sold_12m_own')})")
        elif applied is not None and H.code_key(ln.item) == H.code_key(m['history_from_item']) \
                and m['rule_id'] not in UNDECIDED_MERGES:
            msg = (f"history: {m['rule_id']} ({m['history_from_item']} into {m['item']}): "
                   f"{ln.item} sales also count toward {m['item']}")
        elif m['rule_id'] in UNDECIDED_MERGES:
            msg = (f"history: {m['rule_id']} ({m['history_from_item']} into {m['item']}) is "
                   f'undecided (docs/pending-answers.md); not applied, 12-month sales used as '
                   f'BisTrack reports them')
        elif applied is not None:
            msg = (f"history: {m['rule_id']} ({m['history_from_item']} into {m['item']}) not "
                   f'applied at {ln.yard} (no usable 12-month sales row for the old or new code, '
                   f'or the rule conflicts); 12-month sales may leave out the old code')
        else:
            msg = (f"history: {m['rule_id']} ({m['history_from_item']} into {m['item']}) is not "
                   f'applied by the sheet builder; 12-month sales may leave out the old code')
        out.flag_line(i, msg, m['rule_id'])


def _run_hub_items(sheet, inputs, rules, out, covered, state):
    lines = [{'hub_yard': sheet.hub_yard, 'item': sheet.lines[i].item,
              'category': sheet.lines[i].category,
              'to_yard': sheet.lines[i].yard if sheet.lines[i].is_transfer else ''}
             for i in covered]
    out.add_result(C.check_hub_items(lines, rules['hub_items']), covered)
    return True


def _run_gj_hub_minmax(sheet, inputs, rules, out, covered, state):
    shown = {}
    for i in covered:
        ln = sheet.lines[i]
        if ln.yard != GJ_HUB or ln.sheet_min is None or ln.sheet_max is None:
            continue
        key = (ln.yard, ln.item)
        if key in shown and shown[key] != (ln.sheet_min, ln.sheet_max):
            out.flag_line(i, f'gj_hub_minmax: two different min/max shown for {ln.item}; '
                             f'neither used (rule 11)')
            shown[key] = None
            continue
        shown.setdefault(key, (ln.sheet_min, ln.sheet_max))
    sheet_minmax = {k: v for k, v in shown.items() if v is not None}
    out.add_result(C.check_gj_hub_minmax(sheet_minmax, rules['minmax_overrides'], GJ_HUB,
                                         scope_items=sheet.gj_hub_scope), covered)
    return True


def _run_stocked_zero_minmax(sheet, inputs, rules, out, covered, state):
    keys = set()
    for i in covered:
        ln = sheet.lines[i]
        keys.update({(ln.yard, ln.item), (ln.from_yard, ln.item)} if ln.from_yard
                    else {(ln.yard, ln.item)})
    setup = [r for r in inputs.datasets['setup'] if (r['yard'], r['item']) in keys]
    out.add_result(C.check_stocked_zero_minmax(setup, rules['minmax_overrides']), covered)
    return True


_NOTE_RULE_TABLES = ('history_merges', 'hub_items', 'item_skips', 'item_weights',
                     'jm_truck_factors', 'minmax_overrides', 'never_out', 'pack_sizes',
                     'supplier_overrides')


def _run_note_currency(sheet, inputs, rules, out, covered, state):
    notes = [{'item': sheet.lines[i].item, 'yard': sheet.lines[i].yard, **n}
             for i in covered for n in sheet.lines[i].notes]
    if not notes:
        state['_why_not_run'] = 'no notes on the sheet'
        return False
    rule_rows = [r for t in _NOTE_RULE_TABLES for r in rules[t]]
    out.add_result(C.check_note_currency(notes, rule_rows, sheet.run_date,
                                         rules['notes_archive']), covered)
    return True


def _run_deterministic(sheet, inputs, rules, out, covered, state):
    for item in sorted(_sheet_items(sheet)):
        stock = [{'yard': r['yard'], 'on_hand': r.get('on_hand'), 'allocated': r.get('allocated')}
                 for r in inputs.datasets['stock'] if r['item'] == item]
        plan_inputs = {'item': item, 'stock': stock}
        if 'on_order' in state:
            plan_inputs['open_pos'] = _open_pos_after_exclusion(state, item)
        if inputs.has('open_transfers'):
            plan_inputs['open_transfers'] = [t for t in inputs.datasets['open_transfers']
                                             if t['item'] == item]
        out.add_result(C.check_deterministic(plan_inputs, runs=2), covered)
    return True


def _run_email_recipients(sheet, inputs, rules, out, covered, state):
    if not sheet.email:
        out.flag_sheet('email_recipients: no draft email given; recipients not checked')
        state['_why_not_run'] = 'no draft email given'
        return False
    draft = copy.deepcopy(sheet.email)
    if 'changed_yards' not in draft:
        # RULES.md 6.13: buyer-owners of yards whose stock changes may be Cc'd.
        draft['changed_yards'] = sorted({y for ln in sheet.lines for y in (ln.yard, ln.from_yard) if y})
    out.add_result(C.check_email_recipients(draft, rules['email_routing'], rules['people']))
    return True


_RUNNERS = {
    'vendor_minimum': _run_vendor_minimum,
    'pack_size': _run_pack_size,
    'free_stock': _run_free_stock,
    'customer_po': _run_customer_po,
    'transfers_not_stock': _run_transfers_not_stock,
    'transfer_sense': _run_transfer_sense,
    'hub_items': _run_hub_items,
    'gj_hub_minmax': _run_gj_hub_minmax,
    'stocked_zero_minmax': _run_stocked_zero_minmax,
    'note_currency': _run_note_currency,
    'deterministic': _run_deterministic,
    'email_recipients': _run_email_recipients,
}


# ---------------------------------------------------------------------------
# Rows that are pending, and skips (flag only; no rule invented)
# ---------------------------------------------------------------------------

# table -> (yard column or None, item column or None, vendor column or None)
_SWEEP_TABLES = {
    'item_skips': ('yard', 'item', None),
    'minmax_overrides': ('yard', 'item', None),
    'supplier_overrides': ('yard', 'item', None),
    'pack_sizes': ('yard', 'item', None),
    'hub_items': ('hub_yard', 'item', None),
    'item_weights': (None, 'item', None),
    'jm_truck_factors': (None, 'item', None),
    'never_out': (None, 'item', None),
    'vendor_notes': ('applies_to_yards', None, 'vendor'),
    'vendor_minimums': ('applies_to_yards', None, 'vendor'),
}


def _vendor_matches(rule_vendor, line_vendor):
    """A rule's vendor text names the line's vendor (case-insensitive, whole
    words at the start, e.g. 'Prime Source' and 'Prime Source (weekly ...)').
    May over-match a vendor's other programs: only ever used to flag."""
    a, b = (rule_vendor or '').strip().lower(), (line_vendor or '').strip().lower()
    return bool(a and b) and (a == b or a.startswith(b + ' '))


def _row_touches_line(table, row, ln, sheet):
    ycol, icol, vcol = _SWEEP_TABLES[table]
    yards = [ln.yard] + ([ln.from_yard] if ln.from_yard else [])
    if ycol:
        scope = row.get(ycol, '')
        if table == 'hub_items':
            scope = ';'.join(filter(None, [scope, row.get('spoke_yards', '')]))
        if not any(R.yard_in_scope(scope, y) for y in yards):
            return False
    if vcol:
        return _vendor_matches(row.get(vcol), ln.vendor)
    if row.get('match_type') == 'category':
        return R.category_matches(row, ln.category, icol)
    return R.item_matches(row, ln.item, icol, ln.description)


def _pending_sweep(sheet, rules, out):
    """Every pending / open_question row, and every active row with pending_on,
    that touches a line is flagged on it (rules/README.md conventions), unless
    a check already flagged that rule on that line."""
    for table in _SWEEP_TABLES:
        for row in rules.get(table, []):
            unusable = R.is_unusable_pending(row)
            waiting = R.is_active(row) and R.pending_text(row)
            if not (unusable or waiting):
                continue
            for i, ln in enumerate(sheet.lines):
                if row['rule_id'] in out.flagged_rules.get(i, ()):
                    continue
                if not _row_touches_line(table, row, ln, sheet):
                    continue
                if unusable:
                    msg = (f"pending: {row['rule_id']} ({table}) is {row.get('status')}, not used: "
                           f"{R.pending_text(row) or 'value missing'}")
                else:
                    msg = (f"pending: {row['rule_id']} ({table}) is used but still waits on: "
                           f'{R.pending_text(row)}')
                out.flag_line(i, msg, row['rule_id'])


def _suggestions(sheet, inputs, rules, out):
    """Suggested quantity beside each line (planner/suggest.py). Flags only."""
    from .suggest import suggest   # local import: suggest.py imports checks, not sheet
    for i, ln in enumerate(sheet.lines):
        s = suggest({'item': ln.item, 'yard': ln.yard, 'from_yard': ln.from_yard,
                     'kind': 'transfer' if ln.is_transfer else 'po', 'run_date': sheet.run_date,
                     'sheet_type': sheet.sheet_type, 'vendor_rule': ln.vendor_rule,
                     'description': ln.description, 'category': ln.category},
                    inputs.datasets, rules)
        ln.suggested_qty, ln.suggestion = s.qty, s.as_dict()
        if s.qty is None:
            out.flag_line(i, f"suggest: no suggested quantity ({s.status}): {'; '.join(s.open)}")
        elif s.qty != ln.qty:
            out.flag_line(i, f'suggest: buyer qty {ln.qty}, suggested {s.qty} '
                             f"({', '.join(s.rule_ids) or 'min/max math'}); the buyer's qty is kept")


def _skip_flags(sheet, rules, out):
    """No check in planner/checks.py reads item_skips (RULES.md 3.8 'not
    skipped or legacy' is not built). Flag every line an active skip row
    covers at its yard so a person looks; holds past expires_on are not
    applied (rules/README.md) and not flagged."""
    for row in rules.get('item_skips', []):
        if not R.is_active(row):
            continue
        expires = row.get('expires_on') or ''
        if row.get('skip_duration') == 'one_time' and expires and expires <= sheet.run_date:
            continue
        for i, ln in enumerate(sheet.lines):
            if row['rule_id'] in out.flagged_rules.get(i, ()):
                continue
            if not R.yard_in_scope(row.get('yard'), ln.yard):
                continue
            if row.get('match_type') == 'category':
                hit = R.category_matches(row, ln.category)
            else:
                hit = R.item_matches(row, ln.item, description=ln.description)
            if not hit:
                continue
            extra = ', '.join(filter(None, [row.get('skip_duration'),
                                            f'until {expires}' if expires else '']))
            out.flag_line(i, f"skip: {row['rule_id']} {row.get('skip_type')}"
                             f"{f' ({extra})' if extra else ''} at {ln.yard}; no skip check is "
                             f'built, a person confirms the line', row['rule_id'])
