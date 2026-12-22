// #142. Sessions and Logs: the query bar may hold a draft with an error while the rows still follow the
// last query that parsed. Exports, their text headers and the hash must name that applied query, never
// the draft, and a clean view opened from the hash must show the same rows. The views' own query, route
// and export code runs here over synthetic rows; only layout and polling are stubbed.
import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionsView } from '../../src/jwicket/static/js/views/sessions.js';
import { LogsView } from '../../src/jwicket/static/js/views/logs.js';
import * as q from '../../src/jwicket/static/js/query.js';
import * as fmt from '../../src/jwicket/static/js/format.js';
import * as lp from '../../src/jwicket/static/js/logparse.js';

const noop = () => {};
const BAD = 'foo:oops';

function el() {
  return {
    dataset: {}, hidden: true, text: '', classes: new Set(),
    classList: { toggle(name, on) { this.owner.classes[on ? 'add' : 'delete'](name); }, owner: null },
    querySelectorAll: () => [], append: noop, remove: noop, click: noop,
  };
}
const node = () => { const e = el(); e.classList.owner = e; return e; };

/** The query bar's contract the views use: text, parse result and the plan drawn as chips. */
function makeBar(view) {
  const bar = {
    el: node(), value: '', plan: null,
    get parsed() { return q.parse(bar.value, { view }); },
    setValue(v) { bar.value = v; },
    setPlan(p) { bar.plan = p; },
    setError: noop, setNotice: noop,
  };
  return bar;
}

/** Captures what an export hands to the browser as a download. */
function downloads(t) {
  const blobs = [];
  t.mock.method(URL, 'createObjectURL', (blob) => { blobs.push(blob); return 'blob:x'; });
  t.mock.method(URL, 'revokeObjectURL', noop);
  t.mock.method(globalThis, 'setTimeout', noop);
  globalThis.document = { body: { append: noop } };
  t.after(() => { delete globalThis.document; });
  return () => blobs.at(-1).text();
}

const route = (params) => ({ params: new URLSearchParams(params) });
function ctx(hash) {
  return {
    setParams(params) {
      hash.params = new URLSearchParams(params instanceof URLSearchParams ? params : Object.entries(params));
    },
    ui: { toast: noop, announce: noop, closePanel: noop },
    store: { lastInventory: null, policyIndex: () => null, session: { user: 'admin' }, scope: 'root' },
    dom: { h: node, put: (e, ...c) => { e.text = c.flat(Infinity).join(''); } },
  };
}

// ---- Sessions ----------------------------------------------------------------------------------------

const SESSIONS = [['1', 'allow-web', 443], ['2', 'allow-web', 80], ['3', 'allow-dns', 53]].map(([id, policy, dport]) => ({
  id, session_id: id, policy, in: { src: '192.0.2.1', dst: '198.51.100.1', sport: 1000, dport, proto: 'tcp' }, out: {}, extra: {},
}));

/** A Sessions view over SESSIONS, opened from `params`; `type` is an edit in the query bar. */
function sessionsView(params = {}) {
  const hash = { params: new URLSearchParams(params) };
  const view = Object.assign(Object.create(SessionsView.prototype), {
    ctx: ctx(hash), q, fmt, h: node, P: String, bar: makeBar('sessions'), qbHost: node(),
    text: '', goodText: '', queryError: null, plan: null, ast: null, device: {}, deviceKey: '{}', rejected: new Map(),
    match: () => true,
    sort: 'dur', limit: 500, selId: null, showBackups: false, rows: [], booting: true,
    payload: { meta: {}, sessions: { status: 'ok' } }, zoneState: () => ({ ok: true }),
    resetDiff: noop, renderNotices: noop, renderHeader: noop,
    recompute() { this.rows = SESSIONS.filter((r) => this.match(r)); this.listedCount = SESSIONS.length; },
  });
  view.readRoute(route(params), true);
  view.recompute(); // the first read
  const type = (text) => { view.bar.value = text; view.applyQuery(text, {}); };
  return { view, hash, type, ids: () => view.rows.map((r) => r.id) };
}

test('Sessions: a draft with an error is never exported or linked; the applied query is', async (t) => {
  const file = downloads(t);
  const { view, hash, type, ids } = sessionsView();
  const exported = async () => {
    view.exportAs('json');
    const { stamp, sessions } = JSON.parse(await file());
    view.exportAs('csv');
    const head = (await file()).split('\r\n')[0];
    return { query: stamp.query, browser: stamp.browser_filter, n: sessions.length, head };
  };

  type('policy:allow-web');
  assert.deepEqual(ids(), ['1', '2']);
  type(BAD);
  assert.deepEqual(ids(), ['1', '2'], 'the rows keep the applied filter');
  let out = await exported();
  assert.equal(out.query, 'policy:allow-web');
  assert.equal(out.browser, 'policy:allow-web');
  assert.equal(out.n, 2);
  assert.match(out.head, /query: policy:allow-web;/);
  assert.doesNotMatch(out.head, /oops/);
  assert.equal(hash.params.get('q'), 'policy:allow-web');
  assert.equal(view.bar.value, BAD, 'the draft stays in the bar');
  assert.match(view.queryError.message, /foo/);
  assert.ok(view.qbHost.classes.has('sx-qb-stale'));

  const clean = sessionsView(hash.params);
  assert.equal(clean.view.bar.value, 'policy:allow-web');
  assert.equal(clean.view.queryError, null);
  assert.deepEqual(clean.ids(), ids());

  type('policy:allow-dns');
  out = await exported();
  assert.deepEqual([out.query, out.browser, out.n], ['policy:allow-dns', 'policy:allow-dns', 1]);
  assert.equal(hash.params.get('q'), 'policy:allow-dns');
  assert.equal(view.queryError, null);
  assert.ok(!view.qbHost.classes.has('sx-qb-stale'));
});

test('Sessions: an applied empty query is exported as empty, not as the draft', async (t) => {
  const file = downloads(t);
  const { view, hash, type, ids } = sessionsView();
  type('policy:allow-web');
  type('');
  type(BAD);
  assert.equal(ids().length, 3);
  assert.equal(view.stamp().query, '');
  view.exportAs('csv');
  assert.match((await file()).split('\r\n')[0], /query: \(none\);/);
  assert.equal(hash.params.has('q'), false);
});

test('Sessions: a link holding a query with an error is corrected to what the table shows', () => {
  const { view, hash, ids } = sessionsView({ q: BAD, sort: 'policy' });
  assert.equal(ids().length, 3);
  assert.equal(view.bar.value, BAD);
  assert.ok(view.queryError);
  assert.equal(hash.params.toString(), 'sort=policy');
});

test('Sessions: moving a refused device filter to the browser keeps the draft and its error', () => {
  const { view, type } = sessionsView();
  type('dport:443');
  type(BAD);
  view.filterInBrowser({ dport: '443' });
  assert.ok(view.queryError);
  assert.equal(view.bar.value, BAD);
  assert.equal(view.stamp().query, 'dport:443');
  assert.equal(view.stamp().browser_filter, 'dport:443');
});

// ---- Logs --------------------------------------------------------------------------------------------

const LINES = [
  'Dec  1 10:00:00  branch mgd[100]: UI_COMMIT_COMPLETED: commit complete',
  'Dec  1 10:00:01  branch sshd[200]: Accepted password for admin from 192.0.2.9 port 4000 ssh2',
];
const FILE = { id: 'file:messages', kind: 'file', label: 'messages' };
const REPORT = { id: 'report', kind: 'report', label: 'report', types: ['session-all'] };

/** A Logs view over LINES (`contains` applied as the device does), opened from `params`. */
function logsView(params = {}) {
  const hash = { params: new URLSearchParams(params) };
  const c = ctx(hash);
  const view = Object.assign(Object.create(LogsView.prototype), {
    ctx: c, dom: c.dom, q, lp, fmt, bar: makeBar('logs'), queryEl: node(), stillEl: node(),
    queryText: '', queryError: null, plan: null, deviceKey: '', fields: q.FIELDS.logs,
    pred: () => true,
    famIndex: new Map(), famOff: new Set(), showSelf: false, zoneName: null, src: FILE, sources: {}, rows: [], visible: [],
    clearSelection: noop, renderSources: noop, renderWhere: noop,
    restart() { this.refilter(); },
    refilter() {
      const has = ((this.plan && this.plan.device.contains) || '').toLowerCase();
      this.visible = LINES.filter((l) => l.toLowerCase().includes(has)).map((line) => ({ line, p: lp.parse(line), time: null, fam: 'x' })).filter((r) => this.pred(r.p));
    },
  });
  view.readRoute(route(params), true);
  view.refilter(); // the first read
  const type = (text) => { view.bar.value = text; view.onQuery(text, view.bar.parsed); };
  return { view, hash, type, lines: () => view.visible.map((r) => r.line) };
}

test('Logs: a draft with an error is never exported or linked; the applied query is', async (t) => {
  const file = downloads(t);
  const { view, hash, type, lines } = logsView();
  const exported = async () => {
    view.exportLines('json');
    const { meta } = JSON.parse(await file());
    view.exportLines('log');
    return { meta, head: (await file()).split('\n')[2] };
  };

  type('UI_COMMIT_COMPLETED');
  assert.deepEqual(lines(), [LINES[0]]);
  assert.ok(Number.isInteger(view.bar.plan.explain[0].pos));
  type(BAD);
  assert.deepEqual(lines(), [LINES[0]]);
  let out = await exported();
  assert.equal(out.meta.query, 'UI_COMMIT_COMPLETED');
  assert.equal(out.meta.device_filter.contains, 'UI_COMMIT_COMPLETED');
  assert.equal(out.meta.lines, 1);
  assert.match(out.head, /query: UI_COMMIT_COMPLETED$/);
  assert.equal(hash.params.get('q'), 'UI_COMMIT_COMPLETED');
  assert.equal(view.bar.value, BAD, 'the draft stays in the bar');
  assert.equal(view.stillEl.hidden, false);
  assert.match(view.stillEl.text, /has an error.*Still showing and exporting: UI_COMMIT_COMPLETED$/);
  assert.ok(view.queryEl.classes.has('lg-qb-stale'));
  assert.equal(view.bar.plan.explain[0].pos, undefined, 'no remove button: positions are not the draft\'s');

  const clean = logsView(hash.params);
  assert.equal(clean.view.bar.value, 'UI_COMMIT_COMPLETED');
  assert.equal(clean.view.queryError, null);
  assert.deepEqual(clean.lines(), lines());

  type('sshd');
  out = await exported();
  assert.deepEqual([out.meta.query, out.meta.device_filter.contains, out.meta.lines], ['sshd', 'sshd', 1]);
  assert.deepEqual(lines(), [LINES[1]]);
  assert.equal(hash.params.get('q'), 'sshd');
  assert.equal(view.stillEl.hidden, true);
  assert.ok(!view.queryEl.classes.has('lg-qb-stale'));
});

test('Logs: an applied empty query is exported as empty, not as the draft', async (t) => {
  const file = downloads(t);
  const { view, hash, type, lines } = logsView();
  type('sshd');
  type('');
  type(BAD);
  assert.equal(lines().length, 2);
  view.exportLines('json');
  assert.equal(JSON.parse(await file()).meta.query, '');
  view.exportLines('log');
  assert.match((await file()).split('\n')[2], /query: \(none\)$/);
  assert.equal(hash.params.has('q'), false);
  assert.match(view.stillEl.text, /Still showing and exporting without a query\.$/);
});

test('Logs: a link holding a query with an error is corrected to what the stream shows', () => {
  const { view, hash, lines } = logsView({ source: FILE.id, q: BAD, self: 'show' });
  assert.equal(lines().length, 2);
  assert.equal(view.bar.value, BAD);
  assert.ok(view.queryError);
  assert.deepEqual(Object.fromEntries(hash.params), { source: FILE.id, self: 'show' });
});

test('Logs: another source plans the applied query, and the draft keeps its error', () => {
  const { view, type } = logsView();
  type('src:192.0.2.9');
  type(BAD);
  view.switchSource(REPORT);
  assert.match(view.plan.expression, /192\.0\.2\.9/);
  assert.equal(view.queryText, 'src:192.0.2.9');
  assert.ok(view.queryError);
  assert.equal(view.bar.value, BAD);
});

test('Logs: a click on a value builds on the applied query, not on the draft', () => {
  const { view, type } = logsView();
  type('sshd');
  type(BAD);
  view.addTerm('admin', false);
  assert.equal(view.queryText, 'sshd admin');
  assert.equal(view.bar.value, 'sshd admin');
  assert.equal(view.queryError, null);
});
