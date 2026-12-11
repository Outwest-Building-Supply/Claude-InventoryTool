"""Cap lone one-month sales spikes in the planner data before calc.js runs (Max 12/2).
A month is a spike when it is > 10x the median of the row's non-zero months AND > 3x the
next-largest month (a lone outlier, not a busy season). It is capped at the next-largest month.
Steel is flagged only, never capped (steel must never run out).\ndw drops by the capped amount/52 (x ann) if the spike is in the last 12 months; sd by the new/old 24-month std dev.
usage: python3 despike.py planner.html planner_despiked.html report.json
"""
import json, re, sys, statistics as st
src, dst, rep = sys.argv[1:4]
t = open(src).read()
m = re.search(r'(<script id="data"[^>]*>)(.*?)(</script>)', t, re.S)
d = json.loads(m.group(2)); months = d.get('months')
out = []
for r in d['rows']:
    mm = r.get('m') or []
    nz = sorted(v for v in mm if v and v > 0)
    if len(nz) < 2: continue
    med = st.median(nz)
    i = max(range(len(mm)), key=lambda k: mm[k] or 0)
    top = mm[i]; second = nz[-2]
    if top > 10 * med and top > 3 * second and top - second >= 20:
        new = list(mm); new[i] = second
        rec = {'y': r['y'], 'c': r['c'], 'd': r.get('d'), 'g': r.get('g'), 'month': months[i] if months else i,
               'was': top, 'capped_to': second, 'dw_was': r.get('dw')}
        if r.get('g') == 'Steel':
            # steel must never run out (Max 11/12, 11/30): flag only, don't cap
            rec['action'] = 'flagged only (steel)'; rec['dw_now'] = r.get('dw'); out.append(rec); continue
        rec['action'] = 'capped'
        s0 = st.pstdev(mm); s1 = st.pstdev(new)
        if i >= len(mm) - 12 and 'dw' in r:
            r['dw'] = round(max(0.0, r['dw'] - (top - second) * (r.get('ann') or 1) / 52), 3)
        if s0 and r.get('sd'): r['sd'] = round(r['sd'] * s1 / s0, 3)
        rec['dw_now'] = r.get('dw'); r['m'] = new; r['spike'] = rec['month']
        out.append(rec)
t2 = t[:m.start(2)] + json.dumps(d, separators=(',', ':')) + t[m.end(2):]
open(dst, 'w').write(t2)
json.dump(out, open(rep, 'w'), indent=1)
print('capped', sum(x['action']=='capped' for x in out), 'steel flagged', sum(x['action']!='capped' for x in out))
