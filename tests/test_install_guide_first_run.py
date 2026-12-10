"""The install guide's first-run parts hold to the code they describe (docs/install.md, Spec 006 M18).

Stdlib only, Python 3.7 syntax, no network, no device. What each check covers:

* "The browser and sign-in" in Troubleshooting has one heading per on-screen message, and each message
  is still the text J-Wicket shows (its source file is read, or the code that makes it is called);
* the numbers that section quotes (sessions, idle and absolute limits, the sign-in throttle, the
  connection cap, the loopback NETCONF port) are the defaults of the settings the installers write;
* "What each path looks like" ends M1 and M4 with a removal step and a link to the clean-up section,
  M1's starting from the uninstall command the summary prints, with the ports and flags it carries;
* the M4 notes for Windows without WSL are in the path table and at unit 0, labelled inferred;
* the M18 offline kit takes wheels only, and the guide and Spec 006 give the same two pip commands;
* status lines that the lab runs overtook stay corrected (the manual procedure as the only one run,
  M1 as run only against fakes, M3 as run once, C8 as unverified, a checksum commit that restarts
  J-Wicket, a previous build restarted even when the new one never started, the dev4 pointer, the
  host-key read).
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Dict, List

import install_support as s

from jwicket import settings as jwicket_settings
from jwicket.auth.backends import ROOT_REFUSED, validate_username
from jwicket.junos.errors import LoginRejected, LoginUnavailable
from jwicket.web.http import Response
from jwicket.web.server import HOST_REFUSED
from jwicket_install import cli as install_cli
from jwicket_install import workstation as install_workstation

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "docs" / "install.md"
SPEC = ROOT / "docs" / "specs" / "006-installation.md"
SRC = ROOT / "src" / "jwicket"
FENCE = re.compile(r"^\s*(```+|~~~+)")
# A run of pip download with at least one argument, up to the end of its code span or line.
PIP_DOWNLOAD = re.compile(r"\bpip3? download\s+[^`\s][^`]*")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")

# The evidence record of the host-key read, added by a parallel change. Until it is in this tree the
# guide links it on github.com, which test_docs does not check; once it is here, only the relative link
# (which test_docs checks) may remain.
HOST_KEY_RECORD = "docs/evidence/2026-12-09-srx4100-reads/README.md"
HOST_KEY_RELATIVE = "](evidence/2026-12-09-srx4100-reads/README.md)"
HOST_KEY_ABSOLUTE = (
    "](https://github.com/robertsonc/jwicket/blob/main/docs/evidence/2026-12-09-srx4100-reads/README.md)"
)


def flat(text: str) -> str:
    """Whitespace collapsed, so a sentence wrapped across lines still matches."""
    return " ".join(text.split())


def headings(text: str) -> List[str]:
    """Every Markdown heading's text, outside fenced code."""
    found: List[str] = []
    fence = ""
    for line in text.splitlines():
        match = FENCE.match(line)
        if match and (not fence or line.strip().startswith(fence)):
            fence = "" if fence else match.group(1)[0] * 3
            continue
        if not fence:
            head = HEADING.match(line)
            if head:
                found.append(head.group(2))
    return found


def section(text: str, title: str) -> str:
    """The body under the heading ``title``, up to the next heading of the same or a higher level."""
    lines = text.splitlines()
    fence = ""
    start = level = -1
    body: List[str] = []
    for index, line in enumerate(lines):
        match = FENCE.match(line)
        if match and (not fence or line.strip().startswith(fence)):
            fence = "" if fence else match.group(1)[0] * 3
        elif not fence:
            head = HEADING.match(line)
            if head and start >= 0 and len(head.group(1)) <= level:
                break
            if head and start < 0 and head.group(2) == title:
                start, level = index, len(head.group(1))
                continue
        if start >= 0:
            body.append(line)
    if start < 0:
        raise AssertionError(f"docs/install.md has no heading {title!r}")
    return "\n".join(body)


def fenced(text: str) -> List[str]:
    """The lines inside fenced code blocks."""
    lines: List[str] = []
    fence = ""
    for line in text.splitlines():
        match = FENCE.match(line)
        if match and (not fence or line.strip().startswith(fence)):
            fence = "" if fence else match.group(1)[0] * 3
            continue
        if fence:
            lines.append(line)
    return lines


def source(relative: str) -> str:
    return (SRC / relative).read_text(encoding="utf-8")


def sign_in_503_advice() -> Dict[str, str]:
    """main.js's two endings for a sign-in 503 other than the session cap, read from the source:
    ``unavailable`` (the server marked the 503 so) and ``other``."""
    main = source("static/js/main.js")
    start = main.index("function signInUnavailableText(")
    body = main[start : main.index("\n}\n", start)]
    gate = body.index("if (d.reason === 'unavailable') {")
    endings = re.findall(r"return `\$\{base\} ([^`]+)`;", body[gate:])
    if len(endings) != 2:
        raise AssertionError(f"expected two sign-in 503 endings after the unavailable gate, found {endings!r}")
    return {"unavailable": endings[0], "other": endings[1]}


def reach_advice() -> str:
    """api.js's REACH_ADVICE, the checks every no-answer message ends with, read from the source."""
    match = re.search(r"^const REACH_ADVICE =\s*'([^'\\]+)';$", source("static/js/api.js"), re.MULTILINE)
    if match is None:
        raise AssertionError("static/js/api.js has no single-quoted REACH_ADVICE")
    return match.group(1)


class BrowserAndSignInTests(unittest.TestCase):
    """Troubleshooting's "The browser and sign-in": a heading for each message, the message still current."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.guide = GUIDE.read_text(encoding="utf-8")
        cls.part = section(cls.guide, "The browser and sign-in")
        cls.titles = headings(cls.part)

    def assert_heading(self, words: str) -> None:
        self.assertTrue(
            any(words in title for title in self.titles), f"no heading under 'The browser and sign-in' holds {words!r}"
        )

    def test_it_is_a_part_of_troubleshooting(self) -> None:
        self.assertIn("### The browser and sign-in", section(self.guide, "Troubleshooting"))
        self.assertIn("[the browser and sign-in](#the-browser-and-sign-in)", self.guide)

    def test_sign_in_messages_are_the_errors_public_texts(self) -> None:
        rejected = LoginRejected("x").public
        unavailable = LoginUnavailable("x").public
        self.assertEqual(rejected, "Sign-in failed. Check the user name and password.")
        self.assert_heading(rejected)
        self.assert_heading(unavailable)
        # The NETCONF advice is quoted under the unavailable heading, the neutral one beside it.
        advice = sign_in_503_advice()
        self.assertIn("check that NETCONF is enabled", advice["unavailable"])
        self.assertNotIn("NETCONF", advice["other"])
        body = flat(section(self.part, unavailable))
        self.assertIn(f'adds "{flat(advice["unavailable"])}"', body)
        self.assertIn(f'adds "{flat(advice["other"])}"', body)
        self.assertNotIn("cannot tell when", body)

    def test_root_is_refused_with_its_own_message(self) -> None:
        for name in ("root", "ROOT"):
            with self.assertRaises(LoginRejected) as caught:
                validate_username(name)
            self.assertEqual(caught.exception.public, ROOT_REFUSED)
        self.assertNotEqual(ROOT_REFUSED, LoginRejected("x").public)
        self.assert_heading(ROOT_REFUSED)
        self.assertIn("refuses the account `root`", flat(section(self.part, ROOT_REFUSED)))
        body = flat(section(self.part, LoginRejected("x").public))
        self.assertNotIn("`root`", body)
        self.assertIn("`look_for_keys=False`", body)
        self.assertIn("look_for_keys=False", source("junos/session.py"))

    def test_key_only_bullet_states_intent_and_status(self) -> None:
        session = source("junos/session.py")
        for words in ("look_for_keys=False", "ssh_config=os.devnull", "Q-AUTH-01"):
            self.assertIn(words, session)
        bullet = flat(section(self.part, LoginRejected("x").public)).split("**An account that has only an SSH key.**")
        self.assertEqual(len(bullet), 2, "no key-only bullet")
        body = bullet[1].split("**A typo**", 1)[0]
        # What J-Wicket asks PyEZ for, and that the on-box PyEZ honouring it is still open.
        for words in ("asks PyEZ to offer only the password you typed", "`ssh_config=/dev/null`", "Q-AUTH-01"):
            self.assertIn(words, body)
        self.assertIn("(**unverified** on a device)", body)
        # The remedy is the operator's own account, never a password on the installer account.
        self.assertIn("Sign in with your own operator account", body)
        self.assertIn("Do not add a password to the installer account", body)
        self.assertNotIn("Give the account a password", body)

    def test_the_421_body_is_what_the_server_sends(self) -> None:
        self.assertIn("Response.error(421, HOST_REFUSED)", source("web/server.py"))
        body = Response.error(421, HOST_REFUSED).body.decode("ascii").strip()
        self.assertIn("(unexpected Host header)", HOST_REFUSED)
        self.assert_heading("unexpected Host header (HTTP 421)")
        self.assertIn(f"`{body}`", self.part)

    def test_plain_http_names_the_log_line(self) -> None:
        self.assertIn('"TLS handshake with %s failed', source("web/server.py"))
        self.assert_heading("Plain `http://` gets no answer")
        self.assertIn("`TLS handshake with <your address> failed`", self.part)

    def test_the_session_cap_heading_uses_the_default_cap(self) -> None:
        self.assertIn("`All ${max} J-Wicket sessions on this device are in use.`", source("static/js/main.js"))
        cap = jwicket_settings.AuthSettings().max_sessions
        self.assert_heading(f"All {cap} J-Wicket sessions on this device are in use.")

    def test_no_answer_message_quotes_the_reach_advice(self) -> None:
        api = source("static/js/api.js")
        self.assertIn("const NETWORK_ERROR = `J-Wicket did not answer. ${REACH_ADVICE}`;", api)
        self.assertIn("const NETWORK_ERROR_TWICE = `J-Wicket did not answer twice in a row.", api)
        advice = reach_advice()
        self.assertNotIn("tunnel", advice.lower())
        self.assert_heading("J-Wicket did not answer")
        body = flat(section(self.part, "J-Wicket did not answer"))
        # Quoted word for word; the guide sets the placeholders and the command as code.
        self.assertIn(f'"{flat(advice)}"', body.replace("`", ""))
        self.assertNotIn("predates", body)
        self.assertIn("governance D27", body)
        self.assertIn("`jwicket-install status --host <device> --user <user>`", body)
        self.assertIn("TCP 9443 source filter", body)

    def test_denied_and_paused_are_the_ui_texts(self) -> None:
        self.assertIn("denied: 'Your Junos login class does not allow this',", source("static/js/dom.js"))
        self.assert_heading("Your Junos login class does not allow this (DENIED)")
        main = source("static/js/main.js")
        self.assertIn("'Paused: no activity. '", main)
        self.assertIn("so live reads have stopped.", main)
        self.assert_heading("Paused: no activity")

    def test_throttle_message_is_the_servers(self) -> None:
        text = "Too many failed sign-in attempts. Wait and try again."
        self.assertIn(f'"{text}"', source("api.py"))
        self.assertIn(f'"{text}"', self.part)

    def test_certificate_warning_points_at_the_printed_fingerprint(self) -> None:
        self.assert_heading("Your connection is not private (the certificate warning)")
        body = flat(section(self.part, "Your connection is not private (the certificate warning)"))
        printed_again = "`jwicket-install open --host <device> --user <user>`"
        for words in ("Chrome or Edge", "Firefox", "Safari", "SHA-256", printed_again):
            self.assertIn(words, body)
        # `open` reads the host key only, and the M3 container's entry point refuses it.
        self.assertIn("does not sign in, so it needs no `--password-prompt`", body)
        self.assertIn("The M3 container's entry point refuses `open`", body)
        entrypoint = (ROOT / "deploy" / "container" / "entrypoint.py").read_text(encoding="utf-8")
        self.assertIn("* It refuses ``open``", entrypoint)
        self.assertIn("**inferred**", flat(self.part.split("####", 1)[0]))

    def test_chrome_compares_the_certificate_value(self) -> None:
        # Chrome and Edge show a certificate and a public-key SHA-256; the installers print the first.
        transport = (ROOT / "tools" / "jwicket_install" / "transport.py").read_text(encoding="utf-8")
        self.assertIn("hashlib.sha256(bytes(certificate.public_bytes(encoding.DER))).hexdigest()", transport)
        self.assertIn("return hashlib.sha256(der).hexdigest()", transport)
        body = flat(section(self.part, "Your connection is not private (the certificate warning)"))
        chrome = body.split("**Chrome or Edge:**", 1)[1].split("**Firefox:**", 1)[0]
        self.assertIn("compare the **Certificate** value, not the **Public key** value (**inferred**)", chrome)

    def test_quoted_numbers_are_the_defaults_the_installers_keep(self) -> None:
        # The installers write [server] and [auth] without these keys, so the daemon's defaults apply.
        parsed = jwicket_settings.parse_settings(s.plan.render_settings(s.options()))
        auth, server = parsed.auth, parsed.server
        self.assertEqual((auth.max_sessions, auth.max_sessions_per_user), (4, 2))
        self.assertEqual((auth.session_idle_s, auth.session_absolute_s), (15 * 60, 8 * 3600))
        self.assertEqual(auth.login_failures_per_user_per_min, 5)
        self.assertEqual((auth.netconf_host, auth.netconf_port), ("127.0.0.1", 830))
        self.assertEqual(server.max_connections, 8)
        body = flat(self.part)
        for words in (
            "at most 4 signed-in sessions on a device, and at most 2 per Junos user",
            "15 minutes without activity",
            "8 hours",
            "After 5 failed sign-ins within a minute",
            "port 830",
            "at most 8 connections",
            # main.js pauses reads max(60, idle - 300) seconds after the last input: 10 min at 900 s.
            "After 10 minutes without a key press",
        ):
            self.assertIn(words, body)
        self.assertIn("Math.max(60, timeout - 300)", source("static/js/main.js"))


class PathsAndRemovalTests(unittest.TestCase):
    """The "Which install path is mine?" section: removal for M1 and M4, and the Windows notes."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.guide = GUIDE.read_text(encoding="utf-8")

    def paths(self) -> Dict[str, str]:
        text = section(self.guide, "What each path looks like")
        m1, _, m4 = text.partition("**M4 (")
        self.assertTrue(m4, "no M4 block in 'What each path looks like'")
        return {"M1": flat(m1), "M4": flat(m4)}

    def test_each_path_ends_with_its_removal(self) -> None:
        paths = self.paths()
        self.assertIn("`jwicket-install uninstall --host <device> --user <user>`", paths["M1"])
        self.assertIn("`--apply`", paths["M1"])
        self.assertIn("run `op jwicket-install-op.py` again and type `uninstall`", paths["M4"])
        for name, body in paths.items():
            with self.subTest(path=name):
                self.assertIn("(#clean-up-manual-guided-setup)", body)
                self.assertIn("(#uninstall)", body)

    def test_m1_removal_and_status_name_the_sign_in(self) -> None:
        # The guide's default sign-in is a password, which only --password-prompt asks for, and the
        # uninstall command the install's summary prints carries no credential option.
        cli = (ROOT / "tools" / "jwicket_install" / "cli.py").read_text(encoding="utf-8")
        self.assertIn("(Enter = password)", cli)
        self.assertIn('words.append("--password-prompt")', cli)
        workstation = (ROOT / "tools" / "jwicket_install" / "workstation.py").read_text(encoding="utf-8")
        summary = workstation.split("def _uninstall_command", 1)[1].split("\n    def ", 1)[0]
        self.assertNotIn("password", summary)
        m1 = self.paths()["M1"]
        self.assertIn("`--password-prompt` if you chose a password in the guide", m1)
        self.assertIn("`--identity-file <path>`", m1)
        status = flat(section(self.guide, "J-Wicket did not answer"))
        self.assertIn("add `--password-prompt` or `--identity-file <path>` as for the install", status)
        for command in ("uninstall", "status"):
            with self.subTest(command=command):
                parsed = install_cli.build_parser().parse_args(
                    [command, "--host", "192.0.2.1", "--user", "lab", "--password-prompt", "--identity-file", "k"]
                )
                self.assertTrue(parsed.password_prompt)

    def test_m1_removal_starts_from_the_summarys_command(self) -> None:
        # The guide takes --port, --netconf-port and --lab-hardware, and the summary's uninstall command
        # carries each when the install used it; step 5 names those, not an override the guide lacks.
        m1 = self.paths()["M1"]
        workstation = (ROOT / "tools" / "jwicket_install" / "workstation.py").read_text(encoding="utf-8")
        self.assertIn('self.say(f"Remove it later: {self._uninstall_command(user)}")', workstation)
        self.assertIn("`Remove it later:`", m1)
        guide = install_cli.build_parser().parse_args(
            ["guide", "--port", "2222", "--netconf-port", "830", "--lab-hardware"]
        )
        run = SimpleNamespace(
            target=SimpleNamespace(host="192.0.2.1", ssh_port=guide.port, netconf_port=guide.netconf_port),
            overrides=frozenset({s.plan.LAB_HARDWARE_FLAG}),
        )
        printed = install_workstation.Executor._uninstall_command(run, "lab")  # type: ignore[arg-type]
        self.assertTrue(printed.startswith("jwicket-install uninstall --apply "), printed)
        for flag, words in (
            ("--port", "--port 2222"),
            ("--netconf-port", "--netconf-port 830"),
            (s.plan.LAB_HARDWARE_FLAG, s.plan.LAB_HARDWARE_FLAG),
        ):
            with self.subTest(flag=flag):
                self.assertIn(words, printed)
                self.assertIn(f"`{flag}`", m1)
        self.assertNotIn("--ack-managed", m1)

    def test_windows_notes_are_in_the_table_and_at_unit_0(self) -> None:
        row = next(line for line in self.guide.splitlines() if line.startswith("| Windows 10 or 11 without WSL |"))
        unit0 = flat(section(self.guide, "M4: on-box op script, run locally").split("**With `tls`", 1)[0])
        for words in ("`ssh -V`", "OpenSSH 9.0", "`-O`", "pscp -scp", "file checksum sha-256", "**inferred**"):
            with self.subTest(words=words):
                self.assertIn(words, row)
                self.assertIn(words, unit0)
        self.assertIn("one unit at a time", row)
        self.assertIn("one unit at a time", unit0)


class OfflineKitTests(unittest.TestCase):
    """M18: wheels only, and one recipe in the guide and in Spec 006."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.guide = GUIDE.read_text(encoding="utf-8")
        cls.kit = section(cls.guide, "M18: an offline kit")
        spec = SPEC.read_text(encoding="utf-8").splitlines()
        cls.row = next(line for line in spec if line.startswith("| M18 | Offline kit | Documented"))

    def pip_commands(self) -> List[str]:
        found = []
        for line in fenced(self.kit):
            at = line.find("pip download")
            if at < 0:
                at = line.find("pip install --no-index --find-links")
            if at >= 0:
                found.append(line[at:].strip())
        return found

    def test_every_pip_download_takes_wheels_only(self) -> None:
        # Every run of `pip download`, whatever its first argument, line by line so that a command
        # cannot borrow the option from the text after it. A bare mention ("`pip download` takes")
        # has a backtick right after it and is not a run.
        commands = []
        for path in (GUIDE, SPEC):
            for line in path.read_text(encoding="utf-8").splitlines():
                for match in PIP_DOWNLOAD.finditer(line):
                    commands.append(match.group(0))
                    with self.subTest(doc=path.name, command=match.group(0)[:80]):
                        self.assertIn("--only-binary=:all:", match.group(0))
        # The guide's kit and the Spec 006 row: the check above did run.
        self.assertGreaterEqual(len(commands), 2, commands)

    def test_the_pip_download_pattern_finds_any_argument_order(self) -> None:
        for line in (
            "pip download -r requirements-install.txt -d wheels",
            "`python3 -m pip3 download -d wheels --require-hashes -r requirements-install.txt`",
            "pip download --require-hashes -r requirements-install.txt -d wheels",
        ):
            with self.subTest(line=line):
                self.assertIsNotNone(PIP_DOWNLOAD.search(line))
        for line in ("`pip download` takes `--platform`", "on the machine that runs `pip download`, not"):
            with self.subTest(line=line):
                self.assertIsNone(PIP_DOWNLOAD.search(line))

    def test_the_guide_and_the_spec_give_the_same_commands(self) -> None:
        commands = self.pip_commands()
        self.assertEqual(len(commands), 2, commands)
        for command in commands:
            with self.subTest(command=command):
                self.assertIn("--require-hashes", command)
                self.assertIn("--only-binary=:all:", command)
                self.assertIn(f"`{command}`", self.row)
        self.assertIn("(../install.md#m18-an-offline-kit)", self.row)

    def test_markers_and_cross_platform_options_are_explained(self) -> None:
        body = flat(self.kit)
        for words in ("`--platform`", "`--python-version`", "`--implementation`", "`--abi`", "environment markers"):
            with self.subTest(words=words):
                self.assertIn(words, body)
                self.assertIn(words, self.row)

    def test_offline_provenance_needs_no_network_source(self) -> None:
        installs = [line for line in fenced(self.kit) if line.startswith("jwicket-install install ")]
        self.assertEqual(len(installs), 2, installs)
        p_e, p_c = installs
        for line in installs:
            self.assertIn("--bundle ./jwicket.py", line)
            self.assertIn("--no-gh", line)
            self.assertNotIn("--trust-release-page-only", line)
        self.assertIn("--expect-sha256 <hash> --expect-source ", p_e)
        self.assertIn("--checkout ", p_c)
        self.assertIn("`jwicket-install guide` does not work offline", flat(self.kit))


class StatusLineTests(unittest.TestCase):
    """Status lines that the lab runs overtook stay corrected."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.guide = GUIDE.read_text(encoding="utf-8")
        cls.flat = flat(cls.guide)

    def test_the_manual_procedure_is_not_called_the_only_one_run(self) -> None:
        self.assertNotIn("The only install procedure that has run on a device is still that manual one", self.flat)
        self.assertIn("No other method has run on a device.", self.flat)

    def test_m1_status_names_its_runs(self) -> None:
        # M1 has run on the SRX4100 (the intro and the path table say so), so its section must not say
        # that every step ran only against fakes; the guide and the bootstrap units have not run there.
        body = flat(section(self.guide, "Interactive M1 guide"))
        self.assertNotIn("Every device step below has run only against fake device sessions", body)
        status = body.split("**Unverified on a device**: not certified (Q-INST-06).", 1)[1].split("By hand,", 1)[0]
        self.assertIn("owner-verified", status)
        self.assertIn("`jwicket-install guide` and the NETCONF bootstrap units have not run on a device", status)
        for record in (
            "2026-11-30-srx4100-dev4-status-replies",
            "2026-12-07-srx4100-installer-q-inst-06",
            "2026-12-07-srx4100-dev5-upgrade",
        ):
            with self.subTest(record=record):
                self.assertIn(f"](evidence/{record}/README.md)", status)

    def test_c8_is_not_listed_as_unverified(self) -> None:
        still = self.flat.split("Still **unverified**:", 1)[1].split(". ", 1)[0]
        self.assertNotIn("C8", still)
        row = "| The installer's certificate made in memory, its upload by SCP, check C8 | **Unverified** |"
        self.assertNotIn(row, self.guide)

    def test_spec_006_agrees_on_c8_and_the_runs(self) -> None:
        # The guide's table points at Spec 006 section 14 for the full list, so the two must agree.
        spec = SPEC.read_text(encoding="utf-8")
        self.assertIn("| The installer's certificate, upload and C8 | Passed on SRX4100 in M1's and M3's runs", spec)
        self.assertNotIn("| The installer's certificate, upload and C8; `checksum sha-256`", spec)
        guide_row = "| The installer's certificate made in memory, its upload by SCP, check C8 | Passed on SRX4100"
        self.assertIn(guide_row, self.guide)
        row = next(line for line in spec.splitlines() if line.startswith("| On a device |"))
        self.assertIn("**M1 and its container M3, on one lab SRX4100", row)
        self.assertNotIn("Not yet run: upgrade", row)
        m3 = next(line for line in self.guide.splitlines() if line.startswith("| Linux where you cannot install"))
        self.assertIn("Has run (dev5 install, dev6 upgrade;", m3)
        # The M3 section's own status line says the same as its table row: two runs, both recorded.
        body = flat(section(self.guide, "M3: container image"))
        self.assertNotIn("device once", body)
        self.assertIn("run on a device twice, owner-verified", body)
        for record in ("2026-12-07-srx4100-qa-sweep-m3", "2026-12-07-srx4100-dev6-upgrade-m3"):
            with self.subTest(record=record):
                self.assertIn(f"](evidence/{record}/README.md)", body)

    def test_file_copy_overwrite_follows_the_upgrade_records(self) -> None:
        upgrade = flat(section(self.guide, "Upgrade"))
        self.assertNotIn("Whether copying onto an existing file overwrites it is **unknown**", upgrade)
        self.assertIn("onto an existing file overwrote it", upgrade)
        self.assertIn("| `file copy` onto an existing file overwrites it | **Verified on SRX4100**", self.guide)
        self.assertNotIn("; `file copy` onto an existing file | **Unknown** |", self.guide)
        spec = SPEC.read_text(encoding="utf-8")
        self.assertIn("| Overwriting by `file-copy` | **Verified on SRX4100** 25.2R1-S1.4", spec)
        # The records the claim rests on say the copied files held the new bytes.
        evidence = ROOT / "docs" / "evidence"
        dev5 = flat((evidence / "2026-12-07-srx4100-dev5-upgrade" / "README.md").read_text(encoding="utf-8"))
        self.assertIn("`jwicket_probe.py` and `jwicket_selftest.py` are dev5", dev5)
        dev6 = flat((evidence / "2026-12-07-srx4100-dev6-upgrade-m3" / "README.md").read_text(encoding="utf-8"))
        self.assertIn("All three app files and their `checksum sha-256` statements hold dev6's", dev6)

    def test_upgrade_says_the_installer_restarts_jwicket(self) -> None:
        upgrade = flat(section(self.guide, "Upgrade"))
        self.assertNotIn("commits the new checksum, which restarts J-Wicket", upgrade)
        self.assertIn(f"`{s.plan.cli_restart(s.plan.DAEMON_FILE)}`", upgrade)

    def test_upgrade_restarts_the_previous_build_only_if_the_new_one_started(self) -> None:
        # After a failed check the previous build is restarted only when the new one was (or may have
        # been) started; a refused restart leaves the previous build running (Spec 006 9.4 step 5).
        workstation = (ROOT / "tools" / "jwicket_install" / "workstation.py").read_text(encoding="utf-8")
        self.assertIn("self._restart_previous(stage, rolled, restart=self.new_build_started)", workstation)
        self.assertIn('"The new build never started, so the previous build kept running."', workstation)
        upgrade = flat(section(self.guide, "Upgrade"))
        self.assertNotIn("the installer restarts the previous build once it has seen both", upgrade)
        self.assertIn("it restarts the previous build if the commit or its restart started the new one", upgrade)
        self.assertIn("If the device refused the restart, the new build never started", upgrade)

    def test_guide_command_and_dev4_pointer(self) -> None:
        self.assertNotIn("The `guide` command is not in the published dev4 installer wheel", self.flat)
        self.assertIn("from `v0.1.0.dev5` on", self.flat)

    def test_host_key_read_on_the_device(self) -> None:
        body = flat(section(self.guide, "Unknown host key"))
        self.assertIn("file show /etc/ssh/ssh_host_ed25519_key.pub", body)
        self.assertIn("`ssh-keygen -lf <that file>`", body)
        self.assertNotIn("how to read it in the Junos CLI is **unknown**", body)
        # The claim says what the record says: the reads ran over SSH, not by hand, and the fingerprint
        # matched the one the installer had printed as verified, not one a first ssh connection showed.
        self.assertNotIn("by hand", body)
        self.assertIn("the one the installer had printed as verified for that device in earlier runs", body)
        self.assertIn("**inferred**", body.split("in earlier runs", 1)[1].split(". If `ssh`", 1)[0])

    def test_host_key_record_link_becomes_relative_once_the_record_lands(self) -> None:
        body = flat(section(self.guide, "Unknown host key"))
        if (ROOT / HOST_KEY_RECORD).is_file():
            self.assertIn(HOST_KEY_RELATIVE, body, f"{HOST_KEY_RECORD} is in the tree: link it relatively")
            self.assertNotIn(HOST_KEY_ABSOLUTE, body)
        else:
            self.assertIn(HOST_KEY_ABSOLUTE, body)


if __name__ == "__main__":
    unittest.main()
