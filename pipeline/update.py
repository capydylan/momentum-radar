#!/usr/bin/env python3
"""Refresh: scan state (universe.json, series.json, scan.json) + fresh closes -> the dashboard's data files.
usage: update.py <state_dir> <quotes.txt> <out_dir>
quotes.txt lines:  SYM|<date of newest row>|<closes newest-first, comma separated>|<date of oldest row>
<out_dir>/series.json is also the next run's state (it replaces <state_dir>/series.json).
A tracked name without a usable fresh quote keeps its last stored close, is ranked on it and is shown with that date ("asof")
for up to STALE_MAX sessions; after that it leaves the ranking until a quote arrives.
<out_dir>/tracked.txt lists every tracked symbol in fetch-priority order for the next run."""
import sys, json, math, os, collections, datetime as dt
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core
from build_panel import prev_sess, is_sess

STALE_MAX = 10
nan = float('nan')
def pdate(s):
    s = s.strip()
    for f in ('%b %d, %Y', '%Y-%m-%d', '%m/%d/%Y', '%B %d, %Y'):
        try: return dt.datetime.strptime(s, f).date()
        except ValueError: pass
    raise ValueError('bad date ' + s)
def r1(x, n=1): return None if x is None or not np.isfinite(x) else round(float(x), n)
def fpx(x): return '' if not np.isfinite(x) else ('%.4f' % x if x < 100 else '%.2f' % x)
def dump(rows, path):
    with open(path, 'w', encoding='utf-8') as f:
        f.write('[\n' + ',\n'.join(json.dumps(r, ensure_ascii=False, separators=(',', ':')) for r in rows) + '\n]\n')

def read_quotes(path):
    """-> ({SYM: {date: close}}, {SYM: [{date: close}]}); several lines for one symbol are merged, a later line wins on a shared date.
    The second dict holds lines whose stated last-row date does not fit their number of rows: the reader sometimes copies that date
    from the wrong row, so such a line is used only if the stored history confirms that its values sit on consecutive sessions."""
    q = {}; loose = {}
    for l in open(path, encoding='utf-8'):
        l = l.strip()
        if not l or l.startswith('#'): continue
        try:
            sym, d0, cs, d1 = l.split('|')
            cl = [float(x.replace('$', '').strip()) for x in cs.split(',') if x.strip()]
            d = pdate(d0)
            if not is_sess(d) or not cl or min(cl) <= 0: print('  ! not a trading day or bad price, skipped:', l, file=sys.stderr); continue
            days = [d]
            while len(days) < len(cl): d = prev_sess(d); days.append(d)
            if days[-1] != pdate(d1): loose.setdefault(sym.strip().upper(), []).append(dict(zip(days, cl))); continue
            q.setdefault(sym.strip().upper(), {}).update(zip(days, cl))
        except Exception as e: print('  ! unreadable line, skipped:', l, e, file=sys.stderr)
    return q, loose

def main():
    state, qpath, out = sys.argv[1:4]
    os.makedirs(out, exist_ok=True)
    U = json.load(open(os.path.join(state, 'universe.json'), encoding='utf-8'))
    SER = json.load(open(os.path.join(state, 'series.json'), encoding='utf-8'))
    info0 = json.load(open(os.path.join(state, 'scan.json'), encoding='utf-8'))
    dates = [dt.date.fromisoformat(x) for x in SER[0]['c'].split(',')]
    tsym = [r['sym'] for r in SER[1:]]; n = len(tsym)
    A = np.array([[float(v) if v != '' else nan for v in r['c'].split(',')] for r in SER[1:]], float).T          # T x n
    xint = [set(dt.date.fromisoformat(d) for d in str(r.get('x', '')).split(',') if d) for r in SER[1:]]          # sessions filled by interpolation
    Q, LOOSE = read_quotes(qpath)
    cnt = collections.Counter(day for q in Q.values() for day in q if day > dates[-1])
    newdays = sorted(d for d, c in cnt.items() if c >= 3)                # a new session needs at least three names showing it
    S2 = dates + newdays; T0 = len(dates); T2 = len(S2); pos = {day: i for i, day in enumerate(S2)}
    A2 = np.vstack([A, np.full((T2 - T0, n), nan)]) if T2 > T0 else A.copy()
    issues = []
    for k, s in enumerate(tsym):
        known0 = np.where(np.isfinite(A[:, k]))[0]
        lk = int(known0[-1]) if len(known0) else -1
        for cand in LOOSE.get(s, []):                        # accept a line with a misfitting date only when at least three stored closes confirm it
            rs = [cand[d] / A[pos[d], k] for d in cand if d in pos and pos[d] < lk and np.isfinite(A[pos[d], k]) and d not in xint[k]]
            if len(rs) >= 3 and max(abs(math.log(r / rs[0])) for r in rs) < 0.01: Q[s] = {**cand, **Q.get(s, {})}
            else: issues.append((s, 'last-row date does not fit and history does not confirm the line: not used'))
        q = Q.get(s)
        if not q: continue
        days = sorted(d for d in q if d in pos)
        if not days or pos[days[-1]] <= lk:
            if days and pos[days[-1]] < T2 - 1: issues.append((s, 'quote ends %s: nothing new' % days[-1]))
            continue
        real = lambda d: np.isfinite(A[pos[d], k]) and d not in xint[k]          # an interpolated session is no evidence
        ov = [d for d in days if pos[d] < lk and real(d)] or [d for d in days if pos[d] <= lk and real(d)]
        if ov:
            rs = sorted(q[d] / A[pos[d], k] for d in ov); ratio = rs[len(rs) // 2]
            if max(abs(math.log(r / ratio)) for r in rs) > 0.03:        # a shifted or mistyped list disagrees with history on some dates
                issues.append((s, 'overlap disagrees on some dates (%.3f..%.3f): left out' % (rs[0], rs[-1]))); continue
            if abs(math.log(ratio)) > 0.02:
                f = core._snap(ratio, 0.02)
                if f: A2[:T0, k] *= f; issues.append((s, 'history rebased x%.4g (split since last run)' % f))
                else: issues.append((s, 'overlap mismatch %.3f on %s: left out' % (ratio, ov[-1]))); continue
        elif lk >= 0 and abs(math.log(q[days[0]] / A[lk, k])) > math.log(1.6):
            issues.append((s, 'gap %.2f vs last stored close: unverified, left out' % (q[days[0]] / A[lk, k]))); continue
        for d in days:                                       # new sessions, and sessions that were empty or interpolated; a stored close stays
            i = pos[d]
            if i > lk or not np.isfinite(A2[i, k]) or d in xint[k]: A2[i, k] = float(fpx(q[d])); xint[k].discard(d)
        col = A2[:, k]; known = np.where(np.isfinite(col))[0]
        for i in range(known[0], known[-1]):                 # sessions no source listed: log-interpolate between neighbours
            if np.isfinite(col[i]): continue
            a = known[known < i].max(); b = known[known > i].min()
            col[i] = float(fpx(math.exp(math.log(col[a]) + (math.log(col[b]) - math.log(col[a])) * (i - a) / (b - a)))); xint[k].add(S2[i])
        if pos[days[-1]] < T2 - 1: issues.append((s, 'quote ends %s' % days[-1]))
    # ---- per-name metrics as of each name's own last close
    fin = np.isfinite(A2); li = np.where(fin.any(0), T2 - 1 - fin[::-1].argmax(0), -1)
    R = {}; months = []
    for te in sorted(set(li[li >= 0].tolist()), reverse=True):
        ks = np.where(li == te)[0]
        Rg = core.metrics(A2[:, ks], np.full((T2, len(ks)), nan), S2, te=int(te))
        if not months: months = Rg['months']
        for key, v in Rg.items():
            if isinstance(v, np.ndarray): R.setdefault(key, np.full(n, nan))[ks] = v
        if te >= 20:                                         # the same trend score 20 sessions earlier, for the change column
            R.setdefault('dtr', np.full(n, nan))[ks] = Rg['trend'] - core.metrics(A2[:, ks], np.full((T2, len(ks)), nan), S2, te=int(te) - 20)['trend']
    age = np.where(li >= 0, T2 - 1 - li, 10 ** 6)
    win = set(S2[-20:])
    quality = ['' if age[k] else ('interp%d' % len(xint[k] & win) if xint[k] & win else 'official') for k in range(n)]
    # ---- universe arrays: scan values, with the tracked names replaced by their own latest
    ui = {u['s']: i for i, u in enumerate(U)}; N = len(U)
    g = lambda key: np.array([nan if u.get(key) is None else u[key] for u in U], float)
    ret, trend, mc, pxs, dv = g('ret'), g('trend'), g('mc'), g('px'), g('dv')
    el = np.array([bool(u['el']) for u in U]); dup = np.array([bool(u['dup']) for u in U]); tk = np.array([u['tk'] for u in U], dtype=object)
    a50 = np.array([bool(u['a50']) for u in U]); a200 = np.array([bool(u['a200']) for u in U])
    mcn = mc.copy(); isf = np.zeros(N, bool); k_of = {}; uage = np.full(N, 10 ** 6)
    scan_day = dt.date.fromisoformat(info0['scan']); sp = pos.get(scan_day)
    for k, s in enumerate(tsym):
        if li[k] < 0 or s not in ui: continue
        i = ui[s]; k_of[i] = k; isf[i] = True; uage[i] = age[k]
        ret[i] = R['ret'][k]; trend[i] = R['trend'][k]; px = R['px'][k]
        a50[i] = bool(px > R['ma50'][k]); a200[i] = bool(px > R['ma200'][k])
        el[i] = el[i] and np.isfinite(ret[i]) and np.isfinite(trend[i]) and px >= core.MIN_PX
        ref = A2[sp, k] if sp is not None and np.isfinite(A2[sp, k]) else pxs[i]        # same split basis as today's price
        if np.isfinite(mc[i]) and np.isfinite(ref) and ref > 0:
            mcn[i] = mc[i] * px / ref
            if el[i]: tk[i] = core.tier_of(mcn[i]) or tk[i]                               # a tracked name moves tier with its market cap
    rp = core.pct_rank(ret, el); tp = core.pct_rank(trend, el); comp = np.sqrt(rp * tp)
    trp = np.full(N, nan); ttp = np.full(N, nan); tname = {}
    for name, lo, hi, key in core.TIERS:
        m = el & (tk == key); tname[key] = name
        trp[m] = core.pct_rank(ret, m)[m]; ttp[m] = core.pct_rank(trend, m)[m]
    tcomp = np.sqrt(trp * ttp)
    pool = isf & el & ~dup & (uage <= STALE_MAX)
    # ---- Recent: the tracked names that carry the latest close and whose short-term trend holds (score >= ST_GATE),
    #      ordered by the return over the last 10/20/60 sessions, overall and inside each size tier
    live = pool & (uage == 0); stv = np.full(N, nan); rw = {w: np.full(N, nan) for w in core.ST_WINS}
    for i, k in k_of.items():
        stv[i] = R['st'][k]
        for w in core.ST_WINS: rw[w][i] = R['r%d' % w][k]
    qual = live & (np.nan_to_num(stv, nan=-1) >= core.ST_GATE); sbest = {}; rlead = {}
    def note(m, v):
        ix = [i for i in np.argsort(-np.where(m, np.nan_to_num(v, nan=-9), -9)) if m[i] and np.isfinite(v[i])]
        for a, i in enumerate(ix): sbest[i] = min(sbest.get(i, 10 ** 6), a + 1)
        return ix
    for w in core.ST_WINS:
        rlead[w] = note(qual, rw[w])[:10]
        for name, lo, hi, key in core.TIERS: note(qual & (tk == key), rw[w])
    order = [i for i in np.argsort(-np.where(pool, comp, -1)) if pool[i]]
    rank = {i: a + 1 for a, i in enumerate(order)}
    trank = {}; tier_rows = []
    for name, lo, hi, key in core.TIERS:
        m = el & (tk == key)
        tpn = [i for i in np.argsort(-np.where(pool & m, tcomp, -1)) if pool[i] and m[i]]
        for a, i in enumerate(tpn): trank[i] = a + 1
        shown = tpn[:core.TIER_TOP]
        cut = tcomp[shown[-1]] if len(shown) >= core.TIER_TOP else -1.0
        outside = int((m & ~dup & ~pool & (np.nan_to_num(tcomp, nan=-1) > cut)).sum())      # untracked names whose last known score beats this tier's cut
        tier_rows.append(dict(tier=name, key=key, n=int(m.sum()), med=r1(np.nanmedian(ret[m]) * 100, 1), p90=r1(np.nanpercentile(ret[m], 90) * 100, 1),
                              p98=r1(np.nanpercentile(ret[m], 98) * 100, 1), tmed=r1(np.nanmedian(trend[m]), 1), t90=r1(np.mean(trend[m] >= 90) * 100, 1),
                              a200=r1(np.mean(a200[m]) * 100, 0), tracked=len(tpn), shown=len(shown), fresh=int(sum(1 for i in shown if uage[i] == 0)), outside=outside,
                              cut=r1(cut, 1) if cut >= 0 else None, lead=U[tpn[0]]['s'] if tpn else '', lead_ret=r1(ret[tpn[0]] * 100, 1) if tpn else None,
                              next=' · '.join(U[i]['s'] for i in tpn[1:5])))
    def row(i):
        u = U[i]; k = k_of[i]; G = lambda key, nd=1, mul=1.0: r1(R[key][k] * mul, nd)
        o = dict(rank=rank[i], sym=u['s'], name=u['n'], sector=u['sec'], industry=u['ind'], exch=u['ex'], idx=u.get('idx', ''),
                 mcap=r1(mcn[i], 2), dv=r1(dv[i], 1), px=G('px', 2), base=G('base', 2), ret=r1(ret[i] * 100, 1),
                 comp=r1(comp[i], 1), rpct=r1(rp[i], 1), tpct=r1(tp[i], 1), trend=r1(trend[i], 1), align=int(R['align'][k]), above=int(R['above'][k]), slope=int(R['slope'][k]),
                 pctb=G('pctb', 2), bw=G('bw', 1, 100), stay=G('bb_stay', 0, 100), persist=G('persist', 0, 100), up=int(np.nan_to_num(R['up_months'][k])), conc=G('conc', 0, 100),
                 hist=int(u.get('hist', 0)), q=quality[k], tier=tname.get(tk[i], ''), tkey=str(tk[i]), trank=trank.get(i), tcomp=r1(tcomp[i], 1),
                 trpct=r1(trp[i], 1), ttpct=r1(ttp[i], 1), bbu=G('bb_up', 2), bbl=G('bb_lo', 2))
        o.update(r10=G('r10', 1, 100), r20=G('r20', 1, 100), r60=G('r60', 1, 100), st=G('st', 1), hi60=G('hi60', 1, 100), dtr=r1(R['dtr'][k], 1) if 'dtr' in R else None)
        if age[k]: o['asof'] = S2[li[k]].isoformat()
        for key in months: o['mo_' + key.replace('-', '_')] = r1(R['mo_' + key][k] * 100, 1) if 'mo_' + key in R else None
        for w in core.MAS:
            o['ma%d' % w] = G('ma%d' % w, 2); o['d%d' % w] = G('d%d' % w, 1, 100); o['a%d' % w] = int(bool(np.isfinite(R['ma%d' % w][k]) and R['px'][k] > R['ma%d' % w][k]))
        return o
    top = [row(i) for i in order]
    dump(top, os.path.join(out, 'top.json')); dump(tier_rows, os.path.join(out, 'tiers.json'))
    W = 330; s0 = max(0, T2 - W); ser = [dict(sym='_dates', c=','.join(x.isoformat() for x in S2[s0:]))]
    for k, s in enumerate(tsym):
        r = dict(sym=s, c=','.join(fpx(x) for x in A2[s0:, k])); xs = sorted(d.isoformat() for d in xint[k] if d >= S2[s0])
        if xs: r['x'] = ','.join(xs)
        ser.append(r)
    dump(ser, os.path.join(out, 'series.json'))
    # fetch priority for the next run: best rank first, whether overall or inside its tier; then the tracked names outside the ranking
    pri = sorted(order, key=lambda i: (min(rank[i], trank.get(i, 10 ** 6), sbest.get(i, 10 ** 6)), rank[i]))
    ranked = {U[i]['s'] for i in order}; rest = [s for s in tsym if s not in ranked]
    open(os.path.join(out, 'tracked.txt'), 'w').write('\n'.join('%s %s' % (x, U[ui[x]]['ex'] if x in ui else '') for x in [U[i]['s'] for i in pri] + rest) + '\n')
    t100 = set(order[:100])
    def grp(key, kind, minn):
        gmap = {}
        for i in np.where(el)[0]: gmap.setdefault(U[i][key], []).append(i)
        rows = []
        for name, js in gmap.items():
            if len(js) < minn: continue
            js = np.array(js); w = np.nan_to_num(mcn[js]); rr = ret[js]; best = js[np.nanargmax(comp[js])]
            rows.append(dict(kind=kind, name=name, n=int(len(js)), med=r1(np.nanmedian(rr) * 100, 1), avg=r1(np.nanmean(rr) * 100, 1),
                             capw=r1(np.nansum(rr * w) / w.sum() * 100, 1) if w.sum() > 0 else None, up=r1(np.mean(rr > 0) * 100, 0), a50=r1(np.mean(a50[js]) * 100, 0),
                             a200=r1(np.mean(a200[js]) * 100, 0), trend=r1(np.nanmean(trend[js]), 1), t90=int((trend[js] >= 90).sum()), top=int(sum(1 for i in js if i in t100)), lead=U[best]['s']))
        return sorted(rows, key=lambda r: -r['med'])
    dump(grp('sec', 'sector', 10) + grp('ind', 'industry', 12), os.path.join(out, 'sectors.json'))
    T100 = np.array(order[:100]); base = dt.date.fromisoformat(info0['base'])
    nf = int(sum(1 for i in order if uage[i] == 0)); elf = int((el & isf & (uage == 0)).sum())
    info = dict(asof=S2[-1].isoformat(), scan=info0['scan'], base=info0['base'], since='%d월 이후' % (base.month % 12 + 1), months=','.join(months),
                universe=int(el.sum()), tracked=len(order), fresh=nf, stale=len(order) - nf, fresh_share=r1(elf / max(1, int(el.sum())) * 100, 0), tier_top=core.TIER_TOP,
                min_dv=core.MIN_DV / 1e6, min_px=core.MIN_PX,
                u_med=r1(np.nanmedian(ret[el]) * 100, 1), u_p90=r1(np.nanpercentile(ret[el], 90) * 100, 1), u_up=r1(np.mean(ret[el] > 0) * 100, 0), u_t90=int((trend[el] >= 90).sum()),
                u_a200=r1(np.mean(a200[el]) * 100, 0), u_a50=r1(np.mean(a50[el]) * 100, 0), t_med=r1(np.nanmedian(ret[T100]) * 100, 1), t_avg=r1(np.nanmean(ret[T100]) * 100, 1),
                t_trend=r1(np.nanmean(trend[T100]), 1), cut=r1(comp[T100[-1]], 1), cut_ret=r1(np.nanmin(ret[T100]) * 100, 1), lead=U[T100[0]]['s'], lead_ret=r1(ret[T100[0]] * 100, 1),
                lead_comp=r1(comp[T100[0]], 1), official=int(sum(1 for i in order if quality[k_of[i]] == 'official')), interp=int(sum(1 for i in order if quality[k_of[i]].startswith('interp'))),
                outside=int(sum(r['outside'] for r in tier_rows)), recent=int(live.sum()), recent_q=int(qual.sum()), st_gate=core.ST_GATE, built=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'))
    dump([info], os.path.join(out, 'meta.json'))
    print('as of', S2[-1], '| tracked', n, '| ranked', len(order), '| fresh', nf, '| waiting', len(order) - nf, '| top100 cut', info['cut'], '| months', len(months))
    print('tiers (shown/fresh/outside):', ' '.join('%s %d/%d/%d' % (r['key'], r['shown'], r['fresh'], r['outside']) for r in tier_rows))
    print('issues:', issues[:40], '...' if len(issues) > 40 else '')
    print('top 10:', [(r['sym'], r['ret'], r['trend'], r['comp']) for r in top[:10]])
    print('recent (20 sessions, trend score >= %d): %d of %d |' % (core.ST_GATE, int(qual.sum()), int(live.sum())), [(U[i]['s'], r1(rw[20][i] * 100, 1), r1(stv[i], 1)) for i in rlead[20]])

if __name__ == '__main__': main()
