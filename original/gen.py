"""Daily buyer order sheets from the Replenishment Planner.

usage: python3 gen.py calc_out.json buyers.json <YYYY-MM-DD> <outdir> [--update]

calc_out.json comes from calc.js (planner page run headlessly over today's stock docs),
so Min / Max / Order are the PLANNER's suggested min/max, not BisTrack's.
Writes one xlsx per buyer + hub + stucco sheet into <outdir>, and <outdir>/drafts.json
(to, cc, subject, html) for the Outlook drafts. Never orders or sends anything.
"""
import json, sys, re, datetime, collections, html, os
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

calc_path, cfg_path, day, outdir = sys.argv[1:5]
UPDATE = '--update' in sys.argv
R = json.load(open(calc_path)); CFG = json.load(open(cfg_path))
D = datetime.date.fromisoformat(day)
DAYNAME = D.strftime('%A'); MD = f'{D.month}/{D.day}'
GJ, GW = 'Grand Junction', 'Glenwood Springs'
IDX = {(r['y'], r['c'].upper()): r for r in R}
ABBR = {GJ: 'GJ', GW: 'Glenwood'}
CONTAINER = set(CFG['container_items'])

# ---------- classification ----------
TRIM = {'Trim Tex', 'bullnose', 'Trims', 'trims', 'square metal faced', 'square', 'Metal Trim', 'Trim-Tex'}
BOARDLG = {'Mold-Bloc', 'Firecode', 'Light-Roc', '1/4" Drywall', '3/8" Drywall', '1/2" ceiling bd/sag resistant', '5/8 M-Bloc Inpact Resistant'}
FAST = {'Prime Source', 'pins', 'staples', 'shots', 'nails', 'Grabber', 'misc', 'Compass', 'Ramset'}
JT = {'various joint tape', 'Joint Compounds', 'Smooth set', 'MISC Joint Treatment', 'Texture', 'Quick set compounds'}
MASK = {'Masking Tape', 'Visqueen/Plastic', 'masking film'}
SEAL = {'FireStop', 'Sealants', 'Adhesives', 'Spray Adhesives'}
STUCCOLG = {'casing beads', 'corner aids', 'expansion joints', 'Windlock'}
ARCH = {'Access Doors', 'Trims and Corners', 'Sheets/Panels', 'Crane Composites', 'Quiet Rock Accessories'}
STEELLG = {'Steel', '6" Stud & Track', 'CH-Stud & J-Runner 20GA', 'Framing Angle'}

def cat(r):
    g, lg = r['g'], r['lg'] or ''
    if r['hub'] == 'Stucco/Plaster' or lg in STUCCOLG: return 'stucco'
    if r['hub']: return 'hub'
    if lg in SEAL: return 'seal'
    if g == 'Steel' or (g == 'Other' and lg in STEELLG): return 'steel'
    if lg in TRIM or g == 'Drywall Trim': return 'trim'
    if g == 'Drywall' or lg in BOARDLG: return 'board'
    if lg in JT or g == 'Joint Treatment': return 'jt'
    if lg in FAST or g == 'Fasteners': return 'fast'
    if lg in MASK or g == 'Masking Materials': return 'mask'
    if lg in ARCH or g in ('Architectual Specialties', 'FRP', 'Ceiling Panels'): return 'arch'
    if g in ('Tools', 'Suspension'): return 'tools'
    return 'other'

NOSUP = {'TO BE DETERMINED', 'UNKNOWN', 'MISC', ''}
def vendor(s):
    s = (s or '').strip()
    return 'No supplier set in BisTrack' if s.upper() in NOSUP else s.title().replace('  ', ' ')

TRUCK_CODES = [(re.compile(p, re.I), n) for p, n in CFG.get('truck_codes', {}).items()]
def truck(r):
    s = (r['s'] or '').upper(); at = ABBR[r['y']]
    for rx, n in TRUCK_CODES:
        if rx.match(r['c']): return f'{n} into {at}'
    if 'JOHNS MANVILLE' in s or (r['d'] or '').upper().startswith('JM '): return f'Johns Manville into {at}'
    if 'WESTERN INTERIOR' in s: return f'USG grid via Western Interior into {at}'
    if 'CERTAINTEED' in s: return f"CertainTeed {'ceiling tile (ACT)' if r['hub']=='ACT' else 'grid'} into {at}"
    if 'UNITED STATES GYPSUM' in s and r['hub'] == 'ACT': return f'USG ceiling tile (ACT) into {at}'
    return None

SELLER = {'A': 'Top', 'B': 'Regular', 'C': 'Slow'}
def daysleft(r):
    oh = r['oh'] or 0; dw = (r['dwNet'] if r.get('role') == 'hub' else r['dw']) or 0
    if dw <= 0: return 0 if oh <= 0 else '-'
    return int(round(oh / (dw / 7)))

def line(r, qty, note=''):
    pack = ((int(r['lift']) // 2 if int(r['lift']) % 2 == 0 else int(r['lift'])) if r['lift'] else 10) if cat(r) == 'steel' else (r['pk'] or 1)   # steel: half bunk (Max 11/12)
    xn = '; '.join(x for x in [CFG.get('notes', {}).get(f"{r['y']}|{r['c'].upper()}"), r.get('mmnote'), r.get('kitnote'), r.get('xinnote')] if x)
    if xn: note = '; '.join(x for x in [note, xn] if x)
    # negative on hand = sold before the PO was received; no flag (Max 11/4)
    uc = r['uc'] or 0
    hold = qty * uc > max(1000, 3 * (r.get('salNet') or 0))
    if hold: note = '; '.join(x for x in ['order $ is over 3x a year of sales - check the unit of measure first', note] if x)
    return dict(hold=hold, item=r['c'], desc=r['d'], seller=SELLER.get(r['abc'], ''), oh=r['oh'], oo=r['oo'], min=r['min'], max=r['max'],
                days=daysleft(r), qty=int(qty), pack=pack, note=note, amt=round(qty * uc), y=r['y'], vendor=vendor(r['s']))

BOXRX = re.compile(r'(\d+)\s*(?:pcs?|pc|pieces)?\s*(?:/|per)\s*(ctn|carton|box|bx|cs|case|bundle|bdl)\b|\((\d+)\s*(?:pcs?|pc)\)|(\d+)\s*pcs?\s*/?\s*box', re.I)
UNIT = {'ctn': 'ctn', 'carton': 'ctn', 'box': 'box', 'bx': 'box', 'cs': 'case', 'case': 'case', 'bundle': 'bundle', 'bdl': 'bundle'}
FROMNAME = {'GJ': 'GJ (Grand Junction, branch 19)', 'Glenwood': 'Glenwood (Glenwood Springs, branch 11)', 'Eagle': 'Eagle (branch 13)', 'Montrose': 'Montrose (branch 18)', 'Durango': 'Durango (branch 17)'}

TONAME = {'Glenwood': 'Glenwood (branch 11)', 'Eagle': 'Eagle (branch 13)', 'Durango': 'Durango (branch 17)', 'Montrose': 'Montrose (branch 18)', 'GJ': 'GJ (branch 19)'}
def xfer_head(t, frm):
    to = (t.get('name') or '').split(' - ')[0].strip()
    toname = TONAME.get(to, to)
    return f"Transfer from {FROMNAME.get(frm, frm)} to {toname}" if to and to != frm else f"Transfer from {FROMNAME.get(frm, frm)}"
def box_size(r):
    # carton/box/bundle count for sending transfers in whole boxes; None if unknown or not boxed
    c = r['c'].upper()
    b = CFG.get('box', {}).get(c)
    if b: return int(b[0]), b[1]
    if r.get('pku') in ('bunk', 'pallet') or r['g'] == 'Steel': return None
    m = BOXRX.search(r['d'] or '')
    if m:
        n = int(m.group(1) or m.group(3) or m.group(4)); u = UNIT.get((m.group(2) or 'box').lower(), 'box')
        return (n, u) if n > 1 else None
    if r.get('pku') == 'bundle' and (r.get('pk') or 0) > 1:
        return int(r['pk']), 'bundle'
    return None

def box_qty(r, q):
    # whole boxes when it makes sense; small needs of big boxes go loose
    bs = box_size(r)
    if not bs or q <= 0: return q, ''
    n, u = bs
    whole, rem = divmod(q, n)
    if rem >= 0.25 * n: whole += 1
    if whole == 0:
        if q >= 0.5 * n or (r['max'] or 0) >= n: whole = 1
        else: return q, f'send loose ({int(q)} pcs; a full {u} is {n})'
    pl = {'box': 'boxes', 'case': 'cases', 'bundle': 'bundles', 'ctn': 'ctn'}
    return whole * n, f"{int(whole)} {u if whole == 1 else pl.get(u, u)} of {n}"

def hubnote(r, qty):
    h = IDX.get((r['hubY'] if r.get('hubY') else GJ, r['c'].upper()))
    if not h or not h['has']: return 'not stocked at hub in BisTrack', None
    hoh = h['oh'] or 0
    if hoh < qty: return 'hub short', hoh
    return '', hoh

# ---------- routing ----------
# sheets[key] = {'tabs': {tab: {'po': {vendor:[lines]}, 'xfer': {from:[lines]}}}, 'extra': {...}}
sheets = collections.defaultdict(lambda: {'tabs': collections.OrderedDict(), 'trucks': collections.OrderedDict(), 'out': collections.defaultdict(list)})
def tab(key, name):
    t = sheets[key]['tabs'].setdefault(name, {'po': collections.defaultdict(list), 'xfer': collections.defaultdict(list), 'check': [], 'name': name})
    return t
def vnote(t, v, sep=' - '):
    if t.get('vextra', {}).get(v): return sep + '; '.join(x for x in [_vn(t, v), t['vextra'][v]] if x)
    return (sep + _vn(t, v)) if _vn(t, v) else ''
def _vn(t, v):
    out = [n['note'] for n in CFG.get('vendor_notes', []) if re.search(n['tab'], t.get('name', '')) and n['vendor'].upper() in v.upper()]
    return '; '.join(out)

# ClarkDietrich bunk sizes for every yard (Max 12/1): GJ still lists Cemco in BisTrack, and Cemco bunks (300, 84) leaked into GJ orders.
import collections as _c
_CL = _c.defaultdict(_c.Counter)
for _r in json.load(open(calc_path)):
    if _r.get('lift') and 'CLARKDIETRICH' in (_r.get('s') or '').upper(): _CL[_r['c'].strip().upper()][int(_r['lift'])] += 1
CLARK_LIFT = {k: v.most_common(1)[0][0] for k, v in _CL.items()}
def steel10(r):
    # Steel is ordered in full or half bunks only (Max 11/12; replaces the 11/4 multiples-of-10 rule), every yard.
    raw = r['buy'] or max(0, (r['max'] or 0) - (r['oh'] or 0) - (r['oo'] or 0))
    lift = int(CLARK_LIFT.get(r['c'].strip().upper()) or r.get('lift') or 0)   # Clark bunk wins (Max 12/1)
    _pp = CFG.get('po_pack', {}).get(r['c'].strip().upper())
    if _pp:   # boxed steel accessories order by their box (e.g. CDSC 100, Max 11/12)
        n = int(_pp[0]); return max(n, -(-int(raw) // n) * n), f'boxes of {n}'
    _len = re.search(r'-(\d+)$', r['c'].strip())
    _mil = re.search(r'-(\d{2,3})-\d+$', r['c'].strip())
    _tens = bool(re.search(r'SLT|\d(CT|JR)-', r['c'].strip().upper()))   # all slotted track, CT and JR in 10s (Max 12/1)
    if _tens or (_mil and int(_mil.group(1)) >= 43) or (_len and int(_len.group(1)) >= 16) or r['c'].strip().upper() in {x.upper() for x in CFG.get('steel_10s', [])}:   # structural (43 mil / 18ga and heavier) orders in 10s, no bunk rule (Max 12/1)   # 16'+ steel orders in 10s (Max 11/12)
        raw = max(0, (r['max'] or 0) - (r['oh'] or 0) - (r['oo'] or 0)) or raw   # 10s items fill to max, not the planner's bunk-rounded buy (12/5 dry run: 600S162-54-12 ordered 150 vs max 92)
        return max(10, -(-int(raw) // 10) * 10), 'multiples of 10 (outside the bunk rule, Max 11/12)'
    if not lift:
        return max(10, -(-int(raw) // 10) * 10), 'bunk size unknown: in 10s for now; tell Max/Claude the pieces per bunk'
    half = lift // 2 if lift % 2 == 0 else lift
    q = max(half, -(-int(raw) // half) * half)
    n, rem = divmod(q, lift)
    q = -(-q // 10) * 10   # every steel qty is a multiple of 10, no 5s: a 225 half bunk goes to 230 (Max 12/1)
    txt = (f"{n} bunk{'s' if n != 1 else ''}" if n else '') + (' + ' if n and rem else '') + ('1/2 bunk' if rem else '')
    return q, f'{txt} ({lift}/bunk)'
skipped, notsetup = [], []
XF = []   # (spoke row, transfer line, hub abbr) for hub-cover (Hugh 11/4)
def po_add(t, L):
    (t['check'] if L['hold'] else t['po'][L['vendor']]).append(L)
MM = CFG.get('minmax', {})
# Spray foam kits (Max 11/17): set code carries the sales; stock is on the A/B side codes.
_SD = {}
_sdir = os.path.join(os.path.dirname(os.path.abspath(calc_path)), 'stockdocs')
if os.path.isdir(_sdir):
    for _f in os.listdir(_sdir):
        if _f.endswith('.json'):
            _yy = {'glenwood-springs': 'Glenwood Springs', 'grand-junction': 'Grand Junction'}.get(_f[:-5], _f[:-5].title())
            _SD[_yy] = {k.upper(): v for k, v in json.load(open(os.path.join(_sdir, _f)))['rows'].items()}
KITS = {k.upper(): v for k, v in CFG.get('kits', {}).items()}
# Open transfers (SmartView 837) count as on order at the receiving yard (Max 11/5, 11/17). transfers.json sits next to calc_out.json.
_BR = {'11': 'Glenwood Springs', '13': 'Eagle', '17': 'Durango', '18': 'Montrose', '19': 'Grand Junction'}
XIN = collections.defaultdict(float); XINN = collections.defaultdict(list)
_tf = os.path.join(os.path.dirname(os.path.abspath(calc_path)), 'transfers.json')
if os.path.exists(_tf):
    for _t in json.load(open(_tf)).get('rows', []):
        if str(_t.get('Transfer Number')) in {str(x) for x in CFG.get('ignore_transfers', [])}: continue
        _c = (_t.get('Product Code') or '').strip().upper(); _to = _BR.get(str(_t.get('To Branch Code')))
        _q = float(_t.get('Qty') or 0) - float(_t.get('Qty Delivered') or 0)
        if _c and _to and _q > 0:
            XIN[(_to, _c)] += _q; XINN[(_to, _c)].append(f"{_q:g} coming on T{_t.get('Transfer Number')} from {_BR.get(str(_t.get('From Branch Code')), _t.get('From Branch Code'))} ({_t.get('Status')})")
for r in R:
    _k = (r['y'], r['c'].strip().upper())
    if _k in XIN and r.get('has'):
        r['oo'] = (r['oo'] or 0) + XIN[_k]
        _pos = (r['oh'] or 0) + r['oo']; r['need'] = bool(r['stock']) and _pos <= (r['min'] or 0)
        r['buy'] = max(0, (r['max'] or 0) - _pos) if r['need'] else 0
        r['xinnote'] = '; '.join(XINN[_k])
for r in R:   # not-hub items (e.g. OKON): judge each yard on its own min/max, not as a hub spoke
    if r['c'].strip().upper() in CFG.get('not_hub', {}) and r.get('has'):
        _pos = (r['oh'] or 0) + (r['oo'] or 0); r['need'] = bool(r['stock']) and _pos <= (r['min'] or 0)
        r['buy'] = max(0, (r['max'] or 0) - _pos) if r['need'] else 0
for r in R:
    kc = r['c'].strip().upper()
    if kc not in KITS: continue
    parts = KITS[kc]
    if not parts:
        r['kitnote'] = 'spray foam is ordered as A and B sides; no A/B codes for this set in BisTrack yet - confirm the codes before ordering (Max 11/17)'
        continue
    st = _SD.get(r['y'], {})
    pv = [st.get(p.upper()) for p in parts]
    if any(v is None for v in pv):
        r['kitnote'] = 'A/B side stock not in this morning\'s pull - check ' + ' / '.join(parts) + ' on hand before ordering'
        continue
    r['oh'] = min(v[0] or 0 for v in pv); r['oo'] = min(v[1] or 0 for v in pv); r['has'] = True
    pos = r['oh'] + r['oo']; r['need'] = bool(r['stock']) and pos <= (r['min'] or 0)
    r['buy'] = max(0, (r['max'] or 0) - pos) if r['need'] else 0
    r['kitnote'] = f"sets = smaller of {parts[0]} ({pv[0][0]:g} on hand) and {parts[1]} ({pv[1][0]:g}); order the same number of each side"
for r in R:
    y, c = r['y'], r['c'].upper()
    mo = MM.get(y, {}).get(c)
    ov = CFG.get('oh_override', {}).get(f'{y}|{c}')
    if ov and r['has'] and r['oh'] == ov['bistrack_oh']:
        # buyer's physical count wins while BisTrack still shows the old number
        r['oh'] = ov['counted']
        if 'counted_oo' in ov: r['oo'] = ov['counted_oo']
        pos = (r['oh'] or 0) + (r['oo'] or 0); r['need'] = pos <= (r['min'] or 0)
        r['buy'] = max(0, (r['max'] or 0) - pos) if r['need'] else 0; r['mmnote'] = ov['note']
    tx = CFG.get('inbound_xfer', {}).get(f'{y}|{c}')
    if tx and r['has'] and (r['oh'] or 0) == tx['bistrack_oh'] and (r['oo'] or 0) == tx.get('bistrack_oo', 0):
        # BisTrack on-order doesn't include transfers in transit (Max 11/5): count them until the stock is received
        r['oo'] = (r['oo'] or 0) + tx['qty']
        pos = (r['oh'] or 0) + (r['oo'] or 0); r['need'] = pos <= (r['min'] or 0)
        r['buy'] = max(0, (r['max'] or 0) - pos) if r['need'] else 0
        r['mmnote'] = '; '.join(x for x in [r.get('mmnote'), tx['note']] if x)
    if mo and r['has']:
        # buyer-set min/max (approved by Max) wins over the planner until Hugh loads BisTrack
        r['min'], r['max'] = mo[0], mo[1]; r['stock'] = True
        pos = (r['oh'] or 0) + (r['oo'] or 0); r['need'] = pos <= r['min']
        b = max(0, r['max'] - pos) if r['need'] else 0
        if b and r.get('pk') and r.get('pku') == 'bunk': b = -(-b // r['pk']) * r['pk']  # board still comes by the bunk
        r['buy'] = b; r['mmnote'] = mo[2] if len(mo) > 2 else 'min/max set by buyer'
    if CFG.get('supplier', {}).get(c): r['s'] = CFG['supplier'][c]
    _bt = CFG.get('buy_rule', {}).get(f'{y}|{c}') or CFG.get('buy_rule', {}).get(c)
    if _bt and r.get('buy'):   # per-item order size (Max 12/5): 'cap' = never more than one lot per order; 'truck' = whole trucks, nearest count, at least one
        if _bt['type'] == 'cap': r['buy'] = min(r['buy'], _bt['qty'])
        elif _bt['type'] == 'truck': r['buy'] = max(1, round(r['buy'] / _bt['qty'])) * _bt['qty']
        r['mmnote'] = '; '.join(x for x in [r.get('mmnote'), _bt['note']] if x)
    if not r['stock']: continue
    if r['g'] in CFG.get('exclude', {}).get('groups', []) or (r['lg'] or '') in CFG.get('exclude', {}).get('lg', []): continue   # tools stay off the sheets (Max)
    if c.startswith('ZZ') or 'delevery' in (r['lg'] or '').lower() or r['g'] == 'Non Stock Items': continue
    sk = CFG['skip'].get(y, {}).get(c.strip()) or CFG.get('skip_all', {}).get(c.strip())
    for _bn, _bv in CFG.get('brand_yards', {}).items():   # firestop brand by yard (Max 11/5)
        if not sk and y not in _bv['yards'] and ((r['s'] or '').strip() in _bv['suppliers'] or re.search(_bv['desc_rx'], r['d'] or '', re.I)): sk = _bv['why']
    if not sk and (r['s'] or '').strip() in CFG.get('skip_suppliers', {}): sk = CFG['skip_suppliers'][(r['s'] or '').strip()]   # whole vendor paused (Max)
    _sd = CFG.get('skip_desc_rx', {}).get(y)
    if not sk and _sd and re.search(_sd['rx'], (r['d'] or '').strip()) and not (_sd.get('keep_rx') and re.search(_sd['keep_rx'], (r['d'] or '').strip())) and c.strip() not in _sd.get('keep_codes', []): sk = _sd['why']
    if not r['has']:
        if r['min'] > 0 and not r['syn'] and not sk: notsetup.append((ABBR.get(y, y), r['c'], r['d']))
        continue
    # Zero stockouts on A items (Max 11/10): on-hand alone must last until the open PO lands.
    # If it won't, borrow from a yard that's over max instead of waiting (board excluded: not worth the fuel).
    _risk = None
    if not r['need'] and not sk and not XIN.get((y, c.strip())) and c.strip() not in CONTAINER and (r.get('abc') == 'A' or cat(r) == 'steel') and (r['oo'] or 0) > 0 and (r['oh'] or 0) >= 0 and (r['dw'] or 0) > 0 and cat(r) != 'board':
        _days = (r['oh'] or 0) / (r['dw'] / 7)
        _lead = r.get('lm') or 14
        if _days < _lead:
            _gap = (r['dw'] / 7) * (_lead - _days) + (r['dw'] / 7) * 3   # cover to the PO plus 3 days' cushion
            _q = max(10, -(-int(_gap) // 10) * 10) if cat(r) == 'steel' else max(1, int(-(-_gap // 1)))
            _near = {'Glenwood Springs': ['Eagle', 'Grand Junction', 'Montrose', 'Durango'], 'Eagle': ['Glenwood Springs', 'Grand Junction', 'Montrose', 'Durango'], 'Grand Junction': ['Montrose', 'Glenwood Springs', 'Eagle', 'Durango'], 'Montrose': ['Grand Junction', 'Durango', 'Glenwood Springs', 'Eagle'], 'Durango': ['Montrose', 'Grand Junction', 'Glenwood Springs', 'Eagle']}.get(y, [])   # Durango last: a source for any yard only if absolutely needed (Max 12/7, replaces 12/1)
            for _ny in _near:   # nearest yard with enough over its max
                _x = IDX.get((_ny, c))
                if _x and _x['has'] and (_x['oh'] or 0) - (_x['max'] or 0) >= _q:
                    _risk = (_ny, _q, round(_days), _lead); break
            if _risk:
                r['need'] = True; r['buy'] = _q
    if not r['need'] or r['buy'] <= 0: continue
    if sk: skipped.append((y, c, sk)); continue
    _dw = (r['dwNet'] if r.get('role') == 'hub' else r['dw']) or 0
    _pos = (r['oh'] or 0) + (r['oo'] or 0)
    if not _risk and _dw > 0 and _pos / (_dw / 7) >= CFG.get('overstock_days', 9999):
        skipped.append((y, c, f"overstocked: {round(_pos / (_dw / 7))} days on hand + on order (Max 11/4: don't order)")); continue
    yc = CFG['yards'][y]; short = yc['short']; k = cat(r)
    _nh = CFG.get('not_hub', {}).get(c.strip())
    if _nh:   # not a hub item: each yard buys it direct with its own buyer (e.g. OKON with the masking order, Hugh 11/2 / Max 11/17)
        k = _nh['cat']; r['role'] = None

    def xfer_to(key, tabname, frm):
        q, bnote = box_qty(r, r['buy'])
        if r['c'].strip().upper() in CONTAINER and CFG.get('container_pallet') and (r['dw'] or 0) * 13 >= int(CFG['container_pallet']):   # container items move from the hub in full pallets when the yard sells a pallet in ~3 months; slower ones go loose (Max 11/17)
            _p = int(CFG['container_pallet']); _n = max(1, -(-int(r['buy']) // _p)); q = _n * _p
            bnote = f"{_n} pallet{'s' if _n > 1 else ''} of {_p} (container item: full pallets only)" + (f"; takes this yard to {int((r['oh'] or 0) + (r['oo'] or 0) + q)} vs max {int(r['max'] or 0)}" if (r['oh'] or 0) + (r['oo'] or 0) + q > (r['max'] or 0) * 1.5 else '')
        note, hoh = hubnote(r, q)
        L = line(r, q, '; '.join(x for x in [bnote, note] if x)); L['hub_oh'] = hoh
        if hoh is not None:
            _h = IDX.get((r['hubY'] if r.get('hubY') else GJ, r['c'].upper())) or {}
            _hoo = int(_h.get('oo') or 0)
            _hn = f'{frm} has {int(hoh)}' + (f', {_hoo} more on order at {frm} (check the PO before sending; it may already cover this yard)' if _hoo > 0 else '')
            L['note'] = '; '.join(x for x in [L['note'], _hn] if x)
        if r['c'].strip().upper() in CONTAINER and CFG.get('container_pallet') and (r['dw'] or 0) * 13 < int(CFG['container_pallet']):
            L['note'] = '; '.join(x for x in [L['note'], 'slow here: loose boxes up to max, not a full pallet (Max 11/17)'] if x)
        if L['hold']: tab(key, tabname)['check'].append(L); return
        tab(key, tabname)['xfer'][frm].append(L)
        XF.append((r, L, frm))
        out_key = {'GJ': 'Chris', 'Eagle': 'Aaliyah', 'Montrose': 'Misty'}.get(frm, 'HUGH')   # Montrose sends its extra steel (Misty 11/5, Max)
        sheets[out_key]['out'][f'{frm} -> {short}'].append(L)
    if _risk:
        _fy, _q, _d, _ld = _risk
        r['hubY'] = _fy
        _frm = ABBR.get(_fy, _fy)
        _b = yc['cats'].get(k) or yc['cats']['other']
        _before = len(XF)
        xfer_to(_b, f'{short} - {_b}', _frm)
        if len(XF) > _before:
            XF[-1][1]['note'] = '; '.join(x for x in [f"run-out risk: on hand covers {_d} days, open PO takes about {_ld}; borrow from {_frm} (over its max) so it doesn't stock out (A items Max 11/10; all stocked steel Max 11/12)", XF[-1][1]['note']] if x)
        continue
    src = CFG.get('source_from', {}).get(c)
    _sy = next((yy for yy in CFG['yards'] if yy == src or ABBR.get(yy) == src), None) if src else None
    _sr = IDX.get((_sy, c.upper())) if _sy else None
    if src and r.get('g') == 'Steel' and (not _sr or (_sr.get('oh') or 0) - (_sr.get('max') or 0) < 10):
        src = None   # steel source_from = overage only (Max 12/1): no overage at the source yard -> normal order at this yard
    if src and y != src and ABBR.get(y, y) != src:
        r['hubY'] = next((yy for yy in CFG['yards'] if yy == src or ABBR.get(yy) == src), r.get('hubY'))   # show the sending yard's stock, not GJ's
        b = yc['cats'].get(k) or yc['cats']['other']; xfer_to(b, f'{short} - {b}', src)
        continue
    sh = CFG.get('stucco_hub', {}).get(c)
    if sh:   # e.g. Plaster Weld / Weld Crete: Glenwood is the hub and Edwin buys (Max 11/3)
        if y == sh['hub']:
            b = sh['buyer']; po_add(tab(b, f'{short} - {b}'), line(r, r['buy']))
        else:
            r['hubY'] = sh['hub']; xfer_to('JEFF', f'{short} - Colorists', ABBR[sh['hub']])
        continue
    if k == 'stucco':
        if r['role'] == 'spoke': xfer_to('JEFF', f'{short} - Colorists', ABBR[r['hubY']])
        else: po_add(tab('JEFF', f'{short} - Colorists'), line(r, r['buy']))
        continue
    if k == 'hub':
        if r['role'] == 'spoke' and r['hub'] == 'Insulation' and y in CFG.get('insul_half_truck_yards', []):
            # Durango gets insulation on Kaleo's half trucks, not GJ transfers (Pablo 11/9, Kaleo 11/17)
            sheets['HUGH']['trucks'].setdefault(f'Johns Manville half truck into {short} (Kaleo builds it)', []).append(line(r, r['buy'], 'half truck from JM, not a GJ transfer'))
            continue
        if r['role'] == 'spoke':
            b = yc['cats']['xfer']
            if b == 'HUGH-GW': xfer_to('HUGH', 'Glenwood - Hugh + Kaleo', ABBR[r['hubY']])
            else: xfer_to(b, f'{short} - {b}', ABBR[r['hubY']])
            continue
        if y == GW and r['hub'] == 'Insulation':
            # Kaleo 11/2: use GJ's extra above GJ's max before calling a JM truck into Glenwood
            g = IDX.get((GJ, c)); extra = 0
            if g and g['has']: extra = max(0, int((g['oh'] or 0) - g['max']))
            send = min(r['buy'], extra); rest = r['buy'] - send
            # Max 11/5: count GJ's open POs too. Stock already on order into GJ above its max covers Glenwood before any new JM order.
            inc = 0
            if g and g['has']: inc = max(0, int((g['oh'] or 0) + (g['oo'] or 0) - g['max'])) - extra
            inc -= sum(int(x.get('buy') or 0) for x in R if x['c'].upper() == c and x['y'] not in (GJ, GW) and x.get('need') and x.get('hubY') == GJ)  # other yards GJ already supplies come first
            cov = min(rest, max(0, inc)); rest -= cov
            if cov > 0:
                L = line(r, cov, f"from GJ's open PO: GJ has {int(g['oo'] or 0)} on order, {inc} over its max once it lands; send when it arrives"); L['hub_oh'] = g['oh']
                tab('HUGH', 'Glenwood - Hugh + Kaleo')['xfer']['GJ (GJ is over its max)'].append(L)
                sheets['Chris']['out']['GJ -> Glenwood (GJ over max)'].append(L)
                XF.append((r, L, 'GJ'))
            if send > 0:
                L = line(r, send, f'GJ has {extra} over its max'); L['hub_oh'] = g['oh']
                tab('HUGH', 'Glenwood - Hugh + Kaleo')['xfer']['GJ (GJ is over its max)'].append(L)
                sheets['Chris']['out']['GJ -> Glenwood (GJ over max)'].append(L)
            if rest > 0:
                tn = truck(r)
                if tn and 'Johns Manville' in tn and CFG.get('glenwood_jm_via_gj', True):
                    sheets['HUGH']['trucks'].setdefault('Johns Manville into GJ', []).append(line(r, rest, 'for Glenwood - GJ has no extra'))
                elif tn: sheets['HUGH']['trucks'].setdefault(tn, []).append(line(r, rest))
                else: tab('HUGH', 'Glenwood - Hugh + Kaleo')['po'][vendor(r['s'])].append(line(r, rest))
            continue
        tn = truck(r)
        if tn: sheets['HUGH']['trucks'].setdefault(tn, []).append(line(r, r['buy']))
        else:
            tname = f"{ABBR.get(y,y)} - Hugh + {'Kaleo' if r['hub']=='Insulation' else 'Max'}"
            tab('HUGH', tname)['po'][vendor(r['s'])].append(line(r, r['buy']))
        continue
    if c in CONTAINER:
        if y == GJ: sheets['Chris']['trucks'].setdefault('Prime Source import container (big screw boxes) into GJ', []).append(line(r, r['buy']))
        else:
            b = yc['cats']['fast']; xfer_to(b, f'{short} - {b}', 'GJ')
        continue
    if 'BALCO' in (r['s'] or '').upper():
        if y == GJ: sheets['Chris']['trucks'].setdefault('Balco firestop (Metacaulk) into GJ', []).append(line(r, r['buy']))
        else:
            b = yc['cats']['seal']; xfer_to(b, f'{short} - {b}', 'GJ')
        continue
    b = CFG.get('overrides', {}).get(y, {}).get(c)
    if not b:
        for _v, _b in CFG.get('vendor_buyer', {}).get(y, {}).items():
            if _v in (r['s'] or '').upper(): b = _b; break
    b = b or yc['cats'][k]
    if k == 'steel':
        q, sn = steel10(r); po_add(tab(b, f'{short} - {b}'), line(r, q, sn)); continue
    po_add(tab(b, f'{short} - {b}'), line(r, r['buy']))

# make sure Hub truck tab appears in Chris + Hugh when present

# ---------- hub covers its yards' transfers (Hugh 11/4) ----------
# A transfer the hub can't fill has to be on the hub's own order, marked for the yard that needs it.
HUBY = {v: k for k, v in ABBR.items()}
def find_hub_line(hy, c):
    for key, sh in sheets.items():
        for t in sh['tabs'].values():
            for Ls in t['po'].values():
                for L in Ls:
                    if L['y'] == hy and L['item'].upper() == c: return L
        for Ls in sh['trucks'].values():
            for L in Ls:
                if L['y'] == hy and L['item'].upper() == c: return L
    return None
def hub_tab(h):
    hy = h['y']; short = CFG['yards'][hy]['short']; k = cat(h)
    if CFG.get('stucco_hub', {}).get(h['c'].upper()) or k == 'stucco': return tab('JEFF', f'{short} - Colorists')
    if k == 'hub': return tab('HUGH', f"{ABBR.get(hy, hy)} - Hugh + {'Kaleo' if h['hub'] == 'Insulation' else 'Max'}")
    b = CFG.get('overrides', {}).get(hy, {}).get(h['c'].upper()) or CFG['yards'][hy]['cats'][k]
    return tab(b, f'{short} - {b}')
# Hugh 11/4 (2nd note): if the transfers would take the hub below its own min, the hub orders
# enough to cover the transfers AND get back to its max.
groups = collections.OrderedDict()
for r, L, frm in XF:
    hy = HUBY.get(frm) or r.get('hubY') or GJ
    c = r['c'].upper(); h = IDX.get((hy, c))
    if not h or not h['has']:
        notsetup.append((ABBR.get(hy, hy), r['c'], (r['d'] or '') + f" (needed to send to {ABBR.get(r['y'], r['y'])})")); continue
    hsk = CFG['skip'].get(hy, {}).get(c) or CFG.get('skip_all', {}).get(c)
    if hsk:
        L['note'] = '; '.join(x for x in [L['note'], f"{ABBR.get(hy, hy)} is holding off: {hsk}"] if x); continue
    groups.setdefault((hy, c), (h, []))[1].append((r, L))
for (hy, c), (h, items) in groups.items():
    T = sum(L['qty'] for _, L in items)
    # stock already being sent INTO the hub (e.g. GJ's extra going to Glenwood) counts as coming
    inb = sum(L2['qty'] for sh2 in sheets.values() for Ls2 in sh2['out'].values() for L2 in Ls2
              if L2['y'] == hy and L2['item'].upper() == c)
    P = max(0, h['oh'] or 0) + (h['oo'] or 0) + inb
    m, M = (h['min'] or 0), (h['max'] or 0)
    if P - T > m: continue                      # hub stays above its min after sending
    if hy == 'Montrose' and c in {k.upper() for k in CFG.get('source_from', {})}: continue   # Montrose is an overage source, never buys to cover other yards (Max 12/1)
    HL = find_hub_line(hy, c)
    B = HL['qty'] if HL else 0
    target = max(B, M - P + T, T - P)
    add = int(round(target - B))
    if add <= 0: continue
    who = ', '.join(f"{L['qty']} {ABBR.get(r['y'], CFG['yards'][r['y']]['short'])}" for r, L in items)
    msg = f"+{add} so {ABBR.get(hy, hy)} can send {who} and stay at its min/max"
    if HL:
        HL['qty'] += add; HL['amt'] = round(HL['qty'] * (h['uc'] or 0))
        HL['note'] = '; '.join(x for x in [HL['note'], msg] if x)
    else:
        NL = line(h, add, f"{ABBR.get(hy, hy)} sends {who}; this keeps it at its min/max")
        tn = truck(h) if cat(h) == 'hub' else None
        if tn and hy == GW and 'Johns Manville' in tn and CFG.get('glenwood_jm_via_gj', True): tn = 'Johns Manville into GJ'
        if tn: sheets['HUGH']['trucks'].setdefault(tn, []).append(NL)
        else: po_add(hub_tab(h), NL)
    for _, L in items:
        L['note'] = '; '.join(x for x in [L['note'], f"on the {ABBR.get(hy, hy)} order"] if x)

# ---------- pack / pallet rounding on PO lines (Hugh 11/2) ----------
CASERX = re.compile(r'\(?(\d+)\s*/\s*(cs|case)\b', re.I)
def repack(L, q, note):
    r = IDX[(L['y'], L['item'].upper())]; uc = r['uc'] or 0
    L['qty'] = int(q); L['amt'] = round(q * uc)
    L['note'] = '; '.join(x for x in [L['note'], note] if x)
for key, sh in sheets.items():
    for t in sh['tabs'].values():
        for v, Ls in t['po'].items():
            for L in Ls:
                r = IDX[(L['y'], L['item'].upper())]
                pp = CFG.get('po_pack', {}).get(L['item'].upper())
                if not pp:
                    for px in CFG.get('pack_rx', []):
                        if re.search(px['desc_rx'], L['desc'] or '', re.I) and not re.search(px.get('exclude_rx', '^$'), L['desc'] or '', re.I):
                            pp = [px['pack'], px['unit']]; break
                if not pp and not r.get('pk'):
                    m = CASERX.search(L['desc'] or '')
                    if m and int(m.group(1)) > 1: pp = [int(m.group(1)), 'case']
                if pp and L['qty'] % pp[0]:
                    n = -(-L['qty'] // pp[0]); repack(L, n * pp[0], f"{n} {pp[1]}{'s' if n > 1 else ''} of {pp[0]}"); L['pack'] = pp[0]
        # USG grid: nearest full pallet, at least one (Max 11/3)
        for v, Ls in t['po'].items():
            for L in Ls:
                pn = CFG.get('po_pallet_nearest', {}).get(L['item'].upper())
                if pn and L['qty'] > 0:
                    n = max(1, int(L['qty'] / pn[0] + 0.5)); q = n * pn[0]
                    if q != L['qty']: repack(L, q, f"{n} pallet{'s' if n > 1 else ''} of {pn[1]} ctn (was {L['qty']})")
                    L['pack'] = pn[0]
        # mixed-pallet groups: round the group total up to whole pallets on the top seller
        for g in CFG.get('pallet_groups', []):
            rx = re.compile(g['codes']); ex = re.compile(g.get('exclude', '^$'), re.I)
            mem = [L for Ls in t['po'].values() for L in Ls if rx.match(L['item'].upper()) and not ex.search(L['desc'] or '')]
            if not mem: continue
            tot = sum(L['qty'] for L in mem); per = g['per']; n = -(-tot // per); add = n * per - tot
            top = max(mem, key=lambda L: (IDX[(L['y'], L['item'].upper())]['dw'] or 0))
            if add: repack(top, top['qty'] + add, f"+{add} to fill pallet {n} of {g['name']} ({per}/pallet)")
            t.setdefault('gnotes', []).append(f"{g['name']}: {tot + add} total = {n} full pallet{'s' if n > 1 else ''} of {per}{' (topped up on ' + top['item'] + ')' if add else ''}.")

# hub-truck lines: cartons, and USG grid to the nearest pallet (Max 11/3)
for key, sh in sheets.items():
    for tn, Ls in sh.get('trucks', {}).items():
        for L in Ls:
            if L['qty'] <= 0: continue
            pn = CFG.get('po_pallet_nearest', {}).get(L['item'].upper())
            if pn:
                n = max(1, int(L['qty'] / pn[0] + 0.5)); q = n * pn[0]
                if q != L['qty']: repack(L, q, f"{n} pallet{'s' if n > 1 else ''} of {pn[1]} ctn (was {L['qty']})")
                L['pack'] = pn[0]; continue
            pp = CFG.get('po_pack', {}).get(L['item'].upper()) or ([CFG['box'][L['item'].upper()][0], 'ctn'] if L['item'].upper() in CFG.get('box', {}) else None)
            if pp and L['qty'] % pp[0]:
                n = -(-L['qty'] // pp[0]); repack(L, n * pp[0], f"{n} {pp[1]} of {pp[0]}"); L['pack'] = pp[0]

# ---------- xlsx ----------
HDR = ['Item', 'Description', 'Seller', 'On hand', 'On order', 'Min', 'Max', 'Days left', 'Order', 'Pack', 'Note', 'Line $', 'Ordered']
XHDR = ['Item', 'Description', 'Seller', 'Yard on hand', 'Yard on order', 'Yard min', 'Yard max', 'Days left', 'Send', 'Hub on hand', 'Note', 'Line $', 'Sent']
B = Font(bold=True); BW = Font(bold=True, color='FFFFFF')
F_HDR = PatternFill('solid', fgColor='1F3A5F'); F_V = PatternFill('solid', fgColor='DCE6F1'); F_X = PatternFill('solid', fgColor='FCE4D6'); F_T = PatternFill('solid', fgColor='E2EFDA')
WID = [16, 46, 9, 9, 9, 8, 8, 9, 8, 7, 34, 10, 9]
def dkey(L): return (L['days'] if isinstance(L['days'], int) else 10**6)
def money(n): return f'${n:,.0f}'

def put_header(ws, hdr):
    ws.append(hdr)
    for cl in ws[ws.max_row]: cl.font = BW; cl.fill = F_HDR
    for i, w in enumerate(WID, 1): ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = 'A2'
def put_band(ws, text, fill):
    ws.append([text]); row = ws.max_row
    for i in range(1, 14): ws.cell(row, i).fill = fill
    ws.cell(row, 1).font = B
def put_line(ws, L, xfer=False):
    ws.append([L['item'], L['desc'], L['seller'], L['oh'], L['oo'], L['min'], L['max'], L['days'], L['qty'],
               '' if xfer else L['pack'], L['note'] if not xfer else L['note'], L['amt'], ''])


def summarize(t):
    po = sum(len(v) for v in t['po'].values()); dol = sum(L['amt'] for v in t['po'].values() for L in v)
    xf = sum(len(v) for v in t['xfer'].values()); return po, dol, xf

def write_tab(ws, t):
    put_header(ws, HDR)
    vs = sorted(t['po'].items(), key=lambda kv: (kv[0].startswith('No supplier'), -sum(L['amt'] for L in kv[1])))
    for v, Ls in vs:
        put_band(ws, f"Order from {v}  -  {len(Ls)} lines, {money(sum(L['amt'] for L in Ls))}" + vnote(t, v, ' | '), F_V)
        for L in sorted(Ls, key=dkey): put_line(ws, L)
    for gn in t.get('gnotes', []): put_band(ws, gn, F_T)
    for frm, Ls in t['xfer'].items():
        put_band(ws, f"{xfer_head(t, frm)}  -  {len(Ls)} lines (not a PO). {FROMNAME.get(frm, frm).split(' (')[0]} ships it.", F_X)
        for L in sorted(Ls, key=dkey): put_line(ws, L, True)
    if t['check']:
        put_band(ws, f"Check before ordering  -  {len(t['check'])} lines, left out of the totals", PatternFill('solid', fgColor='FFF2CC'))
        for L in t['check']: put_line(ws, L)

def write_trucks(ws, trucks):
    for tn in trucks:
        for L in trucks[tn]:
            if L['hold']: pass
    put_header(ws, HDR)
    for tn, Ls in trucks.items():
        put_band(ws, f"{tn}  -  DUE: {len(Ls)} lines at or below min, {money(sum(L['amt'] for L in Ls))}", F_T)
        for L in sorted(Ls, key=dkey): put_line(ws, L)

def write_out(ws, out):
    put_header(ws, XHDR)
    for k, Ls in sorted(out.items()):
        put_band(ws, f"{k}  -  {len(Ls)} lines", F_X)
        for L in sorted(Ls, key=dkey):
            put_line(ws, L, True); ws.cell(ws.max_row, 10).value = L.get('hub_oh')

WHAT = ['A suggested stock order for your tab, built this morning from BisTrack on-hand and on-order.',
        'Min and Max come from the replenishment planner (sell rate, lead time and pack size), not from BisTrack, until Hugh loads the new min/max into BisTrack.',
        'Nothing has been ordered. You review it and place the POs (or transfer requests) the way you normally do.']
HOW = ['1. Open your tab. Lines are grouped by vendor, with the vendor total in the header row.',
       '2. "Order" is the suggested quantity, already rounded to the pack (board in bunks, steel in full or half bunks, cases, pails).',
       '3. "Days left" is how long current stock lasts at the recent sell rate. Lowest first is most urgent.',
       '4. "Ask GJ / Glenwood to send" sections are transfers from the hub, not POs. Request them from the hub.',
       '5. Change anything that looks wrong. You know the yard. Just tell us what you changed and why.']

def start_here(ws, who, sh):
    ws.column_dimensions['B'].width = 46
    for col in 'CDE': ws.column_dimensions[col].width = 16
    ws.append(['', f'Suggested stock order - {who} - {day}']); ws['B1'].font = Font(bold=True, size=14)
    ws.append(['', 'Tab', 'Vendor lines', 'Vendor $', 'Ask hub to send'])
    for cl in ws[2][1:]: cl.font = B
    for name, t in sh['tabs'].items():
        po, dol, xf = summarize(t); ws.append(['', name, po, dol, xf])
    for tn, Ls in sh['trucks'].items(): ws.append(['', tn, 'due', sum(L['amt'] for L in Ls), f'{len(Ls)} lines'])
    if sh['out']: ws.append(['', 'Transfers out (see tab)'])
    for title, rows in [('What this is', WHAT), ('How to use it', HOW),
                        ('Not on this sheet', ['Special orders (zz_SO) and steel packages. Keep handling those like you do now.']),
                        ('If something looks off', ['Reply to the email this came with. A quick note is fine ("12SB8: we only sell 5 a month, a bunk is too many").',
                                                    'Every reply gets fed back in so the next sheet is better. If one item is eating your time, skip it and flag it.'])]:
        ws.append([]); ws.append(['', title]); ws.cell(ws.max_row, 2).font = B
        for t in rows: ws.append(['', t])

PEOPLE = CFG['people']
def label(key):
    if key == 'HUGH': return 'Hugh', 'Order-Sheet_Hub-Trucks_Hugh'
    if key == 'JEFF': return 'Colorists', 'Order-Sheet_Stucco-Plaster_Colorists'
    yard = next(n.split(' - ')[0] for n in sheets[key]['tabs']) if sheets[key]['tabs'] else 'GJ'
    return key, f'Order-Sheet_{yard}_{key}'

# ---------- clean-ups (Kaleo 11/17) ----------
# a) one line per item per transfer list: merge duplicates (e.g. U4924 from GJ's extra on hand + from GJ's open PO)
for key, sh in sheets.items():
    for t in sh['tabs'].values():
        for frm, Ls in t['xfer'].items():
            m = {}
            for L in Ls:
                k2 = L['item'].upper()
                if k2 in m:
                    P = m[k2]; P['qty'] += L['qty']; P['amt'] += L['amt']
                    P['note'] = '; '.join(x for x in [P['note'], f"plus {L['qty']}: " + (L['note'] or '')] if x)
                else: m[k2] = L
            t['xfer'][frm] = list(m.values())
# b) truck sections: say whose stock a line is when it isn't the hub's own (Glenwood JM rows sit in "Johns Manville into GJ")
for key, sh in sheets.items():
    for tn, Ls in sh.get('trucks', {}).items():
        for L in Ls:
            if L.get('y') and L['y'] != GJ and ' into GJ' in tn and not L['desc'].startswith('FOR '):
                L['desc'] = f"FOR {ABBR.get(L['y'], CFG['yards'][L['y']]['short']).upper()} (its on hand/min/max): " + L['desc']

# ---------- truck weight for vendors that ship by the truckload (Edwin 11/4) ----------
WT = CFG.get('weights_lb', {})
for key, sh in sheets.items():
    for t in sh['tabs'].values():
        for v, Ls in t['po'].items():
            for vk, cfgv in CFG.get('vendor_truck_lb', {}).items():
                if vk not in v.upper(): continue
                if cfgv.get('tab') and not re.search(cfgv['tab'], t.get('name', '')): continue
                known = [L for L in Ls if WT.get(L['item'].upper())]
                lb = sum(L['qty'] * WT[L['item'].upper()] for L in known)
                gap = cfgv['lb'] - lb
                fw = WT.get(cfgv.get('fill_with', ''), 0); fp = (CFG['po_pack'].get(cfgv.get('fill_with', ''), [0])[0]) or 0
                msg = f"truck so far about {int(round(lb, -2)):,} lb of {cfgv['lb']:,}"
                if gap > 0 and fw and fp:
                    # only suggest filler the yard can actually use (Max 11/17: no impractical suggestions)
                    _short = t.get('name', '').split(' - ')[0].strip(); _yy = next((yy for yy, ab in ABBR.items() if ab == _short or yy == _short), None)
                    _fr = IDX.get((_yy, cfgv['fill_with'].upper())) if _yy else None
                    _ord = sum(L['qty'] for L in Ls if L['item'].upper() == cfgv['fill_with'].upper())
                    _room = int(((_fr['max'] or 0) - (_fr['oh'] or 0) - (_fr['oo'] or 0) - _ord) // fp) if _fr and _fr.get('has') else 0
                    _need = int(-(-gap // (fw * fp)))
                    msg += f"; about {int(round(gap, -2)):,} lb short of a full truck"
                    if _room >= _need: msg += f" (about {_need} pallets of {cfgv['fill_with']} would fill it and stay under max)"
                    elif _room > 0: msg += f" (up to {_room} pallets of {cfgv['fill_with']} fit under max; hold the rest until the next truck builds)"
                    else: msg += f"; hold these lines until enough builds for a full truck ({cfgv['fill_with']} is already at max here)"
                elif gap <= 0: msg += "; over a full truck, trim or split"
                if len(known) < len(Ls): msg += f"; weight unknown for {len(Ls) - len(known)} small line(s)"
                t.setdefault('vextra', {})[v] = msg

# ---------- JM truck fill from the JM Load Builder (Max 12/7) ----------
JMTL = CFG.get('jm_tl', {})
def jm_fill(Ls):
    """% of a full JM truck (100%) these lines take, plus codes with no load factor."""
    pct = 0.0; miss = []
    for L in Ls:
        f = JMTL.get(L['item'].upper())
        if f: pct += L['qty'] * f[0]
        else: miss.append(L['item'])
    return pct, miss
def jm_msg(tn, Ls):
    pct, miss = jm_fill(Ls)
    half = 'half truck' in tn
    goal = 50 if half else 100
    m = f"about {pct:.0f}% of a {'half ' if half else ''}JM truck ({goal}% fills it)"
    if pct < goal: m += f"; {goal - pct:.0f}% short, so build it up with other lines that are near min or hold until it fills"
    elif pct > goal + 2: m += "; over a full truck, trim or split"
    mto = [L['item'] for L in Ls if (JMTL.get(L['item'].upper()) or [0, 0, '', ''])[3] == 'M']
    if mto: m += f"; made to order (full-truck minimum): {', '.join(mto)}"
    if miss: m += f"; no JM load factor for {', '.join(miss)}"
    return m
JMNOTE = {}
for key, sh in sheets.items():
    for tn, Ls in sh.get('trucks', {}).items():
        if 'Johns Manville' in tn: JMNOTE[(key, tn)] = jm_msg(tn, Ls)

files = {}
for key, sh in sheets.items():
    if not sh['tabs'] and not sh['trucks'] and not sh['out']: continue
    who, base = label(key)
    wb = Workbook(); ws = wb.active; ws.title = 'Start here'; start_here(ws, who, sh)
    for name, t in sh['tabs'].items(): write_tab(wb.create_sheet(name[:31]), t)
    if sh['trucks']: write_trucks(wb.create_sheet('Hub trucks'), sh['trucks'])
    if sh['out']: write_out(wb.create_sheet({'Chris': 'GJ transfers out', 'Aaliyah': 'Eagle transfers out'}.get(key, 'Glenwood transfers out')), sh['out'])
    if key == 'HUGH' and notsetup:
        ws2 = wb.create_sheet('Stocked flag off in BisTrack'); ws2.append(['Yard', 'Item', 'Description'])
        for cl in ws2[1]: cl.font = B
        for x in sorted(notsetup): ws2.append(list(x))
        ws2.column_dimensions['B'].width = 18; ws2.column_dimensions['C'].width = 60
    fn = f'{base}_{day}_v1.xlsx'; wb.save(f'{outdir}/{fn}'); files[key] = fn

# ---------- email drafts ----------
E = lambda s: html.escape(s, quote=False)
def tbl(Ls, xfer=False):
    h = ['Item', 'Description', 'On hand', 'On order', 'Min', 'Max', 'Days left', 'Send' if xfer else 'Order', 'Line $'] + (['Note'] if any(L['note'] for L in Ls) else [])
    s = '<table><tr>' + ''.join(f'<td><b>{x}</b></td>' for x in h) + '</tr>'
    for L in sorted(Ls, key=dkey):
        cells = [L['item'], L['desc'], L['oh'], L['oo'], L['min'], L['max'], L['days'], L['qty'], money(L['amt'])] + ([L['note']] if len(h) == 10 else [])
        s += '<tr>' + ''.join(f'<td>{E(str(x if x is not None else ""))}</td>' for x in cells) + '</tr>'
    return s + '</table>'
def tab_html(t):
    s = ''
    for v, Ls in sorted(t['po'].items(), key=lambda kv: (kv[0].startswith('No supplier'), -sum(L['amt'] for L in kv[1]))):
        s += f"<p><b>Order from {E(v)}</b> - {len(Ls)} line{'s' if len(Ls)!=1 else ''}, {money(sum(L['amt'] for L in Ls))}{E(vnote(t, v, '. '))}</p>" + tbl(Ls)
    for gn in t.get('gnotes', []): s += f"<p><i>{E(gn)}</i></p>"
    for frm, Ls in t['xfer'].items():
        s += f"<p><b>{E(xfer_head(t, frm))}</b> - {len(Ls)} line{'s' if len(Ls)!=1 else ''} (not a PO). {E(FROMNAME.get(frm, frm).split(' (')[0])} ships it; set up the transfer from that yard. Quantities are in BisTrack units; the note shows the boxes.</p>" + tbl(Ls, True)
    if t['check']:
        s += f"<p><b>Check before ordering</b> - {len(t['check'])} line{'s' if len(t['check'])!=1 else ''}, left out of the totals. The quantity looks off against what we sell, most likely a unit-of-measure mix-up.</p>" + tbl(t['check'])
    return s
def vend_summary(t):
    vs = sorted(t['po'].items(), key=lambda kv: -sum(L['amt'] for L in kv[1]))
    parts = [f"{shortv(v)} ({len(Ls)} line{'s' if len(Ls)!=1 else ''})" for v, Ls in vs if not v.startswith('No supplier')]
    ns = t['po'].get('No supplier set in BisTrack', [])
    if ns: parts.append(f"{len(ns)} line{'s' if len(ns)!=1 else ''} with no supplier set in BisTrack")
    return ', '.join(parts)
def shortv(v): return re.sub(r'\s*(#\s*\d+|\(\d+\)|/\s*Ad\s*Trustee|/Adtrustee)\s*$', '', v, flags=re.I).replace(' Company', '').replace(', Inc.', '').replace(' Inc.', '')

INTRO_UPDATE = ("<p>This replaces the sheet I sent yesterday. Min and max on this one come from the replenishment planner instead of BisTrack, "
                "so some quantities changed and you'll see a few items that BisTrack had no min/max for. From here on you'll get one of these every weekday morning.</p>")
WHAT_P = ("<p><b>What it is</b><br />Every Monday I pull on-hand and on-order for every stock item at your yard out of BisTrack. "
          "Min and max come from the replenishment planner (how fast it sells, lead time, and how we buy it) until Hugh loads the new min/max into BisTrack. "
          "This lists what's at or below min, with a suggested quantity already rounded to how we buy it: board by the bunk, steel in full or half bunks, screws and sealant by the case. "
          "Nothing has been ordered. You still place the POs.</p>")
WHY_P = ("<p><b>Why you're getting it</b><br />Right now everyone builds stock orders their own way, and things get missed or double ordered. "
         "This gives every buyer the same starting point every day, so you spend a few minutes checking a list instead of building the order from scratch. "
         "Special orders (zz_SO) and steel packages aren't on here. Keep handling those like you do now.</p>")
HOW_P = ("<p><b>How to use it</b><br />Lines are grouped by vendor with the vendor total on the header row. \"Days left\" shows what runs out first. "
         "\"Ask GJ to send\" lines are transfers from the hub, not POs.</p>")
ASK_P = "<p><b>This is just a suggested order.</b> Please check your inventory on the items we're suggesting you order. These suggestions are based on sales history, manufacturer lead times and the transfers available from other yards. We're still learning, though, and we want you to order what you think is best in light of these suggestions. If you disagree with something or notice anything that seems off, flag it and reply directly to this email with your added context. That helps the system learn from you and order better in the future.</p>"  # Max 11/4 wording
def FEED(ex): return ("<p><b>How to send feedback</b><br />Reply to this email, even if it's one line. Item number, what you'd change and why is perfect, for example: "
                      f"\"{E(ex)}\" If the sheet was right, a quick \"looked good\" helps too. "
                      "I read every reply, and what you tell me goes into the planner so the next sheets get closer to how you buy. "
                      "If you have a question about whether to place something, ask your manager. If one item is eating up your time, skip it and flag it.</p><p>Thanks!</p>")
def example(lines):
    if not lines: return '12SB8, we sell 5 a month, a full bunk is too much.'
    big = [L for L in lines if L['qty'] >= 4] or lines
    L = max(big, key=lambda L: L['amt'])
    return f"{L['item']}, we only go through about half that, so order {max(1, L['qty']//2)} instead."

drafts = []
pre = 'Updated: your' if UPDATE else 'Your'
for key, sh in sheets.items():
    if key in ('HUGH', 'JEFF', 'Max') or key not in files: continue   # Max gets his steel sheet, no email to himself
    p = PEOPLE[key]; tabs = sh['tabs']
    allL = [L for t in tabs.values() for v in t['po'].values() for L in v]
    tname = next(iter(tabs)) if tabs else f'GJ - {key}'
    body = f"<p>Hi {key},</p><p>Here's your suggested stock order for {DAYNAME}, {MD}.</p>" + (INTRO_UPDATE if UPDATE else '') + ASK_P + WHAT_P + WHY_P
    body += '<p><b>Your list today</b></p><ul>'
    for name, t in tabs.items():
        po, dol, xf = summarize(t)
        if po: body += f"<li><b>{E(name)}:</b> {po} line{'s' if po!=1 else ''}, about {money(round(dol,-2))}: {E(vend_summary(t))}" + (f". Plus {xf} to ask the hub to send." if xf else '.') + '</li>'
        else: body += f"<li><b>{E(name)}:</b> nothing to order direct today. {xf} line{'s' if xf!=1 else ''} to ask the hub to send.</li>"

    for tn, Ls in sh['trucks'].items():
        body += f"<li><b>{E(tn)}:</b> due, {len(Ls)} lines at or below min, about {money(round(sum(L['amt'] for L in Ls),-2))}. Talk to me before you place this one.</li>"
    if sh['out']:
        body += f"<li><b>{'GJ' if key == 'Chris' else 'Eagle'} transfers out:</b> " + ', '.join(f"{k.split('-> ')[1]} {len(v)} lines" for k, v in sorted(sh['out'].items())) + '. Lines marked "hub short" are where GJ doesn\'t have enough to send.</li>'
    body += '</ul>' + HOW_P
    for name, t in tabs.items(): body += f'<p><b>{E(name)}</b></p>' + tab_html(t)
    for tn, Ls in sh['trucks'].items(): body += f'<p><b>{E(tn)}</b></p>' + tbl(Ls)
    for k, Ls in sorted(sh['out'].items()): body += f'<p><b>{E(k)}</b></p>' + tbl(Ls, True)
    body += FEED(example(allL or [L for t in tabs.values() for v in t['xfer'].values() for L in v]))
    yard = tname.split(' - ')[0]
    drafts.append(dict(key=key, to=[p['email']], cc=[], subject=f"{pre} suggested stock order for {DAYNAME} {MD} ({yard} - {key})", html=body, file=files[key],
                       lines=len(allL), dollars=sum(L['amt'] for L in allL)))

# Hub (Hugh + Kaleo)
if 'HUGH' in files:
    sh = sheets['HUGH']
    body = f"<p>Hugh, Kaleo,</p><p>Here's the hub order sheet for {DAYNAME}, {MD}. Same idea as the yard sheets: on-hand and on-order from BisTrack this morning, min/max from the planner, quantities rounded to the pack, nothing ordered.</p>" + ASK_P
    if UPDATE: body += "<p>This replaces yesterday's. Min/max now come from the planner, and the Glenwood insulation now uses GJ's extra above GJ's max before anything goes on a JM truck (Kaleo's point). Whatever GJ can't cover rides the next JM truck into GJ.</p>"
    body += "<p><b>What's in it</b></p><ul>"
    for tn, Ls in sh['trucks'].items():
        body += f"<li><b>{E(tn)}:</b> due, {len(Ls)} lines at or below min, about {money(round(sum(L['amt'] for L in Ls),-2))}" + (f"; {E(JMNOTE[('HUGH', tn)])}" if ('HUGH', tn) in JMNOTE else '') + ".</li>"
    for name, t in sh['tabs'].items():
        po, dol, xf = summarize(t)
        body += f"<li><b>{E(name)}:</b> {po} PO lines, about {money(round(dol,-2))}" + (f"; {xf} to ask GJ to send" if xf else '') + '.</li>'
    if sh['out']: body += '<li><b>Glenwood transfers out:</b> ' + ', '.join(f"{k.split('-> ')[1]} {len(v)} lines" for k, v in sorted(sh['out'].items())) + '.</li>'
    if notsetup: body += f"<li><b>Stocked flag off in BisTrack:</b> {len(notsetup)} items the planner says to stock at a yard where BisTrack has the item set to Stocked = No, so it gets no min/max and doesn\'t show on the sheets (list in the spreadsheet).</li>"
    body += "</ul><p>JM truck fill comes from JM's Load Builder: every item takes a set share of a truck, and a full truck is 100%. JM can still drop-ship direct to a yard. Other vendors' truck fill isn't on this version yet, so check those by weight or count before placing.</p>"
    for tn, Ls in sh['trucks'].items(): body += f'<p><b>{E(tn)}</b></p>' + tbl(Ls)
    for name, t in sh['tabs'].items(): body += f'<p><b>{E(name)}</b></p>' + tab_html(t)
    for k, Ls in sorted(sh['out'].items()): body += f'<p><b>{E(k)}</b></p>' + tbl(Ls, True)
    body += "<p><b>Feedback matters most.</b> You two know the trucks, the vendors and what's coming that the numbers can't see. Reply with anything that's off (item, what you'd change, why), or anything you ordered that isn't on here. I put every reply into the planner, so the next sheet reflects it.</p><p>Thanks!</p>"
    drafts.append(dict(key='HUGH', to=CFG['hub']['to'], cc=CFG['hub']['cc'], subject=f"{'Updated: hub' if UPDATE else 'Hub'} truck order sheet for {DAYNAME} {MD} (Hugh + Kaleo)", html=body, file=files['HUGH'],
                       lines=sum(len(v) for v in sh['trucks'].values()) + sum(summarize(t)[0] for t in sh['tabs'].values()),
                       dollars=sum(L['amt'] for v in sh['trucks'].values() for L in v) + sum(summarize(t)[1] for t in sh['tabs'].values())))
# Stucco (colorists; Jeff left 11/23)
if 'JEFF' in files:
    sh = sheets['JEFF']
    body = f"<p>Colorists,</p><p>Here's the stucco and plaster order for {DAYNAME}, {MD}: every yard, GJ as the hub. On-hand and on-order from BisTrack this morning, min/max from the planner, nothing ordered.</p>" + ASK_P
    body += "<p>GJ tab is the POs. The other yards' tabs are what to send out of GJ, except casing beads, corner aids and expansion joints, which each yard stocks and orders direct. STI and Balco firestop stay with Chris and me; other sealants stay with each yard's buyer.</p><ul>"
    for name, t in sh['tabs'].items():
        po, dol, xf = summarize(t)
        body += f"<li><b>{E(name)}:</b> {po} PO lines, about {money(round(dol,-2))}" + (f"; {xf} to send from GJ" if xf else '') + '.</li>'
    body += '</ul>'
    for name, t in sh['tabs'].items(): body += f'<p><b>{E(name)}</b></p>' + tab_html(t)
    body += "<p><b>Feedback matters most.</b> You know the jobs, colors and products the numbers can't see. Reply with anything that's off (item, what you'd change, why), or anything you ordered that isn't on here. I put every reply into the planner, so the next sheet reflects it.</p><p>Thanks!</p>"
    drafts.append(dict(key='JEFF', to=CFG['stucco']['to'], cc=CFG['stucco']['cc'], subject=f"{'Updated: stucco' if UPDATE else 'Stucco'} and plaster order for {DAYNAME} {MD} (colorists)", html=body, file=files['JEFF'],
                       lines=sum(summarize(t)[0] for t in sh['tabs'].values()), dollars=sum(summarize(t)[1] for t in sh['tabs'].values())))

json.dump(drafts, open(f'{outdir}/drafts.json', 'w'), indent=1)
json.dump({'skipped': skipped, 'notsetup': len(notsetup)}, open(f'{outdir}/notes.json', 'w'))
for d in drafts: print(f"{d['key']:8} {d['lines']:4} lines ${d['dollars']:>9,.0f}  html {len(d['html']):>7}  {d['file']}  -> {', '.join(d['to'])}")
print('skipped', skipped, 'not set up', len(notsetup))
