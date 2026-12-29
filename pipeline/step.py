#!/usr/bin/env python3
"""Daily refresh helper. Paths are relative to the repository root (the parent of this folder); work files go to .run/.

  step.py next [n_fc=7] [n_si=9]   < lines
      Records the quote lines given on stdin (one line per fetched page) and prints the pages to fetch next.
      line:  SYM|<date of newest row>|<closes, newest first, comma separated>|<date of oldest row>
      Refused, and retried on another page:
        - a line whose newest row is not the latest finished US session (a stored copy of the page);
        - a line whose rows do not sit on the stored closes of the same sessions (a skipped or misread row);
        - a line that differs from the stored closes by a constant ratio, until a second page shows the same ratio
          (a split is believed only when two pages agree; a dropped decimal point is not).
  step.py build
      Recomputes top.json, tiers.json, sectors.json, meta.json, series.json and tracked.txt in the repository root.
  step.py status
      Shows the latest finished session, the date of the published data and what is left to fetch.
"""
import sys, os, json, math, shutil, tempfile, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
RUN = os.environ.get('MR_RUN') or os.path.join(ROOT, '.run')
sys.path.insert(0, HERE)
from build_panel import prev_sess, is_sess, HOL
import update

FC = {'NASDAQ': 'NQ', 'NYSE': 'NY'}
ROWS = {'fc': 12, 'si': 5, 'sa': 9}
FILES = ('top.json', 'tiers.json', 'sectors.json', 'meta.json', 'series.json', 'tracked.txt')
UTC = dt.timezone.utc
PROMPT = {
    'fc': 'Reply with one line only, no $ signs and no thousands separators: <Date of row 1>|<Close (not Adjusted Close) of rows 1 to 12 '
          'of the Historical Prices table in table order, comma-separated>|<Date of row 12>',
    'si': 'Reply with one line only, no $ signs and no thousands separators: <Date of row 1>|<Close of rows 1 to 5 of the historical '
          'prices table in table order, comma-separated>|<Date of row 5>',
    'sa': 'Reply with one line only, no $ signs and no thousands separators: <Date of row 1>|<Close of rows 1 to 9 of the historical '
          'prices table in table order, comma-separated>|<Date of row 9>'}

def now_utc():
    s = os.environ.get('MR_NOW')
    return dt.datetime.fromisoformat(s).replace(tzinfo=UTC) if s else dt.datetime.now(UTC)

def expect_session():
    """the latest session whose close is at least half an hour old (21:30 UTC is after the close in winter and in summer time)"""
    now = now_utc(); d = now.date()
    while not (is_sess(d) and dt.datetime(d.year, d.month, d.day, 21, 30, tzinfo=UTC) <= now): d -= dt.timedelta(days=1)
    return d

def read_tracked():
    syms, exch = [], {}
    for l in open(os.path.join(ROOT, 'tracked.txt')):
        p = l.split()
        if p and not l.startswith('#'): syms.append(p[0].upper()); exch[p[0].upper()] = p[1].upper() if len(p) > 1 else ''
    return syms, exch

def read_series():
    """-> ({sym: {date: close}} for the last 15 sessions, {sym: last date with a close}, {sym: interpolated dates})"""
    SER = json.load(open(os.path.join(ROOT, 'series.json'), encoding='utf-8'))
    dates = [dt.date.fromisoformat(x) for x in SER[0]['c'].split(',')]
    px, last, xint = {}, {}, {}
    for r in SER[1:]:
        c = r['c'].split(','); s = r['sym']; i = len(c) - 1
        while i >= 0 and c[i] == '': i -= 1
        last[s] = dates[i] if i >= 0 else None
        px[s] = {dates[j]: float(c[j]) for j in range(max(0, i - 14), i + 1) if c[j] != ''}
        xint[s] = set(dt.date.fromisoformat(d) for d in str(r.get('x', '')).split(',') if d)
    return px, last, xint

def chain(d0, n):
    days = [d0]
    while len(days) < n: days.append(prev_sess(days[-1]))
    return days

def judge(sym, days, cl, px, last, xint, tight=False):
    """-> (verdict, ratio, sessions checked). verdict: 'ok', 'shape' (rows do not sit on the stored closes) or 'ratio' (constant factor off).
    tight: every checked row must equal the stored close up to rounding (used when the row dates of a line are in doubt)"""
    q = dict(zip(days, cl)); P = px.get(sym, {}); lk = last.get(sym); X = xint.get(sym, ())
    ov = [d for d in days if d in P and d not in X and d < lk] or [d for d in days if d in P and d not in X]
    if ov:
        rs = sorted(q[d] / P[d] for d in ov); r = rs[len(rs) // 2]
        if tight: return ('ok' if max(abs(math.log(x)) for x in rs) <= 0.01 + 0.012 / min(cl) else 'shape'), r, len(ov)
        if max(abs(math.log(x / r)) for x in rs) > 0.03: return 'shape', r, len(ov)
        return ('ok' if abs(math.log(r)) <= 0.02 else 'ratio'), r, len(ov)
    if lk is not None and lk in P:                       # no shared session: only a coarse check against the last stored close
        r = q[days[-1]] / P[lk]
        return ('ok' if abs(math.log(r)) <= math.log(1.6) else 'ratio'), r, 0
    return 'ok', 1.0, 0

def url(s, src, n, exch, tag):
    if src == 'fc': return 'https://www.financialcontent.com/quote/%s:%s/historical?d=%s%d' % (FC[exch[s]], s, tag, n)
    if src == 'si':
        p = s.lower().replace('/', '-')
        if n == 1: p = p[:1].upper() + p[1:]              # another spelling of the path is served fresh when the plain one is a stored copy
        elif n >= 2: p = p[:-1] + p[-1:].upper()
        return 'https://stockinvest.us/stock-price/' + p
    return 'https://stockanalysis.com/stocks/%s/history/?d=%s' % (s.lower().replace('/', '.'), tag)

def choose(s, prefer, hist, exch, cold=()):
    """next page for a symbol: a site not tried yet (the preferred one first), then other spellings, then one last-resort page; None = give up"""
    h = hist.get(s, []); fc_ok = exch.get(s) in FC and s.isalnum()
    if len(h) >= 2 and s in cold: return None            # a name without a close for over six sessions gets two tries a run
    for src in [prefer] + [x for x in ('fc', 'si') if x != prefer]:
        if src not in h and (src != 'fc' or fc_ok): return src
    if h.count('si') < 3: return 'si'
    if fc_ok and h.count('fc') < 2: return 'fc'
    if 'sa' not in h: return 'sa'
    return None

def stdin_lines():
    """the lines given on stdin; nothing when stdin is a terminal or an open pipe that stays silent"""
    if sys.stdin is None or sys.stdin.isatty(): return []
    try:
        import select
        if not select.select([sys.stdin], [], [], 1.0)[0]: return []
    except Exception: pass
    return list(sys.stdin)

def load_run(exp):
    os.makedirs(RUN, exist_ok=True)
    qf = os.path.join(RUN, 'quotes.txt'); kf = os.path.join(RUN, 'queue.json')
    st = json.load(open(kf)) if os.path.exists(kf) else None
    if not st or st.get('expect') != exp.isoformat():        # a new session: start a new run
        st = {'expect': exp.isoformat(), 'tag': now_utc().strftime('%y%m%d%H%M'), 'hist': {}, 'last': [], 'held': {}, 'seen': 0, 'ok': 0, 'old': 0}
        open(qf, 'w').close()
    have = {l.split('|')[0].strip().upper() for l in open(qf) if '|' in l}
    return st, qf, kf, have

def cmd_next(n_fc, n_si):
    exp = expect_session(); st, qf, kf, have = load_run(exp)
    syms, exch = read_tracked(); px, last, xint = read_series()
    if exp.year > max(d.year for d in HOL): print('! the holiday list in build_panel.py ends before %d: extend HOL' % exp.year)
    notes = []; said = set()
    for l in stdin_lines():
        l = l.strip()
        if not l or l.startswith('#') or '|' not in l: continue
        st['seen'] += 1
        try:
            sym, d0, cs, d1 = [x.strip() for x in l.split('|')]; sym = sym.upper(); said.add(sym)
            cl = [float(x.replace('$', '').strip()) for x in cs.split(',') if x.strip()]
            d0 = update.pdate(d0); d1 = update.pdate(d1)
        except Exception as e: notes.append('unreadable: %s (%s)' % (l[:70], e)); continue
        if sym not in exch: notes.append('%s: not a tracked symbol' % sym); continue
        if sym in have: continue
        if len(cl) < 3 or min(cl) <= 0: notes.append('%s: fewer than 3 closes or a bad price -> refused' % sym); continue
        if d0 != exp: st['old'] += 1; notes.append('%s: newest row is %s, not %s -> refused (stored copy or no trade)' % (sym, d0, exp)); continue
        days = chain(d0, len(cl))
        if days[-1] != d1:                                   # the stated last-row date does not fit the number of rows
            v, r, k = judge(sym, days, cl, px, last, xint, tight=True)
            if (v != 'ok' or k < 3) and chain(d0, len(cl) - 1)[-1] == d1:       # the oldest value may repeat the row before it
                cl = cl[:-1]; days = days[:-1]; v, r, k = judge(sym, days, cl, px, last, xint, tight=True)
            if v != 'ok' or k < 3: notes.append('%s: row dates do not fit and the stored closes do not confirm the rows -> refused' % sym); continue
        else: v, r, k = judge(sym, days, cl, px, last, xint)
        if v == 'shape': notes.append('%s: rows do not sit on the stored closes -> refused' % sym); continue
        if v == 'ratio':
            h = st['held'].get(sym)
            if not (h and abs(math.log(r / h)) < 0.02):
                st['held'][sym] = r; notes.append('%s: differs from the stored closes x%.4g -> held until a second page agrees' % (sym, r)); continue
            notes.append('%s: two pages agree on x%.4g against the stored closes -> accepted (split)' % (sym, r))
        open(qf, 'a').write('%s|%s|%s|%s\n' % (sym, d0.isoformat(), ','.join(('%.4f' % x).rstrip('0').rstrip('.') for x in cl), days[-1].isoformat()))
        have.add(sym); st['ok'] += 1
    hist = st['hist']; recent = set(chain(exp, 7)); cold = {s for s in syms if last.get(s) not in recent}
    todo = [s for s in syms if s not in have and last.get(s) != exp]
    flying = set(st['last']) - said - have
    cand = [s for s in todo if s not in flying]
    out = []; cnt = {'fc': 0, 'si': 0, 'sa': 0}; cap = {'fc': n_fc, 'si': n_si, 'sa': 1}; picked = set()
    def take(s, prefer):
        src = choose(s, prefer, hist, exch, cold)
        if src is None or cnt[src] >= cap[src]: return
        h = hist.setdefault(s, []); out.append((s, url(s, src, h.count(src), exch, st['tag']), ROWS[src], src)); h.append(src); cnt[src] += 1; picked.add(s)
    stop = st['seen'] >= 12 and st['old'] > 0.6 * st['seen']
    if stop:
        print('STOP: %d of %d pages still end before %s. The sources have not posted that session yet; nothing to publish now.' % (st['old'], st['seen'], exp))
    else:
        for s in cand:                                       # names that already failed once come first
            if hist.get(s): take(s, 'fc')
        win = set(chain(exp, ROWS['fc'])); gap = lambda s: bool(xint.get(s, set()) & win)
        fresh = [s for s in cand if not hist.get(s)]
        for s in fresh:                                      # best-ranked first on the 12-row page
            if cnt['fc'] >= cap['fc']: break
            take(s, 'fc')
        # the 5-row page: best-ranked names that have no interpolated session to repair, then the others from the bottom of the list
        for s in [s for s in fresh if not gap(s)] + [s for s in reversed(fresh) if gap(s)]:
            if cnt['si'] >= cap['si']: break
            if s not in picked: take(s, 'si')
    st['last'] = [s for s, _, _, _ in out]
    json.dump(st, open(kf, 'w'))
    gone = [s for s in todo if s not in picked and s not in flying and choose(s, 'fc', hist, exch, cold) is None]
    for x in notes: print('!', x)
    print('session %s | have %d | to go %d | in flight %d | given up %d %s' % (exp, len(have), len(todo) - len(gone), len(flying), len(gone), ' '.join(gone[:20])))
    for s, u, k, src in out: print('%s %s rows=%d' % (s, u, k))
    if stop: pass
    elif not out and not flying and st['seen']: print('DONE: nothing left to fetch. Run: step.py build')
    elif not out and not flying: print('nothing to fetch: every tracked name already has the %s close' % exp)

def cmd_build():
    exp = expect_session(); qf = os.path.join(RUN, 'quotes.txt')
    if not os.path.exists(qf) or not any('|' in l for l in open(qf)): sys.exit('nothing recorded in %s yet' % qf)
    tmp = tempfile.mkdtemp(prefix='mr_'); sd = os.path.join(tmp, 'state'); out = os.path.join(tmp, 'out'); os.makedirs(sd)
    for f in ('universe.json', 'scan.json'): shutil.copy(os.path.join(ROOT, 'state', f), sd)
    shutil.copy(os.path.join(ROOT, 'series.json'), sd)
    old = json.load(open(os.path.join(ROOT, 'meta.json'), encoding='utf-8'))[0]
    sys.argv = ['update.py', sd, qf, out]; update.main()
    new = json.load(open(os.path.join(out, 'meta.json'), encoding='utf-8'))[0]
    if new['asof'] < old['asof']: sys.exit('refused: the new data (%s) would be older than what is published (%s)' % (new['asof'], old['asof']))
    if new['tracked'] < 0.8 * old['tracked']: sys.exit('refused: only %d names ranked, %d before' % (new['tracked'], old['tracked']))
    for f in FILES: shutil.copy(os.path.join(out, f), os.path.join(ROOT, f))
    shutil.rmtree(tmp, ignore_errors=True)
    print('written to %s | data as of %s (was %s) | latest finished session %s | fresh %d of %d ranked' % (ROOT, new['asof'], old['asof'], exp, new['fresh'], new['tracked']))
    if new['asof'] != exp.isoformat(): print('! the data date is not the latest finished session: fewer than three names showed %s' % exp)

def cmd_status():
    exp = expect_session(); syms, exch = read_tracked(); px, last, xint = read_series()
    meta = json.load(open(os.path.join(ROOT, 'meta.json'), encoding='utf-8'))[0]
    n = sum(1 for s in syms if last.get(s) == exp); win = set(chain(exp, ROWS['fc']))
    print('latest finished session %s | published data as of %s | tracked %d | already at %s: %d | with an interpolated session in the last %d: %d'
          % (exp, meta['asof'], len(syms), exp, n, ROWS['fc'], sum(1 for s in syms if xint.get(s, set()) & win)))
    for k in ('fc', 'si', 'sa'): print('prompt for the %d-row page (%s): %s' % (ROWS[k], k, PROMPT[k]))

if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'status'
    if cmd == 'next': cmd_next(int(sys.argv[2]) if len(sys.argv) > 2 else 7, int(sys.argv[3]) if len(sys.argv) > 3 else 9)
    elif cmd == 'build': cmd_build()
    elif cmd == 'status': cmd_status()
    else: sys.exit(__doc__)
