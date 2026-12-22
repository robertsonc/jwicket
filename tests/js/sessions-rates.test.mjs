// Tests for the Sessions view's per-session rate sampling (issue #140): the table's rate and its kind,
// the detail panel's rate history and the export, all from SessionsView.apply with a controlled clock.
// The sequences are the issue's (a missing wing, both counters missing, a counter that went down, a
// reused read, a genuine idle session); the last test runs each through Zone pairs' sampler
// (zonepairs.js) too and checks both agree. The inputs are synthetic. Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionsView } from '../../src/jwicket/static/js/views/sessions.js';
import { SessionSamples } from '../../src/jwicket/static/js/zonepairs.js';

const T0 = Date.parse('2026-12-01T00:00:00Z');

function makeView() {
  return Object.assign(Object.create(SessionsView.prototype), {
    ctx: {
      store: { setSessionsLast() {}, policyIndex: () => null },
      ui: { noteFixture() {}, announce() {} },
    },
    fmt: { plural: (n, w) => `${n} ${w}`, num: String },
    polls: 0, prevIds: null, prevComplete: false, history: [], current: [],
    known: new Map(), ended: new Map(), colKey: 'fixture', stale: false,
    markBackups() {}, recompute() {}, renderAll() {}, tryOpenWanted() {},
  });
}

const wing = (bytes) => (bytes === undefined ? { packets: null, bytes: null } : { packets: 1, bytes });

/**
 * One read of one session, `s` seconds after T0, received at the same moment (`readS` moves the
 * server's read time for a replayed read, `wallS` the browser's wall clock). With `pairs`, Zone pairs samples the same reply.
 */
function read(view, s, inBytes, outBytes, { meta = {}, readS = s, pairs = null, dur = 60 + readS, wallS = s } = {}) {
  const data = {
    meta: { read_at: new Date(T0 + readS * 1000).toISOString(), ...meta },
    sessions: {
      status: 'ok', truncated: false,
      rows: [{ id: '7', start_time: '2026-11-30T23:59:00Z', duration: dur, in: wing(inBytes), out: wing(outBytes) }],
    },
  };
  const realNow = Date.now;
  const realMono = performance.now;
  Date.now = () => T0 + wallS * 1000;
  performance.now = () => s * 1000;
  try {
    view.apply(data);
  } finally {
    Date.now = realNow;
    performance.now = realMono;
  }
  const r = view.current[0];
  const pair = pairs && pairs.observe({ scope: 'root', at: s * 1000, readAt: data.meta.read_at, ttl: 60_000, table: data.sessions, marked: view.current });
  return { rate: r.rate, live: r._live, kind: r._rateKind, export: view.exportRow(r), pair: pair && pair.rates.get('7') };
}

const hist = (view) => view.known.get('7').hist.slice();

test('control: steady counters give a live rate on every later poll', () => {
  const v = makeView();
  const first = read(v, 0, 100, 0);
  assert.equal(first.live, false);
  assert.equal(first.kind, 'average');
  assert.equal(first.rate, 100 / 60); // the lifetime average, dim, not a live zero
  assert.equal(first.export.rate_kind, 'average');
  assert.deepEqual([read(v, 5, 200, 0), read(v, 10, 300, 0)].map((x) => [x.rate, x.live, x.kind]),
    [[20, true, 'live'], [20, true, 'live']]);
  assert.deepEqual(hist(v), [20, 20]);
});

test('a missing wing is partial, not a live zero, and the next complete read rebaselines', () => {
  const v = makeView();
  read(v, 0, 100, 10000);
  const mid = read(v, 5, 200, undefined);
  assert.deepEqual([mid.rate, mid.live, mid.kind], [null, false, 'partial']);
  assert.equal(mid.export.rate_bytes_per_s, '');
  assert.equal(mid.export.rate_kind, 'partial');
  const back = read(v, 10, 300, 10200);
  assert.equal(back.live, false); // no 2,060 B/s spike across the gap
  assert.equal(back.kind, 'average');
  assert.equal(back.export.rate_kind, 'average');
  const next = read(v, 15, 400, 10300);
  assert.deepEqual([next.rate, next.live], [40, true]);
  assert.deepEqual(hist(v), [40]);
});

test('both counters missing leave no stale baseline behind', () => {
  const v = makeView();
  read(v, 0, 100, 0);
  const mid = read(v, 5, undefined, undefined);
  assert.deepEqual([mid.rate, mid.live, mid.kind], [null, false, 'unavailable']);
  assert.equal(mid.export.rate_kind, 'unavailable');
  const back = read(v, 10, 300, 0);
  assert.equal(back.live, false); // not 40 B/s over a 10 s change
  assert.equal(back.kind, 'average');
  assert.deepEqual(hist(v), []);
  assert.deepEqual(read(v, 15, 400, 0).rate, 20);
});

test('a counter that went down is a reset, not a live zero, and rebaselines', () => {
  const v = makeView();
  read(v, 0, 100, 0);
  const reset = read(v, 5, 10, 0);
  assert.deepEqual([reset.rate, reset.live, reset.kind], [null, false, 'reset']);
  assert.equal(reset.export.rate_bytes_per_s, '');
  assert.equal(reset.export.rate_kind, 'reset');
  const next = read(v, 10, 110, 0);
  assert.deepEqual([next.rate, next.live], [20, true]);
  assert.deepEqual(hist(v), [20]);
});

test('a reused read (same read_at, meta.reused) leaves the history and the baseline unchanged', () => {
  const v = makeView();
  read(v, 0, 100, 0);
  read(v, 5, 200, 0);
  const polls = v.known.get('7').polls;
  // The same read, replayed 2 s later: the server's read time has not moved.
  const again = read(v, 7, 200, 0, { readS: 5, meta: { reused: true } });
  assert.deepEqual([again.rate, again.live, again.kind], [20, true, 'live']); // still the last measured rate
  assert.deepEqual(hist(v), [20]);
  assert.equal(v.known.get('7').polls, polls);
  assert.deepEqual([read(v, 10, 300, 0).rate, hist(v)], [20, [20, 20]]); // over 5 s, not 3 s
});

test('a read time that goes back starts a new baseline instead of freezing the last live rate', () => {
  const v = makeView();
  read(v, 0, 100, 0);
  assert.deepEqual([read(v, 5, 200, 0).rate, hist(v)], [20, [20]]);
  // The device's clock is stepped back 4 s: the next read is stamped before the last one, while the
  // session keeps ageing and its counters keep growing.
  const back = read(v, 10, 400, 0, { readS: 1, dur: 70 });
  assert.equal(back.kind, 'average'); // not the frozen 'live' 20, and no rate across the step
  assert.equal(back.live, false);
  assert.deepEqual(hist(v), [20]);
  const after = read(v, 15, 500, 0, { readS: 6, dur: 75 });
  assert.deepEqual([after.rate, after.live, after.kind], [20, true, 'live']); // measured again from the new baseline
  assert.deepEqual(hist(v), [20, 20]);
});

test('a step of the browser wall clock does not change a rate', () => {
  for (const step of [-16, 60]) {
    const v = makeView();
    read(v, 0, 1000, 0);
    const next = read(v, 20, 1200, 0, { wallS: 20 + step });
    assert.deepEqual([next.rate, next.kind], [10, 'live'], `${step} s`);
  }
});

test('a computer that slept between two reads gives no inflated rate, and the next read measures again', () => {
  const v = makeView();
  read(v, 0, 1000, 0);
  // 20 s on the browser's stopped clock, 620 s on the server's.
  const woke = read(v, 20, 7200, 0, { readS: 620, wallS: 620 });
  assert.deepEqual([woke.live, woke.kind], [false, 'average']);
  assert.deepEqual(hist(v), []);
  const next = read(v, 40, 7400, 0, { readS: 640, wallS: 640 });
  assert.deepEqual([next.rate, next.kind], [10, 'live']);
});

test('a genuine measured zero stays live and distinct from the first-sample average', () => {
  const v = makeView();
  const first = read(v, 0, 100, 50);
  const idle = read(v, 5, 100, 50);
  assert.deepEqual([first.live, first.kind, first.rate], [false, 'average', 150 / 60]);
  assert.deepEqual([idle.live, idle.kind, idle.rate], [true, 'live', 0]);
  assert.equal(idle.export.rate_bytes_per_s, 0);
  assert.equal(idle.export.rate_kind, 'live');
  assert.deepEqual(hist(v), [0]);
});

test('the table, history and export agree with Zone pairs on the same sequences', () => {
  // [seconds, read time, in bytes, out bytes]; undefined is a missing counter.
  const sequences = {
    control: [[0, 0, 100, 0], [5, 5, 200, 0], [10, 10, 300, 0]],
    'missing wing': [[0, 0, 100, 10000], [5, 5, 200, undefined], [10, 10, 300, 10200], [15, 15, 400, 10300]],
    'both missing': [[0, 0, 100, 0], [5, 5, undefined, undefined], [10, 10, 300, 0], [15, 15, 400, 0]],
    reset: [[0, 0, 100, 0], [5, 5, 10, 0], [10, 10, 110, 0]],
    reused: [[0, 0, 100, 0], [5, 5, 200, 0], [7, 5, 200, 0], [10, 10, 300, 0]],
    idle: [[0, 0, 100, 50], [5, 5, 100, 50]],
  };
  for (const [name, steps] of Object.entries(sequences)) {
    const v = makeView();
    const pairs = new SessionSamples();
    const live = [];
    for (const [s, readS, i, o] of steps) {
      const x = read(v, s, i, o, { readS, pairs });
      const both = x.pair.in.bps !== null && x.pair.out.bps !== null;
      assert.equal(x.live, both, `${name} at ${s} s: live only when Zone pairs measured both directions`);
      assert.equal(x.export.rate_kind === 'live', both, `${name} at ${s} s: export`);
      if (both) {
        assert.equal(x.rate, (x.pair.in.bps + x.pair.out.bps) / 8, `${name} at ${s} s: the same bytes per second`);
        if (readS === s) live.push(x.rate);
      }
    }
    assert.deepEqual(hist(v), live, `${name}: the history holds each fresh live rate once`);
  }
});
