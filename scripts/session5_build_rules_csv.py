#!/usr/bin/env python3
"""Session 5 one-time converter: original/RULES.md + original/buyers.json -> rules/*.csv.

Kept in the repository so every value in rules/ can be traced back to its source.
From now on the CSV files in rules/ are the source of truth: edit them by pull request.
Do NOT re-run this over edited CSVs. It refuses to overwrite existing files unless
--force is given.

Stdlib only. Reads nothing outside original/. Makes no network calls.

Usage:
    python3 scripts/session5_build_rules_csv.py [--force]
"""
import csv
import datetime as dt
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIG = os.path.join(ROOT, 'original')
OUT = os.path.join(ROOT, 'rules')
RULES_F = 'original/RULES.md'
BUYERS_F = 'original/buyers.json'
RULES_DATE = '2026-12-05'   # RULES.md title: "live from 12/5/2026"
TODAY = dt.date(2026, 12, 11)

COMMON = ['source_file', 'source_ref', 'said_by', 'source_date', 'status', 'conflict_id', 'notes']

SCHEMAS = {
    'vendor_minimums': ['rule_id', 'vendor', 'limit_type', 'minimum', 'unit', 'what_counts', 'what_doesnt_count', 'applies_to_yards'],
    'pack_sizes': ['rule_id', 'item', 'match_type', 'yard', 'pack_qty', 'pack_unit', 'pallet_qty', 'packs_per_pallet', 'order_by', 'applies_to'],
    'never_out': ['rule_id', 'item', 'scope', 'service_level', 'check_rule'],
    'hub_items': ['rule_id', 'hub_yard', 'item', 'match_type', 'category', 'spoke_yards', 'hub_role', 'buyer'],
    'email_routing': ['rule_id', 'message_type', 'yard', 'category_or_vendor', 'to_people', 'cc_people', 'condition'],
    'item_skips': ['rule_id', 'yard', 'item', 'match_type', 'skip_type', 'reason'],
    'minmax_overrides': ['rule_id', 'yard', 'item', 'min_qty', 'max_qty', 'reason'],
    'supplier_overrides': ['rule_id', 'yard', 'item', 'match_type', 'supplier'],
    'item_weights': ['rule_id', 'item', 'weight_lb', 'per_unit'],
    'jm_truck_factors': ['rule_id', 'item', 'pct_of_truck_per_unit', 'units_per_truck', 'uom', 'plant_status'],
    'storage_caps': ['rule_id', 'yard', 'item_or_length', 'cap_qty', 'cap_unit'],
    'yards': ['rule_id', 'yard', 'short_name', 'yard_code', 'branch_id'],
    'history_merges': ['rule_id', 'yard', 'item', 'history_from_item'],
    'people': ['rule_id', 'person', 'full_name', 'email', 'role'],
    'rule_inventory': ['rule_id', 'summary', 'destination'],
}
PREFIX = {'vendor_minimums': 'VM', 'pack_sizes': 'PK', 'never_out': 'NO', 'hub_items': 'HB', 'email_routing': 'ER',
          'item_skips': 'SK', 'minmax_overrides': 'MM', 'supplier_overrides': 'SU', 'item_weights': 'WT',
          'jm_truck_factors': 'JM', 'storage_caps': 'ST', 'yards': 'YD', 'history_merges': 'HM', 'people': 'PP',
          'rule_inventory': 'RI'}

TABLES = {t: [] for t in SCHEMAS}
B = json.load(open(os.path.join(ORIG, 'buyers.json')))
RULES_TXT = open(os.path.join(ORIG, 'RULES.md')).read()

ALL4 = 'Eagle;Glenwood Springs;Montrose;Durango'
YARDS = ['Glenwood Springs', 'Eagle', 'Montrose', 'Durango', 'Grand Junction']

# ---------------------------------------------------------------- attribution
NAMES = sorted(set(list(B['people'].keys()) + ['Kaleo', 'Hugh', 'Dave', 'Jack', 'Jeff', 'Tom', 'Mike', 'Bob',
               'Susan', 'Aubree', 'Marty', 'Matthew', 'Jody', 'Sonja', 'Graham', 'Neil']), key=len, reverse=True)
ATTR_RX = re.compile(r'\b(' + '|'.join(NAMES) + r')\b[^;()\n]{0,60}?\b(1[0-2]|[1-9])/([12]\d|3[01]|[1-9])(?:/(\d{4}))?\b')


def attribution(text):
    """Return (said_by, YYYY-MM-DD) from 'Name ... M/D' pairs in text, or (None, None)."""
    names, dates = [], []
    for m in ATTR_RX.finditer(text or ''):
        n, mo, d, y = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4) or 2026)
        try:
            dd = dt.date(y, mo, d)
        except ValueError:
            continue
        if dd > TODAY:
            continue
        if n not in names:
            names.append(n)
        dates.append(dd)
    if not names:
        return None, None
    return '+'.join(names), max(dates).isoformat()


def _buyers_file_date():
    best = None
    for m in ATTR_RX.finditer(json.dumps(B, ensure_ascii=False)):
        try:
            dd = dt.date(int(m.group(4) or 2026), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        if dd <= TODAY and (best is None or dd > best):
            best = dd
    return best.isoformat()


BUYERS_DATE = _buyers_file_date()
NOTE_RULES_DATE = 'no date in source line; RULES.md live date 2026-12-05 used'
NOTE_BUYERS_DATE = f'no dated attribution in entry; buyers.json has no file date, latest date found in it ({BUYERS_DATE}) used'


def add(table, **kw):
    """Append a row. Fills rule_id, defaults, and date/said_by fallbacks."""
    cols = SCHEMAS[table] + COMMON
    r = {c: '' for c in cols}
    for k, v in kw.items():
        if k not in r:
            raise KeyError(f'{table}: unknown column {k}')
        r[k] = '' if v is None else str(v)
    r['rule_id'] = f"{PREFIX[table]}{len(TABLES[table]) + 1:04d}"
    if not r['status']:
        r['status'] = 'open_question' if r['conflict_id'] else 'active'
    notes = [r['notes']] if r['notes'] else []
    if not r['said_by']:
        r['said_by'] = 'unknown'
    if not r['source_date']:
        r['source_date'] = RULES_DATE if r['source_file'] == RULES_F else BUYERS_DATE
        notes.append(NOTE_RULES_DATE if r['source_file'] == RULES_F else NOTE_BUYERS_DATE)
    r['notes'] = ' | '.join(notes)
    TABLES[table].append(r)
    return r


def addb(table, ref, text, **kw):
    """Row from buyers.json with said_by/date taken from the entry text when present."""
    s, d = attribution(text)
    kw.setdefault('said_by', s)
    kw.setdefault('source_date', d)
    return add(table, source_file=BUYERS_F, source_ref=ref, **kw)


def addr(table, ref, said_by, date, **kw):
    return add(table, source_file=RULES_F, source_ref=ref, said_by=said_by, source_date=date, **kw)


# ======================================================== 1. vendor minimums
V = 'vendor_minimums'
VMT = 'vendor_minimums_table.rows'
addr(V, '§14 USG order parameters bullet; §14 USG through Western Interior bullet', 'Dave Holland+Max', '2026-12-07',
     vendor='USG ACT tile (Western Interior, Tom)', limit_type='full_truck_min', minimum=80, unit='cartons per truck',
     what_counts='USG ACT tile cartons on Tom\'s tile truck into GJ', what_doesnt_count='GLIP vinyl rock; 3260 and 3270 (Sheetrock VI vinyl rock, §14 USG vinyl rock bullet)',
     applies_to_yards='Grand Junction',
     notes='Separate truck from USG grid; never one order or one heading. 2-4 weeks notice. Under minimum: build up with fast movers (under max and 16 weeks cover), will-call WIS Denver (+5%), or hold; never shown as a ready PO. Balance with 2310 (§16.10). buyers.json usg_trucks.tile agrees (min_ctn 80, exclude_rx GLIP); that regex does not name 3260/3270.')
addr(V, '§14 USG order parameters bullet; §14 USG through Western Interior bullet', 'Dave Holland', '2026-10-27',
     vendor='USG grid (Western Interior, Tom)', limit_type='full_truck_min', minimum=10000, unit='lb per truck (direct ship)',
     what_counts='USG grid lines weighed by item_weights (GRID Product Data & Weights.xlsx)', what_doesnt_count='USG ACT tile (separate truck)',
     applies_to_yards='Grand Junction',
     notes='Max reaches it with full pallets of DGLW424 and DGLW26 plus full cartons. 2-4 weeks notice (buyers.json usg_trucks.notice_weeks). Same under-minimum options as tile. buyers.json usg_trucks.grid.min_lb 10000 agrees.')
addr(V, '§14 USG order parameters bullet', 'Dave Holland', '2026-10-27',
     vendor='Western Interior will-call (WIS Denver)', limit_type='none', minimum='', unit='no minimum; +5% upcharge',
     what_counts='zero-stock lines that cannot wait', what_doesnt_count='', applies_to_yards='',
     notes='Dave says the upcharge option may end July 2027.')
addr(V, '§14 CertainTeed (Dave 10/27) bullet', 'Dave', '2026-10-27',
     vendor='CertainTeed grid', limit_type='min_delivered', minimum=5000, unit='lb delivered',
     what_counts='CertainTeed grid codes ^(EZCS|DWS|WA14|QSLC) (buyers.json truck_codes)', what_doesnt_count='', applies_to_yards='Montrose',
     notes='Grid ships direct. EZCS only in full pallets (pallet size: see Q2). Stocked yard: see hub_items and Q6.')
addr(V, '§14 CertainTeed (Dave 10/27) bullet', 'Dave', '2026-10-27',
     vendor='CertainTeed ACT tile', limit_type='min_order', minimum=80, unit='cartons',
     what_counts='CertainTeed ceiling tile codes ^(BET|1140CRF|CTCDS) (buyers.json truck_codes)', what_doesnt_count='', applies_to_yards='Montrose',
     conflict_id='Q1', notes='"ACT tile minimum is 80 cartons for now (a special deal Dave worked out)". Same bullet then says 4 pallets replaces it.')
addr(V, '§14 CertainTeed (Dave 10/27) bullet', 'Hugh+Max', '2026-12-07',
     vendor='CertainTeed ACT tile', limit_type='min_order', minimum=4, unit='pallets',
     what_counts='CertainTeed ceiling tile codes ^(BET|1140CRF|CTCDS) (buyers.json truck_codes)', what_doesnt_count='', applies_to_yards='Montrose',
     conflict_id='Q1', notes='"Tile minimum is 4 pallets (Hugh 12/7; Max noted it in his 12/7 reply to Hugh), replacing Dave\'s 80 cartons." buyers.json vendor_minimums_table also says 4 pallets. Cartons per pallet not on file (Q2).')
addb(V, 'vendor_truck_lb.WESTERN PACIFIC', B['vendor_truck_lb']['WESTERN PACIFIC']['src'],
     vendor='Western Pacific (Westpac)', limit_type='full_truck_min', minimum=46000, unit='lb per truck, any mix of their items',
     what_counts='any Westpac items (weights: item_weights)', what_doesnt_count='', applies_to_yards='all yards',
     notes='RULES.md §14 Westpac bullet: full truckloads only; build the next truck from the lines. Fill with HLW. Bagged mud in full pallets (pack_sizes).')
addb(V, f'{VMT}[Tremco (Dryvit)]', 'Max 11/23',
     vendor='Tremco (Dryvit)', limit_type='pack_min', minimum=27, unit='pails per item (one full pallet)',
     what_counts='each Dryvit item on its own', what_doesnt_count='', applies_to_yards='Grand Junction',
     notes='RULES.md §14 Tremco/Dryvit bullet agrees (full pallets of 27 pails per item, GJ only). Pallet minimum applies only at GJ; spokes keep small mins.')
addb(V, 'vendor_notes[TREMCO, Colorists]', 'Hugh 11/2',
     vendor='Tremco (Dryvit)', limit_type='truck_max', minimum=45000, unit='lb per truck (about)',
     what_counts='', what_doesnt_count='', applies_to_yards='Grand Junction', notes='RULES.md §14 Tremco/Dryvit bullet agrees ("Truck max about 45,000 lb").')
addb(V, 'vendor_notes[QUIKRETE, Colorists]', 'Hugh 11/2',
     vendor='Quikrete', limit_type='pack_min', minimum=42, unit='bags (full pallets only)',
     what_counts='', what_doesnt_count='', applies_to_yards='Grand Junction', notes='RULES.md §14 Quikrete bullet agrees. GJ places stucco POs (§7.4).')
addb(V, 'vendor_notes[QUIKRETE, Colorists]', 'Hugh 11/2',
     vendor='Quikrete', limit_type='truck_max', minimum=45000, unit='lb per truck (about)',
     what_counts='', what_doesnt_count='', applies_to_yards='Grand Junction', notes='RULES.md §14 Quikrete bullet agrees.')
add(V, source_file=BUYERS_F, source_ref='vendor_minimums.SPECIFIED TECHNOLOGIES', said_by='unknown', source_date='',
    vendor='Specified Technologies (STI)', limit_type='min_order', minimum=5000, unit='$ per order',
    what_counts='', what_doesnt_count='', applies_to_yards='Glenwood Springs;Eagle', conflict_id='Q3',
    notes='buyers.json key "vendor_minimums" holds STI 5000 with no unit or note; gen.py treats it as an order minimum.')
addb(V, 'vendor_notes[SPECIFIED TECHNOLOGIES]', 'Max 11/5',
     vendor='Specified Technologies (STI)', limit_type='freight_threshold', minimum=5000, unit='$ for prepaid freight',
     what_counts='', what_doesnt_count='', applies_to_yards='Glenwood Springs;Eagle', conflict_id='Q3',
     notes='RULES.md §14 STI bullet: "Freight prepaid at $5,000; under that we pay freight (roll it into cost; ask STI for the estimate)". vendor_notes: Susan, STI customer service 12/8/2025; LTL estimate $230.53 on a ~$750 order (PO 7004).')
addr(V, '§7.6; §14 GMC bullet', 'Max', '2026-11-12',
     vendor='GMC black paper (2PP, 1PP)', limit_type='full_truck_min', minimum=28, unit='pallets (full truck, about 144 rolls per pallet) into GJ',
     what_counts='2PP and 1PP', what_doesnt_count='', applies_to_yards='Grand Junction',
     notes='Date and speaker from buyers.json vendor_notes[G.M.C.] (Max 11/12). GJ transfers out to the other yards. 12/5 log: one GMC truck = 4032 rolls (28 x 144).')
addr(V, '§11.1', 'Max', '2026-12-05',
     vendor='American Gypsum 58F12', limit_type='full_truck', minimum=468, unit='sheets per truck (18 bunks)',
     what_counts='58F12', what_doesnt_count='', applies_to_yards='all yards',
     notes='494 (19 bunks) only when AG confirms a high-capacity trailer. Cover math 468 per unconfirmed truck, storage math 494. Speaker/date from buyers.json buy_rule.58F12 (Max 11/30, 12/5).')
addb(V, 'container_capacity', B['container_capacity']['note'],
     vendor='Prime Source screw container', limit_type='full_container', minimum=30, unit='pallets (1,440 boxes), always full',
     what_counts='container items (hub_items)', what_doesnt_count='', applies_to_yards='Grand Junction',
     notes='Re-mix within it, never add. Lead time 90 days manufacturing + 60 transit (RULES.md §17 12/7 Hugh). Cadence: see Q11.')
addr(V, '§9.2', 'Max', '2026-12-05',
     vendor='Crane Composites FRP', limit_type='pack_min', minimum=50, unit='panels (one lift)',
     what_counts='FRP sheets (pack_sizes FRP rows)', what_doesnt_count='trim, molding, cap, corner, divider, rivet, adhesive (buyers.json pack_rx exclude_rx)', applies_to_yards='all yards',
     notes='"CCW (Crane FRP) lifts of 50." Glenwood CCW-48/CCW-410S capped at one lift per order (buy_rule, Max 12/5).')
addr(V, '§14 Johns Manville trucks bullet', 'Max', '2026-12-07',
     vendor='Johns Manville insulation', limit_type='full_truck_min', minimum=100, unit='% of a truck (jm_truck_factors)',
     what_counts='JM lines, qty x TL factor', what_doesnt_count='spray foam (no JM rebate, never counts toward the JM tier; §14 Johns Manville bullet)', applies_to_yards='Grand Junction;Durango',
     notes='Under 100%: build up with other JM lines at or near min across the yards it serves, or hold. Drop-ship to a yard allowed (Kaleo\'s half trucks into Durango). Kaleo builds and reviews JM trucks.')
addr(V, '§14 Johns Manville trucks bullet', 'Max', '2026-12-07',
     vendor='Johns Manville made-to-order batts and rolls (status M)', limit_type='full_truck_min', minimum=100, unit='% of a truck',
     what_counts='', what_doesnt_count='', applies_to_yards='', notes='"Made-to-order lines (status M): batts and rolls need a full truck".')
addr(V, '§14 Johns Manville trucks bullet', 'Max', '2026-12-07',
     vendor='Johns Manville made-to-order mineral wool and polyiso (status M)', limit_type='full_truck_min', minimum=50, unit='% of a truck',
     what_counts='', what_doesnt_count='', applies_to_yards='', notes='"mineral wool and polyiso half a truck".')
addb(V, f'{VMT}[ClarkDietrich (steel, trim)]', 'Max 12/7',
     vendor='ClarkDietrich (steel, casing bead, stucco trim)', limit_type='none', minimum='', unit='no set minimum',
     what_counts='', what_doesnt_count='', applies_to_yards='all yards',
     notes='Plan around lead time (not on file). Rule of thumb (Max 12/7): about 40,000 lb moves a full truck, about 10,000 lb gets a stop, one truck can make several stops.')
addb(V, f'{VMT}[Cemco (CBL, lath)]', 'Max 12/7',
     vendor='Cemco (CBL codes and lath)', limit_type='none', minimum='', unit='no set minimum',
     what_counts='', what_doesnt_count='', applies_to_yards='all yards', notes='Same as ClarkDietrich: plan around lead time (not on file); 40,000 lb full truck / 10,000 lb a stop rule of thumb.')
addr(V, '§14 Atlas bullet; §17 12/8 Chris entries', 'Chris', '2026-12-08',
     vendor='Atlas (EPS foam board)', limit_type='lowest_ordered', minimum=10, unit='bundles',
     what_counts='', what_doesnt_count='', applies_to_yards='Grand Junction',
     notes='"GJ orders as low as 10 bundles" (lowest Chris has placed; Atlas has stated no formal minimum, per buyers.json vendor_minimums_table). Freight $125 on every order, no free-freight amount. Lead time 1-2 weeks to GJ.')
addr(V, '§14 Wind-Lock (Misty 12/8) bullet', 'Misty', '2026-12-08',
     vendor='Wind-Lock', limit_type='none', minimum=0, unit='no minimum (one item is fine)',
     what_counts='', what_doesnt_count='', applies_to_yards='all yards', notes='No freight charged; about 5 business days lead time; in-stock items usually ship the same day.')
add(V, source_file=BUYERS_F, source_ref=f'{VMT}[ToolPro]', said_by='unknown', source_date='2026-12-08',
    vendor='ToolPro', limit_type='unknown', minimum='', unit='not on file', what_counts='', what_doesnt_count='', applies_to_yards='all yards',
    conflict_id='Q4', notes='Gap. "Asked the buyers 12/8 (due Wednesday)"; RULES.md §17 12/8: still open, Lupita. Each yard orders its own LD and PC10 from ToolPro.')
addb(V, f'{VMT}[Prime Source (weekly domestic)]', 'Hugh 11/2', source_date='2026-12-08',
     vendor='Prime Source (weekly domestic order)', limit_type='unknown', minimum='', unit='not on file', what_counts='', what_doesnt_count='', applies_to_yards='all yards',
     conflict_id='Q5', notes='Gap. "Asked the buyers 12/8 (due Wednesday)"; RULES.md §17 12/8: still open, Juliana. Date = the 12/8 ask.')
for yard, day, who in [('Glenwood Springs', 'Monday by 3pm (route truck with Marty)', 'Lupita'), ('Eagle', 'Monday', 'Juliana'),
                       ('Montrose', 'Friday', 'Alex'), ('Durango', 'Friday', 'Pablo'), ('Grand Junction', 'Monday', 'Chris')]:
    addr(V, '§14 Prime Source bullet', who, '2026-11-04' if yard == 'Grand Junction' else '2026-11-03',
         vendor='Prime Source (weekly domestic order)', limit_type='order_day', minimum='', unit=day, what_counts='', what_doesnt_count='',
         applies_to_yards=yard, notes='Order day, not a minimum. Coordinate with the counter\'s weekly order. Speaker/date from buyers.json vendor_notes (Prime Source tabs). NS1 orders as GRL13 (Eagle).')

# ============================================================== 2. pack sizes
P = 'pack_sizes'
TAPE = {'112B', 'RDT', '2B', '112M', 'RVT', '112SL', 'DT4855RED', '2M', '2SL', '112G', '112DS', 'PG291', '1B', '2DS', '1SL', '1DS', '1M', '1G'}
GRID_BOX = {'DGLW424', 'DGLW26', 'DX422-205', 'DGLW624', 'DX24-205', 'DXL216', 'DX216-205', 'DWS4-13-20', 'DWS12-13-20', 'WA14-14', 'EZCS4-12-12',
            'EZCS12-12-15', 'EZCS2-12-12', 'DX24', 'DX216', 'DX422', 'DXT24', 'DXT222', 'DXT424', 'DXL24', 'DXL26', 'DXL424'}


def box_attr(c):
    """Speaker/date for buyers.json box entries, from the matching clause of _box_note."""
    if c in ('M7', 'M9'):
        return 'Max', '2026-11-02'
    if c in ('W1206C', 'W1212C'):
        return 'Max', '2026-11-17'
    if c == 'W3':
        return 'Edwin', '2026-12-08'
    if c == 'PG29112':
        return 'Max', '2026-12-01'
    if c == '2G' or c in TAPE:
        return 'Lupita', '2026-12-01'
    if c in GRID_BOX:
        return 'Hugh', '2026-11-01'
    return None, None


def po_pack_attr(c):
    """Speaker/date for buyers.json po_pack entries, from _po_pack_note and related notes."""
    if c in ('DVTSB1', 'DVTSB112'):
        return 'Max', '2026-12-05'
    if c.startswith('DVT') and c != 'DVTDM9':
        return 'Max', '2026-11-03'
    if c == 'P112':
        return 'Lupita', '2026-11-02'
    if c == 'CDSC':
        return 'Max', '2026-11-12'
    if c in ('W1206C', 'W1212C'):
        return 'Hugh', '2026-11-28'
    if c in ('HLW', 'HTOPGL', 'HAP', 'HTB', 'HSS5L', 'HSS20L', 'HSS40L', 'HSS90L', 'HSS20', 'HSS40', 'HTOPG', 'HTOPB'):
        return 'Edwin+Max', '2026-11-05'
    if c in ('3260', '3270'):
        return 'Max+Tom', '2026-12-07'
    if c in ('250T', '500T', 'MT2', 'MT2W'):
        return 'Max', '2026-12-01'
    if c == 'K259':
        return 'Kaleo', '2026-12-02'
    if c in ('QSS', 'QSM-S', 'QSM-COREFILL'):
        return 'Hugh', '2026-11-02'
    if c == 'CS1005':
        return 'Max', '2026-11-05'
    return None, None


for c, (q, u) in B['box'].items():
    extra = 'Transfers and POs in whole bundles (Max 11/17).' if c in ('W1206C', 'W1212C') else ''
    if c == 'W3':
        extra = 'Glenwood sells W3 only in full boxes: transfers and stock in whole boxes of 1,000, never loose (Edwin 12/8; RULES.md §17 12/8).'
    s, d = box_attr(c)
    add(P, source_file=BUYERS_F, source_ref=f'box.{c}', said_by=s, source_date=d,
        item=c, match_type='code', yard='', pack_qty=q, pack_unit=u, order_by=u, applies_to='po_and_transfer' if c in ('W1206C', 'W1212C') else 'transfer',
        notes=('Carton/box count for whole-box transfers (buyers.json _box_note). ' + extra).strip())
for c, (q, u) in B['po_pack'].items():
    s, d = po_pack_attr(c)
    add(P, source_file=BUYERS_F, source_ref=f'po_pack.{c}', said_by=s, source_date=d,
         item=c, match_type='code', yard='', pack_qty=q, pack_unit=u, pallet_qty=q if u == 'pallet' else '', order_by=u, applies_to='po',
         notes='PO pack (buyers.json po_pack).' + (' RULES.md §14 Westpac bullet agrees.' if c in ('HLW', 'HTOPGL', 'HAP', 'HTB', 'HSS5L', 'HSS20L', 'HSS40L', 'HSS90L') else '')
         + (' RULES.md §14 USG vinyl rock bullet agrees (pallets of 46).' if c in ('3260', '3270') else ''))
for c, (pcs, ctns) in B['po_pallet_nearest'].items():
    addb(P, f'po_pallet_nearest.{c}', B['_po_pallet_nearest_note'],
         item=c, match_type='code', yard='', pallet_qty=pcs, packs_per_pallet=ctns, pack_unit='ctn', order_by='nearest_full_pallet_min_1', applies_to='po',
         notes='USG grid via Western Interior: round the PO to the nearest full pallet, at least 1. Other grid by the carton. RULES.md §14 Western Interior bullet agrees.')
for g in B['pallet_groups']:
    addb(P, 'pallet_groups[0]', g['src'], item=g['codes'], match_type='code_regex', yard='', pallet_qty=g['per'], pack_unit='pallet', order_by='pallet', applies_to='po',
         notes=g['name'])
for i, px in enumerate(B['pack_rx']):
    addb(P, f'pack_rx[{i}]', px['src'], said_by='Edwin' if i == 0 else None, item=px['desc_rx'], match_type='desc_regex', yard='', pack_qty=px['pack'], pack_unit=px['unit'], order_by=px['unit'], applies_to='po',
         notes=f"Exclude descriptions matching: {px['exclude_rx']}. {px['src']}")
for key, br in B['buy_rule'].items():
    yard, item = (key.split('|') + [''])[:2] if '|' in key else ('', key)
    addb(P, f'buy_rule.{key}', br['note'], item=item, match_type='code', yard=yard, pack_qty=br['qty'],
         pack_unit='sheets' if br['type'] == 'truck' else 'panels', order_by='whole_truck_nearest_min_1' if br['type'] == 'truck' else 'cap_per_order',
         applies_to='po', notes=br['note'])
for c in B['container_items']:
    add(P, source_file=BUYERS_F, source_ref='container_pallet; container_items', said_by='Max', source_date='2026-11-17',
         item=c, match_type='code', yard='Grand Junction', pallet_qty=B['container_pallet'], pack_unit='box', order_by='full_pallet_if_yard_sells_a_pallet_in_3_months_else_loose_boxes',
         applies_to='transfer', notes='Transfers out of GJ in full pallets of 48 (rounded up, at least one) when the receiving yard sells a pallet in about 3 months or less; slower yards get loose boxes up to max. RULES.md §7.5 agrees.')
for c in B['steel_10s']:
    addb(P, f'steel_10s.{c}', B['_steel_10s_note'], item=c, match_type='code', yard='', pack_qty=10, pack_unit='pieces', order_by='multiple_of_10', applies_to='po_and_transfer',
         notes='Outside the bunk rule; still gets never-run-out mins and the run-out check.')
addr(P, '§10.3 (16\' and longer bullet)', 'Max', '2026-11-12', item=r'-(16|18|20|24)$', match_type='code_regex', yard='', pack_qty=10, pack_unit='pieces', order_by='multiple_of_10', applies_to='po_and_transfer',
     notes='Steel 16\' and longer. Speaker/date from buyers.json _steel_10s_note (Max 11/12).')
addr(P, '§10.3 (plain multiples of 10 bullet)', 'Max', '2026-12-01', item='structural steel 43 mil and heavier; all SLT; all CT and JR', match_type='category', yard='', pack_qty=10, pack_unit='pieces', order_by='multiple_of_10', applies_to='po_and_transfer',
     notes='Speaker/date from buyers.json _steel_note (Max 12/1).')
addr(P, '§10.3 (ClarkDietrich bunks bullet)', 'Max', '2026-12-01', item='20ga studs and track (18, 30, 33 mil); 150A150-30-10; 078F125-30-12', match_type='category', yard='', pack_unit='ClarkDietrich bunk', order_by='full_or_half_bunk_round_up_to_10', applies_to='po',
     notes='Bunk sizes come from ClarkDietrich counts (§10.4); they are not stored in original/ (gen.py builds CLARK_LIFT from planner data). A half bunk that is not a multiple of 10 rounds up to the next 10 (225 -> 230, 96 -> 100).')
addr(P, '§10.3 (unknown bunk size bullet)', 'unknown', '', item='steel with unknown bunk size', match_type='category', yard='', pack_qty=10, pack_unit='pieces', order_by='multiple_of_10', applies_to='po',
     notes='Show "bunk size unknown" until Max gives the count.')
addr(P, '§10.2', 'Max', '2026-12-01', item='all steel', match_type='category', yard='', pack_qty=10, pack_unit='pieces', order_by='multiple_of_10', applies_to='po_and_transfer',
     notes='PO lines, transfers, overage pulls, mins and maxes. No 5s. Overage transfers round DOWN to 10s; maxes round UP. Speaker/date from buyers.json _steel_10s_note (Max 12/1).')
addr(P, '§17 12/8 (Max + Chris, USG Clinch-On will-call)', 'Max+Chris', '2026-12-08', item='DANISH10', match_type='code', yard='', pack_qty=25, pack_unit='ctn', order_by='ctn', applies_to='po',
     notes='"DANISH10 carton = 25 pcs (PO 8439)".')
addr(P, '§17 12/7 (Max, on the 12/7 hub sheet: JM)', 'Kaleo', '2026-11-11', item='B7700', match_type='code', yard='', pallet_qty=39, pack_unit='bag', order_by='jm_truck', applies_to='po',
     notes='"One JM blow truck = 1,014 bags (26 pallets of 39, Kaleo 11/11)". buyers.json jm_tl.B7700 agrees (1014 per truck).')
for c in ('2PP', '1PP'):
    addr(P, '§7.6', 'Max', '2026-11-12', item=c, match_type='code', yard='Grand Junction', pallet_qty=144, pack_unit='roll', packs_per_pallet='', order_by='full_truck_28_pallets', applies_to='po',
         notes='About 28 pallets of 144 rolls per GMC truck (4032 rolls, §17 12/5). Speaker/date from buyers.json vendor_notes[G.M.C.].')
addb(P, '_history_from_note (DensShield)', 'Max 11/23', item='58DS8', match_type='code', yard='', pack_qty=40, pack_unit='sheets', order_by='bunk', applies_to='po',
     notes='"DensShield 58DS8 is 40 to a bunk (Glenwood G-P PO history: every order a multiple of 40)".')
addb(P, '_history_from_note (DensShield)', 'Max 11/23', item='12DS8', match_type='code', yard='', pack_qty=50, pack_unit='sheets', order_by='bunk', applies_to='po',
     notes='"GJ 12EXPTB8 history counts toward 12DS8 (50 to a bunk)".')
addb(P, 'minmax.Grand Junction.SWIRE20', B['minmax']['Grand Junction']['SWIRE20'][2], item='SWIRE20', match_type='code', yard='Grand Junction', pack_qty=832, pack_unit='roll', order_by='truck', applies_to='reference',
     notes='"one Preferred Wire truck of 832 rolls (every receipt since 2/2025 was 832, except one 384)". Used for the GJ max; not stated as an order rule.')
addr(P, '§14 CertainTeed (Dave 10/27) bullet; §15 Montrose bullet', 'Dave', '2026-10-27', item='^(EZCS|DWS|WA14|QSLC)', match_type='code_regex', yard='', pack_unit='pallet', order_by='full_pallet', applies_to='po',
     conflict_id='Q2', notes='"EZCS only in full pallets"; §15: Montrose "CT grid by full pallet only". Pallet quantities are not on file.')
add(P, source_file=BUYERS_F, source_ref='vendor_minimums_table.rows[CertainTeed ACT tile]', said_by='Hugh', source_date='2026-12-07', item='^(BET|1140CRF|CTCDS)', match_type='code_regex', yard='', pack_unit='pallet', order_by='full_pallet', applies_to='po',
    conflict_id='Q2', notes='CT ACT tile minimum stated in pallets (Q1) but cartons per pallet are not on file.')
for c, (q, u) in B['pack_ref'].items():
    add(P, source_file=BUYERS_F, source_ref=f'pack_ref.{c}', said_by='Hugh', source_date='2026-11-28', item=c, match_type='code', yard='', pack_qty=q, pack_unit=u, order_by=u, applies_to='reference',
        conflict_id='Q20', notes='Hugh 11/28 pack worksheet; buyers.json _po_pack_note: reference only, NOT used by the minimum-order rule until Max decides.')

# ================================================================ 3. never out
N = 'never_out'
for c in B['never_out']['codes']:
    add(N, source_file=BUYERS_F, source_ref='never_out.codes', said_by='Max', source_date='2026-12-07', item=c, scope='network (all five yards)',
        service_level='99.9%', check_rule=B['never_out']['check'],
        notes='RULES.md §17 12/7 night lists the same 7 items ("never ever run out"). Service level 99.9% from RULES.md §17 12/8 plan decision (5). Checked weekly; min/max changes only in the monthly file (§17 12/8 decision 6).'
        + (' RULES.md §17 12/7 evening: "2310 can never run out again" (never-stock-out, like Class A). GJ 2310 min/max is open: Q13.' if c == '2310' else ''))

# ================================================================ 4. hub items
H = 'hub_items'
addr(H, '§7.1; §17 12/8 decision (2)', 'Max', '2026-12-08', hub_yard='Grand Junction', item='USG ACT (ceiling tile)', match_type='category', category='ACT', spoke_yards=ALL4, hub_role='hub_buys_for_network', buyer='Hugh',
     notes='Max 11/24 wording (buyers.json _hub_facts): "GJ is the hub for ACT, Grid, Insulation, stucco and the screws containers". 12/8: hub groups locked as written. Hub POs for ceiling tile include the yards\' shortfalls (§7.9). CertainTeed ACT is NOT GJ (see Montrose rows).')
addr(H, '§7.1; §17 12/8 decision (2)', 'Max', '2026-12-08', hub_yard='Grand Junction', item='USG grid', match_type='category', category='grid', spoke_yards=ALL4, hub_role='hub_buys_for_network', buyer='Hugh',
     notes='CertainTeed grid is NOT GJ (see Montrose rows).')
addr(H, '§7.1; §6.6; §17 12/8 decision (2)', 'Max', '2026-12-08', hub_yard='Grand Junction', item='insulation (JM, Rockwool, spray foam, foam board, blow-in)', match_type='category', category='insulation', spoke_yards='Eagle;Glenwood Springs;Montrose', hub_role='hub_buys_for_network', buyer='Kaleo',
     notes='Claude builds GJ hub insulation orders, Kaleo reviews (§6.5). Durango gets insulation on Kaleo\'s JM half trucks instead (separate row). Glenwood JM via GJ (buyers.json glenwood_jm_via_gj = true).')
addr(H, '§7.4; §7.1', 'Max', '2026-12-05', hub_yard='Grand Junction', item='stucco and Dryvit', match_type='category', category='stucco', spoke_yards=ALL4, hub_role='hub_buys_for_network', buyer='Chris',
     notes='Only GJ buys, in full pallets. Spokes keep small mins (about 9 days at 98%; max = min + 1 week; the colorist\'s higher number wins) and transfer from GJ. Exceptions: Plaster Weld/Weld Crete (Glenwood) and single-market items (pass-through rows). Buyer per buyers.json yards (GJ cats) and _dryvit_hub_rule (GJ reorder points: Josh + Chris).')
for c in B['container_items']:
    addb(H, 'container_items', B['_container_note'], hub_yard='Grand Junction', item=c, match_type='code', category='Prime Source screw container', spoke_yards=ALL4, hub_role='hub_buys_for_network', buyer='Hugh',
         notes='RULES.md §7.5 lists the same 8. GJ min/max covers all yards; keep BisTrack\'s numbers; the planner never suggests GJ min/max for these. Never borrowed from a non-hub yard. Hugh handles containers (§6.10).')
for c in ('2PP', '1PP'):
    addr(H, '§7.6; §17 12/5 (Max): 2PP same as SWIRE20', 'Max', '2026-12-05', hub_yard='Grand Junction', item=c, match_type='code', category='GMC black paper', spoke_yards=ALL4, hub_role='hub_buys_for_network', buyer='Chris',
         notes='Full GMC trucks into GJ, then transfers out. Chris orders 2PP for GJ (§17 12/5). Montrose gives Chris a heads-up on 1PP so it rides the GMC truck (§17 12/5).')
addr(H, '§17 12/5 (Max): SWIRE20; §17 12/8 decision (2)', 'Max', '2026-12-05', hub_yard='Grand Junction', item='SWIRE20', match_type='code', category='stucco wire', spoke_yards=ALL4, hub_role='hub_buys_for_network', buyer='Chris',
     notes='"SWIRE20 at GJ goes off company-wide use with GJ as the hub". Chris orders SWIRE20 for GJ.')
for c in B['brand_yards']['Balco']['codes']:
    addb(H, 'brand_yards.Balco.codes', B['_sti_rule'], hub_yard='Grand Junction', item=c, match_type='code', category='Balco firestop', spoke_yards='Montrose;Durango', hub_role='hub_buys_for_network', buyer='',
         notes='RULES.md §7.3: GJ is the Balco hub. Balco only at GJ, Montrose, Durango.')
for c, v in B['stucco_hub'].items():
    addb(H, f'stucco_hub.{c}', B['_stucco_hub_note'], hub_yard='Glenwood Springs', item=c, match_type='code', category='Plaster Weld / Weld Crete (Larsen)', spoke_yards='Eagle;Montrose;Durango;Grand Junction', hub_role='hub_buys_for_network', buyer=v['buyer'],
         notes='RULES.md §7.2 agrees (Edwin places the POs).')
for c in ['OKON', 'OKON1', 'OKONW2', 'OKONW21', 'OKONSF1', 'OKONSF5']:
    addb(H, f'not_hub.{c}; overrides.Glenwood Springs.{c}', B['not_hub'][c]['why'], hub_yard='Glenwood Springs', item=c, match_type='code', category='OKON', spoke_yards='Montrose' if c == 'OKON1' else '', hub_role='hub_buys_for_network', buyer='Lupita',
         notes='RULES.md §7.2: Glenwood is the OKON hub (Lupita orders with her masking tape). buyers.json files OKON under "not_hub" because gen.py judges each yard on its own min/max; same outcome. Montrose stocks OKON1 (1/2) by transfer from Glenwood.')
for c in B['brand_yards']['STI']['codes']:
    addb(H, 'brand_yards.STI.codes', B['_sti_rule'], hub_yard='Glenwood Springs', item=c, match_type='code', category='STI firestop', spoke_yards='Eagle', hub_role='rides_hub_order', buyer='Lupita',
         notes='RULES.md §7.3: STI at Glenwood and Eagle only; Eagle\'s share rides Glenwood\'s STI order and transfers over. Buyer per buyers.json yards (Glenwood seal = Lupita).')
addr(H, '§14 CertainTeed ACT and grid bullet', 'Dave Holland+Jordan+Max', '2026-12-07', hub_yard='Montrose', item='^(EZCS|DWS|WA14|QSLC)', match_type='code_regex', category='CertainTeed grid', spoke_yards='', hub_role='stocked_at_one_yard', buyer='Jordan',
     notes='Stocked at MONTROSE, owned by Jordan. GJ is 0/0. Never on GJ\'s hub sheet; goes on Montrose\'s sheet. Regex from buyers.json truck_codes.')
addr(H, '§14 CertainTeed ACT and grid bullet', 'Dave Holland+Jordan+Max', '2026-12-07', hub_yard='Montrose', item='^(BET|1140CRF|CTCDS)', match_type='code_regex', category='CertainTeed ACT', spoke_yards='', hub_role='stocked_at_one_yard', buyer='Jordan',
     notes='Same rule as CT grid. On non-stock CT items quote the freight/stop fee and broken-pallet fee (Jordan 12/7).')
addr(H, '§14 CertainTeed ACT and grid bullet', 'Dave Holland+Jordan+Max', '2026-12-07', hub_yard='Montrose', item='CertainTeed ACT and grid', match_type='category', category='CertainTeed', spoke_yards='Eagle;Glenwood Springs;Grand Junction;Durango', hub_role='transfer_source', buyer='Jordan',
     conflict_id='Q6', notes='"other yards get CT by transfer from Montrose" (no Durango exception).')
addb(H, '_ct_grid_note; vendor_minimums_table.rows[CertainTeed grid]', B['_ct_grid_note'], hub_yard='Durango', item='CertainTeed grid (DWS4/DWS6/DWS12-13-20, BET154, 1140CRF1)', match_type='category', category='CertainTeed', spoke_yards='', hub_role='stocked_at_yard', buyer='',
     conflict_id='Q6', notes='"only stocked in Montrose and Durango: 0/0 at Glenwood and GJ (Max 11/23)". vendor_minimums_table (Max 12/7): "Stocked at Montrose (Jordan) and Durango only."')
addr(H, '§7.7', 'Jeff', '2026-11-04', hub_yard='Eagle', item='RDT', match_type='code', category='red duct tape', spoke_yards='Glenwood Springs;Montrose;Durango;Grand Junction', hub_role='transfer_source', buyer='',
     notes='Eagle\'s bulk Bron RDT supplies other yards by transfer. Speaker/date from buyers.json _source_from_note (Jeff 11/4). Eagle is selling down RDT, no reorder (buyers.json notes.Eagle|RDT).')
addr(H, '§7.8', 'unknown', '', hub_yard='Glenwood Springs', item='58SB12', match_type='code', category='National Gypsum', spoke_yards='Grand Junction', hub_role='rides_hub_order', buyer='Cody',
     notes='GJ National Gypsum needs (mainly 58SB12) ride a Glenwood National stock truck and transfer GW to GJ; Cody orders it.')
for c, owners in [('DVTSB1', 'Eagle;Montrose'), ('DVTSB112', 'Montrose'), ('DVTSBA', 'Eagle')]:
    addr(H, '§7.4; §17 12/5 (Max): Billy\'s single-market rule', 'Billy+Max', '2026-12-05', hub_yard='Grand Junction', item=c, match_type='code', category='single-market Dryvit', spoke_yards=owners, hub_role='pass_through', buyer='AnaMae (Eagle); James (Montrose)',
         notes='The yard that sells it orders it on its colorist sheet; it rides GJ\'s Dryvit truck and goes straight on. GJ never stocks it (0/0). buyers.json not_hub and notes.Grand Junction|' + c + ' agree.')
for c in B['yard_ordered_not_hub']['codes']:
    addr(H, '§17 12/7 evening (Max): LD and PC10', 'Max', '2026-12-07', hub_yard='', item=c, match_type='code', category='ToolPro', spoke_yards='', hub_role='not_hub', buyer='each yard',
         notes='Each yard orders its own from ToolPro on its own sheet. Never on the hub sheet or as hub transfers. buyers.json yard_ordered_not_hub agrees. See Q8 (RULES.md §6.6 lists Lag Driver on the hub email).')
addr(H, '§15 Montrose bullet; §17 12/5 dry run', 'Kaleo', '2026-12-02', hub_yard='Montrose', item='SANCTUARY', match_type='code', category='board', spoke_yards='', hub_role='not_hub', buyer='',
     notes='Sanctuary sells from Montrose only (direct trucks); GJ does not stock it. buyers.json not_hub.SANCTUARY (Kaleo 11/25, 12/2).')
addr(H, '§17 12/8 decision (2); §7.1', 'Max', '2026-12-08', hub_yard='', item='steel', match_type='category', category='steel', spoke_yards='', hub_role='not_hub', buyer='each yard',
     notes='"Steel and drywall stay with each yard". GJ is NOT the steel hub.')
addr(H, '§17 12/8 decision (2)', 'Max', '2026-12-08', hub_yard='', item='drywall trucks', match_type='category', category='board', spoke_yards='', hub_role='not_hub', buyer='each yard',
     notes='"Drywall trucks are NOT a hub group."')
addr(H, '§15 Durango bullet; §14 Johns Manville trucks bullet', 'Pablo+Kaleo', '2026-11-17', hub_yard='', item='insulation for Durango', match_type='category', category='insulation', spoke_yards='Durango', hub_role='direct_ship_not_hub', buyer='Kaleo',
     notes='Durango insulation comes on Kaleo\'s JM half trucks, not GJ transfers. buyers.json insul_half_truck_yards = [Durango]; gen.py note (Pablo 11/9, Kaleo 11/17).')
def source_from_attr(c, y):
    """Speaker/date for buyers.json source_from entries, from _source_from_note."""
    if c in ('RDT', 'DT4855RED'):
        return 'Jeff', '2026-11-04'
    if c == '362S125-18-14':
        return 'Misty+Max', '2026-11-05'
    if c == 'OKON1':
        return 'Max', '2026-11-23'
    if y == 'Montrose':
        return 'Max', '2026-12-01'
    return None, None


for c, y in B['source_from'].items():
    s, d = source_from_attr(c, y)
    add(H, source_file=BUYERS_F, source_ref=f'source_from.{c}', said_by=s, source_date=d, hub_yard=y, item=c, match_type='code', category='transfer source', spoke_yards='', hub_role='transfer_source', buyer='',
         notes='Pull from this yard before a PO, only to a yard at or below its min and only up to its max (buyers.json _source_from_note; RULES.md §10.10).')

# ============================================================ 5. email routing
E = 'email_routing'
for y, v in B['yards'].items():
    for cat, who in v['cats'].items():
        note = ''
        if who == 'HUGH-GW':
            who, note = 'Hugh', 'HUGH-GW = Glenwood hub-transfer lines go on Hugh\'s hub sheet (gen.py "Glenwood - Hugh + Kaleo" tab).'
        if cat == 'steel' and who == 'Max':
            note = 'Through January. From Feb 8 Cody (Glenwood) / Chris (GJ) order steel with the planner POs (RULES.md §6.1, Max 12/5; separate rows).'
        if cat == 'xfer':
            note = (note + ' "xfer" = buyer who gets the "Ask GJ / Glenwood to send" lines for hub items (buyers.json _note).').strip()
        add(E, source_file=BUYERS_F, source_ref=f'yards.{y}.cats.{cat}', said_by='unknown', source_date='',
            message_type='yard_order_sheet', yard=y, category_or_vendor=cat, to_people=who, cc_people='', condition='', notes=note)
addr(E, '§6.1', 'Max', '2026-12-05', message_type='yard_order_sheet', yard='Glenwood Springs', category_or_vendor='steel', to_people='Cody', cc_people='', condition='from 2027-02-08',
     notes='"from Feb 8 Cody (Glenwood) and Chris (GJ) order it with the planner POs". Year 2027 inferred from the Feb 8 hand-off (now on hold, §17 12/7 night).')
addr(E, '§6.1', 'Max', '2026-12-05', message_type='yard_order_sheet', yard='Grand Junction', category_or_vendor='steel', to_people='Chris', cc_people='', condition='from 2027-02-08',
     notes='As above.')
for y, vb in B['vendor_buyer'].items():
    for vend, who in vb.items():
        addb(E, f'vendor_buyer.{y}.{vend}', B['_vendor_buyer_note'], message_type='yard_order_sheet', yard=y, category_or_vendor=f'vendor:{vend}', to_people=who, cc_people='', condition='whole vendor goes to one person',
             notes='RULES.md §6.9 agrees: Westpac to the yard\'s joint-treatment buyer so one person builds the truck; Eagle Prime Source to Juliana.')
for c, who in B['overrides']['Glenwood Springs'].items():
    addb(E, f'overrides.Glenwood Springs.{c}', B['_not_hub_note'], message_type='yard_order_sheet', yard='Glenwood Springs', category_or_vendor=f'item:{c}', to_people=who, cc_people='', condition='', notes='Item-level buyer override.')
addr(E, '§6.8', 'Max', '2026-11-10', message_type='yard_order_sheet', yard='Glenwood Springs', category_or_vendor='casing bead, corner aid, stucco trim', to_people='Deddier;Edwin', cc_people='', condition='',
     notes='Never on Max\'s steel sheet or his ClarkDietrich PO. Speaker/date from buyers.json _stucco_trim_owner_note (Max 11/10).')
addr(E, '§6.6', 'Max', '2026-12-07', message_type='hub_insulation_order', yard='Grand Junction', category_or_vendor='insulation POs, JM truck, insulation transfers', to_people='Kaleo;Hugh', cc_people='per §6.13: buyer-owner of each yard whose stock changes', condition='',
     notes='Subject "Hub insulation order". The hub sheet goes out as TWO emails. buyers.json hub (one email To Hugh, Cc Kaleo) is superseded here ("gen.py still builds one email; change it to split").')
addr(E, '§6.6', 'Max', '2026-12-07', message_type='hub_act_grid_transfer_sheet', yard='Grand Junction', category_or_vendor='USG/ACT/grid and hub transfers', to_people='Hugh', cc_people='per §6.13: buyer-owner of each yard whose stock changes', condition='',
     notes='Subject "Hub ACT, grid and transfer sheet". Recipients are clear; the item list is not (Q8, separate rows).')
addr(E, '§6.6', 'Max', '2026-12-07', message_type='hub_act_grid_transfer_sheet', yard='Grand Junction', category_or_vendor='Lag Driver; Plaster Weld; steel hub transfers', to_people='Hugh', cc_people='', condition='',
     conflict_id='Q8', notes='§6.6 lists "Lag Driver, Plaster Weld, NoCoat, stucco and steel hub transfers" on this email. Conflicts: §17 12/7 evening (LD never on the hub sheet), §7.1 and §17 12/8 (GJ is not the steel hub), §7.2 / buyers.json stucco_hub (Plaster Weld is Glenwood\'s, Edwin places POs; gen.py puts it on the colorist tab).')
addr(E, '§17 12/7 evening (Max): LD and PC10', 'Max', '2026-12-07', message_type='hub_act_grid_transfer_sheet', yard='Grand Junction', category_or_vendor='LD; PC10', to_people='', cc_people='', condition='never on the hub sheet',
     conflict_id='Q8', notes='"Never put them on the hub sheet or as hub transfers."')
addr(E, '§6.7', 'Max', '2026-12-05', message_type='stucco_colorist_sheet', yard='all yards', category_or_vendor='stucco, Dryvit, plaster', to_people='colorists', cc_people='', condition='',
     notes='Colorists = colorist@outwestdrywall.com; tabs are "<Yard> - Colorists". buyers.json stucco.to agrees.')
addb(E, 'stucco.cc', B['_stucco_cc_note'], message_type='stucco_colorist_sheet', yard='all yards', category_or_vendor='stucco, Dryvit, plaster', to_people='colorists', cc_people='Hugh;Billy;Josh', condition='',
     conflict_id='Q9', notes='buyers.json stucco cc. Never cc Kaleo on stucco (_stucco_cc_note).')
addr(E, '§6.13 (Stucco/Dryvit bullet)', 'Max', '2026-12-05', message_type='stucco_colorist_sheet', yard='all yards', category_or_vendor='stucco, Dryvit decisions', to_people='Billy;James when there is a question for them', cc_people='Billy;James (when nothing to do); Edwin;Josh;Hugh', condition='',
     conflict_id='Q9', notes='§6.13 "replaces every scattered cc rule". Does not name the weekly colorist sheet; James is not on buyers.json stucco cc.')
addr(E, '§6.13 (To bullet)', 'Max', '2026-12-05', message_type='any', yard='', category_or_vendor='', to_people='only the people who do the work: buyer placing the PO, person keying the transfer, person who must answer', cc_people='', condition='',
     notes='Greet only the To names.')
for y, who in [('Glenwood Springs', 'Cody'), ('Grand Junction', 'Chris'), ('Eagle', 'Aaliyah'), ('Montrose', 'Jordan'), ('Durango', 'Dave')]:
    addr(E, '§6.13 (Cc bullet)', 'Max', '2026-12-05', message_type='any', yard=y, category_or_vendor='', to_people='', cc_people=who,
         condition='yard\'s stock or ordering changes and person not already in To' + ('; from 2027-02-08' if y == 'Durango' else ''),
         conflict_id='Q10' if y == 'Montrose' else '',
         notes=('§6.13 calls Jordan the Montrose buyer-owner; §6.3 (Max 12/7) confirmed Montrose = Misty, backup Jordan.' if y == 'Montrose' else
                'Durango Dave from Feb 8 (§6.13).' if y == 'Durango' else 'buyers.json _transfer_cc_rule (Max 12/1) lists the same buyer-owners.'))
addr(E, '§6.13 (Hugh bullet)', 'Max', '2026-12-05', message_type='any', yard='', category_or_vendor='containers, Hugh\'s loads, SmartViews', to_people='Hugh', cc_people='', condition='email is mainly his', notes='')
addr(E, '§6.13 (Hugh bullet)', 'Max', '2026-12-05', message_type='any', yard='', category_or_vendor='BisTrack line for the next all-yards file', to_people='', cc_people='Hugh', condition='Hugh only has a BisTrack line', notes='Name his line in the body.')
addr(E, '§6.13 (Transfers bullet)', 'Max', '2026-12-05', message_type='transfer_request', yard='', category_or_vendor='', to_people="shipping yard's keyer + buyer holding the item", cc_people="receiving yard's buyer; Jordan when Montrose is involved", condition='',
     notes='Example: Eagle = Juliana + Aaliyah; Montrose = Misty. One request per destination yard (§12.1).')
for y, who in [('Eagle', 'Aaliyah;Juliana'), ('Glenwood Springs', 'Cody'), ('Montrose', 'Misty'), ('Grand Junction', 'Chris')]:
    addr(E, '§6.4', 'Max+Hugh', '2026-12-07', message_type='transfer_request', yard=y, category_or_vendor='usual keyer (shipping yard)', to_people=who, cc_people='', condition='regular stock transfer',
         notes='Anyone at Outwest can key a regular stock transfer; Max does not key them. Montrose: Misty is dispatcher, Jordan is manager. No usual Durango keyer is named.')
addr(E, '§6.4', 'Max+Hugh', '2026-12-07', message_type='transfer_from_po', yard='', category_or_vendor='transfers keyed from a PO', to_people='Billy;Dave;Jordan;Max;Jack;Aaliyah;Cody;Hugh;Kaleo;Sonja', cc_people='', condition='route PO-to-transfer work only to this list',
     notes='Hugh\'s 12/1 list (needs write access to all yards). Misty is not on it until Hugh redoes permissions. Max never keys transfers himself (§6.1).')
addr(E, '§6.13 (Replies bullet)', 'Max', '2026-12-05', message_type='reply', yard='', category_or_vendor='', to_people='everyone already on the thread (reply-all)', cc_people='', condition='then apply §6.13 to anyone added', notes='')
addr(E, '§6.13 (Jack bullet)', 'Max', '2026-12-05', message_type='any', yard='', category_or_vendor='', to_people='', cc_people='Jack only on team-wide asks and milestone chases', condition='never cc Max; nobody with no stake', notes='')
addr(E, '§6.6', 'Max', '2026-12-07', message_type='any', yard='', category_or_vendor='ACT, grid, stucco, anything not insulation', to_people='never Kaleo', cc_people='never Kaleo', condition='', notes='Kaleo: insulation only (JM, Rockwool, spray foam, foam board, blow-in). buyers.json _kaleo_note, _stucco_cc_note agree.')
addr(E, '§6.7a', 'Max', '2026-12-07', message_type='any', yard='', category_or_vendor='ACT, grid, ceiling tile', to_people='never Josh', cc_people='never Josh', condition='', notes='Josh is a colorist.')
addr(E, '§6.5', 'Max', '2026-12-05', message_type='hub_insulation_order', yard='Grand Junction', category_or_vendor='GJ hub insulation orders', to_people='Kaleo (reviews)', cc_people='', condition='Claude builds them', notes='GJ hub orders and transfers are coordinated by Josh, Hugh and Billy; addressing per §6.13.')
addr(E, '§6.10; §6.13 (Hugh bullet)', 'Max', '2026-12-05', message_type='any', yard='', category_or_vendor='Prime Source container screws', to_people='Hugh', cc_people='', condition='', notes='Hugh handles the Prime Source containers.')
addr(E, '§6.12', 'Max', '2026-11-05', message_type='question', yard='', category_or_vendor='item, min/max, vendor or process', to_people='the owner (not just Max)', cc_people='', condition='include the context to decide; tell Max the draft is waiting',
     notes='Speaker/date from buyers.json _questions_rule (Max 11/5).')
addr(E, '§17 12/5 (Max): Chris orders SWIRE20 and 2PP', 'Max', '2026-12-05', message_type='yard_order_sheet', yard='Grand Junction', category_or_vendor='item:SWIRE20;item:2PP', to_people='Chris', cc_people='', condition='', notes='')
addr(E, '§17 12/5 (Max): AnaMae and James', 'Max', '2026-12-05', message_type='stucco_colorist_sheet', yard='Eagle', category_or_vendor='single-market Dryvit (DVTSB1, DVTSBA)', to_people='AnaMae', cc_people='', condition='', notes='"AnaMae (Eagle) and James (Montrose) order their yard\'s single-market Dryvit items."')
addr(E, '§17 12/5 (Max): AnaMae and James', 'Max', '2026-12-05', message_type='stucco_colorist_sheet', yard='Montrose', category_or_vendor='single-market Dryvit (DVTSB1, DVTSB112)', to_people='James', cc_people='', condition='', notes='Montrose gives Chris a heads-up on 1PP; Misty keys the transfer.')

# ================================================================ 6. skips
S = 'item_skips'
skip_keys = set()
for y, items in B['skip'].items():
    for c, why in items.items():
        skip_keys.add((y, c))
        addb(S, f'skip.{y}.{c}', why, yard=y, item=c, match_type='code',
             skip_type='hold' if why.lower().startswith('hold') else 'skip', reason=why)
for c, why in B['skip_all'].items():
    skip_keys.add(('ALL', c))
    addb(S, f'skip_all.{c}', why, yard='ALL', item=c, match_type='code', skip_type='leave_alone' if c == 'LLP' else 'skip', reason=why,
         notes='RULES.md §9.7 agrees (LLP: leave alone at every yard).' if c == 'LLP' else ('RULES.md §9.8 agrees (fee / non-inventory code).' if c in ('HANDLE', 'FUEL', 'PALLET-QUIKRETE') else ''))
for sup, why in B['skip_suppliers'].items():
    addb(S, f'skip_suppliers.{sup}', why, yard='ALL', item=sup, match_type='supplier', skip_type='skip', reason=why,
         notes='RULES.md §14 agrees (Texstone paused).' if 'TEXST' in sup else 'RULES.md §14 Spray foam bullet agrees (SWD closed).')
for y, v in B['skip_desc_rx'].items():
    addb(S, f'skip_desc_rx.{y}', v['why'], yard=y, item=v['rx'], match_type='desc_regex', skip_type='skip', reason=v['why'],
         notes=('Keep codes: ' + ', '.join(v['keep_codes'])) if v.get('keep_codes') else '')
for brand, v in B['brand_yards'].items():
    for y in YARDS:
        if y in v['yards']:
            continue
        for c in v['codes']:
            addb(S, f'brand_yards.{brand}.codes', v['why'], yard=y, item=c, match_type='code', skip_type='not_stocked', reason=f'{brand} firestop is not stocked at {y}: {v["why"]}')
        addb(S, f'brand_yards.{brand}.suppliers; brand_yards.{brand}.desc_rx', v['why'], yard=y, item=v['suppliers'][0], match_type='supplier', skip_type='not_stocked', reason=f'{brand} firestop is not stocked at {y}',
             notes=f'Also matches descriptions: {v["desc_rx"]}. RULES.md §7.3 agrees.')
addb(S, 'exclude.groups', B['_exclude_note'], yard='ALL', item='Tools', match_type='product_group', skip_type='exclude', reason=B['_exclude_note'])
for lg in B['exclude']['lg']:
    addb(S, 'exclude.lg', B['_exclude_note'], yard='ALL', item=lg, match_type='line_group', skip_type='exclude', reason=B['_exclude_note'])
for brand in ('Cendrex', 'Acudor', 'Karp'):
    addr(S, '§9.6', 'Max', '2026-11-23', yard='ALL', item=brand, match_type='brand_name', skip_type='leave_alone', reason='Access doors parked: no min/max changes and not on review lists until the brands are cross-referenced with sales.',
         notes='Speaker/date from buyers.json _access_door_note (Max 11/23). AHD-GYP2424 stays as BisTrack has it.')
addr(S, '§10.8', 'Max', '2026-12-04', yard='ALL', item='10\' CT, JR, HS and CR (2", 2-1/2", 4", 6")', match_type='category', skip_type='sell_down', reason='12\' framing standard: sell down the 10\'; never reorder or transfer in 10\'. Studs, track and slotted track stay 10\'.',
     notes='Listed codes are in skip_all (200CR-15-10, 200HS-15-10, 21025HS, 21025HT).')
addr(S, '§15 Montrose bullet', 'unknown', '', yard='Montrose', item='9\' and 10\' board', match_type='category', skip_type='not_stocked', reason='Montrose carries no 9\' or 10\' board.',
     notes='buyers.json storage.Montrose.note (Alex 11/20) agrees.')
rules_only = [
    ('Montrose', '600CT-33-10', '§17 12/7 (Max, late session) (c)', 'Hugh+Max', '2026-12-07', 'not_stocked', 'Montrose 600CT-33-10 -> 0/0, out of suggested orders, sell down (Hugh, next all-yards file).'),
    ('ALL', 'JMSF424', '§14 Johns Manville bullet', 'Kaleo', '2026-12-02', 'skip', 'JM safing JMSF424 is obsolete; Rockwool RXSAF424 replaces it (buyers.json notes.JMSF424, Kaleo 12/2).'),
    ('Eagle', '112M', '§15 Eagle bullet', 'Hugh', '2026-11-06', 'no_reorder', 'Eagle customers won\'t buy Shurtape 112M/2M; reorder 3M only (buyers.json notes.Eagle|112M, Hugh 11/6).'),
    ('Eagle', '2M', '§15 Eagle bullet', 'Hugh', '2026-11-06', 'no_reorder', 'Eagle customers won\'t buy Shurtape 112M/2M; reorder 3M only (buyers.json notes.Eagle|2M, Hugh 11/6).'),
    ('Eagle', '58F10', '§15 Eagle bullet', 'Juliana', '2026-11-30', 'not_stocked', 'Eagle doesn\'t stock 58F10 (stocks 58F9). v16 adds: 58F10 0/0 Stocked=No (Juliana 11/30).'),
]
for c in ('12LR5412', '58EXPS8', '12EXPS8', '58EXPTB8', '12EXPTB8'):
    rules_only.append(('Glenwood Springs', c, '§15 Glenwood bullet', 'Max', '2026-12-02', 'not_stocked', 'Glenwood doesn\'t stock ' + c + '.'))
for y, c, ref, who, d, st, why in rules_only:
    if (y, c) in skip_keys or ('ALL', c) in skip_keys:
        continue
    addr(S, ref, who, d, yard=y, item=c, match_type='code', skip_type=st, reason=why)
for c in ('K1263', 'K4924'):
    for y in ('Eagle', 'Glenwood Springs'):
        pass  # already in buyers.json skip (kraft closed); RULES.md §14 Kraft bullet agrees
addr(S, '§14 Wind-Lock Essential 5 bullet', 'unknown', '', yard='ALL', item='Wind-Lock Essential 5', match_type='name_only', skip_type='skip', reason='"Wind-Lock Essential 5: skipped."',
     conflict_id='Q21', notes='No product code for Essential 5 anywhere in original/; the planner cannot match it.')

# ============================================================ 7. min/max overrides
M = 'minmax_overrides'
Q18 = {('Eagle', 'YETI'), ('Eagle', 'DVTQPP'), ('Glenwood Springs', 'LCI329'), ('Glenwood Springs', 'DVTSPFP'),
       ('Grand Junction', 'DVTSCFT'), ('Grand Junction', 'DVTCP'), ('Grand Junction', 'DVTDM9')}
SPECIAL_Q = {('Montrose', 'CCW-410'): 'Q14', ('Glenwood Springs', 'DVTSP'): 'Q15', ('Grand Junction', '3210'): 'Q16'}
for y, items in B['minmax'].items():
    for c, (mn, mx, why) in items.items():
        q = 'Q18' if (y, c) in Q18 else SPECIAL_Q.get((y, c), '')
        addb(M, f'minmax.{y}.{c}', why, yard=y, item=c, min_qty=mn, max_qty=mx, reason=why, conflict_id=q)
GJD = B['gj_hub_defaults']
for c, v in GJD['set'].items():
    q = 'Q13' if c == '2310' else ('Q19' if v.get('confirm') else '')
    add(M, source_file=BUYERS_F, source_ref=f'gj_hub_defaults.set.{c}', said_by='Max', source_date='2026-12-07', yard='Grand Junction', item=c,
        min_qty=v['min'], max_qty=v['max'], reason=v['why'], conflict_id=q,
        notes=(f"Waiting on {v['confirm']} to confirm (gj_hub_defaults; pending_bistrack_load)." if v.get('confirm') else
               'GJ hub default (Max 12/7 method: min = 1 month, max = 2 months of company usage). Buyer decisions in minmax win over these.'))
for c in GJD['job_items_0_0']:
    add(M, source_file=BUYERS_F, source_ref='gj_hub_defaults.job_items_0_0', said_by='Max', source_date='2026-12-07', yard='Grand Junction', item=c,
        min_qty=0, max_qty=0, reason='Sold in fewer than 6 of 12 months = job item, 0/0 unless Max named it (gj_hub_defaults._note).')
addb(M, '_14r8_note', B['_14r8_note'] + ' (Max 11/23)', yard='Glenwood Springs', item='14R8', min_qty=120, max_qty=180, reason=B['_14r8_note'],
     notes='Not in buyers.json minmax; the decision is in _14r8_note ("Cody asked 60/120 on 11/23, Max kept 120/180").')
addr(M, '§17 12/7 night (Max: never ever run out); §17 12/8 decision', 'unknown', '2026-12-07', yard='Grand Junction', item='2310', min_qty=80, max_qty=160,
     reason='"proposed GJ 2310 80/160 waits on Max"', conflict_id='Q13',
     notes='Proposal from the 12/7 review; §17 12/8: "Still open with Max: GJ 2310 min/max (gj_hub_defaults says 60/95; the 12/7 review proposed 80/160)". BisTrack 29/42 and planner 42/61 both called too low.')
add(M, source_file=BUYERS_F, source_ref='pending_bistrack_load.items[5]', said_by='Max', source_date='2026-12-07', yard='Grand Junction', item='3210', min_qty=0, max_qty=0,
    reason='"GJ 3210 0/0 ... Max OK\'d 0/0 on 12/7; ready for v18" (27 ctn company-wide in 12 months, none since May).', conflict_id='Q16',
    notes='buyers.json minmax.Grand Junction.3210 still says 9/13 (keep BisTrack, 11/23).')
addr(M, '§17 12/8 (Edwin, reply to the 12/7 colorist sheet)', 'Edwin', '2026-12-08', yard='Glenwood Springs', item='W3', min_qty=1000, max_qty=2000,
     reason='"Proposed Glenwood W3 min/max 1,000/2,000 waits on Max." W3 is 1,000 per box and Glenwood sells it only in full boxes.', conflict_id='Q17',
     notes='buyers.json pending_bistrack_load: "proposed 1,000/2,000 vs planner 268/350", status "Max to OK, then v18".')

# ============================================================ 8. supplier overrides
U = 'supplier_overrides'
MONTROSE_CB = ('CB8', 'CB9', 'CB10', 'CB12')


def supplier_attr(c, sup):
    """Speaker/date for buyers.json supplier entries, from _supplier_note / _clark_trim_rule / RULES.md §14."""
    if c in ('CBOS10', 'BN11210'):
        return 'Edwin', '2026-12-08'
    if c in ('8550', 'FFT', 'FFT150', 'B4110'):
        return 'Max', '2026-12-05'
    if c == 'SP58TH':
        return 'Juliana', '2026-11-23'
    if c in ('SDC125C', '1503K'):
        return 'Alex', '2026-11-02'
    if c in MONTROSE_CB or 'UNITED STATES GYPSUM' in sup or 'WESTERN PACIFIC' in sup or 'CEMCO' in sup:
        return 'Max', '2026-12-07'
    if 'CLARKDIETRICH' in sup and c.startswith('CB'):
        return 'Max', '2026-12-07'
    return None, None


for c, sup in B['supplier'].items():
    note = 'Yard-specific rows win over ALL.' if c in MONTROSE_CB else ''
    if c == 'CBOS10':
        note = 'Westpac is the backup when USG is out of stock (Edwin 12/8; RULES.md §14 Trim sources bullet).'
    s, d = supplier_attr(c, sup)
    add(U, source_file=BUYERS_F, source_ref=f'supplier.{c}', said_by=s, source_date=d,
        yard='ALL', item=c, match_type='code', supplier=sup, notes=note)
for c in MONTROSE_CB:
    addr(U, '§14 Trim sources after Alba bullet', 'Misty', '2026-12-07', yard='Montrose', item=c, match_type='code', supplier='WESTERN PACIFIC DISTRIBUTING',
         notes='Montrose exception: customers are fine with Westpac\'s corner bead, so Montrose CB8/9/10/12 stay on Western Pacific. buyers.json _supplier_note agrees.')
addr(U, '§14 Cemco vs ClarkDietrich bullet', 'Max', '2026-12-07', yard='ALL', item='all CBL codes; lath L175, LSF25, SL4, SL6', match_type='category', supplier='CEMCO #821744',
     notes='Cemco supplier 401260. Every other casing bead and stucco trim (CBE, CBS, CBV, corner aids, control/expansion joints, weep) comes from ClarkDietrich.')
addr(U, '§14 Cemco vs ClarkDietrich bullet; §10.5', 'Max', '2026-12-07', yard='ALL', item='casing bead and stucco trim except CBL; stock steel', match_type='category', supplier='CLARKDIETRICH BUILDING SYSTEMS/AD TRUSTEE',
     notes='ClarkDietrich is the default for stock steel, casing bead and stucco trim (Max 12/7 final). Eagle steel: see Q12.')
addr(U, '§14 Trim sources after Alba bullet', 'Max', '2026-12-07', yard='ALL', item='other metal trims (L, J, U, BN, BNK)', match_type='category', supplier='WESTERN PACIFIC DISTRIBUTING',
     notes='On the yard\'s Westpac truck. Exception: BN11210 comes from USG (Edwin 12/8).')
addr(U, '§14 Trim sources after Alba bullet', 'Max', '2026-12-07', yard='ALL', item='tape-on beads (B1XW, B4xx, BUN, SLOC/SLOCN, BBULL, DANISH)', match_type='category', supplier='UNITED STATES GYPSUM (820661)',
     notes='USG supplier 407920.')
addr(U, '§10.5; §14 ClarkDietrich bullet', 'Max', '2026-12-07', yard='Eagle', item='stock steel', match_type='category', supplier='CLARKDIETRICH BUILDING SYSTEMS/AD TRUSTEE',
     conflict_id='Q12', notes='"ClarkDietrich is the default steel supplier". buyers.json _eagle_steel_supplier: Max 12/3 "plan Eagle steel on ClarkDietrich bunk sizes for now".')
addr(U, '§17 12/7 (Max, late session) (c)', 'Hugh', '2026-12-07', yard='Eagle', item='stock steel', match_type='category', supplier='CEMCO',
     conflict_id='Q12', notes='Hugh: yard default suppliers are BisTrack settings: "Eagle steel Cemco, others ClarkDietrich". buyers.json _eagle_steel_supplier (Hugh 12/2): Eagle steel defaults to Cemco at the yard level.')

# ============================================================ 9. weights
W = 'item_weights'
g = B['usg_trucks']['grid']
for c, lb in g['wt_per_ctn_lb'].items():
    addb(W, f'usg_trucks.grid.wt_per_ctn_lb.{c}', 'Dave Holland 10/27', item=c, weight_lb=lb, per_unit='ctn',
         notes='From GRID Product Data & Weights.xlsx. DXL and -205 codes are not in that sheet: use the matching DX/DXT weight and say so.')
for c, lb in B['weights_lb'].items():
    add(W, source_file=BUYERS_F, source_ref=f'weights_lb.{c}', said_by='unknown', source_date='2026-11-05', item=c, weight_lb=lb, per_unit='stock unit',
        notes='Unit weights from BisTrack product records (11/5, _weights_note). HEZ shows 0 and HPC has no weight in BisTrack.')

# ============================================================ 10. JM truck factors
J = 'jm_truck_factors'
for c, (pct, units, uom, st) in B['jm_tl'].items():
    add(J, source_file=BUYERS_F, source_ref=f'jm_tl.{c}', said_by='Max', source_date='2026-12-07', item=c, pct_of_truck_per_unit=pct, units_per_truck=units, uom=uom, plant_status=st,
        notes='JM Building Insulation Load Builder (Aug 2025), saved by Max 12/7. Status: X in stock, L limited, M made to order, F flexible, * discontinued, V vendor resale (_jm_tl_note).')

# ============================================================ 11. storage caps
T = 'storage_caps'
st = B['storage']
addb(T, 'storage.Glenwood Springs.bunks_12ft_equiv', st['Glenwood Springs']['src'], yard='Glenwood Springs', item_or_length='all board (12\' bunk equivalents)', cap_qty=595, cap_unit='bunks_12ft_equiv',
     notes='RULES.md §11.3: 8\' = 2/3, 9\' = 3/4, 10\' = 5/6 of a 12\' bunk. Actual bunks 684. Dated 2026-11-12.')
for ln, q in st['Eagle']['bunks_by_length'].items():
    addb(T, f'storage.Eagle.bunks_by_length.{ln}', st['Eagle']['src'] + ' (Juliana 11/30)', yard='Eagle', item_or_length=ln.replace('ft', "'") + (" (incl. 54\"x12')" if ln == '12ft' else ''), cap_qty=q, cap_unit='bunks',
         notes='Lengths do not swap (RULES.md §11.3). 12\' equivalent ~511 is reference only.')
for c, q in st['Grand Junction']['bunks_by_item'].items():
    addb(T, f'storage.Grand Junction.bunks_by_item.{c}', 'Max 11/30', yard='Grand Junction', item_or_length=c, cap_qty=q, cap_unit='bunks', notes='GJ Board Shed Approx Capacity sheet (scanned by Max 11/30). RULES.md §11.3 agrees.')
addb(T, 'storage.Grand Junction.total_bunks', 'Max 11/30', yard='Grand Junction', item_or_length='all board', cap_qty=st['Grand Junction']['total_bunks'], cap_unit='bunks', notes='Total of the per-item spots.')
addb(T, 'storage.Grand Junction.interchangeable_bunks', 'Max 11/30', yard='Grand Junction', item_or_length='flex spots (any item)', cap_qty=st['Grand Junction']['interchangeable_bunks'], cap_unit='bunks', notes='54 of the 480 are interchangeable.')
for c, q in st['Montrose']['sheets_max_misty_1125'].items():
    addb(T, f'storage.Montrose.sheets_max_misty_1125.{c}', 'Misty 11/25', yard='Montrose', item_or_length=c, cap_qty=q, cap_unit='sheets',
         notes='Jordan-reviewed. RULES.md §11.3 gives the same numbers but calls them "Alex\'s per-item limits" (Alex\'s 11/20 answer was bunks, storage.Montrose.bunks_by_item).')
addb(T, 'storage.Montrose.covered_bunks', st['Montrose']['covered_note'], yard='Montrose', item_or_length='covered storage', cap_qty=0, cap_unit='bunks', notes='No covered space at Montrose (RULES.md §11.3 agrees).')

# ============================================================ 12. yards
Y = 'yards'
for y, short, code, bid in [('Glenwood Springs', 'Glenwood', '11', '1'), ('Eagle', 'Eagle', '13', '2'), ('Durango', 'Durango', '17', '8'),
                            ('Montrose', 'Montrose', '18', '4'), ('Grand Junction', 'GJ', '19', '6')]:
    addr(Y, '§4.2 (846 bullet: Branch IDs); §4.3 (yard codes)', 'Hugh', '2026-11-30', yard=y, short_name=short, yard_code=code, branch_id=bid,
         notes='Code-to-yard mapping from buyers.json _po_import_rule (Hugh 11/30: "11 GW, 13 EA, 17 DR, 18 MO, 19 GJ"); short name from buyers.json yards.')

# ============================================================ 13. history merges
HM_ = 'history_merges'
for y, m in B['history_from'].items():
    for new, olds in m.items():
        for old in olds:
            addb(HM_, f'history_from.{y}.{new}', B['_history_from_note'], yard=y, item=new, history_from_item=old,
                 notes='Old code\'s monthly usage is added to the new code\'s usage for that yard.')
addr(HM_, '§15 Glenwood bullet', 'Max', '2026-12-01', yard='Glenwood Springs', item='CDSC', history_from_item='RSIC1',
     notes='"CDSC replaces RSIC1 (RSIC1 history counts as CDSC)". Not in buyers.json history_from; minmax.Glenwood Springs.CDSC note agrees (Max 12/1).')
for old in ('YETI', 'YETI-XL'):
    addr(HM_, '§14 Spray foam bullet', 'unknown', '', yard='ALL', item='JMCB-HLW', history_from_item=old,
         notes='"carry Yeti + Yeti XL sales onto them" (kit key JMCB-HLW).')

# ============================================================ 14. people
PE = 'people'
roles = {'Max': 'decisions and approvals only (§6.1)', 'Hugh': 'batch loads, std buy, PO import, SmartViews (§6.2)', 'Billy': 'stucco/Dryvit decider, breaks ties (§6.7)',
         'James': 'stucco/Dryvit decider (§6.7)', 'Josh': 'colorist; GJ hub coordination (§6.5, §6.7a)', 'Jordan': 'Montrose manager (§6.4)', 'Misty': 'Montrose dispatcher / buyer-owner (§6.3, §6.4)',
         'Cody': 'Glenwood buyer-owner (§6.3)', 'Chris': 'GJ buyer-owner (§6.3)', 'Aaliyah': 'Eagle buyer-owner (§6.3)', 'Jose': 'GJ backup, inside sales (§6.3)'}
for p, v in B['people'].items():
    add(PE, source_file=BUYERS_F, source_ref=f'people.{p}', said_by='unknown', source_date='', person=p, full_name=v['full'], email=v['email'], role=roles.get(p, ''))
add(PE, source_file=BUYERS_F, source_ref='hub.cc', said_by='unknown', source_date='', person='Kaleo', full_name='', email=B['hub']['cc'][0], role='insulation only (§6.6)',
    notes='Not in buyers.json people; address from hub.cc. Full name not on file.')
add(PE, source_file=BUYERS_F, source_ref='stucco.to', said_by='unknown', source_date='', person='colorists', full_name='Colorists (group)', email=B['stucco']['to'][0], role='stucco/plaster sheets (§6.7)')

# ============================================================ 15. rule inventory
I = 'rule_inventory'

SEC_DEST = {'1': 'process', '2': 'process', '3': 'check:session7', '4': 'process', '5': 'process', '6': 'table:email_routing',
            '7': 'table:hub_items', '8': 'check:session7', '9': 'table:minmax_overrides', '10': 'table:pack_sizes', '11': 'table:storage_caps',
            '12': 'process', '13': 'process', '14': 'table:vendor_minimums', '15': 'table:item_skips', '16': 'process', '17': 'process'}
DEST = {
    '§1.1': 'process', '§1.2': 'process', '§1.3': 'process', '§1.4': 'process', '§1.5': 'process', '§1.6': 'table:minmax_overrides',
    '§2.1': ('superseded', 'Artifact/SharePoint working copy replaced by this repository (decision record 1, 7).'),
    '§2.2': ('superseded', 'SharePoint is for human documents only (decision record 7).'),
    '§2.3': ('superseded', 'Changes now go through pull requests (README).'),
    '§2.4': 'process', '§2.5': 'process', '§2.6': 'process',
    '§2.7': ('superseded', 'Old scripts are historical reference in original/; the rebuild replaces them.'),
    '§3.intro': 'check:session7', '§3.1': 'check:session7', '§3.2': 'check:session7', '§3.3': 'check:session7', '§3.4': ('process', 'buyers.json now lives in rules/ tables.'),
    '§3.5': 'process', '§3.6': 'process', '§3.7': 'check:session7', '§3.8': 'check:session7', '§3.9': 'check:session7', '§3.10': 'check:session7',
    '§3.11': 'process', '§3.12': 'process', '§3.13': 'table:email_routing', '§3.14': 'check:session7', '§3.15': 'check:session7', '§3.16': 'process', '§3.17': 'process',
    '§4.1': ('process', 'SmartView list: connector/load config (Sessions 2 and 4).'), '§4.2': ('process', 'Connector config (Session 2).'),
    '§4.2.1': ('process', 'Connector config (Session 2).'), '§4.2.2': 'table:yards', '§4.2.3': ('process', 'Connector config.'), '§4.2.4': ('process', 'Connector config.'),
    '§4.2.5': ('process', 'Connector config.'), '§4.2.6': ('process', 'Connector config.'), '§4.3': 'table:yards', '§4.4': 'process', '§4.5': 'process', '§4.6': 'process',
    '§4.7': 'check:session7', '§4.8': 'check:session7', '§4.9': 'process', '§4.10': 'process', '§4.11': 'process', '§4.12': 'check:session7',
    '§5.1': 'process', '§5.2': 'process', '§5.3': ('process', 'Spike capping is planner math in code (despike), not a rule row.'), '§5.4': 'process', '§5.5': 'process', '§5.6': 'process', '§5.7': 'process',
    '§6.1': 'table:email_routing', '§6.2': 'table:people', '§6.3': 'conflict:Q10', '§6.4': 'table:email_routing', '§6.5': 'table:email_routing', '§6.6': 'conflict:Q8',
    '§6.7a': 'table:email_routing', '§6.7': 'table:email_routing', '§6.8': 'table:email_routing', '§6.9': 'table:email_routing', '§6.10': 'table:email_routing',
    '§6.11': 'process', '§6.12': 'table:email_routing', '§6.13': 'table:email_routing', '§6.13.1': 'table:email_routing', '§6.13.2': 'conflict:Q10',
    '§6.13.3': 'table:email_routing', '§6.13.4': 'table:email_routing', '§6.13.5': 'conflict:Q9', '§6.13.6': 'table:email_routing', '§6.13.7': 'table:email_routing',
    '§7.1': 'table:hub_items', '§7.2': 'table:hub_items', '§7.3': 'table:hub_items', '§7.4': 'table:hub_items', '§7.5': 'conflict:Q11', '§7.6': 'table:hub_items',
    '§7.7': 'table:hub_items', '§7.8': 'table:hub_items', '§7.9': 'check:session7', '§7.10': 'check:session7', '§7.11': 'check:session7',
    '§8.1': 'check:session7', '§8.2': ('process', 'Planner math (winter pace) in code.'), '§8.3': 'check:session7', '§8.4': 'check:session7', '§8.5': 'check:session7',
    '§8.6': 'check:session7', '§8.7': 'process', '§8.8': 'process', '§8.9': ('process', 'Planner math in code.'), '§8.10': 'process', '§8.11': 'check:session7', '§8.12': 'check:session7',
    '§9.1': 'table:minmax_overrides', '§9.2': ('check:session7', 'Pack data in pack_sizes; Montrose CCW-410 conflict is Q14.'), '§9.3': ('check:session7', 'Which yard is "the hub" for carton items: Q7.'),
    '§9.4': 'process', '§9.5': 'table:storage_caps', '§9.6': 'table:item_skips', '§9.7': 'table:item_skips', '§9.8': 'table:item_skips', '§9.9': 'process',
    '§10.1': 'check:session7', '§10.2': 'check:session7', '§10.3': 'table:pack_sizes', '§10.3.1': ('table:pack_sizes', 'Bunk sizes themselves are not in original/.'), '§10.3.2': 'table:pack_sizes',
    '§10.3.3': 'table:pack_sizes', '§10.4': ('table:pack_sizes', 'Gap: ClarkDietrich bunk counts are not stored in original/ (gen.py derives CLARK_LIFT from planner data).'),
    '§10.5': 'conflict:Q12', '§10.6': ('check:session7', 'Exceptions are in item_skips (Montrose 600FS-54-10, 600CT-33-12, 600JR-33-12; Eagle 250S125-18-8).'),
    '§10.7': ('process', 'Planner math in code.'), '§10.8': 'table:history_merges', '§10.9': 'check:session7', '§10.10': 'check:session7', '§10.11': 'check:session7',
    '§11.1': 'table:pack_sizes', '§11.2': 'process', '§11.3': 'table:storage_caps', '§11.3.1': 'table:storage_caps', '§11.3.2': 'table:storage_caps', '§11.3.3': 'table:storage_caps', '§11.3.4': 'table:storage_caps',
    '§12.1': 'process', '§12.2': 'process', '§12.3': 'table:email_routing', '§12.4': 'table:pack_sizes', '§12.5': ('process', 'Journey-number reporting still open (not a planner rule).'), '§12.6': 'process',
    '§13.1': 'process', '§13.2': 'process', '§13.3': 'process', '§13.4': 'process', '§13.5': 'process', '§13.6': 'process',
    '§14.b1': 'process', '§14.b2': 'table:supplier_overrides', '§14.b3': 'table:supplier_overrides', '§14.b4': 'table:supplier_overrides', '§14.b5': 'table:vendor_minimums',
    '§14.b6': 'table:vendor_minimums', '§14.b7': 'table:vendor_minimums', '§14.b8': 'table:vendor_minimums', '§14.b9': 'conflict:Q3', '§14.b10': 'table:pack_sizes',
    '§14.b11': 'conflict:Q1', '§14.b12': 'conflict:Q6', '§14.b13': 'table:vendor_minimums', '§14.b14': 'table:pack_sizes', '§14.b15': 'table:vendor_minimums',
    '§14.b16': ('process', 'Status note for Hugh (casing bead supplier switch in BisTrack).'), '§14.b17': 'table:vendor_minimums', '§14.b18': 'table:jm_truck_factors',
    '§14.b19': 'table:item_skips', '§14.b20': 'table:history_merges', '§14.b21': 'process', '§14.b22': 'table:item_skips', '§14.b23': 'table:vendor_minimums',
    '§14.b24': 'table:vendor_minimums', '§14.b25': 'conflict:Q21', '§14.b26': 'table:item_skips',
    '§15.intro': 'process', '§15.b1': 'table:item_skips', '§15.b2': 'table:item_skips', '§15.b3': 'table:history_merges', '§15.b4': ('process', 'One-off agreed transfer.'),
    '§15.b5': 'table:hub_items', '§15.b6': 'table:hub_items', '§15.b7': 'process',
    '§16.1': 'process', '§16.2': 'process', '§16.3': 'process', '§16.4': 'process', '§16.5': 'process', '§16.6': 'process', '§16.10': 'process', '§16.7': 'process', '§16.8': 'process', '§16.9': 'process',
    '§17.b1': ('table:pack_sizes', 'DANISH10 carton = 25. Rest is a one-off PO record. Suggested-order opening line is a writing rule (process).'),
    '§17.b2': 'table:vendor_minimums', '§17.b3': ('conflict:Q18', 'Glenwood DVTSPFP skip vs minmax 7/8; W3 box in pack_sizes; W3 min/max is Q17.'),
    '§17.b4': ('process', 'One-off approval record (grid truck, transfer).'), '§17.b5': ('process', 'Price lists for price checks; not a rule table.'),
    '§17.b6': 'check:session7', '§17.b7': 'table:supplier_overrides', '§17.b8': 'table:vendor_minimums', '§17.b9': ('table:hub_items', 'Also: service levels (never_out 99.9%) and monthly refresh (process).'),
    '§17.b10': ('process', 'One-off quantity decision.'), '§17.b11': 'table:vendor_minimums', '§17.b12': 'check:session7', '§17.b13': 'table:never_out',
    '§17.b14': 'table:never_out', '§17.b15': ('table:hub_items', 'Customer PO 8307 exclusion is a check (error 4).'), '§17.b16': 'table:vendor_minimums',
    '§17.b17': 'table:email_routing', '§17.b18': ('process', 'One-off transfer record.'), '§17.b19': 'table:supplier_overrides', '§17.b20': 'table:supplier_overrides',
    '§17.b21': 'table:minmax_overrides', '§17.b22': ('process', 'Dry-run fix list; values captured in buyers.json tables.'), '§17.b23': 'table:minmax_overrides',
    '§17.b24': 'table:pack_sizes', '§17.b25': 'table:hub_items', '§17.b26': 'process', '§17.b27': 'table:minmax_overrides', '§17.b28': 'table:minmax_overrides',
    '§17.b29': 'table:email_routing', '§17.b30': 'conflict:Q11', '§17.b31': 'process', '§17.b32': ('process', 'Weekly run record.'),
    '§17.b33': ('superseded', 'Durango borrow rule replaced later on 12/7 (§17 b37, §10.11).'), '§17.b34': ('table:vendor_minimums', 'Container lead time; domestic container-price note is process.'),
    '§17.b35': ('process', 'One-off holds and follow-ups.'), '§17.b36': ('superseded', '"JM truck size not set" replaced later on 12/7 by the JM Load Builder rule (§14, §17 b38).'),
    '§17.b37': 'check:session7', '§17.b38': 'table:jm_truck_factors', '§17.b39': ('process', 'One-off year-end incentive.'),
    '§17.b40': ('conflict:Q12', '(a) Montrose DF 63/126 in minmax_overrides; (c) Eagle steel supplier Cemco vs ClarkDietrich is Q12.'),
}


def parse_rules():
    out, sec, last, sub, b = [], None, None, 0, 0
    for i, l in enumerate(RULES_TXT.split('\n'), 1):
        m = re.match(r'^## (\d+)\. (.*)', l)
        if m:
            sec, b = m.group(1), 0
            out.append((f'§{sec}', i, m.group(2), True))
            continue
        if not sec:
            continue
        m = re.match(r'^(\d+[a-z]?)\. (.*)', l)
        if m:
            last, sub = m.group(1), 0
            out.append((f'§{sec}.{last}', i, m.group(2), False))
            continue
        m = re.match(r'^   - (.*)', l)
        if m:
            sub += 1
            out.append((f'§{sec}.{last}.{sub}', i, m.group(1), False))
            continue
        m = re.match(r'^- (.*)', l)
        if m:
            b += 1
            out.append((f'§{sec}.b{b}', i, m.group(1), False))
            continue
        if l.strip():
            out.append((f'§{sec}.intro', i, l.strip(), False))
    return out


def short(text, n=140):
    t = re.sub(r'[*`]', '', text).strip()
    m = re.match(r'(.+?[.!?])(\s|$)', t)
    s = m.group(1) if m and len(m.group(1)) >= 20 else t
    return s if len(s) <= n else s[:n - 3].rstrip() + '...'


for ref, line, text, is_head in parse_rules():
    d = SEC_DEST[ref[1:].split('.')[0]] if is_head else DEST.get(ref)
    if d is None:
        raise SystemExit(f'no destination for {ref}')
    dest, note = (d if isinstance(d, tuple) else (d, ''))
    if ref.startswith('§17.b'):
        m = re.match(r'(1[0-2])/(\d{1,2})[^(]*\(([^)]*)', text)
        lead = re.match(r'(1[0-2])/(\d{1,2})', text)
        date = dt.date(2026, int(lead.group(1)), int(lead.group(2))).isoformat() if lead else ''
        who = [n for n in NAMES if m and re.search(r'\b' + n + r'\b', m.group(3))] if m else []
        said = '+'.join(sorted(set(who), key=lambda n: m.group(3).find(n))) if who else ''
    else:
        said, date = attribution(text)
    conflict = dest.split(':')[1] if dest.startswith('conflict:') else ''
    add(I, source_file=RULES_F, source_ref=ref, said_by=said, source_date=date, summary=('Section heading: ' + text) if is_head else short(text),
        destination=dest, conflict_id=conflict, notes=('; '.join(x for x in [f'line {line}', note] if x)))

BDEST = {
    '_note': ('table:email_routing', ''), 'people': ('table:people', ''), 'yards': ('table:email_routing', 'Buyer per yard and category.'),
    'hub': ('superseded', 'One hub email To Hugh, Cc Kaleo; RULES.md §6.6 (Max 12/7) splits it into two emails.'),
    'stucco': ('conflict:Q9', 'To colorists (in email_routing); the Cc list is Q9.'), 'skip': ('table:item_skips', ''), 'container_items': ('table:hub_items', ''),
    'truck_codes': ('table:hub_items', 'CertainTeed grid/ACT code patterns; also used in vendor_minimums.'), 'glenwood_jm_via_gj': ('table:hub_items', 'Noted on the GJ insulation hub row.'),
    'notes': ('conflict:Q22', 'Dated per-item notes. Not loaded as rules (error 9: old notes shown as current). Durable facts are already in other tables; stale ones listed in Q22.'),
    'box': ('table:pack_sizes', ''), '_box_note': ('table:pack_sizes', ''), 'po_pack': ('table:pack_sizes', ''), 'pallet_groups': ('table:pack_sizes', ''),
    'vendor_notes': ('table:vendor_minimums', 'Order-day, pallet and freight notes in vendor_minimums; the RETIRED Tremco two-truck note is superseded (§7.4); Westpac PO format is process.'),
    'minmax': ('table:minmax_overrides', ''), '_minmax_note': ('table:minmax_overrides', ''), 'supplier': ('table:supplier_overrides', ''), '_supplier_note': ('table:supplier_overrides', ''),
    'exclude': ('table:item_skips', ''), '_exclude_note': ('table:item_skips', ''), 'stucco_hub': ('table:hub_items', ''), '_stucco_hub_note': ('table:hub_items', ''),
    '_po_pack_note': ('table:pack_sizes', ''), 'po_pallet_nearest': ('table:pack_sizes', ''), '_po_pallet_nearest_note': ('table:pack_sizes', ''),
    'skip_all': ('table:item_skips', ''), 'overstock_days': ('check:session7', '90 days; RULES.md §8.3.'), '_overstock_note': ('check:session7', ''),
    'steel_10_yards': ('superseded', 'Glenwood/GJ-only 10s list; RULES.md §10.2 now makes EVERY steel quantity a multiple of 10 at every yard.'),
    '_steel_note': ('table:pack_sizes', 'Bunk and 10s rules; never-run-out part is check:session7.'), 'oh_override': ('check:session7', 'Physical counts used only while BisTrack shows the same wrong on-hand; transient data.'),
    '_oh_override_note': ('check:session7', ''), 'source_from': ('table:hub_items', 'As transfer_source rows.'), '_source_from_note': ('table:hub_items', ''),
    'open_questions': ('process', 'Old buyer question ledger (11/5 onward); not rules.'), '_yeti_note': ('superseded', 'SWD spray foam discontinued (Kaleo 11/17); kits kept only for reading stock.'),
    'pack_rx': ('table:pack_sizes', ''), '_hub_cover_note': ('check:session7', 'RULES.md §7.9.'), '_notsetup_note': ('process', 'RULES.md §4.10.'),
    'skip_desc_rx': ('table:item_skips', ''), 'vendor_minimums': ('conflict:Q3', 'STI 5000.'), 'never_out': ('table:never_out', ''),
    'yard_ordered_not_hub': ('table:hub_items', ''), 'customer_po_lines': ('check:session7', 'Customer PO lines excluded from cover (error 4); the convention is an open item in the decision record.'),
    'usg_trucks': ('table:vendor_minimums', 'Weights in item_weights.'), 'vendor_buyer': ('table:email_routing', ''), '_vendor_buyer_note': ('table:email_routing', ''),
    '_westpac_pallet_note': ('table:pack_sizes', ''), 'weights_lb': ('table:item_weights', ''), '_weights_note': ('table:item_weights', ''),
    'vendor_truck_lb': ('table:vendor_minimums', ''), '_bistrack_updates_note': ('process', ''), '_questions_rule': ('table:email_routing', 'RULES.md §6.12.'),
    '_1lb_note': ('table:item_skips', 'skip_desc_rx keep codes; boxes of 4 in pack_sizes.'), 'skip_suppliers': ('table:item_skips', ''), '_skip_suppliers_note': ('table:item_skips', ''),
    'brand_yards': ('table:item_skips', 'Other-brand codes not stocked; hub roles in hub_items.'), '_brand_yards_note': ('table:hub_items', ''),
    '_inbound_xfer_note': ('check:session7', ''), 'inbound_xfer': ('check:session7', 'Transfers reported but not keyed count as on order until 837 shows them (RULES.md §8.5); transient data.'),
    '_zero_A_rule': ('check:session7', 'RULES.md §8.4.'), '_stucco_trim_owner_note': ('table:email_routing', ''), '_legacy_codes_note': ('table:item_skips', 'Legacy codes in skip_all; ReplacementId check is check:session7.'),
    '_kaleo_note': ('table:email_routing', ''), '_cadence_note': ('process', ''), 'storage': ('table:storage_caps', ''), 'steel_10s': ('table:pack_sizes', ''),
    '_steel_10s_note': ('table:pack_sizes', ''), '_internal_note': ('process', ''), '_grilling_in_sheet_note': ('process', ''),
    '_hub_routing_note': ('superseded', 'Temporary split while Hugh was out (back 11/23); RULES.md §6.6 is the live rule.'),
    'kits': ('check:session7', 'A/B side set counting; spray foam history in history_merges.'), '_kits_note': ('check:session7', ''),
    'not_hub': ('table:hub_items', ''), '_not_hub_note': ('table:hub_items', ''), 'overrides': ('table:email_routing', ''),
    'ignore_transfers': ('check:session7', 'T11715 never arrived; ignore in 837.'), '_ignore_transfers_note': ('check:session7', ''),
    '_no_cross_yard_trucks_note': ('check:session7', 'RULES.md §7.11.'), 'for_hugh': ('process', 'Queue of BisTrack changes for Hugh (11/17 onward); stale entries listed in Q22.'),
    '_for_hugh_note': ('process', ''), 'container_pallet': ('table:pack_sizes', ''), '_container_note': ('conflict:Q11', 'Says once-a-year container; container plan says about every 6 months.'),
    'vendor_part': ('table:supplier_overrides', 'NS1 orders as GRL13 (noted in vendor_minimums Prime Source rows).'), '_vendor_part_note': ('process', ''),
    '_stop_and_check_rule': ('check:session7', 'RULES.md §3.'), 'answered': ('process', 'Grilling answers already given.'), '_answered_note': ('process', ''),
    'insul_half_truck_yards': ('table:hub_items', ''), '_review_list_note': ('process', ''), '_tables_rule': ('process', ''),
    'agreed_transfers': ('process', 'One 11/17 agreed transfer, now keyed (14165, 14195); transient.'), '_jeff_note': ('process', 'Jeff left 11/23.'),
    '_moq_rule': ('check:session7', 'RULES.md §9.2; pack data in pack_sizes.'), '_access_door_note': ('table:item_skips', ''), 'history_from': ('table:history_merges', ''),
    '_history_from_note': ('table:history_merges', ''), '_dryvit_owner_note': ('superseded', 'RULES.md §6.13 (Max 12/5) replaces every scattered cc rule.'),
    '_14r8_note': ('table:minmax_overrides', ''), '_hugh_import_hold': ('process', ''), '_zz_note': ('process', 'Order color-priced specials on a ZZ code.'),
    '_stucco_gj_hub_rule': ('table:hub_items', ''), '_ct_grid_note': ('conflict:Q6', ''), '_stucco_authority': ('table:email_routing', 'RULES.md §6.7.'),
    '_dryvit_hub_rule': ('table:hub_items', 'Which Dryvit items GJ stocks; item-level skips in item_skips.'), '_spoke_stucco_min_rule': ('table:hub_items', 'RULES.md §7.4.'),
    '_cadence_rule': ('process', ''), '_communication_rule': ('process', ''), '_delegation_rule': ('superseded', 'Cc part replaced by RULES.md §6.13; delegation part is process (§6.1).'),
    '_email_format_rule': ('process', ''), '_hub_facts': ('table:hub_items', ''), '_durango_rule': ('process', 'RULES.md §6.11.'), '_std_buy_rule': ('process', ''),
    '_smartviews_in_use': ('process', ''), '_fading_west': ('process', 'Kraft closed; demand not real.'), '_smartview_filter_rule': ('process', 'Connector config.'),
    '_clark_steel_rule': ('table:supplier_overrides', ''), 'pack_ref': ('conflict:Q20', ''), '_sti_rule': ('table:hub_items', ''), '_clark_trim_rule': ('table:supplier_overrides', ''),
    '_steel_quarter_bunk_rule': ('check:session7', 'RULES.md §10.6.'), '_po_import_rule': ('table:yards', 'Branch codes; the rest is process (PO import).'),
    '_stucco_cc_note': ('table:email_routing', ''), '_58f12_truck_rule': ('table:pack_sizes', ''), '_montrose_steel_overage_note': ('process', 'One-off overage moves; source rows in hub_items.'),
    '_saved_po_note': ('check:session7', ''), 'ignore_pos': ('check:session7', 'Ignore Max\'s 10/30 saved ClarkDietrich PO at Glenwood.'), '_hugh_process_note': ('process', ''),
    '_kraft_closed': ('table:item_skips', ''), '_transfer_keyers': ('table:email_routing', ''), '_bistrack_stocked_flag_note': ('check:session7', 'RULES.md §4.7.'),
    '_one_load_rule': ('process', 'RULES.md §13.1.'), '_12_4_file_contents': ('process', 'Load history.'), '_12_4_v16_adds': ('process', 'Load history.'),
    '_chris_review_1201': ('table:minmax_overrides', ''), '_carton_max_rule': ('conflict:Q7', 'Names Glenwood as hub for tape/adhesive/fasteners.'),
    '_lupita_review_1201': ('table:minmax_overrides', 'Emails win over the review file (RULES.md §9.9).'), '_transfer_owner_note': ('table:email_routing', ''),
    '_hugh_collab': ('process', ''), '_transfer_cc_rule': ('table:email_routing', ''), '_cr_hs_12_note': ('table:history_merges', ''), '_kaleo_review_1202': ('table:minmax_overrides', ''),
    '_transfer_routing_input': ('superseded', 'Routing decided by Max 12/7 (RULES.md §12.5).'), '_eagle_steel_supplier': ('conflict:Q12', ''),
    'buy_rule': ('table:pack_sizes', ''), '_buy_rule_note': ('table:pack_sizes', ''), '_container_plan': ('conflict:Q11', ''), 'container_capacity': ('table:vendor_minimums', ''),
    'jm_tl': ('table:jm_truck_factors', ''), '_jm_tl_note': ('table:jm_truck_factors', ''), 'vendor_minimums_table': ('table:vendor_minimums', 'ToolPro and Prime Source weekly gaps are Q4, Q5; CT tile Q1.'),
    '_bistrack_fields_unreliable': ('check:session7', ''), 'gj_hub_defaults': ('table:minmax_overrides', '2310 is Q13; Billy/Kaleo confirm rows Q19; needs_check list has no values.'),
    'pending_bistrack_load': ('process', 'Queue of BisTrack loads for Hugh; GJ 3210 0/0 (Q16) and Glenwood W3 (Q17) taken into minmax_overrides.'),
}
for k, v in B.items():
    if k not in BDEST:
        raise SystemExit(f'no destination for buyers.json key {k}')
    dest, note = BDEST[k]
    if isinstance(v, str):
        summ, cnt = short(v), ''
    else:
        n = len(v) if hasattr(v, '__len__') else 1
        cnt = f'entries: {n}' if hasattr(v, '__len__') else f'value: {v}'
        summ = f'{k} ({type(v).__name__})'
    text = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    s, d = attribution(text[:400]) if isinstance(v, str) else (None, None)
    conflict = dest.split(':')[1] if dest.startswith('conflict:') else ''
    add(I, source_file=BUYERS_F, source_ref=k, said_by=s, source_date=d, summary=summ, destination=dest, conflict_id=conflict,
        notes='; '.join(x for x in [cnt, note] if x))
# sub-key pointers to conflicts inside larger keys
for ref, summ, q in [
    ('minmax.Montrose.CCW-410', 'Montrose CCW-410 6/9 (keep BisTrack) vs lift-of-50 rule', 'Q14'),
    ('minmax.Glenwood Springs.DVTSP', 'Glenwood DVTSP 31/40; RULES.md §17 says re-check is open with Max', 'Q15'),
    ('minmax.Grand Junction.3210', 'GJ 3210 9/13 vs Max OK 0/0 on 12/7', 'Q16'),
    ('gj_hub_defaults.set.2310', 'GJ 2310 60/95 vs proposed 80/160', 'Q13'),
    ('vendor_minimums_table.rows[ToolPro]', 'ToolPro minimum not on file', 'Q4'),
    ('vendor_minimums_table.rows[Prime Source (weekly domestic)]', 'Prime Source weekly minimum not on file', 'Q5'),
    ('vendor_minimums_table.rows[CertainTeed ACT tile]', 'CT ACT tile 4 pallets (replaces 80 cartons)', 'Q1'),
]:
    add(I, source_file=BUYERS_F, source_ref=ref, said_by='', source_date='', summary=summ, destination=f'conflict:{q}', conflict_id=q)
for ref, summ, q in [('skip/minmax overlap', 'Items both skipped/held and with a min/max override (7)', 'Q18')]:
    add(I, source_file=BUYERS_F, source_ref='skip; minmax (overlap)', said_by='', source_date='', summary=summ, destination=f'conflict:{q}', conflict_id=q,
        notes='Eagle YETI, Eagle DVTQPP, Glenwood LCI329, Glenwood DVTSPFP, GJ DVTSCFT, GJ DVTCP, GJ DVTDM9.')

# mark Q18 skip rows
for r in TABLES['item_skips']:
    if r['match_type'] == 'code' and (r['yard'], r['item']) in Q18 and r['source_ref'].startswith('skip.'):
        r['conflict_id'], r['status'] = 'Q18', 'open_question'


# ================================================================ write
def main():
    force = '--force' in sys.argv
    os.makedirs(OUT, exist_ok=True)
    for t, rows in TABLES.items():
        path = os.path.join(OUT, f'{t}.csv')
        if os.path.exists(path) and not force:
            raise SystemExit(f'{path} exists; refusing to overwrite (use --force only before any manual edits)')
    for t, rows in TABLES.items():
        with open(os.path.join(OUT, f'{t}.csv'), 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=SCHEMAS[t] + COMMON, lineterminator='\n')
            w.writeheader()
            w.writerows(rows)
        print(f'{t:20} {len(rows):5} rows')
    print('buyers.json date used when an entry has none:', BUYERS_DATE)


if __name__ == '__main__':
    main()
