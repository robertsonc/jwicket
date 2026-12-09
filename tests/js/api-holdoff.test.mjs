// Tests for src/jwicket/static/js/api.js: the 429 hold-off and pacing key of /api/sessions includes
// `rows` (Spec 004 5.8.3, AC-004-39, browser half), and the no-answer texts give the TLS access path's
// checks, not an SSH tunnel's (governance D27). fetch is stubbed; timers and Date are mocked, as in
// api.test.mjs. Each test imports a fresh copy of the module (a distinct URL), so module state never
// leaks. Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import * as dom from '../../src/jwicket/static/js/dom.js';

const START = Date.UTC(2026, 11, 9, 8, 0, 0);
let instance = 0;

function reply(status, body = {}, headers = {}) {
  const lower = Object.fromEntries(Object.entries(headers).map(([k, v]) => [k.toLowerCase(), String(v)]));
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: (k) => lower[String(k).toLowerCase()] ?? null },
    json: async () => body,
    blob: async () => ({ size: 1 }),
  };
}

/** A fresh api.js with mocked timers and a fetch that answers from `answer(call, index)`. */
async function setup(t, answer) {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: START });
  const calls = [];
  globalThis.fetch = (url, init) => {
    const call = { url, method: init.method, at: Date.now() };
    calls.push(call);
    return Promise.resolve().then(() => answer(call, calls.length - 1));
  };
  instance += 1;
  const api = await import(`../../src/jwicket/static/js/api.js?holdoff=${instance}`);
  t.after(() => {
    api.reset();
    delete globalThis.fetch;
  });
  return { api, calls };
}

async function flush(turns = 6) {
  for (let i = 0; i < turns; i += 1) await new Promise((resolve) => setImmediate(resolve));
}

async function advance(t, ms, step = 100) {
  await flush();
  for (let done = 0; done < ms; done += step) {
    t.mock.timers.tick(Math.min(step, ms - done));
    await flush();
  }
}

// The pressure refusal of Spec 004 5.8.3: the list is refused for P13 (30 s), the summary never is.
const PRESSURE = () => reply(429, { error: 'The device is busy; the session list waits.', reason: 'pressure', retry_after_s: 30 }, { 'Retry-After': '30' });
const isSummary = (call) => /[?&]rows=none(&|$)/.test(call.url);
const after = (call) => call.at - START;

test('a 429 on the session list leaves an immediate rows=none read unheld; the list stays held', async (t) => {
  const { api, calls } = await setup(t, (c, i) => (i === 0 ? PRESSURE() : reply(200, { summary: { active: 1 } })));
  const list = await api.get('/api/sessions', { scope: 'root', rows: 'list' });
  assert.equal(list.status, 429);
  assert.equal(list.retryAfter, 30);

  const summary = api.get('/api/sessions', { scope: 'root', rows: 'none' });
  await advance(t, 300);
  assert.equal((await summary).ok, true);
  assert.equal(calls.length, 2);
  assert.ok(isSummary(calls[1]));
  assert.ok(after(calls[1]) < 300, `the summary went out at once, not after the list's Retry-After or pacing: ${after(calls[1])} ms`);

  // The list, with rows=list or without rows (the server's default), is still held for its Retry-After.
  const again = api.get('/api/sessions', { scope: 'root' });
  await advance(t, 31000, 500);
  await again;
  assert.equal(calls.length, 3);
  assert.ok(!isSummary(calls[2]));
  assert.ok(after(calls[2]) >= 30000, `the list waited out Retry-After: ${after(calls[2])} ms`);
});

test('a 429 on rows=none leaves an immediate list read unheld; the summary stays held', async (t) => {
  const { api, calls } = await setup(t, (c, i) => (i === 0 ? reply(429, { error: 'Reading too often.', reason: 'rate', retry_after_s: 5 }, { 'Retry-After': '5' }) : reply(200, {})));
  const summary = await api.get('/api/sessions', { scope: 'root', rows: 'none' });
  assert.equal(summary.status, 429);

  const list = api.get('/api/sessions', { scope: 'root' });
  await advance(t, 300);
  assert.equal((await list).ok, true);
  assert.equal(calls.length, 2);
  assert.ok(!isSummary(calls[1]));
  assert.ok(after(calls[1]) < 300, `the list went out at once: ${after(calls[1])} ms`);

  // URLSearchParams take the same key as a plain object.
  const again = api.get('/api/sessions', new URLSearchParams({ scope: 'root', rows: 'none' }));
  await advance(t, 6000);
  await again;
  assert.equal(calls.length, 3);
  assert.ok(isSummary(calls[2]));
  assert.ok(after(calls[2]) >= 5000, `the summary waited out Retry-After: ${after(calls[2])} ms`);
});

test('pacing is per rows mode too: a list and a summary read go out together, each paced on its own', async (t) => {
  const { api, calls } = await setup(t, () => reply(200, {}));
  const reads = [
    api.get('/api/sessions', { scope: 'root' }),
    api.get('/api/sessions', { scope: 'root', rows: 'none' }),
    api.get('/api/sessions', { scope: 'root', rows: 'list' }),
    api.get('/api/sessions', { scope: 'root', rows: 'none' }),
  ];
  await advance(t, 2500);
  await Promise.all(reads);
  const lists = calls.filter((c) => !isSummary(c)).map(after);
  const summaries = calls.filter(isSummary).map(after);
  assert.equal(lists.length, 2);
  assert.equal(summaries.length, 2);
  assert.ok(lists[0] < 100 && summaries[0] < 100, `the first of each went out at once: ${lists[0]}, ${summaries[0]}`);
  assert.ok(lists[1] - lists[0] >= 1600, `lists paced: ${lists}`);
  assert.ok(summaries[1] - summaries[0] >= 1600, `summaries paced: ${summaries}`);
});

test('rows is part of the key for /api/sessions only', async (t) => {
  const { api, calls } = await setup(t, (c, i) => (i === 0 ? reply(429, { error: 'Reading too often.', reason: 'rate', retry_after_s: 5 }, { 'Retry-After': '5' }) : reply(200, {})));
  await api.get('/api/logs', { source: 'file:messages' });
  const other = api.get('/api/logs', { source: 'file:messages', rows: 'none' });
  await advance(t, 6000);
  await other;
  assert.equal(calls.length, 2);
  assert.ok(after(calls[1]) >= 5000, 'a stray rows parameter does not split another endpoint\'s hold-off');
});

// ---- the no-answer texts (D27: TLS on the management address is the only access path) --------------

const REACH =
  'Check that this computer reaches <management address>:<port> over HTTPS (the address of this page) and that the management source filter admits it on TCP 9443, or the port J-Wicket was installed on. An administrator can run jwicket-install status --host <device> --user <user> to see whether J-Wicket is running.';

test('no answer: the texts name the TLS path, the source filter and jwicket-install status, never a tunnel', async (t) => {
  const { api } = await setup(t, () => {
    throw new TypeError('fetch failed');
  });
  assert.equal(api.messages.NETWORK_ERROR, `J-Wicket did not answer. ${REACH}`);
  assert.equal(api.messages.NETWORK_ERROR_TWICE, `J-Wicket did not answer twice in a row. It may be busy (too many open connections) or not running. ${REACH}`);
  assert.equal(
    dom.STATE_HINTS.offline,
    'From this computer, check that <management address>:<port> is reachable over HTTPS and that the management source filter admits the J-Wicket port (TCP 9443 by default). An administrator can run jwicket-install status --host <device> --user <user>.',
  );
  for (const text of [api.messages.NETWORK_ERROR, api.messages.NETWORK_ERROR_TWICE, dom.STATE_HINTS.offline]) {
    assert.doesNotMatch(text, /\btunnel\b|\bSSH\b/i);
    assert.doesNotMatch(text, /https?:\/\//, 'static files hold no URL');
  }
  const p = api.get('/api/session');
  await advance(t, 3000);
  const res = await p;
  assert.equal(res.status, 0);
  assert.equal(res.data.error, api.messages.NETWORK_ERROR_TWICE);
});
