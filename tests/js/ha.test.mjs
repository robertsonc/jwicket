// Tests for src/jwicket/static/js/ha.js: the HA chip (top bar) and badge (Overview) texts, with the
// reason on every one and peer health kept apart from the configured mode. The payloads are the
// shapes api._read_ha returns (tests/test_ha_evidence.py). Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import * as ha from '../../src/jwicket/static/js/ha.js';

const STANDALONE = {
  status: 'ok', mode: 'standalone',
  message: 'Chassis cluster is not enabled. Multinode HA is deactivated in the configuration.',
  checks: { cluster: 'not-enabled', mnha: 'deactivated' },
};
const UNKNOWN = {
  status: 'ok', mode: 'unknown',
  message: 'Chassis cluster is not enabled. Multinode HA settings were not read: your login class may not view the configuration.',
  checks: { cluster: 'not-enabled', mnha: 'not-read' },
};
const MNHA_DENIED = {
  status: 'denied', mode: 'unknown',
  message: 'Chassis cluster is not enabled. Multinode HA settings were not read: your login class may not view [edit chassis high-availability].',
  checks: { cluster: 'not-enabled', mnha: 'denied' },
};
const MNHA = {
  status: 'ok', mode: 'mnha', basis: 'configuration', peer_health: 'not-checked',
  message: 'Multinode High Availability is configured. J-Wicket shows only this independent node. In a two-node deployment, this is one of two independent devices. Peer health and failover were not checked.',
  checks: { cluster: 'not-enabled', mnha: 'configured' },
};
const CLUSTER = {
  status: 'ok', mode: 'chassis-cluster', cluster_id: '7', local_node: null,
  redundancy_groups: [{ id: '0', nodes: [{ name: 'node0', priority: '200', status: 'primary' }, { name: 'node1', priority: '100', status: 'secondary' }] }],
  checks: { cluster: 'cluster', mnha: 'skipped' },
};

test('chip: the configured mode, with the reason as the title of every chip', () => {
  assert.deepEqual(ha.haSummary(STANDALONE), { text: 'standalone', cls: '', title: STANDALONE.message });
  assert.deepEqual(ha.haSummary(UNKNOWN), { text: 'HA unknown', cls: '', title: UNKNOWN.message });
  assert.deepEqual(ha.haSummary(MNHA_DENIED), { text: 'HA denied', cls: '', title: MNHA_DENIED.message });
  assert.deepEqual(ha.haSummary(MNHA), { text: 'MNHA', cls: 'cluster', title: MNHA.message });
  assert.deepEqual(ha.haSummary(CLUSTER), {
    text: 'RG0 primary node0', cls: 'cluster',
    title: 'Read from the chassis cluster status. Which node serves this page is not reported.',
  });
  assert.equal(ha.haSummary({ ...CLUSTER, redundancy_groups: [] }).text, 'cluster 7');
  assert.equal(ha.haSummary(null).text, 'HA ?');
  for (const p of [STANDALONE, UNKNOWN, MNHA_DENIED, MNHA, CLUSTER, null, {}]) assert.ok(ha.haSummary(p).title, JSON.stringify(p));
});

test('chip: standalone carries its evidence and is never shown as uncertain', () => {
  // The server says standalone only with both checks positive; the reason is always there now.
  assert.equal(ha.haSummary(STANDALONE).text, 'standalone');
  assert.notEqual(ha.haSummary(STANDALONE).text, 'standalone?');
});

test('badge: longer words, the reason as the title, device text marked', () => {
  assert.deepEqual(ha.haBadge(STANDALONE), { text: 'standalone', cls: '', title: STANDALONE.message, device: false });
  assert.deepEqual(ha.haBadge(UNKNOWN), { text: 'HA unknown', cls: '', title: UNKNOWN.message, device: false });
  assert.deepEqual(ha.haBadge(MNHA_DENIED), { text: 'HA denied', cls: '', title: MNHA_DENIED.message, device: false });
  assert.deepEqual(ha.haBadge(MNHA), { text: 'multinode HA', cls: 'cluster', title: MNHA.message, device: false });
  const cluster = ha.haBadge(CLUSTER);
  assert.equal(cluster.text, 'chassis cluster 7');
  assert.equal(cluster.device, true);
  assert.ok(cluster.title);
  for (const p of [STANDALONE, UNKNOWN, MNHA_DENIED, MNHA, CLUSTER, null, {}]) assert.ok(ha.haBadge(p).title, JSON.stringify(p));
});

test('peer health is apart from the configured mode, and only for Multinode HA', () => {
  assert.deepEqual(ha.peerHealth(MNHA), {
    text: 'not checked',
    title: 'J-Wicket shows this device only: it did not check the peer device or failover.',
  });
  assert.equal(ha.peerHealth({ ...MNHA, peer_health: undefined }).text, 'not reported');
  for (const p of [STANDALONE, UNKNOWN, MNHA_DENIED, CLUSTER, null]) assert.equal(ha.peerHealth(p), null);
  // The mode label says where the mode came from, not that the pair is healthy.
  assert.equal(ha.haModeLabel(MNHA), 'Multinode High Availability, configured');
  assert.doesNotMatch(ha.haSummary(MNHA).text + ha.haBadge(MNHA).text, /health|healthy|ok/i);
});

test('device-panel mode labels', () => {
  assert.equal(ha.haModeLabel(STANDALONE), 'Standalone');
  assert.equal(ha.haModeLabel(UNKNOWN), 'Unknown');
  assert.equal(ha.haModeLabel(MNHA_DENIED), 'Unknown');
  assert.equal(ha.haModeLabel(CLUSTER), 'Chassis cluster');
  assert.equal(ha.haModeLabel(null), 'Not reported');
});

test('reasons are shown as plain text: a control character in a message becomes visible', () => {
  const odd = { status: 'ok', mode: 'unknown', message: 'Chassis cluster is not enabled.‮' };
  assert.equal(ha.haReason(odd), 'Chassis cluster is not enabled.<U+202E>');
  assert.equal(ha.haSummary(odd).title, 'Chassis cluster is not enabled.<U+202E>');
});
