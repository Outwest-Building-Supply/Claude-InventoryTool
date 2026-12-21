"""Weekly buyer order sheets: choose the lines, route them, check them.

build_order_sheets(inputs, items, run_date, rules) is pure: it reads only its
arguments (no clock, network, Supabase or BisTrack) and returns OrderSheets,
one BuyerSheet per buyer plus the hub sheet and the colorist sheet, in the
layout of original/gen.py. render_tabs() turns a sheet into tab rows and
write_sheets() writes one .xlsx per sheet (planner/xlsx.py, stdlib only).
Nothing here makes drafts.json, an email draft or sends anything.

1. Lines (which (yard, item) goes on a sheet). Every (yard, item) in the
   stock data (SV 894) or with an active minmax_overrides row is a
   candidate. planner/suggest.py decides the number:
   - a suggested quantity above 0: an order / transfer line;
   - no number (needs_decision, needs_data, not_built), for an item that has
     an active min/max override: a "Check before ordering" line with the
     reason;
   - 0 because the sender has no spare while the yard is at or below min: a
     "Check before ordering" line;
   - 0 otherwise (above min, 0/0, skip): not on the sheet (counted);
   - a one-time hold: not on the sheet until its date (counted).
   Items with NO active override: RULES.md 1.6 / 9.1 say min/max comes
   from the planner (and the overrides), not BisTrack. When the optional
   dataset 'planner_minmax' is given (planner/planner_minmax.py, rebuilt
   from planner.html), its min/max is used and the line is judged like an
   override line (a number, or "Check before ordering" with the reason).
   Items with neither get no number. They appear only as "Check before
   ordering" lines, and only when SV 893 shows the item stocked and the
   yard's position at or below BisTrack's min (review_bistrack_below_min=
   True): BisTrack's numbers are named in the reason and never used for a
   quantity, a Min/Max column or a total. Otherwise they are counted
   (NOT_JUDGED_NOT_IN_PLANNER with planner data, NOT_JUDGED_NO_PLANNER
   without). Seller: items[code]['abc_by_yard'][yard], else 'abc'.

2. Routing (who gets the line), from the rules tables in gen.py's order:
   - hub_items.csv: code rows beat category rows (match on the item's
     gen.py category or hub group); rows that point different ways are a
     conflict (rule 11): the line goes to the Unrouted review file.
     hub_buys_for_network / transfer_source: the hub yard orders it, the
     other yards get a transfer from the hub (gen.py:317-335, 342-346,
     379-388). Steel from a transfer source only when the source has 10+
     over its max, else a normal order (gen.py:320-321).
     pass_through (single-market Dryvit): the yard orders it on its
     colorist tab (RULES.md 7.4; email_routing ER0100, ER0101).
     rides_hub_order (STI into Eagle, 58SB12 into GJ): on the hub buyer's
     tab under "Check before ordering", with the spoke's own suggested
     quantity for the hub buyer to add to the hub PO (RULES.md 7.9).
   - Hub rows (Max 2026-12-17, rule 3): for a PO at a yard that other yards
     get the item from (a transfer from it, or a need riding its order), the
     spoke yards are passed to suggest() as hub_spokes. The hub orders back
     to its own max after the open transfers out (SV 837 from the hub); the
     spokes' shortfalls are not added on top. This covers the planner's hub
     rows and the items whose hub min/max covers all yards
     (HUB_MINMAX_COVERS_ALL_YARDS, RULES.md 7.5) alike. The network check
     (7.10) is flagged, not applied.
     direct_ship_not_hub (Durango insulation): the hub sheet, Kaleo's JM half
     truck tab (gen.py:338-341, HB0062).
   - Stucco / plaster: the colorist sheet, tab "<Yard> - Colorists"
     (gen.py:326-336; RULES.md 6.7; ER0075). Plaster Weld / Weld Crete at
     Glenwood: Edwin (gen.py:327-329, HB0025-HB0029).
   - Hub category (ACT, grid, insulation): the hub sheet at the hub; the
     other yards' transfers go to the yard's "xfer" buyer, and Glenwood's
     to the hub sheet tab "Glenwood - Hugh + Kaleo" (gen.py:342-346,
     373-377; ER0011, ER0071, ER0072).
   - Everything else: email_routing.csv yard_order_sheet rows, item rows
     first, then vendor rows (supplier name contains the vendor text), then
     the category (gen.py:389-396). Rows with "from YYYY-MM-DD" apply from
     that date. Two rows that name different buyers: conflict, Unrouted.
   - No item details (category, vendor): Unrouted (never guessed).

3. Checks: build_sheet(..., suggest=True) runs on each section: the hub
   sheet as one HUB sheet (hub_yard Grand Junction), other sheets as a
   vendor_order section (PO lines) and a transfer section. The draft line's
   qty is the suggested quantity (checked as if ordered). A BLOCK anywhere in
   a section stops that section: all its lines move to "Check before
   ordering" with the block, and nothing in it counts in the totals. Check
   lines are checked too (qty 0, review only): their blocks are shown as
   flags. The hub sheet also carries a "GJ hub min/max" tab with every agreed
   GJ hub default (error 11, check_gj_hub_minmax).

4. Vendor minimums (Max 2026-12-21). Each ready PO line is matched to its
   order-level vendor_minimums rule (VENDOR_GROUPS: ToolPro, Prime Source
   weekly, Grabber, USG tile and grid, CertainTeed tile and grid, Johns
   Manville, Georgia-Pacific). Lines are grouped per (rule, yard) and counted
   in the rule's unit ($ = suggested x unit cost; % of a JM truck through
   jm_truck_factors; lb through item_weights; sheets / cartons as stock
   units). A group under its minimum is HOLD, never a ready PO: its lines go
   to the tab's "Hold" band with the group total vs the minimum. Groups are
   per (rule, yard, buyer sheet): each buyer places their own PO, and each
   sheet's check_vendor_minimum sees only its own lines, so a group is never
   met by adding another buyer's lines (PR #40: a vendor split across two
   sheets at one yard was neither held nor allowed). A VM0036 group under a full
   truck (counted in bunks: qty / the item's pack_sizes bunk size, any mix of
   sizes) first becomes a transfer from a yard over its max, else it is held.
   A group that cannot be fully counted and is not already over the minimum
   is held too, as "not confirmed" (never a ready PO). The lines left on the
   ready PO tab carry vendor_rule and their counted amount, so
   check_vendor_minimum runs on them; Hold and Check lines are never in that
   check (they are not a draft), so they cannot block a sheet. Open vendor stock POs (open_stock_pos: SV 846 / SV 908 with a
   Supplier column) at the same yard and supplier are named on the line.

5. Hub sheets (ER0071 / ER0072): the hub work goes out as two workbooks:
   insulation (POs, JM truck, insulation transfers; Kaleo + Hugh) and ACT /
   grid plus the GJ hub transfers (Hugh, with the GJ hub min/max tab).

The buyer's columns (Order / Send / Ordered / Sent) are always blank.
"""
import copy
import json
import math
import os
import re
from dataclasses import dataclass, field

from . import checks as C
from . import rules as R
from . import sheet as S
from . import suggest as SG
from .plan import free_stock
from .suggest import suggest

# Sheet keys that are not a person.
HUB_SHEET = 'Hub'                     # ACT / grid and GJ hub transfers, Hugh (ER0072)
HUB_INSULATION = 'Hub-Insulation'     # insulation POs, JM truck, insulation transfers (ER0071)
HUB_SHEETS = (HUB_SHEET, HUB_INSULATION)
COLORISTS = 'Colorists'
UNROUTED = 'Unrouted'

GJ = 'Grand Junction'
CATEGORIES = S.ROUTING_CATEGORIES   # gen.py cat()
SELLER = {'A': 'Top', 'B': 'Regular', 'C': 'Slow'}   # gen.py:67
NOSUP = {'TO BE DETERMINED', 'UNKNOWN', 'MISC', ''}   # gen.py:51
NO_SUPPLIER = 'No supplier set in BisTrack'
STEEL_OVERAGE_MIN = 10   # gen.py:320
# hub_items source_ref values whose hub min/max already covers all yards
# (RULES.md 7.5, Prime Source containers). Hub rows never add the spokes on
# top (Max 2026-12-17, rule 3); on GJ transfers these keep BisTrack's GJ
# min/max (planner/suggest.py GJ_BISTRACK_SOURCE_REFS, rule 5).
HUB_MINMAX_COVERS_ALL_YARDS = SG.GJ_BISTRACK_SOURCE_REFS
# Count keys for candidates with no min/max (not on a sheet).
NOT_JUDGED_NO_PLANNER = 'not judged: no active minmax override (no planner min/max)'
NOT_JUDGED_NOT_IN_PLANNER = 'not judged: no override and not in planner.html'
HOLD_COUNT = 'hold: temporary hold (one-time or until a date)'

# Order-level vendor minimums matched to PO lines (Max 2026-12-21). Keyed by
# vendor_minimums.rule_id; the minimum, unit and yards always come from the
# rules table (a retired or edited row changes the behaviour, not this map).
# How a line is matched (every key given must hold):
#   'suppliers': words in the line's BisTrack supplier (whole words, any case);
#   'descriptions': with 'suppliers', also matches when the BisTrack supplier is
#            blank or a placeholder (NOSUP, e.g. "TO BE DETERMINED") and the item
#            description holds one of these brand words (any case);
#   'items': 'what_counts' (the code regex in what_counts) or
#            'jm_truck_factors' (an active jm_truck_factors row for the item);
#   'line_category': the line's category / hub group (lower case);
#   'not_hub': never a line on a hub sheet (container items are not the weekly order).
# 'name' is the vendor as the hold reason names it; 'transfer_fallback': under
# the minimum, first look for a yard over its max (G-P full trucks).
VENDOR_GROUPS = {
    'VM0001': {'name': 'USG ACT tile', 'suppliers': ('USG', 'WESTERN INTERIOR'),
               'line_category': ('act',)},
    'VM0002': {'name': 'USG grid', 'suppliers': ('USG', 'WESTERN INTERIOR'),
               'line_category': ('grid',)},
    'VM0004': {'name': 'CertainTeed grid', 'items': 'what_counts'},
    'VM0006': {'name': 'CertainTeed ACT tile', 'items': 'what_counts'},
    'VM0018': {'name': 'Johns Manville', 'items': 'jm_truck_factors'},
    'VM0032': {'name': 'ToolPro', 'suppliers': ('TOOLPRO', 'TOOL PRO')},
    'VM0033': {'name': 'Prime Source', 'suppliers': ('PRIME SOURCE', 'PRIMESOURCE'),
               'not_hub': True},
    'VM0035': {'name': 'Grabber', 'suppliers': ('GRABBER',)},
    'VM0036': {'name': 'Georgia-Pacific', 'suppliers': ('GEORGIA-PACIFIC', 'GEORGIA PACIFIC', 'G-P'),
               'descriptions': ('DENSSHIELD', 'DENSGLASS', 'DENSARMOR', 'DENSELEMENT', 'TOUGHROCK'),
               'transfer_fallback': True},
}

PO_HEADER = ['Item', 'Description', 'Seller', 'On hand', 'On order', 'Min', 'Max', 'Days left',
             'Suggested', 'Order', 'Pack', 'Note', 'Flag / reason', 'Line $', 'Ordered']
XFER_HEADER = ['Item', 'Description', 'Seller', 'Yard on hand', 'Yard on order', 'Yard min',
               'Yard max', 'Days left', 'Suggested', 'Send', 'Hub on hand', 'Note',
               'Flag / reason', 'Line $', 'Sent']
WIDTHS = [16, 46, 9, 9, 9, 8, 8, 9, 10, 8, 7, 34, 60, 10, 9]
HUB_MINMAX_HEADER = ['Item', 'Min', 'Max', 'Rule', 'Shown on tab', 'Flag / reason']


# ---------------------------------------------------------------------------
# Shapes
# ---------------------------------------------------------------------------

@dataclass
class Route:
    sheet: str                 # a person, HUB_SHEET, COLORISTS or UNROUTED
    tab: str
    kind: str                  # 'po' or 'transfer'
    from_yard: str = ''
    rule_ids: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    review: str = ''           # set: Check before ordering, with this reason
    rides_hub: str = ''        # rides_hub_order: the hub whose order this need rides


@dataclass
class OrderLine:
    yard: str
    item: str
    route: Route
    description: str = ''
    vendor: str = ''           # band title (gen.py vendor())
    raw_vendor: str = ''
    category: str = ''         # gen.py category key
    line_category: str = ''    # what the checks match: hub group for hub items
    seller: str = ''
    unit_cost: float = None
    vendor_rule: str = ''
    suggestion: dict = None
    suggested: float = None
    check_reasons: list = field(default_factory=list)   # set: Check before ordering
    review: list = field(default_factory=list)          # flags from build_sheet
    on_hand: float = None
    on_order: float = None
    min: float = None
    max: float = None
    days_left: object = ''
    pack: float = None
    hub_on_hand: float = None
    item_flags: list = field(default_factory=list)      # from item details (SV 907), see item_flags()
    hold_reasons: list = field(default_factory=list)    # set: HOLD (vendor minimum), not a PO
    counted: float = None      # the line in its vendor rule's unit (vendor minimum groups)

    @property
    def kind(self):
        return self.route.kind

    @property
    def in_check(self):
        return bool(self.check_reasons)

    @property
    def on_hold(self):
        return bool(self.hold_reasons) and not self.in_check

    @property
    def ready(self):
        return not self.in_check and not self.on_hold

    @property
    def line_amount(self):
        if self.in_check or self.suggested is None or self.unit_cost is None:
            return None
        return round(self.suggested * self.unit_cost, 2)


@dataclass
class Tab:
    name: str
    yard: str
    po: dict = field(default_factory=dict)      # vendor -> [OrderLine]
    xfer: dict = field(default_factory=dict)    # from yard -> [OrderLine]
    check: list = field(default_factory=list)
    hold: list = field(default_factory=list)    # HOLD lines (vendor minimum), not a PO


@dataclass
class BuyerSheet:
    key: str
    who: str
    file_base: str
    tabs: list = field(default_factory=list)
    review: list = field(default_factory=list)     # sheet-level flags
    blocks: list = field(default_factory=list)     # every block, per section
    sections: list = field(default_factory=list)   # [{'section', 'checks_run', 'checks_not_run', 'blocked'}]
    hub_minmax: list = field(default_factory=list)  # hub sheet: GJ hub min/max rows
    short: dict = field(default_factory=dict)       # yard -> short name (yards.csv)
    planner_minmax: bool = False                    # planner.html min/max given

    def lines(self):
        for t in self.tabs:
            for ls in t.po.values():
                yield from ls
            for ls in t.xfer.values():
                yield from ls
            yield from t.check
            yield from t.hold


@dataclass
class OrderSheets:
    run_date: str
    source: str
    refusal: str = ''
    sheets: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)     # why candidates are not on a sheet
    history: dict = field(default_factory=dict)    # history merge counts (counts only)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def vendor_name(s):
    """gen.py:52-54: blank / placeholder suppliers read 'No supplier set in BisTrack'."""
    s = (s or '').strip()
    return NO_SUPPLIER if s.upper() in NOSUP else s.title().replace('  ', ' ')


def days_left(on_hand, sold_12m):
    """gen.py:68-71 with the weekly pace from 12-month sales (sold_12m / 52)."""
    if sold_12m is None:
        return ''
    oh = on_hand or 0
    dw = sold_12m / 52
    if dw <= 0:
        return 0 if oh <= 0 else '-'
    return int(round(oh / (dw / 7)))


def _condition_applies(condition, run_date):
    m = re.search(r'\bfrom (\d{4}-\d{2}-\d{2})', condition or '')
    return not m or run_date >= m.group(1)


def _people(rules):
    return {p['person'] for p in rules.get('people', []) if R.is_active(p)}


def _active_overrides(rules):
    return C._active_by_key(rules.get('minmax_overrides', []))


def _merge_partners(rules):
    out = {}
    for m in rules.get('history_merges', []):
        if R.is_active(m):
            out.setdefault(m['item'], set()).add(m['history_from_item'])
            out.setdefault(m['history_from_item'], set()).add(m['item'])
    return out


class _Data:
    """Datasets indexed by item, so suggest() and build_sheet() see only the
    rows for the items they work on (the answer does not change: both read
    rows by item)."""

    def __init__(self, inputs, rules):
        self.inputs = inputs
        self.by_item = {}
        for name, rows in inputs.datasets.items():
            idx = {}
            for r in rows:
                idx.setdefault(r.get('item'), []).append(r)
            self.by_item[name] = idx
        self.partners = _merge_partners(rules)

    def _items(self, items):
        out = set(items)
        for it in items:
            out |= self.partners.get(it, set())
        return out

    def narrow(self, items):
        want = sorted(self._items(items))
        return {name: [r for it in want for r in idx.get(it, [])]
                for name, idx in self.by_item.items()}

    def inputs_for(self, items):
        return S.SheetInputs(self.narrow(items), dict(self.inputs.missing), self.inputs.source,
                             '', list(self.inputs.notes))

    def row(self, name, yard, item):
        return next((r for r in self.by_item.get(name, {}).get(item, []) if r.get('yard') == yard),
                    None)


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------

def _yard_buyer(rules, yard, item, vendor, category, run_date):
    """(person or None, rule_ids, problem). email_routing yard_order_sheet rows:
    item rows, then vendor rows, then category (gen.py:389-393)."""
    rows = [r for r in rules.get('email_routing', [])
            if R.is_active(r) and r.get('message_type') == 'yard_order_sheet'
            and r.get('yard') == yard and _condition_applies(r.get('condition'), run_date)]
    up = (vendor or '').upper()

    def item_hit(r):
        return any(p.strip() == f'item:{item}' for p in r['category_or_vendor'].split(';'))

    def vendor_hit(r):
        v = r['category_or_vendor']
        return v.startswith('vendor:') and bool(up) and v[len('vendor:'):].strip().upper() in up

    levels = (('item', [r for r in rows if item_hit(r)]),
              ('vendor', [r for r in rows if vendor_hit(r)]),
              ('category', [r for r in rows if category and r['category_or_vendor'] == category]))
    for level, found in levels:
        if not found:
            continue
        ids = sorted(r['rule_id'] for r in found)
        people = sorted({r['to_people'] for r in found})
        if len(people) > 1 or ';' in people[0]:
            return None, ids, (f'email_routing {level} rows {", ".join(ids)} name different buyers '
                               f'({" / ".join(people)}) for {yard}; not picked (rule 11)')
        return people[0], ids, ''
    return None, [], (f'no yard_order_sheet buyer in email_routing for {yard} '
                      f'{category or "(no category)"}')


def _hub_rows(rules, item, keys, yard):
    """(level, rows): active hub_items rows that cover the item and are about
    this yard. Code rows beat category rows."""
    def relevant(r):
        hub, spokes = r.get('hub_yard', ''), R.split_list(r.get('spoke_yards'))
        if yard == hub:
            return True
        if spokes:
            return yard in spokes
        if not hub:
            return True
        return r.get('hub_role') == 'transfer_source'   # a source supplies any other yard

    active = [r for r in rules.get('hub_items', []) if R.is_active(r)]
    code = [r for r in active if r.get('match_type') in ('code', 'code_regex')
            and R.item_matches(r, item) and relevant(r)]
    if code:
        return 'code', sorted(code, key=lambda r: r['rule_id'])
    cat = [r for r in active if r.get('match_type') == 'category' and relevant(r)
           and {c.strip().lower() for c in r.get('category', '').split(';') if c.strip()} & keys]
    return ('category', sorted(cat, key=lambda r: r['rule_id'])) if cat else ('', [])


def _effect(row, yard):
    role, hub = row.get('hub_role', ''), row.get('hub_yard', '')
    if role == 'not_hub' or role in ('stocked_at_one_yard', 'stocked_at_yard'):
        return ('normal', '')
    if role == 'direct_ship_not_hub':
        return ('direct', '')
    if role in ('hub_buys_for_network', 'transfer_source'):
        return ('hub_po', hub) if yard == hub else ('transfer', hub)
    if role == 'pass_through':
        return ('normal', '') if yard == hub else ('pass_through', hub)
    if role == 'rides_hub_order':
        return ('hub_po', hub) if yard == hub else ('rides', hub)
    return ('unknown:' + role, hub)


def _is_stucco(d, rows):
    text = ' '.join([d.get('category') or '', d.get('hub_group') or '']
                    + [r.get('category', '') for r in rows]).lower()
    return (d.get('category') == 'stucco' or 'stucco' in text or 'plaster' in text
            or 'dryvit' in text)


def _is_insulation(d, rows):
    text = ' '.join([d.get('hub_group') or ''] + [r.get('category', '') for r in rows]).lower()
    return 'insulation' in text


class _Router:
    def __init__(self, rules, yards, run_date, data, overrides):
        self.rules, self.yards, self.run_date = rules, yards, run_date
        self.data, self.overrides = data, overrides
        self.people = _people(rules)

    def short(self, yard):
        return self.yards.get(yard, yard)

    def unrouted(self, yard, kind, reason, ids=(), from_yard=''):
        return Route(UNROUTED, f'{self.short(yard)} - unrouted', kind, from_yard, list(ids), [],
                     reason)

    def po(self, yard, item, d, ids=(), notes=()):
        """A normal PO at the yard (gen.py:389-396; stucco gen.py:333-335)."""
        ids, notes = list(ids), list(notes)
        cat = d.get('category') or ''
        if not cat:
            return self.unrouted(yard, 'po', f'no item details (category) for {item}: the buyer '
                                 'cannot be chosen (gen.py cat()); add the item to the items input', ids)
        if cat not in CATEGORIES:
            return self.unrouted(yard, 'po', f'category {cat!r} is not one of gen.py cat() keys', ids)
        if cat == 'stucco':
            return Route(COLORISTS, f'{self.short(yard)} - Colorists', 'po', '', ids,
                         notes + ['stucco/plaster: colorist sheet (gen.py:333-335, ER0075)'])
        if cat == 'hub':
            return self.unrouted(yard, 'po', f'hub item (group {d.get("hub_group") or "?"}) with no '
                                 f'hub_items row for {yard}', ids)
        buyer, bids, problem = _yard_buyer(self.rules, yard, item, d.get('vendor'), cat, self.run_date)
        if not buyer:
            return self.unrouted(yard, 'po', problem, ids + bids)
        return Route(buyer, f'{self.short(yard)} - {buyer}', 'po', '', ids + bids, notes)

    def transfer(self, yard, item, d, hub, rows, ids):
        """A transfer from hub into yard (gen.py:288-306, 311, 324, 331, 342-346, 382, 387)."""
        frm = self.short(hub)
        notes = [f'transfer from {frm} ({", ".join(ids)})']
        if _is_stucco(d, rows):
            return Route(COLORISTS, f'{self.short(yard)} - Colorists', 'transfer', hub, ids,
                         notes + ['stucco/plaster: colorist sheet (gen.py:331, 334)'])
        cat = d.get('category') or ''
        if not cat:
            return self.unrouted(yard, 'transfer', f'no item details (category) for {item}: the '
                                 'receiving buyer cannot be chosen', ids, hub)
        key = 'xfer' if cat == 'hub' else cat
        buyer, bids, problem = _yard_buyer(self.rules, yard, item, d.get('vendor'), key, self.run_date)
        if not buyer and key != 'xfer':
            buyer, bids, problem = _yard_buyer(self.rules, yard, item, '', 'other', self.run_date)
        if not buyer:
            return self.unrouted(yard, 'transfer', problem, ids + bids, hub)
        if buyer in ('Hugh', 'Kaleo'):   # Glenwood xfer = HUGH-GW (ER0011, gen.py:344)
            return Route(self.hub_sheet(d, rows), f'{self.short(yard)} - Hugh + Kaleo', 'transfer',
                         hub, ids + bids, notes)
        return Route(buyer, f'{self.short(yard)} - {buyer}', 'transfer', hub, ids + bids, notes)

    @staticmethod
    def hub_sheet(d, rows):
        """ER0071 / ER0072: insulation goes on the insulation hub workbook
        (Kaleo + Hugh); ACT, grid and the other hub transfers on Hugh's."""
        return HUB_INSULATION if _is_insulation(d, rows) else HUB_SHEET

    def hub_tab(self, yard, d, rows):
        name = 'Hugh + Kaleo' if _is_insulation(d, rows) else 'Hugh'   # ER0071 / ER0072
        return f'{self.short(yard)} - {name}'

    def route(self, yard, item, d):
        cat = d.get('category') or ''
        keys = {k.strip().lower() for k in (cat, d.get('hub_group') or '') if k and k != 'hub'}
        level, rows = _hub_rows(self.rules, item, keys, yard)
        effects = {}
        for r in rows:
            effects.setdefault(_effect(r, yard), []).append(r)
        if len(effects) > 1:
            parts = '; '.join(f"{', '.join(r['rule_id'] for r in rs)} {e[0]} {e[1]}".strip()
                              for e, rs in sorted(effects.items()))
            return self.unrouted(yard, 'po', f'hub_items rows disagree for {item} at {yard}: '
                                 f'{parts}; not picked (rule 11)', [r['rule_id'] for r in rows])
        if not effects:
            return self.po(yard, item, d)
        (etype, hub), erows = next(iter(effects.items()))
        ids = [r['rule_id'] for r in erows]
        buyer_col = next((r['buyer'].strip() for r in erows if (r.get('buyer') or '').strip()), '')
        if etype == 'normal':
            return self.po(yard, item, d, ids)
        if etype.startswith('unknown:'):
            return self.unrouted(yard, 'po', f'hub_items role {etype[8:]!r} ({", ".join(ids)}) has '
                                 'no routing here', ids)
        if etype == 'direct':
            return Route(HUB_INSULATION, f'{self.short(yard)} - Kaleo (JM half truck)', 'po', '', ids,
                         ['direct ship, not a GJ transfer (gen.py:338-341)'])
        if etype == 'pass_through':
            return Route(COLORISTS, f'{self.short(yard)} - Colorists', 'po', '', ids,
                         [f'single-market item: this yard orders it ({", ".join(ids)}; RULES.md 7.4)'])
        if etype == 'rides':
            hub_buyer = buyer_col if buyer_col in self.people else ''
            if not hub_buyer:
                hub_buyer, _b, _p = _yard_buyer(self.rules, hub, item, d.get('vendor'), cat,
                                                 self.run_date)
            if not hub_buyer:
                return self.unrouted(yard, 'po', f'rides the {hub} order ({", ".join(ids)}) but '
                                     f'no {hub} buyer is found', ids)
            sheet = self.hub_sheet(d, erows) if hub_buyer in ('Hugh', 'Kaleo') else hub_buyer
            tab = self.hub_tab(hub, d, erows) if sheet in HUB_SHEETS else f'{self.short(hub)} - {hub_buyer}'
            return Route(sheet, tab, 'po', '', ids, [f'for {self.short(yard)}'],
                         f'{self.short(yard)} need rides the {self.short(hub)} order '
                         f'({", ".join(ids)}): {hub_buyer} adds this line\'s suggested quantity to '
                         f'the {self.short(hub)} PO, then it transfers; the {self.short(hub)} line '
                         f'is {self.short(hub)}\'s own need and does not include it (RULES.md 7.9; '
                         f'Max 2026-12-17)', hub)
        if etype == 'transfer':
            if cat == 'steel' and any(r['hub_role'] == 'transfer_source' for r in erows):
                ov = self.overrides.get((hub, item), [])
                srow = self.data.row('stock', hub, item)
                if len(ov) == 1 and srow is not None:
                    over = (srow.get('on_hand') or 0) - (srow.get('allocated') or 0) - R.number(ov[0]['max_qty'])
                    if over < STEEL_OVERAGE_MIN:
                        return self.po(yard, item, d, ids, [
                            f'{self.short(hub)} has {over} over its max ({ov[0]["rule_id"]}): no '
                            f'overage to send, normal order (gen.py:320-321)'])
            return self.transfer(yard, item, d, hub, erows, ids)
        # hub_po: this yard is the hub and orders it.
        if _is_stucco(d, erows):
            if level == 'code' and buyer_col in self.people:   # Plaster Weld: Edwin (gen.py:329)
                return Route(buyer_col, f'{self.short(yard)} - {buyer_col}', 'po', '', ids,
                             [f'{self.short(yard)} is the hub ({", ".join(ids)})'])
            notes = ['stucco/plaster: colorist sheet (gen.py:333-335, ER0075)']
            if buyer_col:
                notes.append(f'{", ".join(ids)} buyer column names {buyer_col}')
            return Route(COLORISTS, f'{self.short(yard)} - Colorists', 'po', '', ids, notes)
        if cat == 'hub' or buyer_col in ('Hugh', 'Kaleo'):
            return Route(self.hub_sheet(d, erows), self.hub_tab(yard, d, erows), 'po', '', ids,
                         [f'hub order ({", ".join(ids)})'])
        if buyer_col in self.people:
            return Route(buyer_col, f'{self.short(yard)} - {buyer_col}', 'po', '', ids,
                         [f'{self.short(yard)} is the hub ({", ".join(ids)})'])
        return self.po(yard, item, d, ids, [f'{self.short(yard)} is the hub ({", ".join(ids)})'])


def route(yard, item, details, rules, run_date, inputs=None):
    """Route one line (exposed for tests). details: the item's row in `items`."""
    yards = {y['yard']: y['short_name'] for y in rules.get('yards', []) if R.is_active(y)}
    data = _Data(inputs or S.SheetInputs({}), rules)
    return _Router(rules, yards, run_date, data, _active_overrides(rules)).route(yard, item, details or {})


# ---------------------------------------------------------------------------
# The build
# ---------------------------------------------------------------------------

def _count(counts, key):
    counts[key] = counts.get(key, 0) + 1


def _cost(v):
    """A usable unit cost: a finite number above zero. Blank, zero, negative,
    NaN and text are no cost (never read as free)."""
    if v is None or isinstance(v, bool):
        return None
    try:
        n = R.number(v)
    except (TypeError, ValueError):
        return None
    if n is None or n != n or n in (float('inf'), float('-inf')) or n <= 0:
        return None
    return n


def unit_cost(d, yard):
    """The cost for an item at a yard: its by-yard cost, else its one cost for
    every yard, else None (the line is counted as having no cost)."""
    c = _cost((d.get('unit_cost_by_yard') or {}).get(yard))
    return c if c is not None else _cost(d.get('unit_cost'))


def build_order_sheets(inputs, items, run_date, rules=None, review_bistrack_below_min=True,
                       apply_history=True, vendor_groups=None):
    """inputs: planner.sheet.SheetInputs (inputs_from_fixture / inputs_from_staging).
    apply_history (default True): the active, decided rules/history_merges.csv
    rows are applied to the 12-month sales first (planner/sheet.py
    apply_history_merges; planner/history.py semantics), so the transfer check,
    days left and the suggested quantity read the old code's sales as the new
    code's. HM0002 / HM0003 stay undecided and are never applied.
    items: {item code: {'description', 'vendor' (BisTrack supplier), 'category'
    (gen.py cat() key), 'hub_group' (ACT / grid / insulation / stucco, for hub
    items), 'unit_cost' (one cost for every yard), 'unit_cost_by_yard' {yard: cost}
    (wins over unit_cost), 'abc', 'vendor_rule'}}. A cost of zero or below is no
    cost. run_date: ISO date. vendor_groups: the order-level vendor minimum
    matchers (default VENDOR_GROUPS; tests pass their own)."""
    rules = rules if rules is not None else S.load_rules()
    out = OrderSheets(run_date, inputs.source)
    if inputs.refusal:
        out.refusal = inputs.refusal
        return out
    yards = {y['yard']: y['short_name'] for y in rules.get('yards', []) if R.is_active(y)}
    if apply_history:
        inputs, out.history = S.apply_history_merges(inputs, rules)
    data = _Data(inputs, rules)
    overrides = _active_overrides(rules)
    router = _Router(rules, yards, run_date, data, overrides)
    stock_rows = inputs.datasets.get('stock', [])
    keys = {(r['yard'], r['item']) for r in stock_rows if r['yard'] in yards}
    # An override for an item the stock pull has at another yard but not here
    # is a line (no stock row: never read as zero). An item absent from the
    # pull everywhere is only counted: the pull does not cover it.
    pulled = {r['item'] for r in stock_rows}
    for k in sorted(overrides):
        if k[0] not in yards or k in keys:
            continue
        if k[1] in pulled:
            keys.add(k)
        else:
            _count(out.counts, 'not judged: active override, item not in the stock data (SV 894)')

    groups = VENDOR_GROUPS if vendor_groups is None else vendor_groups
    lines = []
    for yard, item in sorted(keys):
        d = items.get(item) or {}
        line = _candidate(yard, item, d, router, data, rules, run_date, overrides,
                          review_bistrack_below_min, out.counts, groups)
        if line is not None:
            lines.append(line)
    apply_vendor_minimums(lines, items, rules, data, router, overrides, groups)

    by_sheet = {}
    for ln in lines:
        by_sheet.setdefault(ln.route.sheet, []).append(ln)
    scopes = gj_hub_scopes(rules, items, HUB_INSULATION in by_sheet)
    for key in sorted(by_sheet, key=lambda k: (k in HUB_SHEETS + (COLORISTS, UNROUTED), k)):
        out.sheets.append(_build_one(key, by_sheet[key], data, rules, run_date, yards,
                                     scopes.get(key)))
    if HUB_SHEET not in by_sheet:
        # The hub sheet always carries the GJ hub min/max (error 11), even with no lines.
        out.sheets.append(_build_one(HUB_SHEET, [], data, rules, run_date, yards,
                                     scopes.get(HUB_SHEET)))
    return out


def gj_hub_default_items(rules):
    """Items with a GJ hub default row (minmax_overrides source_ref
    gj_hub_defaults, any status: check_gj_hub_minmax's scope) that still have a
    row at GJ that is not retired (e.g. MM0678 replaced the retired default
    for 2310). Items whose GJ rows are all retired (MM0665..MM0669, PR #40) are left out: nothing is agreed for them any more."""
    rows = rules.get('minmax_overrides', [])
    live = {r['item'] for r in rows if r['yard'] == GJ and r.get('status') != R.RETIRED}
    return sorted({r['item'] for r in rows
                   if r['yard'] == GJ and r.get('source_ref', '').startswith('gj_hub_defaults')
                   and r['item'] in live})


def gj_hub_workbook(item, d, rules):
    """Which hub workbook an agreed GJ hub default belongs to: the insulation
    one (Kaleo + Hugh, ER0071) when the item or its GJ hub_items rows say
    insulation, else Hugh's ACT / grid one (ER0072). Same test as routing."""
    cat = d.get('category') or ''
    keys = {k.strip().lower() for k in (cat, d.get('hub_group') or '') if k and k != 'hub'}
    _level, rows = _hub_rows(rules, item, keys, GJ)
    return _Router.hub_sheet(d, rows)


def gj_hub_scopes(rules, items, insulation_built):
    """{hub sheet key: frozenset of GJ hub default items it must carry}.
    PR #40: the hub work is two workbooks, so each checks only its own GJ hub
    defaults; together they cover every one. When no insulation workbook is
    built (no insulation lines tonight), Hugh's workbook carries them all."""
    every = gj_hub_default_items(rules)
    if not insulation_built:
        return {HUB_SHEET: None}
    ins = frozenset(i for i in every
                    if gj_hub_workbook(i, items.get(i) or {}, rules) == HUB_INSULATION)
    return {HUB_SHEET: frozenset(every) - ins, HUB_INSULATION: ins}


# ---------------------------------------------------------------------------
# Vendor minimums: match, count, hold (Max 2026-12-21)
# ---------------------------------------------------------------------------

def _norm_supplier(s):
    return ' '.join(re.sub(r'[^A-Z0-9-]+', ' ', str(s or '').upper()).split())


def _supplier_has(supplier, words):
    sup = _norm_supplier(supplier)
    for w in words:
        w = _norm_supplier(w)
        if w and re.search(r'(?<![A-Z0-9])' + re.escape(w) + r'(?![A-Z0-9])', sup):
            return True
    return False


def _description_brand(g, d):
    """'descriptions' fallback: no real BisTrack supplier (blank or NOSUP) and
    the description names one of the group's brand words (any case)."""
    if _norm_supplier(d.get('vendor')) not in NOSUP:
        return False
    desc = str(d.get('description') or '').upper()
    return any(w.upper() in desc for w in g.get('descriptions', ()))


def _jm_item(item, rules):
    key = str(item).strip().upper()
    return any(R.is_active(r) and str(r.get('item', '')).strip().upper() == key
               for r in rules.get('jm_truck_factors', []))


def _group_matches(g, rule, item, d, line_cat, rules):
    if ('suppliers' in g and not _supplier_has(d.get('vendor'), g['suppliers'])
            and not _description_brand(g, d)):
        return False
    if g.get('items') == 'what_counts':
        rx = C._counts_regex(rule)
        if not rx or not re.search(rx, item):
            return False
    elif g.get('items') == 'jm_truck_factors' and not _jm_item(item, rules):
        return False
    if 'line_category' in g and (line_cat or '').strip().lower() not in g['line_category']:
        return False
    return not C._excluded_by_text(item, rule.get('what_doesnt_count'))


def resolve_vendor_rule(yard, item, d, route, line_cat, rules, groups=None):
    """(rule_id, problem): the one active order-level vendor_minimums rule a PO
    line belongs to ('' when none). Two rules that both match are a conflict:
    none is picked and problem says so (rule 11)."""
    groups = VENDOR_GROUPS if groups is None else groups
    by_id = {r['rule_id']: r for r in rules.get('vendor_minimums', [])}
    hits = []
    for rid in sorted(groups):
        g, rule = groups[rid], by_id.get(rid)
        if rule is None or not R.is_active(rule) or R.is_unusable_pending(rule):
            continue
        if not R.yard_in_scope(rule.get('applies_to_yards'), yard):
            continue
        if g.get('not_hub') and route.sheet in HUB_SHEETS:
            continue
        if _group_matches(g, rule, item, d, line_cat, rules):
            hits.append(rid)
    if len(hits) > 1:
        return '', (f'vendor minimum rules {", ".join(hits)} all match {item} at {yard}; none '
                    f'picked (rule 11), the vendor minimum is not applied')
    return (hits[0] if hits else ''), ''


def _pack_row(item, rules, units):
    for r in sorted(rules.get('pack_sizes', []), key=lambda r: r['rule_id']):
        if (R.is_active(r) and r.get('match_type') in ('code', 'code_regex')
                and R.item_matches(r, item) and (r.get('pack_unit') or '').lower() in units):
            return r
    return None


def _weight_per_stock_unit(item, rules):
    """lb per stock unit: an item_weights row per stock unit, else a weight per
    carton divided by the item's pack_sizes carton count. None: unknown."""
    rows = [w for w in rules.get('item_weights', []) if R.is_active(w) and w['item'] == item]
    for w in rows:
        if (w.get('per_unit') or '').lower() in ('stock unit', 'unit', 'each', 'ea'):
            return R.number(w['weight_lb'])
    for w in rows:
        if (w.get('per_unit') or '').lower() in ('ctn', 'carton', 'cartons'):
            pk = _pack_row(item, rules, ('ctn', 'carton', 'cartons'))
            per = R.number(pk.get('pack_qty')) if pk else None
            if per:
                return R.number(w['weight_lb']) / per
    return None


def _pallet_cartons(rule):
    """'4 full pallets (= 80 cartons ...)': cartons per minimum unit, or None."""
    m = re.search(r'=\s*([\d,]+)\s*cartons', rule.get('unit') or '')
    lim = R.number(rule.get('minimum'))
    if not m or not lim:
        return None
    return R.number(m.group(1).replace(',', '')) / lim


# Sheets per bunk when an item has no pack_sizes bunk row and the rule's unit
# text names none ("N sheets per bunk"). Max 2026-12-21: VM0036 5/8" bunks are 40.
DEFAULT_SHEETS_PER_BUNK = 40


def _default_bunk(rule):
    m = re.search(r'(\d+)\s*sheets per bunk', rule.get('unit') or '', re.I)
    return R.number(m.group(1)) if m else DEFAULT_SHEETS_PER_BUNK


def bunk_size(item, yard, rules, rule=None):
    """(sheets per bunk, source) for an item: the active pack_sizes code /
    code_regex rows with order_by 'bunk' (no yard, or this yard); none: the
    default ("N sheets per bunk" in the rule's unit, else 40). Two different
    sizes: (None, why), never picked (rule 11)."""
    rows = [r for r in rules.get('pack_sizes', [])
            if R.is_active(r) and r.get('match_type') in ('code', 'code_regex')
            and (r.get('order_by') or '').lower() == 'bunk' and r.get('yard', '') in ('', yard)
            and R.item_matches(r, item) and R.number(r.get('pack_qty'))]
    sizes = sorted({R.number(r['pack_qty']) for r in rows})
    if len(sizes) > 1:
        return None, f'pack_sizes bunk rows disagree ({", ".join(sorted(r["rule_id"] for r in rows))})'
    if sizes:
        return sizes[0], next(r['rule_id'] for r in sorted(rows, key=lambda r: r['rule_id']))
    return _default_bunk(rule or {}), 'default'


def count_in_rule_unit(ln, rule, rules):
    """(amount in the rule's unit, why not) for one PO line."""
    kind, q = C._rule_unit(rule), ln.suggested
    if kind == 'bunk':
        size, why = bunk_size(ln.item, ln.yard, rules, rule)
        return (q / size, '') if size else (None, why)
    if kind == 'usd':
        amt = ln.line_amount
        return (amt, '') if amt is not None else (None, 'no unit cost')
    if kind == 'pct':
        pct = C.jm_truck_pct(ln.item, rules.get('jm_truck_factors', []))
        return (q * pct, '') if pct is not None else (None, 'no single jm_truck_factors row')
    if kind == 'lb':
        w = _weight_per_stock_unit(ln.item, rules)
        return (q * w, '') if w is not None else (None, 'no weight per stock unit')
    if kind == 'pallet':
        per = _pallet_cartons(rule)
        pk = _pack_row(ln.item, rules, ('pallet', 'pallets'))
        if pk and R.number(pk.get('pallet_qty')):
            return q / R.number(pk['pallet_qty']), ''
        return (q / per, '') if per else (None, 'no pallet size')
    if kind in ('sheet', 'ctn', 'bag', 'pail', 'panel', 'bundle'):
        return q, ''   # the stock unit is the rule's unit (sheets, cartons, bags ...)
    return None, f"unit {rule.get('unit')!r} is not counted"


def _fmt(n):
    return f'{n:,.2f}' if isinstance(n, float) and not n.is_integer() else f'{n:,.0f}'


def hold_reason(rule, name, total):
    rid, lim, unit = rule['rule_id'], R.number(rule.get('minimum')), rule.get('unit') or ''
    kind = C._rule_unit(rule)
    if kind == 'usd':
        if 'freight-paid' in unit:
            return (f'HOLD: under {name} ${lim:,.0f} freight-paid minimum (${total:,.2f} total; '
                    f'freight applies under ${lim:,.0f}; {rid})')
        return f'HOLD: under {name} ${lim:,.0f} minimum (${total:,.2f} total; {rid})'
    if kind == 'pct':
        return (f'HOLD: {name} at {round(total):.0f}% of truck ({lim:.0f}% full truck required, '
                f'{rid})')
    if rule.get('limit_type') in ('full_truck_min', 'full_truck'):
        what = f'{_fmt(total)} bunks' if kind == 'bunk' else _fmt(total)
        return (f'HOLD: under {name} full-truck minimum ({_fmt(lim)} {unit}, {rid}); '
                f'{what} on this order')
    return f'HOLD: under {name} minimum {_fmt(lim)} {unit} ({_fmt(total)} on this order; {rid})'


def _open_pos(data, yard, supplier):
    if not supplier or vendor_name(supplier) == NO_SUPPLIER:
        return []
    want = _norm_supplier(supplier)
    rows = data.inputs.datasets.get('open_stock_pos') or []
    pos = {r['po'] for r in rows if r.get('yard') == yard and _norm_supplier(r.get('supplier')) == want}
    return sorted(pos, key=lambda p: (len(p), p))


def _open_po_note(pos):
    nums = ', '.join(f'#{p}' for p in pos)
    return f'open PO {nums} already on file for this vendor at this yard (SV 846 / 908)'


def _yard_max(yard, item, overrides, data):
    ov = overrides.get((yard, item), [])
    if len(ov) == 1:
        return R.number(ov[0]['max_qty'])
    if ov:
        return None
    pm = data.row('planner_minmax', yard, item)
    return R.number(pm['max']) if pm and pm.get('max') is not None else None


def _transfer_instead(ln, rule, d, data, router, overrides):
    """G-P under a full truck: a transfer from the yard furthest over its max,
    or None. Whole packs when the line has a pack."""
    best = None
    for y in sorted(router.yards):
        if y == ln.yard:
            continue
        srow = data.row('stock', y, ln.item)
        mx = _yard_max(y, ln.item, overrides, data)
        if srow is None or mx is None:
            continue
        free = free_stock(srow.get('on_hand'), srow.get('allocated'))
        over = free - mx
        if over > 0 and (best is None or over > best[1]):
            best = (y, over, free, mx, srow.get('on_hand'))
    if best is None:
        return None
    y, over, free, mx, on_hand = best
    give = min(ln.suggested, over)
    if ln.pack:
        give = math.floor(give / ln.pack) * ln.pack
    if give <= 0:
        return None
    rid = rule['rule_id']
    rt = router.transfer(ln.yard, ln.item, d, y, [], [rid])
    rt.notes.append(
        f'{rid} G-P full-truck fallback: {router.short(y)} is over its max by {_fmt(over)} '
        f'(free {_fmt(free)}, max {_fmt(mx)}); {_fmt(give)} by transfer instead of a G-P order under '
        f'a full truck ({_fmt(R.number(rule["minimum"]))} {rule.get("unit")})'
        + (f'; covers {_fmt(give)} of the {_fmt(ln.suggested)} needed' if give < ln.suggested else ''))
    return rt, give, on_hand


def unconfirmed_reason(rule, name, total, missing):
    rid, lim, unit = rule['rule_id'], R.number(rule.get('minimum')), rule.get('unit') or ''
    counted = f'${total:,.2f}' if C._rule_unit(rule) == 'usd' else _fmt(total)
    return (f'HOLD: {name} minimum {_fmt(lim)} {unit} not confirmed ({rid}): {counted} counted, '
            f'{len(missing)} line(s) could not be counted ({"; ".join(sorted(set(missing)))}); '
            f'never a ready PO under the minimum')


def apply_vendor_minimums(lines, items, rules, data, router, overrides, groups=None):
    """Group the ready PO lines by (vendor rule, yard, buyer sheet), count each
    group in the rule's unit and HOLD the groups under the minimum (never a
    ready PO). Per buyer sheet because each buyer places their own PO and each
    sheet's vendor_order section is checked on its own: lines on another
    sheet never fill this sheet's minimum. VM0036 (transfer_fallback) first
    turns lines into transfers from a yard over its max. Groups that cannot be
    fully counted and are under the minimum by what could be counted are held
    as "not confirmed". Lines in groups that meet the minimum keep vendor_rule
    and their counted amount for the check.
    Every PO line also gets a note when its yard already has an open stock PO
    with the same supplier. Changes the lines in place."""
    groups = VENDOR_GROUPS if groups is None else groups
    by_id = {r['rule_id']: r for r in rules.get('vendor_minimums', [])}
    grouped = {}
    for ln in lines:
        if (ln.kind != 'po' or not ln.ready or ln.route.sheet == UNROUTED or not ln.vendor_rule
                or not ln.suggested or ln.vendor_rule not in groups):
            continue
        rule = by_id.get(ln.vendor_rule)
        if rule is None or rule.get('limit_type') not in C._TOTAL_MIN_TYPES:
            continue
        grouped.setdefault((ln.vendor_rule, ln.yard, ln.route.sheet), []).append(ln)

    for (rid, yard, _sheet), gl in sorted(grouped.items()):
        rule, g = by_id[rid], groups[rid]
        name = g.get('name') or rule['vendor'].split(' (')[0]
        lim = R.number(rule.get('minimum'))
        total, missing = 0, []
        for ln in gl:
            n, why = count_in_rule_unit(ln, rule, rules)
            ln.counted = None if n is None else R.number(round(n, 4))
            if n is None:
                missing.append(why)
            else:
                total += n
        total = R.number(round(total, 4))
        if lim is None or total >= lim:
            continue
        pos = _open_pos(data, yard, gl[0].raw_vendor)
        if missing:
            reason = unconfirmed_reason(rule, name, total, missing)
            if pos:
                reason += f'; {_open_po_note(pos)}: add these lines to it'
            for ln in gl:
                ln.hold_reasons.append(reason)
            continue
        held = gl
        if g.get('transfer_fallback'):
            held = []
            for ln in gl:
                got = _transfer_instead(ln, rule, items.get(ln.item) or {}, data, router, overrides)
                if got is None:
                    held.append(ln)
                    continue
                ln.route, ln.suggested, ln.hub_on_hand = got
                ln.counted = None
            if not held:
                continue
            total = R.number(round(sum(ln.counted or 0 for ln in held), 4))
        reason = hold_reason(rule, name, total)
        if g.get('transfer_fallback'):
            reason += '; no over-max yard available for transfer'
        if pos:
            reason += f'; {_open_po_note(pos)}: add these lines to it'
        for ln in held:
            ln.hold_reasons.append(reason)

    for ln in lines:
        if ln.kind == 'po' and not ln.in_check and ln.route.sheet != UNROUTED:
            pos = _open_pos(data, ln.yard, ln.raw_vendor)
            if pos and not ln.on_hold:
                ln.route.notes.append(_open_po_note(pos))


# SV 907 item flags (2026-12-17). Flags only: no line is moved or dropped.
DELETED_FLAG = ('SV 907: product deleted in BisTrack (Product Deleted = Y); check the item is '
                'still wanted before ordering')
SPECIAL_ZZ_FLAG = ('SV 907: special-order code (Special zz = Y). original/gen.py:251 leaves zz '
                   'codes off the order sheets ("Special orders (zz_SO) ... aren\'t on here", '
                   'gen.py:589, 726); not applied here (no rules-table row yet): check before '
                   'ordering')


def item_flags(d):
    """Flags from an item's details: Product Deleted = Y and Special zz = Y
    (SV 907). Items without these fields (no 907) give none."""
    out = []
    if S.is_yes(d.get('product_deleted')):
        out.append(DELETED_FLAG)
    if S.is_yes(d.get('special_zz')):
        out.append(SPECIAL_ZZ_FLAG)
    return out


def _request(yard, item, d, rt, run_date):
    line_cat = (d.get('hub_group') or '') if d.get('category') == 'hub' else (d.get('category') or '')
    return line_cat, {'item': item, 'yard': yard, 'from_yard': rt.from_yard, 'kind': rt.kind,
                      'run_date': run_date, 'sheet_type': S.HUB if rt.sheet in HUB_SHEETS else '',
                      'vendor_rule': d.get('vendor_rule') or '',
                      'description': d.get('description') or '', 'category': line_cat}


def _spokes(hub, item, d, router):
    """Yards that get this item from hub: a transfer from it or a need that rides
    its order, by the same routing the sheets use. [(yard, Route)]."""
    out = []
    for y in sorted(router.yards):
        if y == hub:
            continue
        rt = router.route(y, item, d)
        if (rt.kind == 'transfer' and rt.from_yard == hub) or rt.rides_hub == hub:
            out.append((y, rt))
    return out


def _add_hub_spokes(request, hub, item, d, router):
    """Max 2026-12-17, rule 3: a PO at a yard other yards get the item from is a
    hub row. request['hub_spokes'] names those yards; suggest() orders back to
    the hub's own max after the open transfers out, never adding the spokes."""
    spokes = _spokes(hub, item, d, router)
    if spokes:
        request['hub_spokes'] = [y for y, _rt in spokes]


def _candidate(yard, item, d, router, data, rules, run_date, overrides, review_bt, counts,
               groups=None):
    rt = router.route(yard, item, d)
    line_cat, request = _request(yard, item, d, rt, run_date)
    if not request['vendor_rule'] and rt.kind == 'po' and rt.sheet != UNROUTED and not rt.rides_hub:
        request['vendor_rule'], problem = resolve_vendor_rule(
            yard, item, d, rt, line_cat, rules, VENDOR_GROUPS if groups is None else groups)
        if problem:
            rt.notes.append(problem)
    if rt.kind == 'po' and rt.sheet != UNROUTED and not rt.rides_hub:
        _add_hub_spokes(request, yard, item, d, router)
    if d.get('category_source') == S.SV907_CATEGORY_SOURCE:
        rt.notes.append(S.SV907_CATEGORY_NOTE)
    s = suggest(request, data.narrow([item]), rules).as_dict()
    f = s.get('figures') or {}
    planner_given = data.inputs.has('planner_minmax')
    # A min/max from planner.html is judged like an override (RULES.md 1.6).
    has_ov = bool(overrides.get((yard, item))) or yard in (f.get('planner_minmax') or {})
    reasons = []
    if s['qty'] is not None and s['qty'] > 0:
        pass
    elif s['qty'] == 0:
        if f.get('raw', 0) > 0:   # at or below min, but the sender has nothing to spare
            reasons.append('suggested 0: ' + '; '.join(x for x in s['reasons'] if 'spare' in x)
                           or 'suggested 0 although at or below min')
        else:
            _count(counts, 'zero: above min, 0/0, skip or no 12-month sales')
            return None
    elif s['status'] == 'hold':
        _count(counts, HOLD_COUNT)
        return None
    elif has_ov:
        reasons.append(f"no suggested quantity ({s['status']}): " + '; '.join(s['open']))
    else:
        bt = (f.get('bistrack_minmax') or {}).get(yard)
        srow = data.row('setup', yard, item)
        pos = f.get('position')
        if (review_bt and bt and srow is not None and str(srow.get('stocked', '')).upper().startswith('Y')
                and bt[0] is not None and pos is not None and pos <= bt[0] and (bt[1] or 0) > 0):
            head = ('no active minmax override and not in planner.html: no quantity (RULES.md 1.6: '
                    'min/max from the planner, not BisTrack). ' if planner_given else
                    "no active minmax override: no quantity (RULES.md 1.6: min/max from "
                    "the planner, not BisTrack, until Hugh's all-yards load is confirmed). ")
            reasons.append(head + f"For review only: BisTrack (SV 893) shows min {bt[0]} / max {bt[1]} "
                           f"and the position is {pos}")
        else:
            _count(counts, NOT_JUDGED_NOT_IN_PLANNER if planner_given else NOT_JUDGED_NO_PLANNER)
            return None
    if rt.review:
        reasons.insert(0, rt.review)
    if f.get('transfers_out'):
        rt.notes.append(f"hub row: {f['transfers_out']:g} on open transfers out taken off; back to "
                        f'its own max, spokes not added (Max 2026-12-17)')
    stock = data.row('stock', yard, item)
    sales = data.row('sales_12m', yard, item)
    sender = data.row('stock', rt.from_yard, item) if rt.from_yard else None
    on_order = None
    if 'on_order' in f or 'transfers_in' in f:
        on_order = (f.get('on_order') or 0) + (f.get('transfers_in') or 0)
    return OrderLine(
        yard=yard, item=item, route=rt, description=d.get('description') or '',
        vendor=vendor_name(d.get('vendor')), raw_vendor=d.get('vendor') or '',
        category=d.get('category') or '', line_category=line_cat,
        seller=SELLER.get(((d.get('abc_by_yard') or {}).get(yard) or d.get('abc') or '').upper(), ''),
        unit_cost=unit_cost(d, yard),
        vendor_rule=request['vendor_rule'] or '', suggestion=s,
        suggested=s['qty'], check_reasons=reasons,
        on_hand=stock.get('on_hand') if stock else None, on_order=on_order,
        min=f.get('min'), max=f.get('max'),
        days_left=days_left(stock.get('on_hand') if stock else None,
                            sales.get('sold_12m') if sales else None),
        pack=(f.get('pack') or {}).get('multiple'),
        hub_on_hand=sender.get('on_hand') if sender else None,
        item_flags=item_flags(d))


def _draft_line(ln, sheet_type, hub_sheet):
    dl = S.DraftLine(sheet_type=sheet_type, item=ln.item, yard=ln.yard,
                     qty=ln.suggested if (ln.suggested is not None and not ln.in_check) else 0,
                     vendor=ln.raw_vendor, category=ln.line_category, from_yard=ln.route.from_yard,
                     vendor_rule=ln.vendor_rule, description=ln.description,
                     stock_used=(ln.suggestion.get('figures') or {}).get('free'))
    if ln.vendor_rule and ln.counted is not None and not ln.in_check:
        dl.counted = ln.counted
        dl.amount = ln.line_amount
    if hub_sheet and ln.yard == GJ and ln.min is not None and ln.max is not None:
        dl.sheet_min, dl.sheet_max = ln.min, ln.max
    return dl


def _key(dl):
    return (dl.item, dl.yard, dl.from_yard)


def _run(lines, sheet_type, data, rules, run_date, hub_yard='', extra=(), gj_scope=None):
    """build_sheet on these lines. Returns (SheetResult, {key: result line}).
    gj_scope: the GJ hub default items a hub workbook must carry (None: all)."""
    dls = [_draft_line(ln, sheet_type, sheet_type == S.HUB) for ln in lines] + list(extra)
    sheet = S.Sheet(sheet_type, run_date, dls, hub_yard, gj_hub_scope=gj_scope)
    items = sorted({dl.item for dl in dls})
    res = S.build_sheet(sheet, data.inputs_for(items), rules, suggest=True)
    return res, {_key(dl): dl for dl in res.lines}


def _gj_hub_reference(rules, shown, scope_items=None):
    """GJ hub min/max rows (check_gj_hub_minmax scope, limited to scope_items
    when given) and reference draft lines for the ones not already shown on an
    order line. Retired-only defaults are left out."""
    active = _active_overrides(rules)
    keep = set(gj_hub_default_items(rules))
    scope = sorted({(r['yard'], r['item']) for r in rules.get('minmax_overrides', [])
                    if r['yard'] == GJ and r.get('source_ref', '').startswith('gj_hub_defaults')
                    and r['item'] in keep and (scope_items is None or r['item'] in scope_items)})
    rows, extra = [], []
    for yard, item in scope:
        act = active.get((yard, item), [])
        if len(act) != 1:
            rows.append({'item': item, 'min': None, 'max': None, 'rule': '',
                         'tab': '', 'flag': f'{len(act)} active rows; not shown (rule 11 / pending)'})
            continue
        mn, mx = R.number(act[0]['min_qty']), R.number(act[0]['max_qty'])
        rows.append({'item': item, 'min': mn, 'max': mx, 'rule': act[0]['rule_id'],
                     'tab': shown.get(item, ''), 'flag': ''})
        if item not in shown:
            extra.append(S.DraftLine(sheet_type=S.HUB, item=item, yard=GJ, qty=0,
                                     sheet_min=mn, sheet_max=mx))
    return rows, extra


def _build_one(key, lines, data, rules, run_date, yards, gj_scope=None):
    lines = sorted(lines, key=lambda ln: (ln.route.tab, ln.yard, ln.item))
    who = {HUB_SHEET: 'Hugh', HUB_INSULATION: 'Kaleo + Hugh', COLORISTS: 'Colorists',
           UNROUTED: 'Unrouted review'}.get(key, key)
    if key == HUB_SHEET:
        base = 'Order-Sheet_Hub-ACT-Grid_Hugh'          # ER0072 (gen.py:597 built one hub file)
    elif key == HUB_INSULATION:
        base = 'Order-Sheet_Hub-Insulation_Kaleo-Hugh'  # ER0071
    elif key == COLORISTS:
        base = 'Order-Sheet_Stucco-Plaster_Colorists'  # gen.py:598
    elif key == UNROUTED:
        base = 'Order-Sheet_Unrouted_Review'
    else:
        first = lines[0].route.tab.split(' - ')[0] if lines else 'GJ'
        base = f'Order-Sheet_{first}_{key}'            # gen.py:599-600
    bs = BuyerSheet(key, who, base, short=dict(yards),
                    planner_minmax=data.inputs.has('planner_minmax'))

    draft = [ln for ln in lines if ln.ready]
    review = [ln for ln in lines if ln.in_check]
    if key == UNROUTED:
        review, draft = lines, []
        for ln in lines:
            if not ln.check_reasons:
                ln.check_reasons.append(ln.route.review)

    # Order sections.
    if key in HUB_SHEETS:
        # Each hub workbook carries (and checks) its own GJ hub defaults (PR #40).
        if key == HUB_SHEET or gj_scope is not None:
            shown = {ln.item: ln.route.tab for ln in draft if ln.yard == GJ and ln.min is not None}
            bs.hub_minmax, extra = _gj_hub_reference(rules, shown, gj_scope)
        else:
            extra = ()
        sections = [('hub', S.HUB, draft, extra)]
    else:
        sections = [('vendor_order', S.VENDOR_ORDER, [ln for ln in draft if ln.kind == 'po'], ()),
                    ('transfer', S.TRANSFER, [ln for ln in draft if ln.kind == 'transfer'], ())]
    for name, st, sl, extra in sections:
        if not sl and not extra:
            continue
        scope = (gj_scope if gj_scope is not None or key != HUB_INSULATION else frozenset())
        res, back = _run(sl, st, data, rules, run_date, GJ if st == S.HUB else '', extra,
                         scope if st == S.HUB else None)
        bs.sections.append({'section': name, 'checks_run': res.checks_run,
                            'checks_not_run': res.checks_not_run, 'blocked': res.blocked})
        for msg in res.review:
            if msg not in bs.review:
                bs.review.append(f'{name}: {msg}' if not msg.startswith(name) else msg)
        bs.blocks.extend({**b, 'section': name} for b in res.blocks)
        for ln in sl:
            dl = back.get((ln.item, ln.yard, ln.route.from_yard))
            ln.review = list(dl.review) if dl else []
            if res.blocked:
                mine = [f"{b['check']}: {b['message']}" for b in res.blocks
                        if b['item'] in (ln.item, '')]
                ln.check_reasons.append(
                    f'{name} section blocked, not a draft (' + ('; '.join(mine) if mine else
                    f'{len(res.blocks)} block(s) on other lines; see the Checks tab') + ')')
        if st == S.HUB:
            for row in bs.hub_minmax:
                dl = back.get((row['item'], GJ, ''))
                if dl is not None and not row['tab']:
                    row['flag'] = '; '.join(m for m in dl.review if m.startswith('gj_hub_minmax'))
            for b in res.blocks:
                if b['check'] == 'gj_hub_minmax':
                    for row in bs.hub_minmax:
                        if row['item'] == b['item']:
                            row['flag'] = '; '.join(filter(None, [row['flag'], 'BLOCK: ' + b['message']]))

    # Check-before-ordering lines: checked as review lines (qty 0); blocks shown as flags.
    for kind, st in (('po', S.VENDOR_ORDER), ('transfer', S.TRANSFER)):
        sl = [ln for ln in review if ln.kind == kind]
        if not sl:
            continue
        res, back = _run(sl, st, data, rules, run_date)
        for ln in sl:
            dl = back.get((ln.item, ln.yard, ln.route.from_yard))
            ln.review = list(dl.review) if dl else []
            ln.review += [f"would block if ordered: {b['check']}: {b['message']}"
                          for b in res.blocks if b['item'] == ln.item and b['yard'] in (ln.yard, ln.route.from_yard, '')]
    if key in HUB_SHEETS and draft:
        bs.review.append("hub orders go back to the hub's own max after the open transfers out; "
                         "the spokes' shortfalls are not added on top (Max 2026-12-17); the network "
                         'check before a hub PO (RULES.md 7.10) is not applied')

    # Tabs.
    tabs = {}
    for ln in lines:
        t = tabs.setdefault(ln.route.tab, Tab(ln.route.tab, ln.yard))
        if ln.in_check:
            t.check.append(ln)
        elif ln.on_hold:
            t.hold.append(ln)
        elif ln.kind == 'transfer':
            t.xfer.setdefault(ln.route.from_yard, []).append(ln)
        else:
            t.po.setdefault(ln.vendor, []).append(ln)
    bs.tabs = [tabs[n] for n in sorted(tabs)]
    return bs


# ---------------------------------------------------------------------------
# Rendering (pure: rows per tab) and writing
# ---------------------------------------------------------------------------

def _money(n):
    return f'${n:,.0f}'


def _dkey(ln):
    return (ln.days_left if isinstance(ln.days_left, int) else 10 ** 6, ln.item)


def _join(xs):
    out = []
    for x in xs:
        if x and x not in out:
            out.append(x)
    return '; '.join(out)


def _line_cells(ln, xfer):
    rids = (ln.suggestion or {}).get('rule_ids') or []
    note = _join(ln.route.notes + ([f"rules: {', '.join(rids)}"] if rids else []))
    if ln.route.from_yard and ln.in_check:
        note = _join([f'transfer from {ln.route.from_yard}', note])
    flag = _join((ln.hold_reasons if ln.on_hold else []) + ln.check_reasons + ln.review
                 + ln.item_flags)
    pack = ln.hub_on_hand if xfer else ln.pack
    sugg = ln.suggested if ln.suggested is not None else ''
    return [ln.item, ln.description, ln.seller, ln.on_hand, ln.on_order, ln.min, ln.max,
            ln.days_left, sugg, None, pack, note, flag, ln.line_amount, None]


def _sum(lines):
    amts = [ln.line_amount for ln in lines]
    known = sum(a for a in amts if a is not None)
    unknown = sum(1 for a in amts if a is None)
    return known, unknown


def _total_text(lines):
    known, unknown = _sum(lines)
    return _money(known) + (f' ({unknown} line{"s" if unknown != 1 else ""} with no cost)'
                            if unknown else '')


def tab_rows(t, short=None):
    short = short or {}
    rows = [('header', list(PO_HEADER))]
    vs = sorted(t.po.items(), key=lambda kv: (kv[0] == NO_SUPPLIER, -_sum(kv[1])[0], kv[0]))
    for v, ls in vs:
        rows.append(('vendor', [f'Order from {v}  -  {len(ls)} line{"s" if len(ls) != 1 else ""}, '
                                f'{_total_text(ls)}']))
        rows += [('normal', _line_cells(ln, False)) for ln in sorted(ls, key=_dkey)]
    if t.xfer:
        rows.append(('header', list(XFER_HEADER)))
    for frm, ls in sorted(t.xfer.items()):
        f, to = short.get(frm, frm), short.get(t.yard, t.yard)
        rows.append(('transfer', [f'Transfer from {f} to {to}  -  {len(ls)} '
                                  f'line{"s" if len(ls) != 1 else ""} (not a PO). {f} ships it.']))
        rows += [('normal', _line_cells(ln, True)) for ln in sorted(ls, key=_dkey)]
    if t.hold:
        rows.append(('check', [f'Hold (vendor minimum not met)  -  {len(t.hold)} '
                               f'line{"s" if len(t.hold) != 1 else ""}, not a PO, left out of the '
                               f'totals']))
        rows += [('normal', _line_cells(ln, False)) for ln in sorted(t.hold, key=_dkey)]
    if t.check:
        rows.append(('check', [f'Check before ordering  -  {len(t.check)} '
                               f'line{"s" if len(t.check) != 1 else ""}, left out of the totals']))
        rows += [('normal', _line_cells(ln, bool(ln.route.from_yard)))
                 for ln in sorted(t.check, key=_dkey)]
    return rows


WHAT = ['A suggested stock order for your tab, built from BisTrack on hand, allocated, open POs and '
        'open transfers (read only).',
        'Min and Max come from the approved min/max overrides only. Items with no override get no '
        'suggested number: they are listed under "Check before ordering" (RULES.md 1.6).',
        'Nothing has been ordered and nothing was sent. You review it and place the POs (or transfer '
        'requests) the way you normally do.']
WHAT_PLANNER = [WHAT[0],
                'Min and Max come from the approved min/max overrides, else from the planner '
                '(planner.html, RULES.md 1.6). Items in neither get no suggested number.',
                WHAT[2]]
HOW = ['1. Open your tab. Lines are grouped by vendor, with the vendor total in the band row.',
       '2. "Suggested" is the planner\'s number, rounded to the pack where a pack rule exists. '
       '"Order" (and "Send") is blank for you to fill in.',
       '3. "Days left" is how long on hand lasts at the 12-month sell rate. Lowest first is most urgent.',
       '4. Transfer sections are not POs: the sending yard ships them.',
       '5. "Check before ordering" lines have no number or a problem; the reason is in '
       '"Flag / reason". They are left out of the totals.',
       '6. "Flag / reason" lists what a check flagged on the line. Change anything that looks wrong.',
       '7. "Hold" lines are under a vendor minimum (the group total and the minimum are in "Flag / '
       'reason"). They are not a PO until the order reaches the minimum.']


def start_rows(bs, run_date):
    rows = [('title', ['', f'Suggested stock order - {bs.who} - {run_date}']),
            ('bold', ['', 'Tab', 'PO lines', 'PO $', 'Transfer lines', 'Check lines', 'Hold lines'])]
    for t in bs.tabs:
        po = [ln for ls in t.po.values() for ln in ls]
        xf = sum(len(ls) for ls in t.xfer.values())
        rows.append(('normal', ['', t.name, len(po), _total_text(po), xf, len(t.check),
                                len(t.hold)]))
    if bs.hub_minmax:
        rows.append(('normal', ['', 'GJ hub min/max', f'{len(bs.hub_minmax)} agreed items']))
    blocked = [s['section'] for s in bs.sections if s['blocked']]
    if blocked:
        rows += [('normal', []), ('check', ['', f'BLOCKED: {", ".join(blocked)}. Those lines are not '
                                             'a draft; they are under "Check before ordering". See the '
                                             'Checks tab.'])]
    if bs.key == UNROUTED:
        rows += [('normal', []), ('check', ['', 'Review list, not an order sheet: these lines could '
                                             'not be given to a buyer. The reason is on each line.'])]
    what = WHAT_PLANNER if bs.planner_minmax else WHAT
    for title, text in (('What this is', what), ('How to use it', HOW)):
        rows += [('normal', []), ('bold', ['', title])] + [('normal', ['', x]) for x in text]
    return rows


def checks_rows(bs):
    rows = [('header', ['Section', 'Kind', 'Check', 'Detail'])]
    for s in bs.sections:
        for c in s['checks_run']:
            rows.append(('normal', [s['section'], 'ran', c, '']))
        for c, why in sorted(s['checks_not_run'].items()):
            rows.append(('normal', [s['section'], 'not run', c, why]))
    for b in bs.blocks:
        rows.append(('check', [b.get('section', ''), 'BLOCK', b['check'],
                               f"{b['item']} {b['yard']}: {b['message']}".strip()]))
    for msg in bs.review:
        rows.append(('normal', ['', 'flag', '', msg]))
    return rows


def hub_minmax_rows(bs):
    rows = [('header', list(HUB_MINMAX_HEADER))]
    for r in bs.hub_minmax:
        rows.append(('normal', [r['item'], r['min'], r['max'], r['rule'], r['tab'], r['flag']]))
    return rows


def render_tabs(bs, run_date):
    """[(tab name, rows, widths)] for one workbook, in order."""
    tabs = [('Start here', start_rows(bs, run_date), [4, 60, 12, 16, 14, 12, 12])]
    for t in bs.tabs:
        tabs.append((t.name, tab_rows(t, bs.short), WIDTHS))
    if bs.hub_minmax:
        tabs.append(('GJ hub min-max', hub_minmax_rows(bs), [16, 10, 10, 10, 24, 60]))
    tabs.append(('Checks', checks_rows(bs), [14, 10, 22, 100]))
    return tabs


def file_name(bs, run_date):
    return f'{bs.file_base}_{run_date}.xlsx'


def write_sheets(result, outdir):
    """One .xlsx per sheet into outdir. Returns the file names written."""
    from .xlsx import write_workbook
    if result.refusal:
        raise ValueError(f'refused: {result.refusal}')
    os.makedirs(outdir, exist_ok=True)
    names = []
    for bs in result.sheets:
        fn = file_name(bs, result.run_date)
        write_workbook(os.path.join(outdir, fn), render_tabs(bs, result.run_date))
        names.append(fn)
    return names


def sheet_counts(bs, run_date):
    """Per-sheet counts. The one place these numbers are computed: summary() and
    the browser page (planner/order_summary.py) both use it."""
    ls = list(bs.lines())
    po = [ln for ln in ls if ln.ready and ln.kind == 'po']
    return {
        'sheet': bs.key, 'file': file_name(bs, run_date),
        'tabs': [t.name for t in bs.tabs],
        'po_lines': len(po), 'transfer_lines': sum(1 for ln in ls if ln.ready and ln.kind == 'transfer'),
        'check_lines': sum(1 for ln in ls if ln.in_check),
        'hold_lines': sum(1 for ln in ls if ln.on_hold),
        'po_dollars': round(_sum(po)[0], 2),
        'po_lines_costed': sum(1 for ln in po if ln.line_amount is not None),
        'po_lines_no_cost': sum(1 for ln in po if ln.line_amount is None),
        'blocked_sections': [s['section'] for s in bs.sections if s['blocked']]}


def summary(result):
    """A plain dict (counts only, no names of customers) for the CLI and tests."""
    out = {'run_date': result.run_date, 'source': result.source, 'refusal': result.refusal,
           'not_on_sheets': dict(sorted(result.counts.items())),
           'history_merges': dict(sorted(result.history.items())),
           'sheets': [sheet_counts(bs, result.run_date) for bs in result.sheets]}
    return json.loads(json.dumps(out, default=str))
