import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionsView } from '../../src/jwicket/static/js/views/sessions.js';

// Run the actual polling and payload-application logic with fixture data, without a DOM or device.
function pollFixture(response) {
  const rowList = [{ id: 'fixture-session' }];
  const lastGood = { meta: { read_at: '2026-12-01T00:00:00Z' }, sessions: { status: 'ok', rows: rowList } };
  const lastGoodTime = Date.parse(lastGood.meta.read_at);
  const scheduled = [];
  let stored = lastGood;
  const view = Object.assign(Object.create(SessionsView.prototype), {
    ctx: {
      api: { get: async () => response },
      store: { scope: 'root', setSessionsLast: (data) => { stored = data; }, policyIndex: () => null },
      ui: { noteFixture() {} },
    },
    device: {}, deviceKey: '', limit: 500, pollSeq: 0, polls: 1,
    payload: lastGood, current: rowList, readAt: lastGoodTime, lastOkAt: lastGoodTime,
    prevIds: new Set(['fixture-session']), prevComplete: true, history: [],
    known: new Map(), ended: new Map(), colKey: 'fixture',
    strip: { classList: { add() {}, remove() {} } },
    renderReadProgress() {}, renderAll() {}, renderLive() {}, renderAge() {},
    renderNotices() {}, renderGridState() {}, markBackups() {}, recompute() {}, tryOpenWanted() {},
    schedule: (wait) => scheduled.push(wait),
  });
  function assertRetained() {
    assert.equal(stored, lastGood);
    assert.equal(view.payload, lastGood);
    assert.equal(view.current, rowList);
    assert.equal(view.readAt, lastGoodTime);
    assert.equal(view.lastOkAt, lastGoodTime);
  }
  return { view, assertRetained, scheduled, saved: () => stored, lastGoodTime };
}

test('incomplete HTTP 200 responses keep the last successful rows and timestamp and retry', async () => {
  for (const data of [
    null, { summary: {} }, { sessions: {} }, { sessions: null },
    { sessions: { status: 'not-requested', rows: [] } }, { sessions: { status: 'ok' } },
    { sessions: { status: 'ok', rows: { 0: { id: 'not-a-list' } } } },
  ]) {
    const { view, assertRetained, scheduled } = pollFixture({ ok: true, status: 200, data });
    await view.poll();
    assertRetained();
    assert.equal(view.failure.status, 'failed');
    assert.match(view.failure.message, /could not read the session table/);
    assert.deepEqual(scheduled, [15_000]);
  }
});

test('an unreadable first reply is a read error, not an empty table', async () => {
  const { view, scheduled } = pollFixture({ ok: true, status: 200, data: {} });
  view.payload = null;
  view.current = [];
  view.readAt = 0;
  view.lastOkAt = 0;
  await view.poll();
  assert.equal(view.payload, null);
  assert.equal(view.lastOkAt, 0);
  assert.equal(view.failure.status, 'failed');
  assert.deepEqual(scheduled, [15_000]);
});

test('an explicit empty list is a valid successful read and replaces stale state', async () => {
  const data = { meta: { read_at: '2026-12-01T00:00:05Z' }, sessions: { status: 'ok', rows: [] } };
  const { view, scheduled, saved, lastGoodTime } = pollFixture({ ok: true, status: 200, data });
  view.failure = { status: 'failed' };
  await view.poll();
  assert.equal(view.payload, data);
  assert.equal(saved(), data);
  assert.deepEqual(view.current, []);
  assert.ok(view.lastOkAt > lastGoodTime);
  assert.ok(view.readAt > lastGoodTime);
  assert.equal(view.failure, null);
  // No suggestion in the reply: the 15 s floor for session reads.
  assert.deepEqual(scheduled, [15_000]);
});

test('legitimate session denial and transient summary responses keep their existing handling', async () => {
  const denied = pollFixture({ ok: true, status: 200, data: { sessions: { status: 'denied', rows: [] } } });
  await denied.view.poll();
  assert.equal(denied.view.halted, 'denied');
  assert.equal(denied.view.failure, null);
  const transient = pollFixture({
    ok: true, status: 200, data: { sessions: { status: 'count-unknown', reason: 'summary-failed', rows: [] } },
  });
  await transient.view.poll();
  transient.assertRetained();
  assert.equal(transient.view.failure.status, 'count-unknown');
  assert.deepEqual(transient.scheduled, [15_000]);
});

test('sign-in expiry, rate limiting and abort keep their existing handling', async () => {
  for (const response of [
    { ok: false, status: 401 },
    { ok: false, aborted: true },
    { ok: false, status: 429, reason: 'busy', retryAfter: 7 },
  ]) {
    const { view, assertRetained, scheduled } = pollFixture(response);
    await view.poll();
    assertRetained();
    assert.equal(view.failure, undefined);
    // A 429 waits the longer of its Retry-After and the paced wait (15 s before any reply).
    assert.deepEqual(scheduled, response.status === 429 ? [15_000] : []);
    assert.equal(view.limited?.reason, response.reason);
  }
});

test('the first reply sets the wait for the next poll; a user interval only lengthens it', async () => {
  for (const [every, wait] of [[undefined, 10000], [null, 10000], [2, 10000], [30, 30000], [60, 60000]]) {
    const data = { meta: { min_interval_s: 8, suggested_interval_s: 10 }, sessions: { status: 'ok', rows: [] } };
    const { view, scheduled } = pollFixture({ ok: true, status: 200, data });
    view.payload = null;
    view.prevIds = null;
    view.current = [];
    view.every = every;
    await view.poll();
    assert.deepEqual(scheduled, [wait]);
  }
});

test('non-Valid sessions have an amber dot even on arrival or on a backup node', () => {
  const { view } = pollFixture({});
  const fresh = { _newAt: Date.now() };
  const backup = { _backup: true, _backupWhy: 'reported' };
  for (const row of [{}, fresh, backup]) {
    const status = view.statusOf({ ...row, validity: 'Invalid' });
    assert.equal(status.cls, 'warn');
    assert.match(status.label, /Invalid/);
  }
  assert.equal(view.statusOf({ ...fresh, validity: 'Valid' }).cls, 'new');
  assert.equal(view.statusOf(backup).cls, 'backup');
  assert.equal(view.statusOf({ state: 'Backup' }).cls, 'ok');
  assert.equal(view.statusOf({ _ended: true, validity: 'Invalid' }).cls, 'ended');
});

// Issue #137: an unreadable list must not read as every session ending; a verified empty one does.
test('an unreadable list keeps the last rows without closures, and a good read recovers', async () => {
  const unreadable = [
    // What the server now answers for a list it cannot read (standalone or cluster wrapper).
    { sessions: { status: 'failed', reason: 'unreadable-list', rows: [],
      message: 'J-Wicket could not read the session list the device returned (the reply counts 3 sessions but lists 0).' } },
    // An older answer for the same reply: ok, no rows, but the list's own count says 3.
    { meta: { read_at: '2026-12-01T00:00:05Z' }, sessions: { status: 'ok', rows: [], device_count: 3, truncated: false } },
    { meta: { read_at: '2026-12-01T00:00:05Z' }, sessions: {
      status: 'ok', rows: [], device_count: 2, nodes: [{ node: 'node0', device_count: 2 }, { node: 'node1', device_count: 2 }] } },
  ];
  for (const data of unreadable) {
    const response = { ok: true, status: 200, data };
    const { view, assertRetained, scheduled } = pollFixture(response);
    view.ctx.ui.announce = () => {};
    view.fmt = { plural: String, num: String };
    await view.poll();
    await view.poll();
    assertRetained();
    assert.equal(view.ended.size, 0);
    assert.equal(view.failure.status, 'failed');
    assert.match(view.failure.message, /could not read the session/);
    assert.deepEqual(scheduled, [15_000, 15_000]);
    // Recovery: the next readable list replaces the failure and keeps the session.
    const good = { meta: { read_at: '2026-12-01T00:00:10Z' },
      sessions: { status: 'ok', rows: [{ id: 'fixture-session' }], device_count: 1 } };
    Object.assign(response, { data: good });
    await view.poll();
    assert.equal(view.failure, null);
    assert.equal(view.payload, good);
    assert.equal(view.ended.size, 0);
    assert.deepEqual(view.current.map((r) => r.id), ['fixture-session']);
  }
});

test('a verified empty list, standalone, filtered or cluster, ends the listed sessions', async () => {
  for (const [sessions, device] of [
    [{ status: 'ok', rows: [], device_count: 0 }, {}],
    [{ status: 'ok', rows: [], device_count: 0 }, { 'destination-port': '443' }],
    [{ status: 'ok', rows: [], device_count: 0, nodes: [{ node: 'node0', device_count: 0 }, { node: 'node1', device_count: 0 }] }, {}],
  ]) {
    const data = { meta: { read_at: '2026-12-01T00:00:05Z' }, sessions };
    const { view, saved } = pollFixture({ ok: true, status: 200, data });
    view.ctx.ui.announce = () => {};
    view.fmt = { plural: String, num: String };
    view.device = device;
    await view.poll();
    assert.equal(view.failure, null);
    assert.equal(saved(), data);
    assert.deepEqual(view.current, []);
    assert.equal(view.ended.size, 1);
  }
});

test('a disappeared session remains struck for exactly one complete poll', () => {
  const { view } = pollFixture({});
  view.ctx.ui.announce = () => {};
  view.fmt = { plural: String, num: String };
  const empty = { sessions: { status: 'ok', rows: [] } };
  view.apply(empty);
  assert.equal(view.stats.ended, 1);
  assert.equal(view.statusOf(view.ended.get('fixture-session')).cls, 'ended');
  view.apply(empty);
  assert.equal(view.stats.ended, 0);
  assert.equal(view.ended.size, 0);
});

// Only the grid structure is cloned. Model the subset of the DOM used by emptyRow and
// patchRow, leaving the rendering of cell values to the browser checks.
function gridElement(tag, attrs) {
  return {
    attrs: { ...attrs }, dataset: {}, children: [],
    append(child) { this.children.push(child); },
    replaceChildren(...children) { this.children = children; },
    setAttribute(key, value) { this.attrs[key] = value; },
    cloneNode(deep) {
      const copy = gridElement(tag, this.attrs);
      if (deep) for (const child of this.children) copy.append(child.cloneNode(true));
      return copy;
    },
  };
}

test('a shared empty row gives each session independent values, ARIA indices and Tab state', (t) => {
  const { view } = pollFixture({});
  view.h = gridElement;
  view.cols = [{ id: 'id' }, { id: 'policy' }];
  view.rows = [{ id: '1', policy: 'blue' }, { id: '2', policy: 'green' }];
  view.cellContent = (column, row) => row[column.id];
  view.selId = view.tabId = '1';
  view.rowTemplate = view.emptyRow();
  const first = view.createRow(0);
  const second = view.createRow(1);
  assert.deepEqual(second.children.map((cell) => cell.attrs['aria-colindex']), ['1', '2']);
  assert.ok(second.children.every((cell) => cell.attrs.role === 'gridcell'));
  assert.deepEqual([first.attrs['aria-rowindex'], second.attrs['aria-rowindex']], ['2', '3']);
  assert.deepEqual([first.attrs['aria-selected'], second.attrs['aria-selected']], ['true', 'false']);
  assert.deepEqual([first.tabIndex, second.tabIndex], [0, -1]);
  assert.equal(first.dataset.id, '1');
  assert.equal(second.dataset.id, '2');
  assert.deepEqual(second.children[1].children, ['green']);
  assert.ok(view.rowTemplate.children.every((cell) => !cell.children.length));

  // A new poll patches one row without touching its neighbour or the template.
  globalThis.document = { activeElement: null };
  t.after(() => { delete globalThis.document; });
  view.rows[0].policy = 'red';
  view.patchRow(first, 0);
  assert.deepEqual(first.children[1].children, ['red']);
  assert.deepEqual(second.children[1].children, ['green']);
  assert.deepEqual(view.rowTemplate.children[1].children, []);

  view.mobile = true;
  view.mobileSig = (r) => r.id;
  view.mobileCell = (r) => [r.policy];
  view.rowTemplate = view.emptyRow();
  const phone = view.createRow(1);
  assert.equal(phone.children.length, 1);
  assert.equal(phone.children[0].attrs['aria-colindex'], '1');
  assert.deepEqual(phone.children[0].children, ['green']);
});

test('scroll batches clone repeated labels independently and never share across polls', () => {
  const { view } = pollFixture({});
  let built = 0;
  view.cellContent = (column) => gridElement('span', { column: column.id, serial: ++built });
  const batch = new Map();
  const row = { policy: 'blue', application: 'blue', _zones: { fromText: 'dmz' } };
  const render = (id, data = row, group = batch) => view.batchContent(group, { id }, data);
  const first = render('policy');
  const second = render('policy');
  assert.notEqual(first, second);
  assert.equal(first.attrs.serial, second.attrs.serial);
  assert.notEqual(first.attrs.serial, render('policy', { policy: 'blue\u200b' }).attrs.serial);
  assert.notEqual(first.attrs.serial, render('app').attrs.serial);
  assert.notEqual(first.attrs.serial, render('policy', row, new Map()).attrs.serial);
  const zones = render('zones');
  assert.equal(zones.attrs.serial, render('zones').attrs.serial);
  assert.notEqual(zones.attrs.serial, render('zones', { _zones: { ...row._zones } }).attrs.serial);
  assert.notEqual(render('zones', {}).attrs.serial, render('zones', {}).attrs.serial);
  for (const id of ['bytes', 'status', 'rate', 'nat', 'src', 'dst']) {
    assert.notEqual(render(id).attrs.serial, render(id).attrs.serial);
  }
});

test('a lone Out wing (#138, synthetic API row) is counted once', async () => {
  const out = { direction: 'Out', src: '203.0.113.80', sport: 443, dst: '192.0.2.55', dport: 55000, packets: 21, bytes: 2100 };
  const row = { id: '7', session_id: '7', in: null, out, nat: { source: false, destination: false } };
  const data = { meta: { read_at: '2026-12-01T00:00:05Z' }, sessions: { status: 'ok', rows: [row] } };
  const { view } = pollFixture({ ok: true, status: 200, data });
  view.zonesOf = () => null;
  view.prevIds = null; // no new/ended diff against the fixture's earlier row
  await view.poll();
  assert.equal(view.current.length, 1);
  assert.equal(view.current[0]._bytes, 2100);
  assert.equal(view.current[0]._pkts, 21);
});

test('pressure keeps the last list and polls only the table-wide gauge until Retry-After', async t => {
  let now = 0;
  t.mock.method(performance, 'now', () => now);
  const { view, assertRetained, scheduled } = pollFixture(null);
  view.device = { dport: '9001' };
  const requests = [];
  view.renderStrip = () => {};
  view.ctx.api.get = async (path, params) => {
    requests.push({ path, params });
    if (requests.length === 1) return { status: 429, reason: 'pressure', retryAfter: 30 };
    if (params.rows === 'none') return { ok: true, status: 200, data: {
      meta: { rows: 'none' }, summary: { status: 'ok', active: 124 },
      sessions: { status: 'not-requested', rows: [] },
    } };
    return { ok: true, status: 200, data: { sessions: { status: 'ok', rows: [] } } };
  };
  await view.poll();
  assert.equal(view.limited.reason, 'pressure');
  // The gauge is polled at the view's interval (the 15 s floor before any list reply), never past Retry-After.
  assert.equal(scheduled.pop(), 15000);
  assertRetained();
  for (now of [5000, 10000, 15000, 20000, 25000, 29000]) {
    await view.poll(now === 29000);
    assertRetained();
    assert.deepEqual(requests.at(-1), { path: '/api/sessions', params: { scope: 'root', rows: 'none' } });
    assert.equal(view.pressureGauge.summary.active, 124);
    assert.equal(scheduled.pop(), Math.min(30000 - now, 15000));
  }
  now = 30000;
  await view.poll();
  assert.deepEqual(requests.at(-1).params, { scope: 'root', dport: '9001' });
  assert.equal(view.limited, null);
  assert.equal(view.pressureGauge, null);
  assert.equal(view.polls, 2);
});

test('a pressure refusal before the first list does not manufacture rows or allow a late gauge', async t => {
  let now = 0;
  t.mock.method(performance, 'now', () => now);
  const { view } = pollFixture({ status: 429, reason: 'pressure', retryAfter: 30 });
  view.payload = null;
  let gauges = 0;
  view.renderStrip = () => { gauges++; };
  await view.poll();
  now = 5000;
  let complete;
  view.ctx.api.get = () => new Promise(resolve => { complete = resolve; });
  const pending = view.poll();
  view.inflight.abort();
  complete({ ok: true, status: 200, data: { meta: { rows: 'none' }, summary: { active: 11 } } });
  await pending;
  assert.equal(view.payload, null);
  assert.equal(gauges, 0);
  assert.equal(view.inflight, null);
  assert.equal(view.limited.until, 30000);
});
