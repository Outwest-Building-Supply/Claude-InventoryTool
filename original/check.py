"""Pre-draft check. Every order or transfer list runs through this before it goes into a draft.
Usage: python3 check.py list.json   (list = [{"c":code,"to":yard,"q":qty,"from":yard|"PO"}])
Fails loudly; nothing goes in a draft until every line passes or the failure is explained to Max."""
import json, re, sys
OS='/home/claude/os/'
c=json.load(open(OS+'calc_out.json')); cy={(r['y'],r['c']):r for r in c}
h=open(OS+'planner.html').read()
P={(x['y'],x['c']):x for x in json.loads(re.search(r'<script id="data"[^>]*>(.*?)</script>',h,re.S).group(1))['rows']}
B=json.load(open(OS+'buyers.json'))
ALLOC=json.load(open(OS+'alloc.json')) if __import__('os').path.exists(OS+'alloc.json') else {}
Y=['Glenwood Springs','Eagle','Grand Junction','Montrose','Durango']
AB={'GW':'Glenwood Springs','Glenwood':'Glenwood Springs','GJ':'Grand Junction','EA':'Eagle','MO':'Montrose','DR':'Durango'}
def pace(y,code):
    p=P.get((y,code))
    if not p: return 0.0
    m=p['m']; w=sum(m[12:15])/13; a=sum(m[20:23]); b=sum(m[8:11])
    t=min(1.4,max(0.6,a/b)) if b>0 else 1
    return max(w*t, sum(m[12:])/52)
def net(y,code):
    r=cy.get((y,code)) or {}
    return (r.get('oh') or 0)+(r.get('oo') or 0)-ALLOC.get(f'{y}|{code}',0)
import collections as _c
_CL=_c.defaultdict(_c.Counter)
for _r in c:
    if _r.get('lift') and 'CLARKDIETRICH' in (_r.get('s') or '').upper(): _CL[_r['c']][int(_r['lift'])]+=1
CLARK={k:v.most_common(1)[0][0] for k,v in _CL.items()}
fails=0
for L in json.load(open(sys.argv[1])):
    code,to,q,src=L['c'],AB.get(L['to'],L['to']),L['q'],L.get('from','PO')
    src=AB.get(src,src); r=cy.get((to,code)) or {}; msgs=[]
    steel=r.get('g')=='Steel'
    if steel and q%10: msgs.append(f'steel qty {q} not a multiple of 10')
    _mil=re.search(r'-(\d{2,3})-\d+$',code)
    if steel and src=='PO' and code in CLARK and code.upper() not in {x.upper() for x in B.get('steel_10s',[])} and not re.search(r'-(1[6-9]|2\d)$',code) and not (_mil and int(_mil.group(1))>=43) and not re.search(r'SLT|\d(CT|JR)-',code.upper()):
        hb=-(-CLARK[code]//2//10)*10
        if q%hb and q%CLARK[code]: msgs.append(f'not a Clark full/half bunk (Clark bunk {CLARK[code]}, half {hb})')
    if code.upper() in {k.upper() for k in B.get('skip_all',{})}: msgs.append('skipped/legacy code')
    s12=sum(P[(to,code)]['m'][12:]) if (to,code) in P else 0
    if s12<=0: msgs.append(f'{to} sold 0 in 12 months')
    mx=r.get('max') or 0; mn=r.get('min') or 0; n=net(to,code)
    o=B.get('minmax',{}).get(to,{}).get(code)
    if o: mn,mx=o[0],o[1]   # Max-approved min/max wins
    if n>mn: msgs.append(f'{to} not at/below min (net {n:.0f} vs min {mn})')
    if mx and n+q>mx*1.1: msgs.append(f'{to} ends at {n+q:.0f}, over max {mx}')
    p=pace(to,code)
    if p and (n+q)/p>16: msgs.append(f'{(n+q)/p:.0f} weeks of cover at winter pace')
    if src=='PO':
        over=[f"{yy.split()[0]} {int((cy[(yy,code)]['oh'] or 0)-(cy[(yy,code)]['max'] or 0))}" for yy in Y if yy!=to and yy!='Durango' and (yy,code) in cy and (cy[(yy,code)]['oh'] or 0)-(cy[(yy,code)]['max'] or 0)>=10]
        if over: msgs.append('other yards over max, transfer first: '+', '.join(over))
    else:
        s=cy.get((src,code)) or {}
        if (s.get('oh') or 0)-q<(s.get('min') or 0): msgs.append(f'{src} drops below its min')
    fails+=bool(msgs)
    print(('FAIL ' if msgs else 'ok   ')+f'{code:16}{q:>6} -> {to.split()[0]:9} from {src.split()[0]:9}'+('  | '+'; '.join(msgs) if msgs else ''))
print(f'{fails} line(s) need a look'); sys.exit(1 if fails else 0)
