// #170. A retry estimate can only change the delay after an identical list times out.
import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionsView, sessionRetryDelayMs } from '../../src/jwicket/static/js/views/sessions.js';

const pending = age => ({ status: 429, reason: 'busy', retryAfter: 2, data: { join_age_ms: age } });
const prior = total => ({ suggested_interval_s: 5, min_interval_s: 1.5, limit: 500, timing_ms: { read_total: total } });

test('only a matching timeout at the normal cadence uses the estimate', () => {
  const slow = prior(23000);
  assert.equal(sessionRetryDelayMs(pending(5000), 5000, slow), 15000);
  assert.equal(sessionRetryDelayMs(pending(5000), 5000, { ...slow, reused: true, joined: true }), 15000);
  assert.equal(sessionRetryDelayMs(pending(6000), 5000, slow), 15000);
  assert.equal(sessionRetryDelayMs(pending(5000), 5000, prior(30000)), 15000);
  assert.equal(sessionRetryDelayMs(pending(5000), 5000, prior(9230)), 2000);
  assert.equal(sessionRetryDelayMs(pending(5000), 5000, prior(10000)), 5000);
  assert.equal(sessionRetryDelayMs(pending(5000), 5000, prior(20999)), 5000);
  assert.equal(sessionRetryDelayMs(pending(5000), 5000, prior(21000)), 15000);
  assert.equal(sessionRetryDelayMs({ ...pending(5000), retryAfter: 8 }, 5000, slow), 8000);
  assert.equal(sessionRetryDelayMs({ ...pending(5000), retryAfter: 3 }, 5000, prior(9230)), 3000);
  assert.equal(sessionRetryDelayMs({ ...pending(5000), retryAfter: 30 }, 5000, slow), 30000);
  for (const age of [undefined, null, NaN, -1, 4900, '5000', 22000]) {
    assert.equal(sessionRetryDelayMs(pending(age), 5000, slow), 5000);
  }
  for (const data of [null, prior(null), prior(31000), prior(NaN), prior(6320),
    { ...slow, reused: true }, { ...slow, suggested_interval_s: 10 }, { ...slow, min_interval_s: 3 }]) {
    assert.equal(sessionRetryDelayMs(pending(5000), 5000, data), 5000);
  }
  for (const delay of [2000, 10000, 30000]) {
    assert.equal(sessionRetryDelayMs(pending(5000), delay, slow), delay);
  }
  for (const reason of ['rate', 'pressure']) {
    assert.equal(sessionRetryDelayMs({ ...pending(5000), reason }, 5000, slow), 5000);
  }
});

test('a real Sessions poll adapts once and falls back after repeated waits and a query change', async t => {
  globalThis.document = { hidden: false };
  t.after(() => { delete globalThis.document; });
  const noop = () => {};
  const waits = [];
  const view = Object.assign(Object.create(SessionsView.prototype), {
    ctx: { store: { scope: 'root' }, api: { get: async () => pending(5000) } },
    device: {}, limit: 500, deviceKey: '{}', payloadDeviceKey: '{}', pollSeq: 0,
    payload: { meta: prior(23000), sessions: { status: 'ok' } },
    strip: { classList: { add: noop, remove: noop } },
    renderReadProgress: noop, renderNotices: noop, renderAge: noop, renderGridState: noop,
    schedule: wait => waits.push(wait),
  });
  await view.poll();
  await view.poll();
  view.limited = null;
  await view.poll(true);
  view.limited = null;
  view.limit = 1000;
  await view.poll();
  view.limited = null;
  view.limit = 500;
  view.deviceKey = '{"dport":"9001"}';
  await view.poll();
  assert.deepEqual(waits, [15000, 5000, 5000, 5000, 5000]);
});

// Model two active windows of the same web session. Each attempt starts a new
// list or waits up to 5 s. All these list durations exceed the cache window.
// Count attempts started within 10 minutes and include their eventual outcomes.
function replay(durations, offset, adaptive, receipts = null) {
  const tabs = [{ next: 0 }, { next: offset }];
  let started = -Infinity, duration = 0, lists = 0, joined = 0, busy = 0;
  while (Math.min(tabs[0].next, tabs[1].next) < 600000) {
    const tab = tabs[0].next <= tabs[1].next ? tabs[0] : tabs[1];
    const now = tab.next;
    if (now >= started + duration) {
      duration = Array.isArray(durations) ? durations[lists % durations.length] : durations;
      started = now;
      lists++;
    } else if (now + 5000 >= started + duration) {
      joined++;
    } else {
      const at = now + 5000;
      busy++;
      tab.next = at + (adaptive ? sessionRetryDelayMs(pending(at - started), 5000, tab.prior) : 5000);
      tab.prior = null; // no second adjustment in the same busy streak
      continue;
    }
    if (receipts) receipts[tabs.indexOf(tab)].push(started + duration);
    tab.next = started + duration + 5000;
    tab.prior = prior(duration);
  }
  return { lists, joined, busy };
}

test('fixed-delay replay reduces duplicate acquisitions at 9.23 s and busy replies at 23 s', () => {
  assert.deepEqual(replay(9230, 20, false), { lists: 50, joined: 0, busy: 50 });
  assert.deepEqual(replay(9230, 20, true), { lists: 43, joined: 40, busy: 43 });
  assert.deepEqual(replay(23000, 20, false), { lists: 22, joined: 21, busy: 44 });
  assert.deepEqual(replay(23000, 20, true), { lists: 22, joined: 21, busy: 23 });
  for (const duration of [6320, 9230, 23000]) {
    for (const offset of [0, 500, duration / 2, duration - 2000]) {
      const before = replay(duration, offset, false), after = replay(duration, offset, true);
      assert.ok(after.lists <= before.lists);
      assert.ok(after.joined >= before.joined);
    }
  }
});

// Model a slow read followed by a shorter one. A retry pegged to the previous
// finish time can miss the join entirely when the duration falls by 3 s.
test('skipping an early timeout preserves the later join under variable load', () => {
  // Rounded vSRX B delivery durations in milliseconds from #165 serve as list delays here.
  const durations = [22830, 21970, 23930, 23210, 23240, 23230, 23210, 24210, 23530,
    23080, 22740, 23160, 20130, 23450, 23510, 23120, 23240, 23130, 22990, 22130, 22830];
  for (let i = 0; i < durations.length; i++) {
    const cycle = [...durations.slice(i), ...durations.slice(0, i)];
    for (const offset of [0, 20, 500, 2000, 4000, 10000]) {
      const original = [[], []], adapted = [[], []];
      const before = replay(cycle, offset, false, original);
      const after = replay(cycle, offset, true, adapted);
      assert.deepEqual(adapted, original);
      assert.equal(after.lists, before.lists);
      assert.equal(after.joined, before.joined);
      assert.ok(after.busy < before.busy);
    }
  }
});
