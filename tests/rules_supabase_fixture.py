"""Test helper (not a test module): rules tables shaped as PostgREST returns them.

supabase_rules_rows(table) turns rows of rules/<table>.csv (read at run time,
nothing copied into the repository) into what GET /rest/v1/rules_<table>
gives: numeric columns as JSON numbers (Decimal, so no digit is lost), date
columns as ISO text, blank cells as null, plus loaded_at.

dumps(obj) writes JSON with Decimal values as raw JSON numbers, the way
PostgREST sends numeric columns.
"""
import csv
import decimal
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES_DIR = os.path.join(ROOT, 'rules')
NUMERIC_COLUMNS = frozenset((
    'minimum', 'pack_qty', 'pallet_qty', 'packs_per_pallet', 'min_qty', 'max_qty', 'weight_lb',
    'pct_of_truck_per_unit', 'units_per_truck', 'cap_qty', 'amount'))
DATE_COLUMNS = frozenset(('source_date', 'expires_on', 'note_date', 'archived_on'))
LOADED_AT = '2026-01-01T00:00:00+00:00'
_MARK = re.compile(r'"__DEC__([-0-9.Ee+]+)__"')


def csv_rows(table):
    with open(os.path.join(RULES_DIR, table + '.csv'), newline='') as f:
        return list(csv.DictReader(f))


def to_supabase(row):
    out = {}
    for k, v in row.items():
        if v == '':
            out[k] = None
        elif k in NUMERIC_COLUMNS:
            out[k] = decimal.Decimal(v)
        else:
            out[k] = v
    out['loaded_at'] = LOADED_AT
    return out


def supabase_rules_rows(table):
    return [to_supabase(r) for r in csv_rows(table)]


def dumps(obj):
    def default(o):
        if isinstance(o, decimal.Decimal):
            return f'__DEC__{o}__'
        raise TypeError(type(o).__name__)
    return _MARK.sub(r'\1', json.dumps(obj, default=default))
