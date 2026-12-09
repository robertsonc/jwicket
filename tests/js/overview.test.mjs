// Tests for parseDeny() in views/overview.js, the Overview's own reader of RT_FLOW_SESSION_DENY
// lines for the recent-denies tile. It is a second parser next to logparse.js, so each deny line of
// the corpus is read by both and the fields compared. Corpus: tests/fixtures/log-samples/
// juniper-docs.txt (copied verbatim from Juniper documentation; its one deny line is the on-box
// report self test, with fake values) and devserver-sample.txt (synthetic, from the development
// server's fixture). Neither is a capture from a qualification device, so a match here says the two
// parsers agree on these lines, not that a device writes them so. The lines written below are
// synthetic too.
// Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { parseDeny } from '../../src/jwicket/static/js/views/overview.js';
import * as lp from '../../src/jwicket/static/js/logparse.js';

const DENY_TAG = 'RT_FLOW_SESSION_DENY';
const read = (name) => readFileSync(new URL(`../fixtures/log-samples/${name}`, import.meta.url), 'utf8').split('\n').filter((l) => l.length > 0);
// The lines the tile keeps from a read (overview.js readDenies()).
const isDeny = (line) => line.includes(DENY_TAG) || /session denied/.test(line);
const DOCS = read('juniper-docs.txt').filter(isDeny);
const DEV = read('devserver-sample.txt').filter(isDeny);
const CORPUS = [...DOCS, ...DEV];

/** Which logparse field each parseDeny field is read from. */
const FIELD = {
  src: 'source-address',
  sport: 'source-port',
  dst: 'destination-address',
  dport: 'destination-port',
  proto: 'protocol-id',
  policy: 'policy-name',
  from: 'source-zone-name',
  to: 'destination-zone-name',
  iface: 'packet-incoming-interface',
  reason: 'reason',
};

/** The fields logparse reads from a line, in parseDeny's names; null where logparse has none. */
function viaLogparse(line) {
  const p = lp.parse(line);
  const f = p.fields;
  const out = { time: (/\d\d:\d\d:\d\d/.exec(p.ts || '') || [null])[0] };
  for (const [key, name] of Object.entries(FIELD)) out[key] = f[name] ?? null;
  // The tile shows the application, or the service when the application is UNKNOWN.
  out.app = f.application && f.application !== 'UNKNOWN' ? f.application : f['service-name'] ?? null;
  return out;
}

const formOf = (line) => lp.parse(line).format;
const pick = (form) => CORPUS.find((line) => formOf(line) === form);

test('the corpus holds deny lines in all three forms', () => {
  assert.equal(DOCS.length, 1, 'the documentation self-test line');
  const forms = new Set(CORPUS.map(formOf));
  assert.deepEqual([...forms].sort(), ['bsd', 'buffer', 'rfc5424']);
  for (const line of CORPUS) assert.equal(lp.parse(line).tag, DENY_TAG, line);
});

test('parseDeny reads a structured-data deny line', () => {
  const line = DEV.find((l) => formOf(l) === 'rfc5424');
  assert.ok(line, 'a structured-data line in devserver-sample.txt');
  const d = parseDeny(line);
  assert.equal(d.line, line);
  assert.match(d.time, /^\d\d:\d\d:\d\d$/);
  assert.ok(d.src && d.dst && d.sport && d.dport, 'addresses and ports');
  assert.equal(d.proto, '6');
  assert.equal(d.policy, 'deny-inbound');
  assert.equal(d.from, 'untrust');
  assert.equal(d.to, 'trust');
  // application="UNKNOWN": the service is shown instead.
  assert.equal(d.app, 'junos-telnet');
  assert.equal(d.iface, 'ge-0/0/0.0');
  assert.equal(d.reason, 'policy deny');
});

test('parseDeny reads the documentation self-test line (no SD-ID, values with spaces)', () => {
  assert.deepEqual(parseDeny(DOCS[0]), {
    line: DOCS[0],
    time: '23:15:52',
    src: '192.168.7.0/24',
    sport: '16384',
    dst: '235.13.2.1/24',
    dport: '32768',
    proto: 'UDP',
    policy: 'Fake policy',
    from: 'Fake src zone',
    to: 'Fake dst zone',
    app: 'Fake application',
    iface: 'Fake packet incoming if',
    reason: 'Test reason',
  });
});

test('parseDeny reads a BSD text deny line by position', () => {
  const line = pick('bsd');
  const d = parseDeny(line);
  assert.match(line, /^[A-Z][a-z]{2} +\d{1,2} \d\d:\d\d:\d\d /);
  assert.equal(d.time, /\d\d:\d\d:\d\d/.exec(line)[0]);
  // "session denied src/sport->dst/dport 0x0 junos-telnet 6(0) deny-inbound untrust trust ..."
  assert.equal(d.proto, '6', 'from "6(0)"');
  assert.equal(d.app, 'junos-telnet', 'the field after the connection tag');
  assert.equal(d.policy, 'deny-inbound');
  assert.equal(d.from, 'untrust');
  assert.equal(d.to, 'trust');
  assert.equal(d.iface, 'ge-0/0/0.0');
});

test('parseDeny reads a security log buffer deny line (no protocol, no interface)', () => {
  const line = pick('buffer');
  const d = parseDeny(line);
  assert.match(line, /^\d{4}-\d\d-\d\d\.\d\d:\d\d:\d\d flowd: /);
  assert.equal(d.time, /\d\d:\d\d:\d\d/.exec(line)[0]);
  assert.equal(d.app, 'junos-telnet');
  assert.equal(d.policy, 'deny-inbound');
  assert.equal(d.from, 'untrust');
  assert.equal(d.to, 'trust');
  assert.equal(d.proto, null);
  assert.equal(d.iface, null);
  assert.equal(d.reason, null);
});

test('parseDeny and logparse.js read the same fields from every deny line of the corpus', () => {
  let compared = 0;
  for (const line of CORPUS) {
    const want = viaLogparse(line);
    const got = parseDeny(line);
    const form = formOf(line);
    for (const key of [...Object.keys(FIELD), 'app', 'time']) {
      // Known difference: parseDeny reads no reason from BSD text (below).
      if (form === 'bsd' && key === 'reason') continue;
      assert.equal(got[key], want[key], `${key} of ${line}`);
      compared += 1;
    }
  }
  assert.ok(compared > CORPUS.length * 10, `${compared} fields compared`);
});

test('known difference: parseDeny reads no reason from BSD text; logparse.js does', () => {
  // The tile does not show the reason, so this changes nothing on screen today. Pinned so that a
  // change to either parser is deliberate.
  const bsd = CORPUS.filter((line) => formOf(line) === 'bsd');
  assert.ok(bsd.length > 0);
  for (const line of bsd) {
    assert.equal(parseDeny(line).reason, null, line);
    assert.equal(lp.parse(line).fields.reason, 'policy deny', line);
  }
});

test('known difference: in BSD text parseDeny shows the service even when the application is known', () => {
  // Synthetic. The structured-data rule shows the application unless it is UNKNOWN; BSD text is read
  // by position, and the field after the connection tag is the service.
  const line =
    'Dec  9 10:00:00 fw-a RT_FLOW: RT_FLOW_SESSION_DENY: session denied 192.0.2.10/40000->198.51.100.80/80 ' +
    '0x0 junos-http 6(0) deny-web trust untrust HTTP UNKNOWN N/A(N/A) ge-0/0/1.0 No policy deny';
  assert.equal(lp.parse(line).fields.application, 'HTTP');
  assert.equal(viaLogparse(line).app, 'HTTP');
  assert.equal(parseDeny(line).app, 'junos-http');
});

test('parseDeny: synthetic lines for IPv6, ICMP, a known application, and reth and ae interfaces', () => {
  const v6 =
    'Dec  9 10:00:01 fw-a RT_FLOW: RT_FLOW_SESSION_DENY: session denied 2001:db8::5/51000->2001:db8:1::10/443 ' +
    '0x0 junos-https 6(0) deny-v6 trust untrust UNKNOWN UNKNOWN N/A(N/A) reth0.0 No policy deny';
  const icmp =
    'Dec  9 10:00:02 fw-a RT_FLOW: RT_FLOW_SESSION_DENY: session denied 192.0.2.10/0->198.51.100.1/0 ' +
    '0x0 icmp 1(8) deny-icmp trust untrust UNKNOWN UNKNOWN N/A(N/A) ge-0/0/1.0 No policy deny';
  const sd =
    '<14>1 2026-12-09T10:00:03.000Z fw-a RT_FLOW - RT_FLOW_SESSION_DENY [junos@2636.1.1.1.2.129 source-address="192.0.2.10" ' +
    'source-port="40000" destination-address="198.51.100.80" destination-port="80" connection-tag="0" service-name="junos-http" ' +
    'protocol-id="6" icmp-type="0" policy-name="deny-web" source-zone-name="trust" destination-zone-name="untrust" application="HTTP" ' +
    'nested-application="UNKNOWN" username="N/A" roles="N/A" packet-incoming-interface="ae0.100" encrypted="No" reason="policy deny" ' +
    'session-id-32="7"] session denied 192.0.2.10/40000->198.51.100.80/80';
  const a = parseDeny(v6);
  assert.deepEqual([a.time, a.src, a.sport, a.dst, a.dport, a.proto, a.iface], ['10:00:01', '2001:db8::5', '51000', '2001:db8:1::10', '443', '6', 'reth0.0']);
  const b = parseDeny(icmp);
  assert.deepEqual([b.sport, b.dport, b.proto, b.app, b.policy], ['0', '0', '1', 'icmp', 'deny-icmp']);
  const c = parseDeny(sd);
  assert.deepEqual([c.time, c.app, c.iface, c.reason], ['10:00:03', 'HTTP', 'ae0.100', 'policy deny']);
  for (const line of [v6, icmp, sd]) {
    const want = viaLogparse(line);
    const got = parseDeny(line);
    for (const key of [...Object.keys(FIELD), 'app', 'time']) {
      if (formOf(line) === 'bsd' && key === 'reason') continue;
      assert.equal(got[key], want[key], `${key} of ${line}`);
    }
  }
});

test('parseDeny: a line that is not a deny gives no fields, only its time', () => {
  const line = 'Dec  9 10:00:04 fw-a mgd[1402]: UI_COMMIT_COMPLETED: commit complete';
  const d = parseDeny(line);
  assert.equal(d.line, line);
  assert.equal(d.time, '10:00:04');
  for (const key of [...Object.keys(FIELD), 'app']) assert.equal(d[key], null, key);
  assert.equal(parseDeny('').time, null);
});
