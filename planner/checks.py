"""Pre-draft checks (the check gate, original/RULES.md section 3).

Session 7: every check is built. They are hard blocks: a sheet that fails any
check cannot become a draft (CLAUDE.md rule 10). Values come from the rules
tables (rows passed in as dicts read from rules/*.csv); the math lives here and
in planner/plan.py.

Shared conventions:
- Every check returns a CheckResult (except check_pull_complete, which raises
  PullIncompleteError on a bad pull and returns the parsed rows otherwise).
- A Finding with severity "block" stops the draft. "flag" sends the line to a
  person (open questions, pending values, stale notes, setup mismatches).
- Rows with status "open_question" are never used as if answered: the check
  flags the item instead (CLAUDE.md rule 11).
- Status "pending" (answered, but a value or an outside load is missing) is
  treated like "open_question": never used, the item is flagged. "retired"
  rows (losing options, replaced rows, archived notes) are never used and
  never flagged. An "active" row with pending_on is used, and the check adds
  a flag carrying pending_on (docs/pending-answers.md).
- Two active rows that disagree for the same thing are a conflict: flagged,
  never picked (CLAUDE.md rule 11).
- Skips vs min/max (Max 2026-12-14 Q18): item_skips.skip_duration
  "permanent" wins over an active min/max; "one_time" (a hold) does not: the
  min/max is used and the network check still runs. A one_time hold with no
  expires_on is flagged.
- Missing input data is never read as zero: a check that cannot be done says
  so (RULES.md 3.10) with a block on the line it could not check.
"""
import copy
import csv
import io
import json
import re
from dataclasses import dataclass, field

from . import rules as R
from .plan import free_stock, plan_item

BLOCK = 'block'
FLAG = 'flag'


@dataclass
class Finding:
    check: str
    severity: str          # BLOCK or FLAG
    item: str = ''
    yard: str = ''
    message: str = ''
    detail: dict = field(default_factory=dict)


@dataclass
class CheckResult:
    check: str
    findings: list = field(default_factory=list)
    values: dict = field(default_factory=dict)

    @property
    def blocked(self):
        return any(f.severity == BLOCK for f in self.findings)

    def for_item(self, item, yard=None, severity=None):
        return [f for f in self.findings
                if f.item == item
                and (yard is None or f.yard == yard)
                and (severity is None or f.severity == severity)]

    def add(self, severity, item='', yard='', message='', **detail):
        self.findings.append(Finding(self.check, severity, item, yard, message, detail))


class PullIncompleteError(Exception):
    """A BisTrack pull came back cut off, oversized or short of its row count."""


def _pending_flag(result, row, item='', yard=''):
    """Flag an active row that still waits on something (pending_on)."""
    if R.is_active(row) and R.pending_text(row):
        result.add(FLAG, item, yard, f"{row['rule_id']} is used but still waits on: "
                   f"{R.pending_text(row)}", rule_id=row['rule_id'],
                   pending_on=R.pending_text(row))


def _unusable_flag(result, row, item='', yard=''):
    """Flag a pending / open_question row: never used, a person supplies it."""
    result.add(FLAG, item, yard, f"{row['rule_id']} is {row.get('status')}, not used: "
               f"{R.pending_text(row) or 'value missing'}", rule_id=row['rule_id'],
               status=row.get('status'), pending_on=R.pending_text(row))


# ---------------------------------------------------------------------------
# Error 1: vendor truck and order minimums
# ---------------------------------------------------------------------------

# Rule unit text (vendor_minimums.unit) -> the unit the lines must be counted in.
_RULE_UNITS = (
    ('cartons', 'ctn'), ('carton', 'ctn'), ('full pallets', 'pallet'),
    ('pallets', 'pallet'), ('lb', 'lb'), ('$', 'usd'), ('%', 'pct'),
    ('pails', 'pail'), ('bags', 'bag'), ('sheets', 'sheet'), ('panels', 'panel'),
    ('bundles', 'bundle'), ('bunks', 'bunk'), ('bunk', 'bunk'),
)
_LINE_UNITS = {
    'ctn': 'ctn', 'carton': 'ctn', 'cartons': 'ctn', 'pallet': 'pallet',
    'pallets': 'pallet', 'lb': 'lb', 'usd': 'usd', '$': 'usd', 'pail': 'pail',
    'pails': 'pail', 'bag': 'bag', 'bags': 'bag', 'sheet': 'sheet', 'sheets': 'sheet',
    'panel': 'panel', 'panels': 'panel', 'bundle': 'bundle', 'bundles': 'bundle',
    'bunk': 'bunk', 'bunks': 'bunk',
    'unit': 'stock unit', 'each': 'stock unit', 'ea': 'stock unit',
    'stock unit': 'stock unit', 'pct': 'pct', '%': 'pct',
}
_TOTAL_MIN_TYPES = ('full_truck_min', 'min_delivered', 'min_order', 'full_container', 'full_truck')
_PER_ITEM_MIN_TYPES = ('pack_min',)
_MAX_TYPES = ('truck_max',)


def _rule_unit(rule):
    text = (rule.get('unit') or '').strip().lower()
    for prefix, kind in _RULE_UNITS:
        if text.startswith(prefix):
            return kind
    return None


def _excluded_by_text(item, text):
    """what_doesnt_count names item codes (3260, 3270) and code prefixes (GLIP)."""
    for tok in re.findall(r'[A-Za-z0-9][A-Za-z0-9-]*', text or ''):
        if tok == item:
            return True
        if tok.isalpha() and tok.isupper() and len(tok) >= 4 and item.startswith(tok):
            return True
    return False


def _counts_regex(rule):
    """what_counts may carry a code regex such as ^(EZCS|DWS|WA14|QSLC)."""
    m = re.search(r'\^\([^)]*\)', rule.get('what_counts') or '')
    return m.group(0) if m else None


def _line_weight(line, weights):
    unit = _LINE_UNITS.get((line.get('unit') or '').lower())
    for w in weights:
        if w['item'] == line['item'] and R.is_active(w) and \
                _LINE_UNITS.get(w['per_unit'].lower(), w['per_unit'].lower()) == unit:
            return R.number(w['weight_lb'])
    return None


def jm_truck_pct(item, jm_truck_factors):
    """Percent of a JM truck one stock unit of item fills
    (jm_truck_factors.pct_of_truck_per_unit), or None (no single active row)."""
    rows = [r for r in jm_truck_factors or () if R.is_active(r)
            and str(r.get('item', '')).strip().upper() == str(item).strip().upper()]
    vals = {R.number(r.get('pct_of_truck_per_unit')) for r in rows}
    vals.discard(None)
    return next(iter(vals)) if len(vals) == 1 else None


def check_vendor_minimum(order_lines, vendor_minimums, item_weights, jm_truck_factors=None):
    """Block any vendor truck/order under its minimum (vendor_minimums.csv).
    Count only what counts (what_counts / what_doesnt_count), weigh lb
    minimums with item_weights.csv, and count % of a truck minimums (VM0018,
    Johns Manville) as qty x jm_truck_factors.pct_of_truck_per_unit.
    values['totals'][rule_id] = counted total (key (rule_id, yard) when the
    minimum is per yard).

    order_lines: [{'vendor_rule', 'item', 'yard', 'qty', 'unit', 'amount'?,
    'counted'?}]. 'counted' is the line already converted to the rule's unit
    by the caller (planner/order_sheets.py: weights per carton through pack
    sizes, pallets through pallet_qty); it wins over the other ways.
    jm_truck_factors: rows of rules/jm_truck_factors.csv; None loads the table
    only when a % line needs it (existing callers are unchanged)."""
    result = CheckResult('vendor_minimum')
    by_id = {r['rule_id']: r for r in vendor_minimums}
    totals, counted, incomplete = {}, {}, set()

    for line in order_lines:
        item, yard = line['item'], line.get('yard', '')
        rule = by_id.get(line.get('vendor_rule'))
        if rule is None:
            result.add(BLOCK, item, yard, f"no vendor minimum rule {line.get('vendor_rule')!r}")
            continue
        rid = rule['rule_id']
        if rule.get('status') == R.RETIRED:
            result.add(BLOCK, item, yard, f'{rid} is retired; the line must use the rule that replaced it',
                       rule_id=rid)
            continue
        if R.is_unusable_pending(rule):
            _unusable_flag(result, rule, item, yard)
            continue
        _pending_flag(result, rule, item, yard)
        if not R.yard_in_scope(rule.get('applies_to_yards'), yard):
            result.add(FLAG, item, yard, f"{rid} does not cover {yard} "
                       f"({rule.get('applies_to_yards')})", rule_id=rid)
            continue
        if _excluded_by_text(item, rule.get('what_doesnt_count')):
            result.add(FLAG, item, yard, f'{item} does not count toward {rid} '
                       f"({rule.get('what_doesnt_count')})", rule_id=rid, counted=False)
            continue
        rx = _counts_regex(rule)
        if rx and not re.search(rx, item):
            result.add(FLAG, item, yard, f'{item} is not in what counts for {rid} ({rx})',
                       rule_id=rid, counted=False)
            continue

        kind = _rule_unit(rule)
        per_yard = 'per yard' in (rule.get('unit') or '').lower()
        key = (rid, yard) if per_yard else rid
        if line.get('counted') is not None:
            amount = line['counted']
        elif kind == 'pct' and _LINE_UNITS.get((line.get('unit') or '').lower()) != 'pct':
            if jm_truck_factors is None:
                jm_truck_factors = R.load_table('jm_truck_factors')
            pct = jm_truck_pct(item, jm_truck_factors)
            if pct is None:
                incomplete.add(key)
                result.add(FLAG, item, yard, f'no single active jm_truck_factors row for {item}; '
                           f'{rid} total is missing this line', rule_id=rid)
                continue
            amount = line['qty'] * pct
        elif kind == 'lb':
            weight = _line_weight(line, item_weights)
            if weight is None:
                incomplete.add(key)
                result.add(FLAG, item, yard, f'no active weight for {item} per '
                           f"{line.get('unit')}; {rid} total is missing this line", rule_id=rid)
                continue
            amount = line['qty'] * weight
        elif kind == 'usd':
            if line.get('amount') is None:
                incomplete.add(key)
                result.add(FLAG, item, yard, f'{rid} is a $ minimum and the line has no amount',
                           rule_id=rid)
                continue
            amount = line['amount']
        elif kind is not None and _LINE_UNITS.get((line.get('unit') or '').lower()) == kind:
            amount = line['qty']
        else:
            incomplete.add(key)
            result.add(FLAG, item, yard, f"{rid} is counted in {rule.get('unit')!r}; this line "
                       f"is in {line.get('unit')!r} and cannot be counted here", rule_id=rid)
            continue
        totals[key] = R.number(totals.get(key, 0) + amount)
        counted.setdefault(key, []).append(line)

    for key, total in totals.items():
        rid = key[0] if isinstance(key, tuple) else key
        rule = by_id[rid]
        limit = R.number(rule.get('minimum'))
        lt = rule.get('limit_type')
        if limit is None:
            continue
        if lt in _TOTAL_MIN_TYPES and total < limit:
            for line in counted[key]:
                result.add(BLOCK, line['item'], line.get('yard', ''),
                           f'{rid} {rule["vendor"]}: {total} counted vs minimum {limit} '
                           f'{rule["unit"]}; never a ready PO under the minimum',
                           rule_id=rid, total=total, minimum=limit)
        elif lt in _MAX_TYPES and total > limit:
            for line in counted[key]:
                result.add(BLOCK, line['item'], line.get('yard', ''),
                           f'{rid} {rule["vendor"]}: {total} over the maximum {limit} {rule["unit"]}',
                           rule_id=rid, total=total, maximum=limit)
        elif lt in _PER_ITEM_MIN_TYPES:
            per_item = {}
            for line in counted[key]:
                per_item[line['item']] = per_item.get(line['item'], 0) + line['qty']
            for line in counted[key]:
                if per_item[line['item']] < limit:
                    result.add(BLOCK, line['item'], line.get('yard', ''),
                               f'{rid}: {per_item[line["item"]]} of {line["item"]} vs minimum '
                               f'{limit} {rule["unit"]}', rule_id=rid, minimum=limit)
        if key in incomplete:
            result.add(FLAG, '', '', f'{rid} total {total} leaves out lines that could not be counted',
                       rule_id=rid)
    result.values['totals'] = totals
    return result


# ---------------------------------------------------------------------------
# Error 2: free stock
# ---------------------------------------------------------------------------

def check_free_stock(sheet_lines, stock_rows):
    """Judge on FREE stock = on hand minus allocated to sales orders.
    Block a sheet line whose stock figure is higher than free stock, or whose
    yard and item have no stock row (it cannot be checked).
    values['free'][(yard, item)] = free stock."""
    result = CheckResult('free_stock')
    free = {}
    for row in stock_rows:
        key = (row['yard'], row['item'])
        free[key] = free_stock(row.get('on_hand'), row.get('allocated'))
        if free[key] < 0:
            result.add(FLAG, row['item'], row['yard'], f'allocated {row.get("allocated")} is more '
                       f'than on hand {row.get("on_hand")}; check the sales orders', free=free[key])
    for line in sheet_lines:
        key = (line['yard'], line['item'])
        if key not in free:
            result.add(BLOCK, line['item'], line['yard'], 'no stock row for this yard and item; '
                       'free stock cannot be checked')
            continue
        used = line.get('stock_used')
        if used is not None and used > free[key]:
            result.add(BLOCK, line['item'], line['yard'], f'sheet used {used} but only {free[key]} is '
                       f'free (on hand minus allocated)', stock_used=used, free=free[key])
    result.values['free'] = free
    return result


# ---------------------------------------------------------------------------
# Error 3: transfers add nothing to network stock
# ---------------------------------------------------------------------------

def check_transfers_not_stock(item, yard_free_stock, open_pos, open_transfers,
                              sheet_network_supply=None):
    """Network supply = free stock at every yard + open POs. Transfers between
    yards add nothing. values['network_supply'] = that number.
    If the sheet states a network supply, it must equal this number."""
    result = CheckResult('transfers_not_stock')
    plan = plan_item({
        'item': item,
        'stock': [{'yard': y, 'on_hand': q, 'allocated': 0} for y, q in yard_free_stock.items()],
        'open_pos': open_pos,
        'open_transfers': open_transfers,
    })
    result.values['network_supply'] = plan['network_supply']
    result.values['transfers_ignored'] = plan['transfers_in_transit']
    if sheet_network_supply is not None and sheet_network_supply != plan['network_supply']:
        why = (' (transfers counted as new stock)'
               if sheet_network_supply == plan['network_supply'] + plan['transfers_in_transit']
               else '')
        result.add(BLOCK, item, '', f'sheet network supply {sheet_network_supply} vs '
                   f'{plan["network_supply"]} (free stock + open POs){why}',
                   sheet=sheet_network_supply, computed=plan['network_supply'])
    return result


# ---------------------------------------------------------------------------
# Error 4: customer POs are not stock
# ---------------------------------------------------------------------------

def check_customer_po(open_po_lines, customer_po_lines):
    """Customer PO lines are not stock: exclude them from on order and cover.
    values['on_order'][(yard, item)] = on order after the exclusion.

    customer_po_lines: {'po', 'yard', 'item', 'qty'} rows, either a list given
    in the input (the buyer-maintained list) or SV 908's Customer PO = Y lines
    (planner/sheet.py customer_po_lines_from_sv908, source 'SV 908'). Every
    exclusion is flagged for a person to confirm (the identification
    convention is still to be confirmed, decision record open items). Rows
    from SV 908 may also carry:
    - keep_on_order: a line linked only to a transfer order (stock bought for
      another yard). Not excluded; flagged (sheet.SV908_TRANSFER_LINKED_IS_CUSTOMER).
    - saved: a Saved PO (no PO number yet). SV 846 has open (issued) POs only,
      so there is nothing on order to exclude it from: flagged, nothing
      excluded, and it is never matched against another PO.
    - qty_in_po_unit: the quantity is BisTrack's Open Qty in the PO unit
      (stock-unit quantity 0, as on Saved POs); flagged.
    - reason: BisTrack's Customer PO Reason, named in the flag."""
    result = CheckResult('customer_po')
    remaining, why = {}, {}
    for c in customer_po_lines:
        unit = '; Saved PO: quantity in PO unit, may differ from stock unit' if c.get('qty_in_po_unit') else ''
        src = f" ({c['source']}: {c.get('reason') or 'no reason given'})" if c.get('source') else ''
        if c.get('keep_on_order'):
            result.add(FLAG, c['item'], c['yard'], f'PO {c["po"]}: {c["qty"]} linked to a transfer '
                       f'order{src}: kept in on order as stock bought for another yard (RULES.md 6.4, '
                       f'7.9, 8.5; question for Hugh/Max, not confirmed){unit}',
                       po=c['po'], kept=c['qty'])
            continue
        if c.get('saved'):
            result.add(FLAG, c['item'], c['yard'], f'Saved PO (no PO number yet): {c["qty"]} of '
                       f'{c["item"]} is a customer line{src}; nothing excluded, because SV 846 '
                       f'lists only issued POs, so it is not counted as on order{unit}',
                       po=c['po'], saved=c['qty'])
            continue
        key = (c['po'], c['yard'], c['item'])
        remaining[key] = remaining.get(key, 0) + c['qty']
        w = why.setdefault(key, {'source': c.get('source') or '', 'reasons': [], 'unit': ''})
        if c.get('reason') and c['reason'] not in w['reasons']:
            w['reasons'].append(c['reason'])
        if unit:
            w['unit'] = unit
    on_order = {}
    for line in open_po_lines:
        key = (line['yard'], line['item'])
        ckey = (line['po'], line['yard'], line['item'])
        customer = min(remaining.get(ckey, 0), line['qty'])
        if customer:
            remaining[ckey] -= customer
            w = why.get(ckey) or {}
            if w.get('source'):
                text = (f'PO {line["po"]}: {customer} excluded as a customer order ({w["source"]}: '
                        f'{", ".join(w["reasons"]) or "no reason given"}){w["unit"]}')
            else:
                text = (f'PO {line["po"]}: {customer} excluded as a '
                        f'customer order (buyer-maintained list; identification convention open)')
            result.add(FLAG, line['item'], line['yard'], text, po=line['po'], excluded=customer)
        on_order[key] = on_order.get(key, 0) + line['qty'] - customer
    for (po, yard, item), left in remaining.items():
        if left > 0:
            src = (why.get((po, yard, item)) or {}).get('source')
            if src:
                text = (f'{src} has {left} of {item} on PO {po} as a customer line with no '
                        f'matching open PO line in SV 846; check the PO')
            else:
                text = (f'customer list has {left} of {item} on PO {po} with no '
                        f'matching open PO line; the list may be stale')
            result.add(FLAG, item, yard, text, po=po, unmatched=left)
    result.values['on_order'] = on_order
    return result


# ---------------------------------------------------------------------------
# Error 5: whole packs and pallets
# ---------------------------------------------------------------------------

_SIMPLE_ORDER_BY = ('pallet', 'full_pallet', 'ctn', 'carton', 'box', 'case', 'bundle',
                    'lift', 'unit', 'multiple_of_10')


def _pack_multiple(row):
    if row['order_by'] in ('pallet', 'full_pallet'):
        return R.number(row.get('pallet_qty')) or R.number(row.get('pack_qty'))
    if row['order_by'] == 'multiple_of_10':
        return R.number(row.get('pack_qty')) or 10
    return R.number(row.get('pack_qty'))


def _applies_to_kind(row, kind):
    applies = row.get('applies_to', '')
    return applies == 'po_and_transfer' or applies == kind


def check_pack_size(order_lines, pack_sizes):
    """Block PO/transfer quantities that are not whole packs/pallets
    (pack_sizes.csv; active rows are used, pending rows are flagged when no
    active row covers the item). order_lines: [{'kind': 'po'|'transfer',
    'item', 'yard', 'qty', 'description'?}]. Rules whose order_by needs more
    than a multiple (bunks, trucks, sales-based) are flagged for a person."""
    result = CheckResult('pack_size')
    for line in order_lines:
        item, yard, kind = line['item'], line.get('yard', ''), line.get('kind', 'po')
        matches = [r for r in pack_sizes
                   if _applies_to_kind(r, kind)
                   and R.yard_in_scope(r.get('yard'), yard)
                   and R.item_matches(r, item, description=line.get('description', ''))]
        active = [r for r in matches if R.is_active(r)]
        if not active:
            for r in matches:
                if R.is_unusable_pending(r):
                    _unusable_flag(result, r, item, yard)
            continue
        multiples = {}
        for r in active:
            _pending_flag(result, r, item, yard)
            if r['order_by'] not in _SIMPLE_ORDER_BY:
                result.add(FLAG, item, yard, f"{r['rule_id']} order_by {r['order_by']!r} needs a "
                           f'person to check the quantity', rule_id=r['rule_id'])
                continue
            m = _pack_multiple(r)
            if not m:
                result.add(FLAG, item, yard, f"{r['rule_id']} has no pack quantity", rule_id=r['rule_id'])
                continue
            multiples.setdefault(m, []).append(r['rule_id'])
        if len(multiples) > 1:
            result.add(FLAG, item, yard, f'pack rules disagree: {multiples}; not picked (rule 11)',
                       conflict=multiples)
            continue
        for m, ids in multiples.items():
            if line['qty'] % m != 0:
                result.add(BLOCK, item, yard, f"{line['qty']} is not a whole pack of {m} "
                           f"({', '.join(ids)}); nearest {line['qty'] // m * m} or "
                           f"{(line['qty'] // m + 1) * m}", rule_id=ids[0], multiple=m)
    return result


# ---------------------------------------------------------------------------
# Error 6: only hub items on the hub sheet
# ---------------------------------------------------------------------------

_HUB_ROLES = ('hub_buys_for_network', 'transfer_source', 'pass_through', 'rides_hub_order')
_STOCKED_ELSEWHERE = ('stocked_at_one_yard', 'stocked_at_yard')


def _hub_row_matches(row, line):
    if R.item_matches(row, line['item']):
        return True
    cat = (line.get('category') or '').strip().lower()
    return (row.get('match_type') == 'category' and bool(cat)
            and row.get('category', '').strip().lower() == cat)


def check_hub_items(hub_sheet_lines, hub_items):
    """Block lines on a hub sheet that are not that hub's items
    (hub_items.csv: not_hub, stocked_at_one_yard elsewhere, another hub's
    item). A line whose item matches no row and carries no category cannot be
    placed, so it is flagged for a person (never guessed).
    hub_sheet_lines: [{'hub_yard', 'item', 'category'?, 'to_yard'?}]."""
    result = CheckResult('hub_items')
    for line in hub_sheet_lines:
        item, hub = line['item'], line['hub_yard']
        matches = [r for r in hub_items if _hub_row_matches(r, line)]
        for r in matches:
            if R.is_unusable_pending(r):
                _unusable_flag(result, r, item, hub)
        active = [r for r in matches if R.is_active(r)]
        for r in active:
            _pending_flag(result, r, item, hub)
        reasons = []
        for r in active:
            role, row_hub = r['hub_role'], r.get('hub_yard', '')
            if role == 'not_hub' and (not row_hub or row_hub == hub or r['match_type'] != 'category'):
                reasons.append((r['rule_id'], 'not a hub item'))
            elif role == 'direct_ship_not_hub' and line.get('to_yard') in R.split_list(r.get('spoke_yards')):
                reasons.append((r['rule_id'], f"{line.get('to_yard')} is direct ship, not hub"))
            elif role in _STOCKED_ELSEWHERE and row_hub and row_hub != hub:
                reasons.append((r['rule_id'], f'stocked at {row_hub}, never on {hub} hub sheet'))
        own = [r for r in active if r['hub_role'] in _HUB_ROLES and r.get('hub_yard') == hub]
        if not reasons and not own:
            other = [r for r in active if r['hub_role'] in _HUB_ROLES and r.get('hub_yard')]
            if other:
                reasons.append((other[0]['rule_id'], f"hub item of {other[0]['hub_yard']}, not {hub}"))
        for rid, why in reasons:
            result.add(BLOCK, item, hub, f'{item}: {why} ({rid})', rule_id=rid)
        if not reasons and not own:
            result.add(FLAG, item, hub, f'{item} matches no {hub} hub row by code; confirm its hub '
                       f'category (USG ACT, grid, ...) before it goes on the sheet')
    return result


# ---------------------------------------------------------------------------
# Error 7: email To and Cc
# ---------------------------------------------------------------------------

_NEVER = re.compile(r'never\s+(?:(cc|to)\s+)?([A-Za-z]+)', re.I)


def _names_in(text, names):
    return [n for n in names if re.search(r'\b' + re.escape(n) + r'\b', text or '')]


def _scope_applies(category_text, topic):
    """Does a routing row's category scope cover a message whose topic text is
    `topic`? Blank scope = every message. 'anything not X' covers messages
    whose topic does not name X."""
    if not (category_text or '').strip():
        return True
    topic = topic.lower()
    for kw in re.split(r'[,;]', category_text):
        kw = kw.strip().lower()
        if not kw:
            continue
        if kw.startswith('anything not '):
            if kw[len('anything not '):].strip() not in topic:
                return True
        elif re.search(r'\b' + re.escape(kw) + r'\b', topic):
            return True
    return False


def check_email_recipients(draft, email_routing, people):
    """Block To/Cc names the routing rules exclude (email_routing.csv,
    RULES.md 6.13). draft = {'message_type', 'yard', 'to': [...], 'cc': [...],
    'changed_yards'?: [...]}.

    - "never <person>" / "never cc <person>" rows whose scope covers the
      message: BLOCK.
    - A To name not on the message type's routing rows: BLOCK.
    - A Cc name that is neither on the message's rows nor the buyer-owner of a
      yard whose stock changes (6.13 yard rows): FLAG for a person.
    - A name not in people.csv: FLAG (no address on file).
    - A message type with no routing rows: FLAG (nothing to check against)."""
    result = CheckResult('email_recipients')
    names = [p['person'] for p in people if R.is_active(p)]
    mtype, yard = draft['message_type'], draft.get('yard', '')
    changed = draft.get('changed_yards') or ([yard] if yard else [])
    rows = [r for r in email_routing if R.is_active(r)]
    own = [r for r in rows if r['message_type'] == mtype and R.yard_in_scope(r.get('yard'), yard)
           and not (r.get('condition') or '').lower().startswith('never on')]
    topic = '; '.join(r.get('category_or_vendor', '') for r in own)
    if not own:
        result.add(FLAG, '', yard, f'no routing rows for message type {mtype!r}; a person picks '
                   f'the recipients')

    allowed_to, allowed_cc = set(), set()
    for r in own:
        allowed_to.update(_names_in(_NEVER.sub('', r.get('to_people', '')), names))
        allowed_cc.update(_names_in(_NEVER.sub('', r.get('cc_people', '')), names))
    for r in rows:
        if r['message_type'] == 'any' and r.get('yard') in changed:
            allowed_cc.update(_names_in(r.get('cc_people', ''), names))

    never = []   # (rule_id, field or None for both, person)
    for r in rows:
        if r['message_type'] not in ('any', mtype) or not R.yard_in_scope(r.get('yard'), yard):
            continue
        if not _scope_applies(r.get('category_or_vendor'), topic):
            continue
        for col, default_field in (('to_people', 'to'), ('cc_people', 'cc'), ('condition', None)):
            for m in _NEVER.finditer(r.get(col) or ''):
                fld = (m.group(1) or '').lower() or default_field
                never.append((r['rule_id'], fld, m.group(2)))

    seen = set()

    def block(person, fld, msg, **detail):
        if (person, fld, BLOCK) not in seen:
            seen.add((person, fld, BLOCK))
            result.add(BLOCK, '', yard, msg, person=person, field=fld, **detail)

    for fld in ('to', 'cc'):
        for person in draft.get(fld, []):
            for rid, nfld, nperson in never:
                if nperson == person and (nfld is None or nfld == fld):
                    block(person, fld, f'{person} must never be {fld.upper()} on {mtype} ({rid})',
                          rule_id=rid)
            if person not in names:
                result.add(FLAG, '', yard, f'{person} is not in people.csv', person=person, field=fld)
            if own and fld == 'to' and person not in allowed_to:
                block(person, fld, f'{person} is not a To recipient for {mtype}')
            if own and fld == 'cc' and person not in allowed_cc and person not in allowed_to \
                    and (person, fld, BLOCK) not in seen:
                result.add(FLAG, '', yard, f'{person} on Cc is not on the routing rows or a '
                           f'changed yard buyer-owner (6.13); confirm', person=person, field=fld)
    return result


# ---------------------------------------------------------------------------
# Error 8: transfers that make sense
# ---------------------------------------------------------------------------

def _row_free(row):
    if 'free' in row:
        return row['free']
    return free_stock(row.get('on_hand'), row.get('allocated'))


def check_transfer_sense(transfers, yard_rows):
    """Block transfers that make no sense (RULES.md 3.8, 10.10): receiving
    yard sold 0 in 12 months, receiving yard above its min, ends over its max,
    sender drops below its min or ships more than it has free. A yard with no
    row cannot be checked (block). Min/max are checked only where the yard row
    carries them. Steel in 10s is checked by check_pack_size."""
    result = CheckResult('transfer_sense')
    by_key = {(r['yard'], r['item']): r for r in yard_rows}
    for t in transfers:
        item, src, dst, qty = t['item'], t['from'], t['to'], t['qty']
        to_row, from_row = by_key.get((dst, item)), by_key.get((src, item))
        if to_row is None:
            result.add(BLOCK, item, dst, f'no stock/sales row for {item} at {dst}; transfer cannot be checked')
        else:
            sold = to_row.get('sold_12m')
            if sold is None:
                result.add(BLOCK, item, dst, f'12-month sales at {dst} unknown; transfer cannot be checked')
            elif sold <= 0:
                result.add(BLOCK, item, dst, f'{dst} sold no {item} in 12 months; a transfer will not move it',
                           sold_12m=sold)
            free_to = _row_free(to_row)
            if to_row.get('min') is not None and free_to > to_row['min']:
                result.add(BLOCK, item, dst, f'{dst} has {free_to} free, above its min {to_row["min"]}')
            if to_row.get('max') is not None and free_to + qty > to_row['max']:
                result.add(BLOCK, item, dst, f'{dst} would hold {free_to + qty}, over its max {to_row["max"]}')
        if from_row is None:
            result.add(BLOCK, item, src, f'no stock row for {item} at {src}; transfer cannot be checked')
        else:
            free_from = _row_free(from_row)
            if qty > free_from:
                result.add(BLOCK, item, src, f'{src} ships {qty} but has {free_from} free')
            elif from_row.get('min') is not None and free_from - qty < from_row['min']:
                result.add(BLOCK, item, src, f'{src} drops to {free_from - qty}, below its min {from_row["min"]}')
    return result


# ---------------------------------------------------------------------------
# Error 9: old notes never shown as current
# ---------------------------------------------------------------------------

def check_note_currency(sheet_notes, rules, run_date, notes_archive=None):
    """Flag any note shown on a sheet that is not a current rule: buyers.json
    notes are dated status notes, not rules (Max 2026-12-14 Q22: all archived
    to notes_archive.csv), and any note older than an active rule for the same
    item. rules: rows of any rules table with item (code or regex) and
    source_date. Dates are ISO strings."""
    result = CheckResult('note_currency')
    archive = notes_archive or []
    for note in sheet_notes:
        item, yard = note['item'], note.get('yard', '')
        ndate = note.get('note_date') or ''
        if not ndate:
            result.add(FLAG, item, yard, 'note has no date; cannot be shown as current')
        if 'buyers.json' in (note.get('source') or ''):
            result.add(FLAG, item, yard, f'buyers.json note dated {ndate or "?"}: archived '
                       f'(Q22), a status note, not a current rule', source=note.get('source'))
        for a in archive:
            if a.get('item') == item and a.get('yard') in (yard, 'ALL', ''):
                result.add(FLAG, item, yard, f"note is archived as {a['rule_id']} (retired)",
                           rule_id=a['rule_id'])
        for r in rules:
            if not R.is_active(r) or not R.item_matches(r, item):
                continue
            rdate = r.get('source_date') or ''
            if ndate and rdate and rdate > ndate and rdate <= run_date:
                result.add(FLAG, item, yard, f"note of {ndate} is older than rule {r['rule_id']} "
                           f'({rdate}); the rule wins', rule_id=r['rule_id'], rule_date=rdate)
        if ndate and ndate > run_date:
            result.add(FLAG, item, yard, f'note dated {ndate} is after the run date {run_date}')
    return result


# ---------------------------------------------------------------------------
# Error 10: same input, same output
# ---------------------------------------------------------------------------

def check_deterministic(plan_inputs, runs=2, plan=plan_item):
    """Run the plan for the same inputs `runs` times, each time on a fresh
    copy with the input rows in a different order (row order must not change
    the answer). values['outputs'] = the outputs as canonical JSON; a block
    finding if they differ or if the plan changed its input."""
    result = CheckResult('deterministic')
    before = json.dumps(plan_inputs, sort_keys=True, default=str)
    outputs = []
    for i in range(runs):
        inputs = copy.deepcopy(plan_inputs)
        for k, v in inputs.items():
            if isinstance(v, list) and v:
                s = i % len(v)
                inputs[k] = v[s:] + v[:s]
        outputs.append(json.dumps(plan(inputs), sort_keys=True, default=str))
    if json.dumps(plan_inputs, sort_keys=True, default=str) != before:
        result.add(BLOCK, plan_inputs.get('item', ''), '', 'the plan changed its own input')
    if len(set(outputs)) > 1:
        result.add(BLOCK, plan_inputs.get('item', ''), '',
                   f'{len(set(outputs))} different answers from the same input')
    result.values['outputs'] = outputs
    return result


# ---------------------------------------------------------------------------
# Error 11: GJ hub min/max finished
# ---------------------------------------------------------------------------

def _active_by_key(minmax_overrides):
    out = {}
    for r in minmax_overrides:
        if R.is_active(r):
            out.setdefault((r['yard'], r['item']), []).append(r)
    return out


def check_gj_hub_minmax(sheet_minmax, minmax_overrides, hub_yard='Grand Junction',
                        scope_items=None):
    """GJ hub min/max: block GJ hub items whose agreed active min/max is
    missing from the sheet or differs from it; flag items whose rows are open
    questions or pending (never use them). values['applied'] maps
    (yard, item) -> (min, max) from active rows only; retired rows are ignored.
    Since Max 2026-12-14 Q13/Q19, GJ 2310 is 80/160 and the GJ hub defaults
    are active (MM0646 to MM0664).

    Scope: every (yard, item) with a gj_hub_defaults row (source_ref), in any
    status, at the hub yard. The value used is the one active row for that
    yard and item, whatever its source (so MM0678 replaces the retired
    MM0640 for 2310). Any other sheet line at the hub yard is also compared
    with its active row where one exists.

    scope_items (PR #40): the GJ hub default items this sheet must carry when
    the hub work is split over several workbooks (insulation; ACT / grid and
    the rest). None: every GJ hub default. Items outside it are not required
    here (the other workbook carries them), but any of them shown on this
    sheet is still compared with its agreed row."""
    result = CheckResult('gj_hub_minmax')
    active = _active_by_key(minmax_overrides)
    scope = sorted({(r['yard'], r['item']) for r in minmax_overrides
                    if r['yard'] == hub_yard and r.get('source_ref', '').startswith('gj_hub_defaults')
                    and (scope_items is None or r['item'] in scope_items)})
    keys = scope + sorted(k for k in sheet_minmax if k[0] == hub_yard and k not in scope)
    applied = {}
    for key in keys:
        yard, item = key
        rows = active.get(key, [])
        if len(rows) > 1:
            result.add(FLAG, item, yard, f"two active min/max rows {[r['rule_id'] for r in rows]}; "
                       f'not picked (rule 11)')
            continue
        if not rows:
            for r in minmax_overrides:
                if (r['yard'], r['item']) == key and R.is_unusable_pending(r):
                    _unusable_flag(result, r, item, yard)
            continue
        row = rows[0]
        want = (R.number(row['min_qty']), R.number(row['max_qty']))
        applied[key] = want
        _pending_flag(result, row, item, yard)
        have = sheet_minmax.get(key)
        if have is None:
            if key in scope:
                result.add(BLOCK, item, yard, f'agreed {want[0]}/{want[1]} ({row["rule_id"]}) is '
                           f'missing from the sheet', rule_id=row['rule_id'], agreed=want)
        elif tuple(have) != want:
            result.add(BLOCK, item, yard, f'sheet shows {have[0]}/{have[1]}, agreed is '
                       f'{want[0]}/{want[1]} ({row["rule_id"]})', rule_id=row['rule_id'],
                       sheet=tuple(have), agreed=want)
    result.values['applied'] = applied
    return result


# ---------------------------------------------------------------------------
# Error 12: Hugh's load checked line by line
# ---------------------------------------------------------------------------

def _yes(value):
    return str(value).strip().lower() in ('y', 'yes', 'true', '1')


def check_load_line_by_line(load_rows, minmax_overrides, bistrack_rows, yards=None):
    """Check every line of Hugh's load file (BranchCode, ProductCode,
    StockLevelMin, StockLevelMax, Stocked) against approved min/max and
    against what BisTrack shows afterwards (SV 893). Block unapproved lines;
    flag lines BisTrack did not take. yards defaults to rules/yards.csv.

    - No active min/max row for the yard and item, or the load differs from
      it: BLOCK (only reviewed lines and Max decisions go in a load).
    - Active row with pending_on (e.g. GJ 3210 0/0 waits on the next load):
      FLAG with the pending text.
    - SV 893 missing the line or showing other numbers or Stocked: FLAG."""
    result = CheckResult('load_line_by_line')
    yard_rows = yards if yards is not None else R.load_table('yards', status=R.ACTIVE)
    yard_by_code = {str(y['yard_code']): y['yard'] for y in yard_rows if R.is_active(y)}
    active = _active_by_key(minmax_overrides)
    after = {(r['yard'], r['item']): r for r in bistrack_rows}
    checked = 0
    for line in load_rows:
        checked += 1
        item = line['ProductCode']
        yard = yard_by_code.get(str(line['BranchCode']))
        if yard is None:
            result.add(BLOCK, item, '', f"unknown BranchCode {line['BranchCode']!r}")
            continue
        loaded = (R.number(line['StockLevelMin']), R.number(line['StockLevelMax']))
        rows = active.get((yard, item), [])
        if len(rows) != 1:
            msg = ('no approved min/max row' if not rows else
                   f"two active rows {[r['rule_id'] for r in rows]} (rule 11)")
            result.add(BLOCK, item, yard, f'load line {loaded[0]}/{loaded[1]}: {msg}; not approved')
        else:
            row = rows[0]
            approved = (R.number(row['min_qty']), R.number(row['max_qty']))
            if loaded != approved:
                result.add(BLOCK, item, yard, f'load line {loaded[0]}/{loaded[1]} is not the approved '
                           f'{approved[0]}/{approved[1]} ({row["rule_id"]})', rule_id=row['rule_id'],
                           loaded=loaded, approved=approved)
            _pending_flag(result, row, item, yard)
        bt = after.get((yard, item))
        if bt is None:
            result.add(FLAG, item, yard, 'not in SV 893 after the load')
            continue
        shown = (R.number(bt.get('min')), R.number(bt.get('max')))
        if shown != loaded:
            result.add(FLAG, item, yard, f'BisTrack shows {shown[0]}/{shown[1]} after the load, '
                       f'the load had {loaded[0]}/{loaded[1]}: BisTrack did not take it',
                       bistrack=shown, loaded=loaded)
        if 'Stocked' in line and 'stocked' in bt and _yes(line['Stocked']) != _yes(bt['stocked']):
            result.add(FLAG, item, yard, f"Stocked {line['Stocked']} in the load, {bt['stocked']} in BisTrack")
    result.values['lines_checked'] = checked
    return result


# ---------------------------------------------------------------------------
# Error 13: cut-off or oversized pulls
# ---------------------------------------------------------------------------

_TRUNCATION_NOTE = re.compile(r'truncat|cut off|output limit', re.I)


def check_pull_complete(pull, max_chars=80000):
    """Raise PullIncompleteError when a pull is cut off (truncation note, last
    row cut mid-row, fewer rows than reported) or over max_chars. Otherwise
    return the parsed rows. Never return zeros for rows that were lost.

    pull = {'view', 'reported_rows', 'text'} (CSV text with a header row).
    The truncation note pattern is a placeholder until a real connector note
    is seen; the API client (bistrack/client.py) raises its own
    IncompletePullError and never produces this text."""
    view, text = pull.get('view'), pull.get('text')
    if text is None:
        raise PullIncompleteError(f'SmartView {view}: no text')
    if len(text) > max_chars:
        raise PullIncompleteError(f'SmartView {view}: {len(text)} characters, over {max_chars}; '
                                  f'pull it to a file page by page instead')
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise PullIncompleteError(f'SmartView {view}: empty pull')
    if _TRUNCATION_NOTE.search(lines[-1]):
        raise PullIncompleteError(f'SmartView {view}: ends with a truncation note')
    if not text.rstrip(' ').endswith('\n'):
        raise PullIncompleteError(f'SmartView {view}: last row does not end with a line break (cut mid-row)')
    reader = csv.reader(io.StringIO('\n'.join(lines)))
    header = next(reader)
    parsed = []
    for n, rec in enumerate(reader, start=2):
        if len(rec) != len(header):
            raise PullIncompleteError(f'SmartView {view}: line {n} has {len(rec)} fields, '
                                      f'header has {len(header)}')
        parsed.append(dict(zip(header, rec)))
    reported = pull.get('reported_rows')
    if reported is None:
        raise PullIncompleteError(f'SmartView {view}: no reported row count to check against')
    if len(parsed) != reported:
        raise PullIncompleteError(f'SmartView {view}: {len(parsed)} rows parsed, {reported} reported')
    return parsed


# ---------------------------------------------------------------------------
# Error 14 (decision record decision 3): Stocked Y with 0/0
# ---------------------------------------------------------------------------

def check_stocked_zero_minmax(setup_rows, minmax_overrides=None):
    """Flag any item with Stocked = Y and min 0 / max 0 at a yard (SV 893).

    How a rule-table 0/0 override is treated (decided here for Session 7,
    after Max 2026-12-14 Q16 set GJ 3210 to 0/0, MM0679):
    - Decision record decision 3 flags every Stocked Y 0/0 item and names no
      exception, so an active 0/0 row in minmax_overrides never silences the
      flag. The finding stays a FLAG (never a block) and its detail carries
      the override's rule_id and decision_ref, so the reader sees the 0/0 is
      approved and only the Stocked setting needs a look. Nobody has said
      whether such an item should become Stocked N; the check does not
      suggest it.
    - While BisTrack still shows the old numbers (GJ 3210 is 9/13 until the
      next all-yards load), SV 893 is not 0/0, so this check does not fire.
      The planner uses the active rule-table 0/0, and the BisTrack mismatch
      is reported by check_load_line_by_line as a FLAG carrying the row's
      pending_on text, never as a block.
    - minmax_overrides is optional so the Session 6 call
      check_stocked_zero_minmax(setup_rows) keeps working.
    """
    result = CheckResult('stocked_zero_minmax')
    active = _active_by_key(minmax_overrides or [])
    for row in setup_rows:
        mn, mx = R.number(row.get('min')), R.number(row.get('max'))
        if not (_yes(row.get('stocked')) and mn == 0 and mx == 0):
            continue
        detail = {}
        for r in active.get((row['yard'], row['item']), []):
            if (R.number(r['min_qty']), R.number(r['max_qty'])) == (0, 0):
                detail = {'rule_id': r['rule_id'], 'decision_ref': r.get('decision_ref', '')}
        note = (f" (0/0 approved in {detail['rule_id']}; check the Stocked setting)"
                if detail else '')
        result.add(FLAG, row['item'], row['yard'], f'Stocked Y with min 0 / max 0{note}', **detail)
    return result
