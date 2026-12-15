import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionSamples, classify, project, totals, laneStatus, application, visual, PulseLane } from '../../src/jwicket/static/js/zonepairs.js';
import { SessionsView } from '../../src/jwicket/static/js/views/sessions.js';
import { focusTarget, ZonePairs } from '../../src/jwicket/static/js/widgets/zonepairs.js';
import { sessionCopies } from '../../src/jwicket/static/js/query.js';

const zones = (from='trust', to='untrust') => ({from, to, fromAll:[from], toAll:[to]});
function row(id=1,p=10,b=1000) {
  return { id: String(id), session_id: String(id), start_time:'start1', duration: 10,
    _zones:zones(), _role:null, _backup:false, policy:'web', application:'junos:SSL',
    in:{src:'192.0.2.5',dst:'198.51.100.20',sport:40000,dport:443,proto:'tcp',packets:p,bytes:b},
    out:{src:'198.51.100.20',dst:'192.0.2.5',sport:443,dport:40000,proto:'tcp',packets:p*2,bytes:b*2} };
}

function read(s, t, rows, options = {}) {
  return s.observe({ scope: 'root', at: t * 1000, readAt: new Date(1700000000000 + t * 1000).toISOString(),
    ttl: 10000, table: { rows, status: 'ok', truncated: false }, marked: rows, ...options });
}

test('measure forward and return separately over actual elapsed seconds', () => {
  const s = new SessionSamples();
  assert.equal(read(s, 0, [row()]).rates.get('1').in.pps, null);
  const r = row(1, 1210, 2500);
  r.out.packets = 8020;
  const p = read(s, 4, [r]);
  assert.deepEqual(p.rates.get('1').in, { pps: 300, bps: 3000 });
  assert.deepEqual(p.rates.get('1').out, { pps: 2000, bps: 6000 });
  assert.equal(read(s, 9, [r]).rates.get('1').in.pps, 0);
});

test('new, missing and reset counters do not change measured subtotals', () => {
  const s = new SessionSamples();
  read(s, 0, [row(), row(2, 5000), row(3)]);
  const r = row(3, 5, 1500);
  r.out.packets = null;
  const p = read(s, 5, [row(1, 60), row(4, 9000), r]);
  const t = totals(p.unique, p.rates);
  assert.deepEqual(t.in, { pps: 10, ppsCount: 1, bps: 800, bpsCount: 2 });
  assert.equal(t.out.ppsCount, 1);
  assert.equal(read(s, 8, [row(2)]).rates.get('2').in.pps, null);
});

test('cached replies do not renew freshness and invalid reads clear continuity', () => {
  const s = new SessionSamples();
  const p = read(s, 0, [row()]);
  assert.equal(read(s, 3, [row()], { readAt: new Date(1700000000000).toISOString() }), p);
  assert.equal(s.deadline, 10000);
  assert.equal(read(s, 11, [row()]).seconds, null);
  for (const table of [{ status: 'ok', truncated: true, rows: [] }, { status: 'refused' }, { status: 'denied' }]) {
    assert.equal(read(s, 12, [], { table }), null);
    assert.equal(read(s, 13, [row()]).seconds, null);
  }
});

test('scope, age, tuple, role and session reuse invalidate the baseline', () => {
  for (const change of [{ start_time: 'later' }, { duration: 1 }, { _role: 'active' },
    { location: 'other' }, { policy: 'other' }, { in: { ...row().in, sport: 3 } }]) {
    const s = new SessionSamples();
    read(s, 0, [row()]);
    assert.equal(read(s, 4, [{ ...row(), ...change }]).rates.get('1').in.pps, null);
    assert.equal(read(s, 5, [row()], { scope: 'changed' }).seconds, null);
  }
});

// Synthetic five-second polling. Session list reads complete after the wait.
test('a timely poll keeps counters through slow reads, but never extends motion', () => {
  for (const latency of [2, 5, 6, 26.348]) {
    const s = new SessionSamples();
    const gap = 5 + latency;
    read(s, 0, [row()]);
    for (let i = 1; i <= 3; i++) {
      const prev = (i - 1) * gap;
      s.begin(prev * 1000 + 5000);
      if (gap >= 10) {
        assert.equal(s.expire(s.deadline), true);
        assert.equal(s.sample, null);
        assert.equal(s.expire(s.deadline), false);
      }
      const p = read(s, i * gap, [row(1, 10 + Math.round(i * gap * 1000))]);
      assert.ok(Math.abs(p.seconds - gap) < 1e-9);
      assert.ok(Math.abs(p.rates.get('1').in.pps - 1000) < 1e-9);
    }
  }
});

test('missing, late, interrupted or overlong requests cannot bridge a stale sample', () => {
  for (const [starts, end] of [[[], 10], [[10], 11], [[5, 7], 8], [[5], 35]]) {
    const s = new SessionSamples();
    read(s, 0, [row()]);
    for (const t of starts) s.begin(t * 1000);
    // No expiry tick before the next reply.
    const p = read(s, end, [row(1, 100)]);
    assert.equal(p.rates.get('1').in.pps, null);
  }
  const s = new SessionSamples();
  read(s, 0, [row()]);
  s.begin(5000);
  s.expire(10000);
  assert.equal(s.last.size, 1);
  assert.equal(s.expire(35000), true);
  assert.equal(s.last.size, 0);
  assert.equal(read(s, 36, [row(1, 100)]).seconds, null);
});

test('a cache hit cannot renew the collection window or restore an interrupted sample', () => {
  const s = new SessionSamples();
  const first = read(s, 0, [row()]);
  const duplicate = { readAt: new Date(1700000000000).toISOString() };
  s.begin(5000);
  assert.equal(read(s, 8, [row()], duplicate), first);
  assert.equal(s.expire(10000), true);
  assert.equal(read(s, 11, [row()], duplicate), null);
  s.reset();
  assert.equal(read(s, 12, [row()], { reused: true }), null);
  assert.equal(read(s, 17, [row()]).seconds, null);
  s.begin(22000);
  assert.equal(read(s, 28, [row()], { reused: true }), null);
  assert.equal(read(s, 33, [row()]).seconds, null);
});

test('a waiting tab can measure new shared lists without renewing a cached sample', t => {
  let now = 0;
  t.mock.method(performance, 'now', () => now);
  globalThis.document = { hidden: false };
  t.after(() => { delete globalThis.document; });
  const pairs = Object.assign(Object.create(ZonePairs.prototype), {
    view: { ctx: { store: { scope: 'root' } }, intervalS: () => 5 }, samples: new SessionSamples(),
  });
  function receive(at, stamp, joined) {
    now = at;
    const rows = [row(1, stamp)];
    const meta = { read_at: new Date(1700000000000 + stamp).toISOString(), reused: true };
    if (joined) meta.joined = true;
    pairs.observe({ meta, sessions: { status: 'ok', truncated: false, rows } }, rows);
  }
  receive(0, 0, true);
  pairs.begin(5000);
  receive(7000, 7000, true);
  assert.equal(pairs.samples.sample.rates.get('1').in.pps, 1000);
  const deadline = pairs.samples.deadline;
  receive(7500, 7000, false);
  assert.equal(pairs.samples.deadline, deadline);
  receive(8000, 7000, true);
  assert.equal(pairs.samples.deadline, deadline);
  receive(8500, 8000, false);
  assert.equal(pairs.samples.sample, null);
});

test('Sessions hands a slow read to the widget and clears motion before receiving new counters', async t => {
  let now = 0;
  t.mock.method(performance, 'now', () => now);
  globalThis.document = { hidden: false };
  globalThis.cancelAnimationFrame = () => {};
  t.after(() => { delete globalThis.document; delete globalThis.cancelAnimationFrame; });
  const view = Object.assign(Object.create(SessionsView.prototype), {
    ctx: { store: { scope: 'root' }, api: {}, dom: { icon() {} }, QueryBar: true },
    q: {}, device: {}, deviceKey: '{}', pollSeq: 0, limit: 500, rows: [row()],
    body: {}, tools: { classList: { toggle() {} } }, strip: { classList: { add() {}, remove() {} } },
    el: { classList: { toggle() {} } }, grid: {}, skel: {}, gridState: {}, waitNote: {}, exportBtn: {},
    h() {}, sigs: { state: null }, renderAge() {}, renderNotices() {},
    renderReadProgress() {}, renderLive() {}, schedule() {},
    apply(data) { this.payload = data; this.pairs.observe(data, data.sessions.rows); },
  });
  const pairs = view.pairs = Object.assign(Object.create(ZonePairs.prototype), {
    view, active: true, samples: new SessionSamples(), lanes: [new PulseLane()], el: {},
  });
  // A 5 s suggestion (a quick read under the old default) keeps this test's display expiry at 10 s.
  const reply = () => ({ ok: true, status: 200, data: {
    meta: { read_at: new Date(1700000000000 + now).toISOString(), suggested_interval_s: 5 },
    sessions: { status: 'ok', truncated: false, rows: [row(1, now)] },
  } });
  view.ctx.api.get = async () => reply();
  await view.poll();
  pairs.lanes[0].ages.push(0.1);
  now = 5000;
  view.ctx.api.get = async () => {
    now = 10000;
    pairs.expire();
    assert.equal(pairs.samples.sample, null);
    assert.match(pairs.el.textContent, /still being read/);
    assert.deepEqual(pairs.lanes[0].ages, []);
    pairs.render(); // An inventory redraw during collection also keeps the counters.
    now = 11000;
    return reply();
  };
  await view.poll();
  assert.equal(pairs.samples.sample.rates.get('1').in.pps, 1000);
  now = 16000;
  view.ctx.api.get = async () => {
    now = 21000;
    pairs.expire();
    return { ok: false, status: 429, retryAfter: 7 };
  };
  await view.poll();
  assert.equal(pairs.samples.last.size, 0);
  assert.match(pairs.el.textContent, /read limit/);
  now = 28000;
  view.ctx.api.get = async () => reply();
  await view.poll();
  assert.equal(pairs.samples.sample.seconds, null);
});

test('ordered cells, diagonal, unknown zones and application evidence', () => {
  const rows = [row(), { ...row(2), _zones: zones('untrust', 'trust') },
    { ...row(3), _zones: zones('trust', 'trust') }, { ...row(4), _zones: null },
    { ...row(5), _zones: { ...zones(), global: true } }, { ...row(6), _zones: { ...zones(), ambiguous: true } }];
  const p = read(new SessionSamples(), 0, rows);
  const shown = new Set(rows.map(r => r.id));
  const m = project(p, shown, true);
  assert.deepEqual([m.groups.size, m.mapped, m.unknown.length], [3, 3, 3]);
  assert.equal(project(p, shown, false).unknown.length, 6);
  shown.delete('1');
  assert.equal(project(p, shown, true).filtered.length, 1);
  assert.equal(application({ application: 'junos:UNKNOWN' }), null);
  assert.equal(application(row()), 'junos:SSL');
});

test('withhold ambiguous primary copies, raw duplicates and missing IDs', () => {
  const rows = [row(), { ...row(), id: 'backup', _backup: true }, row(2), { ...row(2), id: 'other' }, row(3)];
  const c = classify([...rows, row(3), {}], rows);
  assert.deepEqual([c.unique.length, c.backups.length, c.unresolved.length, c.duplicates.length, c.missing.length],
    [1, 1, 2, 2, 1]);
});
test('a cluster copy with missing counters stays a possible primary: both copies unresolved (#146)', () => {
  // Spec 009 section 6.2: without a role, a copy whose counters are missing is not a backup.
  const busy = { ...row(7), id: 'node0:7', location: 'node0' };
  const blank = { ...row(7), id: 'node1:7', location: 'node1', in: null, out: null };
  const rows = [busy, blank];
  const copies = sessionCopies(rows);
  for (const r of rows) r._backup = copies.backups.has(r.id);
  const c = classify(rows, rows);
  assert.deepEqual([c.unique.length, c.backups.length, c.unresolved.length], [0, 0, 2]);
  // A complete zero copy beside it is still the inferred backup.
  const zero = { ...blank, in: { ...row().in, bytes: 0, packets: 0 }, out: { ...row().out, bytes: 0, packets: 0 } };
  const marked = [{ ...busy }, zero];
  const z = sessionCopies(marked);
  for (const r of marked) r._backup = z.backups.has(r.id);
  const d = classify(marked, marked);
  assert.deepEqual([d.unique.length, d.backups.length, d.unresolved.length], [1, 1, 0]);
});
test('visual transfer functions have fixed scales and bounded motion',()=>{
  const low=visual({pps:1000,bps:12000000}), high=visual({pps:15000,bps:12000000});
  assert.equal(low.width, high.width);
  assert.equal(low.transitSeconds,high.transitSeconds);
  assert.ok(low.pulsesPerSecond<high.pulsesPerSecond);
  assert.equal(visual({pps:1e9,bps:1e12}).pulsesPerSecond,12);
  assert.equal(visual({pps:0}).status,'idle');
  assert.equal(visual({pps:null}).status,'unavailable');
  assert.equal(visual({pps:500},false).pulsesPerSecond,0);
});
test('frame rate does not control density, pauses do not create bursts',()=>{
  for (const fps of [20,60,120]){
    const lane=new PulseLane(); const style=visual({pps:1000});
    for(let i=0;i<fps*3.25;i++) lane.step(1/fps,style);
    assert.equal(lane.ages.length,4);
    assert.deepEqual(lane.step(1,style),[]);
    lane.step(.5,style);
    assert.deepEqual(lane.step(.01,visual({pps:0})),[]);
  }
});

test('a missing counter does not stop the other wing and changing cadence preserves pps', () => {
  const s = new SessionSamples();
  read(s, 0, [row()]);
  assert.equal(read(s, 2, [row(1, 30)]).rates.get('1').in.pps, 10);
  const r = row(1, 80);
  r.out.packets = undefined;
  const m = read(s, 7, [r]).rates.get('1');
  assert.equal(m.in.pps, 10);
  assert.equal(m.out.pps, null);
});

test('lane coverage distinguishes idle, pending, incomplete zero and unavailable counters', () => {
  const samples = new SessionSamples();
  const first = read(samples, 0, [row()]);
  const status = (sample, wing, rows = sample.unique) => laneStatus(
    totals(rows, sample.rates)[wing], rows.length,
    rows.filter(r => sample.pending.has(String(r.id))).length);
  assert.equal(status(first, 'in'), 'Awaiting second sample');
  const mixed = read(samples, 4, [row(), row(2)]);
  assert.equal(status(mixed, 'in'), 'Partial rates');
  assert.equal(status(mixed, 'in', [mixed.unique[0]]), 'Idle');
  assert.equal(status(mixed, 'in', [mixed.unique[1]]), 'Awaiting second sample');
  assert.equal(status(mixed, 'in', []), 'No matching sessions');
  const next = row(1, 20, 2000);
  delete next.in.packets;
  delete next.in.bytes;
  const missing = read(samples, 8, [next]);
  assert.equal(status(missing, 'in'), 'Counters unavailable');
  assert.equal(status(missing, 'out'), 'Measured');
  const reused = read(samples, 12, [{ ...row(), start_time: 'different' }]);
  assert.equal(status(reused, 'in'), 'Awaiting second sample');
});

test('zone pair navigation retains an active control and never restores a disabled paging button', () => {
  const control = (focusKey, disabled = false) => ({ focusKey, disabled });
  const back = control('back'), prev = control('prev'), next = control('next', true);
  const row1 = control('row1'), row2 = control('row2');
  const controls = [back, prev, next, row1, row2];
  assert.equal(focusTarget(controls, 'row2'), row2);
  assert.equal(focusTarget(controls, 'row3'), row1);
  assert.equal(focusTarget(controls, 'next'), prev);
  next.disabled = false;
  prev.disabled = true;
  assert.equal(focusTarget(controls, 'prev'), next);
  assert.equal(focusTarget([back, row1], 'next'), row1);
  assert.equal(focusTarget([back], 'row1'), back);
  assert.equal(focusTarget([prev], 'row1'), undefined);
});

test('matrix focus matches exact keys even when a zone name contains punctuation', () => {
  const controls = [{ focusKey: 'from' }, { focusKey: '["dept:1","untrust"]' }];
  assert.equal(focusTarget(controls, '["dept:1","untrust"]'), controls[1]);
  assert.equal(focusTarget(controls, '["dept:1","stale"]'), controls[0]);
});

// #175. Chosen send phases illustrate a possible source of short-window differences.
// They do not reconstruct either physical-device observation. Each flow sends once
// every 20 s, so the integrated rate over 40 s must account for exactly two packets.
test('Zone pairs integrates uneven, paced and synchronized UDP counters across slow reads', () => {
  for (const [count, firstMs, early, firstPps] of [[370, 13120, 270, '20.58'], [400, 13770, 286, '20.77']]) {
    for (const pattern of ['uneven', 'paced', 'synchronized']) {
      const phases = Array.from({ length: count }, (_, i) => {
        if (pattern === 'synchronized') return 16000;
        if (pattern === 'paced') return (i + 0.5) * 20000 / count;
        return i < early ? (i + 0.5) * firstMs / early
          : firstMs + (i - early + 0.5) * (20000 - firstMs) / (count - early);
      });
      const samples = new SessionSamples();
      let last = 0, packets = 0;
      for (const ms of [0, firstMs, 27000, 40000]) {
        const rows = phases.map((phase, i) => {
          const sent = 10 + Math.floor((ms - phase) / 20000) + 1;
          const r = row(i + 1, sent, sent * 100);
          Object.assign(r.in, { proto: 'udp', sport: 40000 + i, dport: 9001 });
          Object.assign(r.out, { proto: 'udp', sport: 9001, dport: 40000 + i, packets: 0, bytes: 0 });
          r.duration = 200 + Math.floor(ms / 1000);
          return r;
        });
        if (ms) {
          samples.begin(last + 5000);
          samples.expire(last + 10000);
        }
        const sample = read(samples, ms / 1000, rows);
        const sum = totals(sample.unique, sample.rates);
        if (!ms) {
          assert.equal(sum.in.pps, null);
          continue;
        }
        assert.equal(sum.in.ppsCount, count);
        assert.equal(sum.out.pps, 0);
        if (ms === firstMs && pattern === 'uneven') assert.equal(sum.in.pps.toFixed(2), firstPps);
        if (ms === firstMs && pattern === 'synchronized') assert.equal(sum.in.pps, 0);
        packets += sum.in.pps * sample.seconds;
        last = ms;
      }
      assert.ok(Math.abs(packets - 2 * count) < 1e-8);
    }
  }
});
