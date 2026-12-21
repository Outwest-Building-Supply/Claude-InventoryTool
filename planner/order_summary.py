"""One static HTML page summarising the weekly buyer order sheets.

render_summary_html(result, sample=False) takes the same OrderSheets result that
write_sheets() uses and returns a single self-contained HTML page (inline CSS, no
script, no external fonts, images or links). The per-sheet numbers come from
order_sheets.sheet_counts(), the same helper summary() uses, so the page and the
CLI summary cannot drift. Pure: no clock, network or file access.

The page never picks a rule: where rules conflict it says so and leaves it for Max.
"""
import datetime
import re
from html import escape

from . import order_sheets as O

CSS = """
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,"Segoe UI",Helvetica,Arial,sans-serif;color:#1d2430;background:#f5f6f8;line-height:1.45}
main{max-width:1040px;margin:0 auto;padding:24px 20px 40px}
.banner{background:#fff4d6;border:1px solid #e3c766;color:#5a4500;padding:10px 14px;border-radius:6px;font-weight:600;margin-bottom:18px}
h1{font-size:26px;margin:0 0 4px;color:#002b5c}
.sub{color:#5b6573;margin:0 0 20px}
h2{font-size:18px;margin:28px 0 10px;color:#002b5c}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
.card{background:#fff;border:1px solid #dde1e7;border-radius:8px;padding:14px}
.card .n{font-size:26px;font-weight:700;color:#002b5c;font-variant-numeric:tabular-nums}
.card .l{font-size:13px;color:#5b6573}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid #dde1e7;border-radius:8px;overflow:hidden}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid #eceef2;vertical-align:top;font-size:14px}
th{background:#eef1f5;font-weight:600;color:#2c3542}
td.num{text-align:right;font-variant-numeric:tabular-nums}
.pill{display:inline-block;padding:2px 9px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap}
.ok{background:#e3f4e8;color:#1e6b38}
.warn{background:#fff1d6;color:#8a5a00}
.bad{background:#fde4e4;color:#9b1c1c}
.hub{background:#fff;border:1px solid #f0b4b4;border-left:4px solid #c53030;border-radius:8px;padding:12px 16px}
.hub p{margin:6px 0}
ul{margin:6px 0 0;padding-left:20px}
li{margin:3px 0}
footer{margin-top:30px;color:#5b6573;font-size:13px;border-top:1px solid #dde1e7;padding-top:12px}
@media (max-width:720px){.cards{grid-template-columns:repeat(2,1fr)}}
"""

BANNER_SAMPLE = ('Draft for Graham only. Built from made-up test data, not a real week. '
                 'Nothing has been ordered or sent.')
BANNER_REAL = ('Nothing has been ordered or sent. Suggested quantities are drafts for the '
               'buyers to review.')
FOOTER = 'The spreadsheets remain the files buyers fill in. This page is the review view.'
HUB_ITEMS_CONFLICT = ('Two rules disagree about which Grand Junction hub items belong on the hub '
                      'sheet. Max has to pick which rule applies; until then the hub sheet is not '
                      'a draft.')

# Plain words for the common "Check before ordering" reasons: (test, text), first match wins.
# Anything not matched is shown as its raw reason text.
REASONS = [
    (lambda r: 'over max' in r and ('round' in r or 'pack' in r),
     'Rounding to whole packs would go over the max. Pick the quantity by hand.'),
    (lambda r: 'no stock row' in r,
     'No stock row for this item at this yard (not read as zero).'),
    (lambda r: r.startswith('no active minmax override and not in planner.html'),
     'No approved min/max and the item is not in the planner (planner.html), so no quantity. '
     'BisTrack shows it at or below its min (for review only).'),
    (lambda r: r.startswith('no active minmax override'),
     'No approved min/max yet and the planner min/max is not rebuilt, so no quantity. '
     'BisTrack shows it at or below its min (for review only).'),
    (lambda r: 'sender' in r and 'no active min/max override' in r and 'not in planner.html' in r,
     'The sending yard has no approved min/max and is not in the planner, so no transfer quantity.'),
    (lambda r: 'sender' in r and 'no active min/max override and no BisTrack min/max' in r,
     'The sending yard has no min/max, so no transfer quantity.'),
    (lambda r: 'spare above its min' in r,
     'The sending yard has nothing spare above its minimum.'),
    (lambda r: 'section blocked' in r and r.startswith('hub'),
     'The hub sheet is blocked (see below), so this line is not a draft.'),
    (lambda r: r.startswith('no item details'),
     'No item details, so no buyer could be chosen.'),
]

# Reasons whose plain words keep a fact from the raw text (a rule id): (pattern, template).
# The pattern must match the whole reason, so a reason with more parts is never cut short.
# (Empty since 2026-12-17: a permanent skip now wins over a min/max override, Max's rule 4.)
REASON_PATTERNS = []


def plain_reason(reason):
    for test, text in REASONS:
        if test(reason):
            return text
    for pattern, text in REASON_PATTERNS:
        m = pattern.fullmatch(reason)
        if m:
            return text.format(*m.groups())
    return reason


def is_sample(result):
    return (result.source or '').startswith('fixture')


def week_of(run_date):
    d = datetime.date.fromisoformat(run_date)
    return f'{d:%B} {d.day}, {d.year}'


def _money(n):
    return f'${n:,.0f}'


def sheet_yard(bs):
    if bs.key == O.COLORISTS:
        return 'Stucco and plaster'
    if bs.key == O.HUB_SHEET:
        return 'Hub'
    if bs.key == O.HUB_INSULATION:
        return 'Hub (insulation)'
    if bs.key == O.UNROUTED:
        return 'No buyer'
    yards = []
    for t in bs.tabs:
        y = bs.short.get(t.yard, t.yard)
        if y not in yards:
            yards.append(y)
    return ', '.join(yards)


def sheet_status(bs, counts):
    if counts['blocked_sections']:
        return 'Blocked', 'bad'
    if bs.key == O.UNROUTED:
        return 'Needs a buyer', 'warn'
    if counts['check_lines']:
        return f"{counts['check_lines']} to check", 'warn'
    return 'Ready to review', 'ok'


NOT_ON_SHEET = {
    'zero: above min, 0/0, skip or no 12-month sales':
        'Item and yard pairs above the minimum, set to 0/0, skipped, or with no sales in 12 months',
    'not judged: no active minmax override (no planner min/max)':
        'Item and yard pairs with no min/max override, not judged because the planner min/max is not rebuilt yet',
    'not judged: no override and not in planner.html':
        'Item and yard pairs with no min/max override that are not in the planner (planner.html), not judged',
    O.HOLD_COUNT: 'Items on a temporary hold (until their date, or until a buyer says to order)',
    'not judged: active override, item not in the stock data (SV 894)':
        'Override rows for items that are not in the stock data',
}


def _sentence(key):
    if key in NOT_ON_SHEET:
        return NOT_ON_SHEET[key]
    return key[:1].upper() + key[1:]


def render_summary_html(result, sample=False):
    e = escape
    rows = [(bs, O.sheet_counts(bs, result.run_date)) for bs in result.sheets]
    po = sum(c['po_lines'] for _, c in rows)
    xf = sum(c['transfer_lines'] for _, c in rows)
    ck = sum(c['check_lines'] for _, c in rows)
    dollars = sum(c['po_dollars'] for _, c in rows)

    h = ['<!DOCTYPE html>', '<html lang="en"><head><meta charset="utf-8">',
         '<meta name="viewport" content="width=device-width, initial-scale=1">',
         f'<title>Weekly order summary - {e(result.run_date)}</title>',
         f'<style>{CSS}</style></head><body><main>',
         f'<div class="banner">{e(BANNER_SAMPLE if sample else BANNER_REAL)}</div>',
         '<h1>Weekly order summary</h1>',
         f'<p class="sub">Week of {e(week_of(result.run_date))}. One page for Max and Hugh, '
         'beside the buyer spreadsheets.</p>']

    cards = [(po, 'Purchase lines with a suggested quantity'),
             (xf, 'Transfer lines with a suggested quantity'),
             (ck, 'Lines to check before ordering'),
             (_money(dollars), 'Suggested purchase total' + (', sample costs' if sample else ''))]
    h.append('<section class="cards">')
    for n, label in cards:
        h.append(f'<div class="card"><div class="n">{e(str(n))}</div>'
                 f'<div class="l">{e(label)}</div></div>')
    h.append('</section>')
    no_cost = sum(c['po_lines_no_cost'] for _, c in rows)
    if no_cost:
        h.append(f'<p class="sub">{no_cost} of {po} purchase lines have no unit cost, so they are '
                 'not in the purchase total.</p>')

    h += ['<h2>By sheet</h2>', '<table><thead><tr><th>Sheet</th><th>Yard</th><th>Orders</th>'
          '<th>Transfers</th><th>Check</th><th>Order $</th><th>Status</th></tr></thead><tbody>']
    for bs, c in rows:
        text, cls = sheet_status(bs, c)
        h.append(f'<tr><td>{e(bs.who)}</td><td>{e(sheet_yard(bs))}</td>'
                 f'<td class="num">{c["po_lines"]}</td><td class="num">{c["transfer_lines"]}</td>'
                 f'<td class="num">{c["check_lines"]}</td><td class="num">{e(_money(c["po_dollars"]))}</td>'
                 f'<td><span class="pill {cls}">{e(text)}</span></td></tr>')
    h.append('</tbody></table>')

    h += ['<h2>Check before ordering</h2>',
          '<table><thead><tr><th>Item</th><th>Sheet, yard</th><th>Why</th></tr></thead><tbody>']
    for bs, _ in rows:
        for ln in bs.lines():
            if not ln.in_check:
                continue
            item = ln.item + (f' {ln.description}' if ln.description else '')
            why = []
            for r in ln.check_reasons:
                p = plain_reason(r)
                if p not in why:
                    why.append(p)
            where = f'{bs.who}, {bs.short.get(ln.yard, ln.yard)}'
            h.append(f'<tr><td>{e(item)}</td><td>{e(where)}</td>'
                     f'<td>{"<br>".join(e(w) for w in why)}</td></tr>')
    h.append('</tbody></table>')

    for bs, c in rows:
        if not c['blocked_sections']:
            continue
        title = ({O.HUB_SHEET: 'Hub is blocked', O.HUB_INSULATION: 'Insulation hub is blocked'}
                 .get(bs.key, f'{bs.who} is blocked'))
        n = len(bs.blocks)
        h += [f'<h2>{e(title)}</h2>', '<div class="hub">',
              f'<p>{n} block{"s" if n != 1 else ""} on this sheet. Blocked lines are not a draft; '
              'they are listed under "Check before ordering".</p>']
        if any(b.get('check') == 'hub_items' for b in bs.blocks):
            h.append(f'<p>{e(HUB_ITEMS_CONFLICT)}</p>')
        seen, items = set(), []
        for b in bs.blocks:
            k = (b.get('item', ''), b.get('message', ''))
            if k not in seen:
                seen.add(k)
                items.append(k)
        h.append('<ul>')
        for item, msg in items:
            if item and msg.startswith(item + ':'):
                msg = msg[len(item) + 1:].strip()
            h.append(f'<li><strong>{e(item)}</strong>: {e(msg)}</li>' if item else f'<li>{e(msg)}</li>')
        h.append('</ul></div>')

    held = [(bs, ln) for bs, _ in rows for ln in bs.lines() if ln.on_hold]
    if held:
        h += ['<h2>Held: under a vendor minimum</h2>',
              f'<p class="sub">{len(held)} purchase line{"s" if len(held) != 1 else ""} not '
              'ordered until the vendor order reaches its minimum. Not in the totals above.</p>',
              '<table><thead><tr><th>Item</th><th>Sheet, yard</th><th>Why</th></tr></thead><tbody>']
        for bs, ln in held:
            item = ln.item + (f' {ln.description}' if ln.description else '')
            where = f'{bs.who}, {bs.short.get(ln.yard, ln.yard)}'
            h.append(f'<tr><td>{e(item)}</td><td>{e(where)}</td>'
                     f'<td>{"<br>".join(e(r) for r in ln.hold_reasons)}</td></tr>')
        h.append('</tbody></table>')

    h += ['<h2>Not on any sheet</h2>', '<ul>']
    for key, n in sorted(result.counts.items()):
        h.append(f'<li>{e(_sentence(key))}: {n}</li>')
    h.append('</ul>')

    h.append(f'<footer>{e(FOOTER)}{" Sample data only." if sample else ""}</footer>')
    h.append('</main></body></html>')
    return '\n'.join(h) + '\n'
