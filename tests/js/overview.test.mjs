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
/** The one line of devserver-sample.txt in `form` that holds `text`; fails if there is not exactly one. */
function devLine(form, text) {
  const found = DEV.filter((line) => formOf(line) === form && line.includes(text));
  assert.equal(found.length, 1, `one ${form} line in devserver-sample.txt with ${text}`);
  return found[0];
}

test('the corpus holds deny lines in all three forms', () => {
  assert.equal(DOCS.length, 1, 'the documentation self-test line');
  const forms = new Set(CORPUS.map(formOf));
  assert.deepEqual([...forms].sort(), ['bsd', 'buffer', 'rfc5424']);
  for (const line of CORPUS) assert.equal(lp.parse(line).tag, DENY_TAG, line);
});

test('parseDeny reads a structured-data deny line', () => {
  const line = devLine('rfc5424', '198.51.100.66/17821->203.0.113.2/3389');
  assert.deepEqual(parseDeny(line), {
    line,
    time: '07:55:00',
    src: '198.51.100.66',
    sport: '17821',
    dst: '203.0.113.2',
    dport: '3389',
    proto: '6',
    policy: 'deny-inbound',
    from: 'untrust',
    to: 'trust',
    // application="UNKNOWN": the service is shown instead.
    app: 'junos-telnet',
    iface: 'ge-0/0/0.0',
    reason: 'policy deny',
  });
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
  // "session denied src/sport->dst/dport 0x0 junos-telnet 6(0) deny-inbound untrust trust ..."
  const line = devLine('bsd', '198.51.100.7/60229->203.0.113.2/445');
  assert.match(line, /^[A-Z][a-z]{2} +\d{1,2} \d\d:\d\d:\d\d /);
  assert.deepEqual(parseDeny(line), {
    line,
    time: '07:47:50',
    src: '198.51.100.7',
    sport: '60229',
    dst: '203.0.113.2',
    dport: '445',
    proto: '6', // from "6(0)"
    policy: 'deny-inbound',
    from: 'untrust',
    to: 'trust',
    app: 'junos-telnet', // the field after the connection tag
    iface: 'ge-0/0/0.0',
    reason: null, // a known difference from logparse.js (below)
  });
});

test('parseDeny reads a security log buffer deny line (no protocol, no interface)', () => {
  const line = devLine('buffer', '198.51.100.66/48897->203.0.113.2/1433');
  assert.match(line, /^\d{4}-\d\d-\d\d\.\d\d:\d\d:\d\d flowd: /);
  assert.deepEqual(parseDeny(line), {
    line,
    time: '08:01:52',
    src: '198.51.100.66',
    sport: '48897',
    dst: '203.0.113.2',
    dport: '1433',
    proto: null,
    policy: 'deny-inbound',
    from: 'untrust',
    to: 'trust',
    app: 'junos-telnet',
    iface: null,
    reason: null,
  });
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
  assert.deepEqual(parseDeny(line), {
    line,
    time: '10:00:00',
    src: '192.0.2.10',
    sport: '40000',
    dst: '198.51.100.80',
    dport: '80',
    proto: '6',
    policy: 'deny-web',
    from: 'trust',
    to: 'untrust',
    app: 'junos-http', // the service, although the application is HTTP
    iface: 'ge-0/0/1.0',
    reason: null, // the other known difference
  });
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
  // The whole result of each line, read from the line itself.
  assert.deepEqual(parseDeny(v6), {
    line: v6,
    time: '10:00:01',
    src: '2001:db8::5',
    sport: '51000',
    dst: '2001:db8:1::10',
    dport: '443',
    proto: '6',
    policy: 'deny-v6',
    from: 'trust',
    to: 'untrust',
    app: 'junos-https', // application UNKNOWN: the service
    iface: 'reth0.0',
    reason: null, // BSD text: the known difference
  });
  assert.deepEqual(parseDeny(icmp), {
    line: icmp,
    time: '10:00:02',
    src: '192.0.2.10',
    sport: '0',
    dst: '198.51.100.1',
    dport: '0',
    proto: '1', // from "1(8)"
    policy: 'deny-icmp',
    from: 'trust',
    to: 'untrust',
    app: 'icmp',
    iface: 'ge-0/0/1.0',
    reason: null, // BSD text: the known difference
  });
  assert.deepEqual(parseDeny(sd), {
    line: sd,
    time: '10:00:03',
    src: '192.0.2.10',
    sport: '40000',
    dst: '198.51.100.80',
    dport: '80',
    proto: '6',
    policy: 'deny-web',
    from: 'trust',
    to: 'untrust',
    app: 'HTTP', // application known: shown instead of the service
    iface: 'ae0.100',
    reason: 'policy deny',
  });
  for (const line of [v6, icmp, sd]) {
    const want = viaLogparse(line);
    const got = parseDeny(line);
    for (const key of [...Object.keys(FIELD), 'app', 'time']) {
      if (formOf(line) === 'bsd' && key === 'reason') {
        // The known difference: logparse.js reads the reason that parseDeny leaves out.
        assert.equal(want.reason, 'policy deny', line);
        continue;
      }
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
