import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionsView } from '../../src/jwicket/static/js/views/sessions.js';

const noop = () => {};
function idleView(t) {
  let now = 0;
  const calls = [];
  t.mock.method(performance, 'now', () => now);
  const get = (url, params, { signal }) => new Promise(resolve => {
    calls.push({ url, params, signal, resolve });
  });
  const view = Object.assign(Object.create(SessionsView.prototype), {
    ctx: { api: { get }, store: { scope: 'root' }, ui: { announce: noop } },
    idle: true, paused: false, deviceKey: '{}', payloadDeviceKey: '{}', device: {}, limit: 500,
    payload: { sessions: { status: 'ok' } }, pollSeq: 0, strip: { classList: { add: noop, remove: noop } },
    pairs: { interrupt: noop }, renderLive: noop, renderNext: noop,
    readProgress: { classList: { toggle: noop } }, readProgressSay: {}, readProgressQuiet: {}, readProgressTime: {},
  });
  return { view, calls, tick(ms) { now += ms; view.renderReadProgress(); } };
}

test('an idle tab coalesces due polls and starts the clock on activity (#173)', async t => {
  const { view, calls, tick } = idleView(t);
  await view.poll();
  await view.poll();
  tick(3_420_000);
  assert.equal(calls.length, 0);
  assert.equal(view.readProgressQuiet.textContent, '');
  assert.equal(view.readProgressTime.textContent, '');
  view.setIdle(false);
  view.setIdle(false);
  assert.equal(calls.length, 1);
  tick(1000);
  assert.equal(view.readProgressTime.textContent, '1s elapsed');
  view.setIdle(true);
  assert.equal(view.readProgressTime.textContent, '');
  calls[0].resolve({ aborted: true });
  await Promise.resolve();
  view.setIdle(false);
  assert.equal(calls.length, 1);
});

test('manual pause suppresses an idle wakeup and a superseded read cannot clear progress', async t => {
  const { view, calls, tick } = idleView(t);
  await view.poll();
  view.togglePause();
  view.setIdle(false);
  assert.equal(calls.length, 0);
  view.togglePause();
  tick(2000);
  assert.equal(view.readProgressTime.textContent, '2s elapsed');
  view.deviceKey = 'new';
  const next = view.poll(true);
  assert.ok(calls[0].signal.aborted);
  calls[0].resolve({ aborted: true });
  await Promise.resolve();
  tick(1000);
  assert.equal(view.readProgressTime.textContent, '1s elapsed');
  view.togglePause();
  assert.equal(view.readProgressTime.textContent, '');
  calls[1].resolve({ aborted: true });
  await next;
  assert.equal(calls.length, 2);
});
