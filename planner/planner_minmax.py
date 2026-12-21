"""The Replenishment Planner's own min/max, rebuilt from the live planner page.

RULES.md 1.6: "Min/max comes from the planner (and buyers.json overrides), not
BisTrack". The planner is Max's single page (planner.html). Its script holds
the engine (constants, the pack pass, the GJ hub network-demand pass, ABC per
yard, the default settings S and calc(r)); its data block holds the rows.
original/calc.js runs that page headlessly with localStorage cleared and only
stock/ documents supplied, so every setting is the page default (S), no pack
is set by hand (config/packs absent), no lead-time override (S.ovr) and no
hand-set safety stock (S.ssItem). original/RULES.md 2.7: despike.py runs
before calc.js.

This module is a port of that engine section (page script lines 1-101), with
the defaults in S, plus original/despike.py and original/gen.py cat():

- load_planner_page(path): the data JSON and the constants (YARDS, BUNK, LIFT,
  HUB / HUB_GW / GW_NET / HUB_LEAF, BOX, DW_RCPT, STEEL_LG) are read from the
  page at run time, so they stay in step with the live page. No constant value
  is copied into this repository. A missing block fails loudly.
- despike(data): original/despike.py's row logic (same thresholds and output).
- compute(page): {(yard, CODE): PlannerRow} with min / max / stock / abc /
  role / syn / hub and the figures behind them.
- category(row): original/gen.py cat() (the buyer routing key).
- items_from_planner(): fills blank item details (category, hub_group,
  abc_by_yard) for planner/order_sheets.py; never picks between yards.
- planner_dataset(): rows for the optional 'planner_minmax' dataset that
  planner/suggest.py reads.
- Shared pack counts (Max 2026-12-17, rule 2): the page's Firestore document
  config/packs ({"rows": {"<yard>|<CODE>": {"q": n, "by", "at"}}}, written by
  the page's pack dialog for one yard or "all yards") is shared by everyone,
  so a pack set there replaces the pack count for everyone. parse_packs()
  reads it; compute(page, packs=...) applies it as the page's applyPacks()
  does (after the hub pass: steel gets lift = n and no half lift; other rows
  pk = n, unit bunk for drywall, else the list unit or 'pack'). Empty by
  default (as calc.js runs today). Lead-time overrides (S.ovr) and hand-set
  safety stock (S.ssItem) live in the browser's localStorage (per person,
  not shared), so they stay ignored, as in calc.js.

JS semantics kept on purpose (each one is named where it is used): null reads
as 0 in arithmetic, NaN propagates (Math.ceil(NaN) is NaN, Math.max(1, NaN) is
NaN, comparisons with NaN are false), sums run left to right from 0 (Python's
sum() of floats is compensated since 3.12, JS reduce is not), sorts are stable
(V8 since 2019), JSON.parse(JSON.stringify(x)) clones drop undefined and turn
NaN into null, `a || b` on arrays is "a unless undefined/null" (an empty array
is truthy in JS).

Pure: no I/O except load_planner_page.
"""
import copy
import json
import math
import re
import statistics as st
from dataclasses import dataclass, field

NAN = float('nan')


class PlannerPageError(ValueError):
    """The planner page is missing a block this port needs, or it changed shape."""


# ---------------------------------------------------------------------------
# Default settings: the page's S object with localStorage cleared
# (store.get(key, default) returns the default). Page script lines 32 and 52.
# ---------------------------------------------------------------------------

DEFAULTS = {
    'sl': {'A': 99.5, 'B': 99, 'C': 90},        # store 'sl2'
    'minHits': 6,                               # store 'minHits'
    'ssMode': 'calc',                           # store 'ssMode'
    'sw': {'A': 1, 'B': 1, 'C': .5},            # store 'sw' (weeks mode only)
    'ssPct': 100,                               # store 'ssPct' (units mode only)
    'cap': {'A': 3, 'B': 3, 'C': 1},            # store 'cap2'
    'hub': {'on': True, 'lt': 2, 'lp': 5, 'cyc': 1},   # store 'hub2' (also HUBSET)
    'cyc': {'dw': 1, 'st': 2, 'ot': 2},         # store 'cyc'
    'ovr': {},                                  # store 'ovr': lead-time override by supplier
    'ssItem': {},                               # store 'ssItem': safety stock set by hand
    'fm': None,                                 # None: the month after asof (page default)
}
# store key in the page -> DEFAULTS key, for the drift check in load_planner_page.
_STORE_KEYS = {'sl2': 'sl', 'minHits': 'minHits', 'ssMode': 'ssMode', 'sw': 'sw',
               'ssPct': 'ssPct', 'cap2': 'cap', 'hub2': 'hub', 'cyc': 'cyc', 'ovr': 'ovr',
               'ssItem': 'ssItem'}

# Planner hub department (HUB_LEAF keys) -> hub_items.csv category word.
HUB_GROUP = {'ACT': 'ACT', 'Grid': 'grid', 'Insulation': 'insulation', 'Stucco/Plaster': 'stucco'}

# original/gen.py cat() sets (gen.py:26-34). tests/test_planner_minmax.py
# checks them against gen.py with ast on every run.
TRIM = {'Trim Tex', 'bullnose', 'Trims', 'trims', 'square metal faced', 'square', 'Metal Trim', 'Trim-Tex'}
BOARDLG = {'Mold-Bloc', 'Firecode', 'Light-Roc', '1/4" Drywall', '3/8" Drywall', '1/2" ceiling bd/sag resistant', '5/8 M-Bloc Inpact Resistant'}
FAST = {'Prime Source', 'pins', 'staples', 'shots', 'nails', 'Grabber', 'misc', 'Compass', 'Ramset'}
JT = {'various joint tape', 'Joint Compounds', 'Smooth set', 'MISC Joint Treatment', 'Texture', 'Quick set compounds'}
MASK = {'Masking Tape', 'Visqueen/Plastic', 'masking film'}
SEAL = {'FireStop', 'Sealants', 'Adhesives', 'Spray Adhesives'}
STUCCOLG = {'casing beads', 'corner aids', 'expansion joints', 'Windlock'}
ARCH = {'Access Doors', 'Trims and Corners', 'Sheets/Panels', 'Crane Composites', 'Quiet Rock Accessories'}
STEELLG = {'Steel', '6" Stud & Track', 'CH-Stud & J-Runner 20GA', 'Framing Angle'}

SOURCE = 'planner'
SOURCE_TEXT = 'planner.html (RULES.md 1.6: min/max from the planner, not BisTrack)'


# ---------------------------------------------------------------------------
# JS helpers
# ---------------------------------------------------------------------------

def _n(v):
    """A value in JS arithmetic: null/undefined in this data read as 0 (null)."""
    return 0 if v is None else v


def _isnan(x):
    return isinstance(x, float) and math.isnan(x)


def _ceil(x):
    """Math.ceil: NaN and +-Infinity pass through."""
    if isinstance(x, float) and not math.isfinite(x):
        return x
    return math.ceil(x)


def _div(a, b):
    """a / b with IEEE results for b == 0 (JS never raises)."""
    if b == 0:
        if a == 0 or _isnan(a):
            return NAN
        return math.copysign(math.inf, a) * (1 if math.copysign(1, b) > 0 else -1)
    return a / b


def _max(*xs):
    """Math.max: NaN if any argument is NaN."""
    if any(_isnan(x) for x in xs):
        return NAN
    return max(xs)


def _sqrt(x):
    if _isnan(x) or x < 0:
        return NAN
    return math.sqrt(x)


def _gt(a, b):
    """a > b with NaN false (Python agrees; kept for readability)."""
    return a > b


def _truthy(v):
    """JS truthiness for the values in this data (numbers, strings, lists, dicts, None)."""
    if v is None or v is False:
        return False
    if isinstance(v, (int, float)):
        return v != 0 and not _isnan(v)
    if isinstance(v, str):
        return v != ''
    return True   # arrays and objects, even empty ones


def _jstr(v):
    """String(v) for a key built from a field (null -> 'null')."""
    if v is None:
        return 'null'
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _upper(v):
    return _jstr(v).upper()


def _js_clone(v):
    """JSON.parse(JSON.stringify(v)): NaN / Infinity become null."""
    if isinstance(v, dict):
        return {k: _js_clone(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_js_clone(x) for x in v]
    if isinstance(v, float) and not math.isfinite(v):
        return None
    return v


def _sum(rows, f):
    """rows.reduce((a, r) => a + f(r), 0): left to right, no compensation."""
    a = 0
    for r in rows:
        a = a + f(r)
    return a


def code_key(c):
    """Item codes match on strip().upper()."""
    return str(c or '').strip().upper()


# ---------------------------------------------------------------------------
# Loading the page
# ---------------------------------------------------------------------------

@dataclass
class PlannerPage:
    data: dict                 # {"asof", "months", "seas", "rows", "ann"}
    yards: list
    bunk: dict
    lift: dict
    hub: str
    hub_gw: str
    gw_net: set
    hub_leaf: dict
    box: dict
    dw_rcpt: set
    steel_lg: set
    page_settings: dict = field(default_factory=dict)   # store.get defaults found in the page
    settings_drift: list = field(default_factory=list)  # DEFAULTS keys that differ from the page

    @property
    def leaf2hub(self):
        # Object.entries(HUB_LEAF).forEach(([d, ls]) => ls.forEach(l => LEAF2HUB[l] = d)):
        # a leaf listed under two departments goes to the later one.
        out = {}
        for d, leaves in self.hub_leaf.items():
            for leaf in leaves:
                out[leaf] = d
        return out


_DATA_RE = re.compile(r'(<script id="data"[^>]*>)(.*?)(</script>)', re.S)   # as despike.py
_STR_RE = re.compile(r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"")


def _js_strings(text):
    out = []
    for m in _STR_RE.finditer(text):
        if m.group(1) is not None:
            out.append(re.sub(r'\\(.)', r'\1', m.group(1)))
        else:
            out.append(json.loads('"' + m.group(2) + '"'))
    return out


def _json_after(script, pattern, name):
    m = re.search(pattern, script)
    if not m:
        raise PlannerPageError(f'planner page: {name} block not found ({pattern!r}); the page '
                               f'script changed shape, nothing computed')
    i = m.end()
    while i < len(script) and script[i] in ' \t\r\n':
        i += 1
    try:
        value, _end = json.JSONDecoder().raw_decode(script, i)
    except ValueError as e:
        raise PlannerPageError(f'planner page: {name} is not a JSON object literal ({e}); '
                               f'nothing computed') from None
    if not isinstance(value, dict):
        raise PlannerPageError(f'planner page: {name} is not an object; nothing computed')
    return value


def _set_after(script, name):
    m = re.search(r'\b' + name + r'\s*=\s*new Set\(\[(.*?)\]\)', script, re.S)
    if not m:
        raise PlannerPageError(f'planner page: {name}=new Set([...]) not found; the page script '
                               f'changed shape, nothing computed')
    return set(_js_strings(m.group(1)))


def _string_const(script, name):
    m = re.search(r'\b' + name + r"\s*=\s*'((?:[^'\\]|\\.)*)'", script)
    if not m:
        raise PlannerPageError(f'planner page: {name}=\'...\' not found; nothing computed')
    return m.group(1)


def _js_literal(text):
    """A small JS literal from store.get(key, literal): numbers, strings, true/false,
    flat objects with bare keys. None if it does not parse."""
    t = text.strip()
    t = re.sub(r"'((?:[^'\\]|\\.)*)'", lambda m: json.dumps(m.group(1)), t)
    t = re.sub(r'([{,]\s*)([A-Za-z_$][\w$]*)\s*:', r'\1"\2":', t)
    t = re.sub(r'(?<![\w.])\.(\d)', r'0.\1', t)
    try:
        return json.loads(t)
    except ValueError:
        return None


def _page_settings(script):
    out = {}
    for m in re.finditer(r"store\.get\('(\w+)',\s*((?:\{[^{}]*\})|[^)]*)\)", script):
        key = m.group(1)
        if key in _STORE_KEYS and key not in out:
            out[key] = _js_literal(m.group(2))
    return out


def parse_planner_page(text):
    """PlannerPage from the page's HTML text (see load_planner_page)."""
    m = _DATA_RE.search(text)
    if not m:
        raise PlannerPageError('planner page: <script id="data"> block not found; nothing computed')
    try:
        data = json.loads(m.group(2))
    except ValueError as e:
        raise PlannerPageError(f'planner page: the data block is not JSON ({e})') from None
    for key in ('asof', 'seas', 'rows'):
        if key not in data:
            raise PlannerPageError(f'planner page: the data block has no {key!r}; nothing computed')
    if '_company' not in data['seas']:
        raise PlannerPageError("planner page: seas has no '_company' index; nothing computed")
    script = text[:m.start()] + text[m.end():]
    ym = re.search(r'\bconst\s+YARDS\s*=\s*\[(.*?)\]', script, re.S)
    if not ym:
        raise PlannerPageError('planner page: YARDS=[...] not found; nothing computed')
    page = PlannerPage(
        data=data,
        yards=_js_strings(ym.group(1)),
        bunk=_json_after(script, r'\bconst\s+BUNK\s*=', 'BUNK'),
        lift=_json_after(script, r'\bconst\s+LIFT\s*=', 'LIFT'),
        hub=_string_const(script, r'const\s+HUB'),
        hub_gw=_string_const(script, 'HUB_GW'),
        gw_net=_set_after(script, 'GW_NET'),
        hub_leaf=_json_after(script, r'\bHUB_LEAF\s*=', 'HUB_LEAF'),
        box=_json_after(script, r'\bconst\s+BOX\s*=', 'BOX'),
        dw_rcpt=_set_after(script, 'DW_RCPT'),
        steel_lg=_set_after(script, 'STEEL_LG'),
    )
    page.page_settings = _page_settings(script)
    for skey, dkey in _STORE_KEYS.items():
        if skey not in page.page_settings or page.page_settings[skey] != DEFAULTS[dkey]:
            page.settings_drift.append(dkey)
    if not re.search(r'fm\s*:\s*\(asof\.getMonth\(\)\s*\+\s*1\)\s*%\s*12\s*\+\s*1', script):
        page.settings_drift.append('fm')
    return page


# Engine config keys (the page constants compute() reads) and their JSON shapes.
ENGINE_CONFIG_KEYS = ('yards', 'hub', 'hub_gw', 'gw_net', 'hub_leaf', 'box', 'bunk', 'lift',
                      'dw_rcpt', 'steel_lg')
STANDARD_YARD_ORDER = ['Grand Junction', 'Glenwood Springs', 'Eagle', 'Durango', 'Montrose']
DEFAULT_HUB = 'Grand Junction'


def engine_config_from_rules(rules, report=None):
    """Standalone engine config (no planner.html) from the rules tables and
    standard engine defaults. Nothing is copied from planner.html.

    - hub: the hub yard of the active hub_items 'category' rows for the four
      planner hub departments (HUB_GROUP words, hub_role hub_buys_for_network);
      DEFAULT_HUB when none; rows that name two hub yards: DEFAULT_HUB and
      counted (never picked).
    - gw_net: empty, hub_gw = hub. hub_items HB0003 sends insulation for
      Eagle / Glenwood / Montrose through the GJ hub; a separate Glenwood
      insulation network exists only if an engine config file says so.
    - bunk: pack_sizes active code rows with order_by 'bunk' and no yard
      ({CODE: count}); a code with two counts is left out and counted.
    - box, lift, dw_rcpt: empty (engine defaults: lot rounded up to a whole
      unit; steel in 10s, as pack_sizes PK0177 / PK0181 say). pack_sizes box /
      carton rows are applied to the order quantity by planner/suggest.py.
    - hub_leaf: empty. No rules table maps BisTrack product groups to the
      planner's hub departments, so without an engine config file no row is a
      hub row and no synthetic hub row is built (counted by the caller).
    - steel_lg: STEELLG (original/gen.py).
    report (optional dict): counts only."""
    rep = report if report is not None else {}
    words = {w.lower() for w in HUB_GROUP.values()}
    hubs = set()
    for r in rules.get('hub_items', []):
        if (r.get('status') == 'active' and r.get('match_type') == 'category'
                and str(r.get('category') or '').strip().lower() in words
                and r.get('hub_role') == 'hub_buys_for_network' and r.get('hub_yard')):
            hubs.add(r['hub_yard'].strip())
    rep['hub_yards_in_rules'] = len(hubs)
    hub = next(iter(hubs)) if len(hubs) == 1 else DEFAULT_HUB
    bunk, seen, conflicts = {}, {}, 0
    for r in rules.get('pack_sizes', []):
        if (r.get('status') == 'active' and r.get('match_type') == 'code'
                and r.get('order_by') == 'bunk' and not str(r.get('yard') or '').strip()):
            try:
                q = float(r.get('pack_qty'))
            except (TypeError, ValueError):
                continue
            if q > 0:
                seen.setdefault(code_key(r.get('item')), set()).add(int(q) if q.is_integer() else q)
    for k, qs in seen.items():
        if len(qs) == 1:
            bunk[k] = next(iter(qs))
        else:
            conflicts += 1
    rep['bunk_from_rules'] = len(bunk)
    rep['bunk_conflicts'] = conflicts
    return {'hub': hub, 'hub_gw': hub, 'gw_net': [], 'hub_leaf': {}, 'box': {}, 'bunk': bunk,
            'lift': {}, 'dw_rcpt': [], 'steel_lg': sorted(STEELLG)}


def engine_config_from_page(page):
    """The page constants as a JSON-ready engine config (for a file kept
    OUTSIDE the repository: it is Outwest data). Round-trips through
    page_with_data(data, config=...)."""
    return {'yards': list(page.yards), 'hub': page.hub, 'hub_gw': page.hub_gw,
            'gw_net': sorted(page.gw_net), 'hub_leaf': {k: list(v) for k, v in page.hub_leaf.items()},
            'box': dict(page.box), 'bunk': dict(page.bunk),
            'lift': {k: list(v) if isinstance(v, (list, tuple)) else v for k, v in page.lift.items()},
            'dw_rcpt': sorted(page.dw_rcpt), 'steel_lg': sorted(page.steel_lg)}


def merge_engine_config(*configs):
    """Later configs win per key (only ENGINE_CONFIG_KEYS; None values skipped)."""
    out = {}
    for c in configs:
        for k, v in (c or {}).items():
            if k in ENGINE_CONFIG_KEYS and v is not None:
                out[k] = v
    return out


def load_engine_config(path):
    """Read an engine config JSON file (engine_config_from_page shape, any
    subset of ENGINE_CONFIG_KEYS). Unknown keys or wrong shapes fail loudly."""
    with open(path, encoding='utf-8') as f:
        cfg = json.load(f)
    return validate_engine_config(cfg)


def validate_engine_config(cfg):
    """Check an engine config already parsed (e.g. from an environment
    variable, never written to the repository). Same rules as
    load_engine_config(); returns cfg."""
    if not isinstance(cfg, dict):
        raise PlannerPageError('engine config: expected a JSON object')
    bad = sorted(set(cfg) - set(ENGINE_CONFIG_KEYS))
    if bad:
        raise PlannerPageError(f'engine config: unknown keys {bad}')
    shapes = {'yards': list, 'hub': str, 'hub_gw': str, 'gw_net': list, 'hub_leaf': dict,
              'box': dict, 'bunk': dict, 'lift': dict, 'dw_rcpt': list, 'steel_lg': list}
    for k, v in cfg.items():
        if not isinstance(v, shapes[k]):
            raise PlannerPageError(f'engine config: {k} should be a {shapes[k].__name__}')
    return cfg


def page_with_data(data, template=None, config=None):
    """Build a PlannerPage from rebuilt data (planner.rebuild_minmax_data),
    either swapping data into an existing PlannerPage template (planner.html)
    or standalone, with no planner.html: config (engine_config_from_rules()
    merged with an optional engine config file; ENGINE_CONFIG_KEYS) over the
    standard defaults (hub Grand Junction, no hub departments, no packs,
    STEELLG). Yards default to the standard order, limited to the data's."""
    for key in ('asof', 'seas', 'rows'):
        if key not in data:
            raise PlannerPageError(f'planner data: missing {key!r}; nothing computed')
    if template is not None:
        return PlannerPage(
            data=data,
            yards=list(template.yards),
            bunk=dict(template.bunk),
            lift=dict(template.lift),
            hub=template.hub,
            hub_gw=template.hub_gw,
            gw_net=set(template.gw_net),
            hub_leaf={k: list(v) for k, v in template.hub_leaf.items()},
            box=dict(template.box),
            dw_rcpt=set(template.dw_rcpt),
            steel_lg=set(template.steel_lg),
            page_settings=dict(template.page_settings),
            settings_drift=list(template.settings_drift),
        )
    cfg = config or {}
    seen = {r['y'] for r in data['rows'] if r.get('y')}
    order = list(cfg.get('yards') or STANDARD_YARD_ORDER)
    yards = [y for y in order if y in seen] + sorted(seen - set(order))
    hub = cfg.get('hub') or DEFAULT_HUB
    return PlannerPage(
        data=data,
        yards=yards or order,
        bunk={code_key(k): v for k, v in (cfg.get('bunk') or {}).items()},
        lift={str(k): v for k, v in (cfg.get('lift') or {}).items()},
        hub=hub, hub_gw=cfg.get('hub_gw') or hub,
        gw_net=set(cfg.get('gw_net') or ()),
        hub_leaf={k: list(v) for k, v in (cfg.get('hub_leaf') or {}).items()},
        box={code_key(k): v for k, v in (cfg.get('box') or {}).items()},
        dw_rcpt={code_key(c) for c in (cfg.get('dw_rcpt') or ())},
        steel_lg=set(cfg.get('steel_lg') or STEELLG),
    )


def load_planner_page(path):
    """Read planner.html (the only I/O in this module) and parse it."""
    with open(path, encoding='utf-8') as f:
        return parse_planner_page(f.read())


# ---------------------------------------------------------------------------
# Despike (original/despike.py, row logic unchanged)
# ---------------------------------------------------------------------------

def despike(data):
    """Cap lone one-month sales spikes in data['rows'] (in place), exactly as
    original/despike.py does before calc.js runs. Returns the report list
    (the same records despike.py writes to its report.json)."""
    months = data.get('months')
    out = []
    for r in data['rows']:
        mm = r.get('m') or []
        nz = sorted(v for v in mm if v and v > 0)
        if len(nz) < 2:
            continue
        med = st.median(nz)
        i = max(range(len(mm)), key=lambda k: mm[k] or 0)
        top = mm[i]
        second = nz[-2]
        if top > 10 * med and top > 3 * second and top - second >= 20:
            new = list(mm)
            new[i] = second
            rec = {'y': r['y'], 'c': r['c'], 'd': r.get('d'), 'g': r.get('g'),
                   'month': months[i] if months else i,
                   'was': top, 'capped_to': second, 'dw_was': r.get('dw')}
            if r.get('g') == 'Steel':
                # steel must never run out (Max 11/12, 11/30): flag only, don't cap
                rec['action'] = 'flagged only (steel)'
                rec['dw_now'] = r.get('dw')
                out.append(rec)
                continue
            rec['action'] = 'capped'
            s0 = st.pstdev(mm)
            s1 = st.pstdev(new)
            if i >= len(mm) - 12 and 'dw' in r:
                r['dw'] = round(max(0.0, r['dw'] - (top - second) * (r.get('ann') or 1) / 52), 3)
            if s0 and r.get('sd'):
                r['sd'] = round(r['sd'] * s1 / s0, 3)
            rec['dw_now'] = r.get('dw')
            r['m'] = new
            r['spike'] = rec['month']
            out.append(rec)
    return out


# ---------------------------------------------------------------------------
# The engine (page script lines 20-99)
# ---------------------------------------------------------------------------

_ZA = [-39.6968302866538, 220.946098424521, -275.928510446969, 138.357751867269,
       -30.6647980661472, 2.50662827745924]
_ZB = [-54.4760987982241, 161.585836858041, -155.698979859887, 66.8013118877197,
       -13.2806815528857]
_ZC = [-.00778489400243029, -.322396458041136, -2.40075827716184, -2.54973253934373,
       4.37466414146497, 2.93816398269878]
_ZD = [.00778469570904146, .32246712907004, 2.445134137143, 3.75440866190742]


def zOf(p):
    """Acklam inverse normal, p in percent, clamped to [50, 99.9] (page zOf)."""
    if p is None or _isnan(p):
        return NAN   # S.sl[undefined]: Math.min/Math.max of NaN is NaN
    p = min(.999, max(.5, p / 100))
    a, b, c, d = _ZA, _ZB, _ZC, _ZD
    pl = .02425
    if p < pl:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    if p <= 1 - pl:
        q = p - .5
        r = q * q
        return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
            (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)
    q = math.sqrt(-2 * math.log(1 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
        ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)


def is_steel(r, steel_lg):
    # /^Steel/.test(r.g) || (r.g === 'Other' && STEEL_LG.has(r.lg))
    return _jstr(r.get('g')).startswith('Steel') or (r.get('g') == 'Other' and r.get('lg') in steel_lg)


def is_dry(r):
    # /^Drywall( - Standard)?$/.test(r.g)
    return re.fullmatch(r'Drywall( - Standard)?', _jstr(r.get('g'))) is not None


# /(\d+)\s*(?:pcs?\/|\/)\s*(Bunk|Pallet|Bundle)/i  ||  /(\d+)-pallet/i  (JS \d is ASCII only)
_PK_RE = re.compile(r'([0-9]+)\s*(?:pcs?/|/)\s*(Bunk|Pallet|Bundle)', re.I)
_PK_PALLET_RE = re.compile(r'([0-9]+)-pallet', re.I)
_LEN_RE = re.compile(r'-([0-9]+)$')


def _pack_pass(r, page):
    """Page line 26: pack size from the description, then BOX, then BUNK; steel
    gets its lift (LIFT) and no pack."""
    d = _jstr(r.get('d'))
    m = _PK_RE.search(d) or _PK_PALLET_RE.search(d)
    if m:
        r['pk'] = int(m.group(1))
        g2 = m.group(2) if m.re is _PK_RE else None
        r['pku'] = (g2 or 'Pallet').lower()
    code = _upper(r.get('c'))
    bx = page.box.get(code)
    if _truthy(bx):
        r['pk'], r['pku'] = bx, 'box'
    b = page.bunk.get(code)
    if _truthy(b):
        r['pk'], r['pku'] = b, 'bunk'
    if is_steel(r, page.steel_lg):
        r.pop('pk', None)
        r.pop('pku', None)
        lift = page.lift.get(_jstr(r.get('y')) + '|' + code)
        if _truthy(lift):
            r['lift'], r['half'], r['liftSrc'] = lift[0], lift[1], lift[2]


def steel_qty(q, r):
    """Page steelQty: full or half bunks; no lift, or 16 ft and longer: 10s."""
    if not (q > 0):
        return 0
    m = _LEN_RE.search(_jstr(r.get('c') or '').strip())
    # ('16' >= 16) in JS compares as numbers; no match gives [0,0][1] = 0.
    length = int(m.group(1)) if m else 0
    L = 0 if length >= 16 else r.get('lift')
    if not _truthy(L):
        return _ceil(_div(_max(q, 10), 10)) * 10
    half = r.get('half')
    if _truthy(half) and len(half):
        H = half[0]
    else:
        H = L / 2 if math.fmod(L, 2) == 0 else L
    return _ceil(_div(q, H)) * H


def fm_from_asof(asof):
    """S.fm default: (asof.getMonth()+1)%12+1, the month after asof, 1-based."""
    month = int(str(asof)[5:7])
    return month % 12 + 1


def _settings(settings):
    s = copy.deepcopy(DEFAULTS)
    for k, v in (settings or {}).items():
        s[k] = copy.deepcopy(v)
    return s


@dataclass
class PlannerRow:
    yard: str
    code: str                  # as in the page (r.c)
    min: object                # int, or None (NaN in the page)
    max: object
    stock: bool
    abc: str = None
    role: str = None           # None / 'hub' / 'spoke'
    syn: bool = False          # a synthetic hub row (no real row at the hub yard)
    hub: str = None            # planner hub department, or None
    hub_group: str = ''        # hub_items.csv category word for hub
    g: str = None
    lg: str = None
    category: str = ''         # original/gen.py cat()
    dwF: float = None          # plan per week (avg weekly demand x season index)
    ss: float = None           # safety stock
    lot: float = None          # order lot (cycle stock, rounded)
    Lm: float = None           # lead time used (days)
    dups: list = field(default_factory=list)   # other page rows with the same (yard, CODE)
    uc: float = None           # the page's unit cost (24-month average cost per page unit), > 0 or None
    pack_set: object = None    # shared pack count from config/packs (Max 2026-12-17), or None
    pack_unit: str = None      # its unit: 'lift' (steel), 'bunk' (drywall), else the list unit or 'pack'
    m: list = None             # monthly units sold, oldest first (the page row's 'm', matching data['months']),
    #                            after despike and the hub pass: a synthetic hub row carries the network sum,
    #                            a real hub row keeps its own yard's history. Display only (sparklines); not in as_dict().

    def as_dict(self):
        return {k: getattr(self, k) for k in ('yard', 'code', 'min', 'max', 'stock', 'abc', 'role',
                                              'syn', 'hub', 'hub_group', 'g', 'lg', 'category',
                                              'dwF', 'ss', 'lot', 'Lm')}


def page_unit_cost(v):
    """The page's own rule for cost (uc, falsy = unknown), made strict: only a
    real number above zero is a cost. None, 0, NaN, a negative, a string or a
    bool is no cost (never guessed)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if not math.isfinite(v) or v <= 0:
        return None
    return float(v)


def _num_out(x):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return None
    if isinstance(x, float) and x.is_integer():
        return int(x)
    return x


def parse_packs(doc, report=None):
    """{'<yard>|<CODE>': count} from the page's shared config/packs document.

    doc: {"rows": {key: {"q": n, ...}}} (the document) or the rows map itself;
    None or {} means no packs (the default). A value is used only when q is a
    number above zero (the page's `o.q > 0`); anything else is ignored and
    counted. 'by' / 'at' are ignored. report (optional dict) gets
    packs_given and packs_ignored. Keys are kept as the page writes them
    (yard + '|' + code upper-cased), so they match only what the page matches."""
    rep = report if report is not None else {}
    rows = (doc or {}).get('rows', doc) if isinstance(doc, dict) else None
    if doc and not isinstance(rows, dict):
        raise PlannerPageError('config/packs: expected {"rows": {"<yard>|<CODE>": {"q": n}}}')
    out, ignored = {}, 0
    for key, v in sorted((rows or {}).items()):
        q = v.get('q') if isinstance(v, dict) else v
        if isinstance(q, str):
            try:
                q = float(q.strip())
            except ValueError:
                q = None
        if isinstance(q, bool) or not isinstance(q, (int, float)) or not math.isfinite(q) or q <= 0:
            ignored += 1
            continue
        out[str(key)] = int(q) if float(q).is_integer() else q
    rep['packs_given'] = len(rows or {})
    rep['packs_ignored'] = ignored
    return out


def apply_packs(rows, packs, page, report=None):
    """The page's applyPacks() on engine rows (in place): a shared pack count
    replaces the row's pack. Steel: lift = n, no half lift, liftSrc 'set in
    planner'; other rows: pk = n, pku 'bunk' for drywall, else the list unit
    or 'pack'. report gets pack_rows_changed and packs_unmatched (keys with no
    page row)."""
    rep = report if report is not None else {}
    used, changed = set(), 0
    for r in rows:
        key = _jstr(r.get('y')) + '|' + _upper(r.get('c'))
        q = (packs or {}).get(key)
        if q is None:
            continue
        used.add(key)
        changed += 1
        r['pkSet'] = q
        if is_steel(r, page.steel_lg):
            r['lift'], r['half'], r['liftSrc'] = q, [], 'set in planner'
        else:
            base_unit = r.get('pku')
            r['pk'] = q
            r['pku'] = 'bunk' if is_dry(r) else (base_unit if _truthy(base_unit) else 'pack')
    rep['pack_rows_changed'] = changed
    rep['packs_unmatched'] = len(set(packs or {}) - used)
    return rows


def engine_rows(page, settings=None, packs=None, report=None):
    """The page's D.rows after the pack, hub and ABC passes (a copy; the page is
    not changed), and the settings used. Synthetic hub rows are appended in
    group order, as the page pushes them. packs: parse_packs() output (shared
    config/packs), applied after the hub pass as the page does; None: none."""
    s = _settings(settings)
    rows = copy.deepcopy(page.data['rows'])
    seas = page.data['seas']
    for r in rows:
        _pack_pass(r, page)
    leaf2hub = page.leaf2hub
    for r in rows:
        hub = leaf2hub.get(_jstr(r.get('lg')))
        r['hub'] = hub
        r['hubY'] = (page.hub_gw if hub == 'Insulation' and r.get('y') in page.gw_net
                     else page.hub) if hub else None
    if s['hub'].get('on'):
        _hub_pass(rows, seas)
    if packs:
        apply_packs(rows, packs, page, report)
    _abc(rows, page.yards)
    return rows, s


def _sidx(r, seas):
    # D.seas[r.y + '|' + r.g] || D.seas._company (an array is always truthy)
    v = seas.get(_jstr(r.get('y')) + '|' + _jstr(r.get('g')))
    return v if v is not None else seas['_company']


def _hub_pass(rows, seas):
    """Page lines 35-46 (HUBSET.on): network demand at the hub yard."""
    by = {}
    for r in rows:
        if _truthy(r.get('hub')):
            by.setdefault(r['hubY'] + '|' + _upper(r.get('c')), []).append(r)
    for rs in by.values():
        HY = rs[0]['hubY']
        g = next((r for r in rs if r.get('y') == HY), None)
        tw = _sum(rs, lambda r: _n(r.get('dw')))
        if g is not None and _n(g.get('ln')) > 0:
            lt = g
        else:
            lt = sorted(rs, key=lambda r: -_n(r.get('ln')))[0]   # stable: first of the most receipts
        net = {'own': g['dw'] if g is not None else 0,
               'yards': [[r['y'], r.get('dw'), r.get('h')] for r in rs if r.get('y') != HY]}
        base = _sidx(g if g is not None else rs[0], seas)
        if tw > 0:
            hub_seas = [_sum(rs, lambda r, m=m: _n(r.get('dw')) * _sidx(r, seas)[m]) / tw
                        for m in range(len(base))]
        else:
            hub_seas = list(base)
        if g is None:
            b = sorted(rs, key=lambda r: -_n(r.get('h')))[0]   # stable: first of the most hits
            g = _js_clone(b)
            g['y'] = HY
            g['syn'] = True
            g['ls'] = None
            g['t13'] = 0
            g['t13p'] = 0
            first = next((r for r in rs if _truthy(r.get('uc'))), None)
            g['uc'] = first['uc'] if first is not None else None
            g['m'] = [0 for _ in g['m']]
            rows.append(g)
        syn = bool(g.get('syn'))
        g['own'] = {'dw': 0 if syn else g.get('dw'), 'h': 0 if syn else g.get('h'),
                    'sal': 0 if syn else g.get('sal')}
        g['dw'] = tw
        g['sd'] = _sqrt(_sum(rs, lambda r: _n(r.get('sd')) * _n(r.get('sd'))))
        g['h'] = _sum(rs, lambda r: _n(r.get('h')))
        g['sal'] = _sum(rs, lambda r: _n(r.get('sal')))
        g['gm'] = _sum(rs, lambda r: r.get('gm') if _truthy(r.get('gm')) else 0)
        if syn:
            acc = [0 for _ in g['m']]
            for r in rs:
                acc = [v + r['m'][k] for k, v in enumerate(acc)]
            g['m'] = acc
        g['lm'], g['lp'], g['ln'] = lt.get('lm'), lt.get('lp'), lt.get('ln')
        g['lb'] = g.get('lb') if lt is g else f"{_jstr(lt.get('lb'))} ({_jstr(lt.get('y'))})"
        g['seas'] = hub_seas
        g['net'] = net
        g['role'] = 'hub'
        for r in rs:
            if r.get('y') != HY:
                r['role'] = 'spoke'


def _abc(rows, yards):
    """Page line 48: ABC per yard by hits (then 12-month sales), 80% / 95%."""
    for y in yards:
        rs = sorted((r for r in rows if r.get('y') == y),
                    key=lambda r: (-_n(r.get('h')), -_n(r.get('sal'))))
        tot = _sum(rs, lambda r: _max(0, _n(r.get('h'))))
        cum = 0
        for r in rs:
            cum += _max(0, _n(r.get('h')))
            f = _div(cum, tot)
            r['abc'] = 'A' if (f <= .8 or r is rs[0]) else 'B' if f <= .95 else 'C'


def calc(r, page, s, fm):
    """Page calc(r) (lines 63-99), the parts that give min and max."""
    seas = page.data['seas']
    sarr = r.get('seas')
    if sarr is None:
        sarr = _sidx(r, seas)
    idx = sarr[fm - 1]
    dwF = _n(r.get('dw')) * idx
    sdF = _n(r.get('sd')) * idx
    ov = s['ovr'].get(r.get('s'))
    sp = r.get('role') == 'spoke'
    if sp:
        Lm = s['hub']['lt']
        Lp = _max(s['hub']['lt'], s['hub']['lp'])
    elif ov is not None:
        Lm = ov
        Lp = _max(ov, _n(r.get('lp')) - _n(r.get('lm')) + ov)
    else:
        Lm, Lp = _n(r.get('lm')), _n(r.get('lp'))
    sdL = _max(0, (Lp - Lm) / 1.2816)
    steel = is_steel(r, page.steel_lg)
    stl = steel and not sp
    abc = r.get('abc')
    z = zOf(99.9) if stl else zOf(s['sl'].get(abc))
    stock = _n(r.get('h')) >= s['minHits']
    ssCalc = z * _sqrt((Lm / 7) * sdF * sdF + dwF * dwF * math.pow(sdL / 7, 2))
    man = s['ssItem'].get(_jstr(r.get('y')) + '|' + _jstr(r.get('c')))
    if man is not None:
        ss, how = man, 'manual'
    elif s['ssMode'] == 'weeks':
        sw = s['sw'].get(abc)
        ss, how = dwF * (NAN if sw is None else sw), 'weeks'
    elif s['ssMode'] == 'units':
        ss, how = ssCalc * s['ssPct'] / 100, 'pct'
    else:
        ss, how = ssCalc, 'calc'
    if how in ('calc', 'pct'):
        capw = 4 if stl else s['cap'].get(abc)
        cap = dwF * (NAN if capw is None else capw)
        if ss > cap:
            ss = cap
    if stl and ss < dwF:
        ss = dwF
    ltd = dwF * Lm / 7
    if sp:
        cyc = s['hub']['cyc']
    elif is_dry(r):
        cyc = s['cyc']['dw']
    elif steel:
        cyc = s['cyc']['st']
    else:
        cyc = s['cyc']['ot']
    lot = _max(1, dwF * cyc)
    pk, rlot = r.get('pk'), r.get('lot')
    if sp:
        lot = _ceil(lot)
    elif steel:
        lot = steel_qty(lot, r)
    elif not _truthy(pk) and _upper(r.get('c')) in page.dw_rcpt and _n(rlot) > 0:
        lot = _ceil(_div(lot, rlot)) * rlot
    elif _truthy(pk):
        lot = _ceil(_div(lot, pk)) * pk
    else:
        lot = _ceil(lot)
    mn = _ceil(ltd + ss) if stock else 0
    if stl and mn > 0:
        mn = _ceil(_div(mn, 10)) * 10
    bk = not sp and r.get('pku') == 'bunk' and _n(pk) > 0
    if bk and mn > 0:
        mn = _ceil(_div(mn, pk)) * pk
    mx = _ceil(mn + lot) if stock else 0
    return {'idx': idx, 'dwF': dwF, 'sdF': sdF, 'Lm': Lm, 'Lp': Lp, 'z': z, 'ss': ss, 'ssCalc': ssCalc,
            'ssHow': how, 'ltd': ltd, 'lot': lot, 'min': mn, 'max': mx, 'stock': stock,
            'cyc': cyc, 'bk': bk}


def compute(page, settings=None, packs=None, report=None):
    """{(yard, CODE): PlannerRow} for every page row (and synthetic hub row),
    with the page defaults unless settings are given. Refuses when the page's
    own defaults no longer match DEFAULTS (the port would silently differ).
    packs: shared config/packs counts (parse_packs()); empty by default.
    report (optional dict): apply_packs() counts."""
    if settings is None and page.settings_drift:
        raise PlannerPageError('planner page defaults differ from planner_minmax.DEFAULTS for: '
                               + ', '.join(sorted(page.settings_drift))
                               + '; update the port before using its min/max')
    rows, s = engine_rows(page, settings, packs, report)
    fm = s['fm'] or fm_from_asof(page.data['asof'])
    leaf_hub = HUB_GROUP
    out = {}
    for r in rows:
        o = calc(r, page, s, fm)
        pr = PlannerRow(
            yard=r.get('y'), code=_jstr(r.get('c')), min=_num_out(o['min']), max=_num_out(o['max']),
            stock=bool(o['stock']), abc=r.get('abc'), role=r.get('role'), syn=bool(r.get('syn')),
            hub=r.get('hub'), hub_group=leaf_hub.get(r.get('hub'), '') if r.get('hub') else '',
            g=r.get('g'), lg=r.get('lg'), dwF=_num_out(o['dwF']), ss=_num_out(o['ss']),
            lot=_num_out(o['lot']), Lm=_num_out(o['Lm']), uc=page_unit_cost(r.get('uc')),
            m=list(r['m']) if isinstance(r.get('m'), list) else None)
        if r.get('pkSet') is not None:
            pr.pack_set = r['pkSet']
            pr.pack_unit = 'lift' if is_steel(r, page.steel_lg) else r.get('pku')
        pr.category = category({'g': pr.g, 'lg': pr.lg, 'hub': pr.hub})
        key = (pr.yard, code_key(pr.code))
        if key in out:
            out[key].dups.append(pr)
        else:
            out[key] = pr
    return out


# ---------------------------------------------------------------------------
# Guardrail: items stocked at one yard stay 0/0 at the hub (PR #40)
# ---------------------------------------------------------------------------

ONE_YARD_ROLE = 'stocked_at_one_yard'


def _norm_words(s):
    return ' '.join(re.sub(r'[^A-Z0-9]+', ' ', str(s or '').upper()).split())


def one_yard_rows(rules):
    """Active hub_items code / code_regex rows with hub_role
    stocked_at_one_yard (HB0048, HB0049: the item is stocked at that rule's
    hub_yard only)."""
    return sorted((r for r in rules.get('hub_items', [])
                   if r.get('status') == 'active' and r.get('hub_role') == ONE_YARD_ROLE
                   and r.get('match_type') in ('code', 'code_regex') and r.get('hub_yard')),
                  key=lambda r: r['rule_id'])


def _row_matches(row, code):
    pat = row.get('item', '')
    if row.get('match_type') == 'code':
        return code_key(pat) == code_key(code)
    try:
        return re.search(pat, str(code)) is not None
    except re.error:
        return False


def _vendor_word(row):
    """The vendor a stocked_at_one_yard row is about: the first word of its
    category ("Vendorname grid" -> VENDORNAME), or '' (then the code match
    alone decides)."""
    words = _norm_words(row.get('category')).split()
    return words[0] if words else ''


def suppliers_by_code(page_rows=(), items=None):
    """{CODE: set of normalised supplier names} from the planner data rows
    ('c', 's') at every yard and the item details' BisTrack supplier."""
    out = {}
    for r in page_rows or ():
        if r.get('c') is not None and r.get('s'):
            out.setdefault(code_key(r['c']), set()).add(_norm_words(r['s']))
    for code, d in (items or {}).items():
        if (d or {}).get('vendor'):
            out.setdefault(code_key(code), set()).add(_norm_words(d['vendor']))
    return out


def one_yard_guard(code, yard, rules, suppliers=None, hub_yard=DEFAULT_HUB):
    """The stocked_at_one_yard rule_ids that keep (yard, code) at 0/0, or [].

    Max 2026-12-21 (PR #40): the HB0048 / HB0049 vendor is stocked at their
    hub_yard only and Grand Junction stays 0/0 (HB0050 names that yard as the
    transfer source, GJ a spoke). The rule's code regex is a prefix match that
    also catches other vendors' codes, so the item counts only when a supplier
    on file for it (any yard, or the item details) names the rule's vendor
    word. Applied at the network hub yard only: there, history (and a
    synthetic hub row's network sum) would otherwise rebuild a min/max. Other
    yards follow their own rules (HB0050 transfers, HB0051 keeps a small
    min/max at one spoke), so they are not changed here. Two matching rows
    that name different stocking yards: none is used (rule 11)."""
    if yard != hub_yard:
        return []
    sup = (suppliers or {}).get(code_key(code), set())
    hits = []
    for r in one_yard_rows(rules):
        if not _row_matches(r, code):
            continue
        word = _vendor_word(r)
        if word and not any(word in s.split() or word in s.replace(' ', '') for s in sup):
            continue
        hits.append(r)
    if not hits or len({r['hub_yard'] for r in hits}) > 1:
        return []
    if hits[0]['hub_yard'] == yard:
        return []
    return [r['rule_id'] for r in hits]


def apply_one_yard_guard(planner_rows, rules, suppliers=None, hub_yard=DEFAULT_HUB, report=None):
    """Set min/max to 0/0 (stock False) on every planner row one_yard_guard()
    names, whatever the sales history says. Changes the rows in place and
    returns them. report (optional dict): counts only ('one_yard_guard_rows',
    'one_yard_guard_items')."""
    rep = report if report is not None else {}
    n, codes = 0, set()
    for (yard, code), pr in planner_rows.items():
        if not one_yard_guard(code, yard, rules, suppliers, hub_yard):
            continue
        for p in [pr] + list(pr.dups):
            p.min, p.max, p.stock = 0, 0, False
            n += 1
        codes.add(code)
    rep['one_yard_guard_rows'] = n
    rep['one_yard_guard_items'] = len(codes)
    return planner_rows


# ---------------------------------------------------------------------------
# Category (original/gen.py cat()) and hub group
# ---------------------------------------------------------------------------

def category(r):
    """original/gen.py cat(): the buyer routing key. r has g, lg and hub (the
    planner hub department, or None)."""
    g, lg = r['g'], r['lg'] or ''
    if r['hub'] == 'Stucco/Plaster' or lg in STUCCOLG: return 'stucco'  # noqa: E701
    if r['hub']: return 'hub'  # noqa: E701
    if lg in SEAL: return 'seal'  # noqa: E701
    if g == 'Steel' or (g == 'Other' and lg in STEELLG): return 'steel'  # noqa: E701
    if lg in TRIM or g == 'Drywall Trim': return 'trim'  # noqa: E701
    if g == 'Drywall' or lg in BOARDLG: return 'board'  # noqa: E701
    if lg in JT or g == 'Joint Treatment': return 'jt'  # noqa: E701
    if lg in FAST or g == 'Fasteners': return 'fast'  # noqa: E701
    if lg in MASK or g == 'Masking Materials': return 'mask'  # noqa: E701
    if lg in ARCH or g in ('Architectual Specialties', 'FRP', 'Ceiling Panels'): return 'arch'  # noqa: E701
    if g in ('Tools', 'Suspension'): return 'tools'  # noqa: E701
    return 'other'


def hub_group(r):
    """The hub_items.csv category word for the row's planner hub department
    ('' when the row is not a hub item or the department is not mapped)."""
    return HUB_GROUP.get(r.get('hub') or '', '')


# ---------------------------------------------------------------------------
# Wiring: item details and the planner_minmax dataset
# ---------------------------------------------------------------------------

def _code_spelling(code, items, codes):
    """The key to use for a planner code: an existing items key, else the
    spelling in the stock data (codes), else the page's own (stripped)."""
    k = code_key(code)
    for c in items:
        if code_key(c) == k:
            return c
    if codes and k in codes:
        return codes[k]
    return str(code).strip()


def items_from_planner(planner_rows, items, codes=None):
    """Fill blank or missing 'category' (gen.py cat() key) and 'hub_group' per
    item code, and 'abc_by_yard' {yard: A/B/C}, from compute() rows.

    An explicit non-blank value already in items wins (abc_by_yard: per yard).
    When the code's rows at different yards disagree on category or hub_group,
    the field stays blank and is counted (rule 11: never pick). vendor_rule is
    never filled. codes: optional {CODE: spelling in the stock
    data} so new entries use the stock data's code. Returns (items, counts);
    counts only, no codes.

    Unit cost goes in 'unit_cost_by_yard' {yard: cost}, from the page's uc (its
    24-month average cost per page unit; the page's min/max, and so every
    suggested quantity from it, is in that unit). Costs differ by yard, so one
    cost per item would be wrong. Never filled: an item with an explicit
    non-blank 'unit_cost', or a yard with an explicit by-yard cost (those win);
    a (yard, item) whose page rows have no cost above zero ('cost_missing') or
    disagree ('cost_conflict'); a synthetic hub row, whose uc the page borrows
    from the first spoke, unless every spoke with a cost agrees
    ('cost_hub_borrowed'). 'cost_filled' counts (yard, item) pairs."""
    out = {c: dict(d or {}) for c, d in (items or {}).items()}
    counts = {'category_filled': 0, 'category_conflict': 0, 'hub_group_filled': 0,
              'hub_group_conflict': 0, 'abc_filled': 0, 'cost_filled': 0, 'cost_missing': 0,
              'cost_conflict': 0, 'cost_hub_borrowed': 0}
    by_code = {}
    for (_yard, k), pr in sorted(planner_rows.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        by_code.setdefault(k, []).extend([pr] + list(pr.dups))
    index = {code_key(c): c for c in out}
    for k in sorted(by_code):
        prs = by_code[k]
        key = index.get(k) or (codes or {}).get(k) or str(prs[0].code).strip()
        d = out.setdefault(key, {})
        index[k] = key
        for fld in ('category', 'hub_group'):
            values = {getattr(pr, fld) or '' for pr in prs}
            if str(d.get(fld) or '').strip():
                continue
            if len(values) > 1:
                counts[f'{fld}_conflict'] += 1
                continue
            v = next(iter(values))
            if v:
                d[fld] = v
                counts[f'{fld}_filled'] += 1
        _fill_unit_costs(d, prs, counts)
        abc = dict(d.get('abc_by_yard') or {})
        added = False
        for pr in prs:
            if pr.abc and not abc.get(pr.yard):
                abc[pr.yard] = pr.abc
                added = True
        if abc:
            d['abc_by_yard'] = abc
        if added:
            counts['abc_filled'] += 1
    return out, counts


def _fill_unit_costs(d, prs, counts):
    """One item's unit_cost_by_yard from its page rows prs (all yards, dups
    included). See items_from_planner."""
    by_yard = {}
    for pr in prs:
        by_yard.setdefault(pr.yard, []).append(pr)
    explicit_item = d.get('unit_cost') not in (None, '')
    by = dict(d.get('unit_cost_by_yard') or {})
    real = {round(pr.uc, 6) for pr in prs if not pr.syn and pr.uc is not None}
    for yard in sorted(by_yard, key=str):
        rows = by_yard[yard]
        if explicit_item or by.get(yard) not in (None, ''):
            continue
        costs = {round(pr.uc, 6) for pr in rows if pr.uc is not None}
        if not costs:
            counts['cost_missing'] += 1
        elif len(costs) > 1:
            counts['cost_conflict'] += 1
        elif all(pr.syn for pr in rows) and real != costs:
            counts['cost_hub_borrowed'] += 1
        else:
            by[yard] = next(pr.uc for pr in rows if pr.uc is not None)
            counts['cost_filled'] += 1
    if by:
        d['unit_cost_by_yard'] = by


def planner_dataset(planner_rows, codes=None):
    """Rows for the optional 'planner_minmax' dataset (planner/sheet.py
    DATASETS): {yard, item, min, max, stock, source, figures}. A page row with
    stock False carries 0/0 (the page shows no min/max: order on demand).
    codes: optional {CODE: spelling in the stock data}."""
    out = []
    for (_yard, k), pr in sorted(planner_rows.items()):
        for p in [pr] + list(pr.dups):
            item = (codes or {}).get(k) or str(p.code).strip()
            figures = {'abc': p.abc, 'role': p.role, 'syn': p.syn, 'dwF': p.dwF,
                       'ss': p.ss, 'lot': p.lot, 'Lm': p.Lm}
            if p.pack_set is not None:   # shared config/packs (planner/suggest.py _planner_pack)
                figures['pack_set'], figures['pack_unit'] = p.pack_set, p.pack_unit
            out.append({'yard': p.yard, 'item': item,
                        'min': p.min if p.stock else 0, 'max': p.max if p.stock else 0,
                        'stock': p.stock, 'source': SOURCE, 'figures': figures})
    return out


def counts(planner_rows, despiked=None):
    """Counts only (no codes, numbers per item or names) for the CLI line."""
    prs = [p for pr in planner_rows.values() for p in [pr] + list(pr.dups)]
    out = {'planner_rows': len(prs), 'stocked': sum(1 for p in prs if p.stock),
           'synthetic_hub_rows': sum(1 for p in prs if p.syn)}
    if despiked is not None:
        out['despiked_rows'] = sum(1 for x in despiked if x.get('action') == 'capped')
        out['despike_steel_flagged'] = sum(1 for x in despiked if x.get('action') != 'capped')
    return out
