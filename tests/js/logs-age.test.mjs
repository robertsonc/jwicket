// Logs: an age in the query (age<15m) follows the clock of the live tail (#149, Spec 004 UI-004-32).
// LogsView's poll loop, filter and export run as they are, over synthetic lines, a fake clock and a fake
// API; the drawing is stubbed, except LineList's arithmetic, so this supports AC-004-20, which stays a
// browser check. Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { LineList, LogsView } from '../../src/jwicket/static/js/views/logs.js';
import * as q from '../../src/jwicket/static/js/query.js';
import * as lp from '../../src/jwicket/static/js/logparse.js';
import * as fmt from '../../src/jwicket/static/js/format.js';

const noop = () => {};
const at = (hms, day = '2026-12-20') => Date.parse(`${day}T${hms}Z`);
const FLOW = ['CREATE', 'CLOSE', 'DENY'];

/** An RT_FLOW line of the instant `ms`; `zone` is what follows the time ("" as on-box reports write it). */
const line = (ms, n = 0, zone = 'Z') =>
  `<14>1 ${new Date(ms).toISOString().slice(0, 23)}${zone} fw RT_FLOW - RT_FLOW_SESSION_${FLOW[n % 3]} [junos@2636.1.1.1.2.129 source-address="10.0.0.${n % 7}" destination-address="192.0.2.1" destination-port="${n % 2 ? 443 : 80}" policy-name="p${n % 4}" session-id-32="${n}"]`;

/** A Logs view of one source at `now`, with `query` applied. `read(...lines)` is one live read. */
function logs(t, { now = at('12:00:00'), query = '', src = { id: 'file:t', kind: 'file', label: 't' }, zone = null, watch = false } = {}) {
  t.mock.timers.enable({ apis: ['Date', 'setTimeout'], now });
  const asked = [];
  const tested = [];
  let reply = [];
  const get = async (_path, params) => {
    asked.push(params);
    const [status, lines] = Array.isArray(reply) ? [200, reply] : [reply, []];
    return { ok: status === 200, status, data: { error: 'x', log: { status: 'ok', lines, cursor: 'c' } } };
  };
  const inventory = zone ? { clock: { status: 'ok', time_zone: zone } } : null;
  const view = Object.assign(Object.create(LogsView.prototype), {
    q, lp, fmt, src, sources: null, reportType: 'session-all', reportOk: new Set(), plan: null, deviceKey: '{}',
    ctx: { api: { get }, ui: { announce: noop, toast: noop, setLive: noop }, store: { lastInventory: inventory, session: {} } },
    zoneName: null, paused: false, follow: true, readGen: 0, timers: {}, firstDone: true, interval: 5, meta: null,
    failed: null, notice: null, limited: null, windowMax: 5000, seq: 0, bySeq: new Map(), seen: new Map(),
    hostCounts: new Map(), singleHost: null, denyReasons: new Set(), selectionKey: null, panelSeq: null, compact: true,
    showSelf: false, readAs: '', famOff: new Set(), famCounts: null, families: lp.FAMILIES, clockChecked: true,
    famIndex: new Map(lp.FAMILIES.map((f, i) => [f.id, i])),
    list: { setItems: noop, updateItems: noop, appended: noop, scrollToEnd: noop, recompute: noop, nudge: noop, anchor: noop, tops: [] },
  });
  for (const name of ['renderFoot', 'renderNotice', 'renderLive', 'renderAll', 'hideState', 'showState', 'hideHover',
    'measureRow', 'checkHosts', 'renderSourceInfo', 'renderPlan']) view[name] = noop;
  view.fields = view.logFields();
  view.resetRows();
  view.queryText = query;
  view.applyQuery(query, q.parse(query, { view: 'logs' }), {});
  // Every line the query is run on.
  const pred = view.pred;
  if (watch) view.pred = (p) => {
    tested.push(p.ts.slice(11, 19));
    return pred(p);
  };
  const times = (list) => list.map((ms) => new Date(ms).toISOString().slice(11, 19));
  return {
    view, asked, tested,
    clock: (ms) => t.mock.timers.setTime(ms),
    read: (...lines) => { reply = lines; return view.poll(false); },
    fail: (status) => { reply = status; return view.poll(false); },
    shown: () => times(view.visible.filter((r) => !r.marker).map((r) => r.time)),
    charted: () => times(view.hist.times),
    counted: () => view.famCounts.reduce((a, b) => a + b, 0),
  };
}

/** The view, its counts and its chart agree, and hold these times. */
function holds(x, times, what) {
  assert.deepEqual(x.shown(), times, what);
  assert.deepEqual(x.charted(), times, `${what}: histogram`);
  assert.equal(x.counted(), times.length, `${what}: family counts`);
  assert.equal([...x.view.facets[1].values()].reduce((a, b) => a + b, 0), times.length, `${what}: top values`);
}

const EV = { a: line(at('11:46:00')), b: line(at('12:02:00'), 1) };

test('age<15m: a line that grows older than 15 minutes leaves the view, the counts, the chart and the export', async (t) => {
  const x = logs(t, { query: 'age<15m' });
  await x.read(EV.a);
  holds(x, ['11:46:00'], '12:00');
  x.clock(at('12:02:00'));
  await x.read(EV.b);
  holds(x, ['12:02:00'], '12:02, one new line');

  let saved = null;
  t.mock.method(URL, 'createObjectURL', (blob) => { saved = blob; return 'blob:x'; });
  t.mock.method(URL, 'revokeObjectURL', noop);
  globalThis.document = { body: { append: noop } };
  t.after(() => delete globalThis.document);
  x.view.dom = { h: () => ({ click: noop, remove: noop }) };
  x.view.exportLines('json');
  assert.deepEqual(JSON.parse(await saved.text()).lines.map((l) => l.line), [EV.b]);
});

test('a live read with no new line moves the time too, and so does one that fails', async (t) => {
  for (const [what, read] of [['empty', (x) => x.read()], ['HTTP 502', (x) => x.fail(502)]]) {
    const x = logs(t, { query: 'age<15m' });
    await x.read(EV.a);
    x.clock(at('12:02:00'));
    await read(x);
    holds(x, [], what);
    assert.equal(x.view.rows.length, 1, 'the line stays in the window');
    t.mock.timers.reset();
  }
});

test('age>15m: lines come in as they pass 15 minutes, in their place, with no new line read', async (t) => {
  const x = logs(t, { query: 'age>15m' });
  await x.read(line(at('11:40:00')), EV.a, line(at('11:47:30'), 1), line(at('11:59:00'), 2));
  holds(x, ['11:40:00'], '12:00');
  x.clock(at('12:01:00'));
  await x.read();
  holds(x, ['11:40:00'], '12:01, exactly 15 minutes is not more');
  x.clock(at('12:01:00') + 1);
  await x.read();
  holds(x, ['11:40:00', '11:46:00'], '1 ms later');
  x.clock(at('12:05:00'));
  await x.read();
  holds(x, ['11:40:00', '11:46:00', '11:47:30'], '12:05');
});

test('paused: nothing moves, whatever arrives or is clicked; resuming catches up before the next read', async (t) => {
  const x = logs(t, { query: 'age<15m' });
  await x.read(EV.a, line(at('11:59:00'), 1));
  const inFlight = x.read();
  x.view.togglePause();
  x.clock(at('12:02:00'));
  await inFlight;
  holds(x, ['11:46:00', '11:59:00'], 'a read under way when the tail was paused');
  x.view.refilter();
  x.view.repaint = () => x.view.refilter();
  x.view.renderSub = noop;
  x.view.applyZone();
  holds(x, ['11:46:00', '11:59:00'], 'a refilter, and a zone change, while paused');
  const reads = x.asked.length;
  x.view.togglePause();
  holds(x, ['11:59:00'], 'resumed');
  assert.equal(x.asked.length, reads + 1, 'one read, as before');
});

test('an absolute range does not move, nor does a time of day after midnight', async (t) => {
  for (const query of ['time>=2026-12-20T23:50 time<=2026-12-20T23:55', 'time>=23:50 time<=23:55', '(time>=23:50 time<=23:55) age<2d']) {
    const x = logs(t, { now: at('23:58:00'), query });
    await x.read(line(at('23:49:59')), line(at('23:50:00'), 1), line(at('23:55:30'), 2));
    assert.deepEqual(x.shown(), ['23:50:00', '23:55:30'], query);
    const range = x.view.timeRange;
    x.clock(at('00:30:00', '2026-12-21'));
    await x.read(line(at('00:29:00', '2026-12-21')));
    assert.deepEqual(x.shown(), ['23:50:00', '23:55:30'], `${query}, next day`);
    assert.equal(x.view.timeRange, range);
    t.mock.timers.reset();
  }
});

test('the bound a report read sends for age<15m stays; its lines still age, in the device\'s local time', async (t) => {
  const src = { id: 'report', kind: 'report', label: 'report', types: ['session-all'] };
  // US/Central is UTC-6 in December: 12:00 UTC is 06:00 on the device.
  const x = logs(t, { query: 'age<15m', src, zone: 'America/Chicago' });
  await x.read(line(at('05:46:00'), 0, ''), line(at('05:50:00'), 1, ''));
  assert.deepEqual(x.shown(), ['05:46:00', '05:50:00']);
  const bound = x.view.plan.device.start;
  assert.equal(bound, '2026-12-20T05:45:00');
  x.clock(at('12:02:00'));
  await x.read();
  assert.deepEqual(x.shown(), ['05:50:00']);
  assert.equal(x.view.plan.device.start, bound);
  // The first read asks from the bound, the next ones from the newest line, as before.
  assert.deepEqual(x.asked.map((p) => p.start), [bound, '2026-12-20T05:50:00']);
});

test('only new lines are filtered while no age is in the query; with one, also those that crossed it', async (t) => {
  const old = Array.from({ length: 200 }, (_, i) => line(at('11:44:00') + i * 1000, i)); // 11:44:00 to 11:47:19
  const next = line(at('12:00:04'), 1);
  for (const [query, crossed] of [['dport:443', []], ['time>=11:45', []], ['dport:443 age<15m', ['11:45:01', '11:45:02', '11:45:03', '11:45:04', '11:45:05']]]) {
    const x = logs(t, { query, watch: true });
    await x.read(...old);
    x.clock(at('12:00:01'));
    await x.read(); // from here on, one step at a time
    x.tested.length = 0;
    const refilter = t.mock.method(x.view, 'refilter');
    x.clock(at('12:00:05'));
    await x.read(next);
    assert.deepEqual(x.tested, [...crossed, '12:00:04'], query);
    assert.equal(refilter.mock.callCount(), 0, query);
    t.mock.timers.reset();
  }
});

test('step by step the view is what filtering the whole window gives, for ages anywhere in a query', async (t) => {
  const queries = ['age<15m', 'age<=10m dport:443', 'age>5m -age>12m', 'NOT age<5m', 'age<2m OR (age>8m policy:p1)', 'last<3m|9m',
    'ago!=4m age<90s OR family:deny', 'age>1m10s age<1h', 'age~"^3"', 'time>=11:58 age<4m', 'net age<7m', 'src:10.0.0.3 OR -ago>=6m'];
  const state = (v) => JSON.stringify([v.visible.map((r) => [r.seq, r.marker && r.marker.kind]), v.famCounts, v.hist, v.matchCount,
    v.facets.map((m) => [...m].sort()), v.rows.map((r) => r.fs)]);
  for (const query of queries) {
    const x = logs(t, { query });
    x.view.windowMax = 60;
    x.view.famOff = new Set(['create']);
    let turned = 0;
    let n = 0;
    for (let ms = at('12:00:00'); ms < at('12:30:00'); ms += 7000) {
      x.clock(ms);
      const before = x.shown().length;
      await x.read(...(ms % 3 && n < 90 ? [line(ms - (n % 5) * 61000, n++), line(ms - 500, n++)] : []));
      turned += Math.abs(x.shown().length - before);
      const live = state(x.view);
      x.view.refilter();
      assert.equal(live, state(x.view), `${query} at ${new Date(ms).toISOString()}`);
    }
    assert.ok(turned > 0, query);
    t.mock.timers.reset();
  }
});

test('when too many lines cross at once for the time budget, the whole window is filtered, time-boxed', async (t) => {
  const x = logs(t, { query: 'age<15m' });
  await x.read(EV.a, line(at('11:46:30'), 1), line(at('11:59:00'), 2));
  const budgets = [];
  x.view.q = { ...q, filterTimed: (rows, pred, ms) => {
    budgets.push(ms);
    return budgets.length === 1 ? { rows: [], complete: false, checked: 1, ms } : q.filterTimed(rows, pred, ms);
  } };
  x.clock(at('12:02:00'));
  await x.read();
  holds(x, ['11:59:00'], 'filtered again');
  assert.deepEqual(budgets, [50, 150]);
});

test('the selection stays when lines expire, also when its own line does; unseen lines are counted again', async (t) => {
  const x = logs(t, { query: 'age<15m' });
  await x.read(EV.a, line(at('11:50:00'), 1));
  const { view } = x;
  view.clearSelection = () => assert.fail('selection cleared');
  [view.selSeq, view.panelSeq] = [view.rows[1].seq, view.rows[1].seq];
  view.follow = false;
  await x.read(line(at('11:51:00')), line(at('11:59:00')));
  assert.equal(view.unseen, 2);
  x.clock(at('12:02:00'));
  await x.read();
  assert.deepEqual(x.shown(), ['11:50:00', '11:51:00', '11:59:00']);
  assert.equal(view.unseen, 2);
  x.clock(at('12:07:00'));
  await x.read();
  assert.deepEqual(x.shown(), ['11:59:00']);
  assert.equal(view.unseen, 1);
  assert.deepEqual([view.selSeq, view.panelSeq], [view.rows[1].seq, view.rows[1].seq]);
});

test('LineList.updateItems: the first line on screen that stays keeps its place', () => {
  const rows = Array.from({ length: 100 }, (_, i) => ({ seq: i, len: 10, marker: i === 0 ? { kind: 'day' } : null }));
  const list = Object.assign(Object.create(LineList.prototype), {
    sc: { scrollTop: 0 }, viewH: 200, body: { style: { setProperty: noop } }, tops: new Float64Array(1), lh: 20, dayH: 20, markerH: 30, reconcile: noop, _schedule: noop,
  });
  // [what, scroll position, rows that stay, the scroll position after]
  for (const [what, top, stays, want] of [
    ['lines above left', 1010, (i) => i >= 10, 810],
    ['the lines at the top of the screen left: the next one stays put', 1010, (i) => i >= 53, 0],
    ['the same, with lines above', 1010, (i) => i < 50 || i >= 53, 950],
    ['lines below left', 210, (i) => i < 60, 210],
    ['every line on screen and below left', 1010, (i) => i < 40, 600],
    ['none left', 1010, () => false, 0],
  ]) {
    list.items = rows;
    list.recompute(0);
    list.sc.scrollTop = top;
    list.updateItems(rows.filter((r) => stays(r.seq)), false);
    assert.equal(list.sc.scrollTop, want, what);
  }
  // A line that comes in above moves the position down by its height.
  list.items = rows.filter((r) => r.seq !== 5);
  list.recompute(0);
  list.sc.scrollTop = 1010;
  list.updateItems(rows, false);
  assert.equal(list.sc.scrollTop, 1030);
  list.updateItems(rows.slice(5), true);
  assert.equal(list.wantEnd, true, 'following: the end');
});

test('relativeAges: only keys that grow with the clock; a Sessions age is a figure of the read', () => {
  const ages = (text, view) => q.relativeAges(q.parse(text, { view }).ast, q.FIELDS[view]);
  assert.deepEqual(ages('age<15m -(ago>1h|2h OR dur>5m)', 'logs'), { ms: [900000, 3600000, 7200000], any: false });
  assert.deepEqual(ages('last~"^9"', 'logs'), { ms: [], any: true });
  for (const text of ['', 'time>=12:00 dur>5m age', 'dport:443']) assert.equal(ages(text, 'logs'), null, text);
  for (const text of ['age<15m', 'dur>5m timeout<30s']) assert.equal(ages(text, 'sessions'), null, text);
});
