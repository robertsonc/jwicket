// #173. The Sessions view on the real api.js: a read that waits for a hidden or idle tab is not a read
// in progress. Count the requests that leave, and read the progress clock before and after the wait.
import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionsView } from '../../src/jwicket/static/js/views/sessions.js';

const noop = () => {};
const MINUTE = 60_000;
let instance = 0;

async function flush() {
  for (let i = 0; i < 6; i += 1) await new Promise((resolve) => setImmediate(resolve));
}

/** A view that holds a list, a fresh api.js, and a fetch whose replies the test releases. */
async function setup(t, { payload = { sessions: { status: 'ok' } } } = {}) {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: Date.UTC(2026, 11, 15) });
  t.mock.method(performance, 'now', () => Date.now());
  const tab = new EventTarget();
  tab.visibilityState = 'visible';
  globalThis.document = tab;
  const calls = [];
  globalThis.fetch = (url, { signal }) => new Promise((resolve, reject) => {
    calls.push({ url, signal, reply: () => resolve({
      ok: true, status: 200, headers: { get: () => null }, json: async () => ({ sessions: {} }), text: async () => '{"sessions": {}}',
    }) });
    signal.addEventListener('abort', () => reject(new Error('aborted')));
  });
  instance += 1;
  const api = await import(`../../src/jwicket/static/js/api.js?parked=${instance}`);
  const reading = new Set();
  const view = Object.assign(Object.create(SessionsView.prototype), {
    ctx: { api, store: { scope: 'root' }, ui: { announce: noop } },
    idle: false, paused: false, deviceKey: '{}', payloadDeviceKey: '{}', device: {}, limit: 500,
    payload, pollSeq: 0, readSaid: null, pairs: { interrupt: noop }, renderLive: noop, renderNext: noop,
    strip: { classList: { add: (c) => reading.add(c), remove: (c) => reading.delete(c), toggle: (c, on) => (on ? reading.add(c) : reading.delete(c)) } },
    readProgress: { classList: { toggle: noop } },
    readProgressSay: { textContent: '' }, readProgressQuiet: { textContent: '' }, readProgressTime: { textContent: '' },
  });
  api.onIdle((on) => view.setIdle(on));
  t.after(() => {
    view.dead = true;
    api.reset();
    delete globalThis.fetch;
    delete globalThis.document;
  });
  return {
    api, view, calls, reading,
    async show(state) {
      tab.visibilityState = state;
      tab.dispatchEvent(new Event('visibilitychange'));
      if (state === 'visible') api.noteActivity(); // as main.js does
      await flush();
    },
    async tick(ms) {
      t.mock.timers.tick(ms);
      await flush();
      view.renderReadProgress();
    },
    line: () => [view.readProgressSay.textContent + view.readProgressQuiet.textContent, view.readProgressTime.textContent],
  };
}

const BLANK = ['', ''];
const SHOWN = 'Waiting for Sessions… showing the last successful read.';

test('a poll due in a hidden tab shows no progress, and its clock starts when it is sent (#173)', async (t) => {
  const { api, view, calls, reading, show, tick, line } = await setup(t);
  api.setIdleLimit(10 * MINUTE);
  await show('hidden');
  const read = view.poll();
  await tick(2 * MINUTE);
  assert.deepEqual(line(), BLANK, 'hidden');
  assert.equal(reading.size, 0, 'the strip does not claim a read either');
  await tick(55 * MINUTE);
  assert.equal(api.isIdle(), true, 'the idle pause began in the hidden tab');
  await view.poll(); // a further due poll joins the wait
  assert.equal(calls.length, 0);

  await show('visible');
  assert.deepEqual(line(), BLANK, 'the wait is not reported as a read');
  assert.equal(calls.length, 1, 'one list read, no keep-alive');
  assert.ok(reading.has('reading'));
  await tick(3000);
  assert.deepEqual(line(), [SHOWN, '3s elapsed']);
  assert.equal(calls.length, 1);
  view.dead = true; // the reply itself is not under test
  calls[0].reply();
  await read;
});

test('idle that begins while a read is queued suspends its clock; one already sent keeps its own (#173)', async (t) => {
  const { api, view, calls, tick, line } = await setup(t);
  // A read superseded at once: the next one is held back by the pacing between two lists.
  const first = view.poll();
  await flush();
  view.deviceKey = view.payloadDeviceKey = 'new';
  view.poll(true);
  await first;
  assert.ok(calls[0].signal.aborted);
  api.setIdleLimit(1);
  await tick(51);
  assert.equal(api.isIdle(), true);
  await tick(57 * MINUTE);
  assert.deepEqual([calls.length, ...line()], [1, ...BLANK]);
  api.setIdleLimit(10 * MINUTE);
  api.noteActivity();
  await flush();
  assert.deepEqual([calls.length, ...line()], [2, ...BLANK]);
  await tick(4000);
  assert.deepEqual(line(), [SHOWN, '4s elapsed']);

  // Now it is on its way: a pause of the display does not restart the clock or send it again.
  view.setIdle(true);
  assert.deepEqual(line(), BLANK);
  await tick(2000);
  view.setIdle(false);
  assert.deepEqual([calls.length, ...line()], [2, SHOWN, '6s elapsed']);
});

test('manual pause and supersession while a read is parked send nothing and leave the new clock alone (#173)', async (t) => {
  const { view, calls, show, tick, line } = await setup(t);
  await show('hidden');
  const old = view.poll();
  await tick(MINUTE);
  view.deviceKey = view.payloadDeviceKey = 'new';
  view.poll(true);
  await old;
  await tick(MINUTE);
  assert.deepEqual([calls.length, ...line()], [0, ...BLANK]);
  view.togglePause();
  await show('visible');
  assert.equal(calls.length, 1, 'only the read that was not superseded');
  await tick(2000);
  assert.deepEqual(line(), BLANK, 'paused');
  view.togglePause(); // resuming keeps the running read for the same query (#194)
  await flush();
  assert.equal(calls[0].signal.aborted, false);
  await tick(2000);
  assert.deepEqual([calls.length, line()[1]], [1, '4s elapsed']);
});

test('the first read is announced once it has really taken a second, not for the hidden wait (#173)', async (t) => {
  const { view, show, tick } = await setup(t, { payload: null });
  await show('hidden');
  view.poll();
  await tick(5 * MINUTE);
  assert.equal(view.readProgressSay.textContent, '');
  await show('visible');
  assert.equal(view.readProgressSay.textContent, '');
  assert.equal(view.readProgressTime.textContent, '');
  await tick(1000);
  assert.equal(view.readProgressSay.textContent, 'Waiting for Sessions…');
});
