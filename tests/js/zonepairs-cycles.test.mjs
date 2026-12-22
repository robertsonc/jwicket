// #175. Zone pairs rates against counted sends. Every flow here is a list of send instants, and a
// counter is the number of instants that have passed, so the expected totals come from the sends and
// not from the rate formula. All inputs are synthetic: no phase or interval is a device's.
// Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionSamples, laneStatus, totals } from '../../src/jwicket/static/js/zonepairs.js';
import { ZonePairs } from '../../src/jwicket/static/js/widgets/zonepairs.js';

const CYCLE = 20000; // one packet per flow every 20 s, as the lab generator sends
const T0 = Date.parse('2026-12-01T00:00:00Z');
const START = 1000; // packets each flow had sent before the first list
const BYTES = 100;
const near = (actual, expected, note) => assert.ok(Math.abs(actual - expected) < 1e-6, `${note}: ${actual}, expected ${expected}`);

/** Send phases in (0, 20 s]: the issue's uneven split, evenly paced, or all at once. */
function phases(pattern, count, firstMs, early) {
  return Array.from({ length: count }, (_, i) => {
    if (pattern === 'synchronized') return 16000;
    if (pattern === 'paced') return (i + 0.5) * CYCLE / count;
    return i < early ? (i + 0.5) * firstMs / early
      : firstMs + (i - early + 0.5) * (CYCLE - firstMs) / (count - early);
  });
}

/** How many of a flow's sends fall in (0, ms], counted one by one. */
function sends(phase, ms) {
  let n = 0;
  for (let at = phase; at <= ms; at += CYCLE) n += 1;
  return n;
}

function flow(i, packets, ms, more = {}) {
  return { id: String(i), session_id: String(i), policy: 'load', start_time: 'fixed', duration: 300 + Math.floor(ms / 1000),
    _zones: { from: 'trust', to: 'untrust', fromAll: ['trust'], toAll: ['untrust'] },
    in: { src: '192.0.2.1', dst: '198.51.100.1', sport: 10000 + i, dport: 9001, proto: 'udp', packets, bytes: packets * BYTES },
    out: { src: '198.51.100.1', dst: '192.0.2.1', sport: 9001, dport: 10000 + i, proto: 'udp', packets: 0, bytes: 0 }, ...more };
}

function observe(samples, ms, rows, { serverMs = ms, ...more } = {}) {
  return samples.observe({ scope: 'root', at: ms, readAt: new Date(T0 + serverMs).toISOString(), ttl: 30000,
    table: { status: 'ok', truncated: false, rows }, marked: rows, ...more });
}

const sum = sample => totals(sample.unique, sample.rates);

const CASES = [
  { count: 370, firstMs: 13120, early: 270, nominal: 18.5, uneven: [270, 244, 226], first: '20.58' },
  { count: 400, firstMs: 13770, early: 286, nominal: 20, uneven: [286, 259, 255], first: '20.77' },
];

test('the issue table follows from the send instants, and only complete cycles reach the nominal rate', () => {
  for (const { count, firstMs, early, nominal, uneven, first } of CASES) {
    for (const pattern of ['uneven', 'paced', 'synchronized']) {
      const plan = phases(pattern, count, firstMs, early);
      const samples = new SessionSamples();
      const at = [0, firstMs, 27000, 40000];
      const deltas = [];
      let packets = 0;
      at.forEach((ms, k) => {
        const total = sum(observe(samples, ms, plan.map((p, i) => flow(i + 1, START + sends(p, ms), ms))));
        if (!k) return assert.equal(total.in.pps, null);
        const seconds = (ms - at[k - 1]) / 1000;
        const sent = plan.reduce((n, p) => n + sends(p, ms) - sends(p, at[k - 1]), 0);
        near(total.in.pps, sent / seconds, `${pattern} ${count} at ${ms}`);
        near(total.in.bps, 8 * BYTES * sent / seconds, `${pattern} ${count} bits at ${ms}`);
        assert.deepEqual([total.in.ppsCount, total.out.pps, total.out.ppsCount], [count, 0, count]);
        // An interval shorter than a cycle holds no send or one send of each flow, never two.
        assert.ok(sent >= 0 && sent <= count);
        deltas.push(sent);
        packets += total.in.pps * seconds;
        if (k === 1 && pattern === 'uneven') assert.equal(total.in.pps.toFixed(2), first);
      });
      if (pattern === 'uneven') assert.deepEqual(deltas, uneven);
      if (pattern === 'synchronized') assert.deepEqual(deltas, [0, count, count]);
      near(packets, 2 * count, `${pattern} ${count} packets over two cycles`);
      near(packets / 40, nominal, `${pattern} ${count} over two cycles`);
    }
  }
});

test('partial observations: a missing counter leaves the total and its count, and is never a zero', () => {
  const { count, firstMs, early } = CASES[0];
  const plan = phases('uneven', count, firstMs, early);
  const at = [0, firstMs, 27000, 40000, 60000];
  const missing = i => i % 10 === 0; // 37 flows have no packet counter in the list at 27 s
  const samples = new SessionSamples();
  at.forEach((ms, k) => {
    const rows = plan.map((p, i) => {
      const r = flow(i + 1, START + sends(p, ms), ms);
      if (k === 2 && missing(i)) r.in.packets = null;
      return r;
    });
    const sample = observe(samples, ms, rows);
    if (!k) return;
    // Neither interval that touches the gap has a rate for those flows. The one after it does.
    const gap = k === 2 || k === 3;
    const measured = plan.filter((_, i) => !gap || !missing(i));
    const sent = measured.reduce((n, p) => n + sends(p, ms) - sends(p, at[k - 1]), 0);
    const t = sum(sample).in;
    assert.equal(t.ppsCount, gap ? 333 : 370);
    assert.equal(t.bpsCount, 370); // the byte counters were complete
    near(t.pps, sent / ((ms - at[k - 1]) / 1000), `at ${ms}`);
    assert.equal(sample.rates.get('1').in.pps === null, gap);
    assert.equal(laneStatus(t, count, sample.pending.size), gap ? 'Partial rates' : 'Measured');
  });
});

test('counter discontinuities: a visible one has no rate, a hidden one can only understate one interval', () => {
  // [counter at the last list, sends before the reset, sends after it, new identity or age, shown packets]
  const cases = [
    ['falls below the previous value', 100, 5, 40, {}, null],
    ['recovers to the previous value', 100, 5, 100, {}, 0],
    ['recovers past the previous value', 100, 5, 400, {}, 300],
    ['recovers with a new start time', 100, 5, 400, { start_time: 'later' }, null],
    ['recovers with a lower age', 100, 5, 400, { duration: 7 }, null],
  ];
  for (const [name, prev, before, after, change, shown] of cases) {
    const samples = new SessionSamples();
    observe(samples, 0, [flow(1, prev, 0)]);
    const pps = observe(samples, 20000, [flow(1, after, 20000, change)]).rates.get('1').in.pps;
    assert.equal(pps, shown === null ? null : shown / 20, name);
    if (shown !== null) {
      // What is lost is exactly the counter's value when it was reset. The rate is never too high.
      assert.equal(before + after - pps * 20, prev + before, name);
    }
    // The next interval is measured from the new counter, so nothing carries over.
    const next = flow(1, after + 60, 40000, change.start_time ? change : {});
    if (change.duration) next.duration = 27;
    assert.equal(observe(samples, 40000, [next]).rates.get('1').in.pps, 3, name);
  }
});

test('a joined list counts once and later cached copies of it neither add packets nor shorten an interval', () => {
  const { count, firstMs, early } = CASES[1];
  const plan = phases('uneven', count, firstMs, early);
  const samples = new SessionSamples();
  const rows = ms => plan.map((p, i) => flow(i + 1, START + sends(p, ms), ms));
  let packets = 0;
  let last = null;
  for (const ms of [0, firstMs, 27000, 40000]) {
    // The widget passes reused: false for a joined reply (meta.reused with meta.joined).
    const sample = observe(samples, ms, rows(ms));
    if (last !== null) {
      assert.equal(sample.seconds, (ms - last) / 1000);
      packets += sum(sample).in.pps * sample.seconds;
    }
    const { deadline } = samples;
    // The cache hit carries the old counters and the old read time, 1 s and 3 s later.
    for (const later of [1000, 3000]) {
      assert.equal(observe(samples, ms + later, rows(ms), { serverMs: ms, reused: true }), sample);
      assert.deepEqual([samples.at, samples.deadline], [ms, deadline]);
    }
    last = ms;
  }
  near(packets, 2 * count, 'packets over two cycles');
  // A cached copy of a list this tab never received has no known receipt time: no rate, then a new baseline.
  assert.equal(observe(samples, 45000, rows(44000), { serverMs: 44000, reused: true }), null);
  assert.equal(sum(observe(samples, 60000, rows(60000))).in.pps, null);
});

test('receipt delay moves one interval by at most its own change and cancels over the run', () => {
  // 50 packets a second, counted when the device reads the flow. The list ends and arrives `delay` ms later.
  const samples = new SessionSamples();
  const reads = [[0, 8000], [23000, 5000], [40000, 13000], [58000, 8000]];
  let packets = 0;
  reads.forEach(([ms, delay], k) => {
    const sample = observe(samples, ms + delay, [flow(1, START + ms / 20, ms)]);
    if (!k) return;
    const change = (delay - reads[k - 1][1]) / 1000;
    near(sample.rates.get('1').in.pps, 50 * (1 - change / sample.seconds), `list ${k}`);
    packets += sample.rates.get('1').in.pps * sample.seconds;
  });
  near(packets / 58, 50, 'the whole run'); // first and last delay are the same
});

test('elapsed time: very short intervals stay finite, and none at all gives no rate', () => {
  for (const [ms, pps] of [[1, 2000], [0.005, 400000], [0, null], [-5, null]]) {
    const samples = new SessionSamples();
    observe(samples, 1000, [flow(1, 10, 0)]);
    const got = observe(samples, 1000 + ms, [flow(1, 12, 0)], { serverMs: 2000 }).rates.get('1').in.pps;
    if (pps === null) assert.equal(got, null);
    else near(got / pps, 1, `${ms} ms`);
  }
});

test('elapsed time: a server clock step never changes a rate, it only withholds it', () => {
  // [server clock step in ms, rate of the interval that contains it]
  for (const [step, pps] of [[0, 50], [3000, 50], [-3000, 50], [3600000, null], [-3600000, null]]) {
    const samples = new SessionSamples();
    const read = (ms, serverMs) => observe(samples, ms, [flow(1, START + ms / 20, ms)], { serverMs }).rates.get('1').in.pps;
    read(0, 0);
    assert.equal(read(20000, 20000), 50);
    assert.equal(read(40000, 40000 + step), pps, `step ${step}`);
    assert.equal(read(60000, 60000 + step), 50, `after step ${step}`);
  }
});

test('elapsed time: a receipt clock that stopped while the computer slept gives no rate', () => {
  // 1 packet a second. The computer sleeps for 285 s between two lists that the browser's clock puts
  // 15 s apart: dividing by those 15 s would show 20 pps.
  const samples = new SessionSamples();
  const read = (ms, serverMs) => observe(samples, ms, [flow(1, START + serverMs / 1000, serverMs)], { serverMs });
  read(0, 0);
  assert.equal(read(15000, 15000).rates.get('1').in.pps, 1);
  assert.equal(samples.begin(29000), false); // the poll starts in time by the browser's clock
  const woke = read(30000, 315000);
  assert.equal(woke.rates.get('1').in.pps, null);
  assert.equal(woke.pending.size, 1);
  assert.equal(read(45000, 330000).rates.get('1').in.pps, 1);
});

// ---- what the widget shows ---------------------------------------------------------------------

const noop = () => {};
function element(tag, attrs = {}, ...children) {
  const all = () => children.flat(Infinity).filter(n => n?.tag).flatMap(n => [n, ...n.all()]);
  return { tag, attrs: attrs || {}, all, setAttribute: noop, append: (...nodes) => children.push(...nodes),
    unshift: noop, contains: () => false, querySelectorAll: () => [],
    replaceChildren: (...nodes) => { children = nodes; },
    getContext: () => ({}),
    set textContent(text) { children = [text]; },
    get textContent() { return children.flat(Infinity).map(n => n?.tag ? n.textContent : n ?? '').join(' '); } };
}

/** Zone pairs with a real render(), fed one list at a time by `show`. */
function widget(t) {
  let now = 0;
  t.mock.method(performance, 'now', () => now);
  Object.assign(globalThis, { document: { hidden: false, activeElement: null }, cancelAnimationFrame: noop, requestAnimationFrame: noop,
    window: { matchMedia: () => ({ addEventListener: noop, removeEventListener: noop }) } });
  t.after(() => { for (const key of ['document', 'cancelAnimationFrame', 'requestAnimationFrame', 'window']) delete globalThis[key]; });
  const tools = element('div');
  const view = { h: element, V: String, P: String, el: element('main'), body: {}, deviceKey: '{}',
    tools: { prepend: tools.append, classList: { toggle: noop } }, intervalS: () => 15, zoneState: () => ({ ok: true }),
    fmt: { plural: (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`, stamp: String },
    ctx: { store: { scope: 'root', lastInventory: { scope: { policies: { status: 'ok' },
      zones: { status: 'ok', rows: [{ name: 'trust' }, { name: 'untrust' }] } } } } } };
  const pairs = new ZonePairs(view);
  pairs.active = true;
  return {
    pairs,
    show(ms, rows) {
      now = ms;
      view.current = rows;
      view.indexById = new Map(rows.map((r, i) => [r.id, i]));
      view.payload = { meta: { read_at: new Date(T0 + ms).toISOString() }, sessions: { status: 'ok', truncated: false, rows } };
      pairs.observe(view.payload, rows);
      pairs.render();
      return pairs.el.all().filter(n => n.attrs.class === 'zp-rate')
        .map(line => line.all().filter(n => n.tag === 'td').map(n => n.textContent.trim().replace(/\s+/g, ' ')));
    },
  };
}

test('the matrix shows counts only, and the detail shows a missing rate as a dash with its contributors', t => {
  const { pairs, show } = widget(t);
  const rows = (ms, change = noop) => [1, 2, 3, 4].map(i => {
    const r = flow(i, START + ms / 1000, ms);
    change(r, i);
    return r;
  });
  const blank = (r, wing) => { r[wing].packets = r[wing].bytes = null; };

  show(0, rows(0));
  const cell = pairs.el.all().find(n => n.attrs.class === 'zp-cell');
  assert.equal(cell.textContent.replace(/\s+/g, ' '), '4 1 host');
  assert.doesNotMatch(pairs.el.textContent, /pps|Mbps|Measured|Idle/);

  pairs.from = 'trust';
  pairs.to = 'untrust';
  const dash = ['— (0/4)', '— (0/4)'];
  assert.deepEqual(show(20000, rows(20000)), [['4', '0.003', 'Measured'], ['0', '0', 'Idle']]);
  // One flow without forward counters, and none with reply counters: a subtotal and a dash.
  assert.deepEqual(show(40000, rows(40000, (r, i) => { if (i === 1) blank(r, 'in'); blank(r, 'out'); })),
    [['3 (3/4)', '0.002 (3/4)', 'Partial rates'], [...dash, 'Counters unavailable']]);
  // The first complete list after the gap still has no earlier value for those counters.
  assert.deepEqual(show(60000, rows(60000)),
    [['3 (3/4)', '0.002 (3/4)', 'Partial rates'], [...dash, 'Counters unavailable']]);
  // Zero from the measured flows is not an idle pair while another flow's rate is unknown.
  assert.deepEqual(show(80000, rows(60000, (r, i) => { if (i === 1) blank(r, 'in'); }))[0],
    ['0 (3/4)', '0 (3/4)', 'Partial rates']);
  // Every counter went down: nothing is measured, so nothing is a zero.
  assert.deepEqual(show(100000, rows(0, r => { r.duration = 900; r.in.packets = r.in.bytes = 1; }))[0],
    [...dash, 'Counters unavailable']);
  // New sessions: still a dash, with the reason.
  assert.deepEqual(show(120000, rows(0, r => { r.start_time = 'later'; })),
    [[...dash, 'Awaiting second sample'], [...dash, 'Awaiting second sample']]);
  pairs.stop();
});
