// Tests for the helpers of views/logs.js that touch no DOM: the Policies link (policySel), the device
// zone (zoneOffset, utcOffsetLabel), the live report and buffer times (reportStart, bufferSince)
// against the server's patterns, click-to-filter text (quoteValue, termText) read back through
// query.parse, the queries of the links to Policies, Sessions and "Only this flow" (policyNameQuery,
// zonePairQuery, sessionTerms, flowQuery), line fields (hostOnly, sessionIdOf, withEvent) and the live
// de-duplication (dedupeRead, countSeen); and the poll loop of LogsView over a rotated file, with the
// drawing stubbed. Spec 004 UI-004-19, UI-004-35, UI-004-38 and UI-004-39; this supports AC-004-20,
// which stays a browser check. Lines below are synthetic. Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import * as L from '../../src/jwicket/static/js/views/logs.js';
import * as q from '../../src/jwicket/static/js/query.js';
import * as lp from '../../src/jwicket/static/js/logparse.js';
import * as fmt from '../../src/jwicket/static/js/format.js';

const HOUR = 3600000;
const MINUS = '\u2212';

// ---- policySel ---------------------------------------------------------------------------------------

/**
 * An inventory index as main.js policyIndex() builds it: one entry per policy name; a name used in
 * several zone pairs is `ambiguous`, with every match in `all` and the union of its zones.
 */
function policyIndex(rows) {
  const map = new Map();
  for (const r of rows) {
    const entry = { from: [...r.from], to: [...r.to], id: r.id };
    const prev = map.get(r.name);
    if (!prev) {
      map.set(r.name, entry);
    } else {
      if (!prev.all) prev.all = [{ ...prev }];
      prev.all.push(entry);
      prev.ambiguous = true;
      prev.from = [...new Set([...prev.from, ...entry.from])];
      prev.to = [...new Set([...prev.to, ...entry.to])];
    }
  }
  return map;
}

const IDX = policyIndex([
  { name: 'deny-all', from: ['untrust'], to: ['trust'], id: 'root|zone|untrust>trust|deny-all' },
  { name: 'allow-web', from: ['trust'], to: ['untrust'], id: 'root|zone|trust>untrust|allow-web' },
  { name: 'allow-web', from: ['dmz'], to: ['untrust'], id: 'root|zone|dmz>untrust|allow-web' },
  { name: 'mixed', from: [], to: [], id: 'root|global|mixed' },
  { name: 'mixed', from: ['trust'], to: ['dmz'], id: 'root|zone|trust>dmz|mixed' },
]);

test('policySel: a name in one zone pair links to its row', () => {
  assert.equal(L.policySel(IDX, 'deny-all', 'untrust', 'trust'), 'root|zone|untrust>trust|deny-all');
  assert.equal(L.policySel(IDX, 'deny-all', null, null), 'root|zone|untrust>trust|deny-all', 'zones are not needed');
  assert.equal(L.policySel(IDX, 'no-such-policy', 'trust', 'untrust'), null);
  assert.equal(L.policySel(null, 'deny-all', 'untrust', 'trust'), null, 'no inventory read');
  assert.equal(L.policySel(policyIndex([{ name: 'x', from: [], to: [] }]), 'x', null, null), null, 'a row without an id');
});

test('policySel: a name used in several zone pairs is resolved with the line\'s zones', () => {
  assert.equal(L.policySel(IDX, 'allow-web', 'trust', 'untrust'), 'root|zone|trust>untrust|allow-web');
  assert.equal(L.policySel(IDX, 'allow-web', 'dmz', 'untrust'), 'root|zone|dmz>untrust|allow-web');
  assert.equal(L.policySel(IDX, 'allow-web', 'trust', 'dmz'), null, 'no row has that pair');
  assert.equal(L.policySel(IDX, 'allow-web', null, null), null, 'the line names no zones');
  assert.equal(L.policySel(IDX, 'allow-web', undefined, 'untrust'), null, 'one zone is not enough');
  // A global policy (no zones) fits any line, so with a zone policy of the same name that fits too,
  // nothing singles one row out.
  assert.equal(L.policySel(IDX, 'mixed', 'trust', 'dmz'), null);
  assert.equal(L.policySel(IDX, 'mixed', 'dmz', 'untrust'), 'root|global|mixed');
  assert.equal(L.policySel(IDX, 'mixed', null, null), 'root|global|mixed');
});

// ---- the device zone ----------------------------------------------------------------------------------

test('zoneOffset follows a DST change, both ways, to the second', () => {
  // Europe/Paris, 2026: summer time from 29 March 01:00 UTC to 25 October 01:00 UTC.
  assert.equal(L.zoneOffset(Date.UTC(2026, 2, 29, 0, 59, 59), 'Europe/Paris'), 1 * HOUR);
  assert.equal(L.zoneOffset(Date.UTC(2026, 2, 29, 1, 0, 0), 'Europe/Paris'), 2 * HOUR);
  assert.equal(L.zoneOffset(Date.UTC(2026, 9, 25, 0, 59, 59), 'Europe/Paris'), 2 * HOUR);
  assert.equal(L.zoneOffset(Date.UTC(2026, 9, 25, 1, 0, 0), 'Europe/Paris'), 1 * HOUR);
});

test('zoneOffset caches per zone and quarter hour: asking for the later instant first does not change the earlier one', () => {
  // America/New_York, 2026: summer time ends on 1 November at 06:00 UTC. No other test in this file asks
  // for this zone, so the first two calls each fill a quarter-hour entry, the later instant first.
  assert.equal(L.zoneOffset(Date.UTC(2026, 10, 1, 6, 30, 0), 'America/New_York'), -5 * HOUR);
  assert.equal(L.zoneOffset(Date.UTC(2026, 10, 1, 5, 30, 0), 'America/New_York'), -4 * HOUR);
  // Other instants in the same two quarter hours are answered from those entries.
  assert.equal(L.zoneOffset(Date.UTC(2026, 10, 1, 6, 44, 59), 'America/New_York'), -5 * HOUR);
  assert.equal(L.zoneOffset(Date.UTC(2026, 10, 1, 5, 44, 59), 'America/New_York'), -4 * HOUR);
  // The entry is per zone: the one filled for New York does not answer for Paris.
  assert.equal(L.zoneOffset(Date.UTC(2026, 10, 1, 5, 30, 0), 'Europe/Paris'), 1 * HOUR);
});

test('zoneOffset in half-hour and quarter-hour zones', () => {
  assert.equal(L.zoneOffset(Date.UTC(2026, 5, 1, 12), 'Asia/Kolkata'), 5.5 * HOUR);
  assert.equal(L.zoneOffset(Date.UTC(2026, 5, 1, 12), 'Asia/Kathmandu'), 5.75 * HOUR);
  // America/St_Johns is a half-hour zone with DST: from 8 March 2026 02:00 local (05:30 UTC).
  assert.equal(L.zoneOffset(Date.UTC(2026, 2, 8, 5, 29, 59), 'America/St_Johns'), -3.5 * HOUR);
  assert.equal(L.zoneOffset(Date.UTC(2026, 2, 8, 5, 30, 0), 'America/St_Johns'), -2.5 * HOUR);
  // Australia/Lord_Howe's DST is half an hour: from +11 back to +10:30 at 02:00 local on 5 April 2026,
  // which is 15:00 UTC on 4 April.
  assert.equal(L.zoneOffset(Date.UTC(2026, 3, 4, 14, 59, 59), 'Australia/Lord_Howe'), 11 * HOUR);
  assert.equal(L.zoneOffset(Date.UTC(2026, 3, 4, 15, 0, 0), 'Australia/Lord_Howe'), 10.5 * HOUR);
});

test('zoneOffset is 0 for a zone Intl does not know or a time that is not a number', () => {
  assert.equal(L.zoneOffset(Date.UTC(2026, 5, 1), 'Not/A_Zone'), 0);
  assert.equal(L.zoneOffset(Number.NaN, 'Europe/Paris'), 0);
  assert.equal(L.zoneOffset(Date.UTC(2026, 5, 1), 'UTC'), 0);
});

test('utcOffsetLabel writes hours, and minutes when there are any, with a real minus sign', () => {
  assert.equal(L.utcOffsetLabel(0), 'UTC+0');
  assert.equal(L.utcOffsetLabel(HOUR), 'UTC+1');
  assert.equal(L.utcOffsetLabel(5.5 * HOUR), 'UTC+5:30');
  assert.equal(L.utcOffsetLabel(5.75 * HOUR), 'UTC+5:45');
  assert.equal(L.utcOffsetLabel(-3.5 * HOUR), `UTC${MINUS}3:30`);
  assert.equal(L.utcOffsetLabel(-8 * HOUR), `UTC${MINUS}8`);
  assert.equal(L.utcOffsetLabel(L.zoneOffset(Date.UTC(2026, 2, 8, 5, 30), 'America/St_Johns')), `UTC${MINUS}2:30`);
});

// ---- live report and buffer times ---------------------------------------------------------------------

/** A pattern from junos/logs.py (the server checks start, stop and since with it), as a RegExp. */
function serverPattern(name) {
  const src = readFileSync(new URL('../../src/jwicket/junos/logs.py', import.meta.url), 'utf8');
  const m = new RegExp(`^${name} = re\\.compile\\(r"([^"]+)"\\)$`, 'm').exec(src);
  assert.ok(m, `${name} is not defined as re.compile(r"...") in junos/logs.py`);
  assert.ok(m[1].startsWith('^') && m[1].endsWith('\\Z'), m[1]);
  // Python's \Z is the very end of the text: JavaScript's $ without the m flag.
  return new RegExp(`${m[1].slice(0, -2)}$`);
}

test('reportStart and bufferSince write what the server accepts (_REPORT_TIME, _BUFFER_TIME)', () => {
  const REPORT = serverPattern('_REPORT_TIME');
  const BUFFER = serverPattern('_BUFFER_TIME');
  const instants = [0, Date.UTC(2026, 10, 24, 6), Date.UTC(2026, 10, 24, 6, 0, 0, 999), Date.UTC(2026, 11, 31, 23, 59, 59, 999), Date.UTC(2000, 1, 29, 12, 30, 5)];
  for (const ms of instants) {
    assert.match(L.reportStart(ms), REPORT, String(ms));
    assert.match(L.bufferSince(ms), BUFFER, String(ms));
    assert.doesNotMatch(L.reportStart(ms), BUFFER);
    assert.doesNotMatch(L.bufferSince(ms), REPORT);
  }
  // Whole seconds of the time as written (read as UTC); the fraction is dropped, not rounded.
  assert.equal(L.reportStart(Date.UTC(2026, 10, 24, 6, 0, 0, 999)), '2026-11-24T06:00:00');
  assert.equal(L.bufferSince(Date.UTC(2026, 10, 24, 6, 0, 0, 999)), '2026-11-24.06:00:00');
  assert.equal(L.reportStart(Date.UTC(2026, 11, 31, 23, 59, 59, 999)), '2026-12-31T23:59:59');
});

// ---- click-to-filter text -----------------------------------------------------------------------------

/** termText(key, value) read back by the query parser, as Logs' addTerm checks it. */
function readBack(key, value) {
  const text = L.termText(key, value);
  const r = q.parse(text, { view: 'logs' });
  assert.equal(r.error, null, `${text}: ${r.error && r.error.message}`);
  assert.equal(r.ast.type, 'term', text);
  assert.equal(r.ast.key, key, text);
  assert.equal(r.ast.values.length, 1, text);
  return { text, value: r.ast.values[0] };
}

test('termText reads back as the same value: quotes, backslashes, and/or/not, a leading "-" or "!"', () => {
  const values = ['allow-web', 'ge-0/0/1.0', 'RT_FLOW_SESSION_CLOSE', 'TCP FIN', 'say "hi"', 'C:\\temp\\x', 'back\\"slash"', '\\',
    'and', 'OR', 'Not', 'AND', '-1', '-x', '!x', '!', 'a|b', '(x)', "it's", 'a&&b', 'x:y', '@x', 'tab\there'];
  for (const key of [null, 'policy', 'reason']) {
    for (const v of values) {
      const { text, value } = readBack(key, v);
      assert.equal(value.text, v, text);
      assert.notEqual(value.kind, 'regex', text);
    }
  }
});

test('termText leaves a value bare only when the grammar reads it back unchanged', () => {
  assert.equal(L.termText('policy', 'allow-web'), 'policy:allow-web');
  assert.equal(L.termText('iface', 'ge-0/0/1.0'), 'iface:ge-0/0/1.0');
  assert.equal(L.termText('src', '2001:db8::1'), 'src:2001:db8::1');
  assert.equal(L.termText(null, 'x:y'), '"x:y"', 'bare, x:y would be a key and a value');
  assert.equal(L.termText(null, 'and'), '"and"');
  assert.equal(L.termText('reason', 'TCP FIN'), 'reason:"TCP FIN"');
  assert.equal(L.termText(null, '-x'), '"-x"');
  assert.equal(L.termText('policy', '!x'), 'policy:"!x"');
  assert.equal(L.termText(null, 'say "hi"'), '"say \\"hi\\""');
  assert.equal(L.termText(null, 'a\\b'), '"a\\\\b"');
  // A quoted "-x" is a value to find, not a negation.
  assert.equal(q.parse(L.termText(null, '-x'), { view: 'logs' }).ast.type, 'term');
});

test('a literal "*" in a clicked value is quoted, so as free text or after a text key the filter matches that value only (UI-004-35)', () => {
  // A bare word holding "*" is a wildcard in the query language; the device's own "*" is not one.
  assert.equal(L.termText('policy', 'a*b'), 'policy:"a*b"');
  assert.equal(L.termText(null, 'a*b'), '"a*b"');
  assert.equal(L.quoteValue('*', true), '"*"');
  for (const key of [null, 'policy']) {
    for (const v of ['a*b', '*', '**', '*x', 'x*', '10.0.0.*']) {
      const { text, value } = readBack(key, v);
      assert.equal(value.kind, 'quoted', text);
      assert.equal(value.text, v, text);
    }
  }
  // The "*"s Logs puts in for hidden characters (tokenTerm, with `wild`) stay wildcards.
  assert.equal(L.termText('policy', 'web*proxy', true), 'policy:web*proxy');
  assert.equal(L.termText(null, 'web*proxy', true), 'web*proxy');
  assert.equal(L.termText(null, 'a b*', true), '"a b*"', 'a value the grammar cannot hold bare is still quoted');

  const rows = [
    '<14>1 2026-11-24T07:40:00.000Z fw RT_FLOW - RT_FLOW_SESSION_CLOSE [junos@2636.1.1.1.2.129 reason="TCP FIN" policy-name="a*b" session-id="1"]',
    '<14>1 2026-11-24T07:40:01.000Z fw RT_FLOW - RT_FLOW_SESSION_CLOSE [junos@2636.1.1.1.2.129 reason="TCP FIN" policy-name="axxb" session-id="2"]',
  ].map((line) => lp.parse(line));
  const hits = (text) => {
    const f = q.compile(q.parse(text, { view: 'logs' }).ast, q.FIELDS.logs, {});
    return rows.map((r, i) => (f(r) ? i : -1)).filter((i) => i >= 0);
  };
  assert.deepEqual(hits(L.termText('policy', 'a*b')), [0], 'policy:"a*b" is literal');
  assert.deepEqual(hits(L.termText(null, 'a*b')), [0], '"a*b" is literal');
  assert.deepEqual(hits(L.termText('policy', 'a*b', true)), [0, 1], 'policy:a*b is a wildcard');
  assert.deepEqual(hits(L.termText(null, 'a*b', true)), [0, 1], 'a*b is a wildcard');
});

test('termText reads back as the same value for every short string over the characters the grammar treats specially', () => {
  // Every string of one to three characters from this alphabet, as a free term and after a key. Two
  // known gaps are left out, because closing them changes what Logs asks the device for and needs the
  // owner's decision: after a key, a value starting with ":" (the IPv6 address ::1) reads back as free
  // text, and a value starting with "/" can read back as a /regex/.
  const A = ['a', 'R', '0', '.', '_', '-', '/', '*', '@', ':', '"', "'", '\\', ' ', '\t', '!', '|', '(', ')', '&', '=', '<', '>', '~', '#'];
  const values = [];
  for (const a of A) {
    values.push(a);
    for (const b of A) {
      values.push(a + b);
      for (const c of A) values.push(a + b + c);
    }
  }
  const knownGap = (key, v) => (key !== null && v.startsWith(':')) || v.startsWith('/');
  let checked = 0;
  for (const key of [null, 'policy']) {
    for (const v of values) {
      if (!v.trim() || knownGap(key, v)) continue;
      const { text, value } = readBack(key, v);
      if (value.text !== v || value.kind === 'regex' || (value.kind === 'word' && v.includes('*'))) {
        assert.fail(`${JSON.stringify(v)} as ${text} reads back as ${value.kind} ${JSON.stringify(value.text)}`);
      }
      checked += 1;
    }
  }
  assert.ok(checked > 30000, String(checked));
});

test('after an address key, an address with a literal "*" is quoted but still read as a prefix (query.js parseNet)', () => {
  // quoteValue quotes it as for any key, but the address keys parse the quoted text as an address too,
  // and parseNet reads 10.0.0.* as 10.0.0.0/24. Junos writes no "*" in an address (inferred, not checked
  // on a device), so only a line like the second one below can lead to such a click.
  assert.equal(L.termText('src', '10.0.0.*'), 'src:"10.0.0.*"');
  assert.equal(L.termText('dst', '10.0.0.*'), 'dst:"10.0.0.*"');
  const rows = [
    '<14>1 2026-11-24T07:40:00.000Z fw RT_FLOW - RT_FLOW_SESSION_CLOSE [junos@2636.1.1.1.2.129 reason="TCP FIN" source-address="10.0.0.5" destination-address="10.0.0.5" session-id="1"]',
    '<14>1 2026-11-24T07:40:01.000Z fw RT_FLOW - RT_FLOW_SESSION_CLOSE [junos@2636.1.1.1.2.129 reason="TCP FIN" source-address="10.0.0.*" destination-address="10.0.0.*" session-id="2"]',
  ].map((line) => lp.parse(line));
  const matches = (text) => {
    const r = q.parse(text, { view: 'logs' });
    assert.equal(r.error, null, text);
    assert.equal(r.ast.values[0].kind, 'quoted', text);
    const f = q.compile(r.ast, q.FIELDS.logs, {});
    return rows.map((row) => f(row));
  };
  assert.deepEqual(matches(L.termText('src', '10.0.0.*')), [true, true], 'src:"10.0.0.*" is the prefix 10.0.0.0/24');
  assert.deepEqual(matches(L.termText('dst', '10.0.0.*')), [true, true], 'dst:"10.0.0.*" is the prefix 10.0.0.0/24');
  assert.deepEqual(matches(L.termText(null, '10.0.0.*')), [false, true], 'as free text it is literal');
});

// ---- queries Logs builds for its links ----------------------------------------------------------------

/** Which of `items` the query `text` matches, parsed and compiled in `view`'s grammar. */
function matchesIn(view, text, items) {
  const r = q.parse(text, { view });
  assert.equal(r.error, null, `${text}: ${r.error && r.error.message}`);
  const f = q.compile(r.ast, q.FIELDS[view], {});
  return items.map((it) => f(it));
}

/** The terms of a parsed query, one per "key:value". */
function termsOf(view, text) {
  const r = q.parse(text, { view });
  assert.equal(r.error, null, `${text}: ${r.error && r.error.message}`);
  return r.ast.type === 'and' ? r.ast.items : [r.ast];
}

const POLICIES = [
  { name: 'a*b', from: ['trust'], to: ['untrust'] },
  { name: 'axxb', from: ['trust'], to: ['untrust'] },
  { name: 'p1', from: ['z*1'], to: ['untrust'] },
  { name: 'p2', from: ['zxx1'], to: ['untrust'] },
];

test('the Policies link of a flow quotes a policy name holding a literal "*", so Policies shows that policy only', () => {
  assert.equal(L.policyNameQuery('allow-web'), 'name:allow-web');
  assert.equal(L.policyNameQuery('a*b'), 'name:"a*b"');
  assert.equal(L.policyNameQuery('web proxy'), 'name:"web proxy"');
  assert.deepEqual(matchesIn('policies', L.policyNameQuery('a*b'), POLICIES), [true, false, false, false]);
  assert.deepEqual(matchesIn('policies', 'name:a*b', POLICIES), [true, true, false, false], 'bare, it would be a wildcard');
});

test('"Policies for" a zone pair quotes a zone holding a literal "*" in the same way', () => {
  assert.equal(L.zonePairQuery('trust', 'untrust'), 'from:trust to:untrust');
  assert.equal(L.zonePairQuery('z*1', 'untrust'), 'from:"z*1" to:untrust');
  assert.deepEqual(matchesIn('policies', L.zonePairQuery('trust', 'untrust'), POLICIES), [true, true, false, false]);
  assert.deepEqual(matchesIn('policies', L.zonePairQuery('z*1', 'untrust'), POLICIES), [false, false, true, false]);
});

test('"Only this flow" and the Sessions link write each address as quoteValue does', () => {
  assert.equal(L.flowQuery({ src: '10.0.0.1', dst: '10.0.0.2', dport: 443 }), 'src:10.0.0.1 dst:10.0.0.2 dport:443');
  assert.equal(L.flowQuery({ src: '2001:db8::1', dst: null, dport: null }), 'src:2001:db8::1');
  assert.equal(L.flowQuery({ src: 'a*b', dst: null, dport: null }), 'src:"a*b"');
  const flow = { src: '10.0.0.1', sport: 40000, dst: '10.0.0.2', dport: 443, protocol: 'tcp', protocolId: 6 };
  assert.equal(L.sessionTerms(flow, 77), 'src:10.0.0.1 sport:40000 dst:10.0.0.2 dport:443 proto:tcp id:77');
  assert.equal(L.sessionTerms({ ...flow, protocol: 'ip in ip' }, null), 'src:10.0.0.1 sport:40000 dst:10.0.0.2 dport:443 proto:6');
  assert.equal(L.sessionTerms({ src: 'a*b', dst: null }, null), 'src:"a*b"');
  // Each reads back in the grammar of the view it opens, one keyed term per part.
  assert.deepEqual(termsOf('logs', L.flowQuery(flow)).map((t) => t.key), ['src', 'dst', 'dport']);
  assert.deepEqual(termsOf('sessions', L.sessionTerms(flow, 77)).map((t) => t.key), ['src', 'sport', 'dst', 'dport', 'proto', 'id']);
  assert.equal(termsOf('sessions', L.sessionTerms({ src: 'a*b', dst: null }, null))[0].values[0].kind, 'quoted');
});

// ---- line fields --------------------------------------------------------------------------------------

test('hostOnly drops the prefix length and the placeholders', () => {
  assert.equal(L.hostOnly('10.0.0.1/32'), '10.0.0.1');
  assert.equal(L.hostOnly(' 2001:db8::1/128 '), '2001:db8::1');
  assert.equal(L.hostOnly('198.51.100.7'), '198.51.100.7');
  assert.equal(L.hostOnly('/x'), '/x', 'a slash first is not a prefix length');
  for (const v of [null, undefined, '', '  ', 'N/A', 'NA', 'None', 'NONE', 'UNKNOWN', 'unknown', '-', '0x0']) {
    assert.equal(L.hostOnly(v), null, JSON.stringify(v));
  }
});

test('sessionIdOf: the RT_FLOW summary\'s id, else session-id or session-id-32; null when none', () => {
  assert.equal(L.sessionIdOf({ flow: { sessionId: 9001 }, fields: { 'session-id': '5' } }), 9001);
  assert.equal(L.sessionIdOf({ flow: { sessionId: Number.NaN }, fields: { 'session-id': '42' } }), 42);
  assert.equal(L.sessionIdOf({ fields: { 'session-id-32': '7' } }), 7);
  assert.equal(L.sessionIdOf({ fields: { 'session-id': '0' } }), null);
  assert.equal(L.sessionIdOf({ fields: { 'session-id': 'abc' } }), null);
  assert.equal(L.sessionIdOf({ fields: {} }), null);
  assert.equal(L.sessionIdOf({}), null);
  const line = '<14>1 2026-11-24T07:40:00.000Z fw RT_FLOW - RT_FLOW_SESSION_CLOSE [junos@2636.1.1.1.2.129 reason="TCP FIN" source-address="10.10.0.12" source-port="1255" destination-address="198.51.100.20" destination-port="443" protocol-id="6" policy-name="allow-web" source-zone-name="trust" destination-zone-name="untrust" session-id="9001"]';
  assert.equal(L.sessionIdOf(lp.parse(line)), 9001);
});

test('withEvent adds the buffer event\'s fields without overwriting the line\'s own', () => {
  const p = { fields: { 'source-address': '10.0.0.1', 'policy-name': 'from-line', username: '' }, severity: null, message: 'm' };
  const before = JSON.stringify(p);
  const ev = { src: '192.0.2.9', sport: 1234, dst: '198.51.100.1', dport: 443, policy: 'from-event', protocol: 'tcp', interface: 'ge-0/0/0.0', user: 'alice', result: null, severity: 'Warning' };
  const out = L.withEvent(p, ev, lp.SEVERITIES);
  assert.equal(out.fields['source-address'], '10.0.0.1', 'the line wins');
  assert.equal(out.fields['policy-name'], 'from-line', 'the line wins');
  assert.equal(out.fields.username, '', 'present on the line, even empty: kept');
  assert.equal(out.fields['source-port'], '1234', 'added as text');
  assert.equal(out.fields['destination-address'], '198.51.100.1');
  assert.equal(out.fields['destination-port'], '443');
  assert.equal(out.fields.protocol, 'tcp');
  assert.equal(out.fields['interface-name'], 'ge-0/0/0.0');
  assert.equal('result' in out.fields, false, 'null is not added');
  assert.equal(out.severity, lp.SEVERITIES.indexOf('warning'));
  assert.equal(out.message, 'm');
  assert.equal(JSON.stringify(p), before, 'the parse result is not changed');
  // A severity the line already has is kept; an unknown one is ignored; no event gives the same object.
  assert.equal(L.withEvent({ fields: {}, severity: 3 }, { severity: 'debug' }, lp.SEVERITIES).severity, 3);
  assert.equal(L.withEvent({ fields: {} }, { severity: 'loud' }, lp.SEVERITIES).severity, undefined);
  assert.equal(L.withEvent(p, null, lp.SEVERITIES), p);
  assert.deepEqual(L.withEvent({ severity: null }, { src: '192.0.2.1', sport: '' }, []).fields, { 'source-address': '192.0.2.1' });
});

// ---- live de-duplication (report and buffer) ----------------------------------------------------------

/** A window that takes reads as Logs' append() does with dedupe on: the new items, then counted in. */
function windowOf() {
  const seen = new Map();
  return {
    seen,
    read(items) {
      const fresh = L.dedupeRead(items.map((it) => (typeof it === 'string' ? { line: it } : it)), seen);
      for (const it of fresh) L.countSeen(seen, it.line, 1);
      return fresh.map((it) => it.line);
    },
    trim(line) {
      L.countSeen(seen, line, -1);
    },
  };
}

test('dedupeRead: a report re-read from the newest second adds only the new lines', () => {
  const w = windowOf();
  assert.deepEqual(w.read(['06:00:00 a', '06:00:01 b', '06:00:01 c']), ['06:00:00 a', '06:00:01 b', '06:00:01 c']);
  // The next read starts at 06:00:01, so b and c come back before the new line.
  assert.deepEqual(w.read(['06:00:01 b', '06:00:01 c', '06:00:02 d']), ['06:00:02 d']);
  assert.deepEqual(w.read(['06:00:02 d']), [], 'nothing new');
  assert.deepEqual(w.read([]), []);
});

test('dedupeRead: a buffer re-read (since one second before the newest) keeps its events', () => {
  const w = windowOf();
  w.read([{ line: 'x1', ev: { src: '192.0.2.1' } }, { line: 'x2', ev: { src: '192.0.2.2' } }]);
  const fresh = L.dedupeRead([{ line: 'x1', ev: {} }, { line: 'x2', ev: {} }, { line: 'x3', ev: { src: '192.0.2.3' } }], w.seen);
  assert.deepEqual(fresh.map((it) => [it.line, it.ev.src]), [['x3', '192.0.2.3']]);
});

test('dedupeRead: identical lines in one read are counted, not collapsed', () => {
  const w = windowOf();
  // The device logged the same line twice in one second: both are kept.
  assert.deepEqual(w.read(['same', 'same']), ['same', 'same']);
  assert.equal(w.seen.get('same'), 2);
  // A re-read returns both again: neither is new. A third copy is.
  assert.deepEqual(w.read(['same', 'same']), []);
  assert.deepEqual(w.read(['same', 'same', 'same']), ['same']);
  assert.equal(w.seen.get('same'), 3);
});

test('dedupeRead does not change the window; countSeen keeps no zero or negative count', () => {
  const w = windowOf();
  w.read(['a']);
  const before = new Map(w.seen);
  L.dedupeRead([{ line: 'a' }, { line: 'b' }], w.seen);
  assert.deepEqual(w.seen, before);
  L.countSeen(w.seen, 'never-seen', -1);
  assert.equal(w.seen.has('never-seen'), false);
});

test('trimming the window: a line that left it is new again when a read returns it', () => {
  const w = windowOf();
  w.read(['old', 'dup', 'dup', 'new']);
  w.trim('old');
  assert.equal(w.seen.has('old'), false);
  assert.deepEqual(w.read(['old', 'new']), ['old']);
  // Trimming one of two copies leaves one: a read with two copies adds one.
  w.trim('dup');
  assert.equal(w.seen.get('dup'), 1);
  assert.deepEqual(w.read(['dup', 'dup']), ['dup']);
});

// UI-004-41: a caveat about the source does not replace rows or a read error.
test('sourceCards: inactive and assumed files, then an ordinary file', () => {
  const file = { kind: 'file', name: 'traffic-old', file: { inactive: true } };
  assert.match(L.sourceCards(file)[0].title, /traffic-old is deactivated/);
  assert.match(L.sourceCards({ kind: 'file', name: 'messages', file: { assumed: true } })[0].title, /messages is an assumed default/);
  assert.deepEqual(L.sourceCards({ kind: 'file', file: {} }, { effective_mode: 'event' }), []);
});

test('sourceCards: distinguish disabled logging from a disabled buffer and avoid duplicate cards', () => {
  const buffer = { kind: 'buffer' };
  assert.match(L.sourceCards(buffer, {}, true)[0].title, /Buffer logging/);
  const cards = L.sourceCards({ ...buffer, disabled: true }, {}, true);
  assert.equal(cards.length, 1);
  assert.match(cards[0].title, /Security logging/);
  assert.deepEqual(L.sourceCards(buffer, {}, false), []);
});

test('sourceCards: retain independent report and mode notes, leaving unsupported releases to the error card', () => {
  const report = { kind: 'report', note: 'Model caveat', disabled: true };
  const traffic = { effective_mode: null, where: 'Mode caveat' };
  const cards = L.sourceCards(report, traffic);
  assert.equal(cards.length, 3);
  assert.deepEqual(cards.slice(1).map((card) => card.message), ['Model caveat', 'Mode caveat']);
  assert.deepEqual(L.sourceCards({ ...report, supported: false, disabled: false }), []);
  assert.match(L.sourceCards(null, { effective_mode: null })[0].message, /show security log/);
});

test('readStamp: no previous time on a new source, completion in UTC, explicit failure', () => {
  const at = Date.UTC(2026, 11, 12, 6, 7, 8);
  assert.equal(L.readStamp(null), 'Last read \u2014');
  assert.equal(L.readStamp({ at, ok: true }), 'Last read 06:07:08 UTC');
  assert.equal(L.readStamp({ at, ok: false }), 'Read failed 06:07:08 UTC');
});

test('pollInterval: the scheduler and live controls use the current minimum without replacing the preference', () => {
  assert.deepEqual(L.pollInterval(2, null), { minimum: 0, seconds: 2 });
  assert.deepEqual(L.pollInterval(2, { min_interval_s: 5 }), { minimum: 5, seconds: 5 });
  assert.deepEqual(L.pollInterval(2, { min_interval_s: 3.5 }), { minimum: 3.5, seconds: 3.5 });
  assert.deepEqual(L.pollInterval(2, { min_interval_s: 1.5 }), { minimum: 1.5, seconds: 2 });
  assert.deepEqual(L.pollInterval(30, { min_interval_s: 5 }), { minimum: 5, seconds: 30 });
});

// UI-004-05: links name content in its source, never the transient sequence number.
test('lineKey: exact raw text, source and report type determine a fixed-size digest', async () => {
  const file = { id: 'file:messages', kind: 'file' };
  const line = '2026-12-12T09:39:22Z private example 🌍';
  const key = await L.lineKey(file, line);
  assert.match(key, /^[0-9a-f]{64}$/);
  assert.equal(key, await L.lineKey({ ...file }, line));
  assert.notEqual(key, await L.lineKey(file, line + ' '));
  assert.notEqual(key, await L.lineKey({ ...file, id: 'file:other' }, line));
  const report = { kind: 'report', id: 'report', reportType: 'session-all' };
  assert.notEqual(await L.lineKey(report, line), await L.lineKey({ ...report, reportType: 'session-close' }, line));
});

test('findSelection: resolve across batches and sequence changes, refuse hidden, duplicate, rotated or stale hits', async () => {
  const src = { kind: 'buffer', id: 'buffer' };
  const visible = Array.from({ length: 76 }, (_, seq) => ({ seq, line: `line ${seq}` }));
  const seen = new Map(visible.map(({ line }) => [line, 1]));
  const row = visible[3];
  const key = await L.lineKey(src, row.line);
  const current = () => true;
  assert.equal(await L.findSelection(key, src, visible, seen, current), row);
  const moved = { ...row, seq: 99 };
  assert.equal(await L.findSelection(key, src, [moved], seen, current), moved);
  assert.equal(await L.findSelection(key, src, visible.slice(4), seen, current), null);
  assert.equal(await L.findSelection(key, src, [{ ...row, marker: {} }], seen, current), null);
  assert.equal(await L.findSelection(key, src, [{ seq: 3, line: 'line 7' }], seen, current), null);
  assert.equal(await L.findSelection(key, src, [row], seen, () => false), null);
  assert.equal(await L.findSelection('3', src, visible, seen, current), null);
  const pending = L.findSelection(key, src, [row], seen, current);
  seen.set(row.line, 2);
  assert.equal(await pending, null);
  assert.equal(await L.findSelection(key, src, [row], seen, current), null);
});

test('pairedClose: log evidence for a CREATE is independent of the Sessions poll and rejects id reuse', () => {
  const flow = { src: '192.0.2.1', dst: '192.0.2.2', sport: 1111, dport: 53, protocol: 'udp', lsys: 'a' };
  const start = { seq: 1, sid: 7, time: 50, fam: 'create', p: { flow, host: 'branch' } };
  const end = { ...start, seq: 3, time: 60, fam: 'close' };
  const intervening = { ...start, seq: 2 };
  assert.equal(L.pairedClose(start, [start, { ...intervening, sid: 8 }, end]), end);
  assert.equal(L.pairedClose(start, [start, intervening, end]), null);
  assert.equal(L.pairedClose(start, [{ seq: 2, marker: { kind: 'reset' } }, end]), null);
  for (const change of [{ sid: 8 }, { seq: 0 }, { time: 40 }, { p: { flow, host: 'other' } }]) {
    assert.equal(L.pairedClose(start, [{ ...end, ...change }]), null);
  }
  for (const change of [{ src: '192.0.2.3' }, { sport: null }, { protocol: 'tcp' }, { lsys: 'b' }]) {
    assert.equal(L.pairedClose(start, [{ ...end, p: { ...end.p, flow: { ...flow, ...change } } }]), null);
  }
  const partial = { ...start.p, flow: { ...flow, sport: null } };
  assert.equal(L.pairedClose({ ...start, p: partial }, [{ ...end, p: partial }]), null);
});

// ---- file rotation (issue #143, UI-004-38) -----------------------------------------------------------

const cursorOf = (lines) => (lines.length ? `${lines.length}:${createHash('sha256').update(lines[lines.length - 1]).digest('hex').slice(0, 12)}` : null);

/**
 * The reply of tail() in junos/logs.py for a file holding `lines`: what follows the cursor, or the
 * whole file, marked as a reset when a cursor was sent and its line is gone. `keep` is the device filter.
 * TailTests.test_rotation_to_an_empty_file_resets_once checks the first test's table on the real tail().
 */
function tailOf(lines, cursor, keep = () => true) {
  const at = cursor ? lines.findIndex((_, i) => cursorOf(lines.slice(0, i + 1)).split(':')[1] === cursor.split(':')[1]) : -1;
  const rest = lines.slice(at + 1);
  return { lines: rest.filter(keep), cursor: cursorOf(lines), reset: Boolean(cursor) && at < 0, dropped: 0, window: lines.length, scanned: rest.length };
}

/** A Logs view on one syslog file with the drawing stubbed: poll, readParams, ingest and append are real. */
function fileView(answer) {
  const asked = [];
  const announced = [];
  const noop = () => {};
  const view = Object.assign(Object.create(L.LogsView.prototype), {
    q, lp, fmt: { num: String, plural: (n, what) => `${n} ${what}${n === 1 ? '' : 's'}` },
    ctx: {
      api: {
        get: async (path, params) => {
          asked.push(params);
          return { ok: true, status: 200, data: { log: { status: 'ok', ...answer(params) } } };
        },
      },
      ui: { announce: (text) => announced.push(text) },
    },
    src: { id: 'file:t', kind: 'file', label: 't' }, plan: null, readGen: 0, timers: {}, firstDone: false,
    windowMax: 5000, bySeq: new Map(), seen: new Map(), hostCounts: new Map(), unchecked: [], denyReasons: new Set(),
    singleHost: null, seq: 0, famOff: new Set(), famCounts: lp.FAMILIES.map(() => 0), selectionKey: null,
    famIndex: new Map(lp.FAMILIES.map((f, i) => [f.id, i])), pred: () => true, predTime: () => true,
    list: { setItems: noop, appended: noop, scrollToEnd: noop }, readAs: '', notice: null, limited: null, meta: null,
  });
  for (const name of ['renderFoot', 'renderNotice', 'renderLive', 'renderAll', 'hideState', 'showState', 'schedule',
    'clearSelection', 'restoreSelection', 'measureRow', 'hostAdd', 'facetAdd', 'checkHosts']) view[name] = noop;
  view.facetKeys = () => ({ keys: null, pair: null });
  view.frameOf = (p) => p.time;
  view.resetRows();
  return {
    view,
    asked,
    sent: () => asked.map((p) => p.cursor),
    rotations: () => announced.filter((t) => /was rotated/.test(t)).length,
    stream: () => view.visible.map((r) => (r.marker ? `<${r.marker.kind}>` : r.line)),
  };
}

/** Polls once per entry of `files` (the file's lines at that poll); the state after each poll. */
async function follow(files, keep) {
  let lines;
  const t = fileView((params) => tailOf(lines, params.cursor, keep));
  const after = [];
  for (lines of files) {
    await t.view.poll(after.length === 0);
    after.push([t.rotations(), t.stream()]);
  }
  return { ...t, after };
}

test('a file rotated to an empty file is announced once; its first new line is shown once, after the boundary', async () => {
  const t = await follow([['old'], [], [], [], ['new'], ['new'], ['new', 'next']]);
  assert.deepEqual(t.after, [
    [0, ['old']],
    [1, ['old']], // the lines before the rotation stay
    [1, ['old']],
    [1, ['old']],
    [1, ['old', '<reset>', 'new']],
    [1, ['old', '<reset>', 'new']],
    [1, ['old', '<reset>', 'new', 'next']],
  ]);
  const [old, first] = [cursorOf(['old']), cursorOf(['new'])];
  assert.deepEqual(t.sent(), [undefined, old, undefined, undefined, undefined, first, first]);
});

test('each rotation is announced; one that returns lines is marked at once', async () => {
  const t = await follow([['old'], [], ['new'], [], [], ['next'], ['other']]);
  assert.equal(t.rotations(), 3);
  assert.deepEqual(t.stream(), ['old', '<reset>', 'new', '<reset>', 'next', '<reset>', 'other']);
});

test('a rotation whose lines the device filter drops is marked before the first line that matches', async () => {
  // The new file is not empty, so it has a cursor: what follows it is new, even a line equal to an old one.
  const t = await follow([['old x'], ['boot'], ['boot'], ['boot', 'old x']], (line) => line.includes('x'));
  assert.deepEqual(t.after.slice(1), [[1, ['old x']], [1, ['old x']], [1, ['old x', '<reset>', 'old x']]]);
});

test('a file that reads empty once and then holds the same lines again shows none of them twice', async () => {
  const t = await follow([['a', 'b'], [], ['a', 'b'], ['a', 'b', 'c']]);
  assert.equal(t.rotations(), 1);
  assert.deepEqual(t.stream(), ['a', 'b', '<reset>', 'c']);
});

test('a rotation followed by more lines than one read returns shows the boundary and the gap in one marker', async () => {
  const replies = [
    tailOf(['old'], null), tailOf([], cursorOf(['old'])), { ...tailOf(['new'], null), dropped: 500 },
    { ...tailOf(['next'], cursorOf(['new'])), reset: false, dropped: 7 },
  ];
  const t = fileView(() => replies.shift());
  for (let i = 0; i < 4; i += 1) await t.view.poll(i === 0);
  assert.deepEqual(t.stream(), ['old', '<reset>', 'new', '<gap>', 'next']);
  assert.match(t.view.visible[1].marker.text, /was rotated or rewritten at .* A fresh tail starts here\. 500 lines .* skipped here\.$/);
  assert.match(t.view.visible[3].marker.text, /^7 lines /);
});

test('only an explicit null clears the cursor: a reply without the key keeps it', async () => {
  const replies = [{ lines: ['old'], cursor: '1:cba06b5736fa' }, { lines: [] }, { lines: [], cursor: null }, { lines: [] }];
  const t = fileView(() => replies.shift());
  for (let i = 0; i < 4; i += 1) await t.view.poll(i === 0);
  assert.deepEqual(t.sent(), [undefined, '1:cba06b5736fa', '1:cba06b5736fa', undefined]);
});

test('starting over forgets a rotation that was not marked yet', async () => {
  let lines = ['old'];
  const t = fileView((params) => tailOf(lines, params.cursor));
  await t.view.poll(true);
  lines = [];
  await t.view.poll(false);
  t.view.resetRows(); // what restart() does before its first read
  lines = ['x'];
  await t.view.poll(true);
  lines = ['x', 'y'];
  await t.view.poll(false);
  assert.deepEqual(t.stream(), ['x', 'y']);
});

// ---- the live-session link: which came first, the line or the Sessions read (#150) -----------------------

const UTC_CLOCK = { status: 'ok', time_zone: null, deactivated: null };
const zoneClock = (z) => ({ ...UTC_CLOCK, time_zone: z });
const at = (iso, zoned = true) => ({ time: Date.parse(iso), zoned });

test('readOrder: older, same second, newer, or not comparable and why (#150)', () => {
  const line = at('2026-11-24T22:53:41.217Z');
  const naive = at('2026-11-24T12:00:00Z', false);
  const cases = [
    // [what, line, read_at, read_s, clock, report, order, why]
    ['ten minutes before', line, '2026-11-24T22:43:41Z', 0.2, null, false, 'older'],
    ['one second before', line, '2026-11-24T22:53:40Z', 0.2, null, false, 'older'],
    ['same second: read_at has no fraction, so it is not older', line, '2026-11-24T22:53:41Z', 0, null, false, 'same'],
    ['same second, line on the whole second', at('2026-11-24T22:53:41Z'), '2026-11-24T22:53:41Z', 0, null, false, 'same'],
    ['the line was written while the read ran', line, '2026-11-24T22:53:48Z', 8.3, null, false, 'same'],
    ['ten seconds after', line, '2026-11-24T22:53:51Z', 8.3, null, false, 'newer'],
    ['read_s missing', line, '2026-11-24T22:53:42Z', undefined, null, false, 'newer'],
    ['no read time', line, undefined, 0, null, false, 'unknown', /read has no time/],
    ['unreadable read time', line, 'soon', 0, null, false, 'unknown', /read has no time/],
    ['no line time', { time: null, zoned: false }, '2026-11-24T22:53:51Z', 0, UTC_CLOCK, false, 'unknown', /line has no time/],
    ['no zone configured is UTC: older', naive, '2026-11-24T11:59:59Z', 0, UTC_CLOCK, false, 'older'],
    ['no zone configured is UTC: newer', naive, '2026-11-24T12:00:01Z', 0, UTC_CLOCK, false, 'newer'],
    ['zone not read', naive, '2026-11-24T12:00:10Z', 0, null, false, 'unknown', /device's time zone is not known/],
    ['zone read failed', naive, '2026-11-24T12:00:10Z', 0, { status: 'failed' }, false, 'unknown', /not known/],
    ['zone deactivated', naive, '2026-11-24T12:00:10Z', 0, { ...UTC_CLOCK, deactivated: 'Asia/Tokyo' }, false, 'unknown', /not known/],
    ['zone this browser cannot convert', naive, '2026-11-24T12:00:10Z', 0, zoneClock('Not/AZone'), false, 'unknown', /not known/],
    ['zone not known, but older in every zone', naive, '2026-11-23T21:59:59Z', 0, null, false, 'older'],
    ['zone not known, but newer in every zone', naive, '2026-11-25T00:00:01Z', 0, null, false, 'newer'],
    ['configured zone or UTC: before both', naive, '2026-11-24T10:59:59Z', 0, zoneClock('Europe/Berlin'), false, 'older'],
    ['configured zone or UTC: between them', naive, '2026-11-24T11:00:10Z', 0, zoneClock('Europe/Berlin'), false, 'unknown', /in Europe\/Berlin or in UTC/],
    ['configured zone or UTC: after both', naive, '2026-11-24T12:00:01Z', 0, zoneClock('Europe/Berlin'), false, 'newer'],
    ['west of UTC: between them', naive, '2026-11-24T17:59:59Z', 0, zoneClock('America/Chicago'), false, 'unknown', /or in UTC/],
    ['report records use local time', naive, '2026-11-24T11:00:10Z', 0, zoneClock('Europe/Berlin'), true, 'newer'],
    ['report records use local time: older', naive, '2026-11-24T17:59:59Z', 0, zoneClock('America/Chicago'), true, 'older'],
    ['report time in the hour DST repeats', at('2026-10-25T02:30:00Z', false), '2026-10-25T00:45:00Z', 0, zoneClock('Europe/Berlin'), true, 'unknown', /clock change/],
    ['report time after the repeated hour', at('2026-10-25T02:30:00Z', false), '2026-10-25T01:30:01Z', 0, zoneClock('Europe/Berlin'), true, 'newer'],
  ];
  for (const [what, p, readAt, readS, clock, report, order, why] of cases) {
    const got = L.readOrder(p, { read_at: readAt, read_s: readS }, clock, report);
    assert.equal(got.order, order, what);
    if (why) assert.match(got.why, why, what);
    else assert.equal(got.why, null, what);
  }
  assert.equal(L.readOrder(line, undefined, null).order, 'unknown');
});

const CREATE = '<14>1 2026-11-24T22:53:41.217Z fw RT_FLOW - RT_FLOW_SESSION_CREATE [junos@2636.1.1.1.2.129 source-address="192.0.2.10" source-port="50211" destination-address="198.51.100.20" destination-port="443" service-name="junos-https" protocol-id="6" policy-name="allow-out" source-zone-name="trust" destination-zone-name="untrust" session-id-32="4100"]';

/** The live-session link as LogsView draws it: its text, its dot class and where its button goes. */
function liveLink({ line = CREATE, readAt, rows, zoneName = null, clock = null, after = [] }) {
  const h = (tag, props, ...kids) => ({ tag, props: props || {}, kids });
  const text = (n) => (n === null || n === undefined || n === false ? '' : Array.isArray(n) ? n.map(text).join('') : typeof n === 'object' ? text(n.kids) : String(n));
  const mk = (l, seq) => {
    const p = lp.parse(l);
    return { seq, p, fam: p.family, time: p.time + (zoneName && p.zoned ? L.zoneOffset(p.time, zoneName) : 0), sid: L.sessionIdOf(p) };
  };
  const row = mk(line, 1);
  let drawn = [];
  let went = null;
  const hit = { id: 'n0-4100', session_id: 4100, in: { src: '192.0.2.10', sport: 50211, dst: '198.51.100.20', dport: 443, proto: 'tcp' }, duration: 4 };
  const view = Object.assign(Object.create(L.LogsView.prototype), {
    dom: { h, icon: () => null, put: (_el, ...kids) => { drawn = kids; } },
    fmt, lp, zoneName, zoneOn: Boolean(zoneName), panelSeq: 1, src: { kind: 'file' },
    liveLinkEl: {}, liveLinkFor: row, rows: [row, ...after.map((l, i) => mk(l, i + 2))],
    ctx: {
      navigate: (_view, to) => { went = to; },
      store: { lastInventory: clock ? { clock } : null, sessionsLast: { meta: { read_at: readAt, read_s: 0.2 }, sessions: { status: 'ok', rows: rows || [hit] } } },
    },
  });
  view.refreshLiveLink();
  const btn = drawn.find((n) => n && n.tag === 'button');
  if (btn) btn.props.on.click();
  return { text: text(drawn[1]), dot: drawn[0].props.class, button: btn ? text(btn) : null, went };
}

test('live link: only a Sessions read that began after the CREATE can show a current candidate (#150)', () => {
  const newer = liveLink({ readAt: '2026-11-24T22:53:51Z' });
  assert.match(newer.text, /^Matching row in the Sessions read at 22:53:51 UTC/);
  assert.match(newer.text, /does not confirm this session is still open/);
  assert.equal('sel' in newer.went, false);
  const naive = CREATE.replace('.217Z', '');
  const cases = [
    ['older', { readAt: '2026-11-24T22:43:41Z' }, /22:43:41 UTC\) is older than this line, so it cannot show whether/],
    ['same second', { readAt: '2026-11-24T22:53:41Z' }, /too close to this line to tell which came first/],
    ['no read time', { readAt: undefined }, /\(time not known\) came before or after this line: that read has no time/],
    ['no zone', { line: naive, readAt: '2026-11-24T22:53:51Z' }, /before or after this line: this line carries no time zone/],
  ];
  for (const [what, opts, want] of cases) {
    const got = liveLink(opts);
    assert.match(got.text, want, what);
    assert.match(got.text, /lists the same 5-tuple and id, but it may be an earlier session/, what);
    assert.doesNotMatch(got.text, /Still open|has ended|[Cc]losed/, what);
    if (what !== 'older') assert.doesNotMatch(got.text, /older/, what);
    assert.match(got.dot, /is-unknown/, what);
    assert.equal(got.button, 'Look for it in Sessions', what);
    assert.ok(got.went.q.includes('src:192.0.2.10'), what);
    assert.equal('sel' in got.went, false, what);
    const absent = liveLink({ ...opts, rows: [] });
    assert.match(absent.text, want, what);
    assert.doesNotMatch(absent.text, /lists the same|has ended|[Cc]losed/, what);
  }
  // The device zone shown on screen moves the drawn time, not the instant that is compared.
  assert.match(liveLink({ readAt: '2026-11-24T22:53:51Z', zoneName: 'Asia/Tokyo', clock: zoneClock('Asia/Tokyo') }).text, /^Matching row/);
  assert.match(liveLink({ readAt: '2026-11-24T22:43:41Z', zoneName: 'America/Chicago', clock: zoneClock('America/Chicago') }).text, /older than this line/);
});

test('live link: a newer row with a reused flow tuple and ID is a lookup candidate, not the original CREATE', () => {
  const reused = {
    id: 'n0-4100', session_id: 4100,
    in: { src: '192.0.2.10', sport: 50211, dst: '198.51.100.20', dport: 443, proto: 'tcp', bytes: 8000 },
    start_time: '1795555500', duration: 4,
  };
  const got = liveLink({ readAt: '2026-11-25T00:05:04Z', rows: [reused] });
  assert.match(got.text, /^Matching row in the Sessions read/);
  assert.match(got.text, /same fields can be reused/);
  assert.doesNotMatch(got.text, /^Still open|old|so far/);
  assert.equal(got.dot.includes('is-unknown'), true);
  assert.equal(got.button, 'Look for it in Sessions');
  assert.deepEqual(got.went, { q: 'src:192.0.2.10 sport:50211 dst:198.51.100.20 dport:443 proto:tcp' });
});

test('live link: absence from a newer read is not called an end, and a paired CLOSE wins over any read (#150)', () => {
  const gone = liveLink({ readAt: '2026-11-24T22:53:51Z', rows: [] });
  assert.match(gone.text, /^Not in the last Sessions read \(22:53:51 UTC\)\. That does not prove it has ended/);
  assert.equal('sel' in gone.went, false);
  const close = CREATE.replace('22:53:41.217Z', '22:53:44.000Z').replace('SESSION_CREATE', 'SESSION_CLOSE').replace('[junos@2636.1.1.1.2.129 ', '[junos@2636.1.1.1.2.129 reason="TCP FIN" ');
  for (const readAt of ['2026-11-24T22:43:41Z', '2026-11-24T22:53:41Z', '2026-11-24T22:53:51Z', undefined]) {
    const got = liveLink({ readAt, after: [close] });
    assert.match(got.text, /^Closed at 22:53:44/);
    assert.match(got.dot, /is-closed/);
    assert.equal(got.button, null);
  }
});
