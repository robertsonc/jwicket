// Tests for the "J-Wicket did not answer" state card (src/jwicket/static/js/dom.js, stateCard): the
// no-answer messages (api.js) end with the access checks of governance D27, so the card shows them
// once, from the message, and the default hint only when no message says them. A minimal fake
// document stands in for the browser. Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import * as dom from '../../src/jwicket/static/js/dom.js';
import { messages } from '../../src/jwicket/static/js/api.js';

class FakeNode {
  constructor(nodeType, data = '') {
    this.nodeType = nodeType;
    this.data = data;
    this.childNodes = [];
  }
  get textContent() {
    return this.nodeType === 3 ? this.data : this.childNodes.map((c) => c.textContent).join('');
  }
  set textContent(v) {
    this.childNodes = [new FakeNode(3, String(v))];
  }
  append(...nodes) {
    for (const n of nodes) this.childNodes.push(typeof n === 'string' ? new FakeNode(3, n) : n);
  }
}

class FakeElement extends FakeNode {
  constructor() {
    super(1);
    this.attributes = new Map();
    this.dataset = {};
    this.style = { setProperty: () => {} };
  }
  setAttribute(k, v) {
    this.attributes.set(k, String(v));
  }
  getAttribute(k) {
    return this.attributes.has(k) ? this.attributes.get(k) : null;
  }
  addEventListener() {}
  /** Every descendant element (depth first). */
  all() {
    return this.childNodes.flatMap((c) => (c instanceof FakeElement ? [c, ...c.all()] : []));
  }
}

const FAKE_DOCUMENT = {
  createElement: () => new FakeElement(),
  createElementNS: () => new FakeElement(),
  createTextNode: (data) => new FakeNode(3, String(data)),
};

/** The fake document for one test, then whatever was there before (other test files set their own
    when node runs them all in one process). */
function useFakeDocument(t) {
  const before = globalThis.document;
  globalThis.document = FAKE_DOCUMENT;
  t.after(() => {
    globalThis.document = before;
  });
}

const part = (card, cls) => card.all().find((e) => e.getAttribute('class') === cls) || null;
const count = (text, sub) => text.split(sub).length - 1;
const CHECK = 'jwicket-install status --host <device> --user <user>';

test('the offline hint is the advice every no-answer message ends with', () => {
  for (const text of [messages.NETWORK_ERROR, messages.NETWORK_ERROR_TWICE]) {
    assert.ok(text.endsWith(` ${dom.STATE_HINTS.offline}`), text);
  }
});

test('an offline card with a no-answer message says the checks once, in the message', (t) => {
  useFakeDocument(t);
  for (const message of [messages.NETWORK_ERROR, messages.NETWORK_ERROR_TWICE]) {
    const card = dom.stateCard({ status: 'offline', message });
    assert.equal(part(card, 'state-msg').textContent, message);
    assert.equal(part(card, 'state-hint'), null, 'the hint would repeat the message');
    assert.equal(count(card.textContent, CHECK), 1);
    assert.equal(count(card.textContent, 'management source filter'), 1);
  }
});

test('an offline card without such a message still shows the checks, as the hint', (t) => {
  useFakeDocument(t);
  for (const extra of [{}, { message: 'The connection was closed.' }]) {
    const card = dom.stateCard({ status: 'offline', ...extra });
    assert.equal(part(card, 'state-hint').textContent, dom.STATE_HINTS.offline);
    assert.equal(count(card.textContent, CHECK), 1);
  }
});

test('a hint the caller passes is shown even when the message says it; hint: null still hides it', (t) => {
  useFakeDocument(t);
  const message = `Reading failed. ${dom.STATE_HINTS.failed}`;
  assert.equal(part(dom.stateCard({ status: 'failed', message }), 'state-hint'), null);
  const passed = dom.stateCard({ status: 'failed', message, hint: dom.STATE_HINTS.failed });
  assert.equal(part(passed, 'state-hint').textContent, dom.STATE_HINTS.failed);
  assert.equal(part(dom.stateCard({ status: 'offline', hint: null }), 'state-hint'), null);
});
