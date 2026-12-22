// Unit tests for the CSRF token in src/jwicket/static/js/api.js (architecture section 15, gap 8): every
// request carries X-CSRF-Token once the token is known, GETs, downloads and the keep-alive included,
// and a GET refused 403 "csrf" reads /api/session once and is sent once more with the token it gives.
// fetch is stubbed; timers and Date are mocked; each test imports a fresh copy of the module.
// Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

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

async function setup(t, answer = () => reply(200, {})) {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: START });
  const calls = [];
  globalThis.fetch = (url, init) => {
    const call = { url, method: init.method, headers: { ...init.headers } };
    calls.push(call);
    return Promise.resolve().then(() => answer(call, calls.length - 1));
  };
  instance += 1;
  const api = await import(`../../src/jwicket/static/js/api.js?csrf=${instance}`);
  t.after(() => {
    api.reset();
    delete globalThis.fetch;
    delete globalThis.document;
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

test('a download keeps the longest file name an export can have, markers included (#148)', async (t) => {
  const name = `jwicket-fixture-${'h'.repeat(40)}-tenant_${'x'.repeat(63)}-20261222T015719Z-no-security-section.json`;
  assert.equal(name.length, 169);
  const { api } = await setup(t, () => reply(200, {}, { 'Content-Disposition': `attachment; filename="${name}"` }));
  const res = await api.download('/api/export', { scope: 'root', format: 'json' });
  assert.equal(res.filename, name);
});

const token = (call) => call.headers['X-CSRF-Token'];
const REFUSED = { error: 'missing or wrong CSRF token', reason: 'csrf' };

/** A server whose session token is `current.value`: signed-in routes need it, /api/session gives it. */
function server(current, extra = () => null) {
  return (call, i) => {
    const special = extra(call, i);
    if (special) return special;
    if (call.url === '/api/session') return reply(200, { authenticated: true, user: 'admin', csrf: current.value });
    return token(call) === current.value ? reply(200, { meta: {} }) : reply(403, REFUSED);
  };
}

test('every request carries the token once it is known: get, download, post; none before or after reset()', async (t) => {
  const { api, calls } = await setup(t);
  await api.get('/api/session');
  assert.equal(token(calls[0]), undefined, 'no token before the shell knows one');
  api.setCsrf('tok-1');
  await api.get('/api/health');
  await api.get('/api/session');
  await api.download('/api/export', { scope: 'root', format: 'csv' });
  await api.post('/api/logout', {});
  assert.deepEqual(calls.slice(1).map((c) => [c.method, c.url.split('?')[0], token(c)]), [
    ['GET', '/api/health', 'tok-1'],
    ['GET', '/api/session', 'tok-1'],
    ['GET', '/api/export', 'tok-1'],
    ['POST', '/api/logout', 'tok-1'],
  ]);
  api.reset();
  await api.get('/api/session');
  assert.equal(token(calls[5]), undefined, 'reset() forgets the token');
});

test('the keep-alive carries the token, so the server counts it as activity', async (t) => {
  const { api, calls } = await setup(t, () => reply(200, { authenticated: true }));
  api.setCsrf('tok-1');
  await api.get('/api/health'); // reports the page-load input
  api.noteActivity();
  await advance(t, 61000, 1000);
  const keepAlive = calls.filter((c) => c.url === '/api/session');
  assert.equal(keepAlive.length, 1);
  assert.equal(token(keepAlive[0]), 'tok-1');
  assert.equal(keepAlive[0].headers['X-JWicket-Background'], undefined, 'and is foreground');
});

test('a GET refused 403 "csrf" reads /api/session once and is sent once more with its token', async (t) => {
  const current = { value: 'tok-new' };
  const { api, calls } = await setup(t, server(current));
  api.setCsrf('tok-old');
  const res = await api.get('/api/health');
  assert.equal(res.status, 200);
  assert.deepEqual(calls.map((c) => [c.url, token(c)]), [
    ['/api/health', 'tok-old'],
    ['/api/session', 'tok-old'],
    ['/api/health', 'tok-new'],
  ]);
  await api.get('/api/health');
  assert.equal(token(calls[3]), 'tok-new', 'later calls use the new token');
  assert.equal(calls.length, 4);
});

test('a second 403 "csrf" is returned as it is: one re-read per call, no loop', async (t) => {
  const { api, calls } = await setup(t, (c) => (c.url === '/api/session' ? reply(200, { authenticated: true, csrf: 'tok-2' }) : reply(403, REFUSED)));
  api.setCsrf('tok-1');
  const res = await api.get('/api/health');
  assert.equal(res.status, 403);
  assert.equal(res.reason, 'csrf');
  assert.deepEqual(calls.map((c) => c.url), ['/api/health', '/api/session', '/api/health']);
});

test('concurrent calls refused 403 "csrf" share one /api/session read', async (t) => {
  const current = { value: 'tok-new' };
  const { api, calls } = await setup(t, server(current));
  api.setCsrf('tok-old');
  const all = Promise.all([api.get('/api/health'), api.get('/api/logs/sources'), api.get('/api/sessions')]);
  await advance(t, 2000); // the sessions endpoint's 1.6 s pacing applies to its second send
  const results = await all;
  assert.deepEqual(results.map((r) => r.status), [200, 200, 200]);
  assert.equal(calls.filter((c) => c.url === '/api/session').length, 1);
  assert.deepEqual(calls.filter((c) => c.url !== '/api/session').map(token).sort(), ['tok-new', 'tok-new', 'tok-new', 'tok-old', 'tok-old', 'tok-old']);
});

test('download(): a 403 "csrf" is retried the same way, and only the 200 body becomes the file', async (t) => {
  const current = { value: 'tok-new' };
  const { api, calls } = await setup(t, server(current));
  api.setCsrf('tok-old');
  const p = api.download('/api/export', { scope: 'root', format: 'csv' });
  await advance(t, 3000); // the export endpoint's 2.1 s pacing applies to the second send too
  const res = await p;
  assert.equal(res.ok, true);
  assert.ok(res.blob);
  assert.deepEqual(calls.map((c) => [c.url.split('?')[0], token(c)]), [
    ['/api/export', 'tok-old'],
    ['/api/session', 'tok-old'],
    ['/api/export', 'tok-new'],
  ]);
});

test('a POST refused 403 "csrf" is left to its caller', async (t) => {
  const { api, calls } = await setup(t, () => reply(403, REFUSED));
  api.setCsrf('tok-old');
  const res = await api.post('/api/logout', {});
  assert.equal(res.status, 403);
  assert.equal(res.reason, 'csrf');
  assert.equal(calls.length, 1);
});

test('when the re-read says the session ended, the GET goes out again and its 401 reaches the shell', async (t) => {
  const { api, calls } = await setup(t, (c, i) => {
    if (c.url === '/api/session') return reply(200, { authenticated: false, ended: { reason: 'signed-out' } });
    return i === 0 ? reply(403, REFUSED) : reply(401, { error: 'You signed out in another tab or window.', reason: 'signed-out' });
  });
  const seen = [];
  api.onUnauthorized((data, path) => seen.push([data.reason, path]));
  api.setCsrf('tok-old');
  const res = await api.get('/api/health');
  assert.equal(res.status, 401);
  assert.deepEqual(seen, [['signed-out', '/api/health']]);
  assert.equal(calls.length, 3);
  assert.equal(token(calls[2]), 'tok-old', 'no token was taken from a signed-out answer');
});

test('when the re-read fails, the 403 is returned and nothing is sent again', async (t) => {
  const { api, calls } = await setup(t, (c) => (c.url === '/api/session' ? reply(500, { error: 'internal error' }) : reply(403, REFUSED)));
  api.setCsrf('tok-old');
  const res = await api.get('/api/health');
  assert.equal(res.status, 403);
  assert.equal(res.reason, 'csrf');
  assert.deepEqual(calls.map((c) => c.url), ['/api/health', '/api/session']);
});

test('reset() (sign-out) while the re-read runs: the call resolves aborted and is not sent again', async (t) => {
  let release = null;
  const { api, calls } = await setup(t, (c, i) => {
    if (c.url !== '/api/session') return reply(403, REFUSED);
    if (i > 1) return reply(200, { authenticated: false });
    return new Promise((resolve) => {
      release = () => resolve(reply(200, { authenticated: true, csrf: 'tok-new' }));
    });
  });
  api.setCsrf('tok-old');
  const p = api.get('/api/health');
  await flush();
  assert.equal(typeof release, 'function', 'the re-read is in flight');
  api.reset();
  release();
  const res = await p;
  assert.equal(res.aborted, true);
  assert.deepEqual(calls.map((c) => c.url), ['/api/health', '/api/session']);
  await api.get('/api/session');
  assert.equal(token(calls[2]), undefined, 'the re-read did not bring a token back after reset()');
});

/** /api/session gives `tokens[i]` on its i-th read (the last one after that); other routes answer 200. */
function sessionTokens(...tokens) {
  let reads = 0;
  return (call) => {
    if (call.url !== '/api/session') return reply(200, { meta: {} });
    const csrf = tokens[Math.min(reads, tokens.length - 1)];
    reads += 1;
    return reply(200, { authenticated: true, user: 'admin', csrf });
  };
}

test('a keep-alive sent with a stale token takes the token /api/session gives and goes out once more', async (t) => {
  // Another tab of this browser signed in since: the server answers the keep-alive, but without the
  // session's token it does not count it as activity.
  const { api, calls } = await setup(t, sessionTokens('tok-new'));
  api.setCsrf('tok-old');
  await api.get('/api/health'); // reports the page-load input
  api.noteActivity();
  await advance(t, 61000, 1000);
  const keepAlive = calls.filter((c) => c.url === '/api/session');
  assert.deepEqual(keepAlive.map((c) => [token(c), c.headers['X-JWicket-Background']]), [
    ['tok-old', undefined],
    ['tok-new', undefined],
  ], 'both foreground, the second with the new token');
  await api.get('/api/health');
  assert.equal(token(calls[calls.length - 1]), 'tok-new', 'later calls use the new token');
});

test('a keep-alive goes out once when its token is current, and at most twice when it is not', async (t) => {
  const { api, calls } = await setup(t, sessionTokens('tok-1', 'tok-2', 'tok-3'));
  api.setCsrf('tok-1');
  await api.get('/api/health');
  api.noteActivity();
  await advance(t, 61000, 1000);
  assert.deepEqual(calls.filter((c) => c.url === '/api/session').map(token), ['tok-1'], 'the current token: one keep-alive');
  api.noteActivity();
  await advance(t, 61000, 1000);
  assert.deepEqual(calls.filter((c) => c.url === '/api/session').map(token), ['tok-1', 'tok-1', 'tok-2'],
    'a stale token: one more keep-alive, and no third even though its answer names yet another token');
});

test('a keep-alive answered after reset() (sign-out) takes no token and is not sent again', async (t) => {
  let release = null;
  const { api, calls } = await setup(t, (c) => {
    if (c.url !== '/api/session') return reply(200, { meta: {} });
    if (release) return reply(200, { authenticated: false });
    return new Promise((resolve) => {
      release = () => resolve(reply(200, { authenticated: true, csrf: 'tok-new' }));
    });
  });
  api.setCsrf('tok-old');
  await api.get('/api/health');
  api.noteActivity();
  await advance(t, 61000, 1000);
  assert.equal(typeof release, 'function', 'the keep-alive is in flight');
  api.reset();
  release();
  await flush();
  assert.equal(calls.filter((c) => c.url === '/api/session').length, 1);
  await api.get('/api/session');
  assert.equal(token(calls[calls.length - 1]), undefined, 'the answer did not bring a token back after reset()');
});

test('a keep-alive that finds the session ended still tells the shell, and is not sent again', async (t) => {
  const { api, calls } = await setup(t, (c) => (c.url === '/api/session' ? reply(200, { authenticated: false, ended: { reason: 'idle', at: '2026-12-09T08:01:00Z' } }) : reply(200, { meta: {} })));
  const seen = [];
  api.onUnauthorized((data, path) => seen.push([data.reason, data.at, path]));
  api.setCsrf('tok-1');
  await api.get('/api/health');
  api.noteActivity();
  await advance(t, 61000, 1000);
  assert.deepEqual(seen, [['idle', '2026-12-09T08:01:00Z', '/api/session']]);
  assert.equal(calls.filter((c) => c.url === '/api/session').length, 1);
});
