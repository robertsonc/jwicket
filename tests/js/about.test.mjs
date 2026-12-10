// Tests for src/jwicket/static/js/about.js: the About J-Wicket panel's rows and the pre-release label.
// The sessions are the shapes GET /api/session returns (api.get_session). Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import * as about from '../../src/jwicket/static/js/about.js';

const SIGNED_IN = {
  authenticated: true,
  user: 'alice',
  csrf: 'not-shown',
  idle_timeout_s: 900,
  absolute_timeout_s: 28800,
  signed_in_at: '2026-12-09T08:00:00Z',
  ends_by: '2026-12-09T16:00:00Z',
  max_sessions_per_user: 2,
  credential: 'password',
  backend: 'netconf',
  fixture: false,
  version: '0.1.0.dev6',
  build: '0123456789abcdef',
};
const LINE = 'Ends after 15 min without activity, and at the latest at 16:00 UTC (8 h after you signed in at 08:00 UTC).';

const byLabel = (rows) => Object.fromEntries(rows.map((r) => [r.label, r]));

test('the label is fixed, and index.html shows the same words on the sign-in card', () => {
  assert.equal(about.PRERELEASE_LABEL, 'Lab pre-release: unsupported, not security-reviewed (gate G1 not passed)');
  const html = readFileSync(new URL('../../src/jwicket/static/index.html', import.meta.url), 'utf8');
  assert.ok(html.includes(`<p id="signin-prerelease" class="prerelease">${about.PRERELEASE_LABEL}</p>`));
});

test('the rows, in order: label, version, build, backend, limits, read-only, documentation', () => {
  const rows = about.aboutFacts(SIGNED_IN, { sessionLine: LINE });
  assert.deepEqual(rows.map((r) => r.label), ['Status', 'Version', 'Build', 'Sign-in backend', 'Session limits', 'Configuration', 'Documentation']);
  const r = byLabel(rows);
  assert.equal(r.Status.value, about.PRERELEASE_LABEL);
  assert.equal(r.Status.warn, true);
  assert.equal(r.Version.value, 'J-Wicket 0.1.0.dev6');
  assert.equal(r.Build.value, '0123456789abcdef');
  assert.equal(r.Build.mono, true);
  assert.match(r.Build.notes[0], /payload SHA-256; jwicket\.py --bundle-self-test prints all of it/);
  assert.equal(r['Sign-in backend'].value, 'netconf');
  assert.deepEqual(r['Sign-in backend'].notes, ['Junos checks your user name and password and applies your login class to every read.']);
  assert.equal(r['Session limits'].value, LINE);
  assert.deepEqual(r['Session limits'].notes, ['At most 2 J-Wicket sessions per Junos user; one more sign-in by the same user closes the oldest.']);
  assert.equal(r.Configuration.value, 'Read-only: no code path changes the configuration');
  assert.match(r.Documentation.value, /this device serves none of it/);
  assert.deepEqual(r.Documentation.notes.map((n) => n.split(':')[0]), ['CHANGELOG.md and docs/releases/', 'SECURITY.md', 'docs/install.md']);
  for (const row of rows) {
    for (const text of [row.value, ...row.notes]) {
      assert.equal(typeof text, 'string');
      assert.doesNotMatch(text, /https?:\/\//, 'documentation is named as text; the console links nothing outside the device');
      assert.doesNotMatch(text, /not-shown/, 'the CSRF token is never shown');
    }
  }
});

test('nothing invented: a missing or malformed value says "Not reported"', () => {
  const r = byLabel(about.aboutFacts({}, {}));
  assert.equal(r.Version.value, 'Not reported');
  assert.equal(r.Build.value, 'Not reported');
  assert.deepEqual(r.Build.notes, [], 'a missing build says nothing about why it is missing');
  assert.equal(r['Sign-in backend'].value, 'Not reported');
  assert.equal(r['Session limits'].value, 'Not reported');
  assert.deepEqual(r['Session limits'].notes, []);
  for (const build of [null, undefined, '', '0123456789ABCDEF', '0123456789abcde', '0123456789abcdef0', 7, '<b>0123456789ab</b>']) {
    assert.equal(about.buildDigest({ build }), null, String(build));
    const row = byLabel(about.aboutFacts({ build })).Build;
    assert.equal(row.value, 'Not reported', String(build));
    // Only the server's explicit null means "not running from a bundle"; anything else claims no cause.
    if (build === null) assert.deepEqual(row.notes, ['J-Wicket is not running from a bundle (jwicket.py), for example on the development server.']);
    else assert.deepEqual(row.notes, [], String(build));
  }
  const odd = byLabel(about.aboutFacts({ backend: 'constructor' }));
  assert.deepEqual(odd['Sign-in backend'].notes, [], 'only the known backends get a note');
});

test('lab-token and fixture backends say what they are; the per-user limit is not claimed for lab-token', () => {
  const lab = byLabel(about.aboutFacts({ ...SIGNED_IN, backend: 'lab-token', credential: 'token' }, { sessionLine: LINE }));
  assert.match(lab['Sign-in backend'].notes[0], /every read runs as the daemon's Junos account, not as you/);
  assert.deepEqual(lab['Session limits'].notes, ['The per-user session limit does not apply to lab-token sessions.']);
  const fx = byLabel(about.aboutFacts({ ...SIGNED_IN, backend: 'fixture', max_sessions_per_user: 1 }, { sessionLine: LINE }));
  assert.match(fx['Sign-in backend'].notes[0], /development server, not a Junos session/);
  assert.deepEqual(fx['Session limits'].notes, ['At most 1 J-Wicket session per Junos user; one more sign-in by the same user closes the oldest.']);
});

test('a sign-in reply over a stale or empty page-load read: version and build both from the reply', () => {
  // main.js builds the session as { ...S.server, ...signInReply }. S.server is what GET /api/session
  // said at page load: another process's after an upgrade, or {} when it got no answer. The sign-in
  // reply carries version and build (api.py release_facts), so both come from the process that
  // accepted the sign-in.
  const pageLoad = { ...SIGNED_IN, version: '0.1.0.dev6', build: '0123456789abcdef' };
  const reply = { ...SIGNED_IN, version: '0.1.0.dev7', build: 'fedcba9876543210' };
  assert.equal(about.buildLine({ ...pageLoad, ...reply }), 'J-Wicket 0.1.0.dev7, build fedcba9876543210');
  assert.equal(about.buildLine({ ...{}, ...reply }), 'J-Wicket 0.1.0.dev7, build fedcba9876543210');
  const fromSrc = byLabel(about.aboutFacts({ ...pageLoad, ...reply, build: null })).Build;
  assert.equal(fromSrc.value, 'Not reported');
  assert.match(fromSrc.notes[0], /not running from a bundle/);
});

test('buildLine: what a tester copies into a report', () => {
  assert.equal(about.buildLine(SIGNED_IN), 'J-Wicket 0.1.0.dev6, build 0123456789abcdef');
  assert.equal(about.buildLine({ version: '0.1.0.dev6', build: null }), 'J-Wicket 0.1.0.dev6, build not reported');
  assert.equal(about.buildLine(null), 'J-Wicket version not reported, build not reported');
});
