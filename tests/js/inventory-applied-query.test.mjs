import test from 'node:test';
import assert from 'node:assert/strict';
import * as Q from '../../src/jwicket/static/js/query.js';
import * as fmt from '../../src/jwicket/static/js/format.js';
import { PoliciesView } from '../../src/jwicket/static/js/views/policies.js';
import { ObjectsView } from '../../src/jwicket/static/js/views/objects.js';

const noop = () => {};
const rejected = 'name:"unfinished';
function harness(viewName) {
  const hashes = [];
  const bar = {
    value: '', error: null,
    get parsed() { return Q.parse(this.value, { view: viewName }); },
    setValue(value) { this.value = value; this.error = this.parsed.error; },
    setPlan: noop,
    setError(err) { this.error = err; },
  };
  const ctx = {
    setParams: (params, options) => hashes.push({ ...params, ...options }),
    ui: { announce: noop },
  };
  return { hashes, bar, ctx };
}

test('Policies row selection links the query that filtered the rows, not a rejected draft', () => {
  const { hashes, bar, ctx } = harness('policies');
  const view = Object.assign(Object.create(PoliciesView.prototype), {
    ctx, Q, bar, text: '', appliedText: '', setAst(ast) { this.ast = ast; },
  });
  view.setQuery('name:allow-web');
  const applied = view.ast;
  view.setQuery(rejected);
  assert.ok(bar.error);
  assert.equal(view.ast, applied);
  view.sel = 'policy-1';
  view.saveRoute(true);
  assert.deepEqual(hashes.at(-1), { q: 'name:allow-web', sel: 'policy-1', replace: false });
  assert.equal(bar.value, rejected);
  view.addFilter('action', 'permit', false);
  assert.equal(bar.error, null);
  assert.equal(hashes.at(-1).q, 'name:allow-web action:permit');
});

test('Objects row selection and zone filter use the applied query when validation rejects the draft', () => {
  const { hashes, bar, ctx } = harness('zones');
  const view = Object.assign(Object.create(ObjectsView.prototype), {
    ctx, Q, fmt, tab: 'zones', bars: { zones: bar }, texts: { zones: '' }, appliedTexts: { zones: '' }, asts: {},
  });
  view.setText('zones', 'name:trust');
  const applied = view.asts.zones;
  view.setText('zones', 'bogus:value');
  assert.ok(bar.error);
  assert.equal(view.asts.zones, applied);
  view.sel = 'zone|trust';
  view.saveRoute(true);
  assert.deepEqual(hashes.at(-1), { tab: null, q: 'name:trust', sel: 'zone|trust', replace: false });
  assert.equal(bar.value, 'bogus:value');
  view.addFilter('service', 'ssh', false);
  assert.equal(bar.error, null);
  assert.equal(hashes.at(-1).q, 'name:trust service:ssh');
});

test('a rejected first query cannot replace the empty applied query in an Objects link', () => {
  const { hashes, bar, ctx } = harness('zones');
  const view = Object.assign(Object.create(ObjectsView.prototype), {
    ctx, Q, tab: 'zones', bars: { zones: bar }, texts: { zones: '' }, appliedTexts: { zones: '' }, asts: {},
  });
  view.setText('zones', rejected);
  assert.ok(bar.error);
  view.sel = 'zone|trust';
  view.saveRoute(true);
  assert.equal(hashes.at(-1).q, null);
});
