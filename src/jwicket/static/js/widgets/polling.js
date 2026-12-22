// Diagnostics belong to one Sessions view and one device query. Retain only a
// bounded set of sample IDs and numbers. The existing view clock updates age.
import { bytes, num } from '../format.js';

const WINDOW = 20;
const STAGES = ['summary_rpc', 'gauge_rpc', 'list_wait', 'list_rpc', 'normalize', 'read_total'];
const DASH = '—';
const measured = n => Number.isFinite(n) && n >= 0;
const ms = n => !measured(n) ? DASH : n > 0 && n < .01 ? '<0.01 ms' : `${num(Math.round(n * 100) / 100)} ms`;
const seconds = n => measured(n) ? `${num(Math.round(n / 10) / 100)} s` : DASH;

// Preserve the disclosure, scroll position and labels across polls.
export class PollingDiagnostics {
  constructor(h, icon) {
    this.button = h('button', {
      type: 'button', class: 'btn sm ghost sx-poll-toggle', 'aria-expanded': 'false',
      'aria-controls': 'sx-poll', on: { click: () => this.toggle() },
    }, 'Polling diagnostics', icon('chevron-down'));
    this.cells = {};
    this.statistic = h('select', {
      'aria-label': 'Original read statistic', on: { change: () => this.render() },
    }, h('option', { value: 'last' }, 'Latest'), h('option', { value: '50' }, 'p50'), h('option', { value: '95' }, 'p95'));
    const group = (name, fields, control) => h('div', {},
      h('div', { class: 'sx-poll-heading' }, h('h2', { class: 'sx-cap' }, name), control),
      h('dl', {}, fields.map(([key, label]) => {
        this.cells[key] = h('dd', { class: 'num' }, DASH);
        return [h('dt', {}, label), this.cells[key]];
      })));
    this.el = h('section', {
      id: 'sx-poll', class: 'sx-poll', 'aria-label': 'Polling diagnostics', 'aria-live': 'off',
      hidden: true, tabindex: '0',
    },
    group('This tab', [
      ['delivery', 'Last response'], ['age', 'Since fresh receipt'], ['gap', 'Fresh receipt gap'],
      ['readCPU', 'Original read CPU'], ['listCPU', 'Original list RPC CPU'],
      ['count', 'Timed reads'], ['p50', 'Read p50'], ['p95', 'Read p95'],
    ]),
    group('Original read', [
      ['summary_rpc', 'Summary RPC'], ['gauge_rpc', 'Extra gauge RPC'], ['list_wait', 'List slot wait'],
      ['list_rpc', 'List RPC'], ['normalize', 'Normalize rows'], ['read_total', 'Read total'],
      ['attempts', 'Latest summary / gauge / list'],
    ], this.statistic),
    group('This delivery', [
      ['encode', 'Server JSON encode'], ['headers', 'Fetch to headers'], ['body', 'Read body'],
      ['bytes', 'Response size'], ['parse', 'Parse JSON'], ['update', 'View update'],
      ['newCalls', 'New RPC attempts'], ['encodeCPU', 'JSON encode CPU'],
    ]),
    h('p', {}, `Read percentiles use the last ${WINDOW} fresh lists for this query. In p50 or p95 mode, n counts measured reads for that stage. Timings overlap. ` +
      'Fetch to headers includes server work. View update excludes paint. A dash means skipped or unavailable. ' +
      'CPU covers only the latest server request thread, when available. Read CPU includes list RPC CPU. ' +
      'Waiting, NETCONF transport threads and other processes are not in it, so 0 ms does not mean no work was done. ' +
      'RPC counts include failed attempts. Joined and cached deliveries add no calls to the original read.'));
    this.reset();
  }

  toggle() {
    this.el.hidden = !this.el.hidden;
    this.button.setAttribute('aria-expanded', String(!this.el.hidden));
    this.render();
  }

  reset() {
    this.history = [];
    this.at = null;
    this.delivery = null;
    this.times = {};
    this.interrupt();
  }

  // Retain the last receipt time for age, without reporting an ordinary
  // polling interval across a pause, hidden tab or failed request.
  interrupt() {
    this.continuous = false;
    this.gap = null;
    this.render();
  }

  record(res, at, accepted, active) {
    const update = performance.now() - at;
    const meta = res.data?.meta;
    const id = meta?.sample_id;
    const source = meta?.timing_ms;
    const client = res.timingMs;
    const counts = meta?.rpc_attempts;
    const calls = [counts?.summary, counts?.gauge, counts?.list];
    const known = calls.every(n => n === 0 || n === 1);
    // The original reader's measurements belong to the observation. Encoding
    // and browser timings apply to this delivery, even on a cache hit.
    this.times = {
      summary_rpc: source?.summary_rpc, gauge_rpc: source?.gauge_rpc, list_wait: source?.list_wait,
      list_rpc: source?.list_rpc, normalize: source?.normalize, read_total: source?.read_total,
      readCPU: meta?.thread_cpu_ms?.read_total, listCPU: meta?.thread_cpu_ms?.list_rpc,
      encodeCPU: client?.encodeCPU, encode: client?.encode, headers: client?.headers, body: client?.body,
      bytes: client?.bytes, parse: client?.parse, update,
      attempts: known ? calls.join(' / ') : DASH,
      newCalls: known ? String(meta.reused ? 0 : calls[0] + calls[1] + calls[2]) : DASH,
    };
    if (!accepted) {
      this.delivery = res.ok ? 'No list' : res.status ? `HTTP ${res.status}` : 'No response';
      this.interrupt();
      return;
    }
    if (meta?.reused && !meta.joined) {
      this.delivery = 'Cache hit';
    } else if (typeof id !== 'string' || !id) {
      this.delivery = 'Unidentified';
    } else if (this.history.some(sample => sample.id === id)) {
      this.delivery = 'Repeat';
    } else {
      this.delivery = meta.joined ? 'Joined read' : 'Fresh read';
      this.gap = active && this.continuous ? at - this.at : null;
      this.at = at;
      this.continuous = active;
      const sample = { id };
      for (const stage of STAGES) if (measured(this.times[stage])) sample[stage] = this.times[stage];
      this.history.push(sample);
      if (this.history.length > WINDOW) this.history.shift();
    }
    this.render();
  }

  set(key, value) {
    const cell = this.cells[key];
    if (cell.textContent !== value) cell.textContent = value;
  }

  tick() {
    if (this.el.hidden) return;
    this.set('age', this.at === null ? DASH : `${num(Math.floor((performance.now() - this.at) / 1000))} s`);
  }

  render() {
    if (this.el.hidden) return;
    this.set('delivery', this.delivery || DASH);
    this.tick();
    this.set('gap', seconds(this.gap));
    this.set('attempts', this.times.attempts ?? DASH);
    this.set('newCalls', this.times.newCalls ?? DASH);
    const p = Number(this.statistic.value);
    for (const stage of STAGES) {
      const aggregate = p === 50 || p === 95;
      if (!aggregate) this.set(stage, ms(this.times[stage]));
      if (!aggregate && stage !== 'read_total') continue;
      // Nearest rank per stage. An omitted gauge refresh is not a zero-cost RPC.
      const sorted = this.history.map(s => s[stage]).filter(measured).sort((a, b) => a - b);
      const rank = q => ms(sorted[Math.ceil(sorted.length * q / 100) - 1]);
      if (stage === 'read_total') {
        this.set('count', String(sorted.length));
        this.set('p50', rank(50));
        this.set('p95', rank(95));
      }
      if (aggregate) this.set(stage, sorted.length ? `${rank(p)} (n=${sorted.length})` : DASH);
    }
    for (const key of ['encode', 'headers', 'body', 'parse', 'update', 'encodeCPU', 'readCPU', 'listCPU']) this.set(key, ms(this.times[key]));
    this.set('bytes', measured(this.times.bytes) ? bytes(this.times.bytes) : DASH);
  }
}
