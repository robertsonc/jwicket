// #172. Zone pairs keeps the operator's pair, host, application and page across a gap in the same
// context, and drops them on a real change. Real poll(), apply(), readRoute() and widget; fake DOM.
import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionsView } from '../../src/jwicket/static/js/views/sessions.js';
import { ZonePairs } from '../../src/jwicket/static/js/widgets/zonepairs.js';
import * as q from '../../src/jwicket/static/js/query.js';
import * as fmt from '../../src/jwicket/static/js/format.js';

const noop = () => {};
const HOST = '192.0.2.1';
const SELECTED = ['trust', 'untrust', HOST, null, 1];
const CLEARED = ['', '', undefined, undefined, 0];

function element(tag, attrs = {}, ...children) {
  const node = {
    tag, attrs: attrs || {}, children, isConnected: true, hidden: false,
    classList: { toggle: noop, add: noop, remove: noop },
    setAttribute(k, v) { this.attrs[k] = v; }, prepend: noop, focus: noop, matches: () => false,
    getContext: () => ({ clearRect: noop, fillRect: noop }),
    set textContent(text) { this.children = [text]; },
    get textContent() { return this.children.flat(Infinity).map(n => n?.tag ? n.textContent : n ?? '').join(''); },
    get firstChild() { return { remove: () => this.children.shift() }; },
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = nodes; },
    all() { return this.children.flat(Infinity).flatMap(n => n?.tag ? [n, ...n.all()] : []); },
    contains: () => false,
    querySelectorAll() { return this.all().filter(n => n.tag === 'button' || n.tag === 'select'); },
  };
  return node;
}

function fixture(t) {
  let now = 0;
  t.mock.method(performance, 'now', () => now);
  const globals = {
    document: { activeElement: null, hidden: false },
    window: { matchMedia: () => ({ addEventListener: noop, removeEventListener: noop }) },
    requestAnimationFrame: () => 1, cancelAnimationFrame: noop,
  };
  Object.assign(globalThis, globals);
  t.after(() => { for (const key of Object.keys(globals)) delete globalThis[key]; });

  const index = new Map([['web', { from: ['trust'], to: ['untrust'] }]]);
  const zones = names => ({ policies: { status: 'ok' }, zones: { status: 'ok', rows: names.map(name => ({ name })) } });
  const good = { device: { hostname: 'fixture' }, config: { status: 'ok' }, scope: zones(['trust', 'untrust']) };
  const replies = [];
  const view = Object.assign(Object.create(SessionsView.prototype), {
    ctx: {
      ui: { noteFixture: noop, announce: noop }, QueryBar: true,
      dom: { icon: noop, put: noop, stateCard: noop, vis: String },
      api: { get: async () => replies.shift() }, setParams: noop,
      store: { scope: 'root', setSessionsLast: noop, policyIndex: () => index, lastInventory: good, inventoryError: null },
    },
    q, fmt, h: element, V: String, P: String, device: {}, deviceKey: '{}', goodText: '', limit: 500, sort: 'dur',
    pollSeq: 0, polls: 0, known: new Map(), ended: new Map(), order: new Map(), rejected: new Map(), prevIds: null,
    current: [], history: [], match: () => true, colKey: 'fixture', sigs: {}, showBackups: false, selId: null,
    el: element('main'), grid: element('div'), tools: element('div'), body: {}, strip: element('div'),
    gridState: element('div'), skel: {}, waitNote: {}, exportBtn: {}, staleChip: {},
    diagnostics: { el: element('section'), record: noop, reset: noop, interrupt: noop, tick: noop },
    list: { scrollTop: 0, setCount: noop, keepAnchor: noop, sync: noop, measure: noop },
    schedule: noop, renderSub: noop, renderStrip: noop, renderNotices: noop, renderLive: noop, renderStats: noop,
    renderReadProgress: noop, renderAge: noop, renderHeader: noop, renderFacets: noop, renderNext: noop,
    fitColumns: noop, tryOpenWanted: noop, reshowHover: noop, renderPlan: noop, saveRoute: noop,
  });
  const pairs = new ZonePairs(view);
  view.pairs = pairs;
  pairs.switch(true);

  const list = (count = 370, { user = 'admin', src = HOST } = {}) => {
    const rows = Array.from({ length: count }, (_, i) => ({
      id: String(i + 1), session_id: String(i + 1), policy: 'web', start_time: 'fixed', application: 'UNKNOWN',
      in: { src, dst: '198.51.100.1', sport: 10000 + i, dport: 9001, proto: 'udp', bytes: now, packets: now },
      out: { src: '198.51.100.1', dst: src, bytes: 0, packets: 0 },
    }));
    return panel({ status: 'ok', rows, truncated: false }, user);
  };
  const panel = (sessions, user = 'admin') => ({ ok: true, status: 200, data: { sessions: { rows: [], ...sessions },
    meta: { read_at: new Date(now).toISOString(), read_as: { user, backend: 'fixture' }, suggested_interval_s: 15 } } });
  // One poll 15 s later, through the view's own reply handling.
  const poll = async (reply) => {
    now += 15000;
    replies.push(typeof reply === 'function' ? reply() : reply);
    await view.poll(true);
  };
  const click = key => pairs.el.all().find(n => n.focusKey === key).attrs.on.click();
  const drill = () => {
    click('["trust","untrust"]');
    click(`src"${HOST}"`);
    click('appnull');
    click('next');
  };
  return {
    view, pairs, store: view.ctx.store, good, zones, list, panel, poll, click, drill,
    selection: () => [pairs.from, pairs.to, pairs.src, pairs.app, pairs.page],
    rowKeys: () => pairs.el.all().filter(n => n.attrs.class === 'zp-row').map(n => n.focusKey),
    // Nothing of the earlier list may stay on screen during a gap.
    blank: () => {
      assert.equal(pairs.samples.sample, null);
      assert.doesNotMatch(pairs.el.textContent, /192\.0\.2\.1|198\.51\.100|→ ?untrust|pps/);
    },
    log: () => pairs.log.pre.textContent.trimEnd().split('\n').map(line => line.replace(/^\S+ /, '')),
  };
}

async function selected(t) {
  const f = fixture(t);
  await f.poll(() => f.list());
  f.drill();
  assert.deepEqual(f.selection(), SELECTED);
  return f;
}

const GAPS = {
  'a list refused for its size': f => f.panel({ status: 'refused', reason: 'over-limit' }),
  'a list refused because its count is unknown': f => f.panel({ status: 'count-unknown', reason: 'no-count-over-limit' }),
  'a pressure 429': () => ({ status: 429, reason: 'pressure', retryAfter: 30 }),
  'a busy 429': () => ({ status: 429, reason: 'busy', retryAfter: 2 }),
  'a failed list in a 200': f => f.panel({ status: 'failed', message: 'timeout' }),
  'an unread count in a 200': f => f.panel({ status: 'count-unknown', reason: 'summary-failed' }),
  'an HTTP 500': () => ({ status: 500, data: { error: 'internal' }, internal: true }),
  'no answer': () => ({ status: 0, data: { error: 'timeout' } }),
};

for (const [name, reply] of Object.entries(GAPS)) {
  test(`${name} hides the rows and keeps pair, host, Unidentified and page 2 for the next list`, async t => {
    const f = await selected(t);
    await f.poll(() => reply(f));
    f.blank();
    assert.deepEqual(f.selection(), SELECTED);
    if (f.view.limited) f.view.limited.until = 0; // the pressure hold ends
    await f.poll(() => f.list());
    assert.deepEqual(f.selection(), SELECTED);
    assert.deepEqual([f.rowKeys().length, f.rowKeys()[0]], [25, 'row26']);
    assert.equal(f.pairs.samples.sample.pending.size, 370); // no rate bridges the gap
    f.pairs.destroy();
  });
}

test('recovery shows only current rows: the page is clamped, and an empty list keeps the choice', async t => {
  const f = await selected(t);
  await f.poll(() => f.panel({ status: 'refused' }));
  await f.poll(() => f.list(10));
  assert.deepEqual(f.selection(), [...SELECTED.slice(0, 4), 0]);
  assert.equal(f.rowKeys().length, 10);
  await f.poll(() => f.list(0));
  assert.deepEqual(f.selection(), [...SELECTED.slice(0, 4), 0]);
  assert.deepEqual(f.rowKeys(), []);
  assert.match(f.pairs.el.textContent, /No mapped sessions for this direction/);
  // Another host's sessions never stand in for the chosen host's.
  await f.poll(() => f.list(30, { src: '192.0.2.77' }));
  assert.equal(f.pairs.src, HOST);
  assert.deepEqual(f.rowKeys(), []);
  await f.poll(() => f.list(30));
  assert.equal(f.rowKeys().length, 25);
  f.pairs.destroy();
});

test('the operator\'s choice during a gap wins over the remembered one', async t => {
  const f = await selected(t);
  f.store.inventoryError = { scope: 'root', status: 'busy' };
  f.pairs.render();
  f.click('unknown');
  f.store.inventoryError = null;
  await f.poll(() => f.list());
  assert.deepEqual([f.pairs.from, f.pairs.to, f.pairs.other], ['', '', 'unknown']);
  f.click('return');
  f.drill();
  // While the next list is slow the dated list stays usable: go back to the matrix there.
  f.view.inflight = Object.assign(new AbortController(), { key: f.view.deviceKey });
  f.pairs.samples.deadline = 0;
  f.pairs.samples.collectUntil = Infinity;
  f.pairs.expire();
  assert.match(f.pairs.el.textContent, /Stale snapshot/);
  f.click('back');
  f.view.inflight = null;
  await f.poll(() => f.list());
  assert.deepEqual(f.selection(), CLEARED);
  f.pairs.destroy();
});

test('a link or the Back button in a gap: the same device query keeps the pair, another one clears it', async t => {
  const f = await selected(t);
  const route = text => f.view.readRoute({ params: new URLSearchParams({ q: text }) }, false);
  await f.poll(() => ({ status: 429, reason: 'busy' }));
  f.view.booting = true; // readRoute would start its own read
  route('policy:web'); // filtered in the browser
  assert.deepEqual(f.selection(), SELECTED);
  route('');
  assert.deepEqual(f.selection(), SELECTED);
  route('dport:9001');
  assert.deepEqual(f.selection(), CLEARED);
  // Back to the first query: the pair went with the change, and nothing brings it back.
  route('');
  await f.poll(() => f.list());
  assert.deepEqual(f.selection(), CLEARED);
  assert.ok(f.pairs.el.all().some(n => n.attrs.class === 'zp-matrix'));
  f.pairs.destroy();
});

const CHANGES = {
  'a list denied to the login class': async f => f.poll(() => f.panel({ status: 'denied' })),
  'another reader': async f => f.poll(() => f.list(370, { user: 'auditor' })),
  'another device': f => { f.store.lastInventory = { ...f.good, device: { hostname: 'other' } }; },
  'another scope': f => { f.store.scope = 'ls:A'; },
  'an inventory answered 403': f => { f.store.inventoryError = { scope: 'root', status: 403 }; },
  // As the server sends it: no scope, and the reason under config.
  'a configuration denied to the login class': f => {
    f.store.lastInventory = { ...f.good, config: { status: 'denied' }, scope: null };
  },
  'a recovered inventory without the zones': f => {
    f.store.lastInventory = { ...f.good, scope: f.zones(['dmz']) };
    f.view.current = [];
  },
};

for (const [name, change] of Object.entries(CHANGES)) {
  test(`${name} clears the selection, also when it comes during a gap`, async t => {
    for (const gap of [false, true]) {
      const f = await selected(t);
      if (gap) await f.poll(() => f.panel({ status: 'refused' }));
      await change(f);
      f.pairs.render();
      if (name.startsWith('a recovered')) await f.poll(() => f.list(0));
      assert.deepEqual(f.selection(), CLEARED, gap ? 'in a gap' : 'live');
      f.pairs.destroy();
    }
  });
}

test('a configuration read that failed for now keeps the selection until the next good one', async t => {
  const f = await selected(t);
  f.store.lastInventory = { ...f.good, config: { status: 'failed' }, scope: null };
  await f.poll(() => f.list());
  assert.deepEqual(f.selection(), SELECTED);
  assert.deepEqual(f.rowKeys(), []);
  f.store.lastInventory = f.good;
  f.pairs.render();
  assert.equal(f.rowKeys()[0], 'row26');
  assert.deepEqual(f.selection(), SELECTED);
  f.pairs.destroy();
});

test('the log tells a gap from a loss, says what caused it, and holds no name', async t => {
  const f = await selected(t);
  const from = f.log().length;
  await f.poll(() => f.panel({ status: 'refused' }));
  await f.poll(() => f.list());
  f.store.inventoryError = { scope: 'root', status: 'busy' };
  f.pairs.render();
  f.pairs.render(); // no change, no line
  f.store.inventoryError = null;
  await f.poll(() => f.list(10));
  f.store.lastInventory = { ...f.good, config: { status: 'denied' }, scope: null };
  f.pairs.render();
  assert.deepEqual(f.log().slice(from), [
    'panel refused · inventory ok · pair host unidentified page 2',
    'panel live · inventory ok · pair host unidentified page 2',
    'panel live · inventory busy · pair host unidentified page 2',
    'panel live · inventory ok · pair host unidentified page 1 · rows',
    'panel live · inventory denied · matrix · denied',
  ]);
  assert.equal(f.log()[from - 1], 'panel live · inventory ok · pair host unidentified page 2 · operator');
  const text = f.view.diagnostics.el.textContent;
  assert.match(text, /^Zone pairs log/);
  assert.match(text, /\n\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z panel /);
  assert.doesNotMatch(f.pairs.log.pre.textContent, /trust|192\.0\.2|198\.51|admin|fixture|web/);
  for (let i = 0; i < 300; i += 1) f.pairs.log.note({ panel: i, inventory: 'ok', selection: 'matrix' });
  assert.equal(f.log().length, 200);
  assert.match(f.log().at(-1), /^panel 299 /);
  f.pairs.destroy();
});
