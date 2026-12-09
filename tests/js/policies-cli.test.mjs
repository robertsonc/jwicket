// Tests for the CLI command builders of views/policies.js that Policies and Objects share: cliPrefix
// and cliJoin, against CRT-14 (no command is offered for a name with a line break or a control
// character). cliWord and markNodes are in policies.test.mjs. No DOM. Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import * as pol from '../../src/jwicket/static/js/views/policies.js';

const ch = (cp) => String.fromCodePoint(cp);
const UNSAFE = [
  ['LF', '\n'], ['CR', '\r'], ['tab', '\t'], ['NUL', ch(0)], ['ESC', ch(0x1b)], ['DEL', ch(0x7f)], ['NEL', ch(0x85)],
  ['CSI', ch(0x9b)], ['U+2028', ch(0x2028)], ['U+2029', ch(0x2029)],
];
const ZWSP = ch(0x200b);
const RLO = ch(0x202e);

/** The global-policy command as Policies builds it (showConfigCli): null when any part is unsafe. */
const showGlobal = (scopeId, name) => {
  const prefix = pol.cliPrefix(scopeId);
  return pol.cliJoin('show configuration', prefix === null ? null : `${prefix}security policies global policy`, pol.cliWord(name));
};

test('cliPrefix: the root system has no prefix; a logical or tenant system names itself', () => {
  assert.equal(pol.cliPrefix('root'), '');
  assert.equal(pol.cliPrefix(undefined), '');
  assert.equal(pol.cliPrefix(''), '');
  assert.equal(pol.cliPrefix('lsys:LS-A'), 'logical-systems LS-A ');
  assert.equal(pol.cliPrefix('tenant:T-1'), 'tenants T-1 ');
});

test('cliPrefix: an lsys or tenant name with a line break or a control character gives null (CRT-14)', () => {
  for (const [label, c] of UNSAFE) {
    assert.equal(pol.cliPrefix(`lsys:LS${c}A`), null, `lsys, ${label}`);
    assert.equal(pol.cliPrefix(`tenant:T${c}1`), null, `tenant, ${label}`);
    assert.equal(pol.cliPrefix(`lsys:${c}`), null, `lsys, ${label} alone`);
  }
});

test('cliPrefix: a name with a space or a quote is quoted; format characters are kept exactly', () => {
  assert.equal(pol.cliPrefix('lsys:LS A'), 'logical-systems "LS A" ');
  assert.equal(pol.cliPrefix('tenant:say "x"'), 'tenants "say \\"x\\"" ');
  assert.equal(pol.cliPrefix('lsys:a\\b'), 'logical-systems "a\\\\b" ');
  // A zero-width space or a bidi override is not a line break: the command names the same object as the
  // device, quoted, and the view shows the character as a badge.
  assert.equal(pol.cliPrefix(`lsys:web${ZWSP}lab`), `logical-systems "web${ZWSP}lab" `);
  assert.equal(pol.cliPrefix(`tenant:${RLO}x`), `tenants "${RLO}x" `);
});

test('cliJoin: words joined by single spaces, the prefix\'s trailing space dropped at the end', () => {
  assert.equal(pol.cliJoin('show configuration', 'security policies'), 'show configuration security policies');
  assert.equal(pol.cliJoin(['show security match-policies', 'from-zone', 'trust'], 'to-zone', 'untrust'), 'show security match-policies from-zone trust to-zone untrust', 'arrays are flattened');
  assert.equal(pol.cliJoin('show configuration', pol.cliPrefix('lsys:LS-A')), 'show configuration logical-systems LS-A');
  assert.equal(pol.cliJoin(), '');
});

test('cliJoin: any null or undefined word makes the whole command null (CRT-14)', () => {
  assert.equal(pol.cliJoin('show configuration', null), null);
  assert.equal(pol.cliJoin(null, 'security'), null);
  assert.equal(pol.cliJoin('show', undefined, 'x'), null);
  assert.equal(pol.cliJoin(['show', null]), null, 'inside an array too');
  assert.equal(pol.cliJoin('show configuration', pol.cliWord('a\nb')), null);
  assert.equal(pol.cliJoin('show configuration', ''), 'show configuration', 'an empty word is not null');
});

test('a command is offered only when the scope and every name are safe', () => {
  assert.equal(showGlobal('root', 'allow-web'), 'show configuration security policies global policy allow-web');
  assert.equal(showGlobal('lsys:LS-A', 'allow web'), 'show configuration logical-systems LS-A security policies global policy "allow web"');
  assert.equal(showGlobal('tenant:T-1', 'p'), 'show configuration tenants T-1 security policies global policy p');
  for (const [label, c] of UNSAFE) {
    assert.equal(showGlobal(`lsys:LS${c}A`, 'allow-web'), null, `scope, ${label}`);
    assert.equal(showGlobal('root', `allow${c}web`), null, `policy name, ${label}`);
  }
});
