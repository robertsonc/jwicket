// Sessions diagnostics use the same browser poll as Table and Zone pairs.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as q from '../../src/jwicket/static/js/query.js';
import { SessionsView } from '../../src/jwicket/static/js/views/sessions.js';
import { PollingDiagnostics } from '../../src/jwicket/static/js/widgets/polling.js';

const noop = () => {};
function element(tag, attrs, ...children) {
  return { tag, attrs, children, hidden: !!attrs.hidden, textContent: children[0],
    setAttribute(key, value) { attrs[key] = value; } };
}

function response(id, extra = {}, total = 1800) {
  return {
    ok: true, status: 200, timingMs: { headers: 1850, body: 25, parse: 4, encode: 3, bytes: 12500 },
    data: {
      meta: {
        sample_id: id, read_at: '2026-12-14T01:00:00Z',
        timing_ms: { summary_rpc: 51, list_wait: 0, list_rpc: 1700, normalize: 39.81, read_total: total },
        ...extra,
      },
      sessions: { status: 'ok', rows: [] },
    },
  };
}

function fixture(t) {
  let now = 0;
  t.mock.method(performance, 'now', () => now);
  const diag = new PollingDiagnostics(element, noop);
  const value = name => diag.cells[name].textContent;
  const read = (res, at, accepted = true, active = true) => {
    now = at + 6;
    diag.record(res, at, accepted, active);
  };
  const tick = at => { now = at; diag.tick(); };
  const toggle = diag.button.attrs.on.click;
  return { diag, value, read, tick, toggle };
}

test('disclosure keeps the latest original read, per-delivery costs and a monotonic receipt clock', t => {
  const { diag, value, read, tick, toggle } = fixture(t);
  assert.equal(diag.button.attrs['aria-controls'], diag.el.attrs.id);
  assert.equal(diag.el.hidden, true);
  read(response('a'), 1000);
  tick(4100);
  assert.equal(value('age'), '—'); // collapsed panel does no periodic DOM work
  toggle();
  assert.equal(diag.button.attrs['aria-expanded'], 'true');
  assert.equal(diag.el.hidden, false);
  assert.equal(value('age'), '3 s');
  assert.equal(value('gap'), '—');
  assert.equal(value('delivery'), 'Fresh read');
  assert.deepEqual(['summary_rpc', 'gauge_rpc', 'list_wait', 'list_rpc', 'normalize', 'read_total'].map(value),
    ['51 ms', '—', '0 ms', '1,700 ms', '39.81 ms', '1,800 ms']);
  assert.deepEqual(['headers', 'body', 'parse', 'encode', 'bytes', 'update'].map(value),
    ['1,850 ms', '25 ms', '4 ms', '3 ms', '12.5 kB', '6 ms']);
  toggle();
  assert.equal(diag.button.attrs['aria-expanded'], 'false');
  assert.equal(diag.el.hidden, true);
});

test('one observation per ID, including a joined result, regardless of wall clock or cache deliveries', t => {
  const { value, read, toggle } = fixture(t);
  toggle();
  read(response('prior', { reused: true }), 0);
  assert.equal(value('age'), '—');
  assert.equal(value('count'), '0');
  read(response('a'), 1000);
  const joined = response('b', { reused: true, joined: true });
  read(joined, 12000); // same read_at as a, distinct sample_id
  assert.equal(value('delivery'), 'Joined read');
  assert.equal(value('gap'), '11 s');
  assert.equal(value('count'), '2');
  read(joined, 14000);
  assert.equal(value('delivery'), 'Repeat');
  assert.equal(value('age'), '2 s');
  const cached = response('b', { reused: true });
  cached.timingMs = { headers: 11 };
  read(cached, 15000);
  assert.equal(value('delivery'), 'Cache hit');
  assert.equal(value('age'), '3 s');
  assert.equal(value('headers'), '11 ms');
  assert.equal(value('encode'), '—');
  assert.equal(value('list_rpc'), '1,700 ms');
  assert.equal(value('count'), '2');
  read(response('c'), 19650);
  assert.equal(value('gap'), '7.65 s');
  assert.equal(value('count'), '3');
});

test('missing stages, refusals, interruptions and resets never manufacture fresh observations', t => {
  const { diag, value, read, toggle } = fixture(t);
  toggle();
  read(response('a'), 0);
  read(response('b'), 8000);
  assert.equal(value('gap'), '8 s');
  read(response('c', { timing_ms: { gauge_rpc: 8, summary_rpc: 60, list_rpc: -1 } }), 12000, false);
  assert.equal(value('delivery'), 'No list');
  assert.equal(value('age'), '4 s');
  assert.equal(value('gap'), '—');
  assert.equal(value('gauge_rpc'), '8 ms');
  assert.equal(value('list_rpc'), '—');
  assert.equal(value('normalize'), '—');
  read({ status: 429 }, 18000, false);
  assert.equal(value('delivery'), 'HTTP 429');
  assert.equal(value('summary_rpc'), '—');
  assert.equal(value('age'), '10 s');
  read(response('d'), 26000);
  assert.equal(value('gap'), '—');
  assert.equal(value('count'), '3');
  diag.interrupt();
  read(response('e'), 34000);
  assert.equal(value('gap'), '—');
  read(response('f'), 42000, true, false);
  read(response('g'), 50000);
  assert.equal(value('gap'), '—');
  diag.reset();
  assert.equal(value('count'), '0');
  for (const name of ['p50', 'p95', 'delivery', 'age', 'gap', 'update', 'headers', 'list_rpc']) {
    assert.equal(value(name), '—');
  }
});

test('read percentiles use nearest rank over at most 20 distinct recent observations', t => {
  const { diag, value, read, toggle } = fixture(t);
  toggle();
  for (let i = 1; i <= 21; i++) read(response(String(i), {}, i * 100), i * 8000);
  assert.equal(diag.history.length, 20);
  assert.equal(value('count'), '20');
  assert.equal(value('p50'), '1,100 ms');
  assert.equal(value('p95'), '2,000 ms');
  read(response('21', { reused: true }), 170000);
  read(response('20', { reused: true, joined: true }), 172000);
  assert.equal(value('p50'), '1,100 ms');
  assert.equal(value('age'), '4 s');
});

test('the real poll uses a single request, times the synchronous view update and ignores aborted reads', async t => {
  globalThis.document = { hidden: false };
  t.after(() => { delete globalThis.document; });
  const { diag, value, toggle, tick } = fixture(t);
  const schedules = [];
  let calls = 0, user = 'first';
  const view = Object.assign(Object.create(SessionsView.prototype), {
    ctx: {
      store: { scope: 'root' },
      api: { get: async (path, params) => {
        assert.equal(path, '/api/sessions');
        assert.deepEqual(params, { scope: 'root' });
        calls++;
        tick(calls * 7000);
        return response(String(calls), { read_as: { user, backend: 'fixture' } });
      } },
    },
    diagnostics: diag, device: {}, deviceKey: '{}', limit: 500, pollSeq: 0,
    strip: { classList: { add: noop, remove: noop } },
    apply(data) { this.payload = data; tick(calls * 7000 + 15); },
    renderReadProgress: noop, renderLive: noop,
    schedule: wait => schedules.push(wait),
  });
  toggle();
  await view.poll();
  await view.poll();
  assert.equal(calls, 2);
  // The fixture replies carry no suggestion, so each wait is the 15 s floor for a session read.
  assert.deepEqual(schedules, [15000, 15000]);
  assert.equal(value('count'), '2');
  assert.equal(value('gap'), '7 s');
  assert.equal(value('update'), '15 ms');
  const late = view.poll();
  view.inflight.abort();
  await late;
  assert.equal(value('count'), '2');
  assert.equal(schedules.length, 2);
  user = 'second';
  await view.poll();
  assert.equal(value('count'), '1');
  assert.equal(value('gap'), '—');
  Object.assign(view, { pairs: { interrupt: noop, reset: noop }, renderNext: noop });
  view.ctx.ui = { announce: noop };
  view.togglePause();
  await view.poll(true);
  assert.equal(value('count'), '2');
  assert.equal(value('gap'), '—');
  view.ctx.store.scope = 'other';
  view.renderAll = view.renderFacets = noop;
  view.onScope();
  assert.equal(value('count'), '0');
  assert.equal(value('age'), '—');
  assert.equal(calls, 5);
});

test('original stage percentiles omit skipped work and never change latest delivery costs', t => {
  const { diag, value, read, toggle } = fixture(t);
  toggle();
  read(response('a', { timing_ms: { list_rpc: 512, gauge_rpc: 45, list_wait: 0 } }), 0);
  read(response('b', { timing_ms: { list_rpc: 580, list_wait: 10 } }), 6000);
  const hit = response('b', { reused: true, timing_ms: { list_rpc: 580 } });
  hit.timingMs.headers = 8;
  read(hit, 6500);
  const choose = mode => {
    diag.statistic.value = mode;
    diag.statistic.attrs.on.change();
  };
  choose('50');
  assert.equal(value('list_rpc'), '512 ms (n=2)');
  assert.equal(value('gauge_rpc'), '45 ms (n=1)');
  assert.equal(value('list_wait'), '0 ms (n=2)');
  assert.equal(value('normalize'), '—');
  choose('95');
  assert.equal(value('list_rpc'), '580 ms (n=2)');
  assert.equal(value('headers'), '8 ms');
  choose('last');
  assert.equal(value('gauge_rpc'), '—');
  assert.equal(value('list_rpc'), '580 ms');
});

test('latest RPC counts include failed attempts and exclude new work on shared delivery', t => {
  const { diag, value, read, toggle } = fixture(t);
  toggle();
  const rpc_attempts = { summary: 1, gauge: 1, list: 1 };
  read(response('a', { rpc_attempts }), 0);
  assert.equal(value('attempts'), '1 / 1 / 1');
  assert.equal(value('newCalls'), '3');
  for (const joined of [false, true]) {
    read(response('b', { rpc_attempts, reused: true, joined }), 1000);
    assert.equal(value('attempts'), '1 / 1 / 1');
    assert.equal(value('newCalls'), '0');
  }
  diag.statistic.value = '95';
  read(response('c', { rpc_attempts: { summary: 1, gauge: 0, list: 0 } }), 2000, false);
  assert.equal(value('attempts'), '1 / 0 / 0');
  assert.equal(value('newCalls'), '1');
  for (const missing of [undefined, { summary: 1 }, { ...rpc_attempts, list: true }]) {
    read(response('d', { rpc_attempts: missing }), 3000);
    assert.equal(value('attempts'), '—');
    assert.equal(value('newCalls'), '—');
  }
  read(response('e', { rpc_attempts }), 4000);
  diag.reset();
  assert.equal(value('attempts'), '—');
  assert.equal(value('newCalls'), '—');
});

test('optional handler CPU stays separate from wall time and follows each delivery', t => {
  const { diag, read, value, toggle } = fixture(t);
  toggle();
  const res = response('a', { thread_cpu_ms: { read_total: 14, list_rpc: 0 } });
  res.timingMs.encodeCPU = 1.2;
  read(res, 1000);
  assert.equal(value('readCPU'), '14 ms');
  assert.equal(value('listCPU'), '0 ms');
  assert.equal(value('encodeCPU'), '1.2 ms');
  res.data.meta.reused = true;
  res.timingMs.encodeCPU = 2;
  read(res, 1100);
  assert.equal(value('readCPU'), '14 ms');
  assert.equal(value('encodeCPU'), '2 ms');
  assert.equal(value('count'), '1');
  // The adapter's own threads and other processes did work this clock cannot see.
  const note = diag.el.children.find(child => child?.tag === 'p').textContent;
  assert.match(note, /only the latest server request thread/);
  assert.match(note, /NETCONF transport threads and other processes are not in it, so 0 ms does not mean no work/);
  read(response('b'), 7000);
  for (const key of ['readCPU', 'listCPU', 'encodeCPU']) assert.equal(value(key), '—');
});

test('"Filter in the browser instead" holds an address the server named as a prefix', () => {
  // After a filter the device did not accept, the reply's filters say 10.0.0.1/32 for src:10.0.0.1.
  for (const [text, named] of [['src:10.0.0.1', '10.0.0.1/32'], ['src:10.10.3.4/16', '10.10.0.0/16'], ['src:[2001:db8::1]', '2001:db8::1/128']]) {
    const view = Object.assign(Object.create(SessionsView.prototype), { q, rejected: new Map([['src', named]]) });
    assert.deepEqual(view.planFor(q.parse(text, { view: 'sessions' }).ast).device, {}, text);
    view.rejected.set('src', '192.0.2.0/24');
    assert.notDeepEqual(view.planFor(q.parse(text, { view: 'sessions' }).ast).device, {}, `${text}: another value is sent`);
  }
});
