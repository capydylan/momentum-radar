#!/usr/bin/env python3
"""Full-universe scan: panel (from build_panel.py) -> state/universe.json, state/series.json, state/cands.json
usage: scan.py <panel.pkl> <state_dir> [--idx <dir with constituents-*.csv>]"""
import sys, os, json, pickle, math, re, csv, collections, difflib, datetime as dt
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core

def dump(rows, path):
    with open(path, 'w', encoding='utf-8') as f:
        f.write('[\n' + ',\n'.join(json.dumps(r, ensure_ascii=False, separators=(',', ':')) for r in rows) + '\n]\n')
def fnum(x, n): return None if x is None or not np.isfinite(x) else round(float(x), n)
def fpx(x): return '' if not np.isfinite(x) else ('%.4f' % x if x < 100 else '%.2f' % x)

def stitch(P, V, M, C, syms, meta, keep, S):
    """a new symbol that starts right after an old one stops, with the same company fingerprint, inherits its history"""
    T, N = P.shape
    has = ~np.isnan(P)
    first = np.where(has.any(0), has.argmax(0), -1); lastv = np.where(has.any(0), T - 1 - has[::-1].argmax(0), -1)
    ended = collections.defaultdict(list)
    for j in range(N):
        if keep[j] and 0 <= lastv[j] < T - 1: ended[lastv[j]].append(j)
    out = []
    for j in range(N):
        t0 = first[j]
        if not keep[j] or t0 <= 3: continue
        mb = meta[syms[j]]; cands = []
        for back in (1, 2, 3):
            for a in ended.get(t0 - back, []):
                ma_ = meta[syms[a]]; pa, pb = P[lastv[a], a], P[t0, j]; ca, cb = M[lastv[a], a], M[t0, j]
                if not (pa == pa and pb == pb and ca == ca and cb == cb): continue
                same = ma_['industry'] == mb['industry'] and ma_['sector'] == mb['sector'] and ma_['country'] == mb['country']
                nm = difflib.SequenceMatcher(None, ma_['name'].lower()[:28], mb['name'].lower()[:28]).ratio()
                if abs(math.log(pb / pa)) < 0.20 and abs(math.log(cb / ca)) < 0.20 and same and (nm > 0.55 or ma_['ipoyear'] == mb['ipoyear'] != ''):
                    cands.append(a)
        if len(cands) == 1:
            a = cands[0]; out.append((syms[a], syms[j]))
            P[:t0, j] = P[:t0, a]; V[:t0, j] = V[:t0, a]; M[:t0, j] = M[:t0, a]; C[:t0, j] = C[:t0, a]
    return out

def root(n): return re.sub(r'\s+(class [a-c]\b.*|common stock.*|ordinary shares.*|capital stock.*|american depositary.*)$', '', n.strip(), flags=re.I).lower()

def main():
    panel, out = sys.argv[1:3]
    idxdir = sys.argv[sys.argv.index('--idx') + 1] if '--idx' in sys.argv else None
    os.makedirs(out, exist_ok=True)
    d = pickle.load(open(panel, 'rb'))
    S, syms, P, V, M, C, meta = d['sessions'], d['syms'], d['P'], d['V'], d['M'], d['C'], d['meta']
    T, N = P.shape
    keep = core.security_mask(syms, meta)
    st = stitch(P, V, M, C, syms, meta, keep, S)
    splits = core.detect_splits(P, C, M, S)
    A = core.ffill(core.adjust(core.official_close(P, C, S, splits), splits))
    R = core.score(core.metrics(A, np.nan_to_num(V), S), keep)
    el = R['elig']
    grp = {}
    for j in np.where(el)[0]: grp.setdefault(root(meta[syms[j]]['name']), []).append(j)
    dup = np.zeros(N, bool)
    for js in grp.values():
        for j in sorted(js, key=lambda j: -R['dv20'][j])[1:]: dup[j] = True
    mc = np.where(np.isfinite(M[-1]), M[-1], np.nanmax(M[-10:], 0)) / 1e9
    tkey = np.array([''] * N, dtype=object); tcomp = np.full(N, np.nan)
    for name, lo, hi, key in core.TIERS:
        m = el & (mc >= lo) & (mc < hi); tkey[m] = key
        tcomp[m] = np.sqrt(core.pct_rank(R['ret'], m) * core.pct_rank(R['trend'], m))[m]
    memb = {}
    if idxdir:
        for tag, fn in (('S&P500', 'constituents-sp500.csv'), ('NDX', 'constituents-nasdaq100.csv'), ('DOW', 'constituents-dowjones.csv')):
            p = os.path.join(idxdir, fn)
            if os.path.exists(p):
                for r in csv.DictReader(open(p, encoding='utf-8')): memb.setdefault(r['Symbol'].strip().replace('.', '/'), []).append(tag)
    # ---- candidates to follow with fresh closes: best overall, best in each size tier, plus names one bounce away
    ok = el & ~dup
    cur = np.where(ok, np.nan_to_num(R['comp'], nan=-1), -1)
    cands = [j for j in np.argsort(-cur)[:130] if ok[j]]
    al_fast = 2 + (R['ma20'] > R['ma50'] * 0.97)
    al_slow = (R['ma50'] > R['ma100']).astype(float) + (R['ma100'] > R['ma200']).astype(float)
    sl_slow = (np.nan_to_num(R['s100']) > -0.002).astype(float) + (np.nan_to_num(R['s200']) > -0.002).astype(float)
    t_max = np.maximum((al_fast + al_slow) * 5 + 24 + (2 + sl_slow) * 4 + 20 + 15 * np.nan_to_num(R['persist']), np.nan_to_num(R['trend']))
    tv = np.sort(R['trend'][el]); tp_max = np.searchsorted(tv, t_max, side='right') / len(tv) * 100
    pot = np.sqrt(np.minimum(100, np.nan_to_num(R['r_pct']) + 2) * np.minimum(100, tp_max))
    for name, lo, hi, key in core.TIERS:               # each tier shows its top TIER_TOP: follow those plus a buffer, or the whole tier when it is small
        m = ok & (tkey == key); nt = int(m.sum())
        k = nt if nt <= core.TIER_WHOLE else core.TIER_TOP + core.TIER_BUF
        cands += [j for j in np.argsort(-np.where(m, np.nan_to_num(tcomp, nan=-1), -1))[:k] if m[j]]
        if nt > core.TIER_WHOLE:
            seen = set(cands); trp = core.pct_rank(R['ret'], m)
            cands += [j for j in np.argsort(-np.where(m, pot, -1)) if m[j] and j not in seen and trp[j] >= 88 and R['px'][j] > R['ma50'][j]][:10]
    seen = set(cands)
    cands += [j for j in np.argsort(-np.where(ok, pot, -1)) if ok[j] and j not in seen and R['r_pct'][j] >= 93 and R['px'][j] > R['ma50'][j]][:25]
    # ---- names strong on the short windows: short-term trend holding, best return over the last 10/20/60 sessions, overall and in each size tier
    stq = ok & (np.nan_to_num(R['st'], nan=-1) >= core.ST_GATE)
    for w in core.ST_WINS:
        v = np.where(stq & np.isfinite(R['r%d' % w]), R['r%d' % w], -9.0)
        cands += [j for j in np.argsort(-v)[:core.ST_TOP] if v[j] > -9]
        for name, lo, hi, key in core.TIERS:
            if int((ok & (tkey == key)).sum()) > core.TIER_WHOLE: cands += [j for j in np.argsort(-np.where(tkey == key, v, -9.0))[:core.ST_TIER] if v[j] > -9 and tkey[j] == key]
    cands = list(dict.fromkeys(int(j) for j in cands))
    rows = []
    for j in range(N):
        if not keep[j] or not np.isfinite(A[-1, j]): continue
        s = syms[j]; m = meta[s]
        rows.append(dict(s=s, n=re.sub(r'\s+(Class [A-C] )?(Common Stock|Ordinary Shares?|Common Shares|American Depositary Shares?).*$', '', m['name']).strip(),
                         sec=m['sector'] or '기타', ind=m['industry'] or '기타', ex=m['exch'], idx='·'.join(memb.get(s, [])), mc=fnum(mc[j], 3), px=fnum(R['px'][j], 4),
                         ret=fnum(R['ret'][j], 4), trend=fnum(R['trend'][j], 2), dv=fnum(R['dv20'][j] / 1e6, 2), el=int(el[j]), dup=int(dup[j]), tk=str(tkey[j]),
                         a50=int(bool(R['px'][j] > R['ma50'][j])), a200=int(bool(R['px'][j] > R['ma200'][j])), hist=int(R['hist'][j])))
    dump(rows, os.path.join(out, 'universe.json'))
    W = 330; s0 = max(0, T - W)
    ser = [dict(sym='_dates', c=','.join(x.isoformat() for x in S[s0:]))] + [dict(sym=syms[j], c=','.join(fpx(x) for x in A[s0:, j])) for j in cands]
    dump(ser, os.path.join(out, 'series.json'))
    json.dump(dict(scan=S[-1].isoformat(), base=core.BASE.isoformat(), cands=[syms[j] for j in cands], stitched=st), open(os.path.join(out, 'scan.json'), 'w'), ensure_ascii=False)
    print('scan', S[-1], '| eligible', int(el.sum()), '| candidates', len(cands), '| ret p50/p90/p98: %.1f/%.1f/%.1f%%' % tuple(np.nanpercentile(R['ret'][el], q) * 100 for q in (50, 90, 98)))
    print('top 15:', [(syms[j], round(float(R['ret'][j] * 100)), round(float(R['trend'][j]))) for j in np.argsort(-cur)[:15]])

if __name__ == '__main__': main()
