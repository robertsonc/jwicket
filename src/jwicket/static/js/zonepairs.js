// Sessions -> ordered zone pairs (Spec 009). No DOM or reads. Keep only one
// previous observation per surviving primary. Filter and group AFTER differencing.
const counter = n => Number.isSafeInteger(n) && n >= 0 ? n : null;
const present = x => x != null && x !== '';
const wings = ['in', 'out'];
const tuple = w => w && [w.src, w.sport, w.dst, w.dport, w.proto, w.iface];
const fingerprint = r => JSON.stringify([r.location, r.session_id, r._role,
  r.policy, r.policy_index, tuple(r.in), tuple(r.out)]);


export function zoneIssue(z) {
  if (!z) return 'No matching policy';
  if (z.global) return 'Global policy';
  if (z.ambiguous) return 'Ambiguous policy name';
  if (z.inactive) return 'Inactive policy';
  if (!z.from || !z.to || z.fromAll?.length !== 1 || z.toAll?.length !== 1) return 'No unique zone pair';
  return null;
}

export function application(row) {
  const label = String(row.application ?? '').trim();
  return !label || /^(?:junos:)?unknown$/i.test(label) ? null : label;
}

function snap(r, stamp) {
  const age = counter(r.duration);
  return {
    key: fingerprint(r), start: present(r.start_time) ? String(r.start_time) : null,
    age, estimated: age === null ? null : stamp - age * 1000,
    in: [counter(r.in?.packets), counter(r.in?.bytes)],
    out: [counter(r.out?.packets), counter(r.out?.bytes)]
  };
}

function continuous(a, b) {
  if (!a || a.key !== b.key) return false;
  if (a.age !== null && b.age !== null && b.age < a.age) return false;
  if (a.start !== null || b.start !== null) return a.start !== null && a.start === b.start;
  return a.estimated !== null && b.estimated !== null && Math.abs(a.estimated - b.estimated) <= 2000;
}

function rate(before, now, seconds, factor) {
  if (before == null || now === null || now < before || !(seconds > 0)) return null;
  const value = factor * (now - before) / seconds;
  return Number.isFinite(value) ? value : null;
}

function measure(prev, next, seconds, ok) {
  const data = {};
  for (const w of wings) {
    data[w] = {
      pps: rate(ok ? prev[w][0] : null, next[w][0], seconds, 1),
      bps: rate(ok ? prev[w][1] : null, next[w][1], seconds, 8)
    };
  }
  return data;
}

// The table deduplicates id before applying its HA rules. Inspect the raw list
// too, so two occurrences of one location-qualified id cannot silently become one.
export function classify(raw, marked) {
  const missing = [], duplicates = [], backups = [], unique = [], unresolved = [];
  const seen = new Set(), repeated = new Set(), bySession = new Map();
  for (const row of raw) {
    if (!present(row?.id)) { missing.push(row); continue; }
    const id = String(row.id);
    if (seen.has(id)) repeated.add(id);
    seen.add(id);
  }
  if (repeated.size) {
    for (const row of raw) if (row && repeated.has(String(row.id))) duplicates.push(row);
  }
  for (const row of marked) {
    if (!present(row.id) || row._ended || repeated.has(String(row.id))) continue;
    if (row._backup || row._role === 'backup') { backups.push(row); continue; }
    const key = String(row.session_id ?? row.id);
    if (!bySession.has(key)) bySession.set(key, []);
    bySession.get(key).push(row);
  }
  for (const rows of bySession.values()) {
    if (rows.length === 1) unique.push(rows[0]);
    else unresolved.push(...rows);
  }
  return { unique, backups, missing, duplicates, unresolved };
}

// Match the browser's request timeout (api.js). A slow read may keep a
// counter baseline, never live rates, for at most this long.
const MAX_COLLECTION_MS = 30000;

// performance.now() can stop while the computer sleeps (documented for browsers outside Windows).
// The server's read times keep counting. When they advance this much more than the receipt clock,
// the counters cover a longer time than the measured interval, so it cannot give a rate (#175).
// Delivery jitter and whole-second read times should stay below it (inferred).
export const MAX_RECEIPT_LAG_MS = 5000;

export class SessionSamples {
  constructor() { this.reset(); }

  reset() {
    this.scope = this.stamp = null;
    this.discard();
  }

  // Keep the last stamp on expiry so replaying it cannot revive a sample.
  discard() {
    this.last = new Map();
    this.at = this.sample = null;
    this.deadline = this.collectUntil = 0;
  }

  // Sessions waits after each reply. Count one timely request's collection
  // time separately from that wait. A replacement cannot inherit the hold.
  begin(startedAt) {
    if (this.at === null) return false;
    if (this.collectUntil || !Number.isFinite(startedAt) || startedAt < this.at || startedAt >= this.deadline) {
      this.discard();
      return true;
    }
    this.collectUntil = startedAt + MAX_COLLECTION_MS;
    return false;
  }

  // Return true only when the widget needs to change. At the display
  // deadline drop the rate sample and keep only compact counters during
  // a timely read. The widget can still project the table's own rows.
  expire(at) {
    if (this.at === null) return false;
    if (at < this.deadline && (!this.collectUntil || at < this.collectUntil)) return false;
    const visible = this.sample !== null;
    this.sample = null;
    if (at < this.collectUntil) return visible;
    this.discard();
    return true;
  }

  // Monotonic receipt time for rates. The server's whole-second read time
  // detects cached replies, which must not extend the original deadline.
  observe({ scope, at, readAt, ttl, table, marked, reused = false }) {
    const stamp = Date.parse(readAt);
    if (!present(scope) || !Number.isFinite(at) || !Number.isFinite(stamp) ||
        table?.status !== 'ok' || table.truncated !== false || !Array.isArray(table.rows)) {
      this.reset();
      return null;
    }
    if (scope !== this.scope) this.reset();
    if (reused || this.stamp === stamp) {
      // A cache hit ends the request without a new observation. Only keep
      // showing the same sample if it is still fresh in this tab.
      if (this.stamp !== stamp) this.reset();
      this.collectUntil = 0;
      this.expire(at);
      return this.sample;
    }
    this.expire(at);
    this.collectUntil = 0;
    if (this.at !== null && (stamp < this.stamp || at <= this.at ||
        (stamp - this.stamp) - (at - this.at) > MAX_RECEIPT_LAG_MS)) this.reset();
    const seconds = this.at === null ? null : (at - this.at) / 1000;
    const next = new Map(), rates = new Map(), pending = new Set();
    const sets = classify(table.rows, marked);
    for (const row of sets.unique) {
      const point = snap(row, stamp);
      const id = String(row.id);
      const prev = this.last.get(id);
      const comparable = continuous(prev, point);
      if (!comparable) pending.add(id);
      rates.set(id, measure(prev, point, seconds, comparable));
      next.set(id, point);
    }
    this.last = next;
    this.scope = scope;
    this.at = at;
    this.stamp = stamp;
    this.deadline = at + ttl;
    this.sample = { ...sets, seconds, rates, pending };
    return this.sample;
  }
}

export const pairKey = (from, to) => JSON.stringify([from, to]);

// Re-read _zones on every projection. Inventory can arrive after the list or
// change independently. The exact same row IDs passed the table's predicate.
export function project(sample, shown, inventoryOK) {
  const groups = new Map(), unknown = [], filtered = [], eligible = [];
  for (const row of sample.unique) {
    if (!shown.has(row.id)) { filtered.push(row); continue; }
    eligible.push(row);
    if (!inventoryOK || zoneIssue(row._zones)) { unknown.push(row); continue; }
    const { from, to } = row._zones;
    const key = pairKey(from, to);
    if (!groups.has(key)) groups.set(key, { from, to, rows: [] });
    groups.get(key).rows.push(row);
  }
  return { groups, eligible, filtered, unknown, mapped: eligible.length - unknown.length };
}

// A subtotal's denominator is independent for each wing and metric.
export function totals(rows, rates) {
  const result = {};
  for (const wing of wings) {
    result[wing] = {};
    for (const metric of ['pps', 'bps']) {
      let sum = 0, count = 0;
      for (const row of rows) {
        const value = rates?.get(String(row.id))?.[wing][metric];
        if (value == null) continue;
        count++;
        sum += value;
      }
      result[wing][metric] = count ? sum : null;
      result[wing][metric + 'Count'] = count;
    }
  }
  return result;
}

// Coverage is local to the selected pair, host and application. A partial zero
// cannot establish that all sessions were idle, even when one metric is complete.
export function laneStatus(m, count, pending) {
  if (!count) return 'No matching sessions';
  if (pending === count) return 'Awaiting second sample';
  if (!m.ppsCount && !m.bpsCount) return 'Counters unavailable';
  if (m.ppsCount < count || m.bpsCount < count) return 'Partial rates';
  return m.pps === 0 && m.bps === 0 ? 'Idle' : 'Measured';
}

// Fixed scales (Spec 009 section 6.4). One glint represents a visual pulse.
// The animation clock never measures packets or infers latency.
export function visual({ pps, bps }, active = true) {
  const valid = v => Number.isFinite(v) && v >= 0;
  const known = Boolean(active) && valid(pps);
  return {
    status: !known ? 'unavailable' : pps === 0 ? 'idle' : 'moving',
    pulsesPerSecond: known ? Math.min(12, 2 * Math.sqrt(pps / 1000)) : 0,
    width: active && valid(bps) ? 1 + Math.min(16, 2 * Math.log2(1 + bps / 1000000)) : 1,
    transitSeconds: 2
  };
}

// One instance per visible directional lane. Integrate emission over elapsed
// seconds, preserving fractional credit across updates. Reset on interruption.
export class PulseLane {
  constructor() { this.stop(); }
  stop() { this.credit = 0; this.ages = []; }
  step(dt, style) {
    const hz = style.pulsesPerSecond, ttl = style.transitSeconds;
    if (!Number.isFinite(dt) || dt < 0 || dt > .5 || !hz) { this.stop(); return []; }
    this.ages = this.ages.map(age => age + dt).filter(age => age < ttl);
    this.credit += dt * hz;
    while (this.credit >= 1) {
      this.credit -= 1;
      this.ages.push(this.credit / hz);
    }
    return this.ages.map(age => age / ttl);
  }
}
