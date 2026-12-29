/* Minimal stand-in for the dashboard runtime: loads the page's own JSON files and reruns drawings. */
(function () {
  const SRC = { top: 'top.json', series: 'series.json', sectors: 'sectors.json', meta: 'meta.json', tiers: 'tiers.json' };
  const store = {}, calcs = {}, draws = {};
  let queued = false;
  function schedule() { if (!queued) { queued = true; (window.requestAnimationFrame || setTimeout)(runAll); } }
  function load(id) {
    const s = (store[id] = { status: 'loading', data: [] });
    fetch(SRC[id], { cache: 'no-store' })
      .then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then((d) => { s.status = 'ok'; s.data = d; schedule(); })
      .catch((e) => { s.status = 'error'; s.message = String(e); schedule(); });
    return s;
  }
  function data(id) {
    const c = calcs[id];
    if (c) {
      const ins = c.inputs.map(data);
      if (ins.some((x) => x.status === 'error')) return { status: 'error', data: null };
      if (ins.some((x) => x.status !== 'ok')) return { status: 'loading', data: null };
      try { return { status: 'ok', data: c.fn.apply(null, ins.map((x) => x.data)) }; } catch (e) { return { status: 'error', data: null, message: String(e) }; }
    }
    if (!SRC[id]) return { status: 'missing', data: [] };
    return store[id] || load(id);
  }
  function run(name) {
    const fn = draws[name]; if (!fn) return;
    document.querySelectorAll('[data-draw="' + name + '"]').forEach((el) => { if (el.closest('[hidden]')) return; try { fn(el); } catch (e) { console.error('draw ' + name, e); } });
  }
  function runAll() { queued = false; Object.keys(draws).forEach(run); }
  window.dash = {
    data: data,
    calc: function (id, o) { calcs[id] = o; },
    draw: function (name, fn) { if (fn) { draws[name] = fn; schedule(); } else run(name); },
    setLink: function (name) { try { if (location.hash !== '#' + name) history.replaceState(null, '', '#' + name); } catch (e) { /* optional */ } },
    refresh: function (id) { delete store[id]; schedule(); },
  };
  let t; window.addEventListener('resize', function () { clearTimeout(t); t = setTimeout(runAll, 150); });
  if (window.MutationObserver) new MutationObserver(schedule).observe(document.documentElement, { attributes: true, attributeFilter: ['hidden'], subtree: true });   // a tab coming into view draws its parts
})();
