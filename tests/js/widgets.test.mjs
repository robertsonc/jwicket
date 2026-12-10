// Tests for the pure helpers of three widgets, without a DOM: flowModel() in widgets/flowdiagram.js
// (the Sessions detail diagram), scaleFor() in widgets/sparkline.js (the vertical scale of a trend
// line) and gaugeReading() in widgets/gauge.js (the 70 % and 90 % levels of the ring). The session
// rows are synthetic, in the shape jwicket/junos/sessions.py gives /api/sessions rows, with
// documentation and RFC 1918 addresses. Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { flowModel } from '../../src/jwicket/static/js/widgets/flowdiagram.js';
import { scaleFor } from '../../src/jwicket/static/js/widgets/sparkline.js';
import { CRIT_AT, WARN_AT, gaugeReading } from '../../src/jwicket/static/js/widgets/gauge.js';

// ---- flowModel ---------------------------------------------------------------------------------

/** One wing of a session row, as sessions.py _wing() gives it. */
function wing(direction, src, sport, dst, dport, iface, packets, bytes) {
  return { direction, src, sport, dst, dport, proto: 'tcp', iface, packets, bytes, tunnel: '0', extra: {} };
}

/** A session row as sessions.py _session() gives it; `nat` is the server's comparison of the wings. */
function row(inbound, outbound, nat, extra = {}) {
  return {
    id: '155177', session_id: '155177', location: null, status: 'Normal', state: null, validity: 'Valid',
    policy: 'allow-web', policy_index: '5', timeout: 1800, configured_timeout: 1800, start_time: null, duration: 12,
    application: 'junos-https', in: inbound, out: outbound, nat, extra: {}, ...extra,
  };
}

const CLIENT = { ip: '10.10.0.12', port: 44787 };
const TARGET = { ip: '198.51.100.20', port: 8443 };
const IN = wing('In', CLIENT.ip, CLIENT.port, TARGET.ip, TARGET.port, 'ge-0/0/1.0', 12, 2048);
const ZONES = { from: 'trust', to: 'untrust' };

test('flowModel: two wings, no NAT: the reverse wing mirrors the forward one', () => {
  const out = wing('Out', TARGET.ip, TARGET.port, CLIENT.ip, CLIENT.port, 'ge-0/0/0.0', 10, 9000);
  const m = flowModel(row(IN, out, { source: false, destination: false }), ZONES);
  assert.equal(m.oneWing, false);
  assert.deepEqual(m.client, CLIENT);
  assert.deepEqual(m.target, TARGET);
  assert.deepEqual(m.server, TARGET, 'the server answers from the address the client asked for');
  assert.deepEqual(m.seenAs, CLIENT, 'and sees the client as it is');
  assert.equal(m.snat, false);
  assert.equal(m.dnat, false);
  assert.deepEqual(m.ingress, { iface: 'ge-0/0/1.0', zone: 'trust' });
  assert.deepEqual(m.egress, { iface: 'ge-0/0/0.0', zone: 'untrust' });
  assert.deepEqual(m.fwd, { packets: 12, bytes: 2048 });
  assert.deepEqual(m.rev, { packets: 10, bytes: 9000 });
  assert.equal(m.id, '155177');
  assert.equal(m.proto, 'tcp');
  assert.equal(m.app, 'junos-https');
  assert.equal(m.policy, 'allow-web');
  assert.equal(m.policyIndex, '5');
  assert.equal(m.policyPos, null);
  assert.equal(m.ended, false);
});

test('flowModel: source NAT: the server sees the translated source', () => {
  const out = wing('Out', TARGET.ip, TARGET.port, '203.0.113.2', 50147, 'ge-0/0/0.0', 10, 9000);
  const m = flowModel(row(IN, out, { source: true, destination: false }), ZONES);
  assert.equal(m.snat, true);
  assert.equal(m.dnat, false);
  assert.deepEqual(m.client, CLIENT, 'the client is the forward wing\'s source');
  assert.deepEqual(m.seenAs, { ip: '203.0.113.2', port: 50147 });
  assert.deepEqual(m.server, TARGET);
});

test('flowModel: destination NAT: the reverse wing names the real server', () => {
  const inbound = wing('In', '203.0.113.200', 23394, '203.0.113.10', 443, 'ge-0/0/0.0', 255, 178057);
  const out = wing('Out', '10.20.0.10', 443, '203.0.113.200', 23394, 'ge-0/0/2.0', 3179, 2225023);
  const m = flowModel(row(inbound, out, { source: false, destination: true }, { policy: 'publish-web' }), { from: 'untrust', to: 'dmz' });
  assert.equal(m.snat, false);
  assert.equal(m.dnat, true);
  assert.deepEqual(m.target, { ip: '203.0.113.10', port: 443 }, 'what the client asked for');
  assert.deepEqual(m.server, { ip: '10.20.0.10', port: 443 }, 'who answered');
  assert.deepEqual(m.seenAs, { ip: '203.0.113.200', port: 23394 });
  assert.deepEqual(m.egress, { iface: 'ge-0/0/2.0', zone: 'dmz' });
});

test('flowModel: source and destination NAT, and a port-only translation, are read off the wings', () => {
  const both = wing('Out', '10.20.0.10', 8080, '203.0.113.2', 61000, 'ge-0/0/2.0', 1, 60);
  const m = flowModel(row(IN, both, { source: true, destination: true }), ZONES);
  assert.equal(m.snat, true);
  assert.equal(m.dnat, true);
  // The model compares the wings itself, so a row without the server's flags shows the same.
  const noFlags = flowModel(row(IN, both, undefined), ZONES);
  assert.equal(noFlags.snat, true);
  assert.equal(noFlags.dnat, true);
  // Only the port changed (port address translation on the source): still source NAT.
  const pat = wing('Out', TARGET.ip, TARGET.port, CLIENT.ip, 1024, 'ge-0/0/0.0', 1, 60);
  const p = flowModel(row(IN, pat, {}), ZONES);
  assert.equal(p.snat, true);
  assert.equal(p.dnat, false);
  // Ports as text and as numbers compare equal.
  const textPorts = wing('Out', TARGET.ip, String(TARGET.port), CLIENT.ip, String(CLIENT.port), 'ge-0/0/0.0', 1, 60);
  const t = flowModel(row(IN, textPorts, {}), ZONES);
  assert.equal(t.snat, false);
  assert.equal(t.dnat, false);
});

test('flowModel: one wing: no reverse wing to read, so NAT comes from the row\'s flags only', () => {
  const m = flowModel(row(IN, null, { source: false, destination: false }), ZONES);
  assert.equal(m.oneWing, true);
  assert.deepEqual(m.server, TARGET, 'the server is taken to be the address asked for');
  assert.deepEqual(m.seenAs, CLIENT);
  assert.equal(m.snat, false);
  assert.equal(m.dnat, false);
  assert.deepEqual(m.egress, { iface: null, zone: 'untrust' });
  assert.deepEqual(m.rev, { packets: null, bytes: null });
  assert.equal(m.proto, 'tcp');
  const snat = flowModel(row(IN, null, { source: true, destination: false }), ZONES);
  assert.equal(snat.snat, true);
  assert.equal(snat.dnat, false);
  assert.deepEqual(snat.seenAs, CLIENT, 'the translated source is not known without the reverse wing');
  const dnat = flowModel(row(IN, null, { source: false, destination: true }), ZONES);
  assert.equal(dnat.dnat, true);
  assert.deepEqual(dnat.server, TARGET, 'the real server is not known without the reverse wing');
  assert.equal(flowModel(row(IN, null, undefined), ZONES).snat, false, 'no flags and one wing: no NAT shown');
});

test('flowModel: id, protocol, zones, evaluation position and ended', () => {
  const out = wing('Out', TARGET.ip, TARGET.port, CLIENT.ip, CLIENT.port, 'ge-0/0/0.0', 1, 60);
  const noProto = { ...IN, proto: null };
  const m = flowModel(row(noProto, { ...out, proto: 'udp' }, {}, { session_id: null, id: 'node0:155177', _ended: true }), {
    from: 'trust', to: 'untrust', position: { n: 3, of: 12, where: 'zone' },
  });
  assert.equal(m.id, 'node0:155177', 'the row id when there is no session id');
  assert.equal(m.proto, 'udp', 'from the reverse wing when the forward one has none');
  assert.deepEqual(m.policyPos, { n: 3, of: 12, where: 'zone' });
  assert.equal(m.ended, true);
  const bare = flowModel(row(IN, out, {}));
  assert.deepEqual(bare.ingress, { iface: 'ge-0/0/1.0', zone: null }, 'no zones given: none shown');
  assert.equal(bare.egress.zone, null);
  assert.equal(flowModel(row(IN, out, {}), { position: { n: Number.NaN, of: 12 } }).policyPos, null);
  assert.equal(flowModel(row(IN, out, {}), { position: { of: 12 } }).policyPos, null);
});

// ---- scaleFor ----------------------------------------------------------------------------------

/** [lo, hi] within a rounding error. */
function near(got, want, what) {
  assert.ok(Array.isArray(got) && got.length === 2, `${what}: ${JSON.stringify(got)}`);
  for (let i = 0; i < 2; i += 1) assert.ok(Math.abs(got[i] - want[i]) < 1e-9, `${what}: ${JSON.stringify(got)} is not ${JSON.stringify(want)}`);
}

test('scaleFor: no finite value, no scale', () => {
  assert.equal(scaleFor([]), null);
  assert.equal(scaleFor(null), null);
  assert.equal(scaleFor(undefined), null);
  assert.equal(scaleFor([Number.NaN, 'x', Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY]), null);
  assert.equal(scaleFor([], { min: 0, max: 100 }), null, 'fixed ends do not make a scale without data');
});

test('scaleFor: a constant series gets a span of 20 % of its value, at least 1', () => {
  near(scaleFor([151, 151, 151]), [135.9, 166.1], 'flat 151');
  near(scaleFor([2, 2]), [1.5, 2.5], 'flat 2: the span is at least 1');
  near(scaleFor([-10, -10]), [-11, -9], 'flat -10: negative values are centred too');
  // Counts never go below the floor: a flat 0 lies on the baseline, a flat 151 sits higher up.
  near(scaleFor([0, 0, 0]), [0, 1], 'flat 0');
  near(scaleFor([0.1, 0.1]), [0, 1], 'flat 0.1');
});

test('scaleFor: noise stays a gentle slope, and the data is always inside the scale', () => {
  near(scaleFor([133, 138]), [121.7, 149.3], '133 -> 138');
  near(scaleFor([0, 2]), [0, 2], '0 -> 2');
  near(scaleFor([-5, 5]), [-5, 5], 'a series below zero is not moved to the floor');
  const series = [[1], [0, 0, 1], [3, 5, 4, 8], [133, 138, 135], [1e6, 1e6 + 3], [-3, -1], [-2, 7], [0.25, 0.5]];
  for (const values of series) {
    const [lo, hi] = scaleFor(values);
    const dataLo = Math.min(...values);
    const dataHi = Math.max(...values);
    const what = JSON.stringify(values);
    assert.ok(lo <= dataLo && hi >= dataHi, `${what} inside [${lo}, ${hi}]`);
    assert.ok(hi - lo >= 1 - 1e-9, `${what}: span at least 1`);
    assert.ok(hi - lo >= 0.2 * Math.max(Math.abs(dataLo), Math.abs(dataHi)) - 1e-9, `${what}: span at least 20 % of the largest value`);
    if (dataLo >= 0) assert.ok(lo >= 0, `${what}: never below the floor`);
  }
});

test('scaleFor: a fixed min or max pins that end of the axis', () => {
  near(scaleFor([3, 5, 4, 8], { min: 0 }), [0, 8], 'min 0');
  near(scaleFor([10, 10], { min: 0 }), [0, 10], 'min 0, flat 10');
  near(scaleFor([0, 0], { min: 0 }), [0, 1], 'min 0, flat 0');
  near(scaleFor([20, 30], { max: 100 }), [20, 100], 'max 100');
  near(scaleFor([95, 95], { max: 100 }), [81, 100], 'max 100, flat 95');
  near(scaleFor([1, 2], { min: 0, max: 100 }), [0, 100], 'min and max');
  near(scaleFor([150], { min: 0, max: 100 }), [0, 100], 'a value outside fixed ends does not move them');
  // A max that is not above the min is replaced by min + span.
  near(scaleFor([5, 5], { min: 10, max: 10 }), [10, 11], 'max equal to min');
  near(scaleFor([7], { min: 10, max: 5 }), [10, 11.4], 'max below min');
});

test('scaleFor: values that are not finite numbers are left out; numeric text counts', () => {
  assert.deepEqual(scaleFor([1, Number.NaN, 3, 'x']), scaleFor([1, 3]));
  near(scaleFor([1, 3]), [1, 3], '1 -> 3');
  assert.deepEqual(scaleFor(['3', '5']), scaleFor([3, 5]));
});

// ---- gaugeReading ------------------------------------------------------------------------------

test('gauge: the levels change at 70 % and 90 %, as the tick marks say', () => {
  assert.equal(WARN_AT, 0.7);
  assert.equal(CRIT_AT, 0.9);
  assert.ok(WARN_AT < CRIT_AT);
});

test('gaugeReading: warn from exactly WARN_AT, crit from exactly CRIT_AT', () => {
  const level = (v, m) => gaugeReading(v, m).level;
  assert.equal(level(0, 10), 'ok');
  assert.equal(level(6, 10), 'ok');
  assert.equal(level(7, 10), 'warn', '70 % is warn');
  assert.equal(level(8, 10), 'warn');
  assert.equal(level(9, 10), 'crit', '90 % is crit');
  assert.equal(level(10, 10), 'crit');
  assert.equal(level(69, 100), 'ok');
  assert.equal(level(70, 100), 'warn');
  assert.equal(level(89, 100), 'warn');
  assert.equal(level(90, 100), 'crit');
  assert.equal(level(699, 1000), 'ok');
  assert.equal(level(899, 1000), 'warn');
  // A session table of 524,288: 70 % is 367,001.6 sessions and 90 % is 471,859.2.
  assert.equal(level(367001, 524288), 'ok');
  assert.equal(level(367002, 524288), 'warn');
  assert.equal(level(471859, 524288), 'warn');
  assert.equal(level(471860, 524288), 'crit');
});

test('gaugeReading: the fraction is held to 0..1, and 0 is a reading', () => {
  assert.deepEqual(gaugeReading(0, 524288), { known: true, frac: 0, level: 'ok' });
  assert.deepEqual(gaugeReading(600000, 524288), { known: true, frac: 1, level: 'crit' });
  assert.deepEqual(gaugeReading(-5, 100), { known: true, frac: 0, level: 'ok' });
  assert.deepEqual(gaugeReading(25, 100), { known: true, frac: 0.25, level: 'ok' });
  assert.deepEqual(gaugeReading('165', '524288'), { known: true, frac: 165 / 524288, level: 'ok' }, 'numeric text');
});

test('gaugeReading: no value, or no usable maximum, is idle', () => {
  const cases = [
    [null, 100], [undefined, 100], [Number.NaN, 100], ['n/a', 100], [Number.POSITIVE_INFINITY, 100],
    [5, 0], [5, -1], [5, null], [5, undefined], [5, Number.POSITIVE_INFINITY], [5, 'max'],
  ];
  for (const [v, m] of cases) {
    assert.deepEqual(gaugeReading(v, m), { known: false, frac: 0, level: 'idle' }, `${String(v)} of ${String(m)}`);
  }
});
