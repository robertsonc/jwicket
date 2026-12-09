// Loads every browser module under src/jwicket/static/js in Node, so a syntax error, an import of a
// name another module does not export, or code that touches the DOM when the module is imported
// fails here and names the module, also in a module no other test imports (AssetGraphTests in
// tests/test_static.py reads imports as text: it checks that each path resolves and every file is
// used). main.js is left out: importing it calls boot(), which needs a document. Each views/*.js
// module must export the `view` that main.js mounts. Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = fileURLToPath(new URL('../../src/jwicket/static/js/', import.meta.url));
const BOOTS_ON_IMPORT = new Set(['main.js']);

/** Every .js file under dir, as paths relative to ROOT with forward slashes, sorted. */
function modulesIn(dir) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...modulesIn(path));
    else if (entry.isFile() && entry.name.endsWith('.js')) out.push(relative(ROOT, path).split(sep).join('/'));
  }
  return out.sort();
}

const ALL = modulesIn(ROOT);
const MODULES = ALL.filter((rel) => !BOOTS_ON_IMPORT.has(rel));
const VIEWS = MODULES.filter((rel) => rel.startsWith('views/'));
const load = (rel) => import(pathToFileURL(join(ROOT, rel)).href);

test('the walk finds the browser modules, and leaves out only main.js', () => {
  assert.ok(ALL.includes('main.js'), 'main.js is where it was');
  for (const rel of ['dom.js', 'format.js', 'logparse.js', 'query.js', 'views/overview.js', 'widgets/gauge.js', 'widgets/flowdiagram.js']) {
    assert.ok(MODULES.includes(rel), `${rel} is loaded`);
  }
  assert.deepEqual(ALL.filter((rel) => !MODULES.includes(rel)), ['main.js']);
  assert.ok(VIEWS.length >= 5, `views found: ${VIEWS.join(', ')}`);
});

for (const rel of MODULES) {
  test(`${rel} loads in Node, without a DOM`, async () => {
    const mod = await load(rel);
    assert.ok(Object.keys(mod).length > 0, `${rel} exports something`);
  });
}

for (const rel of VIEWS) {
  test(`${rel} exports the view main.js mounts`, async () => {
    const { view } = await load(rel);
    assert.ok(view && typeof view === 'object', `${rel} exports view`);
    // main.js mountView() refuses a module without view.mount ("exports no view.mount").
    assert.equal(typeof view.mount, 'function', `${rel}: view.mount`);
    assert.equal(view.id, rel.slice('views/'.length, -'.js'.length), `${rel}: view.id is the file name`);
    assert.equal(typeof view.title, 'string');
    assert.ok(view.title.length > 0, `${rel}: view.title`);
  });
}

test('main.js loads each view by its own name, and every view module is loaded', () => {
  // Read as text: importing main.js would boot it. The loader map in loadView() reads
  // `overview: () => import('./views/overview.js')`.
  const src = readFileSync(join(ROOT, 'main.js'), 'utf8');
  const pairs = [...src.matchAll(/([A-Za-z_]\w*): \(\) => import\('\.\/views\/([\w-]+)\.js'\)/g)].map((m) => [m[1], m[2]]);
  assert.ok(pairs.length > 0, 'the loader map in main.js was found');
  for (const [id, file] of pairs) assert.equal(id, file, `main.js loads view ${id} from views/${file}.js`);
  assert.deepEqual(pairs.map(([, file]) => `views/${file}.js`).sort(), VIEWS);
});
