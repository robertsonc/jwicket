// #144. Run the Sessions refresh path and Zone pairs widget with a synthetic
// flow. Count section replacements and active animation callbacks.
import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionsView } from '../../src/jwicket/static/js/views/sessions.js';
import { ZonePairs } from '../../src/jwicket/static/js/widgets/zonepairs.js';
import * as q from '../../src/jwicket/static/js/query.js';
import * as fmt from '../../src/jwicket/static/js/format.js';

const noop = () => {};
function element(tag, attrs = {}, ...children) {
  return {
    tag, attrs, children, classList: { toggle: noop }, setAttribute(k, v) { this.attrs[k] = v; }, prepend: noop,
    set textContent(text) { this.children = [text]; },
    get textContent() { return this.children.flat(Infinity).map(n => n?.tag ? n.textContent : n).join(''); },
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = nodes; },
    descendants() {
      return this.children.flat(Infinity).flatMap(n => n?.tag ? [n, ...n.descendants()] : []);
    },
    contains(n) { return !!n && this.descendants().includes(n); },
    querySelectorAll(selector) {
      return this.descendants().filter(n => selector === '.zp-choices' ? n.attrs.class === 'zp-choices'
        : n.tag === 'button' || n.tag === 'select');
    },
    focus(opts) { this.focusOptions = opts; document.activeElement = this; },
    matches: selector => selector === ':focus-visible',
    scrollIntoView(opts) { this.scrollOptions = opts; },
    isConnected: true, getContext: () => ({ clearRect: noop, fillRect: noop }),
  };
}

function fixture(t) {
  const frames = new Map();
  let nextFrame = 0, now = 0;
  t.mock.method(performance, 'now', () => now);
  globalThis.document = { activeElement: null, hidden: false };
  globalThis.window = { matchMedia: () => ({ addEventListener: noop, removeEventListener: noop }) };
  globalThis.getComputedStyle = () => ({ getPropertyValue: noop });
  globalThis.requestAnimationFrame = fn => { frames.set(++nextFrame, fn); return nextFrame; };
  globalThis.cancelAnimationFrame = id => frames.delete(id);
  t.after(() => {
    for (const key of ['document', 'window', 'getComputedStyle', 'requestAnimationFrame', 'cancelAnimationFrame']) {
      delete globalThis[key];
    }
  });

  const index = new Map([['web', { from: ['trust'], to: ['untrust'] }]]);
  const view = Object.assign(Object.create(SessionsView.prototype), {
    ctx: {
      ui: { noteFixture: noop, announce: noop }, dom: { icon: noop, put: noop, stateCard: noop }, QueryBar: true,
      store: { scope: 'root', setSessionsLast: noop, policyIndex: () => index,
        lastInventory: { scope: { policies: { status: 'ok' } } } },
    },
    q, fmt, h: element, V: String, P: String, device: {}, deviceKey: '{}',
    polls: 0, known: new Map(), ended: new Map(), prevIds: null, current: [], match: () => true,
    sort: 'dur', colKey: 'fixture', sigs: { state: null }, history: [],
    el: element('main'), grid: element('div'), tools: element('div'), body: {},
    gridState: element('div'), skel: {}, waitNote: {}, exportBtn: {}, staleChip: {},
    list: { scrollTop: 0, setCount: noop, keepAnchor: noop, sync: noop },
    renderSub: noop, renderStrip: noop, renderNotices: noop, renderLive: noop, renderStats: noop,
    fitColumns: noop, tryOpenWanted: noop, reshowHover: noop, renderPlan: noop, saveRoute: noop,
  });
  const pairs = new ZonePairs(view);
  view.pairs = pairs;
  pairs.switch(true);
  return { frames, view, pairs, advance(ms) { return now += ms; } };
}

test('one Zone pairs replacement per list preserves focus, scrolling and a single animation', (t) => {
  const { frames, view, pairs, advance } = fixture(t);
  let now;
  const replace = t.mock.method(pairs.el, 'replaceChildren');
  const poll = () => {
    now = advance(5000);
    const wing = { src: '192.0.2.1', dst: '198.51.100.1', packets: now, bytes: now * 100 };
    const row = { id: '1', session_id: '1', policy: 'web', start_time: 'fixed',
      in: wing, out: { ...wing, src: wing.dst, dst: wing.src } };
    const before = replace.mock.callCount();
    view.apply({ meta: { read_at: new Date(now).toISOString() },
      sessions: { status: 'ok', rows: [row], truncated: false } });
    assert.equal(replace.mock.callCount() - before, 1);
  };
  poll();
  const cell = () => pairs.el.descendants().find(n => n.attrs.class === 'zp-cell');
  assert.equal(cell().attrs['aria-label'], 'trust to untrust, 1 session, 1 host');
  assert.equal(cell().descendants().find(n => n.tag === 'span').textContent, '1 host');
  cell().focus();
  poll();
  assert.equal(document.activeElement, cell());
  assert.deepEqual(cell().focusOptions, { preventScroll: true });
  assert.equal(cell().scrollOptions.block, 'nearest');
  assert.equal(frames.size, 0);
  cell().attrs.on.click();
  assert.ok(pairs.el.descendants().some(n => n.tag === 'b' && n.textContent === '1 session'));
  const choices = () => pairs.el.querySelectorAll('.zp-choices');
  choices()[0].scrollTop = 43;
  choices()[1].scrollTop = 17;
  pairs.focusControl('row1');
  for (let i = 0; i < 3; i++) {
    poll();
    assert.equal(document.activeElement.focusKey, 'row1');
    assert.ok(pairs.el.contains(document.activeElement));
    assert.deepEqual(choices().map(n => n.scrollTop), [43, 17]);
    assert.equal(frames.size, 1);
    const [[id, paint]] = frames;
    frames.delete(id);
    paint(now);
    assert.equal(frames.size, 1);
  }

  const before = replace.mock.callCount();
  view.applyQuery('policy:web');
  assert.equal(replace.mock.callCount(), before + 1);
  view.onInventory();
  assert.equal(replace.mock.callCount(), before + 2);
  view.failure = { status: 'failed' };
  view.renderAll();
  assert.equal(frames.size, 0);
  assert.match(pairs.el.textContent, /Read failed/);
  view.failure = null;
  view.togglePause();
  assert.match(pairs.el.textContent, /paused/);
  pairs.destroy();
  assert.equal(frames.size, 0);
});

// Synthetic analogue of the SRX4100 C selection. Use the same host and
// unclassified application on every row, so there are several pages.
function detailFixture(t) {
  const f = fixture(t);
  const { view, pairs, advance } = f;
  const store = view.ctx.store;
  store.lastInventory.device = { hostname: 'fixture' };
  store.lastInventory.scope.zones = { status: 'ok', rows: [{ name: 'trust' }, { name: 'untrust' }] };
  function deliver({ delay = 5000, status = 'ok', count = 370, user = 'admin', truncated = false } = {}) {
    const now = advance(delay);
    const rows = Array.from({ length: status === 'ok' ? count : 0 }, (_, i) => ({
      id: String(i + 1), session_id: String(i + 1), policy: 'web', start_time: 'fixed',
      in: { src: '192.0.2.1', dst: '198.51.100.1', sport: 10000 + i, dport: 9001, proto: 'udp',
        bytes: now, packets: Math.floor(now / 100) },
      out: { src: '198.51.100.1', dst: '192.0.2.1', bytes: 0, packets: 0 },
    }));
    // A 5 s suggestion (a quick read under the old default) keeps these tests' display expiry at 10 s.
    view.apply({ meta: { read_at: new Date(now).toISOString(), read_as: { user, backend: 'fixture' }, suggested_interval_s: 5 },
      sessions: { status, rows, truncated } });
  }
  const cell = () => pairs.el.descendants().find(n => n.attrs.class === 'zp-cell');
  const click = key => pairs.el.descendants().find(n => n.focusKey === key).attrs.on.click();
  function drill() {
    cell().attrs.on.click();
    click('src"192.0.2.1"');
    click('appnull');
    click('next');
  }
  deliver();
  drill();
  return { ...f, store, deliver, cell, click, drill,
    selection: () => [pairs.from, pairs.to, pairs.src, pairs.app, pairs.page] };
}

test('same-context gaps suspend the pair and restore a valid selection without old rates', t => {
  const { view, pairs, store, deliver, click, selection, frames } = detailFixture(t);
  const selected = ['trust', 'untrust', '192.0.2.1', null, 1];
  assert.deepEqual(selection(), selected);
  store.inventoryError = { scope: 'root', status: 'busy' };
  pairs.render();
  assert.equal(pairs.el.descendants().some(n => n.tag === 'h2' || n.tag === 'canvas'), false);
  assert.equal(frames.size, 0);
  assert.deepEqual(selection(), selected);
  const inventory = store.lastInventory;
  store.lastInventory = null;
  pairs.render();
  assert.deepEqual(selection(), selected);
  store.lastInventory = inventory;
  store.inventoryError = null;
  pairs.render();
  assert.ok(pairs.el.descendants().some(n => n.focusKey === 'row26'));
  assert.deepEqual(selection(), selected);
  deliver({ status: 'refused' });
  assert.equal(pairs.el.hidden, true);
  assert.equal(pairs.el.children.length, 0);
  assert.equal(pairs.samples.last.size, 0);
  deliver();
  assert.deepEqual(selection(), selected);
  assert.equal(pairs.samples.sample.pending.size, 370);
  deliver({ count: 10 });
  assert.deepEqual(selection(), [...selected.slice(0, 4), 0]);
  click('back');
  deliver();
  assert.equal(pairs.from, '');
  view.pairs.destroy();
});

test('denial or a different reader, device, filter, scope or recovered mapping clears navigation', t => {
  const { pairs, view, store, deliver, drill, selection } = detailFixture(t);
  const cleared = () => assert.deepEqual(selection(), ['', '', undefined, undefined, 0]);
  deliver({ status: 'denied' });
  cleared();
  deliver();
  drill();
  deliver({ user: 'auditor' });
  cleared();
  drill();
  store.lastInventory.device = { hostname: 'other' };
  pairs.render();
  cleared();
  assert.equal(pairs.samples.sample, null);
  deliver();
  drill();
  view.deviceKey = 'different';
  deliver();
  cleared();
  drill();
  store.inventoryError = { scope: 'root', status: 403 };
  pairs.render();
  cleared();
  store.inventoryError = null;
  deliver();
  drill();
  store.lastInventory.scope.zones.rows.pop();
  deliver({ count: 0 });
  cleared();
  deliver();
  drill();
  store.scope = 'another';
  pairs.render();
  cleared();
  pairs.destroy();
});

function startSlowList({ view, pairs, advance }) {
  view.inflight = Object.assign(new AbortController(), { key: view.deviceKey });
  pairs.begin(advance(5000));
  advance(5000);
  pairs.expire();
}

test('slow polls show a dated snapshot, retain navigation and resume live rates exactly once', t => {
  const fixture = detailFixture(t);
  const { view, pairs, deliver, frames, click, cell, selection } = fixture;
  const replace = t.mock.method(pairs.el, 'replaceChildren');
  const selected = selection();
  const nodes = () => pairs.el.descendants();
  for (const latency of [8100, 9230, 23000]) {
    const oldStamp = fmt.stamp(pairs.samples.stamp);
    pairs.motion.matches = latency === 9230; // reduced motion
    startSlowList(fixture);
    assert.equal(pairs.samples.sample, null);
    assert.equal(pairs.samples.last.size, 370);
    assert.equal(frames.size, 0);
    assert.match(pairs.el.textContent, /Stale snapshot/);
    assert.ok(pairs.el.textContent.includes(oldStamp));
    assert.doesNotMatch(pairs.el.textContent, /Measured|pps|Mbps/);
    assert.equal(nodes().some(n => n.tag === 'canvas' || n.attrs.class === 'zp-rate'), false);
    const rows = nodes().filter(n => n.attrs.class === 'zp-row');
    assert.equal(rows.length, 25);
    assert.ok(rows.every(n => n.tag === 'div'));
    assert.deepEqual(selection(), selected);
    const writes = replace.mock.callCount();
    pairs.expire();
    assert.equal(replace.mock.callCount(), writes);
    view.inflight = null;
    deliver({ delay: latency - 5000 });
    assert.equal(replace.mock.callCount(), writes + 1);
    assert.deepEqual(selection(), selected);
    assert.equal(pairs.samples.sample.seconds, (latency + 5000) / 1000);
    assert.doesNotMatch(pairs.el.textContent, /Stale snapshot/);
    assert.match(pairs.el.textContent, /Measured/);
    assert.equal(frames.size, 1);
  }
  click('back');
  startSlowList(fixture);
  assert.equal(cell().attrs['aria-label'], 'trust to untrust, 370 sessions, 1 host');
  cell().attrs.on.click();
  assert.match(pairs.el.textContent, /Stale snapshot/);
  assert.equal(frames.size, 0);
  pairs.destroy();
});

test('expiry and interruptions release the static display and prevent bridging counters', t => {
  const fixture = detailFixture(t);
  const { view, advance, pairs, deliver, frames } = fixture;
  const cleared = () => {
    assert.doesNotMatch(pairs.el.textContent, /Stale snapshot|192\.0\.2\.1/);
    assert.equal(pairs.samples.last.size, 0);
    assert.equal(frames.size, 0);
  };
  startSlowList(fixture);
  advance(25000);
  pairs.expire();
  cleared();
  for (const flag of ['paused', 'idle', 'failure', 'limited', 'hidden']) {
    view.inflight = null;
    deliver();
    assert.equal(pairs.samples.sample.seconds, null);
    startSlowList(fixture);
    assert.match(pairs.el.textContent, /Stale snapshot/);
    const target = flag === 'hidden' ? document : view;
    target[flag] = true;
    pairs.interrupt();
    cleared();
    target[flag] = false;
  }
  view.inflight = null;
  deliver();
  startSlowList(fixture);
  deliver({ truncated: true });
  cleared();
  pairs.destroy();
});

test('matrix labels describe multiple sessions and hosts in the same cell', t => {
  const { pairs, view, click, cell } = detailFixture(t);
  click('back');
  view.current[0].in.src = '192.0.2.2';
  pairs.render();
  assert.equal(cell().attrs['aria-label'], 'trust to untrust, 370 sessions, 2 hosts');
  assert.equal(cell().descendants().find(n => n.tag === 'span').textContent, '2 hosts');
  pairs.destroy();
});

test('exclusion buttons and headings count one and many with the right noun (#173)', t => {
  const { pairs, view, click, cell } = detailFixture(t);
  click('back');
  const { sample } = pairs.samples;
  const button = key => pairs.el.descendants().find(n => n.focusKey === key)?.textContent;
  const heading = () => pairs.el.descendants().filter(n => n.tag === 'b').at(-1).textContent;
  const keep = view.current;
  const cases = { filtered: ['1 filtered', '2 filtered'], backups: ['1 backup', '2 backups'],
    duplicates: ['1 duplicate', '2 duplicates'], unresolved: ['1 unresolved', '2 unresolved'], missing: ['1 missing', '2 missing'] };
  for (const [key, labels] of Object.entries(cases)) {
    for (const [i, label] of labels.entries()) {
      const some = keep.slice(0, i + 1);
      // `filtered` is what the table's own predicate left out; the others come from the sample.
      if (key === 'filtered') view.indexById = new Map(keep.slice(i + 1).map((r, n) => [r.id, n]));
      else sample[key] = some;
      pairs.render();
      assert.equal(button(key), label);
      click(key);
      assert.equal(heading(), label);
      click('return');
      if (key === 'filtered') view.indexById = new Map(keep.map((r, n) => [r.id, n]));
      else sample[key] = [];
    }
  }
  // The drill-down heading, against the matrix cell it opens from.
  for (const [n, sessions] of [[1, '1 session'], [2, '2 sessions']]) {
    sample.unique = keep.slice(0, n);
    pairs.render();
    assert.equal(cell().attrs['aria-label'], `trust to untrust, ${sessions}, 1 host`);
    click(cell().focusKey);
    assert.equal(heading(), sessions);
    click('back');
  }
  pairs.destroy();
});

test('the Sessions byte and packet cells say one byte and one packet (#173)', t => {
  const { view } = fixture(t);
  const title = (id, wing) => view.cellContent({ id }, { in: wing, out: wing }).attrs.title;
  assert.equal(title('bytes', { bytes: 1 }), '1 byte from the client, 1 from the server');
  assert.equal(title('bytes', { bytes: 2 }), '2 bytes from the client, 2 from the server');
  assert.equal(title('pkts', { packets: 1 }), '1 packet from the client, 1 from the server');
  assert.equal(title('pkts', { packets: 0 }), '0 packets from the client, 0 from the server');
  assert.equal(title('pkts', {}), '— packets from the client, — from the server');
});

test('rows without a session identifier are counted as missing, never keyed, totalled or opened (#141)', t => {
  const { pairs, view, advance } = fixture(t);
  view.showBackups = false;
  view.notices = element('div');
  view.renderNotices = SessionsView.prototype.renderNotices;
  view.ctx.dom.vis = text => text;
  const cards = [];
  view.ctx.dom.stateCard = card => { cards.push(card.title); return element('div'); };
  const noted = () => JSON.parse(view.sigs.notices).filter(text => /without a session identifier/.test(text));
  const poll = ids => {
    const now = advance(5000);
    // The parser's rows: a location and no id where the device sent no session-identifier.
    const rows = ids.map(([location, sid]) => ({ id: sid === null ? null : `${location}:${sid}`, session_id: sid, location,
      policy: 'web', start_time: 'fixed', duration: 33,
      in: { src: '192.0.2.1', dst: '198.51.100.1', packets: now, bytes: now },
      out: { src: '198.51.100.1', dst: '192.0.2.1', packets: now, bytes: now } }));
    view.apply({ meta: { read_at: new Date(now).toISOString() }, sessions: { status: 'ok', rows, truncated: false } });
    return pairs.samples.sample;
  };
  const list = [['node0', null], ['node0', null], ['on FPC0 PIC1:', null], ['node0', '0']];
  poll(list);
  const sample = poll(list);
  // Session 0 is measured; the three others have no baseline, no rate and no table row.
  assert.deepEqual([sample.unique.length, sample.missing.length, sample.duplicates.length], [1, 3, 0]);
  assert.deepEqual([...sample.rates.keys()], ['node0:0']);
  assert.equal(sample.rates.get('node0:0').in.pps, 1000);
  assert.deepEqual([...pairs.samples.last.keys()], ['node0:0']);
  assert.deepEqual([...view.known.keys()], ['node0:0']);
  assert.deepEqual(view.rows.map(r => r.id), ['node0:0']);
  assert.match(pairs.el.textContent, /1 of 1 mapped by policy/);
  assert.deepEqual(noted(), ['The device sent 3 rows without a session identifier. They are not in this table, '
    + 'because J-Wicket cannot tell which session they are from one read to the next.']);
  // The exclusion list names them with their addresses and offers nothing to open.
  pairs.el.descendants().find(n => n.focusKey === 'missing').attrs.on.click();
  const entries = pairs.el.descendants().filter(n => n.attrs.class === 'zp-row');
  assert.deepEqual(entries.map(n => n.tag), ['div', 'div', 'div']);
  assert.match(entries[0].textContent, /192\.0\.2\.1.*#—/);
  // A list of such rows only is not an empty session table.
  poll([['node0', null]]); // session 0 stays one poll, struck through
  const alone = poll([['node0', null]]);
  assert.deepEqual([alone.unique.length, alone.missing.length], [0, 1]);
  assert.equal(cards.at(-1), 'No session with an identifier');
  assert.match(noted()[0], /1 row without a session identifier\. It is not/);
  pairs.destroy();
});

test('the cut-list notice counts each row without an identifier as a session of its own (#141)', () => {
  const view = Object.assign(Object.create(SessionsView.prototype), {
    ctx: { dom: { icon: noop, put: noop, vis: text => text } }, h: () => null, fmt, sigs: {}, notices: {}, limit: 3,
    payload: { sessions: { status: 'ok', truncated: true, returned: 8, nodes: [{}, {}], rows: [
      { id: null, session_id: null, location: 'node0' }, { id: null, session_id: null, location: 'node0' },
      { id: 'node0:0', session_id: '0', location: 'node0' }, { id: 'node1:0', session_id: '0', location: 'node1' }] } },
  });
  globalThis.document = { activeElement: null };
  try {
    view.renderNotices();
  } finally {
    delete globalThis.document;
  }
  assert.match(view.sigs.notices, /both copies of the first 3 sessions/);
});
