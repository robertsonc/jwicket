// ha.js: what the high-availability chips and badges say (Spec 001, the `ha` field notes).
//
// The server reports the configured mode (`ha.mode`), what it checked (`ha.checks`: the chassis
// cluster status read and the Multinode HA settings, each a closed set) and why the mode is what it is
// (`ha.message`, written by J-Wicket from those checks, never device text). For Multinode HA it also
// says that the mode comes from the configuration (`basis`) and that peer health was not checked
// (`peer_health`). These helpers keep the configured mode apart from peer health and give every chip
// and badge its reason. Pure: no DOM, so tests/js/ha.test.mjs runs them under node.

import { plain } from './format.js';

const PEER_HEALTH = {
  'not-checked': { text: 'not checked', title: 'J-Wicket shows this device only: it did not check the peer device or failover.' },
};

/** Why the HA mode is what it is: the server's reason, or, for a cluster reply, one written here. */
export function haReason(ha) {
  if (!ha) return 'High availability was not reported.';
  if (ha.message) return plain(ha.message);
  if (ha.mode === 'chassis-cluster') return 'Read from the chassis cluster status. Which node serves this page is not reported.';
  return 'J-Wicket did not report why.';
}

/** Peer health, shown apart from the configured mode: `{text, title}` for Multinode HA, else null. */
export function peerHealth(ha) {
  if (!ha || ha.mode !== 'mnha') return null;
  return PEER_HEALTH[ha.peer_health] || { text: 'not reported', title: 'J-Wicket did not say whether peer health was checked.' };
}

/** The configured mode as the device panel words it. */
export function haModeLabel(ha) {
  if (!ha) return 'Not reported';
  if (ha.status && ha.status !== 'ok') return 'Unknown';
  if (ha.mode === 'standalone') return 'Standalone';
  if (ha.mode === 'chassis-cluster') return 'Chassis cluster';
  if (ha.mode === 'mnha') return ha.basis === 'configuration' ? 'Multinode High Availability, configured' : 'Multinode High Availability';
  return 'Unknown';
}

/**
 * The top-bar chip: a short configured-mode label ("standalone", "RG0 primary node0", "MNHA"), its
 * class, and the reason as its title. Device text (node names, the cluster ID) is in `text`; the
 * caller shows it through dom.vis().
 */
export function haSummary(ha) {
  const title = haReason(ha);
  if (!ha) return { text: 'HA ?', cls: '', title };
  if (ha.status && ha.status !== 'ok') return { text: `HA ${ha.status}`, cls: '', title };
  if (ha.mode === 'standalone') return { text: 'standalone', cls: '', title };
  if (ha.mode === 'chassis-cluster') {
    const rg0 = (ha.redundancy_groups || []).find((g) => String(g.id) === '0');
    const primary = rg0 && (rg0.nodes || []).find((n) => String(n.status || '').toLowerCase() === 'primary');
    return { text: primary ? `RG0 primary ${primary.name}` : `cluster ${ha.cluster_id || ''}`.trim(), cls: 'cluster', title };
  }
  if (ha.mode === 'mnha') return { text: 'MNHA', cls: 'cluster', title };
  return { text: 'HA unknown', cls: '', title };
}

/**
 * The Overview device card's badge: the same modes in longer words, with the reason as its title.
 * `device` is true when `text` holds device data (the cluster ID).
 */
export function haBadge(ha) {
  const title = haReason(ha);
  if (!ha) return { text: 'HA ?', cls: '', title, device: false };
  if (ha.status && ha.status !== 'ok') return { text: `HA ${ha.status}`, cls: '', title, device: false };
  if (ha.mode === 'standalone') return { text: 'standalone', cls: '', title, device: false };
  if (ha.mode === 'chassis-cluster') return { text: `chassis cluster${ha.cluster_id ? ` ${ha.cluster_id}` : ''}`, cls: 'cluster', title, device: true };
  if (ha.mode === 'mnha') return { text: 'multinode HA', cls: 'cluster', title, device: false };
  return { text: 'HA unknown', cls: '', title, device: false };
}
