// Logs and the Overview under routing-engine pressure (#168, Spec 004 5.8.3 and 5.8.4, AC-004-36). The
// views' own poll code runs over a fake API and clock with the drawing stubbed, so this supports the
// criterion's rendered browser check and does not replace it.
// Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { LogsView, pressureLine } from '../../src/jwicket/static/js/views/logs.js';
import { Overview, loadLine } from '../../src/jwicket/static/js/views/overview.js';
import * as q from '../../src/jwicket/static/js/query.js';
import * as lp from '../../src/jwicket/static/js/logparse.js';
import * as fmt from '../../src/jwicket/static/js/format.js';

const noop = () => {};
const NOW = Date.parse('2026-12-20T12:00:00Z');
const FILE = { id: 'file:messages', kind: 'file', name: 'messages', label: 'messages' };
const refused = (level = 'high') => ({
  ok: false, status: 429, reason: 'pressure', retryAfter: 30,
  data: { error: 'The routing engine is very busy, so J-Wicket is not reading log files for now.', reason: 'pressure', retry_after_s: 30, pressure: { level } },
});

/** An element that records each text it is given. */
function element() {
  const texts = [];
  const on = new Set();
  return {
    texts, on, dataset: {}, hidden: true, className: '',
    classList: { toggle: (name, yes) => { on[yes ? 'add' : 'delete'](name); }, contains: (name) => on.has(name) },
    set textContent(text) { texts.push(text); },
    replaceChildren: () => texts.push(''),
  };
}

// ---- Logs --------------------------------------------------------------------------------------------

function logs(t) {
  t.mock.timers.enable({ apis: ['Date', 'setTimeout'], now: NOW });
  const asked = [];
  const toasts = [];
  const states = [];
  const answer = { next: null };
  // api.js's rule for noWait: during a pressure pause the refusal comes back at once and nothing is sent.
  const pauses = new Map();
  const get = async (path, params, opts) => {
    const key = `${path}|${params ? params.source : ''}`;
    const left = (pauses.get(key) || 0) - Date.now();
    if (left > 0) {
      assert.equal(opts.noWait, true, path);
      return { ...refused(), retryAfter: Math.ceil(left / 1000) };
    }
    asked.push({ path, params, at: Date.now() - NOW });
    if (answer.next.reason === 'pressure') pauses.set(key, Date.now() + answer.next.retryAfter * 1000);
    return answer.next;
  };
  const view = Object.assign(Object.create(LogsView.prototype), {
    q, lp, fmt, src: FILE, sources: { files: [] }, sourcesFrom: null, reportType: 'session-all', reportOk: new Set(),
    plan: null, deviceKey: '{}',
    ctx: {
      api: { get },
      ui: { announce: noop, toast: (text) => toasts.push(text), setLive: noop, noteFixture: noop },
      store: { lastInventory: null, session: {} },
    },
    dom: { h: (_tag, _attrs, ...kids) => kids.flat().join(''), put: (el, ...kids) => { el.textContent = kids.at(-1); }, icon: () => '' },
    pressureEl: element(), stream: element(), scroller: { removeAttribute: noop, setAttribute: noop }, vis: (text) => text,
    zoneName: null, paused: false, idle: false, follow: true, readGen: 0, timers: {}, firstDone: false, interval: 5, meta: null,
    failed: null, notice: null, limited: null, hold: null, level: 'normal', lastRead: null, windowMax: 5000, seq: 0,
    bySeq: new Map(), seen: new Map(), hostCounts: new Map(), singleHost: null, denyReasons: new Set(), selectionKey: null,
    panelSeq: null, compact: true, showSelf: false, readAs: '', famOff: new Set(), famCounts: null,
    families: lp.FAMILIES, clockChecked: true, famIndex: new Map(lp.FAMILIES.map((f, i) => [f.id, i])),
    list: { setItems: noop, updateItems: noop, appended: noop, scrollToEnd: noop, recompute: noop, nudge: noop, anchor: noop, tops: [] },
  });
  for (const name of ['renderFoot', 'renderNotice', 'renderLive', 'renderAll', 'hideState', 'hideHover', 'measureRow',
    'checkHosts', 'renderSourceInfo', 'renderPlan', 'renderFollow', 'renderSub', 'refilter', 'clearSelection']) view[name] = noop;
  view.showState = (state) => states.push(state);
  view.fields = view.logFields();
  view.resetRows();
  view.applyQuery('', q.parse('', { view: 'logs' }), {});
  const at = (level, min) => ({
    ok: true, status: 200,
    data: { meta: { pressure: { level }, min_interval_s: min, suggested_interval_s: 5 }, log: { status: 'ok', lines: ['Dec 20 11:59:58 fw sshd[1]: hello'], cursor: 'c' } },
  });
  const flush = async (ms) => { t.mock.timers.tick(ms); for (let i = 0; i < 8; i += 1) await Promise.resolve(); };
  return { view, asked, toasts, states, answer, at, flush, line: view.pressureEl, dimmed: () => view.stream.on.has('is-held') };
}

test('Logs: a pressure 429 keeps the lines, dims them and reads the file again only after Retry-After', async (t) => {
  const x = logs(t);
  x.answer.next = x.at('normal', 1.5);
  await x.view.poll(true);
  const rows = x.view.rows.length;
  assert.equal(rows, 1);
  assert.equal(x.dimmed(), false);

  x.answer.next = refused();
  await x.flush(5000);
  assert.equal(x.asked.length, 2);
  assert.equal(x.view.rows.length, rows, 'the lines stay');
  assert.equal(x.dimmed(), true);
  assert.equal(x.line.hidden, false);
  assert.match(x.line.className, /is-bad/);
  assert.match(x.line.texts.at(-1), /very busy.*paused reading log files.*CLI: show log messages \| last 100$/);
  assert.equal(x.view.notice, null, 'not called another read of this session');
  assert.equal(x.view.failed, null, 'not a failure');

  // Nothing the operator does during the pause sends a read or drops the lines.
  x.view.refresh(true);
  assert.equal(x.view.rows.length, rows);
  assert.match(x.toasts.at(-1), /not read while the routing engine is very busy/);
  x.view.togglePause();
  x.view.togglePause();
  await x.flush(0);
  await x.flush(29000);
  assert.equal(x.asked.length, 2);

  // Recovery passes through elevated: the lines are bright again and the raised floor applies.
  x.answer.next = x.at('elevated', 10);
  await x.flush(1000);
  assert.equal(x.asked.length, 3);
  assert.equal(x.asked[2].at, 35000);
  assert.equal(x.asked[2].params.cursor, 'c', 'the tail goes on from its cursor');
  assert.equal(x.dimmed(), false);
  assert.match(x.line.texts.at(-1), /reads logs less often/);
  await x.flush(9000);
  assert.equal(x.asked.length, 3, 'not before the 10 s floor');
  x.answer.next = x.at('normal', 1.5);
  await x.flush(1000);
  assert.equal(x.asked.length, 4);
  assert.equal(x.line.hidden, true);
});

test('Logs: each level is announced once, not on every poll', async (t) => {
  const x = logs(t);
  x.answer.next = x.at('elevated', 10);
  await x.view.poll(true);
  for (let i = 0; i < 5; i += 1) await x.flush(10000);
  assert.equal(x.asked.length, 6);
  x.answer.next = refused();
  for (let i = 0; i < 4; i += 1) await x.flush(30000);
  assert.ok(x.asked.length >= 9);
  assert.equal(x.line.texts.length, 2, x.line.texts.join('\n'));
});

test('Logs: a first read refused for pressure says so, and a new query during the pause sends nothing', async (t) => {
  const x = logs(t);
  x.answer.next = refused();
  await x.view.poll(true);
  assert.equal(x.states.at(-1).status, 'pressure');
  assert.match(x.states.at(-1).message, /not reading log files/);
  x.view.restart();
  await x.flush(10);
  assert.equal(x.asked.length, 1);
  assert.equal(x.states.at(-1).status, 'pressure', 'not left at "Reading"');
  // Another source is not held: a report is still read at high.
  x.view.src = { id: 'report', kind: 'report', name: 'report', label: 'report' };
  x.answer.next = x.at('high', 15);
  x.view.restart();
  await x.flush(10);
  assert.deepEqual(x.asked.map((a) => a.params.source), ['file:messages', 'report']);
  assert.match(x.line.texts.at(-1), /This source is still read/);
  assert.equal(x.dimmed(), false);
});

test('Logs: sources refused for pressure are a pause, not a busy session, and are read again', async (t) => {
  const x = logs(t);
  const failed = [];
  x.view.sources = null;
  x.view.src = null;
  x.view.failSources = (state) => failed.push(state);
  x.answer.next = { ...refused(), data: { ...refused().data, error: 'The routing engine is very busy, so J-Wicket is not reading the log configuration for now.' } };
  await x.view.loadSources();
  assert.equal(failed[0].status, 'pressure');
  assert.match(failed[0].message, /log configuration/);
  assert.match(x.line.texts.at(-1), /CLI: show log <file> \| last 100/);
  await x.flush(29000);
  assert.equal(x.asked.length, 1);
  await x.flush(1000);
  assert.equal(x.asked.length, 2);
});

// ---- Overview ----------------------------------------------------------------------------------------

function overview(t) {
  t.mock.timers.enable({ apis: ['Date'], now: NOW });
  const asked = [];
  const planned = {};
  const answer = {};
  const kept = { sessions: { status: 'ok', rows: [{ id: 1 }] } };
  const view = Object.assign(Object.create(Overview.prototype), {
    ctx: {
      api: { get: async (path, params) => { asked.push({ path, params }); return answer.next; } },
      store: { scope: 'root', lastInventory: null },
      ui: { noteFixture: noop },
    },
    ctl: {}, dead: false, paused: true, timers: {}, summary: null, sess: kept, listAt: NOW - 60000, list429: 0, sum429: 0,
    listErr: null, level: 'normal', listPaused: false, denyPaused: false, loadEl: element(),
  });
  for (const name of ['renderTop', 'renderSessions', 'renderWarnings', 'renderLivePill', 'renderHealth', 'renderAges', 'applySummary']) view[name] = noop;
  view.schedule = (name, _fn, ms) => { planned[name] = ms; };
  return { view, asked, planned, answer, kept };
}

test('Overview: a refused background list keeps its rows, is no failure, and is asked for again in 120 s', async (t) => {
  const x = overview(t);
  x.answer.next = refused('elevated');
  await x.view.pollList(true);
  assert.deepEqual(x.asked[0], { path: '/api/sessions', params: { scope: 'root', view: 'overview' } });
  assert.equal(x.view.sess, x.kept);
  assert.equal(x.view.listPaused, true);
  assert.equal(x.view.listErr, null);
  assert.equal(x.view.retrying(), false);
  assert.equal(x.planned.list, 120000);
  assert.match(x.view.loadEl.texts.at(-1), /busy, so J-Wicket has paused the session list on this page/);
  // With nothing read yet it waits for the server's Retry-After instead.
  x.view.sess = null;
  await x.view.pollList(true);
  assert.equal(x.planned.list, 30000);
});

test('Overview: the health tile line follows the level of any reply and is announced once per level', async (t) => {
  const x = overview(t);
  const summary = (level) => ({ ok: true, status: 200, data: { meta: { pressure: { level } }, summary: { status: 'ok' } } });
  for (const level of ['normal', 'high', 'high', 'high', 'unknown', 'unknown', 'normal', 'normal']) {
    x.answer.next = summary(level);
    await x.view.pollSummary(true);
  }
  assert.deepEqual(x.view.loadEl.texts, [loadLine('high').text, loadLine('unknown').text, '']);
  assert.equal(x.view.loadEl.hidden, true);
});

// ---- wording -----------------------------------------------------------------------------------------

test('the lines name the load and what still works, never a cause, and each level has its own look', () => {
  for (const line of [loadLine, (level) => pressureLine(level, FILE), (level) => pressureLine(level, null)]) {
    assert.equal(line('normal'), null);
    assert.deepEqual(['elevated', 'high', 'unknown'].map((level) => line(level).kind), ['warn', 'bad', 'muted']);
    for (const level of ['elevated', 'high', 'unknown']) assert.doesNotMatch(line(level).text, /because of J-Wicket|caused/i);
    assert.match(line('high').text, /CLI: show /);
    // Load that cannot be read is never described as busy, nor as normal.
    assert.match(line('unknown').text, /^J-Wicket cannot read the routing engine's load on this device/);
  }
});
