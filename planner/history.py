"""Sales-history merges (rules/history_merges.csv): one set of semantics for
every part of the planner that reads sales history.

A row says "the old code's (history_from_item) usage counts as the new code's
(item) usage", for one yard, a list of yards ('A;B') or every yard ('ALL',
'all yards' or blank). The same rules are used by:

- planner/rebuild_minmax_data.py (the planner min/max data from SV 785 / 786):
  old-code demand and lead-time rows are folded into the new code;
- apply_to_sales_12m() below (the order sheets): the old code's 12-month sales
  at a yard are added to the new code's 12-month sales at that yard, so the GJ
  transfer check (planner/checks.py check_transfer_sense), days left and the
  suggested quantity read the merged number.

Semantics (MergeMap):
- only active rows (status 'active', any case; a row with no status is
  active, as Max's pairs.txt has none); rows in `exclude` (rule ids, e.g. the
  undecided HM0002 / HM0003) are left out;
- codes compare on strip().upper();
- a yard-specific row wins over an all-yards row for the same old code;
- chains are followed (A into B, B into C: A's history ends at C), per yard;
  a loop is never followed (the codes in it are left unmerged and counted);
- two rows that send one old code to two different new codes in the same
  scope conflict: neither is used, and the rule ids are listed (rule 11:
  never pick);
- an old code equal to its new code is ignored.

Pure: no I/O.
"""
from dataclasses import dataclass, field

UNDECIDED_MERGES = ('HM0002', 'HM0003')   # docs/pending-answers.md (open)
ALL = '*'


def code_key(c):
    return str(c or '').strip().upper()


def _active(row):
    if row.get('status') is None:
        return True
    return str(row.get('status')).strip().lower() == 'active'


def _scope(yard):
    y = str(yard or '').strip()
    if not y or y.lower() in ('all', 'all yards'):
        return [ALL]
    return [p.strip() for p in y.split(';') if p.strip()]


@dataclass
class MergeMap:
    global_map: dict = field(default_factory=dict)   # OLD -> (NEW, rule_id)
    yard_map: dict = field(default_factory=dict)     # (yard, OLD) -> (NEW, rule_id)
    conflicts: list = field(default_factory=list)    # rule ids not used (rule 11)
    excluded: list = field(default_factory=list)     # rule ids left out on purpose
    loops: set = field(default_factory=set)          # (yard or '*', OLD) in a loop

    def _step(self, yard, code):
        hit = self.yard_map.get((yard, code))
        if hit is None:
            hit = self.global_map.get(code)
        return hit

    def path(self, yard, code):
        """[(new code, rule_id), ...] followed from code at yard ([] when the
        code is not an old code there, or the chain loops)."""
        c = code_key(code)
        seen, out = {c}, []
        while True:
            hit = self._step(yard, c)
            if hit is None:
                return out
            nxt, rid = hit
            if nxt in seen:
                self.loops.add((yard or ALL, code_key(code)))
                return []
            seen.add(nxt)
            out.append((nxt, rid))
            c = nxt

    def canon(self, yard, code):
        """The code whose history this code's history counts as, at yard."""
        p = self.path(yard, code)
        return p[-1][0] if p else code_key(code)

    def rule_ids(self, yard, code):
        return [rid for _c, rid in self.path(yard, code)]

    def __bool__(self):
        return bool(self.global_map or self.yard_map)

    def as_maps(self):
        """(global_map, yard_map) as {OLD: NEW} / {(yard, OLD): NEW}, one step
        (planner/rebuild_minmax_data.py build_merge_maps shape)."""
        return ({k: v[0] for k, v in self.global_map.items()},
                {k: v[0] for k, v in self.yard_map.items()})


def build(history_merges=None, pairs=None, exclude=()):
    """MergeMap from history_merges rows (dicts with yard, item,
    history_from_item, status, rule_id) and/or Max's pairs (list of
    (new, old) or {old: new}; all yards, rule id 'pairs')."""
    mm = MergeMap()
    cand = {}   # (scope, OLD) -> {NEW: [rule ids]}
    for i, r in enumerate(history_merges or []):
        if not _active(r):
            continue
        rid = str(r.get('rule_id') or f'row{i + 1}')
        if rid in exclude:
            mm.excluded.append(rid)
            continue
        new_c, old_c = code_key(r.get('item')), code_key(r.get('history_from_item'))
        if not new_c or not old_c or new_c == old_c:
            continue
        for y in _scope(r.get('yard')):
            cand.setdefault((y, old_c), {}).setdefault(new_c, []).append(rid)
    if pairs:
        items = pairs.items() if isinstance(pairs, dict) else [(o, n) for n, o in pairs]
        for old_c, new_c in items:
            old_c, new_c = code_key(old_c), code_key(new_c)
            if old_c and new_c and old_c != new_c:
                cand.setdefault((ALL, old_c), {}).setdefault(new_c, []).append('pairs')
    for (y, old_c), news in sorted(cand.items()):
        if len(news) > 1:
            mm.conflicts.extend(rid for ids in news.values() for rid in ids)
            continue
        new_c, ids = next(iter(news.items()))
        hit = (new_c, ids[0])
        if y == ALL:
            mm.global_map[old_c] = hit
        else:
            mm.yard_map[(y, old_c)] = hit
    mm.conflicts = sorted(set(mm.conflicts))
    return mm


def apply_to_sales_12m(rows, mm, yards=None):
    """Add each old code's 12-month sales to its (chain-resolved) new code's
    row at the same yard. Pure: returns (new rows, counts).

    Every row gets 'sold_12m_own' (BisTrack's number) and 'history_applied'
    (rule ids whose old-code sales were added; [] for none), so readers know
    the merge is already in 'sold_12m' and never add it twice. Old-code rows
    keep their own sales (the stock may still be sold down). An old code
    whose sales are unknown (None) adds nothing; a new code whose own sales
    are unknown stays unknown (never guessed); a new code with no row at that
    yard gets none made up. Each is counted. Counts only."""
    out = [dict(r) for r in rows or []]
    counts = {'merges_applied': 0, 'old_rows_added': 0, 'new_row_missing': 0,
              'old_sales_unknown': 0, 'new_sales_unknown': 0, 'rows_changed': 0}
    by_key = {}
    for r in out:
        r['sold_12m_own'] = r.get('sold_12m')
        r['history_applied'] = []
        by_key.setdefault((r.get('yard'), code_key(r.get('item'))), r)
    if not mm:
        return out, counts
    changed = set()
    for r in sorted(out, key=lambda x: (str(x.get('yard')), code_key(x.get('item')))):
        yard, old = r.get('yard'), code_key(r.get('item'))
        if yards is not None and yard not in yards:
            continue
        path = mm.path(yard, old)
        if not path:
            continue
        target = by_key.get((yard, path[-1][0]))
        if target is None:
            counts['new_row_missing'] += 1
            continue
        sold = r.get('sold_12m_own')
        if sold is None:
            counts['old_sales_unknown'] += 1
            continue
        if target.get('sold_12m_own') is None:
            counts['new_sales_unknown'] += 1
            continue
        target['sold_12m'] = target['sold_12m'] + sold
        for _c, rid in path:
            if rid not in target['history_applied']:
                target['history_applied'].append(rid)
        target.setdefault('history_from', []).append(r.get('item'))
        counts['old_rows_added'] += 1
        changed.add(id(target))
    counts['rows_changed'] = len(changed)
    counts['merges_applied'] = len({rid for r in out for rid in r['history_applied']})
    return out, counts
