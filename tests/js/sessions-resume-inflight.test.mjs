import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionsView } from '../../src/jwicket/static/js/views/sessions.js';

const noop = () => {};

function makeView(t) {
  globalThis.document = { hidden: false };
  t.after(() => { delete globalThis.document; });
  const requests = [];
  const applied = [];
  const schedules = [];
  const get = (url, params, { signal }) => new Promise((resolve) => {
    requests.push({ url, params, signal, resolve });
  });
  const view = Object.assign(Object.create(SessionsView.prototype), {
    ctx: {
      api: { get },
      store: { scope: 'root' },
      ui: { announce: noop, noteFixture: noop },
    },
    paused: false,
    idle: false,
    dead: false,
    device: {},
    deviceKey: '{}',
    payloadDeviceKey: null,
    limit: 500,
    pollSeq: 0,
    payload: null,
    strip: { classList: { add: noop, remove: noop } },
    pairs: { interrupt: noop, begin: noop },
    diagnostics: { interrupt: noop, record: noop, reset: noop },
    renderReadProgress: noop,
    renderLive: noop,
    renderNext: noop,
    renderNotices: noop,
    renderAll: noop,
    apply(data) {
      this.payload = data;
      this.payloadDeviceKey = this.deviceKey;
      applied.push(data);
    },
    schedule(wait) { schedules.push(wait); },
  });
  return { view, requests, applied, schedules };
}

test('resuming during a running read of the same query keeps that read and sends no second request (#194)', async (t) => {
  const { view, requests, applied, schedules } = makeView(t);

  const first = view.poll();
  assert.equal(requests.length, 1);
  assert.equal(requests[0].signal.aborted, false);

  // Pause and resume while the first read is still running.
  view.togglePause();
  assert.equal(view.paused, true);
  assert.equal(requests[0].signal.aborted, false);

  view.togglePause();
  assert.equal(view.paused, false);
  assert.equal(requests.length, 1, 'resuming must not start a second request for the same query');
  assert.equal(requests[0].signal.aborted, false, 'resuming must not abort the running read');

  // Even a second pause/resume cycle keeps the same single request.
  view.togglePause();
  view.togglePause();
  assert.equal(requests.length, 1);
  assert.equal(requests[0].signal.aborted, false);

  // When that original read finishes, its result is applied and the next poll is scheduled.
  const payload = { meta: { suggested_interval_s: 15 }, sessions: { status: 'ok', rows: [{ id: '1' }] } };
  requests[0].resolve({ ok: true, status: 200, data: payload });
  await first;

  assert.equal(applied.length, 1);
  assert.deepEqual(applied[0], payload);
  assert.equal(schedules.length, 1);
  assert.equal(schedules[0], 15000);
});

test('explicit Refresh and a changed device filter still abort a running read (#194)', async (t) => {
  const { view, requests, applied } = makeView(t);

  const first = view.poll();
  assert.equal(requests.length, 1);

  // Explicit Refresh (force = true) aborts and sends a new request.
  const refreshed = view.poll(true);
  assert.equal(requests[0].signal.aborted, true);
  assert.equal(requests.length, 2);
  requests[0].resolve({ aborted: true });
  await first;

  // Device filter change aborts and sends a new request for the new filter.
  view.device = { src: '192.0.2.1' };
  view.deviceKey = JSON.stringify(view.device);
  const filtered = view.poll(true);
  assert.equal(requests[1].signal.aborted, true);
  assert.equal(requests.length, 3);
  assert.equal(requests[2].params.src, '192.0.2.1');
  requests[1].resolve({ aborted: true });
  await refreshed;

  const payload = { meta: { suggested_interval_s: 15 }, sessions: { status: 'ok', rows: [] } };
  requests[2].resolve({ ok: true, status: 200, data: payload });
  await filtered;
  assert.equal(applied.length, 1);
  assert.equal(view.payloadDeviceKey, view.deviceKey);
});

test('resuming when no read is in flight starts a poll immediately (#194)', async (t) => {
  const { view, requests } = makeView(t);

  view.togglePause();
  assert.equal(requests.length, 0);
  view.togglePause();
  assert.equal(requests.length, 1);
  requests[0].resolve({ aborted: true });
});
