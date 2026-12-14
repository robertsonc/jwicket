// #144. Run the Sessions refresh path and Zone pairs widget with a synthetic
// flow. Count section replacements and active animation callbacks.
import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionsView } from '../../src/jwicket/static/js/views/sessions.js';
import { ZonePairs } from '../../src/jwicket/static/js/widgets/zonepairs.js';
import * as q from '../../src/jwicket/static/js/query.js';
import * as fmt from '../../src/jwicket/static/js/format.js';

const noop = () => {};
function element(tag, attrs, ...children) {
  return {
    tag, attrs, children, classList: { toggle: noop }, setAttribute: noop, prepend: noop,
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

test('one Zone pairs replacement per list preserves focus, scrolling and a single animation', (t) => {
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
      ui: { noteFixture: noop, announce: noop }, dom: { icon: noop }, QueryBar: true,
      store: { scope: 'root', setSessionsLast: noop, policyIndex: () => index,
        lastInventory: { scope: { policies: { status: 'ok' } } } },
    },
    q, fmt, h: element, V: String, P: String, device: {}, deviceKey: '{}',
    polls: 0, known: new Map(), ended: new Map(), prevIds: null, current: [], match: () => true,
    sort: 'dur', colKey: 'fixture', sigs: { state: null }, history: [],
    el: element('main'), grid: element('div'), tools: element('div'), body: {},
    gridState: {}, skel: {}, waitNote: {}, exportBtn: {}, staleChip: {},
    list: { scrollTop: 0, setCount: noop, keepAnchor: noop, sync: noop },
    renderSub: noop, renderStrip: noop, renderNotices: noop, renderLive: noop, renderStats: noop,
    fitColumns: noop, tryOpenWanted: noop, reshowHover: noop, renderPlan: noop, saveRoute: noop,
  });
  const pairs = new ZonePairs(view);
  view.pairs = pairs;
  pairs.switch(true);
  const replace = t.mock.method(pairs.el, 'replaceChildren');
  const poll = () => {
    now += 5000;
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
  cell().focus();
  poll();
  assert.equal(document.activeElement, cell());
  assert.deepEqual(cell().focusOptions, { preventScroll: true });
  assert.equal(cell().scrollOptions.block, 'nearest');
  assert.equal(frames.size, 0);
  cell().attrs.on.click();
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
