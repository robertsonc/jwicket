// #171. Drive the real Sessions poll loop and the Zone pairs widget through whole paced cycles on a
// synthetic clock. Measure readable time, valid rates and age of the last list separately.
import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionsView } from '../../src/jwicket/static/js/views/sessions.js';
import { SessionSamples } from '../../src/jwicket/static/js/zonepairs.js';
import { ZonePairs } from '../../src/jwicket/static/js/widgets/zonepairs.js';
import * as q from '../../src/jwicket/static/js/query.js';
import * as fmt from '../../src/jwicket/static/js/format.js';

const noop = () => {};
const PPS = 100000; // enough for a pulse in every synthetic frame
const STEP = 500;
const TIMEOUT = 30000; // api.js
const tick = () => new Promise(setImmediate);

function element(tag, attrs = {}, ...children) {
  let arcs = 0;
  return {
    tag, attrs, children, classList: { toggle: noop, add: noop, remove: noop }, clientWidth: 300, isConnected: true,
    setAttribute(k, v) { this.attrs[k] = v; }, prepend: noop,
    set textContent(text) { this.children = [text]; },
    get textContent() { return this.children.flat(Infinity).map(n => n?.tag ? n.textContent : n).join(''); },
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = nodes; },
    descendants() { return this.children.flat(Infinity).flatMap(n => n?.tag ? [n, ...n.descendants()] : []); },
    contains(n) { return !!n && this.descendants().includes(n); },
    querySelectorAll(selector) {
      return this.descendants().filter(n => selector === '.zp-choices' ? n.attrs.class === 'zp-choices'
        : n.tag === 'button' || n.tag === 'select');
    },
    focus() { document.activeElement = this; }, matches: () => false, scrollIntoView: noop,
    get arcs() { return arcs; },
    getContext: () => ({ clearRect: noop, fillRect: noop, beginPath: noop, fill: noop, arc() { arcs++; } }),
  };
}

/** `reads` is the length of each list read in seconds, the last one repeating. `reply` alters one reply. */
function simulate(t, reads, { reduced = false, active = true, reply = (_n, res) => res } = {}) {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval', 'Date'], now: 1700000000000 });
  const zero = Date.now();
  t.mock.method(performance, 'now', () => Date.now() - zero);
  const frames = new Map();
  let nextFrame = 0;
  Object.assign(globalThis, {
    document: { activeElement: null, hidden: false, removeEventListener: noop },
    window: { matchMedia: () => ({ matches: reduced, addEventListener: noop, removeEventListener: noop }), removeEventListener: noop },
    getComputedStyle: () => ({ getPropertyValue: noop }),
    requestAnimationFrame: fn => { frames.set(++nextFrame, fn); return nextFrame; },
    cancelAnimationFrame: id => frames.delete(id),
  });
  const requests = [];
  const lists = []; // when each accepted list arrived, and the wait it set
  const get = (_path, params, { signal }) => {
    const n = requests.length;
    const latency = reads[Math.min(n, reads.length - 1)] * 1000;
    requests.push({ at: performance.now(), params });
    return new Promise(resolve => {
      signal.addEventListener('abort', () => resolve({ aborted: true }));
      setTimeout(() => {
        if (signal.aborted) return;
        if (latency >= TIMEOUT) { resolve({ ok: false, status: 0, data: { error: 'No answer.' } }); return; }
        const now = performance.now();
        const wing = { src: '192.0.2.1', dst: '198.51.100.1', sport: 40000, dport: 443, proto: 'tcp',
          packets: now * PPS / 1000, bytes: now * PPS };
        resolve(reply(n, { ok: true, status: 200, data: {
          meta: { read_at: new Date().toISOString(), read_as: { user: 'admin', backend: 'fixture' },
            read_s: latency / 1000, suggested_interval_s: Math.max(15, Math.ceil(3 * latency / 1000)) },
          sessions: { status: 'ok', truncated: false, rows: [{ id: '1', session_id: '1', policy: 'web',
            start_time: 'fixed', in: wing, out: { ...wing, src: wing.dst, dst: wing.src } }] },
        } }));
      }, Math.min(latency, TIMEOUT));
    });
  };
  const index = new Map([['web', { from: ['trust'], to: ['untrust'] }]]);
  const view = Object.assign(Object.create(SessionsView.prototype), {
    ctx: {
      ui: { noteFixture: noop, announce: noop, setLive: noop }, api: { get }, QueryBar: true,
      dom: { icon: noop, put: noop, stateCard: noop, vis: String },
      store: { scope: 'root', setSessionsLast: noop, policyIndex: () => index,
        lastInventory: { device: { hostname: 'fixture' }, scope: { policies: { status: 'ok' },
          zones: { status: 'ok', rows: [{ name: 'trust' }, { name: 'untrust' }] } } } },
    },
    q, fmt, h: element, V: String, P: String, device: {}, deviceKey: '{}', limit: 500, pollSeq: 0, every: null,
    polls: 0, known: new Map(), ended: new Map(), order: new Map(), prevIds: null, current: [], rows: [],
    indexById: new Map(), match: () => true, matchBrowser: () => true, rejected: new Map(), text: '',
    sort: 'dur', colKey: 'fixture', sigs: { state: null }, history: [], offs: [], listeners: [],
    el: element('main'), grid: element('div'), tools: element('div'), strip: element('div'), body: {},
    readTime: element('span'), readAgo: element('span'),
    gridState: element('div'), skel: { firstChild: true }, waitNote: {}, exportBtn: {}, staleChip: {},
    list: { scrollTop: 0, setCount: noop, keepAnchor: noop, sync: noop, measure: noop, destroy: noop },
  });
  view.renderStrip = () => view.renderAge();
  for (const name of ['renderSub', 'renderNotices', 'renderLive', 'renderStats', 'renderActiveOf',
    'renderReadProgress', 'renderNext', 'renderFacets', 'renderInterval', 'fitColumns', 'tryOpenWanted', 'reshowHover',
    'renderPlan', 'saveRoute', 'closeMenu']) view[name] = noop;
  const pairs = view.pairs = new ZonePairs(view);
  const apply = view.apply;
  view.apply = function (data, options) {
    apply.call(this, data, options);
    if (data.sessions.status === 'ok') lists.push({ at: performance.now(), wait: this.intervalS() * 1000, read: data.meta.read_at });
  };
  pairs.switch(active);
  view.ageTimer = setInterval(() => view.renderAge(), 1000);
  t.after(() => {
    clearTimeout(view.timer);
    clearInterval(view.ageTimer);
    for (const key of ['document', 'window', 'getComputedStyle', 'requestAnimationFrame', 'cancelAnimationFrame']) delete globalThis[key];
  });

  const nodes = () => pairs.el.descendants();
  const has = cls => nodes().some(n => n.attrs.class === cls);
  /** What the operator can read now. Five frames at 10 Hz show whether anything still moves. */
  function look() {
    const canvas = nodes().find(n => n.tag === 'canvas');
    const before = canvas?.arcs ?? 0;
    for (let i = 0; i < 5; i++) {
      const due = [...frames.values()];
      frames.clear();
      for (const paint of due) paint(performance.now() + i * 100);
    }
    const text = pairs.el.textContent;
    const measured = nodes().filter(n => n.attrs.class === 'zp-rate').some(n => /Measured/.test(n.textContent));
    return { at: performance.now(), age: lists.length ? performance.now() - lists.at(-1).at : null, text, measured,
      readable: !pairs.el.hidden && (has('zp-cell') || has('zp-row')), snapshot: /Stale snapshot/.test(text),
      moving: (canvas?.arcs ?? 0) > before, ago: view.readAgo.textContent };
  }
  async function run(seconds) {
    const seen = [];
    for (let ms = 0; ms < seconds * 1000; ms += STEP) {
      t.mock.timers.tick(STEP);
      await tick();
      const s = look();
      seen.push(s);
      if (s.readable) assertHonest(s);
    }
    return seen;
  }
  // Holds at every observation: nothing old may look current.
  function assertHonest(s) {
    const last = lists.at(-1);
    // The strip above the widget gives the age of the list being shown, to the last whole second.
    assert.ok([0, STEP].some(late => s.ago.startsWith(fmt.ago(last.at + zero, Date.now() - late))), s.ago);
    // The widget dates its list itself, live or not.
    assert.ok(s.text.includes('Device read '));
    assert.ok(s.text.includes(`${fmt.time(last.read)} UTC`));
    if (s.measured || s.moving) {
      assert.ok(s.age < 2 * last.wait, `rates ${s.age} ms after a list with a ${last.wait} ms wait`);
      assert.ok(s.age < last.wait + TIMEOUT, `rates ${s.age} ms old outlived the request they waited for`);
      assert.equal(s.snapshot, false);
    }
    if (s.snapshot) {
      assert.ok(s.text.includes(`Device read ${fmt.stamp(last.read)}`));
      assert.doesNotMatch(s.text, /Measured|Idle|pps|Mbps/);
      assert.equal(has('zp-rate'), false);
      assert.equal(nodes().some(n => n.tag === 'canvas'), false);
      assert.ok(view.inflight, 'a snapshot is shown only during a read');
      assert.equal(frames.size, 0);
    }
  }
  /** The first list, with its only pair open. */
  async function first() {
    view.poll(true);
    await run(reads[0]);
    if (active) nodes().find(n => n.attrs.class === 'zp-cell').attrs.on.click();
  }
  return { view, pairs, frames, requests, lists, run, first, look };
}

const seconds = (seen, key) => seen.filter(s => s[key]).length * STEP / 1000;

// Reads in seconds; then what the 200 s after the first list showed. `rates` begin with the second list.
for (const [name, reads, expected] of [
  ['steady 8.5 s reads', [8.5], { snapshot: 0, ratesFrom: 34.5 }],
  ['steady 9 s reads', [9], { snapshot: 0, ratesFrom: 36 }],
  ['steady 23 s reads', [23], { snapshot: 0, ratesFrom: 92 }],
  // Only a read longer than the wait before it outlives the rates: 23 s after a 15 s wait, from 30 s to 38 s.
  ['a 23 s read after a quick one', [1, 23], { snapshot: 8, ratesFrom: 38 }],
  ['a 9 s read after a quick one', [1, 9], { snapshot: 0, ratesFrom: 24 }],
]) {
  for (const reduced of [false, true]) {
    test(`${name}: the pair is never blank${reduced ? ' (reduced motion)' : ''}`, async t => {
      const sim = simulate(t, reads, { reduced });
      await sim.first();
      const writes = t.mock.method(sim.pairs.el, 'replaceChildren');
      const span = 200;
      const seen = await sim.run(span);
      assert.equal(seconds(seen, 'readable'), span);
      assert.equal(seconds(seen, 'snapshot'), expected.snapshot);
      const start = seen.findIndex(s => s.measured);
      assert.equal((start + 1) * STEP / 1000, expected.ratesFrom);
      // From the second list on, the only time without rates is a snapshot.
      assert.ok(seen.slice(start).every(s => s.measured !== s.snapshot));
      assert.equal(seen.some(s => s.moving), !reduced);
      // One replacement for each list, and one to change to the snapshot.
      const arrived = sim.lists.length - 1;
      assert.equal(writes.mock.callCount(), arrived + (expected.snapshot ? 1 : 0));
      assert.ok(sim.pairs.samples.sample.rates.get('1').in.pps === PPS);
    });
  }
}

test('Zone pairs sends the same requests at the same times as Table', async t => {
  const times = [];
  for (const active of [true, false]) {
    await t.test(active ? 'Zone pairs' : 'Table', async s => {
      const sim = simulate(s, [1, 23, 8.5], { active });
      await sim.first();
      await sim.run(200);
      times.push(sim.requests);
    });
  }
  assert.ok(times[0].length > 4);
  assert.deepEqual(times[0], times[1]);
});

test('a read that times out ends the snapshot or the rates, and recovery starts a new baseline', async t => {
  await t.test('after a quick read the snapshot lasts until the timeout', async s => {
    const sim = simulate(s, [1, 60, 1]);
    await sim.first();
    const seen = await sim.run(50);
    assert.equal(seconds(seen, 'readable'), 44.5); // 15 s wait and 30 s request; blank at 45 s
    assert.equal(seconds(seen, 'snapshot'), 15);
    assert.match(seen.at(-1).text, /Read failed/);
    assert.equal(sim.pairs.samples.last.size, 0);
    const later = await sim.run(40);
    const back = later.findIndex(x => x.readable);
    assert.match(later[back].text, /Awaiting second sample/); // no rate over the gap
    assert.ok(later.findIndex(x => x.measured) > back);
  });
  await t.test('after a 23 s read the rates end with the request, before their own deadline', async s => {
    const sim = simulate(s, [23, 23, 60]);
    await sim.first();
    await sim.run(92);
    const seen = await sim.run(110);
    assert.equal(seconds(seen, 'measured'), 98.5); // 69 s wait and 30 s request, not twice 69 s
    assert.equal(seconds(seen, 'snapshot'), 0);
    assert.equal(seen.at(-1).readable, false);
    assert.equal(sim.frames.size, 0);
  });
});

test('interruptions clear the snapshot at once and no rate crosses them', async t => {
  const wall = {
    pause: { act: v => v.togglePause(), says: /paused/, undo: v => v.togglePause() },
    idle: { act: v => v.setIdle(true), says: /paused/, undo: v => v.setIdle(false) },
    // The visibilitychange listener only calls interrupt.
    'hidden tab': { act: v => { document.hidden = true; v.pairs.interrupt(); }, says: /Waiting for a fresh/,
      undo: v => { document.hidden = false; v.pairs.interrupt(); } },
    refresh: { act: v => { v.poll(true); }, says: /Waiting for a fresh/, undo: noop },
    'device filter': { act: v => v.applyQuery('dport:443'), says: /Waiting for a fresh/, undo: noop },
  };
  for (const [name, { act, says, undo }] of Object.entries(wall)) {
    await t.test(name, async s => {
      const sim = simulate(s, [1, 23, 23, 1]);
      await sim.first();
      await sim.run(32);
      assert.equal(sim.look().snapshot, true);
      act(sim.view);
      const now = sim.look();
      assert.deepEqual([now.readable, now.snapshot, now.moving], [false, false, false]);
      assert.match(now.text, says);
      assert.equal(sim.pairs.samples.last.size, 0);
      assert.equal(sim.frames.size, 0);
      undo(sim.view);
      const seen = await sim.run(200);
      const back = seen.findIndex(x => x.readable);
      assert.ok(back >= 0);
      assert.equal(seen.slice(0, back).some(x => x.measured || x.snapshot), false);
      // The filter also clears the open pair, so look at the sample itself.
      assert.ok(name === 'device filter' || /Awaiting second sample/.test(seen[back].text));
      assert.equal(sim.pairs.samples.sample.rates.get('1').in.pps, PPS);
    });
  }
});

test('sign-out, session expiry and a scope change during a snapshot remove every row and stop reading', async t => {
  const ends = {
    'sign-out': sim => sim.view.destroy(),
    'scope change': sim => { sim.view.ctx.store.scope = 'tenant'; sim.view.onScope(); },
  };
  for (const [name, end] of Object.entries(ends)) {
    await t.test(name, async s => {
      const sim = simulate(s, [1, 23]);
      await sim.first();
      await sim.run(32);
      assert.equal(sim.look().snapshot, true);
      end(sim);
      assert.equal(sim.pairs.samples.last.size, 0);
      const sent = sim.requests.length;
      const seen = [sim.look(), ...await sim.run(60)];
      assert.ok(seen.every(x => x.text === '' && !x.readable && !x.moving));
      assert.equal(sim.pairs.from, '');
      assert.equal(sim.requests.length, sent);
    });
  }
  await t.test('session expiry', async s => {
    // On a 401 the API client has the shell unmount the view before the read resolves.
    const sim = simulate(s, [1, 23], { reply: (n, res) => {
      if (!n) return res;
      sim.view.destroy();
      return { ok: false, status: 401, data: {} };
    } });
    await sim.first();
    assert.equal((await sim.run(37)).at(-1).snapshot, true);
    const seen = await sim.run(60);
    assert.ok(seen.slice(2).every(x => x.text === '' && !x.readable));
    assert.equal(sim.pairs.samples.last.size, 0);
    assert.equal(sim.requests.length, 2);
  });
});

test('a reply that is unsafe or for another reader never revives the snapshot or bridges its rates', async t => {
  const table = sessions => res => ({ ...res, data: { ...res.data, sessions } });
  const replies = {
    denied: table({ status: 'denied' }),
    unsupported: table({ status: 'unsupported' }),
    refused: table({ status: 'refused', reason: 'over-limit' }),
    failed: table({ status: 'failed' }),
    unreadable: table({ status: 'ok' }),
    truncated: res => table({ ...res.data.sessions, truncated: true })(res),
    busy: () => ({ ok: false, status: 429, reason: 'busy', retryAfter: 2, data: {} }),
    pressure: () => ({ ok: false, status: 429, reason: 'pressure', retryAfter: 30, data: {} }),
    'server fault': () => ({ ok: false, status: 500, data: {} }),
    'another reader': res => ({ ...res, data: { ...res.data, meta: { ...res.data.meta, read_as: { user: 'auditor' } } } }),
  };
  for (const [name, change] of Object.entries(replies)) {
    await t.test(name, async s => {
      const sim = simulate(s, [1, 23], { reply: (n, res) => n === 1 ? change(res) : res });
      await sim.first();
      const seen = await sim.run(39);
      assert.equal(seconds(seen, 'snapshot'), 8);
      const now = seen.at(-1);
      assert.deepEqual([now.snapshot, now.measured, now.moving], [false, false, false]);
      assert.equal(now.readable, name === 'another reader');
      assert.equal(sim.pairs.samples.sample?.seconds ?? null, null);
      assert.equal(sim.frames.size, 0);
    });
  }
});

test('with a paced wait over 30 s the collection limit ends the rates before the display deadline', () => {
  // A 23 s read: 69 s wait, 138 s display deadline, next request at 69 s. If the browser held that request
  // before sending it, its own timeout comes later than the limit counted from the start.
  const samples = new SessionSamples();
  const list = at => samples.observe({ scope: 'root', at, readAt: new Date(1700000000000 + at).toISOString(), ttl: 138000,
    table: { status: 'ok', truncated: false, rows: [] }, marked: [{ id: '1', session_id: '1', start_time: 'fixed',
      in: { packets: at, bytes: at }, out: { packets: 0, bytes: 0 } }] });
  list(0);
  samples.begin(69000);
  assert.equal(samples.expire(98999), false);
  assert.ok(samples.sample);
  assert.equal(samples.expire(99000), true);
  assert.equal(samples.sample, null);
  assert.equal(samples.last.size, 0);
  assert.equal(list(100000).seconds, null);
});
