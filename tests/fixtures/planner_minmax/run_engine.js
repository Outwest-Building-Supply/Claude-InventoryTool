// Run a planner page's script in node (no browser) and print calc() for every row as JSON:
// [{y, c, min, max, stock, abc, role, syn, hub}] (the fields original/calc.js dumps for these).
// usage: node run_engine.js PAGE.html
// localStorage is absent, so store.get() returns every default (as calc.js clears it).
// The DOM is a stub that accepts any property or call. Reads one local file; no network.
const fs = require('fs');
const vm = require('vm');
const html = fs.readFileSync(process.argv[2], 'utf8');
const dm = /<script id="data"[^>]*>([\s\S]*?)<\/script>/.exec(html);
if (!dm) { console.error('no data block'); process.exit(2); }
const scripts = [];
const re = /<script(?![^>]*id="data")[^>]*>([\s\S]*?)<\/script>/g;
let m;
while ((m = re.exec(html))) scripts.push(m[1]);

function stub() {
  const f = function () { return stub(); };
  return new Proxy(f, {
    get(t, k) {
      if (k === Symbol.toPrimitive) return () => '';
      if (k === 'value' || k === 'innerHTML' || k === 'textContent') return '';
      if (k === 'checked' || k === 'hidden' || k === 'disabled') return false;
      if (k === 'length') return 0;
      if (k === 'then') return undefined;
      return stub();
    },
    set() { return true; },
    apply() { return stub(); },
  });
}
const document = {
  getElementById: (id) => (id === 'data' ? { textContent: dm[1] } : stub()),
  querySelector: () => stub(), querySelectorAll: () => [], createElement: () => stub(),
  addEventListener: () => {}, body: stub(), documentElement: stub(),
};
const window = { addEventListener: () => {} };
const ctx = vm.createContext({ document, window, console, setTimeout: () => 0, clearTimeout: () => {},
  navigator: stub(), location: stub(), Intl, Date, Math, JSON });
for (const s of scripts) {
  try { vm.runInContext(s, ctx); } catch (e) { if (!window.__planner) { console.error('engine error: ' + e.message); process.exit(2); } }
}
const P = window.__planner;
const out = P.D.rows.map((r) => {
  const o = P.calc(r);
  return { y: r.y, c: r.c, min: o.min, max: o.max, stock: o.stock, abc: r.abc, role: r.role || null,
           syn: !!r.syn, hub: r.hub || null };
});
process.stdout.write(JSON.stringify(out));
