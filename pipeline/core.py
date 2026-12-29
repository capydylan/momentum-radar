#!/usr/bin/env python3
"""Momentum radar core: cleaning, split adjustment, MA/Bollinger trend metrics, composite ranking.
Pure numpy. Used by the first build and by every refresh."""
import numpy as np, re, math, datetime as dt, warnings
warnings.filterwarnings('ignore')

BASE = dt.date(2026, 5, 29)            # "6월부터" -> 5월 마지막 거래일 종가 대비
LAG_FROM = dt.date(2026, 9, 24)        # screener mirror serves T-1 from this snapshot date on
MAS = (5, 10, 20, 50, 100, 200)

def month_legs(sess):
    """calendar months after BASE up to the last session -> [(key 'YYYY-MM', index of that month's last session)]"""
    out = []; y, m = BASE.year, BASE.month
    while True:
        m += 1
        if m == 13: y, m = y + 1, 1
        idx = [i for i, s_ in enumerate(sess) if (s_.year, s_.month) == (y, m)]
        if not idx:
            if (y, m) > (sess[-1].year, sess[-1].month): break
            continue
        out.append(('%04d-%02d' % (y, m), idx[-1]))
    return out
MIN_PX, MIN_DV = 1.0, 1.0e6
TIER_TOP, TIER_BUF, TIER_WHOLE = 100, 20, 180
ST_WINS = (10, 20, 60)          # sessions of the short return windows (Recent)
ST_GATE = 70                    # short-term trend score a name needs to be listed under Recent
ST_TOP, ST_TIER = 150, 65       # short-window leaders followed after a scan: best overall and best in each size tier, per window      # 구간별 표시 순위 수, 추적 여유분, 이 수 이하인 구간은 통째로 추적
def tier_of(mc):
    """market cap in $B -> tier key ('' when unknown)"""
    if mc is None or not (mc == mc): return ''
    for name, lo, hi, key in TIERS:
        if lo <= mc < hi: return key
    return ''
TIERS = [('$1B 미만', 0, 1, '<1B'), ('$1–3B', 1, 3, '1-3B'), ('$3–5B', 3, 5, '3-5B'), ('$5–10B', 5, 10, '5-10B'), ('$10–30B', 10, 30, '10-30B'),
         ('$30–50B', 30, 50, '30-50B'), ('$50–100B', 50, 100, '50-100B'), ('$100B 이상', 100, 1e9, '100B+')]   # 시총 구간($B): (표시명, 하한, 상한, 키)            # 유동성 하한: 주가 $1, 20일 평균 거래대금 $1M

BAD_NAME = re.compile(r"\b(warrants?|units?|rights?|preferred|preference|notes?|debentures?|bonds?|"
                      r"subordinated|trust preferred|interest in a share|contingent value|cvr|"
                      r"etn|etf|fund|municipal|income trust|term trust)\b|%", re.I)
CEF_NAME = re.compile(r"(dividend|equity|opportunit(y|ies)|strategic|enhanced|premium|capital allocation|credit|floating rate|high yield) (trust|fund)|\bzones\b|closed[- ]end", re.I)
MLP_NAME = re.compile(r"common units?|limited partner|depositary units?", re.I)
NOT_MLP = re.compile(r"warrant|\brights?\b|preferred|\bnotes?\b|%|acquisition", re.I)
BAD_SYM = re.compile(r"\^|\.(WS|W|U|R)$|/(WS|W|U|R)$")

def security_mask(syms, meta):
    keep = np.zeros(len(syms), bool)
    for i, s in enumerate(syms):
        m = meta.get(s)
        if not m: continue
        nm = m.get('name', '')
        if BAD_SYM.search(s): continue
        if BAD_NAME.search(nm) or CEF_NAME.search(nm):
            if not (MLP_NAME.search(nm) and not NOT_MLP.search(nm)): continue
        if 'Trusts Except Educational' in m.get('industry', '') and not re.search(r'(reit|realty|properties|real estate)', nm, re.I): continue
        keep[i] = True
    return keep

HALF = (1.25, 4.0 / 3, 1.5, 2.5, 3.5, 7.5, 12.5)
def _snap(x, tol):
    """nearest clean split ratio to x within tol (log): integer k>=2, a few fractional ratios, or their reciprocals."""
    y = x if x >= 1 else 1.0 / x
    cands = [float(round(y))] if round(y) >= 2 else []
    cands += list(HALF)
    best = None
    for c in cands:
        e = abs(math.log(y / c))
        if e < tol and (best is None or e < best[0]): best = (e, c)
    if not best: return None
    return best[1] if x >= 1 else 1.0 / best[1]

def detect_splits(P, C, M, sessions):
    """-> {j: [(t, factor)]} ; prices before t are multiplied by factor (factor<1 forward split, >1 reverse).
    Three signals: q raw price ratio, ff = q / official % change (exchange-adjusted previous close), sr = jump in
    implied share count near t. A split is accepted when
      (b) sr is a clean ratio opposite to the price gap (large ratios alone; small ones need ff to agree), or
      (c) ff and sr agree with each other, or
      (a) ff itself is a clean ratio.
    A raw gap that none of these explains is a real move (news, dilution) and stays in the series."""
    T, N = P.shape
    SH = M / P
    q = np.full((T, N), np.nan); q[1:] = P[1:] / P[:-1]
    f = q / (1 + C / 100.0)
    cand = (np.abs(np.log(q)) > math.log(1.3)) | (np.abs(np.log(f)) > math.log(1.3))
    out = {}
    for t, j in zip(*np.where(cand)):
        qq, ff = q[t, j], f[t, j]
        if qq != qq or abs(math.log(qq)) < math.log(1.25): continue
        sr = np.nan
        for u in range(max(1, t - 2), min(T, t + 4)):
            a, b = SH[u - 1, j], SH[u, j]
            if a == a and b == b and a > 0 and b > 0:
                r = b / a
                if sr != sr or abs(math.log(r)) > abs(math.log(sr)): sr = r
        has_sr = sr == sr and abs(math.log(sr)) > math.log(1.2)
        has_ff = ff == ff and abs(math.log(ff)) > math.log(1.2)
        fac = None
        if has_sr and abs(math.log(qq * sr)) < 0.9:
            k = _snap(1.0 / sr, 0.015)
            agree = has_ff and abs(math.log(ff * sr)) < 0.05
            if k and (abs(math.log(k)) >= math.log(3) or agree or ff != ff): fac = k            # (b)
            elif agree: fac = ff                                                                    # (c)
        if fac is None and has_ff:
            k = _snap(ff, 0.003)
            if k: fac = k                                                                           # (a)
            elif abs(math.log(ff)) > math.log(1.8) and abs(C[t, j]) < 40:
                fac = _snap(ff, 0.05) or ff      # exchange reports a small move while the raw price gapped: corporate action
        if fac is not None and abs(math.log(fac)) > math.log(1.2):
            ev = out.setdefault(int(j), [])
            if not (ev and t - ev[-1][0] <= 3 and abs(math.log(ev[-1][1] / fac)) < 0.05): ev.append((int(t), float(fac)))
    return out

def official_close(P, C, sessions, splits):
    """In the lagged regime the mirror stores an extended-hours last sale; the next snapshot's % change is
    measured from the official close, so close[t-1] = last[t] / (1 + pct[t])."""
    O = P.copy(); T = len(sessions)
    split_at = {(t, j) for j, ev in splits.items() for t, _ in ev}
    stale = {dt.date(2026, 2, 4)}
    for t in range(1, T):
        s_prev = sessions[t - 1]
        if not (s_prev >= dt.date(2026, 9, 23) or s_prev in stale): continue
        imp = P[t] / (1 + C[t] / 100.0)
        ok = np.isfinite(imp) & (imp > 0) & np.isfinite(P[t - 1])
        ok &= np.abs(np.log(np.where(ok, imp / P[t - 1], 1.0))) < math.log(1.6)
        for j in [j for (tt, j) in split_at if tt == t]: ok[j] = False
        O[t - 1, ok] = imp[ok]
    return O

def adjust(O, splits):
    A = O.copy()
    for j, ev in splits.items():
        for t, fac in ev: A[:t, j] *= fac
    return A

def ffill(A, limit=5):
    A = A.copy(); T = A.shape[0]; gap = np.zeros(A.shape[1], int)
    for t in range(1, T):
        nanm = np.isnan(A[t]); can = nanm & ~np.isnan(A[t - 1]) & (gap < limit)
        A[t, can] = A[t - 1, can]; gap = np.where(can, gap + 1, 0)
    return A

def rmean(A, n):
    """rolling mean over n sessions; NaN unless all n present."""
    T = A.shape[0]; out = np.full(A.shape, np.nan)
    if T < n: return out
    X = np.where(np.isnan(A), 0.0, A); K = (~np.isnan(A)).astype(float)
    cs = np.vstack([np.zeros((1, A.shape[1])), np.cumsum(X, 0)]); ck = np.vstack([np.zeros((1, A.shape[1])), np.cumsum(K, 0)])
    s = cs[n:] - cs[:-n]; k = ck[n:] - ck[:-n]
    out[n - 1:] = np.where(k == n, s / n, np.nan)
    return out

def rstd(A, n):
    m = rmean(A, n); m2 = rmean(A * A, n)
    return np.sqrt(np.maximum(m2 - m * m, 0.0))

def metrics(A, V, sessions, te=None):
    """A: split-adjusted closes (T x N), V volumes. -> dict of per-symbol arrays as of session index te."""
    T, N = A.shape
    te = T - 1 if te is None else te
    A = A[:te + 1]; V = V[:te + 1]; sess = sessions[:te + 1]
    px = A[te]
    b = sess.index(BASE) if BASE in sess else None
    R = {}
    R['px'] = px
    R['base'] = A[b] if b is not None else np.full(N, np.nan)
    R['ret'] = px / R['base'] - 1
    ma = {n: rmean(A, n) for n in MAS}
    for n in MAS: R['ma%d' % n] = ma[n][te]
    # monthly legs (each calendar month since BASE; the last one is month-to-date)
    prev = R['base']; lrs = []; R['months'] = []
    for key, idx in (month_legs(sess) if b is not None else []):
        cur = A[idx]; R['mo_' + key] = cur / prev - 1; R['months'].append(key)
        lrs.append(np.log(cur / prev)); prev = cur
    lr = np.vstack(lrs) if lrs else np.full((1, N), np.nan)
    tot = np.nansum(lr, 0)
    R['up_months'] = np.nansum(lr > 0, 0).astype(float)
    R['conc'] = np.where(tot > 0, np.nanmax(lr, 0) / tot, np.nan)      # best month's share of total log gain
    # --- trend components
    pts = np.zeros(N); mx = np.zeros(N)
    pairs = [(5, 10), (10, 20), (20, 50), (50, 100), (100, 200)]
    al = np.zeros(N); aln = np.zeros(N)
    for a_, b_ in pairs:
        ok = np.isfinite(ma[a_][te]) & np.isfinite(ma[b_][te])
        al += np.where(ok & (ma[a_][te] > ma[b_][te]), 1, 0); aln += ok
    R['align'] = al; R['align_n'] = aln
    pts += al * 5; mx += aln * 5
    ab = np.zeros(N); abn = np.zeros(N)
    for n in MAS:
        ok = np.isfinite(ma[n][te]); ab += np.where(ok & (px > ma[n][te]), 1, 0); abn += ok
        R['d%d' % n] = px / ma[n][te] - 1
    R['above'] = ab; R['above_n'] = abn
    pts += ab * 4; mx += abn * 4
    sl = np.zeros(N); sln = np.zeros(N)
    for n, k in ((20, 5), (50, 5), (100, 10), (200, 10)):
        if te - k < 0: continue
        ok = np.isfinite(ma[n][te]) & np.isfinite(ma[n][te - k])
        up = ok & (ma[n][te] > ma[n][te - k]); sl += up; sln += ok
        R['s%d' % n] = np.where(ok, ma[n][te] / ma[n][te - k] - 1, np.nan)
    R['slope'] = sl; R['slope_n'] = sln
    pts += sl * 4; mx += sln * 4
    sd = rstd(A, 20); mid = ma[20]; up_ = mid + 2 * sd; lo_ = mid - 2 * sd
    R['bb_mid'] = mid[te]; R['bb_up'] = up_[te]; R['bb_lo'] = lo_[te]
    pb = (px - lo_[te]) / (up_[te] - lo_[te]); R['pctb'] = pb
    R['bw'] = (up_[te] - lo_[te]) / mid[te]
    w0 = max(0, te - 19)
    abv = (A[w0:te + 1] >= mid[w0:te + 1]) & np.isfinite(mid[w0:te + 1]); cnt = np.isfinite(mid[w0:te + 1]).sum(0)
    stay = np.where(cnt >= 10, abv.sum(0) / np.maximum(cnt, 1), np.nan); R['bb_stay'] = stay
    okb = np.isfinite(pb) & np.isfinite(stay)
    bbp = np.where(okb, 6 * (px >= mid[te]) + 9 * np.nan_to_num(stay) + 5 * np.clip(np.nan_to_num(pb), 0, 1), 0)
    R['bb_pts'] = np.where(okb, bbp, np.nan)
    pts += bbp; mx += okb * 20
    if b is not None:
        seg = slice(b + 1, te + 1)
        okp = np.isfinite(ma[50][seg]); cntp = okp.sum(0)
        per = np.where(cntp >= 20, ((A[seg] > ma[50][seg]) & okp).sum(0) / np.maximum(cntp, 1), np.nan)
    else: per = np.full(N, np.nan)
    R['persist'] = per
    # --- short window: returns over 5/10/20/60 sessions and a short-term trend score (100 points)
    for n in (5, 10, 20, 60):
        R['r%d' % n] = px / A[te - n] - 1 if te - n >= 0 else np.full(N, np.nan)
    w60 = A[max(0, te - 59):te + 1]; f60 = np.isfinite(w60)
    R['hi60'] = np.where(f60.any(0), px / np.where(f60, w60, -np.inf).max(0) - 1, np.nan)      # 0 = at the highest close of the last 60 sessions
    sp = np.zeros(N); sm = np.zeros(N)
    for a_, b_ in ((5, 10), (10, 20), (20, 50)):                       # short alignment, 8 each
        ok = np.isfinite(ma[a_][te]) & np.isfinite(ma[b_][te]); sp += 8 * (ok & (ma[a_][te] > ma[b_][te])); sm += 8 * ok
    for n in (5, 10, 20, 50):                                          # close above the line, 5 each
        ok = np.isfinite(ma[n][te]); sp += 5 * (ok & (px > ma[n][te])); sm += 5 * ok
    for n in (10, 20, 50):                                             # line higher than 5 sessions ago, 6 each
        if te - 5 < 0: continue
        ok = np.isfinite(ma[n][te]) & np.isfinite(ma[n][te - 5]); sp += 6 * (ok & (ma[n][te] > ma[n][te - 5])); sm += 6 * ok
    w1 = max(0, te - 9)
    c10 = np.isfinite(mid[w1:te + 1]).sum(0)
    stay10 = np.where(c10 >= 5, ((A[w1:te + 1] >= mid[w1:te + 1]) & np.isfinite(mid[w1:te + 1])).sum(0) / np.maximum(c10, 1), np.nan)
    oks = np.isfinite(pb) & np.isfinite(stay10)                        # Bollinger, 20
    sp += np.where(oks, 5 * (px >= mid[te]) + 7 * np.nan_to_num(stay10) + 8 * np.clip(np.nan_to_num(pb), 0, 1), 0); sm += 20 * oks
    okh = np.isfinite(R['hi60'])                                       # near the 60-session high, 18: 0 at 15% below, full at the high
    sp += np.where(okh, 18 * np.clip((np.nan_to_num(R['hi60']) + 0.15) / 0.15, 0, 1), 0); sm += 18 * okh
    R['st'] = np.where(sm >= 80, sp / np.maximum(sm, 1) * 100, np.nan)
    okp2 = np.isfinite(per); pts += np.where(okp2, 15 * np.nan_to_num(per), 0); mx += okp2 * 15
    R['trend'] = np.where(mx >= 60, pts / np.maximum(mx, 1) * 100, np.nan)
    R['trend_full'] = (mx >= 99.5)
    dv = A[max(0, te - 19):te + 1] * V[max(0, te - 19):te + 1]
    R['dv20'] = np.nanmean(dv, 0)
    R['hist'] = np.isfinite(A).sum(0).astype(float)
    return R

def pct_rank(x, mask):
    """percentile (0-100, average rank for ties) of x within mask; NaN outside."""
    out = np.full(len(x), np.nan); idx = np.where(mask & np.isfinite(x))[0]
    if len(idx) == 0: return out
    v = x[idx]; order = np.argsort(v, kind='mergesort'); ranks = np.empty(len(v)); ranks[order] = np.arange(1, len(v) + 1)
    # average ties
    sv = v[order]; i = 0
    while i < len(sv):
        k = i
        while k + 1 < len(sv) and sv[k + 1] == sv[i]: k += 1
        if k > i: ranks[order[i:k + 1]] = (i + 1 + k + 1) / 2.0
        i = k + 1
    out[idx] = (ranks - 0.5) / len(v) * 100
    return out

def score(R, keep):
    elig = keep & np.isfinite(R['ret']) & np.isfinite(R['trend']) & (R['px'] >= MIN_PX) & (R['dv20'] >= MIN_DV)
    R['elig'] = elig
    R['r_pct'] = pct_rank(R['ret'], elig)
    R['t_pct'] = pct_rank(R['trend'], elig)
    R['comp'] = np.sqrt(R['r_pct'] * R['t_pct'])
    return R
