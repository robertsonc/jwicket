import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionsView } from '../../src/jwicket/static/js/views/sessions.js';

// Run the actual polling and payload-application logic with fixture data, without a DOM or device.
function pollFixture(response) {
  const rowList = [{ id: 'fixture-session' }];
  const lastGood = { meta: { read_at: '2026-12-01T00:00:00Z' }, sessions: { status: 'ok', rows: rowList } };
  const lastGoodTime = Date.parse(lastGood.meta.read_at);
  const scheduled = [];
  let stored = lastGood;
  const view = Object.assign(Object.create(SessionsView.prototype), {
    ctx: {
      api: { get: async () => response },
      store: { scope: 'root', setSessionsLast: (data) => { stored = data; }, policyIndex: () => null },
      ui: { noteFixture() {} },
    },
    device: {}, deviceKey: '', limit: 500, pollSeq: 0, polls: 1,
    payload: lastGood, current: rowList, readAt: lastGoodTime, lastOkAt: lastGoodTime,
    prevIds: new Set(['fixture-session']), prevComplete: true, history: [],
    known: new Map(), ended: new Map(), colKey: 'fixture',
    strip: { classList: { add() {}, remove() {} } },
    renderReadProgress() {}, renderAll() {}, renderLive() {}, renderAge() {},
    renderNotices() {}, renderGridState() {}, markBackups() {}, recompute() {}, tryOpenWanted() {},
    schedule: (wait) => scheduled.push(wait),
  });
  function assertRetained() {
    assert.equal(stored, lastGood);
    assert.equal(view.payload, lastGood);
    assert.equal(view.current, rowList);
    assert.equal(view.readAt, lastGoodTime);
    assert.equal(view.lastOkAt, lastGoodTime);
  }
  return { view, assertRetained, scheduled, saved: () => stored, lastGoodTime };
}

test('incomplete HTTP 200 responses keep the last successful rows and timestamp and retry', async () => {
  for (const data of [
    null, { summary: {} }, { sessions: {} }, { sessions: null },
    { sessions: { status: 'not-requested', rows: [] } }, { sessions: { status: 'ok' } },
    { sessions: { status: 'ok', rows: { 0: { id: 'not-a-list' } } } },
  ]) {
    const { view, assertRetained, scheduled } = pollFixture({ ok: true, status: 200, data });
    await view.poll();
    assertRetained();
    assert.equal(view.failure.status, 'failed');
    assert.match(view.failure.message, /could not read the session table/);
    assert.deepEqual(scheduled, [15_000]);
  }
});

test('an unreadable first reply is a read error, not an empty table', async () => {
  const { view, scheduled } = pollFixture({ ok: true, status: 200, data: {} });
  view.payload = null;
  view.current = [];
  view.readAt = 0;
  view.lastOkAt = 0;
  await view.poll();
  assert.equal(view.payload, null);
  assert.equal(view.lastOkAt, 0);
  assert.equal(view.failure.status, 'failed');
  assert.deepEqual(scheduled, [15_000]);
});

test('an explicit empty list is a valid successful read and replaces stale state', async () => {
  const data = { meta: { read_at: '2026-12-01T00:00:05Z' }, sessions: { status: 'ok', rows: [] } };
  const { view, scheduled, saved, lastGoodTime } = pollFixture({ ok: true, status: 200, data });
  view.failure = { status: 'failed' };
  await view.poll();
  assert.equal(view.payload, data);
  assert.equal(saved(), data);
  assert.deepEqual(view.current, []);
  assert.ok(view.lastOkAt > lastGoodTime);
  assert.ok(view.readAt > lastGoodTime);
  assert.equal(view.failure, null);
  assert.deepEqual(scheduled, [5000]);
});

test('legitimate session denial and transient summary responses keep their existing handling', async () => {
  const denied = pollFixture({ ok: true, status: 200, data: { sessions: { status: 'denied', rows: [] } } });
  await denied.view.poll();
  assert.equal(denied.view.halted, 'denied');
  assert.equal(denied.view.failure, null);
  const transient = pollFixture({
    ok: true, status: 200, data: { sessions: { status: 'count-unknown', reason: 'summary-failed', rows: [] } },
  });
  await transient.view.poll();
  transient.assertRetained();
  assert.equal(transient.view.failure.status, 'count-unknown');
  assert.deepEqual(transient.scheduled, [15_000]);
});

test('sign-in expiry, rate limiting and abort keep their existing handling', async () => {
  for (const response of [
    { ok: false, status: 401 },
    { ok: false, aborted: true },
    { ok: false, status: 429, reason: 'busy', retryAfter: 7 },
  ]) {
    const { view, assertRetained, scheduled } = pollFixture(response);
    await view.poll();
    assertRetained();
    assert.equal(view.failure, undefined);
    assert.deepEqual(scheduled, response.status === 429 ? [7000] : []);
    assert.equal(view.limited?.reason, response.reason);
  }
});
