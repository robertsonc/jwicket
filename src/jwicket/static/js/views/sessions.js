// views/sessions.js: live flow sessions (UI brief, sections 4 and 9).
//
// One poll = GET /api/sessions with the device-side part of the query (plan(): src, dst, sport, dport,
// proto, app, iface), then the rest of the query runs here over the rows the device returned
// (compile()). Every poll is a NETCONF read that Junos logs and that loads the routing engine for as
// long as it runs, so the wait after a read is the server's suggestion: three times as long as that
// read took and at least 15 s (meta.suggested_interval_s, from meta.read_s; Spec 004 5.5). The
// operator can only lengthen it (30 s or 60 s), and it is never shorter than meta.min_interval_s.
//
// Live diff: rows are keyed by id. New rows wash gold; rows that disappeared stay one poll struck
// through, then leave. Each session's byte counters are remembered (memory only, this tab, for the
// session's lifetime) to compute a live rate from the delta between polls and to draw its sparkline
// (sessionRate: per direction, fresh reads only; a missing or lowered counter rebaselines).
// Nothing read from the device is written to browser storage; localStorage holds UI preferences only
// (columns, interval, facets rail).
//
// The table's DOM rows are keyed by session id too (RowWindow below): a poll patches the cells that
// changed in place, so the focused row, the opener of the detail panel and the selection stay on the
// session the operator chose while rows re-sort underneath. When the table is scrolled, a poll keeps
// the row the operator is looking at (focused, selected, else the first visible one) where it is.
//
// Device text is untrusted: every device string shown as text goes through dom.vis() (hidden and
// direction-changing characters become visible badges), and through format.plain() in titles,
// aria-labels, toasts and announcements. A clicked value holding such a character becomes a
// browser-side wildcard term; a CLI command is offered only when every part of it is plain.
//
// States the server reports at HTTP 200 (Spec 004): a failed read, or a session count that could not
// be read, keeps the last good rows dimmed and retries in 15 s; a count that will not change stops
// polling until the operator refreshes; a filter the device did not accept keeps the query bar and
// offers to drop the device filters or to apply them in the browser. A 429 (another read of this
// session is running) only marks the last-read time: it is not a failure.

import { csvCell, safeName } from '../format.js';
import { Gauge } from '../widgets/gauge.js';
import { ZonePairs } from '../widgets/zonepairs.js';
import { MAX_RECEIPT_LAG_MS } from '../zonepairs.js';
import { PollingDiagnostics } from '../widgets/polling.js';
import { Sparkline } from '../widgets/sparkline.js';
import { FlowDiagram, flowModel } from '../widgets/flowdiagram.js';

// Fixed waits the operator can choose instead of Auto. Each is a floor: a slower read still waits
// three times its own length. Shorter choices were removed: they loaded a slow device past its budget.
const INTERVALS = [30, 60];
// The wait before the first reply says otherwise (the server's floor for a session list).
const DEFAULT_WAIT_S = 15;
const LIMITS = [500, 1000, 2000];
const DEFAULT_LIMIT = 500;
const POLL_HISTORY = 72;
const RATE_HISTORY = 120;
const MAX_TRACKED = 8000;
const FLASH_MS = 1900;
const MOBILE_W = 700;
const RETRY_S = 15;
// A summary-only read stays eligible while a slower list is held by pressure.
const PRESSURE_GAUGE_S = 15;
// Valid list responses. During a pressure hold, the gauge has its own summary-only path.
const TABLE_STATUSES = new Set(['ok', 'failed', 'denied', 'unsupported', 'refused', 'count-unknown', 'filter-rejected']);
// count-unknown "no-count-over-limit": the listing depends on the table-wide gauge, which the server
// caches for 30 s (GAUGE_TTL_S), so reading more often cannot change the answer.
const SLOW_S = 30;
// Consecutive 429s for this long: say why sessions are not refreshing.
const WAIT_NOTE_MS = 30000;

const ZONE_KEYS = new Set(['zone', 'from', 'to']);
// The RPC parameter names in `sessions.filters` and `meta.device_filters`, back to query keys (Spec 004).
const RPC_KEY = {
  'source-prefix': 'src',
  'destination-prefix': 'dst',
  'source-port': 'sport',
  'destination-port': 'dport',
  protocol: 'proto',
  application: 'app',
  interface: 'iface',
};
// What a device filter can be, for the hints (the planner decides what is sent).
const DEVICE_KEYS_TEXT = 'src, dst, sport, dport, proto, app (application protocol types such as https, ftp, dns) or iface';
const LISTED_TITLE = 'Rows the device returned for the device-side filters (and, when the browser-side filter keeps fewer, how many are shown)';
// A zone name J-Wicket puts in a pasted command (the Junos naming rule is inferred, not verified).
const ZONE_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$/;
// An address as it may go into a pasted command: IPv4 or IPv6 characters only.
const ADDR_CHARS = /^[0-9A-Fa-f:.]{2,45}$/;
const SEP = ' · ';
const ARROW = '→';
const DASH = '—';
const PREF = {
  cols: 'jwicket.sessions.columns',
  every: 'jwicket.sessions.interval',
  facets: 'jwicket.sessions.facets',
  metric: 'jwicket.sessions.facet-metric',
};

const ICON = ['M4 8h13.5', 'M14.5 4.8l3.2 3.2-3.2 3.2', 'M20 16H6.5', 'M9.5 12.8L6.3 16l3.2 3.2'];

export const view = {
  id: 'sessions',
  title: 'Sessions',
  icon: ICON.join(' '),
  mount(el, ctx) {
    const v = new SessionsView(el, ctx);
    return { update: (route) => v.update(route), unmount: () => v.destroy() };
  },
};

// ---- helpers -------------------------------------------------------------------------------------

/**
 * The wait in whole seconds before the next session read, given the last reply's meta and the
 * operator's choice (`every`: 30 or 60 s, or null for Auto). The server's suggestion already holds
 * the pacing rule (three times the read, at least 15 s), so a choice only ever lengthens the wait,
 * and nothing goes under meta.min_interval_s.
 */
export function sessionWaitS(meta, every) {
  const suggested = Number(meta && meta.suggested_interval_s) || DEFAULT_WAIT_S;
  const min = Number(meta && meta.min_interval_s) || 0;
  return Math.max(Number(every) || 0, suggested, min);
}

/**
 * The read-progress line for a read in flight: { text, elapsed, announce }, or null for nothing.
 * Client wait, including request pacing but not a wait for a hidden or idle tab (parkRead): the
 * session endpoint does not stream progress.
 *   hasResults       the answer held lists sessions (status ok)
 *   previousFilters  the answer held is for other device filters than this read
 *   hasPayload       an answer is held as the payload, a list or not: ok, refused over the listing
 *                    cap, denied, unsupported, filter-rejected, or count unknown with no count. A
 *                    failed read and a count that could not be read (count unknown, summary-failed)
 *                    leave the payload as it was: after only such answers, a retry still says it
 *                    is the first read.
 * `announce` marks the reads a screen reader is told about (readProgressAnnouncement): the first
 * read, and a read for new device filters, once it has taken a second. A quick read needs no
 * announcement, and by then the status region has been in the page before its text arrives.
 */
export function sessionReadProgress(elapsedMs, hasResults, previousFilters, hasPayload = hasResults) {
  const seconds = Math.max(0, Math.floor(elapsedMs / 1000));
  const elapsed = seconds > 0 ? `${seconds}s elapsed` : '';
  if (!hasPayload) return { text: 'Waiting for Sessions…', elapsed, announce: seconds > 0 };
  if (previousFilters) {
    return { text: 'Waiting for Sessions… using the last read from the previous device filters.', elapsed, announce: seconds > 0 };
  }
  // A routine refresh: no line for a quick one, and never announced.
  if (seconds === 0) return null;
  // The answer held is not a list (refused over the listing cap, denied, no count): not the first read.
  const text = hasResults ? 'Waiting for Sessions… showing the last successful read.' : 'Waiting for Sessions… refreshing.';
  return { text, elapsed, announce: false };
}

/**
 * Where the read-progress text goes, so that a screen reader hears it once per run of reads of one
 * set of device filters, not on every poll: `status` is the text for the role=status region, `quiet`
 * the text for the aria-live=off span next to it (only one of them is set; they show as one label).
 *   progress   what sessionReadProgress() returned, or null
 *   key        the device filters of the read in flight, or null when no read is in flight
 *   announced  this read already holds the announcement
 *   said       what was announced last ({ key, text }), or null
 * Returns { status, quiet, announced, said }: the new `announced` for this read, and the new `said`.
 * A retry of the same read, a routine refresh and every later render say nothing new. A read in
 * flight for other device filters than `said` ends the run and clears it, so that going back to
 * filters announced before is announced again (the view renders every read as it starts).
 */
export function readProgressAnnouncement(progress, key, announced, said) {
  const kept = said && (key === null || key === said.key) ? said : null;
  if (!progress) return { status: '', quiet: '', announced: false, said: kept };
  const live = kept && kept.text === progress.text ? announced : progress.announce;
  return {
    status: live ? progress.text : '',
    quiet: live ? '' : progress.text,
    announced: live,
    said: live ? { key, text: progress.text } : kept,
  };
}

function prefGet(key) {
  try {
    return window.localStorage.getItem(key);
  } catch (_err) {
    return null;
  }
}

function prefSet(key, value) {
  try {
    if (value === null || value === undefined) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, String(value));
  } catch (_err) {
    // Storage blocked: the preference lasts for this page only.
  }
}

/** A query value, quoted when the lexer needs it. */
function qv(v) {
  const s = String(v);
  return /^[A-Za-z0-9._\-/:*]+$/.test(s) && !/^[-!]/.test(s) ? s : `"${s.replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"`;
}

/** "10.0.0.1:443", "[2001:db8::1]:443" */
function hp(ip, port) {
  if (!ip) return DASH;
  const host = String(ip).includes(':') ? `[${ip}]` : String(ip);
  return port === null || port === undefined || port === '' ? host : `${host}:${port}`;
}

function sum(a, b) {
  const x = Number.isFinite(a) ? a : null;
  const y = Number.isFinite(b) ? b : null;
  if (x === null && y === null) return null;
  return (x || 0) + (y || 0);
}

/** A byte counter as the device sent it: a non-negative safe integer, else null (missing). */
function counter(n) {
  return Number.isSafeInteger(n) && n >= 0 ? n : null;
}

/**
 * One poll's rate for a session (#140, as Zone pairs measures, zonepairs.js): compared per direction,
 * against the previous fresh read's counters and receipt time. A live rate needs both directions in
 * both reads and neither counter lower; anything else is said as it is and becomes the new baseline.
 * kind: live (between two polls), average (since the session started: a first read, or the first
 * complete read after a new baseline),
 * partial (one direction's counter missing), unavailable (both missing), reset (a counter went down).
 */
function sessionRate(base, cur, seconds, duration) {
  if (cur.in === null && cur.out === null) return { rate: null, kind: 'unavailable' };
  if (cur.in === null || cur.out === null) return { rate: null, kind: 'partial' };
  if (base && base.in !== null && base.out !== null && seconds > 0) {
    if (cur.in < base.in || cur.out < base.out) return { rate: null, kind: 'reset' };
    const rate = (cur.in - base.in + cur.out - base.out) / seconds;
    if (Number.isFinite(rate)) return { rate, kind: 'live' };
  }
  const dur = Number(duration);
  return { rate: Number.isFinite(dur) && dur > 0 ? (cur.in + cur.out) / dur : null, kind: 'average' };
}

/** What a session's rate is, in words, by its kind (the table's tooltip, the detail panel). */
const RATE_KIND_TEXT = {
  live: 'bytes per second between the last two polls',
  average: 'dim, the average since the session started; the live rate appears after the next poll',
  partial: 'one direction\'s byte counter is missing from this read; the live rate appears after two complete reads',
  unavailable: 'the device sent no byte counters for this session in this read',
  reset: 'a byte counter went down since the last poll; the live rate appears after the next poll',
};

function ipSortKey(ip) {
  if (!ip) return null;
  const m = /^(\d+)\.(\d+)\.(\d+)\.(\d+)$/.exec(ip);
  if (m) return ((Number(m[1]) * 256 + Number(m[2])) * 256 + Number(m[3])) * 256 + Number(m[4]);
  return `~${String(ip).toLowerCase()}`;
}

function cmp(a, b) {
  const na = a === null || a === undefined || a === '';
  const nb = b === null || b === undefined || b === '';
  if (na || nb) return na === nb ? 0 : na ? 1 : -1; // empty last, whatever the direction
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  if (typeof a === 'number') return -1;
  if (typeof b === 'number') return 1;
  return String(a).localeCompare(String(b), 'en', { numeric: true });
}

function nodeOf(location) {
  const m = /node\s*(\d+)/i.exec(String(location || ''));
  return m ? m[1] : null;
}

/**
 * Distinct session ids among rows (a cluster lists each session once per node). A row without an id
 * counts as a session of its own, as the server counts it (sessions.parse_sessions).
 */
function distinctSessions(rows) {
  const ids = new Set();
  for (const r of rows || []) {
    if (!r) continue;
    const id = r.session_id ?? r.id ?? null;
    ids.add(id === null ? r : String(id));
  }
  return ids.size;
}

/** Rows the device listed without a session identifier: apply() cannot key them, so no table row (#141). */
function rowsWithoutId(table) {
  return ((table && table.rows) || []).filter((r) => r && (r.id === null || r.id === undefined)).length;
}

const REDUCED = typeof matchMedia === 'function' ? matchMedia('(prefers-reduced-motion: reduce)') : null;

/** Set a counter's text; when it changed, replay a short tick (Web Animations: no forced layout). */
function tick(el, text) {
  const next = String(text);
  if (el.textContent === next) return;
  el.textContent = next;
  if (REDUCED && REDUCED.matches) return;
  if (typeof el.animate === 'function') {
    el.animate([{ transform: 'translateY(-30%)', opacity: 0.3 }, { transform: 'none', opacity: 1 }], { duration: 240, easing: 'cubic-bezier(.2,.7,.2,1)' });
  }
}

function fileStamp(date) {
  const d = date instanceof Date ? date : new Date(date);
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getUTCFullYear()}${p(d.getUTCMonth() + 1)}${p(d.getUTCDate())}T${p(d.getUTCHours())}${p(d.getUTCMinutes())}${p(d.getUTCSeconds())}Z`;
}

// The device name in an export's file name (format.safeName): case and dashes kept, at most 60 characters.
const FILE_NAME = { lower: false, trim: false, max: 60, fallback: 'device' };

/**
 * A rate for the table cell: at most 8 characters ("6.9 kB/s", "69 kB/s", "314 kB/s") so it fits
 * its column; the detail panel and tooltips keep format.rate's precision.
 */
function rateShort(v, fmt) {
  if (!Number.isFinite(v)) return DASH;
  if (v > 0 && v < 1) return '<1 B/s';
  if (v < 1000) return `${Math.round(v)} B/s`;
  const units = ['kB', 'MB', 'GB', 'TB'];
  let x = v / 1000;
  let i = 0;
  while (x >= 999.5 && i < units.length - 1) {
    x /= 1000;
    i += 1;
  }
  return `${x < 9.95 ? x.toFixed(1) : Math.round(x)} ${units[i]}/s`;
}

/** Seconds as an operator reads a timeout: "59 s" under two minutes, else "3m 04s". */
function secs(n, fmt) {
  const v = Number(n);
  if (!Number.isFinite(v)) return DASH;
  return v < 120 ? `${Math.max(0, Math.round(v))} s` : fmt.duration(v);
}

/**
 * An address split for middle truncation: the head may be cut with an ellipsis when the column is
 * too narrow, the tail (last group) and the port never are. "2001:db8::1" -> ["2001:db8:", ":1"].
 */
function splitTail(text) {
  const s = String(text);
  const cut = Math.max(s.lastIndexOf('.'), s.lastIndexOf(':'));
  const at = cut > 0 && cut < s.length - 1 ? cut : Math.max(1, s.length - 3);
  return [s.slice(0, at), s.slice(at)];
}

/** The data-fk (focus key) of the focused element inside root, if any. */
function focusKeyIn(root) {
  const a = document.activeElement;
  if (!a || !root || a === root || !root.contains(a)) return null;
  return a.dataset && a.dataset.fk ? a.dataset.fk : null;
}

/** Put focus back on the element with that focus key inside root (after a section was rebuilt). */
function refocus(root, fk) {
  if (!fk || !root) return;
  const a = document.activeElement;
  if (a && a !== document.body && root.contains(a)) return;
  for (const el of root.querySelectorAll('[data-fk]')) {
    if (el.dataset.fk === fk && typeof el.focus === 'function') {
      el.focus({ preventScroll: true });
      return;
    }
  }
}

/** Replace root's children; the focused control (by data-fk) is focused again in the new content. */
function swapKeepFocus(put, root, ...children) {
  const fk = focusKeyIn(root);
  put(root, ...children);
  if (fk) refocus(root, fk);
}

// ---- keyed row window ----------------------------------------------------------------------------

/**
 * A fixed-row-height virtual list whose DOM rows are keyed (by session id), not by index. A sync
 * re-places each row at its index and lets patch(node, i) update what changed; a node keeps its
 * identity while its key stays in the window, so focus, the panel opener and the selection survive
 * re-sorting. The focused row stays rendered even when scrolled out of the window, and DOM order is
 * index order without moving the focused node (moving it would blur it).
 */
class RowWindow {
  constructor({ container, rowHeight, overscan = 10, keyOf, create, patch, onWindow }) {
    this.container = container;
    this.rowHeight = Math.max(1, Number(rowHeight) || 28);
    this.overscan = overscan;
    this.keyOf = keyOf;
    this.create = create;
    this.patch = patch;
    this.onWindow = onWindow || null;
    this.count = 0;
    this.nodes = new Map(); // key -> node
    this.range = { start: 0, end: -1, first: 0, last: -1 };
    this.scrollTop = 0;
    this.viewH = 0;
    this.offset = 0;
    container.classList.add('vlist');
    this.body = document.createElement('div');
    this.body.className = 'vlist-body';
    this.body.setAttribute('role', 'rowgroup');
    container.append(this.body);
    this.schedule = () => {
      if (!this.raf) this.raf = requestAnimationFrame(() => {
        this.raf = 0;
        this.sync(false);
      });
    };
    this.onScroll = () => {
      this.scrollTop = this.container.scrollTop;
      this.schedule();
    };
    container.addEventListener('scroll', this.onScroll, { passive: true });
    this.ro = typeof ResizeObserver === 'function' ? new ResizeObserver(() => this.measure(true)) : null;
    if (this.ro) this.ro.observe(container);
    this.measure(false);
  }

  /** Read the scroller geometry (only here, on resize and on scroll: never in the middle of a poll). */
  measure(sync) {
    if (!this.body) return;
    this.viewH = this.container.clientHeight || this.viewH;
    this.offset = this.body.offsetTop;
    this.scrollTop = this.container.scrollTop;
    if (sync) this.schedule();
  }

  win() {
    const rh = this.rowHeight;
    const top = Math.max(0, this.scrollTop - this.offset);
    const height = this.viewH || 600;
    const first = Math.max(0, Math.min(this.count - 1, Math.floor(top / rh)));
    const last = Math.max(-1, Math.min(this.count - 1, Math.ceil((top + height) / rh) - 1));
    return { first, last, start: Math.max(0, first - this.overscan), end: Math.min(this.count - 1, last + this.overscan) };
  }

  setCount(n) {
    this.count = Math.max(0, n | 0);
    this.body.style.height = `${this.count * this.rowHeight}px`;
  }

  setRowHeight(px) {
    const next = Math.max(1, Number(px) || this.rowHeight);
    if (next === this.rowHeight) return;
    const firstVisible = this.range.first;
    this.rowHeight = next;
    this.setCount(this.count);
    this.reset();
    this.scrollToIndex(firstVisible, 'start');
  }

  /** Drop every DOM row (the columns or the layout changed); the next sync builds them again. */
  reset() {
    for (const node of this.nodes.values()) node.remove();
    this.nodes.clear();
  }

  focusedNode() {
    const a = document.activeElement;
    if (!a || a === document.body || !this.body.contains(a)) return null;
    for (const node of this.nodes.values()) if (node.contains(a)) return node;
    return null;
  }

  /** Place and patch the rows of the window. Every row is patched when `all` (a new poll). */
  sync(all = true) {
    if (!this.body) return;
    const w = this.win();
    this.range = w;
    if (this.onWindow) this.onWindow(w);
    const keys = new Map(); // key -> index
    for (let i = w.start; i <= w.end; i += 1) keys.set(this.keyOf(i), i);
    const focused = this.focusedNode();
    if (focused && !keys.has(focused.dataset.key)) {
      // Keep the focused row rendered (and focused) wherever it now sits, if it is still listed.
      const at = this.indexOf ? this.indexOf(focused.dataset.key) : -1;
      if (at >= 0) keys.set(focused.dataset.key, at);
    }
    let lostFocus = false;
    for (const [key, node] of this.nodes) {
      if (!keys.has(key)) {
        if (node === focused) lostFocus = true;
        node.remove();
        this.nodes.delete(key);
      }
    }
    const order = [...keys.entries()].sort((a, b) => a[1] - b[1]);
    // Only a batch adding several rows can share repeated cell content. Drop the
    // references as soon as this sync returns, even when the next poll has the same keys.
    const batch = keys.size - this.nodes.size > 1 ? new Map() : null;
    const list = [];
    for (const [key, i] of order) {
      let node = this.nodes.get(key);
      if (!node) {
        node = this.create(i, batch);
        node.dataset.key = key;
        node.classList.add('vlist-row');
        node.style.height = `${this.rowHeight}px`;
        this.nodes.set(key, node);
      } else if (all || node._i !== i) {
        this.patch(node, i);
      }
      if (node._i !== i) {
        node._i = i;
        node.style.top = `${i * this.rowHeight}px`;
      }
      list.push(node);
    }
    // DOM order = index order, moving the other nodes around the focused one.
    let cur = this.body.firstChild;
    for (const node of list) {
      if (node === cur) {
        cur = cur.nextSibling;
        continue;
      }
      if (node === focused && node.parentNode === this.body) {
        while (cur && cur !== node) {
          const nx = cur.nextSibling;
          this.body.append(cur);
          cur = nx;
        }
        cur = node.nextSibling;
        continue;
      }
      this.body.insertBefore(node, cur);
    }
    if (lostFocus && typeof this.onFocusLost === 'function') this.onFocusLost();
  }

  /**
   * Where the given rows sit in the viewport before the list is re-ordered: [{key, offset}], offset
   * in px from the top of the scroller, in the order given. Empty at the very top of the list, so new
   * rows appear on top there instead of being scrolled away.
   */
  anchorsFor(keys) {
    if (!this.body || this.scrollTop <= 0 || !this.indexOf) return [];
    const out = [];
    for (const key of keys) {
      const i = key ? this.indexOf(key) : -1;
      if (i >= 0) out.push({ key, offset: this.offset + i * this.rowHeight - this.scrollTop });
    }
    return out;
  }

  /** After a re-order (setCount done, before sync): scroll so the first anchor still listed keeps its offset. */
  keepAnchor(anchors) {
    if (!this.body || !anchors || !anchors.length || !this.indexOf) return;
    for (const a of anchors) {
      const i = this.indexOf(a.key);
      if (i < 0) continue;
      const next = Math.max(0, Math.round(this.offset + i * this.rowHeight - a.offset));
      if (next !== this.scrollTop) {
        this.container.scrollTop = next;
        this.scrollTop = this.container.scrollTop;
        this.silentScroll = this.scrollTop; // the scroll event this causes is not the operator's
      }
      return;
    }
  }

  /** Patch one row now (selection changed), if it is rendered. */
  patchKey(key) {
    const node = this.nodes.get(key);
    if (node && Number.isInteger(node._i)) this.patch(node, node._i);
  }

  nodeFor(key) {
    return this.nodes.get(key) || null;
  }

  rowAt(i) {
    if (i < 0 || i >= this.count) return null;
    return this.nodes.get(this.keyOf(i)) || null;
  }

  /** align: 'nearest' (default), 'start', 'center' or 'end'. */
  scrollToIndex(i, align = 'nearest') {
    if (!this.count) return;
    this.measure(false);
    const idx = Math.max(0, Math.min(this.count - 1, i | 0));
    const rh = this.rowHeight;
    const off = this.offset;
    const view = this.viewH;
    const top = off + idx * rh;
    const cur = this.scrollTop;
    let next = cur;
    // The sticky header covers the first `off` pixels of the viewport.
    if (align === 'start') next = top - off;
    else if (align === 'center') next = top - (view - rh) / 2;
    else if (align === 'end') next = top - view + rh;
    else if (top < cur + off) next = top - off;
    else if (top + rh > cur + view) next = top + rh - view;
    next = Math.max(0, Math.round(next));
    if (next !== cur) {
      this.container.scrollTop = next;
      this.scrollTop = this.container.scrollTop;
    }
    this.sync(false);
  }

  destroy() {
    if (this.raf) cancelAnimationFrame(this.raf);
    this.container.removeEventListener('scroll', this.onScroll);
    if (this.ro) this.ro.disconnect();
    this.nodes.clear();
    if (this.body) this.body.remove();
    this.body = null;
  }
}

// ---- columns -------------------------------------------------------------------------------------

// Validity (sess-state) reads as normal when it is Valid or not reported; any other value is amber.
// Only Valid is recorded (Spec 004 section 7.3); what other values mean is unknown (Q-REL-01).
const validOrUnknown = (v) => /^valid$/i.test(v || 'valid');

// w: minimum width in px; fr: share of spare width; prio: lower survives longer when the table is
// narrower than every column (automatic column fit). Each row is its own CSS grid, so widths are
// fixed or fr (never content-sized, which would misalign the rows). Source and destination fit any
// IPv4 address with a 5-digit port (21 monospace characters); the zones width follows the zone names
// in the inventory (see zonesWidth()).
const COLUMNS = [
  { id: 'status', label: '', title: 'Status', w: 18, prio: 0, fixed: true },
  { id: 'id', label: 'ID', title: 'Session ID', w: 62, prio: 11, sort: 'id', num: true },
  { id: 'policy', label: 'Policy', w: 90, fr: 1.1, prio: 3, sort: 'policy' },
  { id: 'zones', label: 'Zones', title: 'From-zone → to-zone (from the policy)', w: 110, prio: 5.5, sort: 'zones', onlyWith: 'zones' },
  { id: 'proto', label: 'Proto', title: 'Protocol', w: 46, prio: 3.5, sort: 'proto' },
  { id: 'src', label: 'Source', title: 'Client address and port', w: 156, fr: 1, prio: 1, sort: 'src' },
  { id: 'dst', label: 'Destination', title: 'Destination as the client sent it', w: 156, fr: 1, prio: 1, sort: 'dst' },
  { id: 'nat', label: 'NAT', title: 'Source NAT (translated source) and destination NAT (translated destination)', w: 168, fr: 0.4, prio: 4, sort: 'nat' },
  { id: 'app', label: 'App', title: 'Application', w: 88, fr: 0.5, prio: 9, sort: 'app' },
  { id: 'iface', label: 'In → out', title: 'Ingress and egress interface', w: 172, prio: 10, sort: 'iface' },
  { id: 'bytes', label: 'Bytes ↑↓', title: '↑ from the client, ↓ from the server', w: 86, prio: 2, sort: 'bytes', num: true },
  { id: 'pkts', label: 'Pkts', title: 'Packets, both directions', w: 54, prio: 12, sort: 'pkts', num: true },
  { id: 'rate', label: 'Rate', title: 'Rate in bytes per second between the last two polls (dim = average since the session started, until the second poll)', w: 66, prio: 2, sort: 'rate', num: true },
  { id: 'dur', label: 'Age', title: 'Duration: how long the session has existed', w: 58, prio: 5, sort: 'dur', num: true },
  { id: 'timeout', label: 'Timeout', title: 'Idle timeout remaining (bar: of the configured timeout; amber under 20 %)', w: 70, prio: 7, sort: 'timeout', num: true },
  { id: 'validity', label: 'Validity', title: 'Session validity as the device reports it (normally Valid; amber for any other value). Not the HA state: the detail panel shows that as State', w: 64, prio: 8, sort: 'validity' },
  { id: 'node', label: 'Node', title: 'Cluster node or SPU', w: 110, prio: 6.5, sort: 'node', onlyWith: 'location' },
];
const COL_BY_ID = new Map(COLUMNS.map((c) => [c.id, c]));

const SORTS = {
  id: (r) => Number(r.session_id) || ipSortKey(r.session_id) || ipSortKey(r.id),
  policy: (r) => r.policy,
  zones: (r) => (r._zones ? `${r._zones.fromText} ${r._zones.toText}` : null),
  proto: (r) => (r.in || {}).proto,
  src: (r) => ipSortKey((r.in || {}).src),
  dst: (r) => ipSortKey((r.in || {}).dst),
  nat: (r) => (r.nat && (r.nat.source || r.nat.destination) ? (r.nat.source ? 1 : 0) + (r.nat.destination ? 2 : 0) : null),
  app: (r) => r.application,
  iface: (r) => (r.in || {}).iface,
  bytes: (r) => r._bytes,
  pkts: (r) => r._pkts,
  rate: (r) => r.rate,
  dur: (r) => r.duration,
  timeout: (r) => r.timeout,
  validity: (r) => r.validity,
  node: (r) => r.location,
};

const SORT_LABEL = {
  'dur': 'newest first', '-dur': 'oldest first', '-rate': 'fastest first', 'rate': 'slowest first',
  '-bytes': 'most bytes first', 'bytes': 'fewest bytes first', 'timeout': 'expiring first',
};

// ---- facets --------------------------------------------------------------------------------------

// One neutral bar colour for every group (signal colours mean something: violet is NAT, amber a
// warning); teal stays for interfaces, which is what teal means everywhere in J-Wicket. A bar turns
// gold when it is hovered or is a filter already applied.
const FACETS = [
  { id: 'src', title: 'Source', key: 'src', get: (r) => (r.in || {}).src },
  { id: 'dst', title: 'Destination', key: 'dst', get: (r) => (r.in || {}).dst },
  { id: 'dport', title: 'Destination port', key: 'dport', get: (r) => (r.in || {}).dport },
  { id: 'app', title: 'Application', key: 'app', get: (r) => r.application },
  { id: 'policy', title: 'Policy', key: 'policy', get: (r) => r.policy },
  { id: 'iface', title: 'Interface', key: 'iface', cls: 'teal', get: (r) => (r.in || {}).iface, get2: (r) => (r.out || {}).iface },
];
const METRICS = [
  { id: 'count', label: 'Sessions', title: 'Top 8 by number of sessions' },
  { id: 'bytes', label: 'Bytes', title: 'Top 8 by bytes, both directions' },
  { id: 'rate', label: 'Rate', title: 'Top 8 by live rate' },
];

// ---- the view ------------------------------------------------------------------------------------

export class SessionsView {
  constructor(el, ctx) {
    this.el = el;
    this.ctx = ctx;
    this.h = ctx.dom.h;
    this.fmt = ctx.format;
    this.q = ctx.query;
    this.dead = false;
    // Device text as nodes with hidden characters shown (names: tab and line feed too), and as plain
    // text for titles, labels, toasts and announcements.
    this.V = (value) => ctx.dom.vis(value === null || value === undefined ? '' : value, { all: true });
    this.P = (value) => ctx.format.plain(value === null || value === undefined ? '' : value, { all: true });

    const every = Number(prefGet(PREF.every));
    this.every = INTERVALS.includes(every) ? every : null; // null: Auto, the server's suggestion
    this.paused = false;
    this.hold = false;
    this.showBackups = false;
    this.facetsOpen = prefGet(PREF.facets) !== 'closed';
    this.facetsTouched = prefGet(PREF.facets) !== null;
    this.metric = METRICS.some((m) => m.id === prefGet(PREF.metric)) ? prefGet(PREF.metric) : 'count';
    this.manualCols = this.readCols();

    // query state: `text` is what the bar holds, `goodText` the last query that parsed (the one
    // applied, and the one written to the shareable hash).
    this.text = '';
    this.goodText = '';
    this.zoneIgnored = [];
    this.device = {};
    this.deviceKey = '{}';
    this.match = () => true;
    this.plan = null;
    // Device filters the device did not accept, kept in the browser on request: key -> the value it
    // refused. The planner keeps exactly that value out of the device read (opts.browserOnly).
    this.rejected = new Map();
    this.queryError = null;
    this.serverError = null;
    this.sort = 'dur';
    this.limit = DEFAULT_LIMIT;
    this.selId = null;
    this.wantSel = null;

    // poll state
    this.payload = null;
    this.payloadDeviceKey = null;
    this.readSaid = null; // the last read progress announced (readProgressAnnouncement)
    this.readAt = 0;
    this.lastOkAt = 0;
    this.failure = null;
    this.failedPace = null; // a failed list can change the wait without replacing the last good payload
    this.limited = null; // consecutive 429s, with a monotonic list deadline for pressure
    this.pressureGauge = null;
    this.slowS = 0; // the next read waits this long (count-unknown no-count-over-limit)
    this.idle = Boolean(ctx.ui.isIdle?.()); // the shell's idle pause (no operator input)
    this.inflight = null;
    this.idlePollDue = false;
    this.pollSeq = 0;
    this.polls = 0;
    this.timer = 0;
    this.nextAt = 0;
    this.history = [];

    // diff state (per device-filter set)
    // id -> { firstAt, base: { in, out } bytes, baseAt, rate, kind, hist: [live rate], newAt, polls }
    this.known = new Map();
    this.current = []; // view-model rows of the last poll
    this.ended = new Map(); // id -> view-model row (struck, one poll)
    this.prevIds = null;
    this.prevComplete = false;
    this.order = new Map();
    this.stats = { added: null, ended: null };
    this.backupCount = 0;

    // display state
    this.rows = []; // what the grid shows, in order
    this.indexById = new Map();
    this.cols = [];
    this.mobile = false;
    this.cardW = 0;
    this.tabId = null; // the row that takes Tab (roving tabindex)
    this.detail = null;
    this.menu = null;
    this.hover = null;
    this.sigs = { notices: '', state: '', facets: '', strip: '' };

    this.build();
    this.booting = true;
    this.readRoute(ctx.route, true);
    this.booting = false;
    this.offs = [
      ctx.store.on('inventory', () => this.onInventory()),
      ctx.store.on('scope', () => this.onScope()),
      ctx.store.on('inventory-state', () => this.pairs.render()),
    ];
    this.listeners = [
      ['visibilitychange', () => {
        this.pairs.interrupt();
        this.diagnostics.interrupt();
      }],
      ['jwicket:toggle-live', () => this.togglePause()],
      ['jwicket:refresh', () => this.poll(true)],
      ['jwicket:density', () => this.fitRows()],
      ['jwicket:escape', () => this.onEscape()],
      ['keydown', (e) => this.onKey(e)],
    ];
    for (const [type, fn] of this.listeners) document.addEventListener(type, fn);
    this.onIdleEvent = (e) => this.setIdle(Boolean(e && e.detail && e.detail.idle));
    window.addEventListener('jwicket:idle', this.onIdleEvent);
    this.ageTimer = setInterval(() => this.renderAge(), 1000);
    ctx.store.inventory().then(() => {
      if (!this.dead) this.onInventory();
    });
    this.poll(true);
  }

  // ---- lifecycle -------------------------------------------------------------------------------

  onInventory() {
    if (this.dead) return;
    const idx = this.ctx.store.policyIndex();
    for (const r of this.current) r._zones = this.zonesOf(r.policy, idx);
    for (const r of this.ended.values()) r._zones = this.zonesOf(r.policy, idx);
    this.compileBrowser();
    this.renderSub();
    this.colKey = null; // the zones column depends on the inventory (shown, and its width)
    this.fitColumns();
    this.recompute();
    this.renderNotices();
    if (this.detail) this.detail.update();
  }

  onScope() {
    if (this.dead) return;
    this.pairs.reset();
    this.diagnostics?.reset();
    this.pressureGauge = null;
    this.limited = null;
    if (this.ctx.store.scope === 'root') {
      this.poll(true);
    } else {
      clearTimeout(this.timer);
      this.timer = 0;
      if (this.inflight) this.inflight.abort();
      this.inflight = null;
      this.strip.classList.remove('reading');
      this.renderReadProgress();
      this.nextAt = 0;
      this.renderNext();
    }
    this.renderAll();
    this.renderFacets();
  }

  update(route) {
    this.readRoute(route, false);
  }

  destroy() {
    this.dead = true;
    this.pairs.destroy();
    this.diagnostics?.reset();
    clearTimeout(this.timer);
    clearInterval(this.ageTimer);
    if (this.inflight) this.inflight.abort();
    for (const off of this.offs) off();
    for (const [type, fn] of this.listeners) document.removeEventListener(type, fn);
    window.removeEventListener('jwicket:idle', this.onIdleEvent);
    if (this.ro) this.ro.disconnect();
    if (this.facetTimer) cancelAnimationFrame(this.facetTimer);
    if (this.list) this.list.destroy();
    if (this.bar) this.bar.destroy();
    this.closeMenu();
    if (this.detail) this.detail.destroy();
    this.detail = null;
    this.ctx.ui.setLive('sessions', false);
  }

  readRoute(route, first) {
    const p = route && route.params ? route.params : new URLSearchParams();
    const q = p.get('q') || '';
    const sort = p.get('sort');
    const lim = Number(p.get('limit'));
    const limit = LIMITS.includes(lim) ? lim : DEFAULT_LIMIT;
    const sel = p.get('sel') || null;
    const backups = p.get('backups') === 'show';
    let changed = false;
    if (sort && (SORTS[sort.replace(/^-/, '')]) && sort !== this.sort) {
      this.sort = sort;
      changed = true;
    }
    if (backups !== this.showBackups) {
      this.showBackups = backups;
      changed = true;
    }
    if (limit !== this.limit) {
      this.limit = limit;
      this.diagnostics?.reset();
      if (!first) this.poll(true);
    }
    // The hash holds the last query that parsed; a bar holding a query with an error is left alone.
    if (first || q !== this.goodText) {
      if (this.bar) this.bar.setValue(q);
      this.applyQuery(q, { fromRoute: true });
      if (this.queryError) {
        // A link whose query has an error: the bar keeps it, the hash names the query in force.
        const clean = new URLSearchParams(p);
        if (this.goodText) clean.set('q', this.goodText);
        else clean.delete('q');
        this.ctx.setParams(clean, { replace: true });
      }
    } else if (changed) {
      this.recompute();
    }
    if (sel !== this.selId) {
      if (sel) {
        this.wantSel = sel;
        this.selId = sel;
        this.tryOpenWanted();
      } else if (this.detail) {
        this.ctx.ui.closePanel();
      }
    }
    this.renderHeader();
  }

  /** Every URL parameter of this view, from the current state. */
  params(extra = {}) {
    const out = {};
    if (this.goodText) out.q = this.goodText;
    if (this.sort !== 'dur') out.sort = this.sort;
    if (this.limit !== DEFAULT_LIMIT) out.limit = this.limit;
    if (this.showBackups) out.backups = 'show';
    if (this.selId) out.sel = this.selId;
    return { ...out, ...extra };
  }

  saveRoute(push = false) {
    this.ctx.setParams(this.params(), { replace: !push });
  }

  // ---- layout ----------------------------------------------------------------------------------

  build() {
    const { h } = this;
    const { icon } = this.ctx.dom;
    this.el.classList.add('view-fill', 'sx-view');

    // head: title, read-as line, live controls
    this.sub = h('p', { class: 'view-sub' }, 'Waiting for Sessions…');
    // While a read runs: what it reads and for how long, on a line that keeps its height when empty
    // (sessions.css), so a refresh does not move the strip and the table. The status region is
    // always in the page and gets the text once per run of reads of one set of device filters;
    // routine refreshes, retries and the elapsed seconds are not live (readProgressAnnouncement).
    this.readProgressSay = h('span', { role: 'status' });
    this.readProgressQuiet = h('span', { 'aria-live': 'off' });
    this.readProgressTime = h('span', { class: 'num sx-rp-time', role: 'timer', 'aria-live': 'off' });
    this.readProgress = h(
      'p',
      { class: 'sx-read-progress' },
      h('span', { class: 'sx-rp-label' }, this.readProgressSay, this.readProgressQuiet),
      this.readProgressTime,
    );
    this.livePill = h('button', { class: 'live-pill', type: 'button', on: { click: () => this.togglePause() } });
    this.intervalSeg = h('div', { class: 'seg sx-every', role: 'group', 'aria-label': 'Poll interval' });
    this.refreshBtn = h('button', { class: 'btn', type: 'button', title: 'Read the session table now (r)', on: { click: () => this.poll(true) } }, icon('refresh'), h('span', { class: 'sx-hide-sm' }, 'Refresh'));
    // Keep the read stamp with the title, even when the summary or the read-as line is hidden.
    this.readTime = h('span', { class: 'sx-read-t num' }, DASH);
    this.readAgo = h('span', { class: 'sx-read-ago' }, '');
    this.diagnostics = new PollingDiagnostics(h, icon);
    const title = h(
      'div',
      { class: 'sx-heading' },
      h('h1', { class: 'view-title' }, 'Sessions'),
      h('div', { class: 'sx-read' }, h('span', { class: 'sx-cap' }, 'Last read'), this.readTime, this.readAgo),
      this.diagnostics.button,
    );
    const head = h(
      'div',
      { class: 'view-head sx-head' },
      h('div', { class: 'sx-titles' }, title, this.sub),
      h('div', { class: 'view-actions sx-live' }, this.livePill, this.intervalSeg, this.refreshBtn),
    );

    // strip: gauge, sessions per poll, new / ended / listed / shown
    this.gauge = new Gauge({ size: 76, stroke: 7, label: 'Active sessions of the device maximum' });
    this.spark = new Sparkline({ height: 34, label: 'Matching sessions per poll' });
    this.activeNum = h('span', { class: 'sx-big num' }, DASH);
    this.activeOf = h('span', { class: 'sx-of' }, '');
    this.activeCap = h('span', { class: 'sx-cap' }, 'Active sessions');
    // A chassis cluster: each node's active count (never a sum), and failed sessions as reported.
    this.nodesEl = h('span', { class: 'sx-nodes num', hidden: true });
    this.failedEl = h('span', { class: 'sx-failed num', hidden: true });
    this.matchCap = h('span', { class: 'sx-cap' }, 'Matching, per poll');
    this.sparkRange = h('span', { class: 'sx-cap-meta num' }, '');
    this.statNew = h('b', { class: 'num' }, DASH);
    this.statEnded = h('b', { class: 'num' }, DASH);
    this.statListed = h('b', { class: 'num' }, DASH);
    // "137 listed", plus "· 60 shown" only when the browser-side filter keeps fewer rows.
    this.statShown = h('em', { class: 'sx-shown num', hidden: true }, '');
    this.nextBar = h('i', { class: 'sx-next-i' });
    const stat = (cls, el, label, title, extra = null) => h('div', { class: ['sx-stat', cls], title }, h('span', { class: 'sx-stat-v' }, el, extra), h('span', { class: 'sx-stat-l' }, label));
    this.strip = h(
      'section',
      { class: 'sx-strip', 'aria-label': 'Session table summary' },
      h(
        'div',
        { class: 'sx-gauge' },
        this.gauge.el,
        h('div', { class: 'sx-gfig' }, this.activeCap, this.activeNum, this.activeOf, this.nodesEl, this.failedEl),
      ),
      h(
        'div',
        { class: 'sx-trend' },
        h('div', { class: 'sx-cap-row' }, this.matchCap, this.sparkRange),
        this.spark.el,
      ),
      h(
        'div',
        { class: 'sx-stats' },
        stat('up', this.statNew, 'new', 'Sessions in this poll that were not in the previous one'),
        stat('down', this.statEnded, 'ended', 'Sessions in the previous poll that are gone now'),
        stat('listed', this.statListed, 'listed', LISTED_TITLE, this.statShown),
      ),
      h('div', { class: 'sx-next', 'aria-hidden': 'true' }, this.nextBar),
    );

    // query bar
    const QB = this.ctx.QueryBar;
    this.qbHost = h('div', { class: 'sx-qb' });
    if (QB && this.q) {
      this.bar = new QB({
        view: 'sessions',
        placeholder: 'Filter sessions: dport:443 src:10.10.0.0/16 policy:allow-web bytes>1M -app:junos-dns-udp',
        value: '',
        onChange: (text) => this.applyQuery(text, {}),
        getContext: () => ({ rows: this.current, inventory: this.ctx.store.lastInventory }),
      });
      this.qbHost.append(this.bar.el);
    }

    // notices and the grid toolbar
    this.notices = h('div', { class: 'sx-notices', role: 'status' });
    this.holdBtn = h(
      'button',
      { class: 'btn sm', type: 'button', 'aria-pressed': 'false', title: 'Stop live re-sorting so rows do not move; new rows go on top', on: { click: () => this.toggleHold() } },
      icon('pause'),
      'Hold order',
    );
    this.sortNote = h('span', { class: 'sx-sortnote' }, '');
    this.facetBtn = h('button', { class: 'btn sm', type: 'button', 'aria-pressed': 'false', 'aria-controls': 'sx-facets', title: 'Top values of the current result (click a bar to filter)', on: { click: () => this.toggleFacets() } }, icon('filter'), 'Facets');
    this.colBtn = h('button', { class: 'btn sm', type: 'button', 'aria-haspopup': 'true', 'aria-expanded': 'false', on: { click: () => this.openColumnsMenu() } }, icon('grid'), h('span', { class: 'sx-hide-sm' }, 'Columns'));
    this.exportBtn = h('button', { class: 'btn sm', type: 'button', 'aria-haspopup': 'true', 'aria-expanded': 'false', title: 'Download the rows on screen (made in the browser, no new device read)', on: { click: () => this.openExportMenu() } }, icon('download'), h('span', { class: 'sx-hide-sm' }, 'Export'));
    this.sortBtn = h('button', { class: 'btn sm sx-sortmenu-btn', type: 'button', 'aria-haspopup': 'true', 'aria-expanded': 'false', on: { click: () => this.openSortMenu() } }, icon('rows'), 'Sort');
    // A stale chip while reads fail (the table keeps the last good read), and one faint line when a
    // column is hidden for a reason the operator should know.
    this.staleChip = h('span', { class: 'sx-stale', hidden: true, role: 'status' });
    this.toolNote = h('span', { class: 'sx-toolnote', hidden: true });
    this.tools = h('div', { class: 'sx-tools' }, this.holdBtn, this.sortNote, this.staleChip, this.toolNote, h('span', { class: 'spacer' }), this.sortBtn, this.facetBtn, this.colBtn, this.exportBtn);
    const tools = this.tools;

    // grid
    this.gridHead = h('div', { class: 'sx-hrow', role: 'row', 'aria-rowindex': '1' });
    // The scroller takes focus only when the focused row leaves the table (tabindex -1): the rows
    // themselves are the Tab stop (roving tabindex).
    this.scroller = h('div', { class: 'sx-scroll', tabindex: '-1' }, h('div', { class: 'sx-headwrap', role: 'rowgroup' }, this.gridHead));
    this.skel = h('div', { class: 'sx-skel', hidden: true, 'aria-hidden': 'true' });
    this.grid = h('div', { class: 'sx-grid', role: 'grid', 'aria-label': 'Flow sessions', 'aria-rowcount': '1', 'aria-colcount': '1', 'aria-describedby': 'sx-grid-keys' }, this.scroller, h('p', { class: 'sr-only', id: 'sx-grid-keys' }, 'Arrow keys, Page Up, Page Down, Home and End move between sessions; Enter opens one. Right and Left arrows move through the values of a row; Enter filters by the value, Alt+Enter excludes it.'));
    this.gridState = h('div', { class: 'sx-gstate', hidden: true });
    // Before the first read: what the skeleton is waiting for, when it is another read of this session.
    this.waitNote = h('p', { class: 'sx-waitnote', role: 'status', hidden: true }, 'Waiting for another read on your session…');
    this.hov = h(
      'div',
      { class: 'sx-hov', hidden: true, on: { pointerenter: () => this.keepHover(), pointerleave: () => this.hideHover(true) } },
      h('button', { class: 'sx-hov-b', type: 'button', tabindex: '-1', title: 'Filter by this value', dataset: { act: 'eq' }, on: { click: (e) => this.hoverAct(e, false) } }, '='),
      h('button', { class: 'sx-hov-b', type: 'button', tabindex: '-1', title: 'Exclude this value', dataset: { act: 'ne' }, on: { click: (e) => this.hoverAct(e, true) } }, '≠'),
      h('button', { class: 'sx-hov-b go', type: 'button', tabindex: '-1', title: 'Open this policy', dataset: { act: 'go' }, on: { click: (e) => this.hoverGo(e) } }, '↗'),
    );
    this.gridCard = h('section', { class: 'sx-gridcard', 'aria-label': 'Sessions table' }, this.waitNote, this.grid, this.gridState, this.hov);
    this.facets = h('aside', { class: 'sx-facets', id: 'sx-facets', 'aria-label': 'Facets' });
    this.body = h('div', { class: 'sx-body' }, this.gridCard, this.facets);

    this.el.append(head, this.readProgress, this.diagnostics.el, this.strip, this.qbHost, this.notices, tools, this.body);
    this.pairs = new ZonePairs(this);

    this.list = new RowWindow({
      container: this.scroller,
      rowHeight: this.rowHeight(),
      overscan: 6,
      keyOf: (i) => (this.rows[i] ? this.rows[i].id : `#${i}`),
      create: (i, batch) => this.createRow(i, batch),
      patch: (node, i) => this.patchRow(node, i),
      onWindow: (w) => this.chooseTabRow(w),
    });
    this.list.indexOf = (key) => (this.indexById.has(key) ? this.indexById.get(key) : -1);
    this.list.onFocusLost = () => {
      // The focused session left the table: keep the keyboard in the grid without landing on
      // (and so acting on) a session the operator did not choose.
      if (!this.dead && this.scroller.isConnected) this.scroller.focus({ preventScroll: true });
    };
    this.scroller.append(this.skel);
    this.scroller.addEventListener('click', (e) => this.onGridClick(e));
    this.scroller.addEventListener('dblclick', (e) => this.onGridDblClick(e));
    this.scroller.addEventListener('pointerover', (e) => this.onGridOver(e));
    this.scroller.addEventListener('pointerleave', () => this.hideHover(true));
    this.scroller.addEventListener('pointermove', (e) => {
      this.pointer = { x: e.clientX, y: e.clientY };
    }, { passive: true });
    this.scroller.addEventListener('scroll', () => {
      // A poll that keeps the viewed rows in place scrolls by exactly the rows added above: the value
      // under the pointer has not moved, so its = / ≠ buttons stay.
      if (this.list && this.list.silentScroll === this.scroller.scrollTop) {
        this.list.silentScroll = null;
        return;
      }
      if (this.hover) this.hideHover(false);
    }, { passive: true });
    this.scroller.addEventListener('keydown', (e) => this.onGridKey(e));
    this.gridHead.addEventListener('click', (e) => this.onHeadClick(e));

    const fit = this.ctx.dom.rafBatch(() => this.fitColumns());
    // The card width comes from the observer, so a poll never has to read layout to fit columns.
    this.ro = typeof ResizeObserver === 'function'
      ? new ResizeObserver((entries) => {
        for (const e of entries) if (e.contentRect && e.contentRect.width) this.cardW = e.contentRect.width;
        fit();
      })
      : null;
    if (this.ro) this.ro.observe(this.gridCard);
    this.fitColumns();
    this.renderLive();
    this.renderInterval();
    this.renderFacetsToggle();
    this.renderStrip();
  }

  rowHeight() {
    if (this.mobile) return document.documentElement.dataset.density === 'comfortable' ? 78 : 70;
    const v = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--row-h'));
    return Number.isFinite(v) && v > 12 ? v + 2 : 28;
  }

  fitRows() {
    if (this.list) this.list.setRowHeight(this.rowHeight());
  }

  // ---- columns ---------------------------------------------------------------------------------

  readCols() {
    const raw = prefGet(PREF.cols);
    if (!raw) return null;
    const ids = raw.split(',').filter((id) => COL_BY_ID.has(id) && id !== 'status');
    return ids.length ? ids : null;
  }

  available(col) {
    if (col.onlyWith === 'location') return this.hasLocation;
    if (col.onlyWith === 'zones') return this.zoneState().ok !== false;
    return true;
  }

  /**
   * Whether zones can be known: they come only from the policy -> zone map of the inventory.
   * {ok: true} | {ok: null, why: 'loading'} | {ok: false, why: 'denied'|'failed'|'unsupported', message}
   */
  zoneState() {
    const snap = this.ctx.store.lastInventory;
    if (!snap) {
      const err = this.ctx.store.inventoryError;
      return err ? { ok: false, why: err.status === 403 ? 'denied' : 'failed', message: err.message } : { ok: null, why: 'loading' };
    }
    const pol = snap.scope && snap.scope.policies;
    if (pol && pol.status === 'ok') return { ok: true };
    const st = (pol && pol.status) || (snap.config && snap.config.status) || 'failed';
    return { ok: false, why: st === 'denied' || st === 'unsupported' ? st : 'failed', message: (pol && pol.message) || (snap.config && snap.config.message) || null };
  }

  /** Width of a monospace character in the rows (measured once; 6.9 px at 11.5 px). */
  charWidth() {
    if (this.charW) return this.charW;
    const probe = this.h('span', { class: 'sx-row sx-probe', 'aria-hidden': 'true' }, '0123456789'.repeat(4));
    this.grid.append(probe);
    const w = probe.getBoundingClientRect().width / 40;
    probe.remove();
    if (!(w > 3 && w < 20)) return 6.9; // not laid out yet (detached): measure again next time
    this.charW = w;
    return w;
  }

  /** The zones column fits the longest "from → to" of the policies in the inventory. */
  zonesWidth() {
    const idx = this.ctx.store.policyIndex();
    let n = 13; // "untrust→trust"
    const txt = (zs) => (zs.length ? (zs.length === 1 ? zs[0] : `${zs[0]} +${zs.length - 1}`) : 'any');
    for (const p of idx.values()) n = Math.max(n, txt(p.from || []).length + txt(p.to || []).length);
    return Math.ceil(Math.min(220, Math.max(72, n * this.charWidth() + 10 + 15)));
  }

  fitColumns() {
    if (this.dead) return;
    const width = this.cardW || this.gridCard.clientWidth || 1000;
    if (!this.cardW && this.gridCard.clientWidth) this.cardW = this.gridCard.clientWidth;
    const mobile = width < MOBILE_W;
    const modeChanged = mobile !== this.mobile;
    this.mobile = mobile;
    this.grid.classList.toggle('sx-mobile', mobile);
    this.el.classList.toggle('sx-is-mobile', mobile);
    if (modeChanged && !this.facetsTouched && this.facetBtn) {
      this.facetsOpen = !mobile; // phones: facets on request, the table first
      this.renderFacetsToggle();
    }
    const zw = this.zonesWidth();
    const widthOf = (c) => (c.id === 'zones' ? zw : c.w);
    let cols;
    if (this.manualCols) {
      cols = COLUMNS.filter((c) => c.fixed || (this.manualCols.includes(c.id) && this.available(c)));
    } else {
      const avail = width - 2;
      const candidates = COLUMNS.filter((c) => this.available(c)).slice().sort((a, b) => a.prio - b.prio);
      const pick = new Set();
      let total = 0;
      // Strict priority: the first column that does not fit ends the list, so a less important
      // narrow column never shows while a more important wide one is hidden.
      for (const c of candidates) {
        if (!c.fixed && total + widthOf(c) > avail && pick.size >= 5) break;
        pick.add(c.id);
        total += widthOf(c);
      }
      cols = COLUMNS.filter((c) => pick.has(c.id));
    }
    // The zones column is hidden when zones cannot be known; say why, once, in the toolbar.
    const zs = this.zoneState();
    const zonesWanted = !this.manualCols || this.manualCols.includes('zones');
    if (zs.ok === false && zonesWanted && !mobile) {
      this.toolNote.textContent = zs.why === 'denied'
        ? 'Zones hidden: your login class cannot read the policy configuration they come from.'
        : 'Zones hidden: the policy configuration they come from could not be read.';
      this.toolNote.hidden = false;
    } else {
      this.toolNote.hidden = true;
    }
    const key = `${cols.map((c) => c.id).join(',')}|${zw}`;
    if (key !== this.colKey || modeChanged) {
      this.colKey = key;
      this.cols = cols;
      this.rowTemplate = this.emptyRow();
      const tpl = cols.map((c) => (c.fr ? `minmax(${widthOf(c)}px, ${c.fr}fr)` : `${widthOf(c)}px`)).join(' ');
      const min = cols.reduce((n, c) => n + widthOf(c), 0);
      this.grid.style.setProperty('--sx-cols', tpl);
      this.grid.style.setProperty('--sx-min', `${mobile ? 0 : min}px`);
      this.grid.setAttribute('aria-colcount', String(mobile ? 1 : cols.length));
      this.renderHeader();
      if (modeChanged) this.list.setRowHeight(this.rowHeight());
      this.list.reset();
      this.list.sync(true);
      this.renderSkeleton();
    }
  }

  setManualCols(ids) {
    this.manualCols = ids;
    prefSet(PREF.cols, ids ? ids.join(',') : null);
    this.colKey = null;
    this.fitColumns();
  }

  renderHeader() {
    if (!this.gridHead) return;
    const { h } = this;
    const [skey, dir] = this.sort.startsWith('-') ? [this.sort.slice(1), 'descending'] : [this.sort, 'ascending'];
    const cells = this.cols.map((c, i) => {
      const sorted = c.sort && c.sort === skey;
      const attrs = { class: ['sx-hc', `c-${c.id}`, c.num && 'num-col', sorted && 'sorted'], role: 'columnheader', 'aria-colindex': String(i + 1), title: c.title || null };
      if (c.sort) attrs['aria-sort'] = sorted ? dir : 'none';
      if (!c.sort) return h('div', attrs, h('span', { class: 'sr-only' }, c.title || c.label));
      return h(
        'div',
        attrs,
        h(
          'button',
          { class: 'sx-sortbtn', type: 'button', dataset: { sort: c.sort }, title: `${c.title || c.label}: sort${sorted ? (dir === 'ascending' ? ' descending' : ' ascending') : ''}` },
          h('span', null, c.label),
          h('span', { class: 'sx-sortmark', 'aria-hidden': 'true' }, sorted ? (dir === 'ascending' ? '▲' : '▼') : ''),
        ),
      );
    });
    if (this.mobile) {
      cells.length = 0;
      cells.push(h('div', { class: 'sx-hc sx-mhead', role: 'columnheader', 'aria-colindex': '1' }, 'Sessions', h('span', { class: 'faint' }, `\u00a0· sorted ${SORT_LABEL[this.sort] || `by ${(COL_BY_ID.get(skey) || {}).label || skey}${dir === 'descending' ? ' ▼' : ' ▲'}`}`)));
    }
    this.gridHead.replaceChildren(...cells);
    this.sortNote.textContent = `Sorted: ${SORT_LABEL[this.sort] || `${(COL_BY_ID.get(skey) || {}).label || skey} ${dir === 'descending' ? '▼' : '▲'}`}${this.hold ? ' · order held' : ''}`;
  }

  onHeadClick(e) {
    const btn = e.target instanceof Element ? e.target.closest('.sx-sortbtn') : null;
    if (!btn) return;
    const key = btn.dataset.sort;
    const cur = this.sort.replace(/^-/, '');
    const numeric = (COLUMNS.find((c) => c.sort === key) || {}).num;
    let next;
    if (cur === key) next = this.sort.startsWith('-') ? key : `-${key}`;
    else next = numeric && key !== 'dur' && key !== 'timeout' && key !== 'id' ? `-${key}` : key;
    this.sort = next;
    this.order.clear();
    this.saveRoute(false);
    this.renderHeader();
    this.recompute({ facets: false, anchor: false });
  }

  // ---- query -----------------------------------------------------------------------------------

  applyQuery(text, { push = false, fromRoute = false } = {}) {
    this.text = String(text || '');
    if (!this.q) return;
    const parsed = this.q.parse(this.text, { view: 'sessions' });
    if (parsed.error) {
      // The table keeps the last good filter: keep its chips visible (marked "still applied") and
      // keep the hash on it, so a reload or a shared link shows what the table shows.
      this.queryError = parsed.error;
      this.renderPlan();
      this.renderNotices();
      return;
    }
    this.queryError = null;
    this.serverError = null;
    if (this.bar) this.bar.setError(null);
    this.goodText = this.text;
    this.ast = parsed.ast;
    this.plan = this.planFor(parsed.ast);
    this.compileBrowser();
    const key = JSON.stringify(this.plan.device || {});
    if (!fromRoute) this.saveRoute(push);
    if (key !== this.deviceKey) {
      this.device = { ...(this.plan.device || {}) };
      this.deviceKey = key;
      this.failedPace = null;
      this.slowS = 0;
      this.resetDiff();
      if (!this.dead && this.list && !this.booting) this.poll(true);
    }
    this.recompute();
  }

  /**
   * The query split into device and browser parts. A device filter value the device did not accept,
   * and that the operator chose to filter in the browser instead, stays in the browser (the planner
   * says so in the explain sentence); the same key with another value goes to the device again.
   */
  planFor(ast) {
    const base = this.q.plan(ast, 'sessions');
    // The server names a rejected address as a prefix ("10.0.0.1/32" for src:10.0.0.1).
    const same = (a, b) => a === b || this.q.sameNet(a, b);
    const hold = Object.keys(base.device || {}).filter((k) => this.rejected.has(k) && same(this.rejected.get(k), base.device[k]));
    return hold.length ? this.q.plan(ast, 'sessions', { browserOnly: hold }) : base;
  }

  compileBrowser() {
    if (!this.q) return;
    const c = { policyIndex: this.ctx.store.policyIndex(), inventory: this.ctx.store.lastInventory };
    const F = this.q.FIELDS.sessions;
    // Zone keys read the policy -> zone map of the inventory. Without it every zone is unknown, so
    // zone terms are not evaluated at all (a negated one would otherwise keep every session).
    let browser = this.plan ? this.plan.browser : null;
    let all = this.ast || null;
    this.zoneIgnored = [];
    this.zoneIgnoredTop = new Set();
    if (this.zoneState().ok !== true && (this.hasZoneTerm(browser) || this.hasZoneTerm(all))) {
      const items = browser ? (browser.type === 'and' ? browser.items : [browser]) : [];
      const keptItems = [];
      for (const it of items) {
        const pruned = this.pruneZones(it);
        if (pruned === it) keptItems.push(it);
        else {
          const text = this.q.toQueryString(it);
          if (pruned === null) {
            this.zoneIgnored.push(text);
            this.zoneIgnoredTop.add(text);
          } else {
            keptItems.push(pruned);
            this.zoneIgnored.push(...this.zoneTerms(it));
          }
        }
      }
      browser = keptItems.length === 0 ? null : keptItems.length === 1 ? keptItems[0] : { type: 'and', items: keptItems };
      all = all ? this.pruneZones(all) : null;
    }
    this.matchBrowser = browser ? this.q.compile(browser, F, c) : () => true;
    this.browserActive = Boolean(browser);
    // While the device re-reads for a new device filter, the old rows are shown through the whole
    // query (device terms included), dimmed, so the table answers at once and never lies.
    this.matchAll = all ? this.q.compile(all, F, c) : () => true;
    this.match = this.stale ? this.matchAll : this.matchBrowser;
    this.renderPlan();
  }

  hasZoneTerm(node) {
    if (!node) return false;
    if (node.type === 'and' || node.type === 'or') return node.items.some((n) => this.hasZoneTerm(n));
    if (node.type === 'not') return this.hasZoneTerm(node.item);
    return node.type === 'term' && Boolean(node.key) && ZONE_KEYS.has(this.keyName(node.key));
  }

  /** The AST without zone terms (null when nothing is left to evaluate). Unknown inside OR or NOT is unknown. */
  pruneZones(node) {
    if (!node || !this.hasZoneTerm(node)) return node;
    if (node.type === 'term') return null;
    if (node.type === 'not') return null;
    if (node.type === 'or') return null;
    const kept = node.items.map((n) => this.pruneZones(n)).filter(Boolean);
    return kept.length === 0 ? null : kept.length === 1 ? kept[0] : { ...node, items: kept };
  }

  /** The zone parts of an item, as typed: "zone:dmz", "-from:trust", "(zone:a OR zone:b)". */
  zoneTerms(node) {
    if (!node || !this.hasZoneTerm(node)) return [];
    if (node.type === 'and') return node.items.flatMap((n) => this.zoneTerms(n));
    return [this.q.toQueryString(node)];
  }

  /** Chips and the explain sentence under the bar: the applied plan, its zone terms marked when they cannot be evaluated. */
  renderPlan() {
    if (!this.bar) return;
    this.qbHost.classList.toggle('sx-qb-stale', Boolean(this.queryError));
    if (!this.plan || !this.ast) {
      this.bar.setPlan(null);
      return;
    }
    const ignored = this.zoneIgnoredTop || new Set();
    const explain = this.plan.explain.map((e) => {
      const out = { ...e };
      if (ignored.has(e.text)) out.where = 'ignored'; // neither device nor browser: not applied
      if (this.queryError) {
        // Positions point into the last good text, not the one in the bar: no remove buttons.
        delete out.pos;
        delete out.end;
      }
      return out;
    });
    this.bar.setPlan({ ...this.plan, explain });
    // QueryBar draws chips for "device" and "browser" only: label the other ones here.
    for (const chip of this.bar.el.querySelectorAll('.qb-chip')) {
      const t = chip.querySelector('.qb-chip-text');
      const w = chip.querySelector('.qb-chip-where');
      const off = t && ignored.has(t.textContent);
      chip.classList.toggle('sx-chip-off', Boolean(off));
      if (off && w) {
        w.textContent = 'not applied';
        chip.title = 'Zone filters need the policy configuration (zones come from the policy each session matched); it is not available, so this term is not evaluated.';
      }
      chip.classList.toggle('sx-chip-still', Boolean(this.queryError));
      if (this.queryError) chip.title = `Still applied: the query in the bar has an error, so the table keeps this filter. ${chip.title || ''}`.trim();
    }
  }

  /**
   * A clicked device value as a query value. A value holding a hidden or direction-changing character
   * never goes into the query as it is: each such character becomes "*", which makes the term a
   * browser-side wildcard (never sent to the device), as Logs does. A wildcard needs a bare word, so
   * the other characters a bare word cannot hold become "*" too. null when nothing but "*" is left.
   */
  termValue(value) {
    const s = String(value);
    if (!this.fmt.hasControls(s, { all: true })) return qv(s);
    const w = Array.from(s, (c) => (this.fmt.hasControls(c, { all: true }) ? '*' : c))
      .join('')
      .replace(/[^A-Za-z0-9._\-/:*]/g, '*')
      .replace(/^[-!]/, '*')
      .replace(/\*+/g, '*');
    return w && w !== '*' ? w : null;
  }

  /** Add key:value (or -key:value) to the query, as clicking a value does. */
  addTerm(key, value, exclude = false) {
    if (!this.q || value === null || value === undefined || value === '') return;
    const v = this.termValue(value);
    if (v === null) {
      this.ctx.ui.toast('This value is only hidden characters, so it cannot be added as a filter.', 'warn');
      return;
    }
    const wild = this.fmt.hasControls(String(value), { all: true });
    const term = `${exclude ? '-' : ''}${key}:${v}`;
    const opposite = `${exclude ? '' : '-'}${key}:${v}`;
    // While the bar holds a query with an error, a click builds on the filter actually applied.
    let text = (this.queryError ? this.goodText : this.text).trim();
    const parsed = this.q.parse(text, { view: 'sessions' });
    if (parsed.ast) {
      const items = parsed.ast.type === 'and' ? parsed.ast.items : [parsed.ast];
      const strs = items.map((it) => (it.type === 'or' ? `(${this.q.toQueryString(it)})` : this.q.toQueryString(it)));
      if (strs.includes(term)) {
        this.ctx.ui.toast(`Already filtering by ${term}.`, 'info');
        return;
      }
      const oi = strs.indexOf(opposite);
      if (oi >= 0) text = strs.filter((_, i) => i !== oi).join(' ');
      else if (parsed.ast.type === 'or') text = `(${text})`;
    }
    text = text ? `${text} ${term}` : term;
    if (this.bar) this.bar.setValue(text);
    this.applyQuery(text, { push: true });
    const onDevice = Boolean(this.plan && this.plan.explain.some((e) => e.text === term && e.where === 'device'));
    const where = wild ? ' (its hidden characters match as *, in the browser)' : onDevice ? ' (device filter: a new read)' : '';
    this.ctx.ui.announce(`Filter ${this.P(term)} added${where}.`);
  }

  // ---- polling ---------------------------------------------------------------------------------

  intervalS() {
    const paced = sessionWaitS(this.failedPace || this.payload?.meta, this.every);
    return Math.max(paced, this.failure ? RETRY_S : 0, this.slowS || 0);
  }

  // During a pressure refusal refresh only the unfiltered gauge. The last
  // list, row history and observation time belong to the older list read.
  async pollPressureGauge() {
    const ctl = new AbortController();
    ctl.key = this.deviceKey;
    ctl.summaryOnly = true;
    this.inflight = ctl;
    const seq = ++this.pollSeq;
    let res;
    try {
      res = await this.ctx.api.get('/api/sessions', { scope: 'root', rows: 'none' }, { signal: ctl.signal });
    } finally {
      if (this.inflight === ctl) this.inflight = null;
    }
    if (this.dead || ctl.signal.aborted || res.aborted || seq !== this.pollSeq || res.status === 401) return;
    const data = res.data;
    if (res.ok && data?.meta?.rows === 'none' && data.summary) {
      this.pressureGauge = { summary: data.summary, meta: data.meta, received: Date.now() };
      this.renderStrip();
    }
    // A failed gauge cannot shorten or renew the list hold.
    this.schedule(this.pressureWait());
  }

  pressureWait() {
    const remaining = Math.max(0, this.limited.until - performance.now());
    // Use the same timer for the gauge and the list. At the deadline the list wins.
    return Math.min(Math.ceil(remaining), PRESSURE_GAUGE_S * 1000);
  }

  async poll(force = false) {
    clearTimeout(this.timer);
    this.timer = 0;
    if (this.dead) return;
    if (this.ctx.store.scope !== 'root') {
      this.renderAll();
      this.renderLive();
      return;
    }
    if (this.paused && !force) return;
    // The API parks idle GETs until activity resumes. Keep at most one due
    // poll here instead, so the view never times idle minutes as a read.
    if (this.idle) {
      this.idlePollDue = true;
      return;
    }
    this.idlePollDue = false;
    if (this.inflight) {
      // A new device filter supersedes the read in flight.
      if (this.inflight.key === this.deviceKey && !force) return;
      this.inflight.abort();
    }
    if (this.limited?.reason === 'pressure' && performance.now() < this.limited.until) {
      return this.pollPressureGauge();
    }
    const params = { scope: 'root', ...this.device };
    if (this.limit !== DEFAULT_LIMIT) params.limit = String(this.limit);
    const ctl = new AbortController();
    ctl.key = this.deviceKey;
    ctl.startedAt = performance.now();
    this.inflight = ctl;
    this.pairs?.begin?.(ctl.startedAt);
    const seq = (this.pollSeq += 1);
    const key = this.deviceKey;
    this.strip.classList.add('reading');
    this.renderReadProgress();
    let res, receivedAt;
    try {
      res = await this.ctx.api.get('/api/sessions', params, { signal: ctl.signal, onPark: (on) => this.parkRead(ctl, on) });
      receivedAt = performance.now();
    } finally {
      // A superseded read must not remove the new read's status or timer.
      if (this.inflight === ctl) {
        this.inflight = null;
        if (!this.dead) {
          this.strip.classList.remove('reading');
          this.renderReadProgress();
        }
      }
    }
    if (this.dead || ctl.signal.aborted || res.aborted || seq !== this.pollSeq) return;
    if (res.status === 401) {
      this.diagnostics?.reset();
      return; // the shell returns to sign-in
    }
    let accepted = false;
    let wait = this.intervalS() * 1000;
    const wasPressure = this.limited?.reason === 'pressure';
    if (wasPressure && !(res.status === 429 && res.reason === 'pressure')) this.pressureGauge = null;
    if (res.status !== 429 && this.limited) {
      this.limited = null;
      this.renderNotices();
    }
    if (res.ok) {
      const data = res.data || {};
      const reader = data.meta?.read_as;
      const previous = this.payload?.meta?.read_as;
      if (reader && (reader.user !== previous?.user || reader.backend !== previous?.backend)) this.diagnostics?.reset();
      const table = data.sessions;
      const st = table?.status;
      // A list that counts sessions but carries none contradicts itself: never read it as every
      // session ending (issue #137; the server answers such a list as failed).
      const unreadable = !TABLE_STATUSES.has(st) || (st === 'ok' && (!Array.isArray(table.rows)
        || (table.rows.length === 0 && Number(table.device_count) > 0)));
      this.slowS = 0;
      if (unreadable || st === 'failed' || (st === 'count-unknown' && table.reason === 'summary-failed')) {
        // Like a failed request, an unreadable table or transient device failure at HTTP 200
        // leaves the last good rows and read time in place while J-Wicket retries.
        this.ctx.ui.noteFixture(data.meta);
        this.halted = null;
        this.failure = {
          status: !unreadable && st === 'count-unknown' ? 'count-unknown' : 'failed',
          reason: unreadable ? null : table.reason || null,
          message: unreadable ? 'J-Wicket could not read the session table in the response.'
            : table.message || (st === 'failed' ? 'The device could not list the sessions.' : null),
          at: Date.now(),
        };
        if (data.meta) {
          const { suggested_interval_s, min_interval_s, read_s } = data.meta;
          if (suggested_interval_s || min_interval_s) this.failedPace = { suggested_interval_s, min_interval_s, read_s };
        }
        wait = this.intervalS() * 1000;
        this.renderAll();
      } else {
        const recovered = Boolean(this.failure);
        this.failure = null;
        if (key === this.deviceKey) {
          this.apply(data, { recovered });
          accepted = st === 'ok';
          // Use this reply's minimum and suggested interval for the very next poll.
          wait = this.intervalS() * 1000;
        }
        // A login class that may not list sessions, or a device that cannot, will not change by
        // asking again every few seconds (and each ask is a logged RPC): stop until the operator
        // refreshes. With device filters on, that answer may be about the filter: keep reading.
        const filtered = Object.keys(this.device).length > 0;
        if ((st === 'denied' || st === 'unsupported') && !filtered) this.halted = st;
        // A summary with no count J-Wicket can read does not change by asking again either.
        else if (st === 'count-unknown' && table.reason === 'no-count') this.halted = 'no-count';
        else this.halted = null;
        if (st === 'count-unknown' && table.reason === 'no-count-over-limit') {
          this.slowS = SLOW_S;
          wait = Math.max(wait, SLOW_S * 1000);
        }
        this.renderLive();
      }
    } else if (res.status === 429) {
      // Another read of this session (another tab, or the inventory) holds the device turn, or this
      // session read too recently: not a failure. Wait as the server asked, and at least the paced
      // wait; say so quietly. A busy reply for the same query is not retried early to join the
      // running list (Spec 004 5.5), but after a device filter change the payload on screen belongs
      // to the old query, so honour Retry-After instead of waiting the old query's full pace (#195).
      const retryMs = (Math.max(0, Number(res.retryAfter)) || 2) * 1000;
      const filterChanged = this.payloadDeviceKey != null && this.payloadDeviceKey !== this.deviceKey;
      wait = res.reason === 'busy' && filterChanged ? retryMs : Math.max(wait, retryMs);
      const now = Date.now();
      this.limited = { reason: res.reason || null, since: this.limited ? this.limited.since : now, n: (this.limited ? this.limited.n : 0) + 1 };
      if (this.limited.reason === 'pressure') {
        this.limited.refusedAt = performance.now();
        this.limited.until = this.limited.refusedAt + wait;
        // Do not report sessions ending or starting across a pressure gap.
        this.prevComplete = false;
        this.failure = null;
        wait = this.pressureWait();
        this.renderAll();
      } else if (wasPressure) {
        this.renderAll();
      } else {
        this.renderAge();
        this.renderNotices();
        this.renderGridState();
      }
    } else if (res.status === 400) {
      // The server refused a filter value (its validation is the contract): show it under the bar.
      this.serverError = (res.data && res.data.error) || 'The device filter was not accepted.';
      if (this.bar) this.bar.setError(this.serverError);
      this.renderAll();
      this.diagnostics?.record(res, receivedAt, false, false);
      return; // no retry until the query changes
    } else {
      this.failure = {
        status: res.status === 0 ? 'offline' : res.internal ? 'internal' : 'failed',
        message: (res.data && res.data.error) || `The session read failed (HTTP ${res.status}).`,
        at: Date.now(),
      };
      wait = Math.max(wait, RETRY_S * 1000);
      this.renderAll();
    }
    this.diagnostics?.record(res, receivedAt, accepted, !this.paused && !this.idle && !document.hidden);
    this.schedule(wait);
  }

  /**
   * api.js holds this read while the tab is hidden or idle (on), or lets it go on (off). Nothing is on
   * its way meanwhile, so the progress line stays blank and its clock starts when the read goes on.
   */
  parkRead(ctl, on) {
    ctl.parked = on;
    ctl.startedAt = performance.now();
    if (this.dead || this.inflight !== ctl) return;
    this.strip.classList.toggle('reading', !on);
    this.renderReadProgress();
  }

  setIdle(idle) {
    if (this.dead || idle === this.idle) return;
    this.idle = idle;
    if (this.inflight) this.renderReadProgress();
    this.pairs.interrupt();
    this.diagnostics?.interrupt();
    this.renderLive();
    if (!idle && this.idlePollDue) {
      this.idlePollDue = false;
      if (!this.halted && !this.serverError) this.poll();
    }
  }

  schedule(wait = this.intervalS() * 1000) {
    clearTimeout(this.timer);
    this.timer = 0;
    if (this.dead || this.paused || this.halted || this.ctx.store.scope !== 'root' || this.serverError) {
      this.nextAt = 0;
      this.renderNext();
      return;
    }
    this.nextAt = Date.now() + wait;
    this.timer = setTimeout(() => this.poll(false), wait);
    this.renderNext(wait);
  }

  togglePause() {
    this.paused = !this.paused;
    if (this.inflight) this.renderReadProgress();
    this.pairs.interrupt();
    this.diagnostics?.interrupt();
    this.renderLive();
    this.ctx.ui.announce(this.paused ? 'Sessions paused.' : 'Sessions live.');
    if (this.paused) {
      clearTimeout(this.timer);
      this.timer = 0;
      this.nextAt = 0;
      this.renderNext();
    } else {
      this.poll();
    }
  }

  setEvery(s) {
    this.every = s;
    prefSet(PREF.every, s);
    this.renderInterval();
    this.renderLive();
    if (this.limited?.reason === 'pressure') {
      // A higher floor can extend this hold, but changing the list interval
      // must neither shorten it nor replace an already scheduled gauge.
      this.limited.until = Math.max(this.limited.until, this.limited.refusedAt + this.intervalS() * 1000);
      return;
    }
    if (this.failure) {
      this.renderNotices();
      if (!this.payload) this.renderGridState();
    }
    if (!this.paused) this.schedule();
  }

  resetDiff() {
    this.pairs.reset();
    this.diagnostics?.reset();
    this.known.clear();
    this.sampleStamp = null;
    this.ended.clear();
    this.prevIds = null;
    this.prevComplete = false;
    this.order.clear();
    this.history = [];
    this.stats = { added: null, ended: null };
    this.stale = Boolean(this.payload);
    this.match = this.stale ? this.matchAll || this.match : this.matchBrowser || this.match;
    this.grid.classList.toggle('stale', this.stale);
  }

  // ---- applying a poll -------------------------------------------------------------------------

  apply(data, { recovered = false } = {}) {
    const ui = this.ctx.ui;
    ui.noteFixture(data.meta);
    this.ctx.store.setSessionsLast(data);
    const now = Date.now();
    // The read time as the server stamped it (whole seconds), for telling a reused session id apart.
    const readMs = Date.parse((data.meta && data.meta.read_at) || '');
    const readAt = Number.isFinite(readMs) ? readMs : now;
    // A reply that repeats a read already applied (the server's read time has not moved, or a reused
    // reply without one) shows the same rates and leaves every baseline and history unchanged (#140).
    const freshRead = Number.isFinite(readMs)
      ? !(Number.isFinite(this.sampleStamp) && readMs === this.sampleStamp)
      : !(data.meta && data.meta.reused === true);
    // A read time earlier than the last one (the device's clock was stepped back, or another routing
    // engine answered): no rate is measured across it, and every session starts a new baseline, as
    // Zone pairs resets on a stamp that went back (zonepairs.js). Treating it as a repeat instead
    // would freeze the last live rates until the clock passed the old stamp. The same holds when the
    // receipt clock stood still while the computer slept (#175).
    const at = performance.now(); // rates need elapsed time: a step of the wall clock would distort them
    if (freshRead) {
      const passed = readMs - this.sampleStamp;
      if (Number.isFinite(readMs) && Number.isFinite(this.sampleStamp)
        && (passed < 0 || passed - (at - this.sampleAt) > MAX_RECEIPT_LAG_MS)) {
        for (const k of this.known.values()) k.base = null;
      }
      this.sampleStamp = Number.isFinite(readMs) ? readMs : null;
      this.sampleAt = at;
    }
    this.failedPace = null;
    this.payload = data;
    this.payloadDeviceKey = this.deviceKey;
    this.readAt = now;
    this.lastOkAt = now;
    this.polls += 1;
    if (this.stale) {
      this.stale = false;
      this.current = [];
      this.match = this.matchBrowser || this.match;
      this.grid.classList.remove('stale');
    }
    if (recovered) {
      // After failed reads, new and ended are not claimed across the gap: this read starts the diff
      // again (rows and their rate history stay).
      this.ended.clear();
      this.prevIds = null;
      this.prevComplete = false;
    }
    const table = data.sessions || {};
    const idx = this.ctx.store.policyIndex();

    if (table.status !== 'ok') {
      // A guard's refusal (too many matches, or no count to tell) can pass: the pair waits for it.
      this.pairs?.reset({ keepNavigation: table.status === 'refused' || table.status === 'count-unknown' });
      this.current = [];
      this.ended.clear();
      this.prevIds = null;
      this.prevComplete = false;
      this.stats = { added: null, ended: null };
    } else {
      const complete = !table.truncated;
      const reliable = complete && this.prevComplete && this.prevIds !== null;
      const ids = new Set();
      const rows = [];
      let hasLocation = false;
      for (const raw of table.rows || []) {
        if (!raw || raw.id === null || raw.id === undefined) continue;
        const id = String(raw.id);
        if (ids.has(id)) continue;
        ids.add(id);
        const a = raw.in || {};
        const b = raw.out || {};
        const bytes = sum(a.bytes, b.bytes);
        const pkts = sum(a.packets, b.packets);
        const dur = Number(raw.duration);
        // When the session started: the device's start time when it sends one, else the read time
        // minus the session's age (whole seconds on both sides: 2 s of slack).
        const startKey = raw.start_time !== null && raw.start_time !== undefined && raw.start_time !== '' ? String(raw.start_time) : null;
        const startCalc = Number.isFinite(dur) ? readAt - dur * 1000 : null;
        let k = this.known.get(id);
        // The same id for another session: Junos may reuse a session id for a later session (inferred;
        // how soon is not known, Spec 005). A new
        // start time, or an age that went down, means a new session: forget the old one's counters
        // and rate history, and show the row as new with its average rate.
        if (k && ((startKey !== null && typeof k.startKey === 'string' && startKey !== k.startKey)
          || (startKey === null && startCalc !== null && Number.isFinite(k.startCalc) && Math.abs(startCalc - k.startCalc) > 2000)
          || (Number.isFinite(dur) && Number.isFinite(k.dur) && dur < k.dur))) {
          k = { firstAt: now, base: null, baseAt: 0, hist: [], newAt: now, polls: 0 };
          this.known.set(id, k);
        }
        if (!k) {
          k = { firstAt: now, base: null, baseAt: 0, hist: [], newAt: this.prevIds !== null && reliable ? now : 0, polls: 0 };
          this.known.set(id, k);
        }
        if (startKey !== null) k.startKey = startKey;
        if (startCalc !== null && !Number.isFinite(k.startCalc)) k.startCalc = startCalc;
        if (Number.isFinite(dur)) k.dur = dur;
        const cur = { in: counter(a.bytes), out: counter(b.bytes) };
        let rate;
        let kind;
        if (freshRead) {
          ({ rate, kind } = sessionRate(k.base, cur, (at - k.baseAt) / 1000, raw.duration));
          if (kind === 'live') {
            k.hist.push(rate);
            if (k.hist.length > RATE_HISTORY) k.hist.shift();
          }
          k.base = cur;
          k.baseAt = at;
          k.rate = rate;
          k.kind = kind;
          k.polls += 1;
        } else if (k.kind !== undefined) {
          ({ rate, kind } = k); // a repeated read: the rate already shown, nothing sampled
        } else {
          ({ rate, kind } = sessionRate(null, cur, 0, raw.duration));
        }
        const live = kind === 'live';
        if (raw.location) hasLocation = true;
        rows.push(this.viewModel(raw, { id, bytes, pkts, rate, live, kind, k, idx }));
      }
      // Ended: in the previous poll, gone now (only when both lists were complete).
      for (const [id, r] of this.ended) if (r._endedPoll < this.polls) this.ended.delete(id);
      let endedNow = 0;
      if (reliable) {
        for (const prev of this.current) {
          if (ids.has(prev.id) || prev._ended) continue;
          this.ended.set(prev.id, { ...prev, _ended: now, _endedPoll: this.polls, rate: 0, _live: false });
          endedNow += 1;
        }
      }
      for (const id of this.known.keys()) if (!ids.has(id) && !this.ended.has(id)) this.known.delete(id);
      if (this.known.size > MAX_TRACKED) {
        for (const id of [...this.known.keys()].slice(0, this.known.size - MAX_TRACKED)) this.known.delete(id);
      }
      this.markBackups(rows);
      this.pairs?.observe(data, rows);
      const added = rows.filter((r) => r._newAt === now).length;
      this.stats = reliable ? { added, ended: endedNow } : { added: null, ended: null };
      if (reliable && (added || endedNow)) {
        ui.announce(`${this.fmt.plural(added, 'new session')}, ${this.fmt.num(endedNow)} ended.`);
      }
      this.current = rows;
      this.prevIds = ids;
      this.prevComplete = complete;
      if (hasLocation !== Boolean(this.hasLocation)) {
        this.hasLocation = hasLocation;
        this.colKey = null; // the node column appears only when rows carry a location
      }
    }
    // Sessions matching the device filters, as the device counts them (the largest node's count on a
    // cluster): never the number of rows, which counts both copies of each session there.
    const matching = Number.isFinite(data.matching) ? data.matching : Number.isFinite(table.device_count) ? table.device_count : null;
    if (matching !== null) {
      this.history.push(matching);
      if (this.history.length > POLL_HISTORY) this.history.shift();
    }
    if (this.colKey === null) this.fitColumns();
    // renderAll updates the stats and grid state (including Zone pairs) once the rows are ready.
    this.recompute({ deferState: true });
    this.renderAll();
    this.tryOpenWanted();
    if (this.detail) this.detail.update();
  }

  zonesOf(policy, idx) {
    if (!policy || !idx) return null;
    // One shared object per policy and inventory (rows of the same policy have the same zones).
    if (this.zoneCacheFor !== idx) {
      this.zoneCacheFor = idx;
      this.zoneCache = new Map();
    }
    if (this.zoneCache.has(policy)) return this.zoneCache.get(policy);
    const z = this.zonesFromIndex(policy, idx);
    this.zoneCache.set(policy, z);
    return z;
  }

  zonesFromIndex(policy, idx) {
    const p = idx.get(policy);
    if (!p) return null;
    const from = p.from || [];
    const to = p.to || [];
    const txt = (zs) => (zs.length ? (zs.length === 1 ? zs[0] : `${zs[0]} +${zs.length - 1}`) : 'any');
    return {
      from: from.length === 1 ? from[0] : null,
      to: to.length === 1 ? to[0] : null,
      fromAll: from,
      toAll: to,
      fromText: txt(from),
      toText: txt(to),
      global: p.kind === 'global',
      inactive: Boolean(p.inactive),
      ambiguous: Boolean(p.ambiguous),
      id: p.id,
    };
  }

  /** The row as the table uses it: the API row itself (fresh from this poll), annotated in place. */
  viewModel(raw, { id, bytes, pkts, rate, live, kind, k, idx }) {
    const r = raw;
    r.id = id;
    r.rate = rate;
    r._live = live;
    r._rateKind = kind;
    r._bytes = bytes;
    r._pkts = pkts;
    r._newAt = k.newAt;
    r._firstAt = k.firstAt;
    r._zones = this.zonesOf(raw.policy, idx);
    r._role = this.q ? this.q.sessionRole(raw) : null;
    r._backup = false;
    r._backupWhy = null;
    return r;
  }

  /**
   * On a chassis cluster each session is listed by both nodes; mark the backup copies (the shared
   * rule, query.sessionCopies: a copy the device marks Backup, or, inferred, the zero-counter copy of
   * a session whose other copy has traffic).
   */
  markBackups(rows) {
    const copies = this.q ? this.q.sessionCopies(rows) : { backups: new Set(), why: new Map() };
    let count = 0;
    for (const r of rows) {
      r._backup = copies.backups.has(r.id);
      r._backupWhy = r._backup ? copies.why.get(r.id) || null : null;
      if (r._backup) count += 1;
    }
    this.backupCount = count;
  }

  // ---- filtering, sorting, facets --------------------------------------------------------------

  /**
   * The rows to keep in place while the table re-sorts under a scrolled viewport, best first: the
   * focused row, the selected row (each when on screen), then the visible rows from the top. None at
   * the top of the table, where new rows should appear.
   */
  scrollAnchors() {
    const L = this.list;
    if (!L || L.scrollTop <= 0 || !this.rows.length) return [];
    const w = L.range;
    const onScreen = (id) => {
      const i = id ? this.indexById.get(id) : undefined;
      return i !== undefined && i >= w.first && i <= w.last;
    };
    const keys = [];
    const f = L.focusedNode();
    if (f && onScreen(f.dataset.key)) keys.push(f.dataset.key);
    if (this.selId && onScreen(this.selId) && !keys.includes(this.selId)) keys.push(this.selId);
    for (let i = Math.max(0, w.first); i <= w.last && keys.length < 16; i += 1) if (this.rows[i] && !keys.includes(this.rows[i].id)) keys.push(this.rows[i].id);
    return L.anchorsFor(keys);
  }

  /** `anchor`: keep the viewed rows in place when scrolled (off for a new sort order, which reorders everything). */
  recompute({ facets = true, anchor = true, deferState = false } = {}) {
    if (!this.list) return;
    const anchors = anchor ? this.scrollAnchors() : [];
    const keepBackups = this.showBackups;
    const rows = [];
    let listed = 0;
    let shown = 0;
    let maxRate = 0;
    const match = this.match;
    const take = (r) => {
      if (!keepBackups && r._backup) return;
      if (!r._ended) listed += 1;
      let ok = true;
      try {
        ok = match(r);
      } catch (_err) {
        ok = true;
      }
      if (!ok) return;
      rows.push(r);
      if (!r._ended) shown += 1;
      if (Number.isFinite(r.rate) && r.rate > maxRate) maxRate = r.rate;
    };
    for (const r of this.current) take(r);
    for (const r of this.ended.values()) take(r);
    const key = this.sort.replace(/^-/, '');
    const desc = this.sort.startsWith('-');
    const get = SORTS[key] || SORTS.dur;
    // Sort keys once per row, not once per comparison.
    for (const r of rows) {
      r._sk = get(r);
      r._tk = Number(r.session_id) || r.id;
    }
    const by = (a, b) => {
      const c = cmp(a._sk, b._sk);
      return (desc ? -c : c) || cmp(a._tk, b._tk);
    };
    let ordered = rows;
    if (this.hold && this.order.size) {
      const fresh = [];
      const kept = [];
      for (const r of rows) (this.order.has(r.id) ? kept : fresh).push(r);
      fresh.sort(by);
      kept.sort((a, b) => this.order.get(a.id) - this.order.get(b.id));
      ordered = fresh.concat(kept);
    } else {
      rows.sort(by);
    }
    this.order = new Map();
    this.indexById = this.order;
    for (let i = 0; i < ordered.length; i += 1) this.order.set(ordered[i].id, i);
    this.rows = ordered;
    this.listedCount = listed;
    this.shownCount = shown;
    this.maxRate = maxRate;
    this.grid.setAttribute('aria-rowcount', String(ordered.length + 1));
    this.list.setCount(ordered.length);
    this.list.keepAnchor(anchors);
    this.list.sync(true);
    this.reshowHover();
    if (this.bar) {
      const ok = this.payload && this.payload.sessions && this.payload.sessions.status === 'ok';
      this.bar.setStatus(this.browserActive && ok ? `${this.fmt.num(this.shownCount)} of ${this.fmt.num(this.listedCount)}` : '');
    }
    if (facets) this.scheduleFacets();
    if (!deferState) {
      this.renderStats();
      this.renderGridState();
    }
  }

  /**
   * Facets are recomputed in the next animation frame (a separate, short piece of work that paints
   * in the same frame as the rows), and only while the rail is shown.
   */
  scheduleFacets() {
    if (!this.facetsOpen || this.facetTimer) return;
    this.facetTimer = requestAnimationFrame(() => {
      this.facetTimer = 0;
      if (!this.dead) this.renderFacets();
    });
  }

  facetData() {
    const metric = this.metric;
    const aggs = FACETS.map(() => new Map());
    const missing = FACETS.map(() => 0);
    let total = 0;
    for (const r of this.rows) {
      if (r._ended) continue;
      total += 1;
      const w = metric === 'bytes' ? r._bytes || 0 : metric === 'rate' ? (r._live ? r.rate || 0 : 0) : 1;
      for (let fi = 0; fi < FACETS.length; fi += 1) {
        const f = FACETS[fi];
        const agg = aggs[fi];
        const v = f.get(r);
        const has = v !== null && v !== undefined && v !== '';
        if (has) agg.set(v, (agg.get(v) || 0) + w);
        if (f.get2) {
          const v2 = f.get2(r);
          if (v2 !== null && v2 !== undefined && v2 !== '' && v2 !== v) agg.set(v2, (agg.get(v2) || 0) + w);
          else if (!has && (v2 === null || v2 === undefined || v2 === '')) missing[fi] += 1;
        } else if (!has) {
          missing[fi] += 1;
        }
      }
    }
    return FACETS.map((f, fi) => {
      const agg = aggs[fi];
      const top = [...agg.entries()].sort((a, b) => b[1] - a[1] || cmp(a[0], b[0])).slice(0, 8);
      return { ...f, top, distinct: agg.size, missing: missing[fi], total };
    });
  }

  // ---- rendering: head, strip, notices ---------------------------------------------------------

  renderAll() {
    this.el.classList.toggle('sx-offscope', this.ctx.store.scope !== 'root');
    const held = this.failure || this.limited?.reason === 'pressure';
    this.grid.classList.toggle('stale', Boolean(this.stale || held));
    const staleSince = held && this.payload && this.payload.meta ? this.payload.meta.read_at : null;
    this.staleChip.hidden = !staleSince;
    this.staleChip.textContent = staleSince ? `stale since ${this.fmt.time(staleSince)} UTC` : '';
    this.renderSub();
    this.renderStrip();
    this.renderNotices();
    this.renderGridState();
    this.renderLive();
  }

  renderSub() {
    const snap = this.ctx.store.lastInventory;
    const dev = snap && snap.device && snap.device.status === 'ok' ? snap.device : null;
    const meta = this.payload && this.payload.meta;
    const ra = (meta && meta.read_as) || {};
    const session = this.ctx.store.session || {};
    // The session table is the root system's whatever scope the shell is on (Spec 004).
    this.ctx.dom.viewSub(this.sub, {
      host: dev ? dev.hostname : null,
      scope: this.ctx.ui.scopeLabel('root'),
      user: ra.user || session.user || '',
      backend: ra.backend || session.backend || null,
    });
  }

  renderLive() {
    const { h } = this;
    const scopeOk = this.ctx.store.scope === 'root';
    const stopped = Boolean(this.halted) || !scopeOk || Boolean(this.serverError);
    const running = !this.paused && !stopped;
    // What the pill says is what the view is doing: reading for the first time, retrying after a
    // failed read, live, paused by the operator or by the shell's idle pause, or stopped.
    const mode = !running ? (stopped ? 'stopped' : 'paused') : this.idle ? 'idle' : this.limited?.reason === 'pressure' ? 'pressure' : this.failure ? 'retry' : !this.payload ? 'reading' : 'live';
    const s = this.intervalS();
    const countFail = Boolean(this.failure && this.failure.status === 'count-unknown');
    const sig = `${mode}|${s}|${this.every}|${this.halted}|${scopeOk}|${countFail}`;
    if (sig === this.liveSig) return;
    this.liveSig = sig;
    const text = { live: 'LIVE', pressure: 'SUMMARY', reading: 'READING…', retry: 'RETRY', paused: 'PAUSED', idle: 'PAUSED', stopped: 'STOPPED' }[mode];
    const halted = this.halted === 'no-count' ? 'no count' : this.halted;
    const sub = { live: `${s} s`, reading: '', retry: `${s} s`, paused: 'space', idle: 'idle', stopped: halted || (scopeOk ? 'filter' : 'scope') }[mode];
    this.livePill.className = ['live-pill', mode !== 'live' && 'paused', mode === 'retry' && 'sx-retry', mode === 'reading' && 'sx-first', mode === 'idle' && 'sx-idle'].filter(Boolean).join(' ');
    this.livePill.replaceChildren(...[h('span', { class: 'dot', 'aria-hidden': 'true' }), text, sub ? h('span', { class: 'sub' }, sub) : null].filter(Boolean));
    const label = {
      live: this.slowS
        ? `Live: the session table is read every ${s} s while the filtered count is not known (the table-wide count it depends on is read at most every ${SLOW_S} s). Pause (space).`
        : `Live: J-Wicket waits ${s} s after each read of the session table${this.every ? '' : ' (Auto: three times the read, at least 15 s)'}. Pause (space).`,
      pressure: 'Reading only the table-wide count while routing engine load is high. Pause (space).',
      reading: 'Waiting for the first Sessions response. Pause (space).',
      retry: countFail
        ? `The session count could not be read, so sessions were not listed; J-Wicket tries again every ${s} s. Pause (space).`
        : `The last read failed; J-Wicket tries again every ${s} s. Pause (space).`,
      paused: 'Paused. Resume live updates (space).',
      idle: 'Live reads paused: no activity. Move the pointer or press a key to resume.',
      stopped: this.halted === 'no-count'
        ? 'Not reading: this device\'s session summary reports no count J-Wicket can read. Refresh (r) reads once more.'
        : 'Not reading: see the message below. Refresh (r) reads once more.',
    }[mode];
    this.livePill.setAttribute('aria-pressed', running ? 'false' : 'true');
    this.livePill.setAttribute('aria-label', label);
    this.livePill.title = label;
    this.ctx.ui.setLive('sessions', mode === 'live' || mode === 'reading' || mode === 'idle' || mode === 'pressure');
  }

  renderInterval() {
    const { h } = this;
    const meta = this.failedPace || this.payload?.meta || {};
    const min = Number(meta.min_interval_s) || 0;
    const cur = this.intervalS();
    const auto = sessionWaitS(meta, null);
    const read = Number(meta.read_s);
    const key = `${min}|${cur}|${auto}|${this.every}|${read}`;
    if (key === this.intervalKey) return;
    this.intervalKey = key;
    const took = Number.isFinite(read) ? ` The last read took ${this.fmt.num(Math.round(read * 10) / 10)} s, so the wait is now ${auto} s.` : '';
    const autoTitle = `Auto: wait three times as long as the last read took, and at least ${DEFAULT_WAIT_S} s. Each read loads the device's routing engine while it runs and adds lines to its log.${took}`;
    this.intervalSeg.replaceChildren(
      h(
        'button',
        { type: 'button', 'aria-pressed': this.every ? 'false' : 'true', title: autoTitle, on: { click: () => this.setEvery(null) } },
        'Auto',
      ),
      ...INTERVALS.map((s) =>
        h(
          'button',
          {
            type: 'button',
            'aria-pressed': s === this.every ? 'true' : 'false',
            disabled: s < min ? true : null,
            title: s < min
              ? `The device allows a read every ${min} s at most`
              : `Wait at least ${s} s after each read, or three times the read if that is longer.${s < auto ? ` Auto already waits ${auto} s.` : ''}`,
            on: { click: () => this.setEvery(s) },
          },
          `${s}s`,
        ),
      ),
    );
  }

  renderNext(wait) {
    // The hairline under the strip fills until the next read (Web Animations: no forced layout).
    if (this.nextAnim) this.nextAnim.cancel();
    this.nextAnim = null;
    if (!wait || this.paused || typeof this.nextBar.animate !== 'function' || (REDUCED && REDUCED.matches)) return;
    this.nextAnim = this.nextBar.animate([{ transform: 'scaleX(0)' }, { transform: 'scaleX(1)' }], { duration: Math.max(200, wait), easing: 'linear', fill: 'forwards' });
  }

  renderStrip() {
    const fmt = this.fmt;
    const data = this.payload;
    const s = this.pressureGauge?.summary ?? data?.summary;
    const table = data && data.sessions;
    const ok = Boolean(s && s.status === 'ok');
    // A chassis cluster: each node holds a copy of every session, so the figures are the largest
    // node's and are never added up across nodes.
    const nodes = ok && Array.isArray(s.nodes) && s.nodes.length >= 2 ? s.nodes : null;
    const cluster = Boolean(nodes) || Boolean(table && Array.isArray(table.nodes) && table.nodes.length >= 2);
    this.activeCap.textContent = nodes ? 'Active sessions (largest node)' : 'Active sessions';
    this.matchCap.textContent = cluster ? 'Matching (largest node), per poll' : 'Matching, per poll';
    if (ok && Number.isFinite(s.active)) {
      this.gauge.update(s.active, s.max, { text: Number.isFinite(s.max) ? fmt.pct(s.active, s.max) : DASH, sub: '' });
      tick(this.activeNum, fmt.num(s.active));
      this.renderActiveOf();
    } else {
      this.gauge.update(null, null, { text: DASH, sub: '' });
      this.activeNum.textContent = DASH;
      this.activeOf.textContent = s && s.status && s.status !== 'ok' ? `summary ${s.status}` : '';
      this.activeOf.title = s && s.message ? this.P(s.message) : '';
    }
    this.renderNodes(nodes);
    this.renderFailed(ok ? s : null, nodes);
    this.spark.update(this.history);
    if (this.history.length) {
      const lo = Math.min(...this.history);
      const hi = Math.max(...this.history);
      this.sparkRange.textContent = lo === hi ? fmt.num(lo) : `${fmt.num(lo)}–${fmt.num(hi)}`;
    } else {
      this.sparkRange.textContent = '';
    }
    this.renderStats();
    this.renderAge();
    this.renderInterval();
  }

  /**
   * "of 524,288 maximum"; when the server answered from its table-wide gauge (a filtered read reuses
   * it for 30 s), how old that figure is, measured on the server's clock.
   */
  renderActiveOf() {
    const fmt = this.fmt;
    const s = this.pressureGauge?.summary ?? this.payload?.summary;
    if (!s || s.status !== 'ok' || !Number.isFinite(s.active)) return;
    const max = Number.isFinite(s.max) ? `of ${fmt.num(s.max)} maximum` : 'maximum not reported';
    let text = max;
    let title = '';
    if (s.cached) {
      const gaugeAt = Date.parse(s.read_at || '');
      const readAt = Date.parse((this.pressureGauge ?? this.payload)?.meta?.read_at || '');
      const lag = Number.isFinite(gaugeAt) && Number.isFinite(readAt) ? Math.max(0, readAt - gaugeAt) : 0;
      const now = Date.now();
      text = `${max} · table-wide, ${fmt.ago(new Date((this.pressureGauge?.received ?? this.lastOkAt) - lag), now)}`;
      title = 'Read without your filters at most every 30 s to keep the device\'s load down';
    }
    if (this.activeOf.textContent !== text) this.activeOf.textContent = text;
    if (this.activeOf.title !== title) this.activeOf.title = title;
  }

  /** One line under the gauge on a cluster: "node0 12,345 · node1 12,341 active" (never a sum). */
  renderNodes(nodes) {
    const { h } = this;
    const fmt = this.fmt;
    const sig = nodes ? JSON.stringify(nodes.map((n) => [n.node, n.active, n.max, n.failed])) : '';
    if (sig === this.sigs.nodes) return;
    this.sigs.nodes = sig;
    this.nodesEl.hidden = !nodes;
    if (!nodes) {
      this.nodesEl.replaceChildren();
      this.nodesEl.title = '';
      return;
    }
    const n2 = (v) => (Number.isFinite(v) ? fmt.num(v) : 'not reported');
    const parts = [];
    nodes.forEach((n, i) => {
      const name = n.node || `node ${i + 1}`;
      const differs = Number.isFinite(n.active) && nodes.some((o) => {
        if (o === n || !Number.isFinite(o.active)) return false;
        const big = Math.max(n.active, o.active);
        return big > 0 && Math.abs(n.active - o.active) / big > 0.01;
      });
      if (i) parts.push(SEP);
      parts.push(h(
        'span',
        { class: ['sx-node-n', differs && 'sx-node-diff'], title: differs ? 'This node\'s count differs from the other node\'s by more than 1 %' : null },
        h('span', { class: 'sx-node-name' }, this.V(name)),
        ` ${n2(n.active)}`,
      ));
    });
    parts.push(' active');
    this.nodesEl.replaceChildren(...parts);
    this.nodesEl.title = nodes.map((n, i) => `${this.P(n.node || `node ${i + 1}`)}: ${n2(n.active)} active of ${n2(n.max)} maximum, ${n2(n.failed)} failed`).join('; ');
  }

  /** Failed sessions as the device reports them, when any: one node's total, or each node's (never a sum). */
  renderFailed(s, nodes) {
    const fmt = this.fmt;
    let parts = null;
    if (nodes) {
      if (nodes.some((n) => Number(n.failed) > 0)) {
        parts = [];
        nodes.forEach((n, i) => {
          if (i) parts.push(SEP);
          parts.push(...this.V(n.node || `node ${i + 1}`), ` ${Number.isFinite(n.failed) ? fmt.num(n.failed) : DASH}`);
        });
        parts.push(' failed');
      }
    } else if (s && Number.isFinite(s.failed) && s.failed > 0) {
      parts = [`${fmt.num(s.failed)} failed`];
    }
    const sig = parts ? JSON.stringify(nodes ? nodes.map((n) => [n.node, n.failed]) : s.failed) : '';
    if (sig === this.sigs.failed) return;
    this.sigs.failed = sig;
    this.failedEl.hidden = !parts;
    this.failedEl.replaceChildren(...(parts || []));
    this.failedEl.title = parts
      ? `Failed-sessions as the device reports it (show security flow session summary). J-Wicket does not know why they failed.${nodes ? ' Each node as it reports it, never added up.' : ''}`
      : '';
  }

  renderStats() {
    const fmt = this.fmt;
    const st = this.stats;
    const set = (el, text) => tick(el, text);
    set(this.statNew, st.added === null ? DASH : st.added ? `+${fmt.num(st.added)}` : '0');
    set(this.statEnded, st.ended === null ? DASH : st.ended ? `−${fmt.num(st.ended)}` : '0');
    // Gold is an event: only a real count of new sessions is gold, not a zero or an unknown.
    this.statNew.closest('.sx-stat').classList.toggle('hot', Boolean(st.added));
    const table = this.payload && this.payload.sessions;
    const ok = table && table.status === 'ok';
    const listed = ok ? this.listedCount ?? (table.rows || []).length : null;
    set(this.statListed, listed === null ? DASH : fmt.num(listed));
    const differs = ok && this.browserActive && this.shownCount !== listed;
    if (differs) set(this.statShown, `· ${fmt.num(this.shownCount)} shown`);
    this.statShown.hidden = !differs;
    const box = this.statListed.closest('.sx-stat');
    box.classList.toggle('filtered', Boolean(differs));
    // On a cluster, how many sessions each node counts for the device filters (the device's figure).
    const tn = ok && Array.isArray(table.nodes) && table.nodes.length >= 2 ? table.nodes : null;
    const title = tn
      ? `${LISTED_TITLE}. Per node, as the device counts the matching sessions: ${tn.map((n, i) => `${this.P(n.node || `node ${i + 1}`)} ${Number.isFinite(n.device_count) ? fmt.num(n.device_count) : 'not reported'}`).join(', ')}.`
      : LISTED_TITLE;
    if (box.title !== title) box.title = title;
  }

  renderReadProgress() {
    const pending = this.idle || this.paused || this.inflight?.summaryOnly || this.inflight?.parked ? null : this.inflight;
    const table = this.payload && this.payload.sessions;
    const hasResults = Boolean(table) && table.status === 'ok';
    // As renderGridState sees it: a payload still loading shows the skeleton, as before any read.
    const hasPayload = Boolean(this.payload) && !(table && table.status === 'loading');
    const progress = pending ? sessionReadProgress(
      performance.now() - pending.startedAt, hasResults, this.payloadDeviceKey !== pending.key, hasPayload,
    ) : null;
    const say = readProgressAnnouncement(progress, pending ? pending.key : null, Boolean(pending && pending.announced), this.readSaid);
    if (pending) pending.announced = say.announced;
    this.readSaid = say.said;
    const time = progress ? progress.elapsed : '';
    // The line stays in the layout; empty spans leave it blank at its reserved height. Where nothing
    // else on the view can be read, the line shows only while a read has progress (sessions.css).
    this.readProgress.classList.toggle('sx-rp-busy', Boolean(progress));
    if (this.readProgressSay.textContent !== say.status) this.readProgressSay.textContent = say.status;
    if (this.readProgressQuiet.textContent !== say.quiet) this.readProgressQuiet.textContent = say.quiet;
    if (this.readProgressTime.textContent !== time) this.readProgressTime.textContent = time;
  }

  renderAge() {
    this.diagnostics?.tick();
    this.pairs?.expire();
    this.renderReadProgress();
    this.renderActiveOf();
    if (!this.payload) return;
    const at = this.payload.meta && this.payload.meta.read_at;
    this.readTime.textContent = at ? `${this.fmt.time(at)} UTC` : DASH;
    this.readTime.title = at ? this.fmt.stamp(at) : '';
    let suffix = '';
    if (this.failure) {
      suffix = ` · ${this.failure.status === 'offline' ? 'no answer' : this.failure.status === 'count-unknown' ? 'count not read' : 'read failed'}`;
    } else if (this.limited?.reason === 'pressure') {
      suffix = ' · list paused for routing engine load';
    } else if (this.limited) {
      suffix = this.limited.reason === 'busy' ? ' · waiting: another read on your session is running' : ' · waiting: J-Wicket\'s read limit (another tab may be reading)';
    }
    const text = `${this.fmt.ago(this.lastOkAt)}${suffix}`;
    if (this.readAgo.textContent !== text) this.readAgo.textContent = text;
    this.readAgo.classList.toggle('bad', Boolean(this.failure));
    this.readAgo.classList.toggle('wait', !this.failure && Boolean(this.limited));
  }

  renderNotices() {
    const { h } = this;
    const { icon } = this.ctx.dom;
    const fmt = this.fmt;
    const out = [];
    const sig = [];
    const note = (cls, iconName, text, ...actions) => {
      sig.push(cls, text, actions.filter(Boolean).length);
      // Notices may carry device text (a server message): hidden characters are shown.
      return h('div', { class: ['sx-note', cls] }, icon(iconName), h('span', { class: 'sx-note-t' }, this.ctx.dom.vis(text)), ...actions);
    };
    const btn = (label, fn, fk) => h('button', { class: 'btn sm', type: 'button', dataset: { fk: fk || label }, on: { click: fn } }, label);
    if (this.queryError) {
      const still = this.goodText ? `Still showing: ${this.goodText}.` : 'Still showing every session.';
      out.push(note('warn', 'alert', `The query has an error (${String(this.queryError.message).replace(/\.$/, '')}). ${still}`));
    }
    if (this.zoneIgnored && this.zoneIgnored.length) {
      const zs = this.zoneState();
      const terms = this.zoneIgnored.join(', ');
      const text = zs.why === 'loading'
        ? `Reading the policy configuration: ${terms} ${this.zoneIgnored.length === 1 ? 'is' : 'are'} applied once it arrives (zones come from the policy each session matched).`
        : `Zone filters need the policy configuration, which ${zs.why === 'denied' ? 'your login class cannot read' : 'could not be read'}, so ${terms} ${this.zoneIgnored.length === 1 ? 'is' : 'are'} not applied. An interface filter (iface:…) narrows by zone on the device instead.`;
      out.push(note(zs.why === 'loading' ? 'info' : 'warn', 'zone', text));
    }
    // A failed read with an earlier one on screen: this banner (the table stays, dimmed). With
    // nothing read yet, the state card in place of the table says it once.
    if (this.failure && this.payload) {
      if (this.failure.status === 'count-unknown') {
        // The count could not be read (transient): the card says so above the last good rows.
        sig.push('count-unknown', this.failure.message, this.intervalS());
        out.push(this.failureCard(true));
      } else {
        const when = ` Showing the read from ${fmt.time(this.payload.meta && this.payload.meta.read_at)} UTC.`;
        out.push(note('bad', this.failure.status === 'offline' ? 'wifi' : 'alert', `${this.failure.message}${when} Retrying every ${this.intervalS()} s.`, btn('Retry now', () => this.poll(true), 'retry')));
      }
    }
    // Consecutive 429s for a while: another read of this session holds the device turn.
    const pressure = this.payload?.meta?.pressure?.level;
    if (this.limited?.reason === 'pressure') {
      out.push(note('bad', 'alert', 'The routing engine is very busy. Full lists are paused. The table-wide count can still update. Narrow the device filter to 100 sessions or fewer. CLI: show security flow session summary'));
    } else if (pressure === 'elevated' || pressure === 'unknown') {
      const why = pressure === 'unknown' ? 'Routing engine load is unavailable.' : 'The routing engine is busy.';
      out.push(note('warn', 'clock', why + ' Lists are limited to 200 matches.'));
    } else if (pressure === 'high') {
      out.push(note('warn', 'alert', 'High routing engine load limits device-filtered lists to 100 matches.'));
    }
    if (this.limited && this.limited.reason !== 'pressure' && !this.failure && Date.now() - this.limited.since >= WAIT_NOTE_MS) {
      out.push(note('info', 'clock', 'Another J-Wicket read on your session (for example the policy inventory) is taking long; sessions resume when it finishes.'));
    }
    const table = this.payload && this.payload.sessions;
    if (table && table.status === 'ok' && table.truncated) {
      const more = this.limit < LIMITS[LIMITS.length - 1]
        ? btn(`Show up to ${fmt.num(LIMITS[LIMITS.length - 1])}`, () => {
          this.limit = LIMITS[LIMITS.length - 1];
          this.saveRoute(false);
          this.resetDiff();
          this.poll(true);
        })
        : null;
      const tail = ' New and ended are not tracked while the list is cut; narrow the query with a device filter.';
      const tn = Array.isArray(table.nodes) && table.nodes.length >= 2 ? table.nodes : null;
      if (tn) {
        // A cluster reply: the limit counts sessions, and both copies of each kept session are listed.
        const rows = Number.isFinite(table.returned) ? table.returned : (table.rows || []).length;
        out.push(note('warn', 'filter', `The device returned ${fmt.num(rows)} rows from ${tn.length} nodes (each session is listed by both); J-Wicket kept both copies of the first ${fmt.num(distinctSessions(table.rows))} sessions (limit ${fmt.num(this.limit)}).${tail}`, more));
      } else {
        const total = Number.isFinite(table.returned) ? table.returned : table.device_count;
        out.push(note('warn', 'filter', `The device returned ${fmt.num(total)} sessions; J-Wicket kept the first ${fmt.num((table.rows || []).length)} (limit ${fmt.num(this.limit)}).${tail}`, more));
      }
    }
    const noId = table && table.status === 'ok' ? rowsWithoutId(table) : 0;
    if (noId) {
      out.push(note('warn', 'alert', `The device sent ${fmt.plural(noId, 'row')} without a session identifier. ${noId === 1 ? 'It is' : 'They are'} not in this table, because J-Wicket cannot tell which session ${noId === 1 ? 'it is' : 'they are'} from one read to the next.`));
    }
    if (this.backupCount && !this.showBackups) {
      out.push(note('info', 'cluster', `Chassis cluster: ${fmt.plural(this.backupCount, 'backup copy', 'backup copies')} hidden (every session is listed by both nodes).`, btn('Show backup copies', () => this.setBackups(true), 'backups')));
    } else if (this.backupCount && this.showBackups) {
      out.push(note('info', 'cluster', `Showing ${fmt.plural(this.backupCount, 'backup copy', 'backup copies')} next to the active ones.`, btn('Hide backup copies', () => this.setBackups(false), 'backups')));
    }
    // Rebuilt only when the text changes (a focused button inside survives every poll).
    const key = JSON.stringify(sig);
    if (key === this.sigs.notices) return;
    this.sigs.notices = key;
    swapKeepFocus(this.ctx.dom.put, this.notices, ...out);
    this.notices.hidden = !out.length;
  }

  setBackups(show) {
    this.showBackups = show;
    this.saveRoute(false);
    this.recompute();
    this.renderNotices();
  }

  toggleHold() {
    this.hold = !this.hold;
    this.holdBtn.setAttribute('aria-pressed', this.hold ? 'true' : 'false');
    this.ctx.ui.announce(this.hold ? 'Row order held: rows stay where they are; new rows go on top.' : 'Rows re-sort on every poll.');
    this.renderHeader();
    if (!this.hold) this.recompute({ facets: false });
  }

  // ---- rendering: explicit states in place of the grid -----------------------------------------

  renderGridState() {
    const { h } = this;
    const { stateCard } = this.ctx.dom;
    const fmt = this.fmt;
    const btn = (label, fn, cls = 'btn sm') => h('button', { class: cls, type: 'button', dataset: { fk: label }, on: { click: fn } }, label);
    let card = null;
    let sig = null;
    // solo: no table to show, so no table chrome (toolbar, facets, frame); hard: nothing on this
    // view can be read at all, so the strip and the query bar go too and the card leads the view.
    let solo = false;
    let hard = false;
    let loading = false;
    const table = this.payload && this.payload.sessions;
    const history = h(
      'button',
      { class: 'btn sm', type: 'button', dataset: { fk: 'history' }, title: 'Sessions that closed are in the traffic log (RT_FLOW) or the on-box report, in Logs', on: { click: () => this.ctx.navigate('logs', { source: 'report' }) } },
      this.ctx.dom.icon('logs'),
      'Session history: Logs → on-box report',
    );
    if (!this.q || !this.ctx.QueryBar) {
      sig = 'engine';
      solo = hard = true;
      card = () => stateCard({ status: 'failed', title: 'The query engine did not load', message: 'Reload the page. If it keeps failing, the J-Wicket build on this device may be incomplete.', hint: null });
    } else if (this.ctx.store.scope !== 'root') {
      sig = 'scope';
      solo = hard = true;
      card = () => stateCard({
        status: 'unsupported',
        title: 'Sessions are listed for the root system only',
        message: 'Sessions are read for the root system (Junos\'s default for this read, inferred from the RPC schema); logical and tenant systems are not read yet.',
        hint: null,
        // The shell's scope switcher is the one control that changes scope (a hash without
        // scope=... does not return to root), so the button opens it.
        actions: [btn('Choose the root system', () => this.openScopeSwitcher()), history],
      });
    } else if (this.serverError) {
      sig = `server|${this.serverError}`;
      solo = true;
      card = () => stateCard({ status: 'failed', title: 'The device filter was not accepted', message: this.serverError, hint: 'Fix the value in the query; nothing is read until then.' });
    } else if (!this.payload || (table && table.status === 'loading')) {
      if (this.failure) {
        sig = `fail|${this.failure.status}|${this.failure.message}|${this.intervalS()}`;
        solo = true;
        card = () => this.failureCard(false);
      } else {
        loading = true;
      }
    } else if (!table || table.status !== 'ok') {
      const st = (table && table.status) || 'failed';
      const t = table || {};
      const more = st === 'refused'
        ? [this.payload.matching, t.max_listed, this.narrowing().map((s) => s.term), this.plan && this.plan.explain.map((e) => e.text)]
        : [t.reason, t.active, t.max_listed, t.summary_status, t.filters, this.device];
      sig = `table|${st}|${t.message}|${JSON.stringify(more)}`;
      solo = true;
      // Nothing on this view can be read: only when the device refused the unfiltered read. With
      // device filters on, the answer may be about the filter, and the query bar stays.
      hard = (st === 'denied' || st === 'unsupported') && !Object.keys(this.device).length;
      card = () => this.stateFor(table || { status: 'failed' }, hard ? [history] : null);
    } else if (!this.rows.length) {
      const listed = this.listedCount || 0;
      if (this.payloadDeviceKey !== this.deviceKey) {
        sig = 'empty-previous-device-filters';
        card = () => stateCard({
          status: 'empty',
          title: 'No rows from the previous read match the new filters',
          message: 'The device has not returned a list for these filters yet.',
        });
      } else if (listed && this.browserActive) {
        sig = `empty-browser|${listed}|${this.deviceSentence()}|${this.q.toQueryString(this.plan.browser)}`;
        card = () => stateCard({
          status: 'empty',
          title: 'No session matches the browser filter',
          message: `The device listed ${fmt.plural(listed, 'session')} for ${this.deviceSentence()}; none match ${this.q.toQueryString(this.plan.browser)}.`,
          actions: [btn('Clear the browser filter', () => this.clearBrowserPart())],
        });
      } else if (this.backupCount && !this.showBackups && this.current.length) {
        sig = 'empty-backups';
        card = () => stateCard({ status: 'empty', title: 'Only backup copies', message: 'Every listed row is a backup copy on the other cluster node.', actions: [btn('Show backup copies', () => this.setBackups(true))] });
      } else if (rowsWithoutId(table)) {
        sig = 'empty-no-id';
        card = () => stateCard({ status: 'empty', title: 'No session with an identifier', message: 'Every row the device listed came without a session identifier, so none can be shown here.' });
      } else {
        sig = `empty|${this.deviceSentence()}`;
        card = () => stateCard({
          status: 'empty',
          title: Object.keys(this.device).length ? 'No session matches the device filter' : 'No active sessions',
          message: Object.keys(this.device).length ? `The device has no session for ${this.deviceSentence()}.` : 'The device listed no flow sessions in this poll.',
          hint: 'The table refreshes on its own while live.',
        });
      }
    }
    this.el.classList.toggle('sx-solo', solo);
    this.el.classList.toggle('sx-solo-hard', hard);
    this.el.classList.toggle('sx-nodata', !this.payload && !loading);
    if (sig !== this.sigs.state) {
      // Rebuilt only when what it says changes: a focused button inside survives every poll.
      this.sigs.state = sig;
      swapKeepFocus(this.ctx.dom.put, this.gridState, card ? card() : null);
    }
    this.gridState.hidden = !card;
    this.grid.hidden = Boolean(card);
    this.skel.hidden = !loading;
    if (loading && !this.skel.firstChild) this.renderSkeleton();
    // The first read got a 429: say what the skeleton waits for.
    this.waitNote.hidden = !(loading && this.limited && this.limited.reason !== 'pressure');
    this.exportBtn.disabled = !this.rows.length;
    if (this.failure || this.limited || this.serverError) this.pairs.interrupt();
    else this.pairs.render();
  }

  /**
   * The card for a failed read: in place of the table when nothing was read yet, or (compact, in the
   * notices) above the last good rows when the session count could not be read.
   */
  failureCard(compact) {
    const { h } = this;
    const f = this.failure;
    const retry = h('button', { class: 'btn sm', type: 'button', dataset: { fk: 'retry' }, on: { click: () => this.poll(true) } }, 'Retry now');
    if (f.status === 'count-unknown') {
      return this.ctx.dom.stateCard({
        status: 'count-unknown',
        title: 'Not listed: the session count could not be read',
        message: f.message,
        hint: `J-Wicket tries again in ${this.intervalS()} s.`,
        actions: [retry],
        compact,
      });
    }
    return this.ctx.dom.stateCard({ status: f.status, message: f.message, hint: `J-Wicket tries again every ${this.intervalS()} s.`, actions: [retry], compact });
  }

  /** While nothing has been read: the real header and twelve rows shaped like the columns. */
  renderSkeleton() {
    if (!this.skel || this.skel.hidden) {
      if (this.skel) this.skel.replaceChildren();
      return;
    }
    const { h } = this;
    const widths = [70, 55, 85, 60, 75, 50, 90, 65];
    const rows = [];
    const rh = this.rowHeight();
    for (let i = 0; i < 12; i += 1) {
      const row = h('div', { class: ['sx-row', 'sx-skrow', this.mobile && 'm', i % 2 && 'odd'] });
      row.style.height = `${rh}px`;
      if (this.mobile) {
        const cell = h('div', { class: 'sx-c sx-mcell' });
        for (const [j, cls] of ['m-src', 'm-dst', 'm-meta'].entries()) {
          const b = h('span', { class: ['sk-line', cls] });
          b.style.width = `${widths[(i + j) % widths.length]}%`;
          cell.append(b);
        }
        row.append(cell);
      } else {
        for (const [ci, c] of this.cols.entries()) {
          const cell = h('div', { class: ['sx-c', `c-${c.id}`, c.num && 'num-col'] });
          if (c.id === 'status') cell.append(h('span', { class: 'sx-dot sk' }));
          else {
            const b = h('span', { class: 'sk-line' });
            b.style.width = `${widths[(i + ci) % widths.length]}%`;
            cell.append(b);
          }
          row.append(cell);
        }
      }
      rows.push(row);
    }
    this.skel.replaceChildren(...rows);
  }

  openScopeSwitcher() {
    const chip = document.getElementById('chip-scope');
    if (chip) chip.click();
    else this.ctx.navigate('sessions', { ...this.params(), scope: 'root' });
  }

  deviceSentence() {
    const entries = Object.entries(this.device);
    return entries.length ? entries.map(([k, v]) => `${k}=${v}`).join(', ') : 'the whole table';
  }

  clearBrowserPart() {
    if (!this.plan) return;
    const kept = this.plan.explain.filter((e) => e.where === 'device' && !e.refine).map((e) => e.text);
    const text = kept.join(' ');
    if (this.bar) this.bar.setValue(text);
    this.applyQuery(text, { push: true });
  }

  /** Drop the terms the device filtered on from the query; the browser terms stay as typed. */
  removeDeviceFilters() {
    if (!this.plan || !this.ast) return;
    const items = this.ast.type === 'and' ? this.ast.items : [this.ast];
    // plan() lists one explain entry per top-level item, in order.
    const kept = items.filter((_it, i) => !(this.plan.explain[i] && this.plan.explain[i].where === 'device'));
    const text = kept.length ? this.q.toQueryString(kept.length === 1 ? kept[0] : { type: 'and', items: kept }) : '';
    if (this.bar) this.bar.setValue(text);
    this.applyQuery(text, { push: true });
    this.ctx.ui.announce(text ? `Device filters removed; still filtering in the browser by ${this.P(text)}.` : 'Device filters removed.');
  }

  /** Keep the given device filters, but apply them in the browser (the device did not accept them). */
  filterInBrowser(filters) {
    for (const [k, v] of Object.entries(filters || {})) this.rejected.set(k, String(v));
    // The same query, planned again: those values now stay in the browser, and the read changes.
    const draft = this.queryError ? this.text : null;
    this.applyQuery(this.goodText, { push: false });
    if (draft !== null) this.applyQuery(draft); // a draft with an error stays in the bar, marked as such
    this.ctx.ui.announce(`Filtering ${Object.keys(filters || {}).join(', ')} in the browser; the device reads without ${Object.keys(filters || {}).length === 1 ? 'it' : 'them'}.`);
  }

  /** The most sessions J-Wicket lists in one read (500), as the server states it. */
  maxListed(table) {
    const meta = (this.payload && this.payload.meta) || {};
    if (table && Number.isFinite(table.max_listed)) return table.max_listed;
    return Number.isFinite(meta.max_listed) ? meta.max_listed : null;
  }

  /**
   * The device filters of a read the device did not accept, as query terms ("app=ftp, dport=21"):
   * from the server's `filters` (RPC parameter names), else the filters this view sent.
   */
  rejectedFilters(table) {
    const out = {};
    if (table && table.filters && typeof table.filters === 'object') {
      for (const [k, v] of Object.entries(table.filters)) out[RPC_KEY[k] || k] = String(v);
    }
    return Object.keys(out).length ? out : { ...this.device };
  }

  stateFor(table, extra = null) {
    const { h } = this;
    const { stateCard } = this.ctx.dom;
    const fmt = this.fmt;
    const status = table.status || 'failed';
    const btn = (label, fn, fk) => h('button', { class: 'btn sm', type: 'button', dataset: { fk: fk || label }, on: { click: fn } }, label);
    if (status === 'refused') {
      const matching = this.payload && Number.isFinite(this.payload.matching) ? this.payload.matching : null;
      const max = this.maxListed(table);
      const sugg = this.narrowing();
      const chips = sugg.map((s) =>
        h(
          'button',
          { class: 'sx-sugg', type: 'button', dataset: { fk: s.term }, title: this.P(`${s.why}. Adds ${s.term} to the query (filtered on the device).`), on: { click: () => this.addTerm(s.key, s.value, false) } },
          h('span', { class: 'sx-sugg-t' }, this.V(s.term)),
          h('span', { class: 'sx-sugg-w' }, this.V(s.why)),
        ),
      );
      const browserOnly = this.plan && this.plan.explain.filter((e) => e.where === 'browser').map((e) => e.text);
      let title = 'Too many sessions to list in one go';
      if (matching !== null && max !== null) title = `${fmt.num(matching)} sessions match: J-Wicket lists at most ${fmt.num(max)} at a time`;
      else if (matching !== null) title = `${fmt.num(matching)} sessions match: too many to list in one go`;
      return h(
        'div',
        { class: 'sx-refused' },
        stateCard({
          status: 'refused',
          title,
          message: table.message || null,
          hint: browserOnly && browserOnly.length
            ? `${browserOnly.join(', ')} ${browserOnly.length === 1 ? 'is' : 'are'} filtered in the browser, after the device has listed the rows, so ${browserOnly.length === 1 ? 'it does' : 'they do'} not make the list shorter. Add a device filter: ${DEVICE_KEYS_TEXT}.`
            : `Add a device filter: ${DEVICE_KEYS_TEXT}. Each one below narrows the read on the device itself.`,
          actions: chips.length ? [h('div', { class: 'sx-suggs' }, chips)] : null,
        }),
      );
    }
    if (status === 'count-unknown') {
      // Why the count is not known decides what helps (Spec 004): the reason, never the prose.
      const max = this.maxListed(table);
      if (table.reason === 'no-count') {
        return stateCard({
          status: 'count-unknown',
          title: 'Not listed: this device\'s session summary reports no count J-Wicket can read',
          message: table.message || null,
          hint: 'J-Wicket stops reading until you refresh (r): asking again every few seconds would add a logged RPC each time for a reply that will not change.',
          actions: [btn('Read again', () => this.poll(true), 'try')],
        });
      }
      if (table.reason === 'no-count-over-limit') {
        return stateCard({
          status: 'count-unknown',
          title: Number.isFinite(table.active)
            ? `Not listed: the filtered summary has no count, and ${fmt.num(table.active)} sessions are active`
            : 'Not listed: the filtered summary has no count',
          message: table.message || null,
          hint: max !== null
            ? `On this device the filtered summary returns no count, so J-Wicket lists only while the whole table has at most ${fmt.num(max)} sessions. A narrower filter does not change that.`
            : 'On this device the filtered summary returns no count, so J-Wicket lists only while the whole table is small enough. A narrower filter does not change that.',
        });
      }
      if (table.reason === 'summary-failed') {
        return stateCard({ status: 'count-unknown', title: 'Not listed: the session count could not be read', message: table.message || null, hint: `J-Wicket tries again in ${this.intervalS()} s.`, actions: [btn('Retry now', () => this.poll(true), 'retry')] });
      }
      return stateCard({ status: 'count-unknown', message: table.message || null });
    }
    const filtered = Object.keys(this.device).length > 0;
    if (status === 'filter-rejected' || ((status === 'denied' || status === 'unsupported') && filtered)) {
      // The device did not accept the filtered read (or refused it, with filters on): the filter is
      // the likely cause. Whether an invalid value makes Junos answer "syntax error" is inferred.
      const filters = this.rejectedFilters(table);
      const terms = Object.entries(filters).map(([k, v]) => `${k}=${v}`).join(', ');
      // The server's message may already end with the card's hint: say it once.
      const hint = (this.ctx.dom.STATE_HINTS || {})['filter-rejected'];
      return stateCard({
        status: 'filter-rejected',
        title: `The device did not accept the filter ${terms}`,
        message: table.message || null,
        hint: hint && table.message && String(table.message).includes(hint) ? null : undefined,
        actions: [
          btn('Remove device filters', () => this.removeDeviceFilters(), 'drop-device'),
          btn('Filter in the browser instead', () => this.filterInBrowser(filters), 'in-browser'),
        ],
      });
    }
    if (status === 'denied') {
      return stateCard({ status: 'denied', message: table.message, hint: 'Listing flow sessions needs the Junos view permission for security operational commands. J-Wicket reads as you and adds no rights.', actions: extra });
    }
    if (status === 'unsupported') {
      return stateCard({ status: 'unsupported', message: table.message, title: 'This device does not list flow sessions here', actions: extra });
    }
    return stateCard({ status: status === 'session-lost' ? 'session-lost' : 'failed', message: table.message, actions: [h('button', { class: 'btn sm', type: 'button', dataset: { fk: 'try' }, on: { click: () => this.poll(true) } }, 'Try again')] });
  }

  /** The canonical sessions key for a typed key or alias ("pol" -> "policy"). */
  keyName(key) {
    const F = (this.q && this.q.FIELDS.sessions) || {};
    const low = String(key).toLowerCase();
    for (const [name, def] of Object.entries(F)) if (name === low || (def.aliases || []).includes(low)) return name;
    return low;
  }

  /** One-click device filters that make a refused list shorter. */
  narrowing() {
    const out = [];
    const seen = new Set();
    const add = (key, value, why) => {
      // A name with hidden characters would become a browser-side wildcard: it cannot narrow the read.
      if (this.fmt.hasControls(String(value), { all: true })) return;
      const term = `${key}:${qv(value)}`;
      if (seen.has(term) || out.length >= 8 || (this.device && this.device[key] !== undefined)) return;
      seen.add(term);
      out.push({ key, value: String(value), term, why });
    };
    const snap = this.ctx.store.lastInventory;
    const zones = (snap && snap.scope && snap.scope.zones && snap.scope.zones.rows) || [];
    const ifaceOf = (zone) => ((zones.find((z) => z.name === zone) || {}).interfaces || []).map((i) => i.name);
    // Browser-only terms that name a policy or a zone: their interfaces narrow on the device.
    const idx = this.ctx.store.policyIndex();
    const walk = (node) => {
      if (!node) return;
      if (node.type === 'and' || node.type === 'or') node.items.forEach(walk);
      if (node.type !== 'term' || !node.key || node.values.length !== 1) return;
      const k = this.keyName(node.key);
      const v = node.values[0].text;
      if (k === 'policy' && idx.get(v)) {
        for (const z of idx.get(v).from || []) for (const i of ifaceOf(z)) add('iface', i, `zone ${z}, where ${v} starts`);
      }
      if (['zone', 'from', 'to'].includes(k)) for (const i of ifaceOf(v)) add('iface', i, `interface of zone ${v}`);
    };
    walk(this.plan && this.plan.browser);
    add('proto', 'udp', 'UDP only');
    add('proto', 'icmp', 'ICMP only');
    add('dport', '443', 'HTTPS');
    add('dport', '53', 'DNS');
    for (const z of zones) for (const i of (z.interfaces || []).map((x) => x.name).slice(0, 2)) add('iface', i, `zone ${z.name}`);
    return out;
  }

  // ---- rendering: rows -------------------------------------------------------------------------

  /** A clickable value (filter by it; Alt excludes). Focusable with the arrow keys inside a row. */
  /** `display` is device text (a string, shown with its hidden characters badged) or nodes built already. */
  fx(key, value, display, cls) {
    const shown = typeof display === 'string' ? this.V(display) : display;
    if (value === null || value === undefined || value === '') return this.h('span', { class: ['faint', cls] }, shown ?? DASH);
    return this.h('span', { class: ['fx', cls], tabindex: '-1', dataset: { k: key, v: String(value), fk: `${key}=${value}` } }, shown ?? this.V(String(value)));
  }

  /**
   * An address whose middle is cut (never its last group) when the column is too narrow. An IPv4
   * address (at most 15 characters) always fits its column, so it stays one text run.
   */
  addr(text) {
    if (String(text).length <= 15) return this.V(String(text));
    const [head, tail] = splitTail(text);
    return [this.h('span', { class: 'ip-h' }, this.V(head)), this.h('span', { class: 'ip-t' }, this.V(tail))];
  }

  /** What a cell shows depends only on this string: equal signatures, no DOM work. */
  cellSig(c, r) {
    const a = r.in || {};
    const b = r.out || {};
    switch (c.id) {
      case 'status': return `${this.statusOf(r).cls}|${r.validity}|${r.state}|${r.status}|${r._backupWhy || ''}`;
      case 'id': return r.session_id || r.id;
      case 'policy': return r.policy || '';
      case 'zones': {
        const z = r._zones;
        return z ? `${z.fromText}|${z.toText}|${z.from}|${z.to}|${z.global}|${z.ambiguous}` : `-|${r.policy || ''}`;
      }
      case 'proto': return a.proto || '';
      case 'src': return `${a.src}|${a.sport}`;
      case 'dst': return `${a.dst}|${a.dport}`;
      case 'nat': {
        const n = r.nat || {};
        return `${n.source}|${n.destination}|${b.dst}|${b.dport}|${b.src}|${b.sport}|${a.src}|${a.sport}|${a.dst}|${a.dport}`;
      }
      case 'app': return r.application || '';
      case 'iface': return `${a.iface}|${b.iface}`;
      case 'bytes': return `${a.bytes}|${b.bytes}`;
      case 'pkts': return `${a.packets}|${b.packets}`;
      case 'rate': {
        const w = this.maxRate > 0 && Number.isFinite(r.rate) ? Math.round(Math.sqrt(r.rate / this.maxRate) * 100) : 0;
        return `${Boolean(r._ended)}|${r._live}|${r._rateKind}|${rateShort(r.rate, this.fmt)}|${w}`;
      }
      case 'dur': return String(r.duration);
      case 'timeout': return `${r.timeout}|${r.configured_timeout}`;
      case 'validity': return r.validity || '';
      case 'node': return `${r.location}|${r._backup}`;
      default: return '';
    }
  }

  /**
   * The status dot: amber when the validity (sess-state) is reported and is not Valid. The HA state
   * (state, from session-state) never colours it; it is named in the label when the row has one.
   */
  statusOf(r) {
    if (r._ended) return { cls: 'ended', label: 'ended since the last poll' };
    const fresh = r._newAt && Date.now() - r._newAt < FLASH_MS * 2;
    const cls = !validOrUnknown(r.validity) ? 'warn' : r._backup ? 'backup' : fresh ? 'new' : 'ok';
    const label = [
      r._backup && `backup copy (${r._backupWhy})`,
      r.validity || 'validity unknown',
      r.state && `HA state ${r.state}`,
      r.status,
    ].filter(Boolean).join(', ');
    return { cls, label };
  }

  // These cells depend on a single value. Zone objects are shared by identity
  // within one inventory. Use raw keys, never display strings or joined signatures.
  // Only newly created, detached rows participate. Grid events are delegated.
  batchContent(batch, c, r) {
    let key;
    switch (c.id) {
      case 'policy': key = r.policy; break;
      case 'app': key = r.application; break;
      case 'proto': key = r.in?.proto; break;
      case 'validity': key = r.validity; break;
      case 'zones':
        if (!r._zones) return this.cellContent(c, r); // tooltip names the policy
        key = r._zones;
        break;
      default: return this.cellContent(c, r);
    }
    let cells = batch.get(c.id);
    if (!cells) {
      cells = new Map();
      batch.set(c.id, cells);
    }
    const seen = cells.get(key);
    if (seen) return seen.cloneNode(true);
    const content = this.cellContent(c, r);
    cells.set(key, content);
    return content;
  }

  cellContent(c, r) {
    const { h } = this;
    const fmt = this.fmt;
    const a = r.in || {};
    const b = r.out || {};
    switch (c.id) {
      case 'status': {
        const { cls, label } = this.statusOf(r);
        return h('span', { class: ['sx-dot', cls], title: this.P(label) }, h('span', { class: 'sr-only' }, this.V(label)));
      }
      case 'id':
        return h('span', { class: 'sx-id num' }, this.V(r.session_id || r.id));
      case 'policy':
        return this.fx('policy', r.policy, r.policy || DASH, 'sx-pol');
      case 'zones': {
        const z = r._zones;
        if (!z) return h('span', { class: 'faint', title: r.policy ? this.P(`Policy ${r.policy} is not in the inventory of this scope (a default policy?)`) : '' }, DASH);
        if (z.global && !z.fromAll.length && !z.toAll.length) return h('span', { class: 'faint', title: 'A global policy without from- or to-zones: the zones are not known from the policy' }, 'global');
        return h(
          'span',
          { class: 'sx-zones', title: z.ambiguous ? this.P(`Policy name used in several zone pairs: ${z.fromAll.join(', ')} → ${z.toAll.join(', ')}`) : null },
          z.from ? this.fx('from', z.from, z.from, 'sx-zone') : h('span', { class: 'sx-zone faint' }, this.V(z.fromText)),
          h('span', { class: 'sx-arr' }, ARROW),
          z.to ? this.fx('to', z.to, z.to, 'sx-zone') : h('span', { class: 'sx-zone faint' }, this.V(z.toText)),
        );
      }
      case 'proto':
        return this.fx('proto', a.proto, a.proto, 'sx-proto');
      case 'src':
        return this.endpoint(a.src, a.sport, 'src', 'sport');
      case 'dst':
        return this.endpoint(a.dst, a.dport, 'dst', 'dport');
      case 'nat':
        return this.natCell(r);
      case 'app':
        return this.fx('app', r.application, r.application || DASH, 'sx-app');
      case 'iface':
        return h('span', { class: 'sx-ifs' }, this.fx('iface', a.iface, a.iface, 'iface'), h('span', { class: 'sx-arr' }, ARROW), this.fx('iface', b.iface, b.iface, 'iface'));
      case 'bytes':
        return h(
          'span',
          { class: 'sx-bytes num', title: `${fmt.plural(a.bytes, 'byte')} from the client, ${fmt.num(b.bytes)} from the server` },
          h('span', { class: 'up' }, '↑', fmt.compact(a.bytes)),
          h('span', { class: 'down' }, '↓', fmt.compact(b.bytes)),
        );
      case 'pkts':
        return h('span', { class: 'num', title: `${fmt.plural(a.packets, 'packet')} from the client, ${fmt.num(b.packets)} from the server` }, fmt.compact(r._pkts));
      case 'rate': {
        const w = this.maxRate > 0 && Number.isFinite(r.rate) ? Math.sqrt(r.rate / this.maxRate) : 0;
        const bar = h('i', null);
        bar.style.setProperty('--w', `${Math.round(w * 100)}%`);
        // A live rate (from two polls) is bright; the average since the start is dim, no glyph; a
        // partial, missing or reset counter shows no rate and says why.
        const why = RATE_KIND_TEXT[r._rateKind] || RATE_KIND_TEXT.average;
        return h(
          'span',
          { class: ['sx-rate', r._live ? 'live' : 'avg'], title: r._ended ? 'ended' : Number.isFinite(r.rate) ? `${fmt.rate(r.rate)}: ${why}` : `No rate: ${why}` },
          h('span', { class: 'sx-rate-v num' }, r._ended || !Number.isFinite(r.rate) ? DASH : rateShort(r.rate, fmt)),
          h('span', { class: 'sx-rbar', 'aria-hidden': 'true' }, bar),
        );
      }
      case 'dur':
        return h('span', { class: 'num' }, fmt.duration(r.duration));
      case 'timeout': {
        const cfg = Number(r.configured_timeout);
        const left = Number(r.timeout);
        const frac = cfg > 0 && Number.isFinite(left) ? Math.max(0, Math.min(1, left / cfg)) : null;
        const bar = h('i', null);
        if (frac !== null) bar.style.setProperty('--w', `${Math.round(frac * 100)}%`);
        return h(
          'span',
          { class: ['sx-to', frac !== null && frac < 0.2 && 'low'], title: Number.isFinite(left) ? `${secs(left, fmt)} left of ${Number.isFinite(cfg) ? secs(cfg, fmt) : '?'}` : 'timeout not reported' },
          h('span', { class: 'num' }, Number.isFinite(left) ? fmt.duration(left) : DASH),
          frac !== null ? h('span', { class: 'sx-tbar', 'aria-hidden': 'true' }, bar) : null,
        );
      }
      case 'validity':
        return this.fx('validity', r.validity, r.validity || DASH, validOrUnknown(r.validity) ? 'muted' : 'pill amber');
      case 'node':
        return h('span', { class: 'sx-node' }, this.fx('node', r.location, r.location || DASH, 'mono'), r._backup ? h('span', { class: 'pill muted' }, 'backup') : null);
      default:
        return null;
    }
  }

  endpoint(ip, port, ipKey, portKey) {
    const { h } = this;
    if (!ip) return h('span', { class: 'faint' }, DASH);
    const v6 = String(ip).includes(':');
    const ipEl = this.fx(ipKey, ip, this.addr(v6 ? `[${ip}]` : ip), 'ip');
    return h(
      'span',
      { class: 'sx-ep', title: this.P(hp(ip, port)) },
      ipEl,
      port !== null && port !== undefined ? [h('span', { class: 'sx-colon' }, ':'), this.fx(portKey, port, String(port), 'port')] : null,
    );
  }

  /** A translated address:port (violet); the port is never cut, the address only in the middle. */
  natEp(key, ip, port) {
    const { h } = this;
    if (!ip) return h('span', { class: 'faint' }, DASH);
    const v6 = String(ip).includes(':');
    const kids = [...this.addr(v6 ? `[${ip}]` : ip)];
    if (port !== null && port !== undefined && port !== '') kids.push(h('span', { class: 'ip-p' }, ':', this.V(String(port))));
    return this.fx(key, ip, kids, 'nat');
  }

  natCell(r) {
    const { h } = this;
    const n = r.nat || {};
    const b = r.out || {};
    if (!n.source && !n.destination) return h('span', { class: 'faint sx-nonat' }, 'none');
    const parts = [];
    const tips = [];
    if (n.source) {
      parts.push(this.fx('nat', 'src', 'SNAT', 'sx-natb'));
      tips.push(`source NAT: ${hp((r.in || {}).src, (r.in || {}).sport)} → ${hp(b.dst, b.dport)}`);
    }
    if (n.destination) {
      parts.push(this.fx('nat', 'dst', 'DNAT', 'sx-natb'));
      tips.push(`destination NAT: ${hp((r.in || {}).dst, (r.in || {}).dport)} → ${hp(b.src, b.sport)}`);
    }
    if (n.source && !n.destination) parts.push(this.natEp('natsrc', b.dst, b.dport));
    else if (n.destination) parts.push(h('span', { class: 'sx-arr' }, ARROW), this.natEp('natdst', b.src, b.sport));
    return h('span', { class: 'sx-nat', title: this.P(tips.join('; ')) }, parts);
  }

  /** Which row takes Tab: the selected one when it is rendered, else the first visible one. */
  chooseTabRow(w) {
    const sel = this.selId && this.indexById.has(this.selId) ? this.indexById.get(this.selId) : -1;
    const next = sel >= w.start && sel <= w.end ? this.selId : this.rows[w.first] ? this.rows[w.first].id : null;
    if (next === this.tabId) return;
    const prev = this.tabId;
    this.tabId = next;
    // The row that held the Tab stop gives it up now (it may not be patched in this sync).
    const old = prev ? this.list.nodeFor(prev) : null;
    if (old) old.tabIndex = -1;
    const cur = next ? this.list.nodeFor(next) : null;
    if (cur) cur.tabIndex = 0;
  }

  // The column layout is stable across scroll frames. Build its empty, accessible grid
  // structure only when it changes. Never clone a live session, its focus or its values.
  emptyRow() {
    const node = this.h('div', { class: 'sx-row', role: 'row' });
    if (this.mobile) {
      node.append(this.h('div', { class: 'sx-c sx-mcell', role: 'gridcell', 'aria-colindex': '1' }));
    } else {
      this.cols.forEach((c, ci) => {
        node.append(this.h('div', { class: ['sx-c', `c-${c.id}`, c.num && 'num-col'], role: 'gridcell', 'aria-colindex': String(ci + 1) }));
      });
    }
    return node;
  }

  createRow(i, batch) {
    const node = this.rowTemplate.cloneNode(true);
    node._sigs = [];
    node._cells = Array.from(node.children);
    this.patchRow(node, i, true, batch);
    return node;
  }

  /** Bring a row node up to date for rows[i]: attributes, then only the cells whose signature changed. */
  patchRow(node, i, created = false, batch = null) {
    const r = this.rows[i];
    if (!r) return;
    const sel = this.selId === r.id;
    const age = r._newAt ? Date.now() - r._newAt : Infinity;
    const fresh = age < FLASH_MS;
    const cls = ['sx-row', 'vlist-row', fresh && 'sx-new', r._ended && 'sx-ended', r._backup && 'sx-backup', i % 2 && 'odd'].filter(Boolean).join(' ');
    if (node._cls !== cls) {
      // A row that becomes fresh while already on screen does not restart its wash.
      if (fresh && created) node.style.animationDelay = `-${Math.round(age)}ms`;
      node.className = cls;
      node._cls = cls;
    }
    const attrs = `${i}|${sel}|${this.tabId === r.id}`;
    if (node._attrs !== attrs) {
      node._attrs = attrs;
      node.setAttribute('aria-rowindex', String(i + 2));
      node.setAttribute('aria-selected', sel ? 'true' : 'false');
      node.tabIndex = this.tabId === r.id ? 0 : -1;
      node.dataset.id = r.id;
    }
    if (this.mobile) {
      const sig = this.mobileSig(r);
      if (node._sigs[0] !== sig) {
        node._sigs[0] = sig;
        const cell = node._cells[0];
        const fk = created ? null : focusKeyIn(cell);
        cell.replaceChildren(...this.mobileCell(r));
        if (fk) refocus(cell, fk);
      }
      return;
    }
    for (let ci = 0; ci < this.cols.length; ci += 1) {
      const c = this.cols[ci];
      const sig = this.cellSig(c, r);
      if (node._sigs[ci] === sig) continue;
      node._sigs[ci] = sig;
      const cell = node._cells[ci];
      const fk = created ? null : focusKeyIn(cell);
      const content = batch ? this.batchContent(batch, c, r) : this.cellContent(c, r);
      if (created && content) cell.append(content);
      else if (content) cell.replaceChildren(content);
      else cell.replaceChildren();
      if (fk) refocus(cell, fk);
    }
  }

  mobileSig(r) {
    const a = r.in || {};
    const n = r.nat || {};
    const b = r.out || {};
    return [this.statusOf(r).cls, a.src, a.sport, a.dst, a.dport, a.proto, r.policy, r.application, n.source, n.destination, b.src, b.sport, b.dst, b.dport,
      r._ended, r._live, r._rateKind, rateShort(r.rate, this.fmt), b.bytes, r.duration].join('|');
  }

  /**
   * Phone card, three 12 px lines:  ● source:port            ↓bytes · age
   *                                   → destination:port            rate
   *                                   policy · proto · NAT (the whole line)
   */
  mobileCell(r) {
    const { h } = this;
    const fmt = this.fmt;
    const a = r.in || {};
    const cell = (cls, ...kids) => h('div', { class: ['sx-m', cls] }, ...kids);
    const rate = r._ended ? 'ended' : rateShort(r.rate, fmt);
    return [
      cell('m-dot', this.cellContent(COL_BY_ID.get('status'), r)),
      cell('m-src', this.endpoint(a.src, a.sport, 'src', 'sport')),
      cell('m-size', h('span', { class: 'num' }, `↓${fmt.bytes((r.out || {}).bytes)} · ${fmt.duration(r.duration)}`)),
      cell('m-dst', h('span', { class: 'sx-arr' }, ARROW), this.endpoint(a.dst, a.dport, 'dst', 'dport')),
      cell(
        'm-meta',
        this.fx('policy', r.policy, r.policy || DASH, 'sx-pol'),
        a.proto ? [h('span', { class: 'sep' }, SEP), this.fx('proto', a.proto, a.proto, 'sx-proto')] : null,
        r.nat && (r.nat.source || r.nat.destination) ? [h('span', { class: 'sep' }, SEP), this.natCell(r)] : null,
        r.application ? [h('span', { class: 'sep' }, SEP), this.fx('app', r.application, r.application, 'sx-app')] : null,
      ),
      cell('m-rate', h('span', { class: ['num', r._live ? 'live' : 'avg'] }, rate)),
    ];
  }

  // ---- grid interaction ------------------------------------------------------------------------

  rowIndexOf(el) {
    const row = el instanceof Element ? el.closest('.sx-row') : null;
    if (!row || !row.dataset.id) return -1;
    return this.indexById.has(row.dataset.id) ? this.indexById.get(row.dataset.id) : -1;
  }

  onGridClick(e) {
    const t = e.target instanceof Element ? e.target : null;
    if (!t || this.gridHead.contains(t)) return;
    const sel = window.getSelection ? window.getSelection() : null;
    if (sel && !sel.isCollapsed && sel.toString()) return; // selecting text to copy, not filtering
    const token = t.closest('.fx');
    if (token && this.scroller.contains(token)) {
      e.preventDefault();
      this.addTerm(token.dataset.k, token.dataset.v, e.altKey);
      return;
    }
    const i = this.rowIndexOf(t);
    if (i >= 0) this.select(i, { open: true, focus: true });
  }

  onGridDblClick(e) {
    const i = this.rowIndexOf(e.target);
    if (i >= 0) this.select(i, { open: true });
  }

  /**
   * Keyboard in the table (role=grid, row focus): Up/Down, Page Up/Down, Home/End move the
   * selection with the focus; Enter opens the session. Right/Left walk the values of the focused
   * row; on a value, Enter filters by it and Alt+Enter excludes it; Escape returns to the row.
   */
  onGridKey(e) {
    const t = e.target instanceof Element ? e.target : null;
    if (!t || e.metaKey || e.ctrlKey) return;
    const value = t.classList.contains('fx') ? t : null;
    const row = t.closest('.sx-row');
    const onScroller = t === this.scroller;
    if (!row && !onScroller) return;
    const i = row ? this.rowIndexOf(row) : this.rows.findIndex((r) => r.id === this.selId);
    const page = Math.max(1, Math.floor((this.list.viewH - this.list.offset) / this.list.rowHeight) - 1);
    const move = (to) => {
      e.preventDefault();
      if (!this.rows.length) return;
      this.select(Math.max(0, Math.min(this.rows.length - 1, to)), { focus: true });
    };
    switch (e.key) {
      case 'ArrowDown': return move(i < 0 ? 0 : i + 1);
      case 'ArrowUp': return move(i < 0 ? 0 : i - 1);
      case 'PageDown': return move((i < 0 ? 0 : i) + page);
      case 'PageUp': return move((i < 0 ? 0 : i) - page);
      case 'Home': return move(0);
      case 'End': return move(this.rows.length - 1);
      default: break;
    }
    if (!row) return;
    const values = [...row.querySelectorAll('.fx')].filter((el) => el.getClientRects().length);
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault();
      const at = value ? values.indexOf(value) : -1;
      const next = e.key === 'ArrowRight' ? at + 1 : at - 1;
      if (next >= 0 && next < values.length) values[next].focus({ preventScroll: false });
      else if (next < 0 && value) row.focus({ preventScroll: true });
      return;
    }
    if (e.key === 'Escape' && value) {
      e.preventDefault();
      e.stopPropagation();
      row.focus({ preventScroll: true });
      return;
    }
    if (e.key === 'Enter') {
      e.preventDefault();
      if (value) {
        this.addTerm(value.dataset.k, value.dataset.v, e.altKey);
        return;
      }
      if (i >= 0) this.select(i, { open: true });
    }
  }

  select(i, { open = false, focus = false, scroll = true } = {}) {
    const r = this.rows[i];
    if (!r) return;
    const prev = this.selId;
    this.selId = r.id;
    if (scroll) this.list.scrollToIndex(i, 'nearest');
    // The selection moves by patching the two rows' attributes: no node is replaced.
    if (prev && prev !== r.id) this.list.patchKey(prev);
    this.chooseTabRow(this.list.range);
    this.list.patchKey(r.id);
    const node = this.list.nodeFor(r.id);
    if (focus && node) node.focus({ preventScroll: true });
    if (open) this.openDetail(r.id);
    else if (this.detail) this.openDetail(r.id);
    this.saveRoute(false);
  }

  onKey(e) {
    if (this.pairs.active) return;
    if (this.dead || e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return;
    const t = e.target;
    if (t instanceof Element) {
      if (t.closest('input, textarea, select, [contenteditable="true"], .layer, .dialog, .menu')) return;
    }
    if (!this.el.isConnected) return;
    if (e.key === 'j' || e.key === 'k') {
      if (!this.rows.length) return;
      e.preventDefault();
      const cur = this.rows.findIndex((r) => r.id === this.selId);
      const next = cur < 0 ? 0 : Math.max(0, Math.min(this.rows.length - 1, cur + (e.key === 'j' ? 1 : -1)));
      const inGrid = this.scroller.contains(document.activeElement);
      this.select(next, { focus: inGrid || !this.detail });
    } else if (e.key === 'Enter' && (t === document.body || t === document.getElementById('main') || (t instanceof Element && t.classList.contains('sx-row')))) {
      const cur = this.rows.findIndex((r) => r.id === this.selId);
      if (cur >= 0) {
        e.preventDefault();
        this.select(cur, { open: true });
      }
    }
  }

  onEscape() {
    this.closeMenu();
    this.hideHover(false);
  }

  // hover = / ≠ buttons: one floating element, placed next to the value under the pointer
  onGridOver(e) {
    const t = e.target instanceof Element ? e.target : null;
    if (!t || this.mobile) return;
    const token = t.closest('.fx');
    if (!token) return;
    this.showHover(token);
  }

  showHover(token) {
    clearTimeout(this.hoverTimer);
    const card = this.gridCard.getBoundingClientRect();
    const r = token.getBoundingClientRect();
    this.hover = { k: token.dataset.k, v: token.dataset.v };
    this.hov.hidden = false;
    this.hov.querySelector('[data-act="go"]').hidden = this.hover.k !== 'policy';
    this.hov.title = this.P(`${this.hover.k}:${this.hover.v}`);
    const w = this.hov.offsetWidth || 48;
    let x = r.right - card.left + 2;
    if (x + w > card.width - 4) x = Math.max(4, r.left - card.left - w - 2);
    this.hov.style.left = `${Math.round(x)}px`;
    this.hov.style.top = `${Math.round(r.top - card.top + r.height / 2 - 10)}px`;
    for (const el of this.scroller.querySelectorAll('.fx.hot')) el.classList.remove('hot');
    token.classList.add('hot');
  }

  keepHover() {
    clearTimeout(this.hoverTimer);
  }

  hideHover(delayed) {
    clearTimeout(this.hoverTimer);
    const go = () => {
      this.hov.hidden = true;
      this.hover = null;
      for (const el of this.scroller.querySelectorAll('.fx.hot')) el.classList.remove('hot');
    };
    if (delayed) this.hoverTimer = setTimeout(go, 160);
    else go();
  }

  reshowHover() {
    if (!this.hover || !this.pointer || this.hov.hidden) return;
    const el = document.elementFromPoint(this.pointer.x, this.pointer.y);
    const token = el instanceof Element ? el.closest('.fx') : null;
    if (token && this.scroller.contains(token)) this.showHover(token);
    else if (!(el instanceof Element && this.hov.contains(el))) this.hideHover(false);
  }

  hoverAct(e, exclude) {
    e.preventDefault();
    if (!this.hover) return;
    const { k, v } = this.hover;
    this.hideHover(false);
    this.addTerm(k, v, exclude);
  }

  hoverGo(e) {
    e.preventDefault();
    if (!this.hover) return;
    const { v } = this.hover;
    this.hideHover(false);
    this.openPolicy(v);
  }

  /**
   * Where a policy sits in Junos evaluation order, from the inventory: {n, of, where}. The device's
   * policy index is an internal ID, so the position comes from the configuration order (seq).
   */
  policyPosition(name) {
    if (!name) return null;
    const p = this.ctx.store.policyIndex().get(name);
    if (!p || p.ambiguous || !Number.isFinite(Number(p.seq))) return null;
    const pol = this.ctx.store.lastInventory && this.ctx.store.lastInventory.scope && this.ctx.store.lastInventory.scope.policies;
    if (!pol) return null;
    if (p.kind === 'global') {
      const of = Number(pol.global_count);
      return Number.isFinite(of) && of > 0 ? { n: Number(p.seq), of, where: 'the global policies' } : null;
    }
    if ((p.from || []).length !== 1 || (p.to || []).length !== 1) return null;
    const pair = (pol.zone_pairs || []).find((zp) => zp.from === p.from[0] && zp.to === p.to[0]);
    return pair && pair.count ? { n: Number(p.seq), of: Number(pair.count), where: `${p.from[0]} ${ARROW} ${p.to[0]}` } : null;
  }

  openPolicy(name) {
    const idx = this.ctx.store.policyIndex();
    const p = idx.get(name);
    // A name with hidden characters goes into the query as a wildcard; the selection is exact.
    const v = this.termValue(name);
    this.ctx.navigate('policies', { q: v ? `name:${v}` : null, sel: p && !p.ambiguous ? p.id : null });
  }

  // ---- facets ----------------------------------------------------------------------------------

  toggleFacets() {
    this.facetsOpen = !this.facetsOpen;
    this.facetsTouched = true;
    prefSet(PREF.facets, this.facetsOpen ? 'open' : 'closed');
    this.renderFacetsToggle();
    this.renderFacets();
  }

  renderFacetsToggle() {
    this.facetBtn.setAttribute('aria-pressed', this.facetsOpen ? 'true' : 'false');
    this.body.classList.toggle('facets-open', this.facetsOpen);
    this.facets.hidden = !this.facetsOpen;
  }

  /** Positive top-level key:value terms of the applied query ("dport:443"): those facet bars are gold. */
  activeTerms() {
    const out = new Set();
    if (!this.ast || !this.q) return out;
    const items = this.ast.type === 'and' ? this.ast.items : [this.ast];
    for (const it of items) {
      if (it.type !== 'term' || !it.key || (it.op !== ':' && it.op !== '=')) continue;
      for (const v of it.values) out.add(`${this.keyName(it.key)}:${v.text}`);
    }
    return out;
  }

  renderFacets() {
    if (!this.facetsOpen || !this.facets) return;
    const { h } = this;
    const fmt = this.fmt;
    const table = this.payload && this.payload.sessions;
    if (!table || table.status !== 'ok') {
      if (this.sigs.facets === 'none') return;
      this.sigs.facets = 'none';
      this.ctx.dom.put(this.facets, h('div', { class: 'fc-head' }, h('h2', { class: 'fc-title' }, 'Facets')), h('p', { class: 'fc-empty' }, 'Facets appear when the device lists sessions.'));
      return;
    }
    const data = this.facetData();
    const active = this.activeTerms();
    // Rebuilt only when the bars would change: a focused facet button survives the poll.
    const sig = JSON.stringify([this.metric, [...active], data.map((f) => [f.top, f.distinct, f.missing, f.total])]);
    if (sig === this.sigs.facets) return;
    this.sigs.facets = sig;
    const val = (n) => (this.metric === 'bytes' ? fmt.bytes(n) : this.metric === 'rate' ? fmt.rate(n) : fmt.num(n));
    const seg = h(
      'div',
      { class: 'seg fc-metric', role: 'group', 'aria-label': 'Rank facets by' },
      METRICS.map((m) =>
        h('button', { type: 'button', 'aria-pressed': m.id === this.metric ? 'true' : 'false', title: m.title, dataset: { fk: `metric:${m.id}` }, on: { click: () => this.setMetric(m.id) } }, m.label),
      ),
    );
    const groups = data.map((f) => {
      const max = f.top.length ? f.top[0][1] : 0;
      const items = f.top.map(([v, n]) => {
        const bar = h('i', null);
        bar.style.setProperty('--w', `${max > 0 ? Math.max(2, Math.round((n / max) * 100)) : 0}%`);
        const label = String(v);
        const on = active.has(`${f.key}:${label}`);
        return h(
          'li',
          { class: ['fc-item', on && 'on'] },
          h(
            'button',
            {
              class: 'fc-btn',
              type: 'button',
              'aria-pressed': on ? 'true' : null,
              title: this.P(on ? `Already filtering by ${f.key}:${label}` : `Filter by ${f.key}:${label} (Alt-click: exclude)`),
              dataset: { fk: `${f.key}=${label}` },
              on: { click: (e) => this.addTerm(f.key, v, e.altKey) },
            },
            h('span', { class: 'fc-label' }, this.V(label)),
            h('span', { class: 'fc-n num' }, val(n)),
            h('span', { class: ['fc-bar', f.cls], 'aria-hidden': 'true' }, bar),
          ),
          h('button', { class: 'fc-x', type: 'button', title: this.P(`Exclude ${f.key}:${label}`), 'aria-label': this.P(`Exclude ${f.key} ${label}`), dataset: { fk: `${f.key}!=${label}` }, on: { click: () => this.addTerm(f.key, v, true) } }, '≠'),
        );
      });
      const empty = !f.top.length
        ? h('p', { class: 'fc-empty' }, f.missing && f.total ? `Not reported for ${f.total === 1 ? 'this session' : `these ${fmt.plural(f.total, 'session')}`}.` : 'No sessions.')
        : null;
      return h(
        'section',
        { class: 'fc-group', 'aria-label': f.title },
        h('h3', { class: 'fc-gtitle' }, f.title, h('span', { class: 'fc-distinct num' }, f.distinct ? `${fmt.num(f.distinct)} distinct` : '')),
        empty,
        f.top.length ? h('ul', { class: 'fc-list' }, items) : null,
      );
    });
    const total = data[0] ? data[0].total : 0;
    swapKeepFocus(this.ctx.dom.put, this.facets,
      h('div', { class: 'fc-head' }, h('h2', { class: 'fc-title' }, 'Top 8'), seg),
      h('div', { class: 'fc-groups' }, groups),
      h('p', { class: 'fc-foot' }, `Over the ${total === 1 ? 'session' : fmt.plural(total, 'session')} shown. Click: filter${SEP}Alt-click: exclude.`),
    );
  }

  setMetric(id) {
    this.metric = id;
    prefSet(PREF.metric, id);
    this.renderFacets();
  }

  // ---- menus -----------------------------------------------------------------------------------

  closeMenu(focusBtn = false) {
    if (!this.menu) return;
    const { el, btn, onDoc } = this.menu;
    el.remove();
    document.removeEventListener('pointerdown', onDoc, true);
    btn.setAttribute('aria-expanded', 'false');
    this.menu = null;
    if (focusBtn) btn.focus({ preventScroll: true });
  }

  openMenu(btn, title, items) {
    const wasOpen = this.menu && this.menu.btn === btn;
    this.closeMenu();
    if (wasOpen) return;
    const { h } = this;
    const el = h('div', { class: 'menu menu-fixed sx-menu', role: 'menu', 'aria-label': title }, h('div', { class: 'menu-head' }, title), items);
    const focusables = () => [...el.querySelectorAll('[role^="menuitem"]')];
    el.addEventListener('keydown', (e) => {
      const list = focusables();
      const at = list.indexOf(document.activeElement);
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        list[Math.min(list.length - 1, at + 1)].focus();
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        list[Math.max(0, at - 1)].focus();
      } else if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        this.closeMenu(true);
      } else if (e.key === 'Tab') {
        this.closeMenu();
      }
    });
    const onDoc = (e) => {
      if (!el.contains(e.target) && !btn.contains(e.target)) this.closeMenu();
    };
    document.addEventListener('pointerdown', onDoc, true);
    document.body.append(el);
    const r = btn.getBoundingClientRect();
    const w = el.offsetWidth;
    // Keep the whole menu on screen: below the button when it fits, else above it, and never under
    // the phone-width bottom navigation (the rail moves there).
    const rail = document.getElementById('rail');
    const rr = rail ? rail.getBoundingClientRect() : null;
    const floor = rr && rr.height && rr.top > window.innerHeight / 2 ? rr.top : window.innerHeight;
    const below = floor - r.bottom - 14;
    const above = r.top - 14;
    const natural = el.scrollHeight;
    if (natural > below && above > below) {
      const mh = Math.min(natural, above);
      el.style.maxHeight = `${Math.floor(mh)}px`;
      el.style.top = `${Math.round(r.top - 6 - mh)}px`;
    } else {
      el.style.maxHeight = `${Math.floor(Math.max(120, below))}px`;
      el.style.top = `${Math.round(r.bottom + 6)}px`;
    }
    el.style.left = `${Math.round(Math.max(8, Math.min(window.innerWidth - w - 8, r.right - w)))}px`;
    btn.setAttribute('aria-expanded', 'true');
    this.menu = { el, btn, onDoc };
    const first = focusables()[0];
    if (first) first.focus({ preventScroll: true });
  }

  menuItem(label, onClick, { checked = null, meta = null, iconName = null, keepOpen = false } = {}) {
    const { h } = this;
    const { icon } = this.ctx.dom;
    const role = checked === null ? 'menuitem' : 'menuitemcheckbox';
    return h(
      'div',
      {
        role,
        tabindex: '-1',
        'aria-checked': checked === null ? null : checked ? 'true' : 'false',
        class: ['sx-mi', checked && 'on'],
        on: {
          click: () => {
            onClick();
            if (!keepOpen) this.closeMenu(true);
          },
          keydown: (e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              e.currentTarget.click();
            }
          },
        },
      },
      checked !== null ? h('span', { class: 'sx-check', 'aria-hidden': 'true' }, checked ? icon('check') : null) : iconName ? icon(iconName) : null,
      h('span', { class: 'opt-label' }, label),
      meta ? h('span', { class: 'opt-meta' }, meta) : null,
    );
  }

  openColumnsMenu() {
    const { h } = this;
    const current = new Set(this.cols.map((c) => c.id));
    const items = COLUMNS.filter((c) => !c.fixed).map((c) =>
      this.menuItem(c.title && c.label.length < 3 ? c.title : c.label, () => {
        const ids = COLUMNS.filter((x) => !x.fixed && (x.id === c.id ? !current.has(x.id) : current.has(x.id))).map((x) => x.id);
        this.setManualCols(ids.length ? ids : null);
        this.closeMenu();
        this.openColumnsMenu();
      }, { checked: current.has(c.id), meta: c.onlyWith && !this.available(c) ? 'cluster only' : null, keepOpen: true }),
    );
    const comfy = document.documentElement.dataset.density === 'comfortable';
    this.openMenu(this.colBtn, 'Columns', [
      ...items,
      h('div', { class: 'sx-msep', role: 'separator' }),
      this.menuItem(this.manualCols ? 'Fit columns to the width (automatic)' : 'Automatic: columns fit the width', () => this.setManualCols(null), { iconName: 'sidebar', meta: this.manualCols ? null : 'on' }),
      this.menuItem(comfy ? 'Dense rows' : 'Comfortable rows', () => this.toggleDensity(), { iconName: 'rows' }),
    ]);
  }

  toggleDensity() {
    // Row density is a shell preference (rail foot, palette, this menu): the shell stores it and
    // dispatches jwicket:density, which refits the rows.
    if (typeof this.ctx.ui.toggleDensity === 'function') this.ctx.ui.toggleDensity();
  }

  openSortMenu() {
    const choices = [
      ['dur', 'Newest first'], ['-dur', 'Oldest first'], ['-rate', 'Fastest (live rate)'], ['-bytes', 'Most bytes'],
      ['timeout', 'Expiring first'], ['src', 'Source address'], ['dst', 'Destination address'], ['policy', 'Policy'], ['id', 'Session ID'],
    ];
    this.openMenu(this.sortBtn, 'Sort sessions', choices.map(([key, label]) => this.menuItem(label, () => {
      this.sort = key;
      this.order.clear();
      this.saveRoute(false);
      this.renderHeader();
      this.recompute({ facets: false, anchor: false });
    }, { checked: this.sort === key })));
  }

  openExportMenu() {
    const n = this.rows.filter((r) => !r._ended).length;
    this.openMenu(this.exportBtn, `Export ${this.fmt.plural(n, 'row')} on screen`, [
      this.menuItem('CSV (spreadsheet)', () => this.exportAs('csv'), { iconName: 'download', meta: '.csv' }),
      this.menuItem('JSON (with the stamp)', () => this.exportAs('json'), { iconName: 'download', meta: '.json' }),
      this.menuItem('Copy a link to this view', () => this.ctx.ui.copy(location.href, 'Link copied. It holds the query and sort, not device data.'), { iconName: 'link' }),
    ]);
  }

  // ---- export ----------------------------------------------------------------------------------

  stamp() {
    const snap = this.ctx.store.lastInventory;
    const dev = snap && snap.device && snap.device.status === 'ok' ? snap.device : {};
    const meta = (this.payload && this.payload.meta) || {};
    const table = (this.payload && this.payload.sessions) || {};
    const withoutId = table.status === 'ok' ? rowsWithoutId(table) : 0;
    const st = {
      generator: 'J-Wicket',
      kind: 'flow sessions (current view)',
      device: dev.hostname || null,
      model: dev.model || null,
      junos: dev.version || null,
      read_as: (meta.read_as && meta.read_as.user) || (this.ctx.store.session && this.ctx.store.session.user) || null,
      read_at: meta.read_at || null,
      exported_at: new Date().toISOString().replace(/\.\d{3}Z$/, 'Z'),
      query: this.goodText, // the query the rows follow, not a draft with an error in the bar
      device_filters: meta.device_filters || {},
      browser_filter: this.plan && this.plan.browser ? this.q.toQueryString(this.plan.browser) : '',
      sort: this.sort,
      rows: this.rows.filter((r) => !r._ended).length,
      listed: this.listedCount || 0,
      limit: meta.limit || this.limit,
      truncated: Boolean(table.truncated),
      backup_copies_hidden: this.showBackups ? 0 : this.backupCount,
      fixture: Boolean(meta.fixture),
    };
    if (withoutId) st.rows_without_id = withoutId;
    return st;
  }

  exportRow(r) {
    const a = r.in || {};
    const b = r.out || {};
    const n = r.nat || {};
    const z = r._zones || {};
    return {
      session_id: r.session_id,
      location: r.location,
      state: r.state,
      validity: r.validity,
      status: r.status,
      policy: r.policy,
      policy_index: r.policy_index,
      from_zone: z.fromAll ? z.fromAll.join(' ') : '',
      to_zone: z.toAll ? z.toAll.join(' ') : '',
      protocol: a.proto,
      source_address: a.src,
      source_port: a.sport,
      destination_address: a.dst,
      destination_port: a.dport,
      nat_source_address: n.source ? b.dst : '',
      nat_source_port: n.source ? b.dport : '',
      nat_destination_address: n.destination ? b.src : '',
      nat_destination_port: n.destination ? b.sport : '',
      application: r.application,
      ingress_interface: a.iface,
      egress_interface: b.iface,
      bytes_from_client: a.bytes,
      bytes_from_server: b.bytes,
      packets_from_client: a.packets,
      packets_from_server: b.packets,
      rate_bytes_per_s: Number.isFinite(r.rate) ? Math.round(r.rate) : '',
      rate_kind: r._rateKind || (r._live ? 'live' : 'average'),
      duration_s: r.duration,
      timeout_s: r.timeout,
      configured_timeout_s: r.configured_timeout,
      backup_copy: r._backup ? 'yes' : '',
    };
  }

  exportAs(kind) {
    const rows = this.rows.filter((r) => !r._ended).map((r) => this.exportRow(r));
    const st = this.stamp();
    let blob;
    if (kind === 'json') {
      const extra = this.rows.filter((r) => !r._ended).map((r) => ({ ...this.exportRow(r), extra: r.extra || {} }));
      blob = new Blob([`${JSON.stringify({ stamp: st, sessions: extra }, null, 2)}\n`], { type: 'application/json' });
    } else {
      const lines = [];
      const noIdNote = st.rows_without_id ? `; ${this.fmt.plural(st.rows_without_id, 'listed row')} without a session identifier omitted` : '';
      const title = `# J-Wicket flow sessions from ${st.device || 'unknown device'} read ${st.read_at || '?'} as ${st.read_as || '?'}; exported ${st.exported_at}; query: ${st.query || '(none)'}; device filters: ${Object.entries(st.device_filters).map(([k, v]) => `${k}=${v}`).join(' ') || 'none'}; ${st.rows} rows${st.truncated ? ` (device list cut at ${st.limit})` : ''}${noIdNote}${st.fixture ? '; FIXTURE DATA, synthetic' : ''}`;
      // The title line is for people: device names in it are written plainly ("<U+202E>"); the
      // cells below keep the device's exact text.
      lines.push(csvCell(this.P(title)));
      const keys = rows.length ? Object.keys(rows[0]) : Object.keys(this.exportRow({}));
      lines.push(keys.join(','));
      for (const r of rows) lines.push(keys.map((k) => csvCell(r[k])).join(','));
      blob = new Blob([`${lines.join('\r\n')}\r\n`], { type: 'text/csv;charset=utf-8' });
    }
    const url = URL.createObjectURL(blob);
    const name = `jwicket-sessions-${safeName(st.device, FILE_NAME)}-${fileStamp(new Date())}.${kind}`;
    const a = this.h('a', { href: url, download: name, class: 'sr-only' });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
    const omitted = st.rows_without_id ? ` ${this.fmt.plural(st.rows_without_id, 'listed row')} without a session identifier ${st.rows_without_id === 1 ? 'was' : 'were'} omitted.` : '';
    this.ctx.ui.toast(`Exported ${this.fmt.plural(rows.length, 'session')} as ${kind.toUpperCase()} (${name}).${omitted} Made in the browser from the last read.`, 'ok');
  }

  // ---- detail panel ----------------------------------------------------------------------------

  byId(id) {
    return this.current.find((r) => r.id === id) || this.ended.get(id) || null;
  }

  tryOpenWanted() {
    if (!this.wantSel || !this.payload) return;
    const id = this.wantSel;
    const r = this.byId(id);
    const table = this.payload.sessions;
    if (!r && !(table && table.status === 'ok')) return;
    this.wantSel = null;
    if (r) {
      const i = this.rows.findIndex((x) => x.id === id);
      if (i >= 0) this.list.scrollToIndex(i, 'center');
      this.openDetail(id);
    } else {
      this.ctx.ui.toast(`Session ${this.P(id)} is not in the current list (it ended, or the filter excludes it).`, 'warn');
      this.selId = null;
      this.saveRoute(false);
    }
  }

  openDetail(id) {
    if (this.detail && this.detail.id === id) {
      this.detail.update();
      return;
    }
    const d = new SessionDetail(this, id);
    // A plain string: the shell renders it through dom.vis (hidden characters as badges) and builds
    // the aria-label with format.plain (OBJ-30).
    const title = `Session ${String(d.row ? d.row.session_id || d.row.id : id)}`;
    if (this.detail && this.panelHandle && typeof this.panelHandle.setTitle === 'function') {
      // Moving through sessions (j / k) with the panel open: swap the content, keep the focus.
      this.detail.destroy();
      this.detail = d;
      this.detailHost.replaceChildren(d.el);
      this.panelHandle.setTitle(title);
      if (this.panelHandle.el) this.panelHandle.el.scrollTop = 0;
      d.update();
      return;
    }
    if (this.detail) this.detail.destroy();
    this.detail = d;
    this.detailHost = this.h('div', { class: 'sx-dhost' }, d.el);
    this.panelHandle = this.ctx.ui.panel({
      title,
      content: this.detailHost,
      wide: true,
      onClose: () => {
        const closedId = this.detail ? this.detail.id : id;
        if (this.detail) this.detail.destroy();
        this.detail = null;
        this.panelHandle = null;
        if (!this.dead) {
          const prev = this.selId;
          this.selId = null;
          this.saveRoute(false);
          if (prev) this.list.patchKey(prev);
          // The shell has put focus back on the opener if it still exists; when the opener was the
          // row (or a value in it) and the table has moved on, the session's row takes it.
          const a = document.activeElement;
          // Chromium can still report the hidden panel title until this callback returns.
          if (!a || a === document.body || !a.isConnected || a.closest('[hidden]')) {
            if (this.pairs.active && this.pairs.restoreRow(closedId)) return;
            const node = this.list.nodeFor(closedId);
            if (node) node.focus({ preventScroll: true });
            else if (this.scroller.isConnected) this.scroller.focus({ preventScroll: true });
          }
        }
      },
    }) || null;
    d.update();
  }
}

// ---- the detail panel ------------------------------------------------------------------------------

class SessionDetail {
  constructor(view, id) {
    this.v = view;
    this.id = id;
    this.ctx = view.ctx;
    this.h = view.h;
    this.fmt = view.fmt;
    this.row = view.byId(id);
    this.lastSeen = this.row;
    this.sigs = {};
    this.build();
  }

  destroy() {
    if (this.flow) this.flow.destroy();
  }

  /** Rebuild a section only when sig changed; the focused control in it is focused again. */
  section(name, el, sig, build) {
    if (this.sigs[name] === sig) return false;
    this.sigs[name] = sig;
    swapKeepFocus(this.ctx.dom.put, el, ...[].concat(build()));
    return true;
  }

  /** A device value as a button that filters by it; `label` (device text) defaults to the value. */
  filterBtn(key, value, label, cls) {
    const { h } = this;
    const { V, P } = this.v;
    if (value === null || value === undefined || value === '') return h('span', { class: 'faint' }, DASH);
    return h(
      'span',
      { class: 'sx-dvw' },
      h('button', { class: ['sx-dv', cls], type: 'button', dataset: { fk: `${key}=${value}` }, title: P(`Filter sessions by ${key}:${value} (Alt-click: exclude)`), on: { click: (e) => this.v.addTerm(key, value, e.altKey) } }, V(label ?? String(value))),
      h('span', { class: 'sx-dvacts' }, h('button', { class: 'sx-dvx', type: 'button', dataset: { fk: `${key}!=${value}` }, title: P(`Exclude ${key}:${value}`), 'aria-label': P(`Exclude ${key} ${value}`), on: { click: () => this.v.addTerm(key, value, true) } }, '≠')),
    );
  }

  build() {
    const { h } = this;
    this.pillsEl = h('div', { class: 'sx-d-pills' });
    this.seenEl = h('p', { class: 'xsmall faint' }, '');
    this.msgEl = h('p', { class: 'sx-d-msg', hidden: true }, '');
    this.headEl = h('div', { class: 'sx-d-head' }, this.pillsEl, this.seenEl, this.msgEl);
    this.goneEl = h('div', { class: 'sx-d-gone', hidden: true });
    this.flow = new FlowDiagram({
      onFilter: (k, v, ex) => this.v.addTerm(k, v, ex),
      onPolicy: (name) => this.v.openPolicy(name),
    });
    this.rateEl = h('span', { class: 'sx-d-rate num' }, DASH);
    this.rateSub = h('span', { class: 'sx-d-ratesub' }, '');
    this.spark = new Sparkline({ height: 42, label: 'Bytes per second of this session, per poll', className: 'gold', area: false });
    // Until two polls have given a rate: a dashed baseline and how many polls so far.
    this.sparkPh = h('span', { class: 'sx-d-sparkph', 'aria-hidden': 'true' });
    this.sparkNote = h('p', { class: 'xsmall faint' }, '');
    this.upEl = h('b', { class: 'num' }, DASH);
    this.downEl = h('b', { class: 'num' }, DASH);
    this.wingsEl = h('div', { class: 'sx-d-wings' });
    // Timeout: text and bar updated in place.
    this.toLeft = h('span', { class: 'num strong' }, DASH);
    this.toOf = h('span', { class: 'muted' }, '');
    this.toAge = h('span', { class: 'muted' }, '');
    this.toBarI = h('i', null);
    this.toBar = h('span', { class: 'bar sx-d-tobar' }, this.toBarI);
    this.timeoutEl = h(
      'div',
      { class: 'sx-d-timeout' },
      h('div', { class: 'sx-d-tline' }, this.toLeft, this.toOf, h('span', { class: 'spacer' }), this.toAge),
      this.toBar,
      h('p', { class: 'xsmall faint' }, 'Idle timeout: the session expires when no packet arrives for this long. Traffic resets it.'),
    );
    this.kvEl = h('dl', { class: 'kv sx-d-kv' });
    this.extraEl = h('div', null);
    this.cliEl = h('div', { class: 'sx-d-cli' });
    this.actions = h('div', { class: 'sx-d-actions' });
    this.el = h(
      'div',
      { class: 'sx-detail' },
      this.headEl,
      this.goneEl,
      h('figure', { class: 'sx-d-flow', 'aria-label': 'Flow diagram' }, this.flow.el, h('figcaption', { class: 'xsmall faint' }, 'Click an address, zone or interface to filter by it (Alt-click excludes); the policy opens in Policies. Violet: changed by NAT.')),
      h(
        'section',
        { class: 'panel-section' },
        h('h3', null, 'Traffic'),
        h(
          'div',
          { class: 'sx-d-traffic' },
          h('div', { class: 'sx-d-ratebox' }, h('span', { class: 'sx-cap' }, 'Live rate'), this.rateEl, this.rateSub),
          h('div', { class: 'sx-d-spark' }, this.spark.el, this.sparkPh, this.sparkNote),
          h('div', { class: 'sx-d-totals' }, h('div', { class: 'sx-stat' }, this.upEl, h('span', null, '↑ from client')), h('div', { class: 'sx-stat' }, this.downEl, h('span', null, '↓ from server'))),
        ),
      ),
      h('section', { class: 'panel-section' }, h('h3', null, 'Both wings'), this.wingsEl),
      h('section', { class: 'panel-section' }, h('h3', null, 'Timeout'), this.timeoutEl),
      h('section', { class: 'panel-section' }, h('h3', null, 'Session'), this.kvEl),
      this.extraEl,
      h('section', { class: 'panel-section' }, h('h3', null, 'Next steps'), this.actions, this.cliEl),
    );
    this.actionsFor = null;
  }

  /**
   * Refresh from the view's latest data (after every poll while the panel is open). Numbers are
   * updated in place; a section is rebuilt only when what it shows changed, so the focused control
   * (a filter button, the policy link) keeps the focus and the panel's focus trap holds.
   */
  update() {
    const v = this.v;
    const r = v.byId(this.id);
    this.row = r;
    if (r) this.lastSeen = r;
    const shown = r || this.lastSeen;
    if (!shown) {
      this.goneEl.hidden = false;
      this.section('gone', this.goneEl, 'gone', () => this.ctx.dom.stateCard({ status: 'empty', title: `Session ${this.id} is not in the current list`, message: 'It ended, or the device filter excludes it.', compact: true }));
      return;
    }
    this.goneEl.hidden = true;
    const state = r ? (r._ended ? 'ended' : 'live') : 'gone';
    this.renderHead(shown, state);
    const z = shown._zones || {};
    this.flow.update(flowModel({ ...shown, _ended: state !== 'live' }, { from: z.from, to: z.to, position: v.policyPosition(shown.policy) }));
    this.renderTraffic(shown, state);
    this.renderWings(shown);
    this.renderTimeout(shown);
    this.renderKv(shown);
    this.renderExtra(shown);
    if (this.actionsFor !== shown.id) this.renderActions(shown);
  }

  renderHead(r, state) {
    const { h } = this;
    const fmt = this.fmt;
    const sig = JSON.stringify([state, this.v.paused, r.validity, r.state, r.status, r._role, r._backup, r._backupWhy, r.location]);
    this.section('pills', this.pillsEl, sig, () => {
      const pills = [];
      if (state === 'live') pills.push(h('span', { class: 'live-badge' }, h('span', { class: 'dot', 'aria-hidden': 'true' }), this.v.paused ? 'PAUSED' : 'LIVE'));
      // Ended is closed, not denied: muted grey, never the deny red.
      else if (state === 'ended') pills.push(h('span', { class: 'pill muted' }, 'ENDED'));
      else pills.push(h('span', { class: 'pill muted' }, 'NOT LISTED'));
      if (r.validity) pills.push(h('span', { class: ['pill', validOrUnknown(r.validity) ? 'permit' : 'amber'], title: 'Session validity as the device reports it (normally Valid)' }, this.v.V(r.validity)));
      // The HA state shows as its role pill below when it is Active or Backup; any other value as sent.
      if (r.state && !r._role) pills.push(h('span', { class: 'pill muted', title: 'HA state' }, this.v.V(r.state)));
      if (r.status) pills.push(h('span', { class: ['pill', /^normal$/i.test(r.status) ? 'muted' : 'amber'], title: 'Session status: Normal, or a NAT flag (Auth, Transparent, Expired)' }, this.v.V(r.status)));
      if (r._role) pills.push(h('span', { class: ['pill', r._role === 'backup' ? 'muted' : 'sky'] }, `HA ${r._role}`));
      else if (r._backup) pills.push(h('span', { class: 'pill muted', title: r._backupWhy }, 'backup copy'));
      if (r.location) pills.push(h('span', { class: 'pill teal' }, this.v.V(r.location)));
      return pills;
    });
    const k = this.v.known.get(r.id);
    this.seenEl.textContent = r._firstAt ? `first seen in this tab ${fmt.time(new Date(r._firstAt))} UTC${k ? ` · ${fmt.plural(k.polls, 'poll')}` : ''}` : '';
    const msg = state === 'ended'
      ? 'Gone from the table since the last poll: it closed or timed out. The values are the last ones read.'
      : state === 'gone'
        ? 'Not in the current list: it ended, or the device filter now excludes it. The values are the last ones read.'
        : '';
    this.msgEl.textContent = msg;
    this.msgEl.hidden = !msg;
  }

  renderTraffic(r, state) {
    const fmt = this.fmt;
    const k = this.v.known.get(r.id);
    const hist = k ? k.hist.slice() : [];
    this.rateEl.textContent = state !== 'live' || !Number.isFinite(r.rate) ? DASH : fmt.rate(r.rate);
    this.rateEl.classList.toggle('avg', state !== 'live' || !r._live);
    const sub = {
      live: 'between the last two polls',
      partial: 'a byte counter is missing (live rate after two complete reads)',
      unavailable: 'no byte counters in this read',
      reset: 'a byte counter went down (live rate after the next poll)',
    };
    this.rateSub.textContent = state !== 'live' ? (state === 'ended' ? 'ended' : 'not listed') : sub[r._rateKind] || 'average since start (live rate after the next poll)';
    const enough = hist.length >= 3; // the sparkline draws from three points
    this.spark.el.hidden = !enough;
    this.sparkPh.hidden = enough;
    if (enough) this.spark.update(hist, { min: 0 });
    const polls = k ? k.polls : 1;
    const peak = hist.length ? ` · peak ${fmt.rate(Math.max(...hist))}` : '';
    this.sparkNote.textContent = enough || state !== 'live'
      ? `${fmt.plural(polls, 'poll')} in this tab${peak}` // the same count as the header line; rates are one fewer
      : `collecting · ${fmt.plural(polls, 'poll')}${peak}`;
    tick(this.upEl, fmt.bytes((r.in || {}).bytes));
    tick(this.downEl, fmt.bytes((r.out || {}).bytes));
  }

  renderWings(r) {
    const { h } = this;
    const fmt = this.fmt;
    const n = r.nat || {};
    const w = (x) => (x ? [x.direction, x.src, x.sport, x.dst, x.dport, x.iface, x.tunnel] : null);
    const sig = JSON.stringify([w(r.in), w(r.out), n.source, n.destination]);
    const rebuilt = this.section('wings', this.wingsEl, sig, () => {
      this.wingNums = [];
      const head = h('tr', null, ['Wing', 'Source', 'Destination', 'Interface', 'Packets', 'Bytes'].map((t, i) => h('th', { class: i >= 4 ? 'num-col' : null, scope: 'col' }, t)));
      const row = (label, wing, srcKey, dstKey) => {
        if (!wing) return h('tr', null, h('td', null, label), h('td', { colspan: '5', class: 'faint' }, label === '→ request' ? 'forward wing not in the reply' : 'no reverse wing (one-winged session)'));
        const pk = h('td', { class: 'num num-col' }, '');
        const by = h('td', { class: 'num num-col' }, '');
        this.wingNums.push([pk, by, label === '→ request' ? 'in' : 'out']);
        return h(
          'tr',
          null,
          h('td', null, h('span', { class: 'sx-wing' }, label), wing.direction ? h('span', { class: 'faint xsmall' }, ' ', this.v.V(wing.direction)) : null),
          h('td', { class: 'mono' }, this.filterBtn(srcKey, wing.src, hp(wing.src, wing.sport), 'ip')),
          h('td', { class: 'mono' }, this.filterBtn(dstKey, wing.dst, hp(wing.dst, wing.dport), 'ip')),
          h('td', { class: 'mono' }, this.filterBtn('iface', wing.iface, wing.iface, 'iface'), wing.tunnel && wing.tunnel !== '0' ? h('span', { class: 'faint xsmall' }, ' tunnel ', this.v.V(wing.tunnel)) : null),
          pk,
          by,
        );
      };
      return [
        h(
          'table',
          { class: 'table sx-d-table' },
          h('thead', null, head),
          h('tbody', null, row('→ request', r.in, 'src', 'dst'), row('← reply', r.out, n.destination ? 'natdst' : 'dst', n.source ? 'natsrc' : 'src')),
        ),
        h('p', { class: 'xsmall faint' }, 'The reply wing carries the translated addresses: under source NAT its destination is the translated source; under destination NAT its source is the real server.'),
      ];
    });
    for (const [pk, by, side] of this.wingNums || []) {
      const wing = r[side] || {};
      const p = fmt.num(wing.packets);
      const b = fmt.bytes(wing.bytes);
      if (rebuilt || pk.textContent !== p) pk.textContent = p;
      if (rebuilt || by.textContent !== b) by.textContent = b;
    }
  }

  renderTimeout(r) {
    const fmt = this.fmt;
    const cfg = Number(r.configured_timeout);
    const left = Number(r.timeout);
    const frac = cfg > 0 && Number.isFinite(left) ? Math.max(0, Math.min(1, left / cfg)) : null;
    this.toLeft.textContent = Number.isFinite(left) ? secs(left, fmt) : DASH;
    this.toOf.textContent = Number.isFinite(cfg) && cfg > 0 ? ` left of ${secs(cfg, fmt)}` : ' left';
    this.toAge.textContent = `age ${fmt.duration(r.duration)}`;
    this.toBar.hidden = frac === null;
    if (frac !== null) this.toBarI.style.setProperty('--w', `${Math.round(frac * 100)}%`);
    // Muted while there is time; amber when under a fifth of the configured timeout is left.
    this.toBar.classList.toggle('low', frac !== null && frac < 0.2);
  }

  renderKv(r) {
    const { h } = this;
    const { V, P } = this.v;
    const fmt = this.fmt;
    const z = r._zones;
    const pos = this.v.policyPosition(r.policy);
    const sig = JSON.stringify([r.session_id || r.id, r.policy, r.policy_index, z && [z.from, z.to, z.fromText, z.toText], (r.in || {}).proto, r.application, r.state, r.validity, r.status, r.location, pos]);
    const rebuilt = this.section('kv', this.kvEl, sig, () => {
      const pol = r.policy
        ? h(
          'span',
          { class: 'sx-dvw' },
          h('button', { class: 'policy-link', type: 'button', dataset: { fk: 'policy-open' }, title: P(`Open ${r.policy} in Policies`), on: { click: () => this.v.openPolicy(r.policy) } }, V(r.policy)),
          h(
            'span',
            { class: 'sx-dvacts' },
            h('button', { class: 'sx-dvx eq', type: 'button', dataset: { fk: 'policy=' }, title: P(`Filter sessions by policy:${r.policy}`), 'aria-label': P(`Filter by policy ${r.policy}`), on: { click: () => this.v.addTerm('policy', r.policy, false) } }, '='),
            h('button', { class: 'sx-dvx', type: 'button', dataset: { fk: 'policy!=' }, title: P(`Exclude policy:${r.policy}`), 'aria-label': P(`Exclude policy ${r.policy}`), on: { click: () => this.v.addTerm('policy', r.policy, true) } }, '≠'),
          ),
        )
        : h('span', { class: 'faint' }, DASH);
      const zones = z
        ? h('span', null, z.from ? this.filterBtn('from', z.from, z.from, 'zone') : h('span', { class: 'faint' }, V(z.fromText)), h('span', { class: 'sx-arr' }, ` ${ARROW} `), z.to ? this.filterBtn('to', z.to, z.to, 'zone') : h('span', { class: 'faint' }, V(z.toText)))
        : h('span', { class: 'faint' }, r.policy ? 'not known (the policy is not in this scope’s inventory, or the inventory cannot be read)' : DASH);
      // The policy index is Junos' internal ID; the rule position (evaluation order) is separate.
      const idx = r.policy_index
        ? h('span', null, h('span', { class: 'mono', title: 'Junos policy index: an internal ID, not the position of the rule' }, 'id ', V(r.policy_index)),
          pos ? h('span', { class: 'faint' }, ` · rule ${pos.n} of ${pos.of} in `, V(pos.where)) : null)
        : h('span', { class: 'faint' }, DASH);
      this.startEl = h('span', { class: 'mono' }, DASH);
      const pairs = [
        ['Session ID', h('span', { class: 'mono' }, V(r.session_id || r.id))],
        ['Policy', pol],
        ['Policy index', idx],
        ['Zones', zones],
        ['Protocol', this.filterBtn('proto', (r.in || {}).proto, (r.in || {}).proto, 'mono')],
        ['Application', this.filterBtn('app', r.application, r.application, 'mono')],
        ['State', h('span', { title: 'HA state of this session copy' }, r.state ? V(r.state) : DASH)],
        ['Validity', h('span', null, r.validity ? V(r.validity) : DASH)],
        ['Status', h('span', null, r.status ? V(r.status) : DASH)],
        ['Location', r.location ? this.filterBtn('node', r.location, r.location, 'mono') : h('span', { class: 'faint' }, 'not reported (single node)')],
        ['Started', this.startEl],
      ];
      return pairs.flatMap(([k, v]) => [h('dt', null, k), h('dd', null, v)]);
    });
    // Start: the read time minus the session's age, in UTC; the device's own number in the tooltip.
    const readAt = this.v.payload && this.v.payload.meta ? Date.parse(this.v.payload.meta.read_at) : NaN;
    const start = Number.isFinite(readAt) && Number.isFinite(Number(r.duration)) ? new Date(readAt - Number(r.duration) * 1000) : null;
    const text = start ? fmt.stamp(start) : DASH;
    if (rebuilt || this.startEl.textContent !== text) this.startEl.textContent = text;
    this.startEl.title = this.v.P(`The read time minus the session's age.${r.start_time ? ` The device reports start time ${r.start_time} (seconds since boot on some releases, epoch seconds on others).` : ''}`);
  }

  renderExtra(r) {
    const { h } = this;
    const extra = Object.entries(r.extra || {});
    this.section('extra', this.extraEl, JSON.stringify(extra), () => (extra.length
      ? h(
        'section',
        { class: 'panel-section' },
        h('h3', null, 'More from the device'),
        h('dl', { class: 'kv sx-d-kv' }, extra.flatMap(([k, val]) => [h('dt', { class: 'mono' }, this.v.V(k)), h('dd', { class: 'mono' }, this.ctx.dom.vis(val === null || val === undefined ? '' : typeof val === 'object' ? JSON.stringify(val) : String(val)))])),
        h('p', { class: 'xsmall faint' }, 'Fields J-Wicket does not model yet, shown as the device sent them.'),
      )
      : []));
  }

  /**
   * Next steps: open the policy, the session's logs, and CLI commands to copy. A command is offered
   * only when every part of it is plain: a session id of digits, node 0 or 1 (or none), host
   * addresses, ports 1..65535, zone names of the usual characters, and no hidden, control or line
   * break character anywhere. Device text never reaches the pasted command otherwise.
   */
  renderActions(r) {
    const { h } = this;
    const { icon } = this.ctx.dom;
    const fmt = this.fmt;
    const q = this.ctx.query;
    this.actionsFor = r.id;
    const sid = String(r.session_id ?? r.id ?? '');
    const unsafe = (v) => v !== null && v !== undefined && v !== '' && (fmt.hasControls(String(v), { all: true }) || fmt.cliUnsafe(String(v)));
    const node = nodeOf(r.location);
    const sidOk = /^\d{1,20}$/.test(sid);
    const nodeOk = !unsafe(r.location) && (node === null || node === '0' || node === '1');
    const cli = sidOk && nodeOk ? `show security flow session session-identifier ${sid}${node !== null ? ` node ${node}` : ''}` : null;
    const a = r.in || {};
    const b = r.out || {};
    const z = r._zones;
    const proto = a.proto && /^(tcp|udp|icmp|icmp6|\d+)$/i.test(a.proto) ? String(a.proto).toLowerCase() : null;
    // Policy lookup happens after destination NAT: the policy sees the original source and the
    // translated destination.
    const dstIp = r.nat && r.nat.destination ? b.src : a.dst;
    const dstPort = r.nat && r.nat.destination ? b.sport : a.dport;
    const given = (v) => v !== null && v !== undefined && v !== '';
    const host = (ip) => {
      if (!ADDR_CHARS.test(String(ip))) return false;
      const n = q && q.parseNet ? q.parseNet(String(ip)) : null;
      return Boolean(n) && n.lo === n.hi;
    };
    const portOk = (p) => !given(p) || (/^\d{1,5}$/.test(String(p)) && Number(p) >= 1 && Number(p) <= 65535);
    let match = null;
    let matchPlain = true;
    // A row whose own session id or node is not plain gets no command at all.
    if (cli && z && z.from && z.to && a.src && dstIp) {
      const parts = [z.from, z.to, a.src, dstIp, a.sport, dstPort, proto];
      matchPlain = !parts.some(unsafe) && ZONE_NAME.test(z.from) && ZONE_NAME.test(z.to) && host(a.src) && host(dstIp);
      if (matchPlain && portOk(a.sport) && portOk(dstPort)) {
        match = `show security match-policies from-zone ${z.from} to-zone ${z.to} source-ip ${a.src} destination-ip ${dstIp}${given(a.sport) ? ` source-port ${a.sport}` : ''}${given(dstPort) ? ` destination-port ${dstPort}` : ''}${proto ? ` protocol ${proto}` : ''}`;
      }
    }
    const notPlain = !cli || !matchPlain;
    // The Logs query: the session id quoted as the query needs it (a wildcard if it holds hidden characters).
    const sidTerm = this.v.termValue(sid);
    const copyBtn = (text, label, fk) => h('button', { class: 'btn ghost sm icon', type: 'button', title: label, 'aria-label': label, dataset: { fk }, on: { click: () => this.ctx.ui.copy(text, 'CLI command copied.') } }, icon('copy'));
    swapKeepFocus(this.ctx.dom.put, this.actions,
      r.policy ? h('button', { class: 'btn sm', type: 'button', dataset: { fk: 'act-policy' }, on: { click: () => this.v.openPolicy(r.policy) } }, icon('policies'), 'Open policy') : null,
      sidTerm ? h('button', { class: 'btn sm', type: 'button', dataset: { fk: 'act-logs' }, title: this.v.P(`Logs with session id ${sid} (RT_FLOW create, close, deny)`), on: { click: () => this.ctx.navigate('logs', { q: `session:${sidTerm}` }) } }, icon('logs'), 'Show logs for this session') : null,
      cli ? h('button', { class: 'btn sm primary', type: 'button', dataset: { fk: 'act-cli' }, on: { click: () => this.ctx.ui.copy(cli, 'CLI command copied.') } }, icon('terminal'), 'Copy as CLI') : null,
    );
    swapKeepFocus(this.ctx.dom.put, this.cliEl,
      cli ? h('p', { class: 'xsmall faint' }, 'This session on the device:') : null,
      cli ? h('code', { class: 'cli' }, cli, copyBtn(cli, 'Copy this command', 'cli-1')) : null,
      match ? h('p', { class: 'xsmall faint' }, 'Which policy matches this flow (Junos evaluates; J-Wicket does not guess):') : null,
      match ? h('code', { class: 'cli' }, match, copyBtn(match, 'Copy this command', 'cli-2')) : null,
      notPlain ? h('p', { class: 'xsmall sx-cli-no' }, 'Not offered: the device values are not plain (they contain characters J-Wicket will not put in a pasted command).') : null,
    );
  }
}
