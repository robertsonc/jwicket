// Tests for the Sessions view's read-progress line (src/jwicket/static/js/views/sessions.js): what it
// says during a read, which reads a screen reader is told about, and that the stylesheet keeps the
// line's height so a refresh does not move the table. Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { readProgressAnnouncement, sessionReadProgress, sessionWaitS } from '../../src/jwicket/static/js/views/sessions.js';

const FIRST = 'Waiting for Sessions…';
const PREVIOUS = 'Waiting for Sessions… using the last read from the previous device filters.';
const ROUTINE = 'Waiting for Sessions… showing the last successful read.';

test('session read progress shows initial status immediately and uses elapsed, not predicted, time', () => {
  assert.deepEqual(sessionReadProgress(0, false, true), { text: FIRST, elapsed: '', announce: false });
  assert.deepEqual(sessionReadProgress(26_348, false, false), { text: FIRST, elapsed: '26s elapsed', announce: true });
  assert.deepEqual(sessionReadProgress(-5, false, true), { text: FIRST, elapsed: '', announce: false });
});

test('session refresh suppresses quick flashes and identifies results for previous device filters', () => {
  assert.equal(sessionReadProgress(999, true, false), null);
  assert.deepEqual(sessionReadProgress(1_000, true, false), { text: ROUTINE, elapsed: '1s elapsed', announce: false });
  assert.deepEqual(sessionReadProgress(0, true, true), { text: PREVIOUS, elapsed: '', announce: false });
  assert.deepEqual(sessionReadProgress(2_490, true, true), { text: PREVIOUS, elapsed: '2s elapsed', announce: true });
});

test('a refresh after an answer that was not a list does not say it is the first read', () => {
  // Refused over the listing cap, or count unknown with no count: a payload is held, but not a list.
  assert.equal(sessionReadProgress(999, false, false, true), null);
  assert.deepEqual(sessionReadProgress(30_200, false, false, true), { text: 'Waiting for Sessions… refreshing.', elapsed: '30s elapsed', announce: false });
  assert.deepEqual(sessionReadProgress(0, false, true, true), { text: PREVIOUS, elapsed: '', announce: false });
  assert.deepEqual(sessionReadProgress(1_000, false, true, true), { text: PREVIOUS, elapsed: '1s elapsed', announce: true });
});

/** Renders one read, second by second, the way renderReadProgress() does; returns what each tick put where. */
function renderRead(state, key, ticksMs, hasResults, previousFilters, hasPayload) {
  const read = { key, announced: false };
  const out = [];
  for (const ms of ticksMs) {
    const p = sessionReadProgress(ms, hasResults, previousFilters, hasPayload);
    const say = readProgressAnnouncement(p, read.key, read.announced, state.said);
    read.announced = say.announced;
    state.said = say.said;
    out.push([say.status, say.quiet]);
  }
  const end = readProgressAnnouncement(null, null, false, state.said);
  state.said = end.said;
  out.push([end.status, end.quiet]);
  return out;
}

test('the first read is announced once, after a second, and its retries are not', () => {
  const state = { said: null };
  // At 0 s the text is shown but not live; from 1 s it is in the status region, and stays there
  // (unchanged, so not spoken again) until the read ends.
  assert.deepEqual(renderRead(state, '{}', [0, 1_000, 2_000, 26_000], false, true, false), [
    ['', FIRST], [FIRST, ''], [FIRST, ''], [FIRST, ''], ['', ''],
  ]);
  // The read failed; J-Wicket retries every 15 s: the same status is shown, never live again.
  assert.deepEqual(renderRead(state, '{}', [0, 1_000, 5_000], false, true, false), [
    ['', FIRST], ['', FIRST], ['', FIRST], ['', ''],
  ]);
});

test('routine refreshes are never live, however long they take', () => {
  const state = { said: { key: '{}', text: FIRST } };
  for (let poll = 0; poll < 3; poll += 1) {
    assert.deepEqual(renderRead(state, '{}', [0, 1_000, 26_000], true, false, true), [
      ['', ''], ['', ROUTINE], ['', ROUTINE], ['', ''],
    ]);
  }
  assert.deepEqual(renderRead(state, '{}', [31_000], false, false, true), [['', 'Waiting for Sessions… refreshing.'], ['', '']]);
  assert.deepEqual(state.said, { key: '{}', text: FIRST });
});

test('a read for new device filters is announced once per run of reads of those filters', () => {
  const state = { said: { key: '{}', text: FIRST } };
  const k1 = '{"dport":"443"}';
  const k2 = '{"dport":"22"}';
  assert.deepEqual(renderRead(state, k1, [0, 1_500], true, true, true), [['', PREVIOUS], [PREVIOUS, ''], ['', '']]);
  // A retry for the same filters (the read failed): not live.
  assert.deepEqual(renderRead(state, k1, [1_500], true, true, true), [['', PREVIOUS], ['', '']]);
  // Other filters: live again; then back to the first filters: live again.
  assert.deepEqual(renderRead(state, k2, [1_000], true, true, true), [[PREVIOUS, ''], ['', '']]);
  assert.deepEqual(renderRead(state, k1, [1_000], true, true, true), [[PREVIOUS, ''], ['', '']]);
  // A quick read for new filters says nothing and does not use up the announcement: when it failed,
  // its slow retry is announced.
  const k3 = '{"proto":"udp"}';
  assert.deepEqual(renderRead(state, k3, [0], true, true, true), [['', PREVIOUS], ['', '']]);
  assert.deepEqual(renderRead(state, k3, [0, 1_000], true, true, true), [['', PREVIOUS], [PREVIOUS, ''], ['', '']]);
});

test('going back to filters announced before, after reads of other filters, is announced again', () => {
  const state = { said: { key: '{}', text: FIRST } };
  const k1 = '{"dport":"443"}';
  // A read for new filters, announced; it is superseded or fails, so the list is still for {}.
  assert.deepEqual(renderRead(state, k1, [0, 1_000, 2_000], true, true, true), [
    ['', PREVIOUS], [PREVIOUS, ''], [PREVIOUS, ''], ['', ''],
  ]);
  // The operator goes back to the list's own filters: a quick routine read ends the run of k1 reads.
  assert.deepEqual(renderRead(state, '{}', [0], true, false, true), [['', ''], ['', '']]);
  assert.equal(state.said, null);
  // The same new filters again: a new read the operator started, announced again.
  assert.deepEqual(renderRead(state, k1, [0, 1_000, 5_000], true, true, true), [
    ['', PREVIOUS], [PREVIOUS, ''], [PREVIOUS, ''], ['', ''],
  ]);
  // With no read in flight, the memory stays.
  assert.deepEqual(readProgressAnnouncement(null, null, false, state.said).said, { key: k1, text: PREVIOUS });
});

test('a read superseded by a refresh of the same filters keeps the announcement it already made', () => {
  const state = { said: null };
  const first = { key: '{}', announced: false };
  let say = readProgressAnnouncement(sessionReadProgress(3_000, false, true, false), first.key, first.announced, state.said);
  assert.equal(say.status, FIRST);
  state.said = say.said;
  // The operator presses Refresh: a new read of the same filters, not announced again.
  say = readProgressAnnouncement(sessionReadProgress(1_000, false, true, false), '{}', false, state.said);
  assert.deepEqual(say, { status: '', quiet: FIRST, announced: false, said: { key: '{}', text: FIRST } });
});

test('the read-progress line keeps its height and never wraps (no layout shift on refresh)', () => {
  const css = readFileSync(new URL('../../src/jwicket/static/css/sessions.css', import.meta.url), 'utf8');
  const rule = (sel) => {
    const m = css.match(new RegExp(`(?:^|\\n)${sel.replace(/[.[\]]/g, '\\$&')} \\{([^}]*)\\}`));
    assert.ok(m, `${sel} has a rule`);
    return Object.fromEntries(m[1].split(';').map((d) => d.split(':').map((s) => s.trim())).filter((d) => d[0]));
  };
  const line = rule('.sx-read-progress');
  assert.equal(line['min-height'], line['line-height'], 'an empty line is as tall as one with text');
  assert.equal(line['white-space'], 'nowrap');
  assert.equal(line['flex-wrap'], undefined);
  assert.equal(rule('.sx-rp-label')['text-overflow'], 'ellipsis');
  // The line is emptied, never hidden: a hidden line would give its height back on every read.
  assert.ok(!/\.sx-read-progress\[hidden\]/.test(css));
  const js = readFileSync(new URL('../../src/jwicket/static/js/views/sessions.js', import.meta.url), 'utf8');
  assert.ok(!/readProgress\.hidden\b/.test(js));
});

test('where nothing else can be read, the line shows only while a read has progress', () => {
  const css = readFileSync(new URL('../../src/jwicket/static/css/sessions.css', import.meta.url), 'utf8');
  // Outside the root system no read runs: the line is never shown.
  assert.match(css, /\n\.sx-offscope \.sx-read-progress,\n[^{]*\{\s*display: none;\s*\}/);
  // Denied or unsupported with no device filters: no blank line is kept, but a read the operator
  // starts with Refresh shows its progress (the live pill says "Refresh (r) reads once more").
  assert.match(css, /\n\.sx-solo-hard \.sx-read-progress:not\(\.sx-rp-busy\) \{\s*display: none;\s*\}/);
  assert.doesNotMatch(css, /\.sx-solo-hard \.sx-read-progress(?!:not\(\.sx-rp-busy\))/);
  const js = readFileSync(new URL('../../src/jwicket/static/js/views/sessions.js', import.meta.url), 'utf8');
  assert.match(js, /this\.readProgress\.classList\.toggle\('sx-rp-busy', Boolean\(progress\)\);/);
  // That manual read, after a denied answer: no line while it is quick, then "Waiting for Sessions… refreshing.".
  assert.equal(sessionReadProgress(400, false, false, true), null);
  assert.deepEqual(sessionReadProgress(1_000, false, false, true), { text: 'Waiting for Sessions… refreshing.', elapsed: '1s elapsed', announce: false });
});

test('the last read stamp stays in the heading on small screens and on stopped reads', () => {
  const css = readFileSync(new URL('../../src/jwicket/static/css/sessions.css', import.meta.url), 'utf8');
  const js = readFileSync(new URL('../../src/jwicket/static/js/views/sessions.js', import.meta.url), 'utf8');
  assert.match(js, /class: 'sx-heading'[^;]*class: 'sx-read'[^;]*this\.readTime/);
  assert.doesNotMatch(css, /\.sx-read\s*\{[^}]*display:\s*none/);
  // A previous root read must remain hidden when viewing a logical or tenant system.
  assert.match(css, /\.sx-offscope \.sx-read,[^{]*\{\s*display: none;/);
});

test('the wait after a session read is the server\'s paced suggestion, which a choice only lengthens', () => {
  const meta = (suggested, read) => ({ min_interval_s: 1.5, suggested_interval_s: suggested, read_s: read });
  // Auto: what the server suggests (three times the read, at least 15 s; live.sessions_interval_s).
  assert.equal(sessionWaitS(meta(15, 2.24), null), 15);
  assert.equal(sessionWaitS(meta(26, 8.34), null), 26);
  assert.equal(sessionWaitS(meta(69, 23), null), 69);
  // A fixed choice is a floor, never a way under the suggestion.
  assert.equal(sessionWaitS(meta(26, 8.34), 30), 30);
  assert.equal(sessionWaitS(meta(69, 23), 30), 69);
  assert.equal(sessionWaitS(meta(69, 23), 60), 69);
  assert.equal(sessionWaitS(meta(15, 1), 60), 60);
  // Before any reply, and with a reply that has no suggestion: the 15 s floor.
  assert.equal(sessionWaitS({}, null), 15);
  assert.equal(sessionWaitS(null, null), 15);
  assert.equal(sessionWaitS({}, 30), 30);
  // The server's floor still applies.
  assert.equal(sessionWaitS({ min_interval_s: 40, suggested_interval_s: 15 }, 30), 40);
});

test('the Sessions view offers Auto, 30 s and 60 s and keeps no shorter choice', () => {
  const src = readFileSync(new URL('../../src/jwicket/static/js/views/sessions.js', import.meta.url), 'utf8');
  assert.match(src, /^const INTERVALS = \[30, 60\];$/m);
  assert.match(src, /^const DEFAULT_WAIT_S = 15;$/m);
});
