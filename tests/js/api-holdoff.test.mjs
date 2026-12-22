// Tests for src/jwicket/static/js/api.js: the 429 hold-off key of /api/sessions includes `rows` while
// pacing stays per endpoint (Spec 004 5.8.3, AC-004-39, browser half), and the no-answer texts give
// the TLS access path's checks, not an SSH tunnel's (governance D27). fetch is stubbed; timers and
// Date are mocked, as in api.test.mjs. Each test imports a fresh copy of the module (a distinct URL),
// so module state never leaks. Run: node --test tests/js/*.test.mjs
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
    text: async () => JSON.stringify(body),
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

test('a 429 on the session list does not hold back a rows=none read; the list stays held', async (t) => {
  const { api, calls } = await setup(t, (c, i) => (i === 0 ? PRESSURE() : reply(200, { summary: { active: 1 } })));
  const list = await api.get('/api/sessions', { scope: 'root', rows: 'list' });
  assert.equal(list.status, 429);
  assert.equal(list.retryAfter, 30);

  // The summary waits only for the endpoint's pacing gap after the list read was sent, not for the
  // list's 30 s Retry-After.
  const summary = api.get('/api/sessions', { scope: 'root', rows: 'none' });
  await advance(t, 2000);
  assert.equal((await summary).ok, true);
  assert.equal(calls.length, 2);
  assert.ok(isSummary(calls[1]));
  assert.ok(after(calls[1]) >= 1600 && after(calls[1]) < 2000, `the summary went out after the pacing gap only: ${after(calls[1])} ms`);

  // The list, with rows=list or without rows (the server's default), is still held for its Retry-After.
  const again = api.get('/api/sessions', { scope: 'root' });
  await advance(t, 31000, 500);
  await again;
  assert.equal(calls.length, 3);
  assert.ok(!isSummary(calls[2]));
  assert.ok(after(calls[2]) >= 30000, `the list waited out Retry-After: ${after(calls[2])} ms`);
});

test('a 429 on rows=none does not hold back a list read; the summary stays held', async (t) => {
  const { api, calls } = await setup(t, (c, i) => (i === 0 ? reply(429, { error: 'Reading too often.', reason: 'rate', retry_after_s: 5 }, { 'Retry-After': '5' }) : reply(200, {})));
  const summary = await api.get('/api/sessions', { scope: 'root', rows: 'none' });
  assert.equal(summary.status, 429);

  const list = api.get('/api/sessions', { scope: 'root' });
  await advance(t, 2000);
  assert.equal((await list).ok, true);
  assert.equal(calls.length, 2);
  assert.ok(!isSummary(calls[1]));
  assert.ok(after(calls[1]) >= 1600 && after(calls[1]) < 2000, `the list went out after the pacing gap only: ${after(calls[1])} ms`);

  // URLSearchParams take the same key as a plain object.
  const again = api.get('/api/sessions', new URLSearchParams({ scope: 'root', rows: 'none' }));
  await advance(t, 6000);
  await again;
  assert.equal(calls.length, 3);
  assert.ok(isSummary(calls[2]));
  assert.ok(after(calls[2]) >= 5000, `the summary waited out Retry-After: ${after(calls[2])} ms`);
});

test('pacing is not split by rows: the Overview start sends at most two reads at once', async (t) => {
  // overview.js start(): the summary, the list and health in the same tick. The server runs at most two
  // read routes at once for an account (api.py, MAX_ACCOUNT_READS) and answers a third 429 "busy".
  const { api, calls } = await setup(t, () => reply(200, {}));
  const reads = [
    api.get('/api/sessions', { scope: 'root', rows: 'none' }),
    api.get('/api/sessions', { scope: 'root' }),
    api.get('/api/health'),
  ];
  await advance(t, 2500);
  await Promise.all(reads);
  assert.equal(calls.length, 3);
  const summaryAt = after(calls.find(isSummary));
  const listAt = after(calls.find((c) => c.url.startsWith('/api/sessions') && !isSummary(c)));
  const healthAt = after(calls.find((c) => c.url.startsWith('/api/health')));
  assert.ok(summaryAt < 100 && healthAt < 100, `the summary and health went out at once: ${summaryAt}, ${healthAt}`);
  assert.ok(listAt >= 1600, `the list read was paced behind the summary read: ${listAt} ms`);

  // A list read and a summary read made in the same tick, in either order, are paced 1.6 s apart.
  const more = [api.get('/api/sessions', { scope: 'root', rows: 'list' }), api.get('/api/sessions', { scope: 'root', rows: 'none' })];
  await advance(t, 4000);
  await Promise.all(more);
  const [a, b] = calls.slice(3).map(after);
  assert.ok(b - a >= 1600, `paced: ${a}, ${b}`);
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
  // The state card's default hint is the same advice; the card shows it once (state-offline.test.mjs).
  assert.equal(dom.STATE_HINTS.offline, REACH);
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

for (const mode of ['pacing', 'Retry-After', 'network retry']) {
  test(`UI-004-04: hiding during ${mode} defers the queued read until visible`, async (t) => {
    const { api, calls } = await setup(t, (_, i) => {
      if (!i && mode === 'Retry-After') return PRESSURE();
      if (!i && mode === 'network retry') throw new Error('offline');
      return reply(200);
    });
    const tab = new EventTarget();
    globalThis.document = tab;
    t.after(() => { delete globalThis.document; });
    tab.visibilityState = 'visible';
    if (mode !== 'network retry') await api.get('/api/sessions');
    const pending = api.get('/api/sessions');
    await advance(t, 500);
    tab.visibilityState = 'hidden';
    await advance(t, 31000, 500);
    assert.equal(calls.length, 1);
    tab.visibilityState = 'visible';
    tab.dispatchEvent(new Event('visibilitychange'));
    assert.ok((await pending).ok);
    assert.equal(calls.length, 2);
  });
}

test('a pressure 429 on the Overview list holds only that list, not the list of the Sessions view', async (t) => {
  // Above "normal" the server refuses view=overview but still lists for the Sessions view (Spec 004 5.8.3).
  const { api, calls } = await setup(t, (c, i) => (i === 0 ? PRESSURE() : reply(200, {})));
  assert.equal((await api.get('/api/sessions', { scope: 'root', view: 'overview' })).reason, 'pressure');
  const list = api.get('/api/sessions', { scope: 'root' });
  await advance(t, 2000);
  assert.equal((await list).ok, true);
  assert.ok(after(calls[1]) < 2000, `the Sessions list waited for pacing only: ${after(calls[1])} ms`);
  const again = api.get('/api/sessions', { scope: 'root', view: 'overview' });
  await advance(t, 31000, 500);
  await again;
  assert.ok(after(calls[2]) >= 30000, `the Overview list waited out Retry-After: ${after(calls[2])} ms`);
});

test('a busy 429 on the Overview list holds the Sessions list too: it is the same device session', async (t) => {
  const { api, calls } = await setup(t, (c, i) => (i === 0 ? reply(429, { reason: 'busy', retry_after_s: 5 }, { 'Retry-After': '5' }) : reply(200, {})));
  await api.get('/api/sessions', { scope: 'root', view: 'overview' });
  const list = api.get('/api/sessions', { scope: 'root' });
  await advance(t, 6000);
  await list;
  assert.ok(after(calls[1]) >= 5000, `${after(calls[1])} ms`);
});

test('noWait: a read held by a pressure 429 gets that refusal at once, unsent; other holds still wait', async (t) => {
  const { api, calls } = await setup(t, (c, i) => (i === 0 ? PRESSURE() : i === 1 ? reply(429, { reason: 'busy', retry_after_s: 2 }, { 'Retry-After': '2' }) : reply(200, {})));
  const params = { source: 'file:messages' };
  // Not retried inside the call either: the view has to say "paused", not "reading".
  assert.equal((await api.get('/api/logs', params, { noWait: true, retry429: { maxWaitMs: 60000 } })).status, 429);
  await advance(t, 10000, 500);
  const held = await api.get('/api/logs', params, { noWait: true });
  assert.deepEqual([held.ok, held.status, held.reason, held.retryAfter], [false, 429, 'pressure', 20]);
  assert.match(held.data.error, /device is busy/);
  assert.equal(calls.length, 1, 'nothing was sent');
  await advance(t, 20000, 500);
  assert.equal((await api.get('/api/logs', params, { noWait: true })).reason, 'busy');
  const after429 = api.get('/api/logs', params, { noWait: true });
  await advance(t, 2500);
  assert.equal((await after429).ok, true);
  assert.ok(after(calls[2]) - after(calls[1]) >= 2000, 'a busy 429 is waited out as before');
});
