// Regression guard for the Rules tab table layout: a <td> must never carry a
// class that a page-level CSS rule turns into a flex / grid / block box (the
// page container `.wrap` is display:flex, and `<td className="wrap">` broke
// every rules table). Reads the component and stylesheet sources as text;
// the self-check below uses made-up CSS and markup only.
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import path from 'node:path';
import { describe, it } from 'node:test';

const ROOT = path.resolve(import.meta.dirname, '..');

/** Class names given to <td> elements as string literals in className. */
export function tdClasses(tsx: string): Set<string> {
  const out = new Set<string>();
  for (const m of tsx.matchAll(/<td\b[^>]*?className=\{?([^>]*?)\}?\s*>/g)) {
    for (const lit of m[1].matchAll(/['"`]([^'"`]*)['"`]/g)) {
      for (const c of lit[1].split(/\s+/)) if (/^[A-Za-z_-][\w-]*$/.test(c)) out.add(c);
    }
  }
  return out;
}

/** Classes whose rule (as a bare `.cls` selector, not `td.cls`) sets a display
 * value that stops an element being a table cell. */
export function nonCellDisplayClasses(css: string): Set<string> {
  const out = new Set<string>();
  const flat = css.replace(/\/\*[\s\S]*?\*\//g, '');
  for (const m of flat.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const d = /(?:^|;)\s*display\s*:\s*([a-z-]+)/.exec(m[2]);
    if (!d || d[1] === 'table-cell' || d[1] === 'none') continue;
    for (const sel of m[1].split(',')) {
      for (const c of sel.matchAll(/(?<![\w-])\.([A-Za-z_-][\w-]*)/g)) {
        const before = sel.slice(0, c.index);
        if (!/td$/.test(before)) out.add(c[1]);
      }
    }
  }
  return out;
}

function conflicts(tsx: string, css: string): string[] {
  const bad = nonCellDisplayClasses(css);
  return [...tdClasses(tsx)].filter((c) => bad.has(c));
}

describe('table cell classes', () => {
  it('self-check: catches a td using a flex container class (synthetic)', () => {
    const css = '.box{max-width:10px;display:flex}\ntd.ok{display:table-cell;white-space:normal}';
    assert.deepEqual(conflicts(`<td key="a" className={x ? 'box' : undefined}>1</td>`, css), ['box']);
    assert.deepEqual(conflicts(`<td className="ok">1</td>`, css), []);
  });

  it('no <td> in src/components uses a class that sets a non-table display', () => {
    const css = readFileSync(path.join(ROOT, 'src', 'app', 'globals.css'), 'utf8');
    const dir = path.join(ROOT, 'src', 'components');
    for (const f of readdirSync(dir).filter((n) => n.endsWith('.tsx'))) {
      const tsx = readFileSync(path.join(dir, f), 'utf8');
      assert.deepEqual(conflicts(tsx, css), [], `${f}: <td> uses a class whose CSS sets display`);
    }
  });

  it('rules tables use td.cellwrap, not the page container class', () => {
    const css = readFileSync(path.join(ROOT, 'src', 'app', 'globals.css'), 'utf8');
    const tsx = readFileSync(path.join(ROOT, 'src', 'components', 'RulesView.tsx'), 'utf8');
    assert.match(css, /td\.cellwrap\{/);
    assert.doesNotMatch(css, /td\.wrap\b/);
    assert.ok(tdClasses(tsx).has('cellwrap'));
    assert.ok(!tdClasses(tsx).has('wrap'));
  });
});
