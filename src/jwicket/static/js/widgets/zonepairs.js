import { PairsLog } from './pairslog.js';
import { SessionSamples, application, classify, pairKey, project, totals, laneStatus, zoneIssue, visual, PulseLane } from '../zonepairs.js';

const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 3 });
const display = n => n == null ? '—' : n > 0 && n < .001 ? '<0.001' : number.format(n);
const host = r => r.in?.src ?? null;

// The exclusion lists' labels: "1 backup", "2 backups", but "1 filtered", "2 filtered".
const NOUNS = { backups: 'backup', duplicates: 'duplicate' };
const tally = (fmt, n, kind) => NOUNS[kind] ? fmt.plural(n, NOUNS[kind]) : fmt.num(n) + ' ' + kind;

// A poll can remove the focused session or disable a paging button.
export function focusTarget(controls, key) {
  const enabled = name => controls.find(b => b.focusKey === name && !b.disabled);
  const same = enabled(key);
  if (same) return same;
  if (key === 'next' || key === 'prev') {
    const opposite = enabled(key === 'next' ? 'prev' : 'next');
    if (opposite) return opposite;
  }
  if (key.startsWith('row') || key === 'next' || key === 'prev') {
    const row = controls.find(b => b.focusKey?.startsWith('row') && !b.disabled);
    if (row) return row;
  }
  return controls.find(b => !b.disabled);
}

// Owned by SessionsView. Only the existing poll feeds this view.
export class ZonePairs {
  constructor(view) {
    this.view = view;
    this.samples = new SessionSamples();
    this.motion = window.matchMedia('(prefers-reduced-motion: reduce)');
    this.onMotion = () => { this.stop(); this.render(); };
    this.motion.addEventListener('change', this.onMotion);
    this.lanes = [new PulseLane(), new PulseLane()];
    const { h } = view;
    this.el = h('section', { class: 'zp', hidden: true, 'aria-label': 'Zone pairs' });
    this.buttons = ['Table', 'Zone pairs'].map((name, i) => h('button', {
      type: 'button', 'aria-pressed': String(!i), on: { click: () => this.switch(Boolean(i)) },
    }, name));
    view.tools.prepend(h('div', { class: 'seg zp-switch', role: 'group', 'aria-label': 'Session view' }, this.buttons));
    view.el.append(this.el);
    this.log = new PairsLog(h);
    view.diagnostics?.el.append(this.log.el);
    this.reset();
  }

  switch(active) {
    this.active = active;
    this.buttons.forEach((b, i) => b.setAttribute('aria-pressed', String(Boolean(i) === active)));
    this.render();
    if (!active) this.view.list.measure();
  }

  reset({ keepNavigation = false } = {}) {
    if (!keepNavigation) this.clearNavigation();
    this.stop();
    this.samples.reset();
    this.el.replaceChildren();
  }

  // `cause` goes to the log, when there was a selection to lose.
  clearNavigation(cause = 'reset') {
    if (this.from || this.to || this.other) this.cause = cause;
    this.from = this.to = '';
    this.origin = this.restore = this.navigationScope = this.navigationHost = null;
    this.clearSelection();
  }

  // A refused list has no counters to compare, but it need not discard
  // the operator's selection. Validate it even while the widget is hidden.
  checkNavigation() {
    const { ctx: { store }, payload, deviceKey } = this.view;
    const reader = payload?.meta?.read_as;
    const scope = JSON.stringify([store.scope, deviceKey, reader?.user, reader?.backend]);
    const host = store.lastInventory?.device?.hostname;
    // A configuration read Junos refused arrives with no scope at all: zoneState() reads both.
    const denied = this.view.zoneState().why === 'denied' ||
      (store.inventoryError?.scope === store.scope && store.inventoryError.status === 403);
    if (host && this.navigationHost && host !== this.navigationHost) {
      // Inventory can change independently of a poll. Never map the previous device's rows.
      this.samples.reset();
      this.clearNavigation('device');
    }
    if (denied && (this.from || this.to)) this.clearNavigation('denied');
    if (this.navigationScope && this.navigationScope !== scope) this.clearNavigation('context');
    this.navigationScope = scope;
    if (host) this.navigationHost = host;
  }

  clearSelection() {
    this.src = this.app = undefined;
    this.page = 0;
    this.other = '';
    this.stop();
  }

  stop() {
    cancelAnimationFrame(this.frame);
    for (const lane of this.lanes) lane.stop();
  }

  destroy() {
    this.motion.removeEventListener('change', this.onMotion);
    this.reset();
  }

  begin(startedAt) {
    if (this.samples.begin(startedAt)) this.render();
  }

  observe(data, marked) {
    const v = this.view;
    if (v.paused || v.idle || document.hidden) return;
    const snap = v.ctx.store.lastInventory;
    const ha = snap?.ha;
    const scope = JSON.stringify([v.deviceKey, v.ctx.store.scope, data.meta?.read_as,
      snap?.device?.hostname, ha?.mode, ha?.local_node, ha?.redundancy_groups]);
    this.samples.observe({ scope, at: performance.now(), ttl: v.intervalS() * 2000,
      // A tab waiting on an in-flight list receives fresh counters at the same time as the reader.
      readAt: data.meta?.read_at, reused: data.meta?.reused && !data.meta?.joined, table: data.sessions, marked });
  }

  interrupt() {
    this.samples.reset();
    this.stop();
    this.render();
  }

  expire() {
    if (this.samples.expire(performance.now())) this.render();
  }

  button(key, label, action, cls = 'btn sm') {
    const b = this.view.h('button', { type: 'button', class: cls, on: { click: () => {
      this.cause = 'operator';
      action();
      this.render();
    } } }, label);
    b.focusKey = key;
    return b;
  }

  // The original panel opener may have been replaced by a fresh poll.
  restoreRow(id) {
    if (this.el.hidden) return false;
    this.focusControl('row' + id);
    if (!this.el.contains(document.activeElement)) this.buttons[1].focus();
    return true;
  }

  focusControl(key) {
    const controls = [...this.el.querySelectorAll('button,select')];
    const control = focusTarget(controls, key);
    control?.focus({ preventScroll: true });
    if (control?.matches(':focus-visible')) control.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }

  render() {
    const v = this.view;
    const { h, V } = v;
    const table = v.payload?.sessions;
    this.checkNavigation();
    const show = this.active && table?.status === 'ok' && !v.serverError && v.ctx.store.scope === 'root';
    this.el.hidden = !show;
    v.body.hidden = Boolean(show);
    v.tools.classList.toggle('zp-active', Boolean(show));
    cancelAnimationFrame(this.frame);
    if (!show) {
      this.stop();
      this.el.replaceChildren();
      this.note();
      return;
    }
    this.samples.expire(performance.now());
    const store = v.ctx.store;
    const inventory = store.lastInventory?.scope;
    const valid = inventory && v.zoneState().ok && store.inventoryError?.scope !== store.scope;
    const live = this.samples.sample;
    // Only a timely, uninterrupted request may display the prior list.
    // Reuse the table's rows, with no cached rate, animation or extra read.
    const snapshot = !live && this.samples.collectUntil && valid && !table.truncated &&
      v.inflight?.key === v.deviceKey && !v.inflight.signal.aborted &&
      v.payloadDeviceKey === v.deviceKey && Date.parse(v.payload.meta?.read_at) === this.samples.stamp;
    if ((!live && !snapshot) || v.stale || v.failure || v.limited || v.paused || v.idle || document.hidden) {
      this.stop();
      this.el.textContent = table.truncated ? 'Incomplete session list. Narrow the device filters.'
        : v.paused || v.idle ? 'Reads paused. Resume to sample traffic.'
        : v.failure ? 'Read failed. Waiting for recovery.' : v.limited ? 'Waiting for the device read limit.'
        : this.samples.collectUntil ? 'Rates paused. The next session list is still being read.'
        : 'Waiting for a fresh, complete session list.';
      this.note();
      return;
    }
    const focus = this.el.contains(document.activeElement) ? document.activeElement.focusKey : null;
    const offsets = [...this.el.querySelectorAll('.zp-choices')].map(node => node.scrollTop);
    if (snapshot) this.stop();
    const sample = live || classify(table.rows, v.current);
    const model = project(sample, v.indexById, valid);
    const names = new Set();
    if (valid && inventory.zones?.status === 'ok') {
      for (const z of inventory.zones.rows) if (z.name) names.add(z.name);
    }
    for (const g of model.groups.values()) names.add(g.from).add(g.to);
    const zones = [...names].sort();
    // Revalidate against a usable inventory. While it is unavailable,
    // neither project the saved pair nor assign its host to another pair.
    if (valid && ((this.from && !names.has(this.from)) || (this.to && !names.has(this.to)))) {
      this.clearNavigation('zones');
    }
    const detail = valid && this.from && this.to;
    const select = (side, title) => {
      const s = h('select', { class: 'input', 'aria-label': title, disabled: !zones.length,
        value: valid ? this[side] : '', on: { change: e => {
          this.origin = null;
          this.cause = 'operator';
          this[side] = e.target.value;
          if (zones.length === 2 && this[side] && !(this.from && this.to)) {
            this[side === 'from' ? 'to' : 'from'] = zones.find(z => z !== this[side]);
          }
          this.clearSelection();
          this.render();
        } } }, h('option', { value: '' }, title),
        zones.map(z => h('option', { value: z }, v.P(z))));
      s.focusKey = side;
      return s;
    };
    const back = this.button('back', '← Matrix', () => {
      this.restore = this.origin?.key ?? pairKey(this.from, this.to);
      this.from = this.origin?.from ?? '';
      this.to = this.origin?.to ?? '';
      this.origin = null;
      this.clearSelection();
    });
    const swap = this.button('swap', '⇄ Swap', () => {
      [this.from, this.to] = [this.to, this.from];
      this.clearSelection();
    });
    swap.disabled = !detail;
    const tools = h('div', { class: 'zp-tools' }, detail ? back : null,
      select('from', 'Source zone'), '→', select('to', 'Destination zone'), swap,
      h('span', { class: 'spacer' }), model.mapped + ' of ' + model.eligible.length + ' mapped by policy',
      this.button('unknown', 'Zone unknown · ' + model.unknown.length, () => {
        this.clearSelection();
        this.from = this.to = '';
        this.other = 'unknown';
        this.restore = 'return';
      }));
    const nodes = [tools];
    if (snapshot) {
      nodes.unshift(h('div', { class: 'zp-snapshot', role: 'status' },
        h('strong', {}, 'Stale snapshot'), ' · Device read ' + v.fmt.stamp(this.samples.stamp) +
        ' · Rates paused while the next list is being read.'));
    }
    const excluded = { filtered: model.filtered, backups: sample.backups, duplicates: sample.duplicates,
      unresolved: sample.unresolved, missing: sample.missing };
    // Paced reads can keep rates on screen for over a minute, and a phone scrolls the view's own read
    // time out of sight: date the live list here too.
    const info = h('div', { class: 'zp-note' }, 'Listed sessions only' +
      (snapshot ? '' : ' · Device read ' + v.fmt.time(this.samples.stamp) + ' UTC'));
    for (const [key, list] of Object.entries(excluded)) {
      if (list.length) info.append(this.button(key, tally(v.fmt, list.length, key), () => {
        this.clearSelection();
        this.other = key;
        this.restore = 'return';
      }, 'btn sm ghost'));
    }
    nodes.push(info);
    if (!valid) nodes.push(h('p', {}, 'Policy inventory unavailable. Zone assignments are unknown.'));
    if (this.other) {
      nodes.push(this.button('return', '← Back', () => {
        this.restore = this.other;
        this.clearSelection();
      }));
      const rows = this.other === 'unknown' ? model.unknown : excluded[this.other];
      nodes.push(this.list(rows, this.other, valid));
    } else if (detail) {
      const group = model.groups.get(pairKey(this.from, this.to));
      nodes.push(h('h2', {}, V(this.from), ' → ', V(this.to)));
      if (group) nodes.push(...this.detail(group.rows, sample));
      else {
        this.stop();
        nodes.push(h('p', {}, 'No mapped sessions for this direction.'));
      }
    } else if (zones.length) {
      const axis = side => zones.filter(z => !this[side] || z === this[side]);
      const cols = axis('to'), rows = axis('from');
      const cell = (a, b) => {
        const key = pairKey(a, b);
        const group = model.groups.get(key);
        if (!group) return h('td', {}, h('span', { 'aria-hidden': 'true' }, '—'),
          h('span', { class: 'sr-only' }, 'No mapped sessions'));
        const items = group.rows;
        const hosts = v.fmt.plural(new Set(items.map(host)).size, 'host');
        const button = this.button(key, [h('strong', {}, items.length),
          h('span', {}, hosts)], () => {
          this.origin = { key, from: this.from, to: this.to };
          this.from = a;
          this.to = b;
          this.clearSelection();
          this.restore = 'back';
        }, 'zp-cell');
        button.setAttribute('aria-label', v.P(a) + ' to ' + v.P(b) + ', ' + v.fmt.plural(items.length, 'session') + ', ' + hosts);
        return h('td', {}, button);
      };
      nodes.push(h('p', {}, 'Initiating zone ↓   ·   Destination →   ·   Replies stay with the initiating session.'));
      // Avoid building a quadratic DOM on a large inventory.
      if (rows.length * cols.length > 400) {
        nodes.push(h('p', {}, 'Choose a source or destination to narrow the matrix.'));
      } else {
        nodes.push(h('table', { class: 'zp-matrix', 'aria-label': 'Sessions by initiating zone and destination zone' },
          h('thead', {}, h('tr', {}, h('th', {}, 'From / To'), cols.map(b => h('th', { scope: 'col' }, V(b))))),
          h('tbody', {}, rows.map(a => h('tr', {}, h('th', { scope: 'row' }, V(a)), cols.map(b => cell(a, b)))))));
      }
      if (!model.mapped) nodes.push(h('p', {}, 'No mapped sessions in this selection.'));
    }
    this.el.replaceChildren(...nodes);
    this.el.querySelectorAll('.zp-choices').forEach((node, i) => { node.scrollTop = offsets[i] || 0; });
    const target = this.restore ?? focus;
    this.restore = null;
    if (target) this.focusControl(target);
    this.note(snapshot ? 'snapshot' : 'live');
  }

  // Tell the log what is on screen and what is remembered. `drawn` names the drawn lists; without it
  // the panel shows a reason, or the table does. A status is one of the server's own closed set.
  note(drawn) {
    const v = this.view;
    const { store } = v.ctx;
    const table = v.payload?.sessions;
    const panel = drawn ?? (!this.active ? 'table' : store.scope !== 'root' ? 'scope'
      : v.serverError ? 'filter-refused' : v.failure ? 'read-failed' : v.limited ? `limited-${v.limited.reason || 'rate'}`
      : table?.status !== 'ok' ? table?.status ?? 'unread' : v.paused ? 'paused' : v.idle ? 'idle'
      : document.hidden ? 'tab-hidden' : table.truncated ? 'truncated' : this.samples.collectUntil ? 'reading' : 'waiting');
    const zones = v.zoneState();
    const error = store.inventoryError?.scope === store.scope ? store.inventoryError.status : null;
    const page = ` page ${this.page + 1}`;
    const selection = this.other ? `list ${this.other}${page}`
      : !(this.from && this.to) ? this.from || this.to ? 'one zone' : 'matrix'
      : `pair${this.src === undefined ? '' : ' host'}${this.app === undefined ? '' : this.app === null ? ' unidentified' : ' application'}${page}`;
    this.log?.note({ panel, inventory: error ?? (zones.ok ? 'ok' : zones.why), selection, cause: this.cause });
    this.cause = null;
  }

  detail(all, sample) {
    const { h, V } = this.view;
    const hosts = all.filter(r => this.src === undefined || host(r) === this.src);
    const rows = hosts.filter(r => this.app === undefined || application(r) === this.app);
    const choices = (title, field, items, key, fallback) => {
      const counts = new Map();
      for (const row of items) counts.set(key(row), (counts.get(key(row)) || 0) + 1);
      const pick = value => {
        this.stop();
        this[field] = value;
        if (field === 'src') this.app = undefined;
        this.page = 0;
      };
      const chip = (val, label, count) => {
        const btn = this.button(field + JSON.stringify(val), [V(label), ' · ' + count], () => pick(val));
        btn.setAttribute('aria-pressed', String(this[field] === val));
        return btn;
      };
      if (this[field] !== undefined && !counts.has(this[field])) counts.set(this[field], 0);
      return h('div', { class: 'zp-choices', role: 'group', 'aria-label': title }, h('b', {}, title), chip(undefined, 'All', items.length),
        [...counts.keys()].sort().map(k => chip(k, k ?? fallback, counts.get(k))));
    };
    const filters = [choices('Hosts', 'src', all, host, 'Unknown host'),
      choices('Applications', 'app', hosts, application, 'Unidentified')];
    if (!sample.rates) return [...filters, this.list(rows)];
    const pending = rows.filter(r => sample.pending.has(String(r.id))).length;
    const sums = totals(rows, sample.rates);
    const styles = [visual(sums.in), visual(sums.out)];
    const lines = [sums.in, sums.out].map((m, i) => {
      const count = n => n === rows.length ? '' : ' (' + n + '/' + rows.length + ')';
      const from = i ? this.to : this.from, to = i ? this.from : this.to;
      return h('tr', { class: 'zp-rate' },
        h('th', { scope: 'row' }, i ? 'Reply' : 'Forward', h('span', { class: 'sr-only' }, ' from ', V(from), ' to ', V(to))),
        h('td', {}, display(m.pps), count(m.ppsCount)),
        h('td', {}, display(m.bps == null ? null : m.bps / 1e6), count(m.bpsCount)),
        h('td', {}, laneStatus(m, rows.length, pending)));
    });
    const canvas = h('canvas', { 'aria-hidden': 'true' });
    this.draw(canvas, styles);
    return [...filters,
      h('div', { class: 'zp-traffic' },
        h('table', { 'aria-label': 'Measured traffic by direction' },
          h('thead', {}, h('tr', {}, ['Direction', 'pps', 'Mbps', 'Status'].map(label => h('th', { scope: 'col' }, label)))),
          h('tbody', {}, lines)), canvas),
      h('p', { class: 'zp-note' }, pending + ' of ' + rows.length + ' awaiting a second sample',
        sample.seconds ? ' · Sample ≈ ' + display(sample.seconds) + ' s' : '',
        ' · Width = Mbps · Pulse density = pps (compressed) · Fractions show contributors · — unavailable'),
      this.list(rows)];
  }

  draw(canvas, styles) {
    // With both lanes idle there is no animation loop to clear prior pulses.
    styles.forEach((s, i) => { if (!s.pulsesPerSecond) this.lanes[i].stop(); });
    const ctx = canvas.getContext('2d');
    let last, colors;
    canvas.height = 64;
    const paint = now => {
      if (!canvas.isConnected || document.hidden) return;
      if (performance.now() >= this.samples.deadline) { this.expire(); return; }
      if (!colors) {
        canvas.width = canvas.clientWidth;
        const css = getComputedStyle(canvas);
        colors = ['--teal', '--sky'].map(name => css.getPropertyValue(name));
      }
      const width = canvas.width;
      ctx.clearRect(0, 0, width, 64);
      const moving = !this.motion.matches && styles.some(s => s.pulsesPerSecond);
      styles.forEach((s, i) => {
        const y = 16 + 32 * i;
        ctx.fillStyle = colors[i];
        ctx.globalAlpha = .42;
        ctx.fillRect(0, y - s.width / 2, width, s.width);
        ctx.globalAlpha = 1;
        if (!moving) return;
        ctx.shadowColor = ctx.fillStyle;
        ctx.shadowBlur = 8;
        for (const t of this.lanes[i].step(last ? (now - last) / 1000 : 0, s)) {
          ctx.beginPath();
          ctx.arc((i ? 1 - t : t) * width, y, 3, 0, 2 * Math.PI);
          ctx.fill();
        }
        ctx.shadowBlur = 0;
      });
      last = now;
      if (moving) this.frame = requestAnimationFrame(paint);
    };
    this.frame = requestAnimationFrame(paint);
  }

  list(items, kind, inventoryOK) {
    const { h, V } = this.view;
    const n = 25;
    const last = Math.max(0, Math.ceil(items.length / n) - 1);
    if (this.page > last) {
      this.page = last;
      this.cause = this.cause ?? 'rows';
    }
    const start = n * this.page;
    const prev = this.button('prev', 'Previous', () => this.page--);
    const next = this.button('next', 'Next', () => this.page++);
    prev.disabled = !start;
    next.disabled = start + n >= items.length;
    const { fmt } = this.view;
    const count = kind ? tally(fmt, items.length, kind) : fmt.plural(items.length, 'session');
    return h('div', {}, h('div', { class: 'zp-tools' }, h('b', {}, count),
      items.length > n ? [prev, next, 'Page ' + (this.page + 1)] : null),
      items.slice(start, start + n).map(r => {
        if (!r) return h('div', {}, 'Missing session identity');
        const a = r.in || {};
        const label = [V(a.src || '—'), ' → ', V(a.dst || '—'), ' · ', V(a.proto || '—'), ' ', V(a.dport ?? ''),
          ' · ', V(application(r) ?? 'Unidentified'), ' · ', V(r.policy || '—'), ' · #', V(r.id ?? '—')];
        if (kind === 'unknown') label.push(' · ', inventoryOK ? zoneIssue(r._zones) : 'Policy inventory unavailable');
        if (!this.samples.sample || (kind && kind !== 'unknown')) return h('div', { class: 'zp-row' }, label);
        const b = h('button', { type: 'button', class: 'zp-row', on: { click: () => this.view.openDetail(r.id) } }, label);
        b.focusKey = 'row' + r.id;
        return b;
      }));
  }
}
