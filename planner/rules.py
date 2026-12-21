"""Read the rules tables (rules/*.csv) and match their rows to items.

Standard library only. The checks take rows as arguments; these helpers are
for the row handling every check shares.

Source (PR #35): load_table() reads rules/*.csv unless an override is active
(rules_override(), set by scripts/nightly_publish.py with the rows
planner/rules_supabase.py loaded from Supabase). The override covers
RULES_TABLES only; rule_inventory is always the CSV.

Row status (rules/README.md, Max 2026-12-14):
- active: used. If pending_on is set, the row is used AND the item is flagged.
- pending / open_question: never used; the item is flagged for a person.
- retired: never used, never flagged.
"""
import contextlib
import csv
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES_DIR = os.path.join(ROOT, 'rules')

ACTIVE = 'active'
NOT_YET_USABLE = ('pending', 'open_question')
RETIRED = 'retired'


# The rules tables the planner reads (rules/<name>.csv; public.rules_<name> in
# Supabase). rules/rule_inventory.csv is a repo-only coverage map: never here,
# never overridden.
RULES_TABLES = ('email_routing', 'history_merges', 'hub_items', 'item_skips', 'item_weights',
                'jm_truck_factors', 'minmax_overrides', 'never_out', 'notes_archive',
                'pack_sizes', 'people', 'storage_caps', 'supplier_overrides',
                'vendor_minimums', 'vendor_notes', 'yards')

# PR #35: rows loaded from somewhere else (Supabase) to use instead of the CSVs.
# None (the default) means every table is read from rules/*.csv as before.
# Set only through rules_override() / set_rules_override(); the nightly publish
# sets it around one build and clears it afterwards.
_OVERRIDE = None


def set_rules_override(rules):
    """Use these rows ({table: [row dict, ...]} for every name in RULES_TABLES,
    each row shaped like a csv.DictReader row: str values in CSV header order)
    instead of rules/*.csv. Rows are copied. A missing table raises ValueError:
    never a mix of sources, never an empty table by accident."""
    global _OVERRIDE
    if not isinstance(rules, dict):
        raise ValueError('rules override must be a dict of tables')
    missing = [t for t in RULES_TABLES if t not in rules]
    if missing:
        raise ValueError('rules override is missing table(s): ' + ', '.join(missing))
    _OVERRIDE = {t: [dict(r) for r in rules[t]] for t in RULES_TABLES}


def clear_rules_override():
    global _OVERRIDE
    _OVERRIDE = None


def rules_override_active():
    return _OVERRIDE is not None


@contextlib.contextmanager
def rules_override(rules):
    """with rules_override(rules): ... reads those rows instead of the CSVs,
    then goes back to the CSVs (also on an error)."""
    set_rules_override(rules)
    try:
        yield
    finally:
        clear_rules_override()


def _csv_rows(table):
    with open(os.path.join(RULES_DIR, table + '.csv'), newline='') as f:
        return list(csv.DictReader(f))


def load_table(table, **match):
    """Rows of rules/<table>.csv (or of the active override, for a table in
    RULES_TABLES) whose columns equal every keyword given. Fresh dicts on
    every call, as csv.DictReader gives."""
    if _OVERRIDE is not None and table in RULES_TABLES:
        rows = [dict(r) for r in _OVERRIDE[table]]
    else:
        rows = _csv_rows(table)
    return [r for r in rows if all(r.get(k) == v for k, v in match.items())]


def is_active(row):
    return row.get('status') == ACTIVE


def is_unusable_pending(row):
    """Answered or asked, but a value or load is missing: never used, flagged."""
    return row.get('status') in NOT_YET_USABLE


def pending_text(row):
    """What a person still has to supply for this row ('' when nothing)."""
    return (row.get('pending_on') or '').strip()


def split_list(value):
    """'Eagle;Grand Junction' -> ['Eagle', 'Grand Junction']."""
    return [p.strip() for p in (value or '').split(';') if p.strip()]


def yard_in_scope(scope, yard):
    """True if a rule's yard scope ('', 'all yards', 'A;B', 'A') covers yard."""
    scope = (scope or '').strip()
    if not scope or scope.lower() in ('all', 'all yards'):
        return True
    return yard in split_list(scope)


def item_matches(row, item, item_field='item', description=''):
    """Does a code / code_regex / desc_regex row cover this item code?
    Category rows never match an item code on their own (the item's category
    is not in the row); callers handle them separately."""
    pattern = row.get(item_field, '')
    kind = row.get('match_type', 'code') or 'code'
    if kind == 'code':
        return pattern == item
    if kind == 'code_regex':
        return re.search(pattern, item) is not None
    if kind == 'desc_regex':
        return bool(description) and re.search(pattern, description) is not None
    return False


def category_matches(row, category, item_field='item'):
    """A category row covers a line whose category is given and named in the
    row's category column or item text (case-insensitive word match)."""
    if (row.get('match_type') or '') != 'category' or not category:
        return False
    text = ' '.join([row.get('category', ''), row.get(item_field, '')]).lower()
    return re.search(r'\b' + re.escape(category.lower()) + r'\b', text) is not None


def number(value):
    """'80' -> 80, '39.85' -> 39.85, '' -> None. Integral floats become int."""
    if value is None or value == '':
        return None
    if isinstance(value, (int, float)):
        n = value
    else:
        n = float(str(value).replace(',', ''))
    return int(n) if float(n).is_integer() else n
