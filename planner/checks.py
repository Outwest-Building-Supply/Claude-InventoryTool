"""Pre-draft checks (the check gate, original/RULES.md section 3).

Session 6: API only. Every check_* function is a stub that raises
NotImplementedError. Session 7 implements them as hard blocks: a sheet that
fails any check cannot become a draft (CLAUDE.md rule 10).

Shared conventions for Session 7:
- Every check returns a CheckResult (except check_pull_complete, which raises
  PullIncompleteError on a bad pull).
- A Finding with severity "block" stops the draft. "flag" sends the line to a
  person (open questions, stale notes, setup mismatches).
- Rules come from the rules tables (rows as dicts read from rules/*.csv).
  Rows with status "open_question" are never used as if answered: the check
  flags the item instead (CLAUDE.md rule 11).
- Status "pending" (answered, but a value or an outside load is missing) is
  treated like "open_question": never used, the item is flagged. "retired"
  rows (losing options, replaced rows, archived notes) are never used and
  never flagged. An "active" row with pending_on is used, and the check adds
  a flag carrying pending_on (docs/pending-answers.md).
- Skips vs min/max (Max 2026-12-14 Q18): item_skips.skip_duration
  "permanent" wins over an active min/max; "one_time" (a hold) does not: the
  min/max is used and the network check still runs. A one_time hold with no
  expires_on is flagged.
"""
from dataclasses import dataclass, field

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


class PullIncompleteError(Exception):
    """A BisTrack pull came back cut off, oversized or short of its row count."""


def _todo(what):
    raise NotImplementedError(f'Session 7: {what}')


# Error 1
def check_vendor_minimum(order_lines, vendor_minimums, item_weights):
    """Block any vendor truck/order under its minimum (vendor_minimums.csv).
    Count only what counts (what_counts / what_doesnt_count), weigh lb
    minimums with item_weights.csv. values['totals'][rule_id] = counted total."""
    _todo('vendor truck and order minimums (vendor_minimums.csv)')


# Error 2
def check_free_stock(sheet_lines, stock_rows):
    """Judge on FREE stock = on hand minus allocated to sales orders.
    Block a sheet line whose stock figure is higher than free stock.
    values['free'][(yard, item)] = free stock."""
    _todo('free stock = on hand minus allocated (stock_level / SV 894, SV 847)')


# Error 3
def check_transfers_not_stock(item, yard_free_stock, open_pos, open_transfers):
    """Network supply = free stock at every yard + open POs. Transfers between
    yards add nothing. values['network_supply'] = that number."""
    _todo('transfers between yards add nothing to network stock')


# Error 4
def check_customer_po(open_po_lines, customer_po_lines):
    """Customer PO lines are not stock: exclude them from on order and cover.
    values['on_order'][(yard, item)] = on order after the exclusion."""
    _todo('customer PO lines excluded from on order and cover')


# Error 5
def check_pack_size(order_lines, pack_sizes):
    """Block PO/transfer quantities that are not whole packs/pallets
    (pack_sizes.csv, active rows only)."""
    _todo('whole packs and pallets (pack_sizes.csv)')


# Error 6
def check_hub_items(hub_sheet_lines, hub_items):
    """Block lines on a hub sheet that are not that hub's items
    (hub_items.csv: not_hub, stocked_at_one_yard elsewhere)."""
    _todo('only hub items on the hub sheet (hub_items.csv)')


# Error 7
def check_email_recipients(draft, email_routing, people):
    """Block To/Cc names the routing rules exclude (email_routing.csv,
    RULES.md 6.13). draft = {'message_type', 'yard', 'to': [...], 'cc': [...]}."""
    _todo('email To/Cc by the routing rules (email_routing.csv)')


# Error 8
def check_transfer_sense(transfers, yard_rows):
    """Block transfers that make no sense: receiving yard sold 0 in 12 months,
    receiving yard above min, ends over max, sender drops below its min,
    steel not in 10s (RULES.md 3.8, 10.10)."""
    _todo('transfers that make sense (check.py transfer rules)')


# Error 9
def check_note_currency(sheet_notes, rules, run_date):
    """Flag any note shown on a sheet that is not a current rule: buyers.json
    notes are dated status notes, not rules (Q22), and any note that
    contradicts a newer active rule."""
    _todo('old notes never shown as current')


# Error 10
def check_deterministic(plan_inputs, runs=2):
    """Run the plan for the same inputs `runs` times.
    values['outputs'] = list of outputs; a block finding if they differ."""
    _todo('same input gives the same output')


# Error 11
def check_gj_hub_minmax(sheet_minmax, minmax_overrides):
    """GJ hub min/max: block GJ hub items whose agreed active min/max is
    missing from the sheet or differs from it; flag items whose rows are open
    questions or pending (never use them). values['applied'] maps
    (yard, item) -> (min, max) from active rows only; retired rows are ignored.
    Since Max 2026-12-14 Q13/Q19, GJ 2310 is 80/160 and the GJ hub defaults
    are active (MM0646 to MM0664)."""
    _todo('GJ hub min/max finished (minmax_overrides.csv, gj_hub_defaults)')


# Error 12
def check_load_line_by_line(load_rows, minmax_overrides, bistrack_rows):
    """Check every line of Hugh's load file (BranchCode, ProductCode,
    StockLevelMin, StockLevelMax, Stocked) against approved min/max and
    against what BisTrack shows afterwards (SV 893). Block unapproved lines;
    flag lines BisTrack did not take."""
    _todo("Hugh's load checked line by line")


# Error 13
def check_pull_complete(pull, max_chars=80000):
    """Raise PullIncompleteError when a pull is cut off (truncation note, last
    row cut mid-row, fewer rows than reported) or over max_chars. Otherwise
    return the parsed rows. Never return zeros for rows that were lost."""
    _todo('cut-off or oversized pulls raise a hard error')


# Error 14 (decision record decision 3)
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
    _todo('Stocked Y with 0/0 min/max is flagged')
