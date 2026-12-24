import test from 'node:test';
import assert from 'node:assert/strict';
import { SessionsView } from '../../src/jwicket/static/js/views/sessions.js';
import * as fmt from '../../src/jwicket/static/js/format.js';

const noop = () => {};

function node(tag = 'div', attrs = {}, ...kids) {
  const el = {
    tag,
    attrs: attrs || {},
    children: [],
    append(...xs) { this.children.push(...xs); },
    click() {},
    remove() {},
  };
  el.append(...kids);
  return el;
}

function captureDownloads(t) {
  let last = null;
  t.mock.method(URL, 'createObjectURL', (blob) => { last = blob; return 'blob:test'; });
  t.mock.method(URL, 'revokeObjectURL', noop);
  const prevDoc = globalThis.document;
  globalThis.document = { body: { append: noop } };
  t.after(() => {
    if (prevDoc === undefined) delete globalThis.document;
    else globalThis.document = prevDoc;
  });
  return async () => {
    assert.ok(last, 'expected an export blob');
    const text = await last.text();
    last = null;
    return text;
  };
}

function makeView(tableRows, { status = 'ok' } = {}) {
  const toasts = [];
  const keyed = tableRows.filter((r) => r && r.id !== null && r.id !== undefined).map((r) => ({
    ...r,
    extra: r.extra || {},
  }));
  const view = Object.assign(Object.create(SessionsView.prototype), {
    ctx: {
      store: { lastInventory: { device: { status: 'ok', hostname: 'srx-1', model: 'srx4100', version: '25.2R1' } }, session: { user: 'ops' } },
      ui: { toast: (msg) => toasts.push(msg) },
      dom: { icon: noop, put: noop, vis: (text) => text },
    },
    fmt,
    h: node,
    P: String,
    q: { toQueryString: () => '' },
    goodText: '',
    plan: null,
    sort: 'dur',
    limit: 500,
    showBackups: false,
    backupCount: 0,
    rows: keyed,
    listedCount: keyed.length,
    payload: {
      meta: { read_at: '2026-12-24T12:00:00Z', read_as: { user: 'ops' }, device_filters: {} },
      sessions: { status, rows: tableRows, truncated: false },
    },
    sigs: {},
    notices: {},
  });
  return { view, toasts };
}

test('Sessions CSV and JSON exports report listed rows without a session identifier (#193)', async (t) => {
  const readBlob = captureDownloads(t);
  const { view, toasts } = makeView([
    { id: '1', session_id: '1', policy: 'allow-web', in: { src: '192.0.2.1', dst: '198.51.100.1', proto: 'tcp' }, out: {} },
    { id: null, session_id: null, policy: 'allow-web', in: { src: '192.0.2.2', dst: '198.51.100.2', proto: 'tcp' }, out: {} },
    { id: undefined, session_id: null, policy: 'allow-web', in: { src: '192.0.2.3', dst: '198.51.100.3', proto: 'tcp' }, out: {} },
  ]);

  view.exportAs('json');
  const jsonOut = JSON.parse(await readBlob());
  assert.equal(jsonOut.sessions.length, 1);
  assert.equal(jsonOut.stamp.rows_without_id, 2);

  view.exportAs('csv');
  const csvOut = await readBlob();
  const title = csvOut.split('\r\n')[0];
  assert.match(title, /2 listed rows without a session identifier omitted/);
  assert.match(toasts[0], /2 listed rows without a session identifier were omitted/);
  assert.match(toasts[1], /2 listed rows without a session identifier were omitted/);
});

test('Sessions CSV and JSON exports use singular wording for 1 row without an identifier (#193)', async (t) => {
  const readBlob = captureDownloads(t);
  const { view, toasts } = makeView([
    { id: null, session_id: null, policy: 'allow-web', in: {}, out: {} },
  ]);

  view.exportAs('json');
  const jsonOut = JSON.parse(await readBlob());
  assert.equal(jsonOut.sessions.length, 0);
  assert.equal(jsonOut.stamp.rows_without_id, 1);

  view.exportAs('csv');
  const csvOut = await readBlob();
  const title = csvOut.split('\r\n')[0];
  assert.match(title, /1 listed row without a session identifier omitted/);
  assert.match(toasts[0], /1 listed row without a session identifier was omitted/);
});

test('Sessions CSV and JSON exports show nothing about missing identifiers when count is zero (#193)', async (t) => {
  const readBlob = captureDownloads(t);
  const { view, toasts } = makeView([
    { id: '1', session_id: '1', policy: 'allow-web', in: { src: '192.0.2.1', dst: '198.51.100.1', proto: 'tcp' }, out: {} },
  ]);

  view.exportAs('json');
  const jsonOut = JSON.parse(await readBlob());
  assert.equal('rows_without_id' in jsonOut.stamp, false);

  view.exportAs('csv');
  const csvOut = await readBlob();
  const title = csvOut.split('\r\n')[0];
  assert.doesNotMatch(title, /without a session identifier/i);
  assert.doesNotMatch(toasts[0], /without a session identifier/i);
  assert.doesNotMatch(toasts[1], /without a session identifier/i);
});

test('Sessions exports ignore rows when the table status is not ok (#193)', async (t) => {
  const readBlob = captureDownloads(t);
  const { view } = makeView([{ id: null, session_id: null }], { status: 'failed' });

  view.exportAs('json');
  const jsonOut = JSON.parse(await readBlob());
  assert.equal('rows_without_id' in jsonOut.stamp, false);

  view.exportAs('csv');
  const csvOut = await readBlob();
  assert.doesNotMatch(csvOut.split('\r\n')[0], /without a session identifier/i);
});
