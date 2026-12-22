// Tests for views/policies.js helpers against the UI-19 contract: CRT-14 (no CLI command for a name with
// a line break or control character) and POL-UI-06 (markNodes is badge-aware and builds nodes only
// through the `h` it is given, so it runs without a DOM). Owned by SHARED (tests/js/**); the helpers are
// POLICIES_OBJECTS'. Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import * as pol from '../../src/jwicket/static/js/views/policies.js';
import * as query from '../../src/jwicket/static/js/query.js';

const ch = (cp) => String.fromCodePoint(cp);
const LS = ch(0x2028);
const ZWSP = ch(0x200b);
const RLO = ch(0x202e);

/** A stand-in for dom.h that records what it builds; there is no document in this test. */
function fakeH(tag, attrs, ...children) {
  const isAttrs = attrs && typeof attrs === 'object' && !Array.isArray(attrs) && !attrs.fake;
  const kids = (isAttrs ? children : [attrs, ...children]).flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false);
  return { fake: true, tag, attrs: isAttrs ? attrs : {}, children: kids };
}
const classOf = (n) => {
  const c = n && n.attrs ? n.attrs.class : '';
  return Array.isArray(c) ? c.filter(Boolean).join(' ') : String(c || '');
};
const walk = (nodes) => nodes.flatMap((n) => (n && n.fake ? [n, ...walk(n.children)] : []));
const textOf = (nodes) => nodes.map((n) => (n && n.fake ? textOf(n.children) : String(n))).join('');

test('cliWord: no command for a word with a line break or control character (CRT-14)', () => {
  assert.equal(pol.cliWord('a\nb'), null);
  assert.equal(pol.cliWord(`a${LS}b`), null);
  assert.equal(pol.cliWord('a\tb'), null);
  assert.equal(pol.cliWord(`a${ch(0x85)}b`), null);
  // Format characters are copied exactly (quoted), so the command names the same object.
  const quoted = pol.cliWord(`web${ZWSP}proxy`);
  assert.notEqual(quoted, null);
  assert.ok(quoted.startsWith('"') && quoted.endsWith('"'), quoted);
  assert.ok(quoted.includes(ZWSP));
  assert.equal(pol.cliWord('allow-web'), 'allow-web');
  assert.equal(pol.cliWord('two words'), '"two words"');
});

test('markNodes marks terms and badges controls, only through the given h (POL-UI-06)', () => {
  const out = pol.markNodes(fakeH, `x${RLO}y`, ['x']);
  assert.ok(Array.isArray(out));
  const nodes = walk(out);
  assert.ok(nodes.some((n) => n.tag === 'mark'), 'a mark node');
  const badge = nodes.find((n) => classOf(n).split(/\s+/).includes('ctl-badge'));
  assert.ok(badge, 'a ctl-badge node');
  assert.equal(textOf([badge]), 'U+202E');
  assert.equal(textOf(out).includes(RLO), false, 'the control is shown, not applied');
  // No term, no control: the text as it is.
  assert.equal(textOf(pol.markNodes(fakeH, 'allow-web', [])), 'allow-web');
});

test('UI-001-13: distinguish hidden security configuration from an empty policy list', () => {
  const ctx = { dom: { h: fakeH, stateCard: state => state } };
  const scope = { policies: { status: 'ok', rows: [] } };
  const snap = { config: { status: 'ok' }, scope };
  assert.equal(pol.policyState(ctx, snap), null); // older snapshot
  scope.security_present = true;
  assert.equal(pol.policyState(ctx, snap), null);
  scope.security_present = false;
  const card = pol.policyState(ctx, snap);
  assert.equal(card.status, 'info');
  assert.match(card.message, /login class/);
  assert.match(card.hint, /cannot verify/);
  scope.policies = { status: 'unsupported', message: 'Policy read unavailable' };
  assert.equal(pol.policyState(ctx, snap).message, 'Policy read unavailable');
  snap.config = { status: 'denied', message: 'Read denied' };
  assert.equal(pol.policyState(ctx, snap).status, 'denied');
});

test('object provenance distinguishes the primary group from contributing groups (UI-001-05)', () => {
  const badges = pol.provBadges(fakeH, { group: 'base', groups: ['base', 'child', 'child'], inherited: ['name'] });
  assert.deepEqual(badges.map((badge) => textOf([badge])), ['group base', 'contributing groups child', 'inherits name']);
  const onlyParts = pol.provBadges(fakeH, { groups: ['part' + RLO + 'A'] });
  assert.equal(textOf(onlyParts), 'contributing groups partU+202EA');
  assert.equal(textOf(pol.provBadges(fakeH, {})), 'direct');
});

const pairs = [
  { from: 'trust', to: 'dmz', idxs: [0, 1] },
  { from: 'dmz', to: 'trust', idxs: [2] },
];
const rows = [
  { seq: 1 }, { seq: 2, inactive: true }, { seq: 1 },
  { seq: 1, from: [], to: [] },
  { seq: 2, from: ['dmz'], to: ['trust'], inactive: true },
  { seq: 3, from: ['outside'], to: [] },
];
const globals = [3, 4, 5];

test('UI-001-03: local then applicable global rules in sequence, one inventory count per rule', () => {
  const plan = pol.evaluationPaths(rows, pairs, globals, new Set(rows.keys()));
  assert.deepEqual(plan.paths.map((p) => [...p.pair.idxs, ...p.globals]), [[0, 1, 3], [2, 3, 4]]);
  assert.deepEqual(plan.remaining, [5]);
  assert.deepEqual(plan.order, [0, 1, 3, 2, 4, 5]);
});

test('UI-001-03: filters and global-only inventories keep matching rules reachable', () => {
  const plan = pol.evaluationPaths(rows, pairs, globals, new Set([2, 3]));
  assert.equal(plan.paths.length, 1);
  assert.deepEqual(plan.paths[0].globals, [3]);
  assert.deepEqual(plan.order, [2, 3]);
  assert.deepEqual(pol.evaluationPaths(rows, [], globals, new Set(globals)).remaining, globals);
  assert.deepEqual(pol.evaluationPaths(rows, pairs, globals, new Set()).order, []);
});

test('UI-001-03: limit extra copies without silently truncating a path or losing inventory entries', () => {
  const plan = pol.evaluationPaths(rows, pairs, globals, new Set(rows.keys()), 0);
  assert.deepEqual(plan.paths[0].globals, [3]);
  assert.equal(plan.paths[1].omitted, 2);
  assert.deepEqual(plan.paths[1].globals, []);
  assert.deepEqual(plan.remaining, [4, 5]);
  assert.deepEqual(plan.order, [0, 1, 3, 2, 4, 5]);
});

test('liveSessions: one backup copy without an identifier does not hide the other rows without one (#141)', () => {
  const at = (location, state) => ({ id: null, session_id: null, location, state, policy: 'web', in: { bytes: 1 }, out: null });
  const rows = [at('node0', 'Active'), at('node0', 'Active'), at('node1', 'Backup')];
  const live = pol.liveSessions({ query, store: { scope: 'root', sessionsLast: { sessions: { status: 'ok', rows } } } });
  assert.deepEqual([live.counts.get('web'), live.total, live.backups], [2, 2, 1]);
});
