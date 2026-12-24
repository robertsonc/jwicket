// #170 and Spec 004 5.5. After a busy 429 the Sessions view waits its paced interval, or Retry-After
// if that is longer; it does not aim an early retry at the end of the list that is still running.
import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionsView } from '../../src/jwicket/static/js/views/sessions.js';

const pending = age => ({ status: 429, reason: 'busy', retryAfter: 2, data: { join_age_ms: age } });
// live.sessions_interval_s, in ms: three times the read, rounded up to whole seconds, at least 15 s.
const paced = ms => Math.max(15000, Math.ceil(3 * ms / 1000 - 0.001) * 1000);
const prior = total => ({ suggested_interval_s: paced(total) / 1000, min_interval_s: 1.5, limit: 500,
  timing_ms: { read_total: total } });

test('a busy reply waits the paced interval or Retry-After, whatever the running list\'s age', async t => {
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
  await view.poll(); // a second busy reply in a row keeps the last list's pace
  view.limited = null;
  view.ctx.api.get = async () => ({ ...pending(5000), retryAfter: 90 });
  await view.poll();
  view.limited = null;
  view.payload = null;
  view.ctx.api.get = async () => pending(9000);
  await view.poll();
  assert.deepEqual(waits, [69000, 69000, 90000, 15000]);
});

// Model two tabs of one web session. A request that finds a list running waits up to 'join' ms
// (5 s, api.SESSION_WAIT_S) to share it, else gets the busy 429; a finished list starts the tab's paced
// wait. The list durations are browser read times (they include the network, so they approximate
// acquisition): 21 vSRX reads (B series) and the 146 complete unfiltered SRX4100 reads of the
// 15 December interval test, from docs/evidence/2026-12-15-session-polling/operator-report/data/
// browser_reads.txt and srx4100_interval_browser_reads.txt.
const VSRX = [22830, 21970, 23930, 23210, 23240, 23230, 23210, 24210, 23530, 23080, 22740, 23160, 20130,
  23450, 23510, 23120, 23240, 23130, 22990, 22130, 22830];
const SRX4100 = [
  9820, 11530, 10050, 8110, 7720, 8510, 8240, 7220, 9330, 10830, 11380, 7850, 10140, 8850, 7550, 6210,
  6570, 8320, 8340, 8530, 8470, 9960, 7840, 10120, 6370, 6520, 7380, 8120, 8540, 6630, 9970, 7180, 8600,
  10630, 7790, 7250, 8370, 7260, 8620, 11050, 9740, 10790, 9220, 8250, 7330, 7740, 8410, 6240, 7880,
  9300, 8440, 9370, 8140, 6670, 8190, 8280, 7070, 11040, 6970, 5950, 10140, 7930, 8350, 7200, 10170,
  6630, 6730, 5170, 9140, 8960, 9460, 7630, 5630, 9490, 8230, 8950, 7420, 9800, 7460, 6790, 6690, 9490,
  7940, 6400, 5870, 11050, 8840, 6690, 10360, 8470, 13250, 8980, 6810, 7950, 10860, 7760, 7330, 7940,
  8110, 8620, 7740, 8940, 6060, 10620, 8590, 8260, 6480, 10850, 6760, 8850, 11010, 9980, 7180, 6260,
  9180, 12810, 6750, 8690, 7370, 6700, 11040, 7610, 10340, 8000, 7760, 8660, 7880, 9800, 8070, 11060,
  8820, 7830, 10360, 9060, 8630, 9880, 7360, 7710, 6960, 7640, 6570, 6600, 7920, 8340, 13170, 8160,
];
const OFFSETS = [0, 20, 500, 2000, 4000, 6000, 10000, 15000, 30000, 45000];

// The retired estimate: aim the first retry 'lead' ms before the running list's estimated end
// (the previous read minus the list's age), at least 2 s on and at least min(lead, 2.5 s) before the end.
const aimed = lead => (age, usual, last) => {
  const remaining = last - age;
  const join = Math.max(2000, remaining - lead);
  return join + Math.min(lead, 2500) <= remaining && join < usual ? join : usual;
};

// 'early' is the retired retry. 'join' and 'keep' are rules that are proposed, not built (Spec 004,
// open question 23). With 'keep', a finished list also answers an identical automatic poll until its paced
// wait is over, and tells that tab to come back 1 s after the next list should have ended.
function replay(durations, offsets, { early, join = 5000, keep = false, until = 3600000 } = {}) {
  const tabs = offsets.map(next => ({ next, pace: 15000, last: null, shown: null, aged: 0, time: 0 }));
  let end = -Infinity, started = 0, duration = 0, lists = 0, busy = 0;
  const show = (tab, at) => { // the tab now shows the list that ended at 'end'; add up the age it showed before
    if (tab.shown) {
      const [from, read] = tab.shown;
      tab.aged += ((at - read) ** 2 - (from - read) ** 2) / 2;
      tab.time += at - from;
    }
    tab.shown = [at, end];
  };
  for (;;) {
    const tab = tabs.reduce((a, b) => (b.next < a.next ? b : a));
    const now = tab.next;
    if (now >= until) break;
    if (now + join < end) {
      busy++;
      const at = now + join;
      tab.next = at + (early && tab.last ? early(at - started, tab.pace, tab.last) : tab.pace);
      tab.last = null; // one estimate per busy streak, as the retired code did
      continue;
    }
    if (keep && now >= end && now < end + paced(duration)) {
      tab.pace = paced(duration);
      tab.next = end + tab.pace + duration + 1000;
      show(tab, now);
      continue;
    }
    if (now >= end) {
      duration = durations[lists++ % durations.length];
      started = now;
      end = now + duration;
    }
    tab.pace = paced(duration);
    tab.last = duration;
    tab.next = end + tab.pace;
    show(tab, end);
  }
  return { lists, busy, tabs };
}

// Every rotation of a series, at each second-tab offset: 210 vSRX and 1,460 SRX4100 scenarios of an hour.
// Returns the lists and busy replies in total, and each tab's mean age of the rows on screen in seconds.
function hours(durations, options, second = true) {
  let lists = 0, busy = 0;
  const aged = [0, 0], time = [0, 0];
  for (let i = 0; i < durations.length; i++) {
    const cycle = [...durations.slice(i), ...durations.slice(0, i)];
    for (const offset of OFFSETS) {
      const run = replay(cycle, second ? [0, offset] : [0], options);
      lists += run.lists;
      busy += run.busy;
      run.tabs.forEach((tab, k) => { aged[k] += tab.aged; time[k] += tab.time; });
    }
  }
  return { lists, busy, age: aged.slice(0, second ? 2 : 1).map((a, k) => Number((a / time[k] / 1000).toFixed(1))) };
}

test('the model starts the lists that the real handlers start (tests/test_session_tabs.py)', () => {
  const lists = (duration, starts) => starts.map(offset => replay([duration], [0, offset], { join: 25000, until: 600000 }).lists);
  assert.equal(replay([9230], [0], { join: 25000, until: 600000 }).lists, 17);
  assert.deepEqual(lists(9230, [20, 2000, 4500, 6000, 10000, 15000, 30000]), [17, 17, 17, 17, 33, 33, 17]);
  assert.equal(replay([23000], [0], { join: 25000, until: 600000 }).lists, 7);
  assert.deepEqual(lists(23000, [20, 2000, 4500, 6000, 10000, 20000, 30000]), [7, 7, 7, 7, 7, 7, 14]);
});

test('a second tab costs about half as many lists again, and an early retry helps or costs by its aim', () => {
  const lists = durations => [hours(durations, {}, false), hours(durations), hours(durations, { early: aimed(4000) }),
    hours(durations, { early: aimed(2500) })].map(run => run.lists);
  assert.deepEqual(lists(VSRX), [8240, 12359, 11073, 12720]);
  assert.deepEqual(lists(SRX4100), [154290, 221092, 220914, 234854]);
});

test('open question 23 (Option A built: 25 s join) compared with 5 s wait and kept list', () => {
  const rules = durations => [hours(durations, {}, false), hours(durations), hours(durations, { join: 25000 }),
    hours(durations, { keep: true })];
  assert.deepEqual(rules(VSRX), [
    { lists: 8240, busy: 0, age: [46.2] }, // one tab
    { lists: 12359, busy: 4531, age: [62.4, 67.6] }, // two tabs, as built
    { lists: 9539, busy: 0, age: [46.2, 46.2] }, // join for up to 25 s
    { lists: 8240, busy: 985, age: [46.2, 52.8] }, // keep the list for its paced wait
  ]);
  assert.deepEqual(rules(SRX4100), [
    { lists: 154290, busy: 0, age: [17.5] },
    { lists: 221092, busy: 66599, age: [21.6, 27.2] },
    { lists: 155240, busy: 0, age: [17.5, 17.5] },
    { lists: 154290, busy: 54570, age: [17.5, 31.1] },
  ]);
});
