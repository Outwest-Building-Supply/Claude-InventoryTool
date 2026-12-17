"""Suggested order / transfer quantity for one item at one yard (pure function).

suggest(request, data, rules) reads only its arguments and returns a
Suggestion: a number (or None), the rule ids and reasons it used, flags for a
person, and, when it gives no number, why (needs_decision / needs_data /
hold / not_built). It never reads the clock, the network or a random source,
and row order does not change the answer (error 10).

The suggestion sits BESIDE the buyer's quantity; it never replaces it.

Recorded rules it follows (sources in brackets):
- Position = free stock (on hand minus allocated) + open POs at the yard after
  the customer PO exclusion + open transfers into the yard.
  [RULES.md 3.1, 8.5, 8.6; error 2 and 4; planner/plan.py free_stock;
  planner/checks.py check_customer_po]
- Order only when the position is at or below min; then order up to max.
  [RULES.md 3.8 "at or below min"; original/gen.py:196-197, 239-240]
- Min/max: an active minmax_overrides row wins over BisTrack on a PO line.
  [RULES.md 1.6, 9.1; original/check.py:41-42; original/gen.py:236-238;
  planner/checks.py check_stocked_zero_minmax docstring (MM0679)]
- With no active override: the planner's own min/max from planner.html
  (planner/planner_minmax.py), when the optional dataset 'planner_minmax' is
  given and has the (yard, item). Used like an override: a flag (not a stop)
  when SV 893 differs on a PO; on a transfer a disagreement is the same open
  decision as override vs BisTrack (rule 11). A planner row with stock False
  (the page shows no min/max) is 0/0. Not in planner.html: no number, as
  before. A skip with no skip_duration still wins (skip_vs_override is about
  override rows only). [RULES.md 1.6, 2.7; original/calc.js]
- 0/0 means order on demand: nothing suggested. [RULES.md 10.6]
- Skips: permanent skips and skips with no duration give 0; an unexpired
  one-time hold gives no number until its date; an expired hold is ignored.
  [rules/README.md "Skips vs min/max (Q18)" and "Flag, no suggestion, until a
  date"; RULES.md 9.7, 9.8]
- Whole packs from pack_sizes.csv (active rows, po / transfer), rounded up.
  Explicit order_by rules: nearest full pallet at least 1 (Western Interior
  grid), whole trucks nearest at least 1 (58F12), one lift per order (CCW),
  board by the bunk, container items in full pallets of 48 when the yard sells
  a pallet in about 3 months, else loose boxes. Two active pack rules that
  disagree: no number (rule 11).
  [RULES.md 3.7, 7.5, 11.1, 14; original/gen.py:152-166, 241, 245-247, 290-292]
- Ending over max after rounding up: a PO may end at most 10% over max
  (original/check.py:44, RULES.md 3.7 "not far over max"); a transfer must end
  at or under max (RULES.md 3.8, planner/checks.py check_transfer_sense).
  Beyond that, rounding up and staying under max conflict: no number, both
  candidates listed.
- Per-item vendor minimum (vendor_minimums limit_type pack_min) raises the
  quantity to the minimum. Order-level minimums are only flagged: the whole
  order is checked by check_vendor_minimum. [RULES.md 14; error 1]
- Per-item storage caps (storage_caps.csv) cut the quantity to what fits,
  in whole packs. Aggregate caps (all board, by length) are flagged.
  [RULES.md 11.2, 11.3]
- Transfers: the receiving yard must have sold the item in 12 months; the
  sender stays at or above its min and ships only free stock, in whole packs.
  Durango is a last-resort sender. [RULES.md 3.8, 10.10, 10.11]
- Never-out items: network supply (planner/plan.py plan_item) is shown and
  the run-out test is flagged as not built. [never_out.csv]

- Hub POs cover their yards (RULES.md 7.9), when the caller passes
  request['spoke_needs'] (planner/order_sheets.py does, for a PO at a yard
  that other yards get the item from by transfer or ride on). Each spoke's
  need is that spoke's own suggestion under these same rules (a transfer:
  the whole-pack need before the hub's spare caps it; a line that rides the
  hub order: its PO quantity). The transfers T come out of the hub's
  position; if that leaves the hub at or below its min, the hub orders up to
  max from there: (max - position) + T, noted with the yards. Ceiling tile
  (ACT) hub POs use the same sum (7.9, second sentence). A spoke with no
  number adds nothing and is flagged; it is never guessed.

Not built here (flagged or listed in STATUS.md): weeks-of-cover caps (16
weeks at winter pace, 90 days; RULES.md 3.8, 8.3), "no other yard over max"
for POs, the network check before a hub PO (RULES.md 7.10: 13-week sales are
not in the data and "weeks of cover" is not defined), truck building (JM,
GMC, Westpac), skip rows matched by supplier, line group, brand or product
group.
"""
import json
import math
from dataclasses import asdict, dataclass, field

from . import checks as C
from . import rules as R
from .plan import free_stock, plan_item

PO = 'po'
TRANSFER = 'transfer'

# Named decisions this module waits on (listed in STATUS.md and
# docs/pending-answers.md). Each Suggestion that hits one carries its key.
OPEN_DECISIONS = {
    'minmax_source_no_override': (
        'Min/max for an item with no active minmax_overrides row: RULES.md 1.6 says the '
        "planner's own min/max, not BisTrack's (SV 893). Settled for items in planner.html when "
        "the planner_minmax dataset is given; still open for items not in it."),
    'transfer_minmax_override_vs_bistrack': (
        'On a transfer, an active minmax_overrides row and BisTrack (SV 893) disagree: '
        'which wins is not decided (STATUS.md, sheet builder open item 5).'),
    'rounding_over_max': (
        'Rounding up to a whole pack ends over max (PO: more than 10% over; transfer: any): '
        'RULES.md 3.7 whole packs vs 3.8 ends at or under max.'),
    'pack_rules_disagree': 'Two active pack_sizes rows give different multiples (rule 11).',
    'skip_vs_override': ('A skip row with no skip_duration covers an item that also has an '
                         'active non-zero min/max override (rules/README.md says they do not '
                         'overlap; today only GJ DVTF: SK0238 vs MM0647).'),
    'history_merge_undecided': ('12-month sales are 0 and an undecided history merge '
                                '(HM0002 / HM0003) touches the item.'),
    'missing_data': ('Input data needed for the number is missing; whether that blocks the '
                     'draft or only flags it is not decided (STATUS.md, sheet builder item 2).'),
}
UNDECIDED_MERGES = ('HM0002', 'HM0003')
SKIP_ZERO_TYPES = ('skip', 'not_stocked', 'exclude', 'leave_alone', 'no_reorder', 'sell_down')
_CEIL_ORDER_BY = C._SIMPLE_ORDER_BY + ('bunk',)
_NOT_BUILT_ORDER_BY = ('jm_truck', 'full_truck_28_pallets', 'truck')
_ORDER_LEVEL_MINIMUMS = C._TOTAL_MIN_TYPES + ('lowest_ordered',)
PO_OVER_MAX_TOLERANCE = 1.1   # original/check.py:44 (n + q > max * 1.1 fails)
CEILING_TILE = 'act'          # hub_items HB0001 category (RULES.md 7.9 second sentence)
NETWORK_CHECK_NOT_BUILT = (
    'RULES.md 7.10 network check not applied: 13-week sales are not in the loaded data (only '
    "SV 894 12-month sales) and 'weeks of cover' is not defined (stock only or with open POs "
    'and transfers, at which pace), so 8+ weeks of network cover, moving spare stock instead '
    'of buying and pulling from over-max spokes first are not checked; hub order emails from '
    'every item in the category at all five yards are not built')
NO_PLANNER_MINMAX = ("no approved min/max (active minmax_overrides row); the planner's own "
                     "min/max is not rebuilt and BisTrack's is not used instead")
NOT_IN_PLANNER = ("no approved min/max (active minmax_overrides row) and the item is not in "
                  "planner.html; BisTrack's is not used instead")
PLANNER_SOURCE = 'planner'   # rule id used for a min/max from planner.html
PLANNER_SOURCE_TEXT = 'planner.html (RULES.md 1.6: min/max from the planner, not BisTrack)'


@dataclass
class Suggestion:
    item: str
    yard: str                     # where the stock lands
    kind: str                     # po / transfer
    from_yard: str = ''
    qty: float = None             # None: no number (see status and open)
    status: str = ''              # suggested / zero / hold / needs_decision / needs_data / not_built
    rule_ids: list = field(default_factory=list)
    reasons: list = field(default_factory=list)
    flags: list = field(default_factory=list)
    open: list = field(default_factory=list)       # why there is no number
    decisions: list = field(default_factory=list)  # OPEN_DECISIONS keys hit
    figures: dict = field(default_factory=dict)

    def as_dict(self):
        return json.loads(json.dumps(asdict(self), sort_keys=True, default=str))


class _Out:
    def __init__(self, s):
        self.s = s
        self.no_number = None      # (status, text)

    def use(self, rule_id, text):
        if rule_id and rule_id not in self.s.rule_ids:
            self.s.rule_ids.append(rule_id)
        self.s.reasons.append(f'{rule_id}: {text}' if rule_id else text)

    def flag(self, text):
        if text not in self.s.flags:
            self.s.flags.append(text)

    def stop(self, status, text, decision=None):
        """No number. The first stop sets the status; every reason is kept."""
        self.s.open.append(text)
        if decision and decision not in self.s.decisions:
            self.s.decisions.append(decision)
        rank = ('needs_decision', 'needs_data', 'hold', 'not_built')
        if self.no_number is None or rank.index(status) < rank.index(self.no_number):
            self.no_number = status

    def finish(self, qty=None, status=None):
        if self.no_number:
            self.s.qty, self.s.status = None, self.no_number
        else:
            self.s.qty, self.s.status = qty, status or ('suggested' if qty else 'zero')
        return self.s


def _sorted(rows):
    return sorted((dict(r) for r in rows or []), key=lambda r: json.dumps(r, sort_keys=True, default=str))


def _ceil_to(q, m):
    return int(math.ceil(q / m)) * m


def _floor_to(q, m):
    return int(math.floor(q / m)) * m


# ---------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------

def _skips(rules, item, yard, run_date, description, category):
    """Active skip rows that cover the item at the yard and apply on run_date."""
    out = []
    for row in rules.get('item_skips', []):
        if not R.is_active(row) or not R.yard_in_scope(row.get('yard'), yard):
            continue
        if row.get('match_type') == 'category':
            hit = R.category_matches(row, category)
        else:
            hit = R.item_matches(row, item, description=description)
        if not hit:
            continue
        expires = row.get('expires_on') or ''
        if row.get('skip_duration') == 'one_time' and expires and expires <= run_date:
            continue   # expired hold: not applied (rules/README.md)
        out.append(row)
    return sorted(out, key=lambda r: r['rule_id'])


def _planner_figures_text(pf):
    parts = []
    for key, label in (('dwF', 'plan/wk'), ('ss', 'safety'), ('lot', 'lot'), ('Lm', 'lead days')):
        v = (pf or {}).get(key)
        if isinstance(v, (int, float)):
            parts.append(f'{label} {v:.3g}' if isinstance(v, float) else f'{label} {v}')
    return f" ({', '.join(parts)})" if parts else ''


def _planner_minmax(planner, setup, bt, item, yard, kind, out, role):
    """No active override: the planner's own min/max (planner.html, RULES.md 1.6)
    when the planner_minmax dataset has the (yard, item). Returns (min, max,
    'planner'), or None after a stop. planner: rows of the dataset (not None)."""
    key = str(item).strip().upper()
    prows = [r for r in planner if r.get('yard') == yard and str(r.get('item') or '').strip().upper() == key]
    if not prows:
        out.s.figures.setdefault('not_in_planner', []).append(yard)
        if bt is not None:
            out.s.figures.setdefault('bistrack_minmax', {})[yard] = [bt.get('min'), bt.get('max')]
            out.stop('needs_decision', f'{role}: no active min/max override and the item is not in '
                     f"planner.html; BisTrack shows {bt.get('min')}/{bt.get('max')} but RULES.md 1.6 "
                     f"says the planner's min/max, not BisTrack", 'minmax_source_no_override')
        else:
            out.stop('needs_decision' if setup is not None else 'needs_data',
                     f'{role}: no active min/max override, not in planner.html and no BisTrack '
                     'min/max' + ('' if setup is not None else ' (SV 893 not loaded)'),
                     'minmax_source_no_override' if setup is not None else 'missing_data')
        return None
    vals = {(r.get('min'), r.get('max'), bool(r.get('stock'))) for r in prows}
    if len(vals) > 1:
        out.stop('needs_decision', f'{role}: planner.html has {len(prows)} rows that disagree '
                 f'({sorted(vals, key=str)}); not picked (rule 11)')
        return None
    p = prows[0]
    stocked = bool(p.get('stock'))
    mn, mx = (p.get('min'), p.get('max')) if stocked else (0, 0)
    out.s.figures.setdefault('planner_minmax', {})[yard] = [mn, mx]
    if mn is None or mx is None:
        out.stop('needs_data', f'{role}: planner.html gives no number for its min/max (NaN in the '
                 'page: no season index, ABC or lead time)', 'missing_data')
        return None
    if setup is None and kind == TRANSFER:
        out.stop('needs_data', f'{role}: SV 893 min/max not loaded, so whether BisTrack agrees '
                 f'with the planner min/max cannot be seen', 'missing_data')
        return None
    if bt is not None and (R.number(bt.get('min')), R.number(bt.get('max'))) != (mn, mx):
        text = (f'{role}: planner.html min/max is {mn}/{mx}, BisTrack (SV 893) shows '
                f"{bt.get('min')}/{bt.get('max')}")
        if kind == TRANSFER:
            out.stop('needs_decision', text + '; which wins on a transfer is not decided',
                     'transfer_minmax_override_vs_bistrack')
            return None
        out.flag(text + '; the planner min/max is used (RULES.md 1.6)')
    if stocked:
        out.use(PLANNER_SOURCE, f'{role} min/max {mn}/{mx} from {PLANNER_SOURCE_TEXT}'
                + _planner_figures_text(p.get('figures')))
    else:
        out.use(PLANNER_SOURCE, f'{role}: planner.html shows no min/max (fewer orders than its '
                f'stocking threshold: order on demand), taken as 0/0 ({PLANNER_SOURCE_TEXT})')
    return mn, mx, PLANNER_SOURCE


def _minmax(rules, setup, item, yard, kind, out, role, planner=None):
    """(min, max, source) for one yard, or None after a stop. role: text for messages.
    planner: rows of the optional planner_minmax dataset (None: not given)."""
    rows = [r for r in rules.get('minmax_overrides', [])
            if R.is_active(r) and r['yard'] == yard and r['item'] == item]
    bt = None
    if setup is not None:
        bt = next((r for r in setup if r['yard'] == yard and r['item'] == item), None)
    if len(rows) > 1:
        out.stop('needs_decision', f"{role}: two active min/max rows "
                 f"{[r['rule_id'] for r in rows]} (rule 11)")
        return None
    if not rows and planner is not None:
        return _planner_minmax(planner, setup, bt, item, yard, kind, out, role)
    if rows:
        row = rows[0]
        mn, mx = R.number(row['min_qty']), R.number(row['max_qty'])
        if R.pending_text(row):
            out.flag(f"{row['rule_id']} is used but still waits on: {R.pending_text(row)}")
        if setup is None and kind == TRANSFER:
            out.stop('needs_data', f'{role}: SV 893 min/max not loaded, so whether BisTrack '
                     f"agrees with {row['rule_id']} cannot be seen", 'missing_data')
            return None
        if bt is not None and (R.number(bt.get('min')), R.number(bt.get('max'))) != (mn, mx):
            text = (f"{role}: {row['rule_id']} is {mn}/{mx}, BisTrack (SV 893) shows "
                    f"{bt.get('min')}/{bt.get('max')}")
            if kind == TRANSFER:
                out.stop('needs_decision', text + '; which wins on a transfer is not decided',
                         'transfer_minmax_override_vs_bistrack')
                return None
            out.flag(text + '; the override is used (RULES.md 1.6, 9.1)')
        out.use(row['rule_id'], f'{role} min/max {mn}/{mx} (minmax_overrides; RULES.md 1.6, 9.1)')
        return mn, mx, row['rule_id']
    if bt is not None:
        out.s.figures.setdefault('bistrack_minmax', {})[yard] = [bt.get('min'), bt.get('max')]
        out.stop('needs_decision', f'{role}: no active min/max override; BisTrack shows '
                 f"{bt.get('min')}/{bt.get('max')} but RULES.md 1.6 says the planner's min/max, "
                 f'not BisTrack, until the all-yards load is confirmed', 'minmax_source_no_override')
    else:
        out.stop('needs_decision' if setup is not None else 'needs_data',
                 f'{role}: no active min/max override and no BisTrack min/max'
                 + ('' if setup is not None else ' (SV 893 not loaded)'),
                 'minmax_source_no_override' if setup is not None else 'missing_data')
    return None


def _pack_rule(rules, item, yard, kind, from_yard, description, category, out):
    """The one pack rule that applies, or None (no rule, or after a stop).
    Returns (order_by, multiple, rule_id, row)."""
    rows = []
    for r in rules.get('pack_sizes', []):
        if not C._applies_to_kind(r, kind):
            continue
        in_scope = R.yard_in_scope(r.get('yard'), yard) or (
            kind == TRANSFER and from_yard and r.get('yard') and R.yard_in_scope(r['yard'], from_yard))
        if not in_scope:
            continue
        if R.item_matches(r, item, description=description) or \
                (r.get('match_type') == 'category' and R.category_matches(r, category)):
            rows.append(r)
    rows.sort(key=lambda r: r['rule_id'])
    for r in rows:
        if R.is_unusable_pending(r):
            out.flag(f"{r['rule_id']} is {r.get('status')}, not used: {R.pending_text(r) or 'value missing'}")
    active = [r for r in rows if R.is_active(r)]
    if not active:
        return None
    specs = {}
    for r in active:
        if R.pending_text(r):
            out.flag(f"{r['rule_id']} is used but still waits on: {R.pending_text(r)}")
        ob = r['order_by']
        if ob in ('nearest_full_pallet_min_1',):
            m = R.number(r.get('pallet_qty')) or R.number(r.get('pack_qty'))
        elif ob in ('whole_truck_nearest_min_1', 'cap_per_order', 'bunk'):
            m = R.number(r.get('pack_qty'))
        elif ob == 'full_pallet_if_yard_sells_a_pallet_in_3_months_else_loose_boxes':
            m = R.number(r.get('pallet_qty')) or R.number(r.get('pack_qty'))
        elif ob == 'full_or_half_bunk_round_up_to_10':
            m = None   # ClarkDietrich bunk sizes are not in the rules data (STATUS.md (d))
        elif ob in _CEIL_ORDER_BY:
            m = C._pack_multiple(r)
        else:
            m = None
        specs.setdefault((ob, m), []).append(r)
    if len(specs) > 1:
        out.stop('needs_decision', 'pack rules disagree: ' + '; '.join(
            f"{', '.join(x['rule_id'] for x in rs)} {ob} {m}" for (ob, m), rs in sorted(
                specs.items(), key=lambda kv: kv[1][0]['rule_id'])) + ' (rule 11)', 'pack_rules_disagree')
        return None
    (ob, m), rs = next(iter(specs.items()))
    rid = rs[0]['rule_id']
    if ob in _NOT_BUILT_ORDER_BY:
        out.stop('not_built', f'{rid}: {ob}; the quantity is set when the truck is built across '
                 f'lines, not per item')
        return None
    if ob == 'full_or_half_bunk_round_up_to_10':
        out.flag(f'{rid}: bunk size unknown (ClarkDietrich counts not in the rules data); in 10s '
                 f'for now (RULES.md 10.3)')
        return ('multiple_of_10', 10, rid, rs[0])
    if not m:
        out.stop('needs_data', f'{rid} ({ob}) has no pack quantity', 'missing_data')
        return None
    return (ob, m, rid, rs[0])


def _history_merges(rules, item, yard):
    return [m for m in rules.get('history_merges', [])
            if R.is_active(m) and R.yard_in_scope(m.get('yard'), yard)
            and item in (m['item'], m['history_from_item'])]


def _sales_12m(data, item, yard, rules, out):
    """12-month sales at the yard, with decided merges added. None after a stop."""
    if data.get('sales_12m') is None:
        out.stop('needs_data', '12-month sales (SV 894 Qty Sold 12M) not loaded', 'missing_data')
        return None
    by_key = {(r['yard'], r['item']): r.get('sold_12m') for r in data['sales_12m']}
    sold = by_key.get((yard, item))
    if sold is None:
        out.stop('needs_data', f'no 12-month sales row for {item} at {yard}', 'missing_data')
        return None
    for m in _history_merges(rules, item, yard):
        if m['item'] != item:
            out.flag(f"{m['rule_id']}: {item} sales also count toward {m['item']}")
            continue
        if m['rule_id'] in UNDECIDED_MERGES:
            if sold <= 0:
                out.stop('needs_decision', f"{m['rule_id']} ({m['history_from_item']} into {item}) "
                         f'is undecided and {item} shows no 12-month sales', 'history_merge_undecided')
                return None
            out.flag(f"{m['rule_id']} undecided; not applied (sales already above 0)")
            continue
        old = by_key.get((yard, m['history_from_item']))
        if old is None:
            out.flag(f"{m['rule_id']}: no sales row for {m['history_from_item']}; merge not applied")
        else:
            sold += old
            out.use(m['rule_id'], f"{m['history_from_item']} sales ({old}) added to {item}")
    return sold


# ---------------------------------------------------------------------------
# The suggestion
# ---------------------------------------------------------------------------

def suggest(request, data, rules):
    """Suggested quantity for one line.

    request: {'item', 'yard' (where stock lands), 'kind': 'po' | 'transfer',
      'from_yard' (transfers), 'run_date' (ISO), optional 'sheet_type',
      'vendor_rule' (vendor_minimums.rule_id), 'description', 'category',
      optional 'spoke_needs' (hub POs: [{'yard', 'qty' (None: no number),
      'status', 'why', 'no_minmax'}], one per spoke; see spoke_need()) and
      'spoke_note' (why the spokes are not added, e.g. a rule conflict)}.
    data: datasets in planner/sheet.py DATASETS shapes; a dataset that is
      missing is absent or None (an empty customer_po_lines list means none).
    rules: {table: rows}, e.g. planner.sheet.load_rules()."""
    item, yard = request['item'], request['yard']
    kind = request.get('kind') or (TRANSFER if request.get('from_yard') else PO)
    from_yard = request.get('from_yard') or ''
    run_date = request.get('run_date') or ''
    description, category = request.get('description') or '', request.get('category') or ''
    s = Suggestion(item, yard, kind, from_yard)
    out = _Out(s)
    data = {k: (None if v is None else _sorted(v)) for k, v in (data or {}).items()}
    setup = data.get('setup')
    f = s.figures

    # 1. Skips and holds at the yard where the stock lands.
    # A skip and a 0/0 override agree (order nothing); only a non-zero max conflicts.
    has_override = any(R.is_active(r) and r['yard'] == yard and r['item'] == item
                       and R.number(r['max_qty']) for r in rules.get('minmax_overrides', []))
    for row in _skips(rules, item, yard, run_date, description, category):
        rid, dur, stype = row['rule_id'], row.get('skip_duration') or '', row.get('skip_type')
        if dur == 'one_time':
            until = row.get('expires_on') or ''
            out.stop('hold', f"{rid}: {stype} until {until or 'no date (flagged)'}; nothing "
                     f'suggested until then (rules/README.md)')
            if R.pending_text(row):
                out.flag(f'{rid} waits on: {R.pending_text(row)}')
            continue
        if dur == '' and has_override:
            out.stop('needs_decision', f'{rid} ({stype}, no skip_duration) and an active non-zero '
                     f'min/max override both cover {item} at {yard}', 'skip_vs_override')
            continue
        if stype in SKIP_ZERO_TYPES:
            out.use(rid, f'{stype}{" (" + dur + ")" if dur else ""} at {yard}: nothing to order')
            return out.finish(0, 'zero')
        out.flag(f'{rid}: skip type {stype!r} has no quantity rule here')
    if out.no_number:
        return out.finish()

    # 2. Min/max where the stock lands (and at the sender for transfers).
    planner = data.get('planner_minmax')
    mm = _minmax(rules, setup, item, yard, kind, out, yard, planner)
    if mm:
        f['min'], f['max'], f['minmax_rule'] = mm
    spokes = request.get('spoke_needs') if kind == PO else None
    if spokes is not None and not mm:
        no_mm = NOT_IN_PLANNER if yard in (f.get('not_in_planner') or []) else NO_PLANNER_MINMAX
        why = (f'{yard} has {no_mm}' if 'minmax_source_no_override' in s.decisions
               or 'missing_data' in s.decisions else f'{yard} has no usable min/max here')
        out.flag(f"hub order: the spokes' shortfalls are not added: {why} (RULES.md 7.9)")

    # 3. Position at the receiving yard.
    stock = data.get('stock')
    if stock is None:
        out.stop('needs_data', 'stock (SV 894) not loaded', 'missing_data')
    else:
        row = next((r for r in stock if r['yard'] == yard and r['item'] == item), None)
        if row is None:
            out.stop('needs_data', f'no stock row for {item} at {yard} (never read as zero)', 'missing_data')
        else:
            f['on_hand'], f['allocated'] = row.get('on_hand') or 0, row.get('allocated') or 0
            f['free'] = free_stock(row.get('on_hand'), row.get('allocated'))
    on_order_by_yard = None
    if data.get('open_pos') is None:
        out.stop('needs_data', 'open POs (SV 846) not loaded', 'missing_data')
    else:
        pos = [p for p in data['open_pos'] if p['item'] == item]
        cust = data.get('customer_po_lines')
        if cust is None and pos:
            out.stop('needs_data', 'customer PO list not given; open POs for this item cannot be '
                     'judged (error 4)', 'missing_data')
        else:
            res = C.check_customer_po(pos, [c for c in (cust or []) if c['item'] == item])
            on_order_by_yard = {y: q for (y, it), q in res.values['on_order'].items()}
            for fd in res.findings:
                if fd.yard == yard:
                    out.flag(f'customer_po: {fd.message}')
            f['on_order'] = on_order_by_yard.get(yard, 0)
            f['open_po_lines'] = sum(p['qty'] for p in pos if p['yard'] == yard)
    transfers = data.get('open_transfers')
    if transfers is None:
        out.stop('needs_data', 'open transfers (SV 837) not loaded', 'missing_data')
    else:
        f['transfers_in'] = sum(t.get('qty') or 0 for t in transfers
                                if t['item'] == item and t.get('to') == yard)
    if data.get('open_sos') is None:
        out.flag('open sales orders (SV 847) not loaded; job demand not seen (RULES.md 3.3)')
    else:
        so = sum(r.get('qty') or 0 for r in data['open_sos'] if r['item'] == item and r['yard'] == yard)
        if so:
            out.flag(f'open sales orders at {yard}: {so}; allocated stock is already taken off free '
                     f'stock, the rest is not added (RULES.md 3.3, 8.6)')
    if all(k in f for k in ('free', 'on_order', 'transfers_in')):
        f['position'] = f['free'] + f['on_order'] + f['transfers_in']
        out.use('', f"position {f['position']} = free {f['free']} + open POs {f['on_order']} "
                    f"(after customer PO exclusion) + transfers in {f['transfers_in']} "
                    f'(RULES.md 3.1, 8.5)')

    # 4. Never-out items: network supply from plan.py (transfers add nothing).
    for no in rules.get('never_out', []):
        if R.is_active(no) and no['item'] == item and stock is not None and on_order_by_yard is not None:
            plan = plan_item({'item': item,
                              'stock': [r for r in stock if r['item'] == item],
                              'open_pos': [{'yard': y, 'item': item, 'qty': q}
                                           for y, q in sorted(on_order_by_yard.items())],
                              'open_transfers': [t for t in (transfers or []) if t['item'] == item]})
            f['network_supply'] = plan['network_supply']
            out.flag(f"{no['rule_id']} never-out: network supply {plan['network_supply']} (free + open "
                     f'POs; transfers add nothing). The run-out test against company demand over '
                     f'lead time + 2 weeks is not built (lead time and company demand not in the data)')

    # 5. Transfers: receiving yard sold it; sender min/max and free stock.
    spare = None
    if kind == TRANSFER:
        if from_yard == 'Durango':
            out.flag('Durango is a last-resort sender (RULES.md 10.11)')
        sold = _sales_12m(data, item, yard, rules, out)
        if sold is not None and sold <= 0:
            if not out.no_number:
                out.use('', f'{yard} sold no {item} in 12 months: no transfer (RULES.md 3.8)')
                return out.finish(0, 'zero')
        smm = _minmax(rules, setup, item, from_yard, kind, out, f'sender {from_yard}', planner)
        srow = next((r for r in (stock or []) if r['yard'] == from_yard and r['item'] == item), None)
        if stock is not None and srow is None:
            out.stop('needs_data', f'no stock row for {item} at sender {from_yard}', 'missing_data')
        if smm and srow is not None:
            sfree = free_stock(srow.get('on_hand'), srow.get('allocated'))
            spare = max(0, sfree - smm[0])
            f['sender'] = {'yard': from_yard, 'free': sfree, 'min': smm[0], 'max': smm[1], 'spare': spare}

    if out.no_number:
        return out.finish()

    # 6. Need: at or below min, order up to max.
    mn, mx, pos_ = f['min'], f['max'], f['position']
    base, added = pos_, {}
    if spokes is not None:
        added = _spoke_shortfalls(spokes, yard, out)
    if mx == 0:
        if pos_ < 0:
            out.flag(f'{yard} has {pos_} (more allocated than on hand) on a 0/0 item; order on '
                     f'demand is a person\'s call')
        if added:
            out.flag(f'spokes short {added} but {yard} is 0/0 (order on demand): not added; a '
                     f"person's call")
        out.use(f['minmax_rule'], 'min/max 0/0: order on demand, nothing suggested (RULES.md 10.6)')
        return out.finish(0, 'zero')
    if added:
        t = sum(added.values())
        base = pos_ - t
        f['spoke_shortfalls'], f['spoke_total'], f['position_after_transfers'] = added, t, base
        yards_txt = ', '.join(f'{y} {q:g}' for y, q in sorted(added.items()))
        if base > mn:
            out.use('', f'transfers of {t:g} to spokes ({yards_txt}) leave {yard} at {base:g}, above '
                        f'min {mn}: the hub covers them from stock, no order (RULES.md 7.9)')
            return out.finish(0, 'zero')
        act = CEILING_TILE in {c.strip().lower() for c in category.split(';')}
        out.use('', f'transfers of {t:g} to spokes ({yards_txt}) take {yard} from {pos_:g} to '
                    f'{base:g}, at or below min {mn}: order the transfers plus enough to get back to '
                    f'max {mx}, {mx - base:g} (RULES.md 7.9'
                    + ('; ceiling tile hub POs include the yards\' shortfalls' if act else '') + ')')
        out.flag(f'hub order includes {t:g} for the spokes ({yards_txt}); the rest brings {yard} '
                 f'back to max (RULES.md 7.9)')
    if base > mn:
        out.use('', f'position {pos_} is above min {mn}: no need (RULES.md 3.8)')
        return out.finish(0, 'zero')
    raw = mx - base
    f['raw'] = raw
    if not added:
        out.use('', f'at or below min {mn}: order up to max {mx}, {raw} (original/gen.py:239-240)')
    if raw <= 0:
        return out.finish(0, 'zero')

    # 7. Whole packs.
    pack = _pack_rule(rules, item, yard, kind, from_yard, description, category, out)
    if out.no_number:
        return out.finish()
    q, exact_rule = raw, False
    m = None
    if pack:
        ob, m, rid, prow = pack
        f['pack'] = {'rule': rid, 'order_by': ob, 'multiple': m}
        if ob in ('nearest_full_pallet_min_1', 'whole_truck_nearest_min_1'):
            q = max(1, int(math.floor(raw / m + 0.5))) * m
            exact_rule = True
            out.use(rid, f'{ob}: nearest whole {m}, at least one: {q}')
        elif ob == 'cap_per_order':
            q = m
            exact_rule = True
            out.use(rid, f'one lot of {m} per order: {q}')
        elif ob == 'full_pallet_if_yard_sells_a_pallet_in_3_months_else_loose_boxes':
            sold = _sales_12m(data, item, yard, rules, out)
            if sold is None:
                return out.finish()
            three_months = sold * 13 / 52
            if three_months >= m:
                q = _ceil_to(raw, m)
                exact_rule = True   # PK0147-PK0154: full pallets, rounded up, at least one
                out.use(rid, f'{yard} sells about {three_months:g} in 3 months (12-month average), '
                             f'at least a pallet: full pallets of {m}, {q}')
            else:
                q = raw
                out.use(rid, f'{yard} sells about {three_months:g} in 3 months (12-month average), '
                             f'under a pallet: loose boxes up to max, {q}')
            out.flag('3-month pace taken as 12-month sales / 4 (the 13-week pace is not in the data)')
        else:
            q = _ceil_to(raw, m)
            out.use(rid, f'whole {ob} of {m}, rounded up: {q}')
    f['rounded'] = q

    # 8. Per-item vendor minimum (PO lines with a vendor rule).
    vr = request.get('vendor_rule') or ''
    if kind == PO and vr:
        rule = next((r for r in rules.get('vendor_minimums', []) if r['rule_id'] == vr), None)
        if rule is None:
            out.flag(f'vendor rule {vr} not found')
        elif not R.is_active(rule):
            out.flag(f'{vr} is {rule.get("status")}, not used')
        elif not R.yard_in_scope(rule.get('applies_to_yards'), yard):
            out.flag(f"{vr} does not cover {yard}")
        elif rule.get('limit_type') in C._PER_ITEM_MIN_TYPES:
            lim = R.number(rule.get('minimum'))
            if lim and q < lim:
                q = lim if not m else _ceil_to(lim, m)
                out.use(vr, f"per-item minimum {lim} {rule.get('unit')}: raised to {q}")
            else:
                out.use(vr, f"per-item minimum {lim} {rule.get('unit')} met")
        elif rule.get('limit_type') in _ORDER_LEVEL_MINIMUMS:
            out.flag(f"{vr}: the whole order must reach {rule.get('minimum')} {rule.get('unit')}; "
                     f'checked on the order by vendor_minimum, not per item')
        elif rule.get('limit_type') in C._MAX_TYPES:
            out.flag(f"{vr}: the whole order must stay under {rule.get('minimum')} {rule.get('unit')}")
    elif kind == PO and not vr:
        out.flag('no vendor_rule on the line; vendor minimum not applied')

    # 9. Ending over max (a hub order: after the spokes' transfers go out).
    end = base + q
    f['ends_at'] = end
    if end > mx:
        limit = mx * PO_OVER_MAX_TOLERANCE if kind == PO else mx
        if end <= limit:
            out.flag(f'ends at {end}, over max {mx} but within 10% (original/check.py:44)')
        elif exact_rule:
            out.flag(f'ends at {end}, over max {mx}; the pack rule sets this quantity')
        elif m and q > raw:
            down = _floor_to(raw, m)
            f['candidates'] = {'round_down': down, 'round_up': q}
            out.stop('needs_decision', f'whole packs of {m}: rounding up to {q} ends at {end}, '
                     f"over max {mx}{' by more than 10%' if kind == PO else ''}; rounding down "
                     f'gives {down}', 'rounding_over_max')
            return out.finish()
        else:
            out.flag(f'ends at {end}, over max {mx} (per-item vendor minimum)')

    # 10. Storage caps (physical: on hand + on order + transfers in + q).
    phys = f['on_hand'] + f['on_order'] + f['transfers_in']
    for cap in sorted(rules.get('storage_caps', []), key=lambda r: r['rule_id']):
        if not R.is_active(cap) or cap['yard'] != yard:
            continue
        if cap['item_or_length'] == item:
            n, unit = R.number(cap['cap_qty']), cap['cap_unit']
            if unit == 'sheets':
                cap_qty = n
            elif unit == 'bunks' and pack and pack[0] == 'bunk':
                cap_qty = n * m   # bunk size from the item's pack_sizes bunk row
            else:
                out.stop('needs_data', f"{cap['rule_id']}: cap {n} {unit} and no bunk size for {item} "
                         f'in the rules data; cap not applied', 'missing_data')
                return out.finish()
            room = cap_qty - phys
            if phys + q > cap_qty:
                cut = max(0, _floor_to(room, m) if m else room)
                out.use(cap['rule_id'], f'storage cap {cap_qty}: {phys} already there or coming, '
                                        f'cut to {cut} (RULES.md 11.2)')
                q = cut
                if base + q <= mn:
                    out.flag(f'storage cap leaves {yard} at or below min')
        elif category in ('board', 'drywall'):
            out.flag(f"{cap['rule_id']}: {cap['item_or_length']} cap {cap['cap_qty']} "
                     f"{cap['cap_unit']} at {yard} is for the whole board order; not checked per item")

    # 11. Transfers: only the sender's spare, in whole packs.
    if kind == TRANSFER:
        f['need'] = q   # before the sender's spare: what a hub order covers (RULES.md 7.9)
        give = spare if not m else _floor_to(spare, m)
        if give < q:
            out.use('', f'sender {from_yard} has {spare} spare above its min (RULES.md 3.8); '
                        f'{give} in whole packs instead of {q}')
            q = give
            if pos_ + q <= mn:
                out.flag(f'{yard} stays at or below min after this transfer')

    # 12. Sheet-level notes.
    if kind == PO and request.get('spoke_note'):
        out.flag(request['spoke_note'])
    elif kind == PO and spokes is not None:
        out.flag(NETWORK_CHECK_NOT_BUILT)
    elif request.get('sheet_type') == 'hub' and kind == PO:
        out.flag("hub order: the spokes' shortfalls are not added (no spokes given; RULES.md 7.9, "
                 "7.10 not built)")
    f['final'] = q
    return out.finish(q)


def spoke_need(s, yard):
    """One spoke's need from its own Suggestion dict (as_dict()) under these
    rules, for request['spoke_needs']. A transfer: the whole-pack need before
    the hub's spare caps it (figures['need']); a PO that rides the hub order:
    its suggested quantity; 0 when the rules give 0 (above min, 0/0, skip, no
    12-month sales). No number: qty None, with the reason."""
    f = s.get('figures') or {}
    out = {'yard': yard, 'status': s.get('status'), 'qty': None, 'why': '',
           'no_minmax': 'minmax_source_no_override' in (s.get('decisions') or []),
           'not_in_planner': yard in (f.get('not_in_planner') or [])}
    if s.get('qty') is None:
        out['why'] = '; '.join(s.get('open') or []) or s.get('status') or 'no number'
        return out
    out['qty'] = f.get('need', s['qty']) if s.get('kind') == TRANSFER else s['qty']
    return out


def _spoke_shortfalls(spokes, hub, out):
    """{yard: qty > 0} from request['spoke_needs']; spokes with no number are flagged."""
    added = {}
    for sp in sorted(spokes, key=lambda x: x['yard']):
        q = sp.get('qty')
        if q is None:
            why = ((NOT_IN_PLANNER if sp.get('not_in_planner') else NO_PLANNER_MINMAX)
                   if sp.get('no_minmax') else (sp.get('why') or 'no number'))
            out.flag(f"{sp['yard']} shortfall not added to the {hub} order: no number under the "
                     f"existing rules ({sp.get('status') or 'no number'}: {why}); nothing guessed "
                     f'(RULES.md 7.9)')
        elif q > 0:
            added[sp['yard']] = q
    return added
