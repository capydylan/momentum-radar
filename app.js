(function () {
  const root = document.querySelector('.mr'); if (!root || !window.dash) return;
  const $$ = (s) => Array.from(root.querySelectorAll(s));
  const TABS = ['overview', 'top100', 'recent', 'sectors', 'chart', 'method'];
  const MAS = [5, 10, 20, 50, 100, 200];
  const COL = { 5: '#e9b656', 10: '#ea9ac2', 20: '#5fd4bd', 50: '#7aa2f7', 100: '#b79cf5', 200: '#f2787c' };
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const st = { tab: 'overview', sort: 'rank', dir: 1, q: '', sector: '', idx: '', tier: '', bench: false, rw: 20, rtier: '', rnew: false, rsort: 'rr', rdir: 1, sym: null, range: 126, lines: { 5: 1, 10: 1, 20: 1, 50: 1, 100: 1, 200: 1, bb: 1 } };
  const sign = (v, d) => (v > 0 ? '+' : '') + v.toFixed(d);
  const F = {
    txt: (v) => (v == null ? '—' : String(v)),
    int: (v) => (v == null ? '—' : String(Math.round(v))),
    num1: (v) => (v == null ? '—' : v.toFixed(1)),
    num2: (v) => (v == null ? '—' : v.toFixed(2)),
    pct: (v) => (v == null ? '—' : sign(v, 1) + '%'),
    pct0: (v) => (v == null ? '—' : v.toFixed(0) + '%'),
    usd: (v) => (v == null ? '—' : '$' + v),
    usdm: (v) => (v == null ? '—' : '$' + v + 'M'),
    date: (v) => { if (!v) return '—'; const p = String(v).split('-'); return MON[+p[1] - 1] + ' ' + +p[2] + ', ' + p[0]; },
  };
  const rows = (id) => { const d = dash.data(id); return d.status === 'ok' ? d.data : null; };
  const stat = (id) => dash.data(id).status;
  function h(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function msgRow(el, text) { const tr = h('tr'); const td = h('td', 'l', text); td.colSpan = 20; tr.append(td); el.append(tr); }
  const byRank = (a) => a.slice().sort((x, y) => x.rank - y.rank);
  const md = (v) => +String(v).slice(5, 7) + '/' + +String(v).slice(8, 10);

  // ---------- single figures from the summary row
  dash.draw('m', (el) => {
    const s = stat('meta'); el.classList.toggle('dash-skeleton', s === 'loading');
    const r = rows('meta'); el.textContent = r && r.length ? F[el.dataset.fmt || 'txt'](r[0][el.dataset.field]) : '—';
  });
  dash.calc('leadind', {
    inputs: ['top'], title: 'Top 100 최다 업종', description: '종합 순위 100위 안 종목을 업종별로 세어 가장 많은 업종과 그 종목 수',
    fn: (top) => { const c = {}; top.filter((r) => r.rank <= 100).forEach((r) => { c[r.industry] = (c[r.industry] || 0) + 1; }); const e = Object.entries(c).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1))[0]; return e ? [{ name: e[0], n: e[1] }] : []; },
  });
  dash.draw('leadind', (el) => { const d = dash.data('leadind'); el.classList.toggle('dash-skeleton', d.status === 'loading'); el.textContent = d.status === 'ok' && d.data && d.data.length ? d.data[0].name : '—'; });
  dash.draw('leadindn', (el) => { const d = dash.data('leadind'); el.textContent = d.status === 'ok' && d.data && d.data.length ? String(d.data[0].n) : '—'; });

  // ---------- ranking table
  function heat(v) { if (v == null) return 'transparent'; const a = Math.min(1, Math.abs(v) / 40) * 0.5 + 0.06; return v >= 0 ? 'rgba(95,212,189,' + a.toFixed(2) + ')' : 'rgba(242,120,124,' + a.toFixed(2) + ')'; }
  function bar(td, frac, color) { const b = h('span', 'mr-bar'); const i = h('i'); i.style.width = Math.round(Math.max(0, Math.min(1, frac)) * 100) + '%'; if (color) i.style.background = color; b.append(i); td.append(b); }
  const CELL = {
    rank: (r) => h('td', '', String(TM ? r.trank : r.rank)),
    sym: (r) => { const td = h('td', 'l'); const b = h('button', 'mr-tk', r.sym); b.type = 'button'; b.dataset.sym = r.sym; td.append(b); if (r.asof) { const w = h('span', 'mr-stale', md(r.asof)); w.title = r.asof + ' 종가 기준 · 최신 종가 수집 대기'; td.append(w); } if (r.idx) td.append(h('span', 'mr-idx', r.idx)); return td; },
    name: (r) => { const td = h('td', 'l n', r.name); td.title = r.name; return td; },
    industry: (r) => { const td = h('td', 'l s', r.industry); td.title = r.sector + ' · ' + r.industry; return td; },
    comp: (r) => { const v = TM ? r.tcomp : r.comp; const td = h('td', '', F.num1(v)); bar(td, (v - 80) / 20); return td; },
    ret: (r) => h('td', r.ret >= 0 ? 'mr-teal' : 'mr-red', F.pct(r.ret)),
    trend: (r) => { const td = h('td', '', F.num1(r.trend)); bar(td, r.trend / 100, r.trend < 70 ? 'var(--amber)' : ''); return td; },
    align: (r) => h('td', '', String(r.align)),
    dots: (r) => { const td = h('td'); const w = h('span', 'mr-dots'); MAS.forEach((n) => w.append(h('i', r['ma' + n] == null ? 'na' : r['a' + n] ? 'on' : ''))); td.append(w); td.setAttribute('aria-label', '이평선 6개 중 ' + r.above + '개 위'); return td; },
    pctb: (r) => h('td', '', F.num2(r.pctb)),
    persist: (r) => h('td', '', F.pct0(r.persist)),
    mcap: (r) => h('td', '', F.num2(r.mcap)),
    dv: (r) => h('td', '', F.num1(r.dv)),
  };
  const moCell = (k) => (r) => { const td = h('td'); const s = h('span', 'mr-heat', r[k] == null ? '—' : sign(r[k], 1)); s.style.background = heat(r[k]); td.append(s); return td; };
  function months() { const m = rows('meta'); const v = m && m.length && m[0].months ? String(m[0].months).split(',') : []; return v.slice(-7).map((k) => ({ f: 'mo_' + k.replace('-', '_'), label: +k.slice(5) + '월' })); }
  const HEAD = { rank: ['#', 1], sym: ['Ticker', 1, 'l'], name: ['Company', 0, 'l'], industry: ['Industry', 1, 'l'], comp: ['종합', 1], ret: ['6월 이후', 1], trend: ['추세점수', 1], align: ['정배열', 1], dots: ['이평 상회', 0], pctb: ['%B', 1], persist: ['50일선 위', 1], mcap: ['시총($B)', 1], dv: ['거래대금($M)', 1] };
  function expand(cols) { const out = []; cols.forEach((c) => { if (c === 'months') months().forEach((m) => out.push({ f: m.f, label: m.label, sort: 1, cell: moCell(m.f) })); else out.push({ f: c, label: HEAD[c][0], sort: HEAD[c][1], cls: HEAD[c][2], cell: CELL[c] }); }); return out; }
  function buildHead(tr, cols, attr) {
    const on = attr === 'rsort' ? st.rsort : st.sort, dir = attr === 'rsort' ? st.rdir : st.dir;
    tr.replaceChildren(...cols.map((c) => { const th = h('th', c.cls || ''); if (c.sort) { const b = h('button', 'mr-sort', c.label); b.type = 'button'; b.dataset[attr || 'sort'] = c.f; th.append(b); if (on === c.f) th.setAttribute('aria-sort', dir === 1 ? 'ascending' : 'descending'); } else th.textContent = c.label; return th; }));
  }
  let TM = false;                     // tier mode: rank and score re-based inside one market-cap tier
  const TOPN = 100, TIERN = 100;
  function pick(all, limit) {
    if (limit) return byRank(all).filter((x) => x.rank <= limit);
    const RK = st.tier ? 'trank' : 'rank', cut = st.tier ? TIERN : TOPN;
    let r = all.filter((x) => x[RK] != null && (!st.tier || x.tkey === st.tier));
    if (!st.bench && !st.q) r = r.filter((x) => x[RK] <= cut);
    if (st.sector) r = r.filter((x) => x.sector === st.sector);
    if (st.idx) r = r.filter((x) => (x.idx || '').split('·').includes(st.idx));
    if (st.q) { const q = st.q.toLowerCase(); r = r.filter((x) => x.sym.toLowerCase().includes(q) || (x.name || '').toLowerCase().includes(q)); }
    const k = st.sort === 'rank' ? RK : st.sort === 'comp' && st.tier ? 'tcomp' : st.sort, d = st.dir;
    return r.sort((a, b) => { const x = a[k], y = b[k]; if (x == null && y == null) return a[RK] - b[RK]; if (x == null) return 1; if (y == null) return -1; return (typeof x === 'string' ? x.localeCompare(y) : x - y) * d || a[RK] - b[RK]; });
  }
  dash.draw('toprows', (el) => {
    const s = stat('top'); const all = rows('top'); el.replaceChildren();
    if (!all) { msgRow(el, s === 'error' ? '순위 데이터를 불러오지 못했습니다.' : '—'); return; }
    const lim = +el.dataset.limit || 0; const cols = expand(el.dataset.cols.split(',')); const list = pick(all, lim);
    const head = el.parentNode.querySelector('#mr-head'); if (head) buildHead(head, cols);
    if (!list.length) { msgRow(el, '조건에 맞는 종목이 없습니다.'); return; }
    TM = !lim && !!st.tier;
    list.forEach((r) => { const tr = h('tr', ((TM ? r.trank > TIERN : r.rank > TOPN) ? 'bench' : '') + (r.asof ? ' stale' : '')); tr.dataset.key = r.sym; cols.forEach((c) => tr.append(c.cell(r))); el.append(tr); });
    TM = false;
  });
  dash.draw('secopts', (sel) => {
    const all = rows('top') || []; const secs = Array.from(new Set(all.filter((r) => (st.tier ? r.tkey === st.tier && r.trank <= TIERN : r.rank <= TOPN)).map((r) => r.sector))).sort();
    if (st.sector && !secs.includes(st.sector)) st.sector = '';
    sel.replaceChildren(new Option('섹터 전체', ''), ...secs.map((s) => new Option(s, s))); sel.value = st.sector;
    sel.onchange = () => { st.sector = sel.value; dash.draw('toprows'); };
  });

  // ---------- Recent: return over the last 10/20/60 sessions x short-term trend
  const RW = { 10: '2주', 20: '1개월', 60: '3개월' }, RTOP = 100, RTIER = 50;
  const gate = () => { const m = rows('meta'); return m && m.length && m[0].st_gate != null ? m[0].st_gate : 70; };
  const pc = (f) => (r) => h('td', (r[f] == null ? '' : r[f] >= 0 ? 'mr-teal' : 'mr-red') + (r._w === f ? ' mr-sel' : ''), F.pct(r[f]));
  const RCELL = {
    rr: (r) => h('td', '', r._rr == null ? '—' : String(r._rr)), sym: CELL.sym, name: CELL.name, industry: CELL.industry, dots: CELL.dots, mcap: CELL.mcap, ret: CELL.ret,
    r10: pc('r10'), r20: pc('r20'), r60: pc('r60'),
    st: (r) => { const td = h('td', '', F.num1(r.st)); if (r.st != null) bar(td, r.st / 100, r.st < gate() ? 'var(--amber)' : ''); return td; },
    dtr: (r) => h('td', r.dtr == null ? '' : r.dtr > 0 ? 'mr-teal' : r.dtr < 0 ? 'mr-red' : '', r.dtr == null ? '—' : sign(r.dtr, 1)),
    hi60: (r) => h('td', r.hi60 != null && r.hi60 > -0.05 ? 'mr-amber' : '', r.hi60 == null ? '—' : r.hi60 > -0.05 ? '신고가' : F.pct(r.hi60)),
    rank0: (r) => h('td', r.rank <= TOPN ? 'mr-amber' : '', String(r.rank)),
  };
  const RHEAD = { rr: ['#', 1], sym: ['Ticker', 1, 'l'], name: ['Company', 0, 'l'], industry: ['Industry', 1, 'l'], r10: ['2주', 1], r20: ['1개월', 1], r60: ['3개월', 1], st: ['단기 추세', 1], dtr: ['추세 변화', 1], hi60: ['60일 고점 대비', 1], dots: ['이평 상회', 0], ret: ['6월 이후', 1], rank0: ['6월 순위', 1], mcap: ['시총($B)', 1] };
  function recentPick(all, limit) {
    const w = limit ? 20 : st.rw, tier = limit ? '' : st.rtier, rk = 'r' + w, g = gate();
    const scope = all.filter((x) => !x.asof && x[rk] != null && (!tier || x.tkey === tier));          // names with the latest close
    let r = scope.filter((x) => x.st != null && x.st >= g).sort((a, b) => b[rk] - a[rk] || a.rank - b.rank).map((x, i) => Object.assign({}, x, { _rr: i + 1, _w: rk }));
    if (limit) return r.slice(0, limit);
    if (st.rnew) r = r.filter((x) => x.rank > TOPN);
    if (st.q) {                                                // a search also shows names below the trend bar, unranked
      const q = st.q.toLowerCase(), hit = (x) => x.sym.toLowerCase().includes(q) || (x.name || '').toLowerCase().includes(q);
      r = r.filter(hit).concat(scope.filter((x) => hit(x) && !(x.st != null && x.st >= g) && !(st.rnew && x.rank <= TOPN)).map((x) => Object.assign({}, x, { _rr: null, _w: rk })));
    } else r = r.slice(0, tier ? RTIER : RTOP);
    const k = { rr: '_rr', rank0: 'rank' }[st.rsort] || st.rsort, d = st.rdir, ord = (x) => (x._rr == null ? 1e9 : x._rr);
    return r.sort((a, b) => { const x = a[k], y = b[k]; if (x == null && y == null) return ord(a) - ord(b); if (x == null) return 1; if (y == null) return -1; return (typeof x === 'string' ? x.localeCompare(y) : x - y) * d || ord(a) - ord(b); });
  }
  dash.draw('recentrows', (el) => {
    const s = stat('top'); const all = rows('top'); el.replaceChildren();
    if (!all) { msgRow(el, s === 'error' ? '순위 데이터를 불러오지 못했습니다.' : '—'); return; }
    const lim = +el.dataset.limit || 0; const cols = el.dataset.cols.split(',').map((c) => ({ f: c, label: RHEAD[c][0], sort: RHEAD[c][1], cls: RHEAD[c][2], cell: RCELL[c] }));
    const head = el.parentNode.querySelector('#mr-rhead'); if (head) buildHead(head, cols, 'rsort');
    const list = recentPick(all, lim);
    if (!list.length) { msgRow(el, all.some((x) => x.st != null) ? '조건에 맞는 종목이 없습니다.' : '단기 순위 데이터가 아직 없습니다.'); return; }
    list.forEach((r) => { const tr = h('tr', r._rr == null ? 'bench' : ''); tr.dataset.key = r.sym; cols.forEach((c) => tr.append(c.cell(r))); el.append(tr); });
  });
  dash.draw('recentcap', (el) => { el.textContent = '최근 ' + RW[st.rw] + ' 수익률 순 · 단기 추세점수 ' + gate() + '점 이상'; });

  // ---------- market-cap tiers
  dash.draw('tierrows', (el) => {
    const s = stat('tiers'); const all = rows('tiers'); el.replaceChildren();
    if (!all) { msgRow(el, s === 'error' ? '시총 구간 데이터를 불러오지 못했습니다.' : '—'); return; }
    all.forEach((r) => {
      const tr = h('tr'); tr.dataset.key = r.tier; const c = (v, cls) => h('td', cls || '', v);
      const lead = h('td', 'l'); if (r.lead) { const b = h('button', 'mr-tk', r.lead); b.type = 'button'; b.dataset.sym = r.lead; lead.append(b); } else lead.textContent = '—';
      tr.append(c(r.tier, 'l n'), c(String(r.n)), c(F.pct(r.med), r.med >= 0 ? 'mr-teal' : 'mr-red'), c(F.pct(r.p90)), c(F.pct(r.p98)), c(F.num1(r.tmed)), c(r.t90.toFixed(1) + '%'), c(F.pct0(r.a200)), c(r.fresh + '/' + r.shown, r.fresh < r.shown ? 'mr-amber' : ''), lead, c(F.pct(r.lead_ret), 'mr-teal'), c(r.next || '—', 'l s'));
      el.append(tr);
    });
  });

  // ---------- sector / industry tables
  dash.draw('secrows', (el) => {
    const s = stat('sectors'); const all = rows('sectors'); el.replaceChildren();
    if (!all) { msgRow(el, s === 'error' ? '섹터 데이터를 불러오지 못했습니다.' : '—'); return; }
    const full = el.dataset.full === '1'; let list = all.filter((r) => r.kind === el.dataset.kind); const lim = +el.dataset.limit; if (lim) list = list.slice(0, lim);
    list.forEach((r) => {
      const tr = h('tr'); tr.dataset.key = encodeURIComponent(r.kind) + ',' + encodeURIComponent(r.name); const c = (v, cls) => h('td', cls || '', v);
      tr.append(c(r.name, 'l n'), c(String(r.n)), c(F.pct(r.med), r.med >= 0 ? 'mr-teal' : 'mr-red'));
      if (full) tr.append(c(F.pct(r.avg)));
      tr.append(c(F.pct(r.capw)));
      if (full) tr.append(c(F.pct0(r.up)));
      tr.append(c(F.pct0(r.a50)), c(F.pct0(r.a200)), c(F.num1(r.trend)));
      if (full) tr.append(c(String(r.t90)));
      tr.append(c(String(r.top), r.top ? 'mr-amber' : ''), c(r.lead, 'l'));
      el.append(tr);
    });
  });

  // ---------- chart tab
  function cur() { const all = rows('top'); if (!all || !all.length) return null; return all.find((x) => x.sym === st.sym) || byRank(all)[0]; }
  dash.draw('tickers', (sel) => {
    const all = byRank(rows('top') || []); if (!st.sym && all.length) st.sym = all[0].sym;
    sel.replaceChildren(...all.map((r) => new Option(r.rank + '. ' + r.sym + ' — ' + r.name, r.sym))); sel.value = st.sym || '';
    sel.onchange = () => { st.sym = sel.value; chartAll(); };
  });
  dash.draw('charttitle', (el) => { const r = cur(); el.textContent = r ? r.sym + ' · ' + r.name : '—'; });
  function sma(a, n) { const o = new Array(a.length).fill(null); let s = 0, k = 0; for (let i = 0; i < a.length; i++) { if (a[i] == null) { s = 0; k = 0; continue; } s += a[i]; k++; if (k > n) { s -= a[i - n]; k = n; } if (k === n) o[i] = s / n; } return o; }
  const fp = (v) => (v >= 100 ? v.toFixed(0) : v >= 10 ? v.toFixed(1) : v.toFixed(2));
  dash.draw('pricechart', (el) => {
    const d = dash.data('series'); el.replaceChildren(); el.classList.toggle('dash-skeleton', d.status === 'loading');
    if (d.status !== 'ok') { el.append(h('p', 'mr-msg', d.status === 'error' ? '가격 데이터를 불러오지 못했습니다.' : '—')); return; }
    const r0 = cur(); if (r0 && !st.sym) st.sym = r0.sym;
    const dr = d.data.find((r) => r.sym === '_dates'), sr = d.data.find((r) => r.sym === st.sym);
    if (!dr || !sr) { el.append(h('p', 'mr-msg', '이 종목의 가격 시계열이 없습니다.')); return; }
    const dates = String(dr.c).split(','), px = String(sr.c).split(',').map((v) => (v === '' ? null : +v));
    const ma = {}; MAS.forEach((n) => { ma[n] = sma(px, n); });
    const up = [], lo = [];
    for (let i = 0; i < px.length; i++) { const m = ma[20][i]; if (m == null) { up.push(null); lo.push(null); continue; } let v = 0; for (let k = i - 19; k <= i; k++) v += (px[k] - m) * (px[k] - m); const sd = Math.sqrt(v / 20); up.push(m + 2 * sd); lo.push(m - 2 * sd); }
    const n = px.length, idx = d3.range(Math.max(0, n - st.range), n).filter((i) => px[i] != null);
    if (idx.length < 2) { el.append(h('p', 'mr-msg', '표시할 가격이 부족합니다.')); return; }
    const W = Math.max(320, el.clientWidth - 8), H = 420, m = { t: 14, r: 54, b: 28, l: 6 };
    const vals = []; idx.forEach((i) => { vals.push(px[i]); if (st.lines.bb && up[i] != null) vals.push(up[i], lo[i]); MAS.forEach((k) => { if (st.lines[k] && ma[k][i] != null) vals.push(ma[k][i]); }); });
    const x = d3.scaleLinear().domain([idx[0], idx[idx.length - 1]]).range([m.l, W - m.r]);
    const y = d3.scaleLinear().domain(d3.extent(vals)).nice().range([H - m.b, m.t]);
    const svg = d3.select(el).append('svg').attr('viewBox', '0 0 ' + W + ' ' + H).attr('height', H).attr('role', 'img')
      .attr('aria-label', st.sym + ' 분할 조정 종가와 5·10·20·50·100·200일 이동평균, 볼린저밴드');
    y.ticks(6).forEach((t) => { svg.append('line').attr('x1', m.l).attr('x2', W - m.r).attr('y1', y(t)).attr('y2', y(t)).attr('stroke', '#1b2838'); svg.append('text').attr('x', W - m.r + 8).attr('y', y(t) + 4).text(fp(t)); });
    let last = ''; const step = W < 520 && st.range > 130 ? 2 : 1; let mc = 0;
    idx.forEach((i) => { const mo = dates[i].slice(0, 7); if (mo !== last) { if (last && mc++ % step === 0) { svg.append('line').attr('x1', x(i)).attr('x2', x(i)).attr('y1', H - m.b).attr('y2', H - m.b + 5).attr('stroke', '#33475c'); svg.append('text').attr('x', x(i) + 4).attr('y', H - 8).text(+mo.slice(5) + '월'); } last = mo; } });
    const meta = rows('meta'); const base = meta && meta.length ? meta[0].base : null; const bi = base ? dates.indexOf(base) : -1;
    if (bi >= idx[0]) { svg.append('line').attr('x1', x(bi)).attr('x2', x(bi)).attr('y1', m.t).attr('y2', H - m.b).attr('stroke', '#e9b656').attr('stroke-dasharray', '4 4').attr('opacity', 0.7); svg.append('text').attr('x', x(bi) + 5).attr('y', m.t + 10).style('fill', '#e9b656').text(+base.slice(5, 7) + '/' + +base.slice(8, 10) + ' 기준'); }
    const path = (a) => d3.line().defined((i) => a[i] != null).x((i) => x(i)).y((i) => y(a[i]))(idx);
    if (st.lines.bb) {
      svg.append('path').attr('d', d3.area().defined((i) => up[i] != null).x((i) => x(i)).y0((i) => y(lo[i])).y1((i) => y(up[i]))(idx)).attr('fill', 'rgba(95,212,189,.07)');
      [up, lo].forEach((a) => svg.append('path').attr('d', path(a)).attr('fill', 'none').attr('stroke', '#4b6079').attr('stroke-dasharray', '3 3'));
    }
    MAS.slice().reverse().forEach((k) => { if (st.lines[k]) svg.append('path').attr('d', path(ma[k])).attr('fill', 'none').attr('stroke', COL[k]).attr('stroke-width', 1.3); });
    svg.append('path').attr('d', path(px)).attr('fill', 'none').attr('stroke', '#e7edf4').attr('stroke-width', 1.8);
    const li = idx[idx.length - 1]; const labs = []; MAS.forEach((k) => { if (st.lines[k] && ma[k][li] != null) labs.push({ t: String(k), yy: y(ma[k][li]), c: COL[k] }); });
    labs.sort((a, b) => a.yy - b.yy); for (let i = 1; i < labs.length; i++) if (labs[i].yy - labs[i - 1].yy < 11) labs[i].yy = labs[i - 1].yy + 11;
    labs.forEach((l) => svg.append('text').attr('x', W - m.r - 4).attr('y', Math.min(H - m.b - 2, l.yy + 4)).attr('text-anchor', 'end').style('fill', l.c).style('paint-order', 'stroke').style('stroke', '#121d2b').style('stroke-width', 3).text(l.t));
    svg.append('circle').attr('cx', x(li)).attr('cy', y(px[li])).attr('r', 3).attr('fill', '#e7edf4');
    const tip = h('div', 'mr-tip'); tip.hidden = true; el.append(tip);
    const cross = svg.append('line').attr('y1', m.t).attr('y2', H - m.b).attr('stroke', '#5b7089').attr('stroke-dasharray', '2 3').style('display', 'none');
    svg.append('rect').attr('x', m.l).attr('y', m.t).attr('width', W - m.l - m.r).attr('height', H - m.t - m.b).attr('fill', 'transparent')
      .on('pointermove', (ev) => {
        const i = idx[d3.bisectCenter(idx, x.invert(d3.pointer(ev)[0]))]; cross.style('display', null).attr('x1', x(i)).attr('x2', x(i));
        tip.replaceChildren(h('b', '', dates[i]), document.createElement('br'), '종가 ' + px[i].toFixed(2));
        MAS.forEach((k) => { if (ma[k][i] != null) { const s = h('span', '', k + '일 ' + ma[k][i].toFixed(2)); s.style.color = COL[k]; tip.append(document.createElement('br'), s); } });
        if (up[i] != null) tip.append(document.createElement('br'), 'BB ' + lo[i].toFixed(2) + ' – ' + up[i].toFixed(2));
        tip.hidden = false; tip.style.top = '20px'; tip.style.left = (x(i) + 190 > W ? Math.max(4, x(i) - 176) : x(i) + 16) + 'px';
      })
      .on('pointerleave', () => { cross.style('display', 'none'); tip.hidden = true; });
  });
  dash.draw('stats', (el) => {
    const s = stat('top'); const r = cur(); el.replaceChildren();
    if (!r) { el.append(h('p', 'mr-msg', s === 'error' ? '지표를 불러오지 못했습니다.' : '—')); return; }
    const w = 'sym=' + r.sym.replace(/[%&=]/g, encodeURIComponent);
    const mk = (tag, field, text, cls) => { const e = h(tag, cls || '', text); e.dataset.source = 'top'; e.dataset.field = field; e.dataset.where = w; return e; };
    const box = (label, main, small, wide) => { const b = h('div', 'mr-stat' + (wide ? ' w' : '')); b.append(h('p', '', label)); const v = h('b'); v.append(...[].concat(main)); b.append(v); if (small) { const sm = h('small'); sm.append(...[].concat(small)); b.append(sm); } return b; };
    const g = h('div', 'mr-stats');
    g.append(
      box('전체 순위', ['#', mk('span', 'rank', String(r.rank))], ['종합 ', mk('span', 'comp', F.num1(r.comp))]),
      box('구간 순위 · ' + (r.tier || '구간 없음'), r.trank == null ? ['—'] : ['#', mk('span', 'trank', String(r.trank))], r.tcomp == null ? '' : ['구간 종합 ', mk('span', 'tcomp', F.num1(r.tcomp))]),
      box('종가', [mk('span', 'px', F.num2(r.px))], ['6월 이후 ', mk('span', 'ret', F.pct(r.ret), r.ret >= 0 ? 'mr-teal' : 'mr-red')], true),
      box('수익률 백분위', [mk('span', 'rpct', F.num1(r.rpct))], ['기준가 ', mk('span', 'base', F.num2(r.base))]),
      box('추세 백분위', [mk('span', 'tpct', F.num1(r.tpct))], ['추세점수 ', mk('span', 'trend', F.num1(r.trend))]),
      box('정배열', [mk('span', 'align', String(r.align)), '/5'], ''),
      box('종가 > 이평선', [mk('span', 'above', String(r.above)), '/6'], ['기울기 ', mk('span', 'slope', String(r.slope)), '/4']),
      box('볼린저 %B', [mk('span', 'pctb', F.num2(r.pctb))], ['밴드폭 ', mk('span', 'bw', F.num1(r.bw)), '%']),
      box('중심선 위 마감 · 20일', [mk('span', 'stay', F.pct0(r.stay))], ''),
      box('50일선 위 지속 · 6월 이후', [mk('span', 'persist', F.pct0(r.persist))], ''),
      box('최대 월 기여도', [mk('span', 'conc', F.pct0(r.conc))], ['상승 월 ', mk('span', 'up', String(r.up)), '개']),
      box('최근 수익률 · 1개월', [mk('span', 'r20', F.pct(r.r20), r.r20 == null ? '' : r.r20 >= 0 ? 'mr-teal' : 'mr-red')], ['2주 ', mk('span', 'r10', F.pct(r.r10)), ' · 3개월 ', mk('span', 'r60', F.pct(r.r60))]),
      box('단기 추세점수', [mk('span', 'st', F.num1(r.st))], ['추세 변화 ', mk('span', 'dtr', r.dtr == null ? '—' : sign(r.dtr, 1)), ' · 60일 고점 ', mk('span', 'hi60', r.hi60 == null ? '—' : F.pct(r.hi60))])
    );
    const ms = months(); const mo = h('div', 'mr-stat w'); mo.append(h('p', '', '월별 수익률(%) · ' + ms.map((x) => x.label).join(' → '))); const mw = h('b');
    ms.forEach((x) => { const sp = mk('span', x.f, r[x.f] == null ? '—' : sign(r[x.f], 1), 'mr-heat'); sp.style.background = heat(r[x.f]); sp.style.marginRight = '3px'; sp.style.fontSize = '11.5px'; sp.style.minWidth = '44px'; mw.append(sp); }); mo.append(mw); g.append(mo);
    const mt = h('div', 'mr-stat w'); mt.append(h('p', '', '이동평균 · 종가 대비 괴리')); const tb = h('table', 'mr-ma'); const hd = h('tr'); ['이평선', '값', '괴리'].forEach((t) => hd.append(h('th', '', t))); tb.append(hd);
    MAS.forEach((k) => { const tr = h('tr'); const a = h('td', '', k + '일'); a.style.color = COL[k]; const d = mk('td', 'd' + k, r['d' + k] == null ? '—' : F.pct(r['d' + k]), r['d' + k] == null ? '' : r['d' + k] >= 0 ? 'mr-teal' : 'mr-red'); tr.append(a, mk('td', 'ma' + k, F.num2(r['ma' + k])), d); tb.append(tr); });
    const br = h('tr'); br.append(h('td', '', 'BB 상단 / 하단'), mk('td', 'bbu', F.num2(r.bbu)), mk('td', 'bbl', F.num2(r.bbl))); tb.append(br); mt.append(tb); g.append(mt);
    g.append(
      box('시총($B)', [mk('span', 'mcap', F.num2(r.mcap))], ''),
      box('거래대금($M) · 20일', [mk('span', 'dv', F.num1(r.dv))], ''),
      box('업종', [h('span', '', r.industry)], [r.sector + ' · ' + r.exch], true),
      box('종가 기준', [h('span', '', r.asof ? F.date(r.asof) + ' 종가 · 최신 종가 수집 대기' : r.q === 'official' ? '최신 공식 종가' : r.q ? '최신 종가 · 최근 20거래일 중 ' + String(r.q).replace('interp', '') + '일 보간' : '—')], ['상장 후 ' + r.hist + '거래일' + (r.hist < 200 ? ' · 200일선 없음' : '')], true)
    );
    el.append(g);
  });
  function chartAll() { dash.draw('tickers'); dash.draw('charttitle'); dash.draw('pricechart'); dash.draw('stats'); }

  // ---------- navigation and controls (listen, and set state attributes only)
  function show(tab, link) {
    if (!TABS.includes(tab)) return; st.tab = tab;
    $$('.mr-page').forEach((s) => { s.hidden = s.id !== tab; });
    $$('.mr-tabs [data-tab]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.tab === tab)));
    if (link) { try { dash.setLink(tab); } catch (e) { /* link is optional */ } }
    if (tab === 'top100') { dash.draw('secopts'); dash.draw('toprows'); } else if (tab === 'chart') chartAll(); else if (tab === 'sectors') dash.draw('secrows'); else if (tab === 'recent') { dash.draw('recentcap'); dash.draw('recentrows'); }
  }
  root.addEventListener('click', (e) => {
    const t = e.target.closest('[data-tab],[data-go],.mr-sort,.mr-tk,[data-range],[data-line],[data-rw]'); if (!t || !root.contains(t)) return;
    if (t.dataset.tab) show(t.dataset.tab, true);
    else if (t.dataset.go) show(t.dataset.go, true);
    else if (t.classList.contains('mr-sort') && t.dataset.rsort) {
      const k = t.dataset.rsort; if (st.rsort === k) st.rdir = -st.rdir; else { st.rsort = k; st.rdir = k === 'rr' || k === 'sym' || k === 'industry' || k === 'rank0' ? 1 : -1; }
      dash.draw('recentrows');
    } else if (t.dataset.rw) { st.rw = +t.dataset.rw; st.rsort = 'rr'; st.rdir = 1; $$('[data-rw]').forEach((b) => b.setAttribute('aria-pressed', String(b === t))); dash.draw('recentcap'); dash.draw('recentrows'); }
    else if (t.classList.contains('mr-sort')) {
      const k = t.dataset.sort; if (st.sort === k) st.dir = -st.dir; else { st.sort = k; st.dir = k === 'rank' || k === 'sym' || k === 'industry' ? 1 : -1; }
      dash.draw('toprows');
    } else if (t.classList.contains('mr-tk')) { st.sym = t.dataset.sym; show('chart', true); }
    else if (t.dataset.range) { st.range = +t.dataset.range; $$('[data-range]').forEach((b) => b.setAttribute('aria-pressed', String(b === t))); dash.draw('pricechart'); }
    else if (t.dataset.line) { const k = t.dataset.line; st.lines[k] = st.lines[k] ? 0 : 1; t.setAttribute('aria-pressed', String(!!st.lines[k])); dash.draw('pricechart'); }
  });
  const on = (sel, ev, fn) => $$(sel).forEach((e) => e.addEventListener(ev, () => fn(e)));
  on('#mr-q', 'input', (e) => { st.q = e.value.trim(); if (st.tab === 'recent') dash.draw('recentrows'); else if (st.tab !== 'top100') show('top100', true); else dash.draw('toprows'); });
  on('#mr-rtier', 'change', (e) => { st.rtier = e.value; st.rsort = 'rr'; st.rdir = 1; dash.draw('recentrows'); });
  on('#mr-rnew', 'change', (e) => { st.rnew = e.checked; dash.draw('recentrows'); });
  on('#mr-idx', 'change', (e) => { st.idx = e.value; dash.draw('toprows'); });
  on('#mr-tier', 'change', (e) => { st.tier = e.value; st.sort = 'rank'; st.dir = 1; dash.draw('secopts'); dash.draw('toprows'); });
  on('#mr-bench', 'change', (e) => { st.bench = e.checked; dash.draw('toprows'); });
  window.addEventListener('beforeprint', () => $$('.mr-page').forEach((s) => { s.hidden = false; }));
  window.addEventListener('afterprint', () => show(st.tab, false));
  const h0 = (location.hash || '').slice(1); if (TABS.includes(h0) && h0 !== 'overview') show(h0, false);
  window.addEventListener('hashchange', () => { const t = (location.hash || '').slice(1); if (TABS.includes(t) && t !== st.tab) show(t, false); });
})();
