#!/usr/bin/env python3
"""Two public mirrors of the Nasdaq stock screener (git histories) -> session-indexed panel.
usage: build_panel.py <rr_repo> <rr_blobs.txt> <ate_repo> <ate_blobs.txt> <out.pkl>"""
import subprocess, json, sys, collections, pickle, csv, io, datetime as dt
from zoneinfo import ZoneInfo
import numpy as np
NY = ZoneInfo('America/New_York')
HOL = {dt.date(2025,5,26),dt.date(2025,6,19),dt.date(2025,7,4),dt.date(2025,9,1),dt.date(2025,11,27),dt.date(2025,12,25),
       dt.date(2026,1,1),dt.date(2026,1,19),dt.date(2026,2,16),dt.date(2026,4,3),dt.date(2026,5,25),dt.date(2026,6,19),
       dt.date(2026,7,3),dt.date(2026,9,7),dt.date(2026,11,26),dt.date(2026,12,25),
       dt.date(2027,1,1),dt.date(2027,1,18),dt.date(2027,2,15),dt.date(2027,3,26),dt.date(2027,5,31),dt.date(2027,6,18),
       dt.date(2027,7,5),dt.date(2027,9,6),dt.date(2027,11,25),dt.date(2027,12,24)}
def is_sess(d): return d.weekday() < 5 and d not in HOL
def prev_sess(d):
    d -= dt.timedelta(days=1)
    while not is_sess(d): d -= dt.timedelta(days=1)
    return d
LAG_FROM = dt.date(2026, 9, 24)   # from this snapshot date on, the screener serves the previous session in the evening

def num(x):
    if x is None: return np.nan
    x = str(x).replace('$', '').replace(',', '').replace('%', '').strip()
    if x in ('', 'NA', 'N/A', '--', 'nan'): return np.nan
    try: return float(x)
    except ValueError: return np.nan

class Cat:
    def __init__(s, repo):
        s.p = subprocess.Popen(['git', '-C', repo, 'cat-file', '--batch'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    def get(s, oid):
        s.p.stdin.write((oid + '\n').encode()); s.p.stdin.flush()
        hdr = s.p.stdout.readline().split(); n = int(hdr[2]); data = s.p.stdout.read(n); s.p.stdout.read(1)
        return data

def main():
    rr_repo, rr_blobs, ate_repo, ate_blobs, out = sys.argv[1:6]
    meta = {}
    obs = {}      # session -> {sym: (px, vol, mcap, pct)}
    src = {}      # session -> source tag
    # ---------- mirror 1 (evening snapshots, 3 exchange files)
    by_commit = collections.OrderedDict()
    for l in open(rr_blobs):
        h, iso, path, oid = l.split(); by_commit.setdefault((iso, h), {})[path.split('/')[0]] = oid
    cat = Cat(rr_repo); log = []
    for (iso, h), files in sorted(by_commit.items()):
        t = dt.datetime.fromisoformat(iso).astimezone(NY); D = t.date()
        S = prev_sess(D) if D >= LAG_FROM else (D if is_sess(D) else None)
        if t.hour < 16: S = None
        if S is None or S in obs: log.append(('skip', iso, str(S))); continue
        day = {}
        for ex in ('nasdaq', 'nyse', 'amex'):
            if ex not in files: continue
            for r in json.loads(cat.get(files[ex])):
                s = (r.get('symbol') or '').strip()
                if not s: continue
                day[s] = (num(r.get('lastsale')), num(r.get('volume')), num(r.get('marketCap')), num(r.get('pctchange')))
                m = meta.get(s)
                if m is None or m['_s'] <= S:
                    meta[s] = dict(_s=S, name=(r.get('name') or '').strip(), sector=(r.get('sector') or '').strip(),
                                   industry=(r.get('industry') or '').strip(), country=(r.get('country') or '').strip(),
                                   ipoyear=(r.get('ipoyear') or '').strip(), exch=ex.upper())
        obs[S] = day; src[S] = 'A'
    # ---------- mirror 2 (morning snapshots, one csv)
    byc = collections.OrderedDict()
    for l in open(ate_blobs):
        h, iso, path, oid = l.split(); byc.setdefault((iso, h), {})[path] = oid
    cat2 = Cat(ate_repo); ate = []
    for (iso, h), files in sorted(byc.items(), key=lambda kv: dt.datetime.fromisoformat(kv[0][0])):
        t = dt.datetime.fromisoformat(iso).astimezone(NY); D = t.date()
        hm = t.hour + t.minute / 60
        if hm < 9.5: S = prev_sess(D)
        elif hm >= 16.25: S = prev_sess(D) if D >= LAG_FROM else (D if is_sess(D) else prev_sess(D))
        else: S = None
        v2 = 'data/v2/tickers.csv' in files
        rows = list(csv.DictReader(io.StringIO(cat2.get(files['data/v2/tickers.csv' if v2 else 'tickers/all.csv']).decode('utf-8', 'replace'))))
        day = {}
        for r in rows:
            s = (r.get('symbol') or '').strip()
            if not s: continue
            day[s] = (num(r.get('price')), num(r.get('volume')), num(r.get('market_cap') if v2 else r.get('marketCap')), num(r.get('percent_change')) if v2 else np.nan)
        ate.append((iso, t, S, day))
    # validate mirror 2 against mirror 1, fill sessions mirror 1 lacks
    agree = []
    for iso, t, S, day in ate:
        if S is None: continue
        if S in obs and src[S] == 'A':
            a = obs[S]; com = [s for s in day if s in a and day[s][0] == day[s][0] and a[s][0] == a[s][0]]
            if com: agree.append((str(S), iso, round(sum(1 for s in com if abs(day[s][0] / a[s][0] - 1) < 0.002) / len(com), 3), len(com)))
        elif S not in obs and len(day) > 3000:
            obs[S] = day; src[S] = 'B'
    sessions = sorted(obs)
    syms = sorted({s for d in obs.values() for s in d})
    ix = {s: i for i, s in enumerate(syms)}
    T, N = len(sessions), len(syms)
    P = np.full((T, N), np.nan, np.float64); V = np.full((T, N), np.nan); M = np.full((T, N), np.nan); C = np.full((T, N), np.nan)
    for ti, S in enumerate(sessions):
        for s, (p, v, m, c) in obs[S].items():
            j = ix[s]; P[ti, j] = p if p and p > 0 else np.nan; V[ti, j] = v; M[ti, j] = m if m and m > 0 else np.nan; C[ti, j] = c
    pickle.dump(dict(sessions=sessions, syms=syms, P=P, V=V, M=M, C=C, meta=meta, src=src), open(out, 'wb'), protocol=4)
    exp = []; x = sessions[0]
    while x <= sessions[-1]:
        if is_sess(x): exp.append(x)
        x += dt.timedelta(days=1)
    print('sessions', T, str(sessions[0]), '->', str(sessions[-1]), '| symbols', N)
    print('sessions from mirror B:', [str(s) for s in sessions if src[s] == 'B'])
    print('still missing sessions:', [str(x) for x in exp if x not in obs])
    low = [a for a in agree if a[2] < 0.9]
    print('mirror agreement: n=%d, median=%.3f, <0.9: %d' % (len(agree), float(np.median([a[2] for a in agree])), len(low)))
    for a in low[:25]: print('  low agreement', a)
    print('skipped A snapshots:', log)


if __name__ == '__main__': main()
