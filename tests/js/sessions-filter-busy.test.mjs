import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionsView } from '../../src/jwicket/static/js/views/sessions.js';

const noop = () => {};

function makeView(t, get) {
  globalThis.document = { hidden: false };
  t.after(() => { delete globalThis.document; });
  const waits = [];
  const view = Object.assign(Object.create(SessionsView.prototype), {
    ctx: {
      store: { scope: 'root' },
      api: { get },
      ui: { announce: noop, noteFixture: noop },
    },
    device: {},
    deviceKey: '{}',
    payloadDeviceKey: '{}',
    limit: 500,
    pollSeq: 0,
    every: null,
    payload: {
      meta: { suggested_interval_s: 69, min_interval_s: 1.5, read_s: 23, timing_ms: { read_total: 23000 } },
      sessions: { status: 'ok', rows: [] },
    },
    strip: { classList: { add: noop, remove: noop } },
    pairs: { interrupt: noop, begin: noop },
    diagnostics: { interrupt: noop, record: noop, reset: noop },
    renderReadProgress: noop,
    renderLive: noop,
    renderNotices: noop,
    renderAge: noop,
    renderGridState: noop,
    renderAll: noop,
    apply(data) {
      this.payload = data;
      this.payloadDeviceKey = this.deviceKey;
      this.failedPace = null;
    },
    schedule(wait) { waits.push(wait); },
  });
  return { view, waits };
}

test('changing a device filter during a slow list retries after Retry-After, not the old query pace, and never adds a second device list (#195)', async (t) => {
  // Simulate the server's single-list slot: an old 23 s unfiltered list holds the slot until t=23000.
  let now = 0;
  let slotBusyUntil = 23000;
  let activeLists = 0;
  let maxConcurrentLists = 0;
  let serverCalls = 0;
  const WAIT_SLOT_MS = 5000;

  const get = async (_url, params, { signal }) => {
    serverCalls += 1;
    // The initial unfiltered poll is aborted by the browser, but the device list keeps holding the slot.
    if (!params.src) {
      activeLists += 1;
      maxConcurrentLists = Math.max(maxConcurrentLists, activeLists);
      return new Promise((resolve) => {
        signal.addEventListener('abort', () => resolve({ aborted: true }), { once: true });
      });
    }
    // New filtered query: waits up to 5 s for the single list slot.
    if (now + WAIT_SLOT_MS < slotBusyUntil) {
      now += WAIT_SLOT_MS;
      return { ok: false, status: 429, reason: 'busy', retryAfter: 2, data: { error: 'busy', reason: 'busy', retry_after_s: 2 } };
    }
    // Old list finishes at slotBusyUntil; slot is now free for the new filtered query.
    activeLists = 0;
    now = Math.max(now, slotBusyUntil);
    activeLists += 1;
    maxConcurrentLists = Math.max(maxConcurrentLists, activeLists);
    const result = {
      ok: true,
      status: 200,
      data: {
        meta: { suggested_interval_s: 15, min_interval_s: 1.5, read_s: 0.5 },
        sessions: { status: 'ok', rows: [{ id: '42', session_id: '42' }] },
      },
    };
    activeLists -= 1;
    return result;
  };

  const { view, waits } = makeView(t, get);

  // Start a slow unfiltered list.
  const slow = view.poll();
  assert.equal(activeLists, 1);

  // Operator changes the device filter while the slow list is running.
  view.device = { src: '192.0.2.1' };
  view.deviceKey = JSON.stringify(view.device);
  await view.poll(true);
  await slow;

  // First busy reply must honour Retry-After (2 s), not wait the old 69 s pace.
  assert.equal(waits.at(-1), 2000);

  // Retry loop following scheduled waits until the new filtered query succeeds.
  while (view.payloadDeviceKey !== view.deviceKey) {
    const wait = waits.at(-1);
    assert.equal(wait, 2000, 'each busy retry before the new filter succeeds must honour Retry-After');
    now += wait;
    await view.poll();
  }

  // The new filtered query completed promptly after the 23 s old list ended (far less than 69 s),
  // never ran two lists concurrently on the device, and then resumed normal pacing (15 s).
  assert.equal(maxConcurrentLists, 1);
  assert.equal(view.payloadDeviceKey, view.deviceKey);
  assert.equal(waits.at(-1), 15000);
  assert.ok(now < 30000, `expected new filter results soon after the 23 s list, got ${now} ms`);
  assert.ok(serverCalls >= 4);
});

test('busy retry after a device filter change honours a larger Retry-After and keeps pressure/same-query pacing (#195)', async (t) => {
  let reply = { ok: false, status: 429, reason: 'busy', retryAfter: 5, data: {} };
  const { view, waits } = makeView(t, async () => reply);

  // Same device filter: busy still waits the full 69 s pace.
  await view.poll();
  assert.equal(waits.at(-1), 69000);

  // Device filter changed: busy honours Retry-After (5 s) instead of 69 s.
  view.limited = null;
  view.device = { src: '198.51.100.1' };
  view.deviceKey = JSON.stringify(view.device);
  await view.poll();
  assert.equal(waits.at(-1), 5000);

  // Device filter changed, but 429 is pressure (not busy): pressure hold still applies.
  view.limited = null;
  reply = { ok: false, status: 429, reason: 'pressure', retryAfter: 30, data: {} };
  await view.poll();
  assert.equal(view.limited.reason, 'pressure');
  assert.ok(view.limited.until - view.limited.refusedAt >= 69000);
});
