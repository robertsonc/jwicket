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
  view.limited = null;
  view.ctx.api.get = async () => ({ ...pending(5000), retryAfter: 90 });
  await view.poll();
  view.limited = null;
  view.payload = null;
  view.ctx.api.get = async () => pending(9000);
  await view.poll();
  assert.deepEqual(waits, [69000, 90000, 15000]);
});

// Model two tabs of one web session for an hour. A request that finds a list running waits up to
// 5 s to join it, else gets the busy 429; a finished list starts the tab's paced wait. The list
// durations are browser read times (they include the network, so they approximate acquisition):
// 21 vSRX reads (B series) and the 146 complete unfiltered SRX4100 reads of the 15 December interval
// test, from docs/evidence/2026-12-15-session-polling/operator-report/data/browser_reads.txt and
// srx4100_interval_browser_reads.txt.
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

function replay(durations, offset, early) {
  const tabs = [{ next: 0 }, { next: offset }];
  let started = -Infinity, duration = 0, n = 0, lists = 0;
  while (Math.min(tabs[0].next, tabs[1].next) < 3600000) {
    const tab = tabs[0].next <= tabs[1].next ? tabs[0] : tabs[1];
    const now = tab.next;
    if (now >= started + duration) {
      duration = durations[n++ % durations.length];
      started = now;
      lists++;
    } else if (now + 5000 < started + duration) {
      const at = now + 5000;
      const usual = tab.last ? paced(tab.last) : 15000;
      tab.next = at + (early && tab.last ? early(at - started, usual, tab.last) : usual);
      tab.last = null; // one estimate per busy streak, as the retired code did
      continue;
    }
    tab.next = started + duration + paced(duration);
    tab.last = duration;
  }
  return lists;
}

function listsPerHour(durations, early) {
  let lists = 0;
  for (let i = 0; i < durations.length; i++) {
    const cycle = [...durations.slice(i), ...durations.slice(0, i)];
    for (const offset of OFFSETS) lists += replay(cycle, offset, early);
  }
  return lists;
}

test('an early retry aimed at the running list saves lists on one read-time spread and costs on another', () => {
  // Every rotation of each series, at each second-tab offset: 210 vSRX and 1,460 SRX4100 scenarios.
  assert.deepEqual([listsPerHour(VSRX), listsPerHour(VSRX, aimed(4000)), listsPerHour(VSRX, aimed(2500))],
    [12679, 15392, 12774]);
  assert.deepEqual([listsPerHour(SRX4100), listsPerHour(SRX4100, aimed(4000)), listsPerHour(SRX4100, aimed(2500))],
    [231658, 221743, 240987]);
});
