"""Read the rules tables (rules/*.csv) and match their rows to items.

Standard library only. The checks take rows as arguments (so tests and the
nightly job can pass rows from Supabase later); these helpers are for the
row handling every check shares.

Row status (rules/README.md, Max 2026-12-14):
- active: used. If pending_on is set, the row is used AND the item is flagged.
- pending / open_question: never used; the item is flagged for a person.
- retired: never used, never flagged.
"""
import csv
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES_DIR = os.path.join(ROOT, 'rules')

ACTIVE = 'active'
NOT_YET_USABLE = ('pending', 'open_question')
RETIRED = 'retired'


def load_table(table, **match):
    """Rows of rules/<table>.csv whose columns equal every keyword given."""
    with open(os.path.join(RULES_DIR, table + '.csv'), newline='') as f:
        return [r for r in csv.DictReader(f)
                if all(r.get(k) == v for k, v in match.items())]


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
