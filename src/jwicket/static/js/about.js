// about.js: what the About J-Wicket panel says, and the pre-release label.
//
// The panel answers "which build is this, and what is it": the pre-release status, the version, the
// build digest, the sign-in backend, the session limits, that J-Wicket only reads, and where the
// documentation is. Every value comes from GET /api/session (and the sign-in reply), which the shell
// already holds: no request, no route and no device read of its own. The documentation is named as
// plain text, because the console loads and links nothing from outside the device.
// Pure: no DOM, so tests/js/about.test.mjs runs it under node.

/** The fixed label of every build until gate G1 passes. index.html shows it on the sign-in card. */
export const PRERELEASE_LABEL = 'Lab pre-release: unsupported, not security-reviewed (gate G1 not passed)';

/** The same words as the sign-in screen's first fact. */
export const READ_ONLY = 'Read-only: no code path changes the configuration';

// The `build` of GET /api/session and of the sign-in reply (api.py release_facts): the first 16 hex
// characters of the bundle's payload SHA-256, or null when the daemon does not run from a bundle.
const BUILD = /^[0-9a-f]{16}$/;

const BACKENDS = {
  netconf: 'Junos checks your user name and password and applies your login class to every read.',
  'lab-token': "Lab sign-in with a shared token: every read runs as the daemon's Junos account, not as you.",
  fixture: 'Fixture replay on the development server, not a Junos session.',
};

const DOCS = [
  "CHANGELOG.md and docs/releases/: each pre-release's changes and known limitations (its release notes copy them), and its checksum record.",
  'SECURITY.md: the security policy, the known gaps, and how to report a vulnerability privately.',
  'docs/install.md: installing, checking (jwicket-install status) and removing J-Wicket.',
];

/** The build digest when the server reported a well-formed one, else null. */
export function buildDigest(session) {
  const b = session && session.build;
  return typeof b === 'string' && BUILD.test(b) ? b : null;
}

/** "J-Wicket <version>, build <digest>": what a tester copies into a report. */
export function buildLine(session) {
  const s = session || {};
  const version = typeof s.version === 'string' && s.version ? s.version : 'version not reported';
  const build = buildDigest(s);
  return `J-Wicket ${version}, build ${build || 'not reported'}`;
}

/**
 * The panel's rows, in order: [{ label, value, notes: [string], mono?, warn? }]. Every string is
 * plain text, for text nodes only. `session` is the shell's session; `sessionLine` is the shell's own
 * wording of the idle and absolute limits (main.js sessionFact), or null when it has none.
 */
export function aboutFacts(session, { sessionLine = null } = {}) {
  const s = session || {};
  const rows = [];
  rows.push({
    label: 'Status',
    value: PRERELEASE_LABEL,
    notes: ['For lab evaluation only: not qualified for, and not installable on, a production SRX.'],
    warn: true,
  });
  const version = typeof s.version === 'string' && s.version ? s.version : '';
  rows.push({ label: 'Version', value: version ? `J-Wicket ${version}` : 'Not reported', notes: [], mono: Boolean(version) });
  const build = buildDigest(s);
  // Only an explicit null from the server says J-Wicket is not running from a bundle. A missing or
  // malformed value says nothing about why, so the row claims no cause.
  rows.push(
    build
      ? {
          label: 'Build',
          value: build,
          notes: ["The first 16 hex characters of the bundle's payload SHA-256; jwicket.py --bundle-self-test prints all of it. Give the version and the build when you report a problem."],
          mono: true,
        }
      : {
          label: 'Build',
          value: 'Not reported',
          notes: s.build === null ? ['J-Wicket is not running from a bundle (jwicket.py), for example on the development server.'] : [],
        },
  );
  const backend = typeof s.backend === 'string' ? s.backend : '';
  const known = Object.prototype.hasOwnProperty.call(BACKENDS, backend);
  rows.push({ label: 'Sign-in backend', value: backend || 'Not reported', notes: known ? [BACKENDS[backend]] : [], mono: Boolean(backend) });
  const perUser = Number(s.max_sessions_per_user);
  const limitNotes = [];
  if (backend === 'lab-token') limitNotes.push('The per-user session limit does not apply to lab-token sessions.');
  else if (Number.isFinite(perUser) && perUser > 0) limitNotes.push(`At most ${perUser} J-Wicket ${perUser === 1 ? 'session' : 'sessions'} per Junos user; one more sign-in by the same user closes the oldest.`);
  rows.push({ label: 'Session limits', value: sessionLine || 'Not reported', notes: limitNotes });
  rows.push({ label: 'Configuration', value: READ_ONLY, notes: [] });
  rows.push({ label: 'Documentation', value: 'In the J-Wicket repository; this device serves none of it.', notes: DOCS.slice() });
  return rows;
}
