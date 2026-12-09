"""The Alpha Exit plan and record template hold together (governance 3.4, ADR 0017 decision 3).

Stdlib only, Python 3.7 syntax, no network. tests/test_docs.py already checks every link and anchor in
these files. This module checks what is particular to them:

* every Alpha Exit bullet in docs/governance.md has its row, in order, in the plan's closing table, and
  each row links at least one step and states what passes and what stops;
* the plan's steps run from 0 to 7, each has a Pass and a Stop list, and each device write or
  device-state change names who types passwords, its commit comment and its rollback; the pre-flight
  and the baseline only read;
* the run is the owner's choice, an upgrade of dev6 by M3 with the state directory that holds its
  receipt, and the removal uses the same method; the restart step names the reviewed restart command
  and needs the owner's go;
* every installer command in the plan and the template, typed directly or through the container image,
  uses options the built CLI accepts, and every fenced one parses;
* every ``Provenance ...`` line the plan quotes is one the installer prints, and step 3 expects the lines
  the image's installer prints (it has no gh, so P-A is skipped and P-C passes);
* the template has every field an Alpha Exit record needs, says that it passes no gate or matrix cell,
  and neither file calls a result certified;
* a record copied from the template, its placeholders filled, passes ``tools/release_record.py``'s
  checks of its known limitations, and its links there resolve; step 7 runs ``alpha-exit`` with
  arguments it accepts;
* docs/releases/README.md links both files, and SECURITY.md's supported-versions table says that an
  alpha candidate is unsupported and lab only.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import re
import sys
import unittest
from pathlib import Path
from typing import Any, ClassVar, Dict, List, Sequence, Tuple

import fakes_junos
from test_docs import anchors, command_words, fenced_lines, inline_code, inline_targets, installer_module, sections

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
PLAN = ROOT / "docs" / "test-plans" / "srx4100-alpha-exit.md"
TEMPLATE = ROOT / "docs" / "releases" / "alpha-exit-template.md"
RELEASES_README = ROOT / "docs" / "releases" / "README.md"
SECURITY = ROOT / "SECURITY.md"
GOVERNANCE = ROOT / "docs" / "governance.md"

MAPPING_HEADING = "Alpha Exit bullets and the steps that meet them"
STEP_HEADING = re.compile(r"^Step ([0-9]+[a-z]?): ")
DEVICE_KIND = re.compile(r"^device(?: write|-state change)\b")
RESTART = "request extension-service restart-daemonize-app jwicket.py"
# The words "certified" and its forms, but not "certificate".
CERTIFIED = re.compile(r"\b(?:certified|certify|certifies|certification)\b", re.IGNORECASE)
NEGATION = re.compile(r"\b(?:not|never|no|nothing)\b", re.IGNORECASE)
WORD = re.compile(r"[a-z0-9]+")
# Links that the release page resolves: the record's known limitations may only use these.
BLOB = "https://github.com/robertsonc/jwicket/blob/main/"
# A placeholder of the template; one may hold another, and may run over a line break.
PLACEHOLDER = re.compile(r"<[^<>]*>")


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def words(value: str) -> List[str]:
    return WORD.findall(value.lower())


def alpha_exit_bullets() -> List[str]:
    """The bullets of governance section 3.4's 'Alpha Exit', each with its continuation lines joined."""
    body = sections(text(GOVERNANCE), 4)["Alpha Exit"]
    bullets: List[str] = []
    current = ""
    for line in body.splitlines():
        if line.startswith("- "):
            if current:
                bullets.append(current)
            current = line[2:].strip()
        elif current and line.startswith("  ") and line.strip():
            current += " " + line.strip()
        elif current:
            bullets.append(current)
            current = ""
    if current:
        bullets.append(current)
    return bullets


def table_rows(body: str) -> List[List[str]]:
    """The data rows of the first Markdown table in ``body``, as lists of cells."""
    rows: List[List[str]] = []
    for line in body.splitlines():
        if not line.startswith("|"):
            if rows:
                break
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if all(re.match(r"^:?-+:?$", cell) for cell in cells):
            continue
        rows.append(cells)
    return rows[1:]  # the header row is not data


def plan_steps() -> Dict[str, str]:
    """Step number (``0``, ``4b``) to the body of its ``### Step N: ...`` section."""
    found: Dict[str, str] = {}
    for heading, body in sections(text(PLAN), 3).items():
        match = STEP_HEADING.match(heading)
        if match:
            found[match.group(1)] = body
    return found


def labelled(body: str, label: str) -> str:
    """The text after a ``- **<label>:**`` bullet, joined with its continuation lines ('' if absent)."""
    lines = body.splitlines()
    for index, line in enumerate(lines):
        if line.startswith(f"- **{label}:**"):
            value = [line[len(f"- **{label}:**") :].strip()]
            for following in lines[index + 1 :]:
                if not following.startswith("  ") or not following.strip():
                    break
                value.append(following.strip())
            return " ".join(value)
    return ""


def release_record() -> Any:
    """``tools/release_record.py`` as a module (stdlib only)."""
    if str(TOOLS) not in sys.path:
        sys.path.insert(0, str(TOOLS))
    return importlib.import_module("release_record")


def installer_commands(source: str) -> List[Tuple[List[str], bool]]:
    """Each installer command's arguments after ``jwicket-install``, or after the container image's name in
    a ``docker run`` or at the start of an inline span, with whether it came from a fenced block (fenced
    commands are complete; inline ones may be parts)."""
    found: List[Tuple[List[str], bool]] = []
    for fenced, lines in ((True, fenced_lines(source)), (False, inline_code(source))):
        for command in lines:
            argv = command_words(command)
            for index, word in enumerate(argv):
                image = word.startswith("jwicket-install:") and (index == 0 or argv[:2] == ["docker", "run"])
                if word == "jwicket-install" or image:
                    rest = argv[index + 1 :]
                    if rest and not rest[0].startswith("-"):
                        found.append((rest, fenced))
                    break
    return found


class AlphaExitMappingTests(unittest.TestCase):
    def test_governance_still_has_four_bullets(self) -> None:
        # Guards the parser: the Alpha Exit section of governance 3.4 had four bullets on 2026-12-09.
        self.assertEqual(len(alpha_exit_bullets()), 4)

    def test_every_bullet_has_its_row_in_order(self) -> None:
        bullets = alpha_exit_bullets()
        rows = table_rows(sections(text(PLAN), 2)[MAPPING_HEADING])
        self.assertEqual(len(rows), len(bullets), "one mapping row per Alpha Exit bullet")
        for number, (bullet, row) in enumerate(zip(bullets, rows), start=1):
            with self.subTest(bullet=number):
                self.assertEqual(len(row), 4, "each row has the bullet, its steps, pass and stop")
                self.assertTrue(row[0].startswith(f"{number}. "), "rows are numbered in the bullets' order")
                # The row quotes the bullet, so a change to governance's wording shows here.
                self.assertEqual(words(row[0])[1:], words(bullet))
                steps = [t for t in inline_targets(row[1]) if t.startswith("#step-")]
                self.assertTrue(steps, "the row links at least one step of the plan")
                self.assertTrue(row[2] and row[3], "the row says what passes and what stops")

    def test_every_step_of_the_mapping_is_a_step_heading(self) -> None:
        anchors = {f"#step-{n}-" for n in plan_steps()}
        rows = table_rows(sections(text(PLAN), 2)[MAPPING_HEADING])
        for row in rows:
            for target in inline_targets(row[1]):
                if target.startswith("#step-"):
                    self.assertTrue(any(target.startswith(a) for a in anchors), target)


class AlphaExitStepTests(unittest.TestCase):
    def test_steps_run_from_zero_to_seven(self) -> None:
        numbers = {n for n in plan_steps() if n.isdigit()}
        self.assertEqual(numbers, {str(n) for n in range(8)})

    def test_every_step_has_a_kind_pass_and_stop(self) -> None:
        for number, body in plan_steps().items():
            with self.subTest(step=number):
                self.assertTrue(labelled(body, "Kind"), "a '- **Kind:**' line")
                self.assertIn("**Pass", body)
                self.assertIn("**Stop", body)

    def test_device_steps_name_passwords_comment_and_rollback(self) -> None:
        device_steps = set()
        for number, body in plan_steps().items():
            if not DEVICE_KIND.match(labelled(body, "Kind")):
                continue
            device_steps.add(number)
            with self.subTest(step=number):
                self.assertIn("owner", labelled(body, "Passwords"), "the owner types every password")
                comment = labelled(body, "Commit comment") or labelled(body, "Commit comments")
                self.assertTrue(comment, "the step names its commit comment, or says there is none")
                self.assertTrue(labelled(body, "Rollback"), "the step names its rollback")
                self.assertIn("owner's go", labelled(body, "Kind"))
        # The upgrade, the restart, the removal and the residue's clean-up change the device.
        self.assertLessEqual({"3", "4", "6", "6b"}, device_steps)

    def test_read_only_steps_are_marked_so(self) -> None:
        steps = plan_steps()
        for number in ("0", "1", "5"):
            self.assertTrue(labelled(steps[number], "Kind").startswith("read-only"), number)

    def test_restart_step_names_the_reviewed_command(self) -> None:
        body = plan_steps()["4"]
        self.assertIn(f"`{RESTART}`", body)
        self.assertTrue(labelled(body, "Kind").startswith("device-state change"))
        self.assertIn("one new start line", body)
        self.assertIn("C8", body)

    def test_the_run_is_an_upgrade_by_m3_with_the_receipt(self) -> None:
        # The owner's choice on 2026-12-09: "Upgrade", not a fresh install after removing dev6.
        self.assertIn("as an **upgrade** of the running dev6", sections(text(PLAN), 2)["Preconditions"])
        steps = plan_steps()
        self.assertIn("jwicket-install:0.1.0.dev6 status", steps["0"])
        self.assertIn("jwicket-install:<version> install --release <tag>", steps["3"])
        self.assertIn("jwicket-install:<version> uninstall", steps["6"])
        for number in ("0", "3", "6"):
            self.assertIn("QA sweep state directory", steps[number], number)
        self.assertIn("commit confirmed 5", steps["6b"])
        rules = sections(text(PLAN), 2)["Rules for every step"]
        self.assertIn("no `containerlab`", rules)

    def test_the_plan_is_not_covered_by_the_dev6_decision(self) -> None:
        decision = "docs/evidence/2026-12-09-dev6-standalone-alpha-decision.md"
        for path in (PLAN, TEMPLATE):
            flat = " ".join(text(path).split())
            self.assertIn(BLOB + decision, flat, path.name)
            self.assertIn("authorizes no hardware SRX", flat, path.name)


class AlphaExitCommandTests(unittest.TestCase):
    parsers: Dict[str, argparse.ArgumentParser]
    parser: argparse.ArgumentParser

    @classmethod
    def setUpClass(cls) -> None:
        cls.parser = installer_module("cli").build_parser()
        cls.parsers = {}
        for action in cls.parser._actions:  # argparse keeps its subparsers among its actions
            if isinstance(action, argparse._SubParsersAction):
                cls.parsers = dict(action.choices)

    def test_every_installer_command_is_accepted(self) -> None:
        checked = 0
        wrong: List[str] = []
        for path in (PLAN, TEMPLATE):
            for argv, fenced in installer_commands(text(path)):
                checked += 1
                sub = self.parsers.get(argv[0])
                if sub is None:
                    wrong.append(f"{path.name}: no subcommand {argv[0]!r}")
                    continue
                known = set(sub._option_string_actions)
                unknown = [w for w in argv[1:] if w.startswith("--") and w not in known]
                wrong.extend(f"{path.name}: {argv[0]} has no option {w}" for w in unknown)
                if fenced:
                    try:
                        self.parser.parse_args(argv)
                    except SystemExit:
                        wrong.append(f"{path.name}: refused by argparse: {' '.join(argv)}")
        self.assertGreaterEqual(checked, 6, "the plan's status, install and uninstall commands")
        self.assertEqual(wrong, [])

    def test_the_container_commands_are_checked_too(self) -> None:
        # Every device command runs through an image, so the test above must see past "docker run": the
        # pre-flight's status, the upgrade's dry run and apply, and the uninstall's.
        lines = [line.strip() for line in fenced_lines(text(PLAN)) if line.strip().startswith("docker run")]
        found = [installer_commands("```\n" + line + "\n```")[0][0][0] for line in lines]
        self.assertEqual(found, ["status", "install", "install", "uninstall", "uninstall"])


class AlphaExitProvenanceTests(unittest.TestCase):
    """The ``Provenance ...`` lines the plan quotes are the ones the installer prints: each attempt that
    ``provenance.establish`` makes, in the format ``cli.obtain_bundle`` prints, with the tag as ``<tag>``."""

    TAG = "v0.1.0.dev7"
    provenance: Any
    data: bytes
    identity: Any

    @classmethod
    def setUpClass(cls) -> None:
        cls.provenance = installer_module("provenance")
        cls.data = fakes_junos.make_bundle()
        cls.identity = fakes_junos.bundle_identity(cls.data)

    def printed(self, use_gh: bool, gh_installed: bool = True) -> List[str]:
        provenance = self.provenance
        record = f"{hashlib.sha256(self.data).hexdigest()}  {provenance.BUNDLE_NAME}\n".encode("ascii")
        record_url = provenance.record_url(provenance.DEFAULT_REPO, self.TAG)

        class Record(provenance.Fetcher):  # serves only the release record on main
            def get(self, url: str, limit: int = 0, *, extra_hosts: Any = frozenset()) -> bytes:
                if url != record_url:
                    raise provenance.ProvenanceError(f"not served here: {url}")
                return record

        floor = ".".join(str(part) for part in provenance.GH_MIN_VERSION)

        def runner(argv: Sequence[str], **kwargs: Any) -> Tuple[int, str]:
            # gh reports the version floor (read once, before P-A), and gh release verify-asset passes;
            # nothing else is run when it does.
            if list(argv[1:2]) == ["--version"]:
                return 0, f"gh version {floor} (2026-01-01)\n"
            return (0, "") if list(argv[1:3]) == ["release", "verify-asset"] else (1, "")

        def which(name: str) -> Any:
            return None if name == "gh" and not gh_installed else f"/usr/bin/{name}"

        sources = provenance.Sources(repo=provenance.DEFAULT_REPO, tag=self.TAG, use_gh=use_gh)
        _, attempts = provenance.establish(
            self.data,
            self.identity,
            Path("jwicket.py"),
            sources,
            runner=runner,
            fetcher=Record(),
            which=which,
        )
        return [
            f"Provenance {a.source}: {a.outcome} ({a.detail})".replace(self.TAG, "<tag>") for a in attempts
        ]

    def test_the_cli_prints_each_attempt_in_this_format(self) -> None:
        source = (ROOT / "tools" / "jwicket_install" / "cli.py").read_text(encoding="utf-8")
        self.assertIn('f"Provenance {attempt.source}: {attempt.outcome} ({attempt.detail})"', source)

    def test_with_gh_only_p_a_is_printed(self) -> None:
        self.assertEqual(self.printed(use_gh=True), ["Provenance P-A: passed (gh release verify-asset <tag>)"])

    def test_without_gh_p_a_is_skipped_and_p_c_passes(self) -> None:
        self.assertEqual(
            self.printed(use_gh=False),
            [
                "Provenance P-A: skipped (gh is not installed (or --no-gh))",
                "Provenance P-C: passed (docs/releases/<tag>.sha256sums on main)",
            ],
        )

    def test_every_quoted_provenance_line_is_one_the_installer_prints(self) -> None:
        printable = set(self.printed(use_gh=True)) | set(self.printed(use_gh=False))
        quoted = [span for span in inline_code(text(PLAN)) if span.startswith("Provenance ")]
        self.assertTrue(quoted)
        self.assertEqual([span for span in quoted if span not in printable], [])

    def test_without_gh_installed_the_same_lines_are_printed(self) -> None:
        # The M3 image has no gh: the installer finds none on PATH and prints what --no-gh prints.
        self.assertEqual(self.printed(use_gh=True, gh_installed=False), self.printed(use_gh=False))

    def test_step_three_expects_what_the_image_prints(self) -> None:
        three = [span for span in inline_code(plan_steps()["3"]) if span.startswith("Provenance ")]
        self.assertEqual(three, self.printed(use_gh=True, gh_installed=False))


class AlphaExitTemplateTests(unittest.TestCase):
    def template(self) -> str:
        return text(TEMPLATE)

    def test_has_every_section(self) -> None:
        found = set(sections(self.template(), 2))
        expected = {
            "Pinned to",
            "Asset digests",
            "Platform and tested state",
            "Access and authentication profile",
            "Testers",
            "Evidence",
            "Known limitations",
            "Exclusions",
            "Owner's decision",
        }
        self.assertEqual(sorted(expected - found), [])

    def test_pins_tag_commit_and_payload(self) -> None:
        rows = {row[0]: row[1] for row in table_rows(sections(self.template(), 2)["Pinned to"])}
        for field in ("Tag", "Commit", "Payload SHA-256", "Release record"):
            self.assertIn(field, rows)

    def test_lists_every_asset_digest(self) -> None:
        rows = [row[0] for row in table_rows(sections(self.template(), 2)["Asset digests"])]
        for name in ("jwicket.py", "jwicket-install-op.py", "requirements-install.txt", "SHA256SUMS"):
            self.assertIn(f"`{name}`", rows)
        self.assertTrue(any("jwicket_install-" in row and ".whl" in row for row in rows))

    def test_masks_the_serial(self) -> None:
        rows = {row[0]: row[1] for row in table_rows(sections(self.template(), 2)["Platform and tested state"])}
        self.assertIn("Masked", rows["Serial"])
        for field in ("Platform", "Junos release", "Tested state"):
            self.assertIn(field, rows)

    def test_names_the_access_profile_and_testers(self) -> None:
        rows = {row[0]: row[1] for row in table_rows(sections(self.template(), 2)["Access and authentication profile"])}
        for field in ("Access", "Certificate", "Sign-in backend", "Restricted operator"):
            self.assertIn(field, rows)
        self.assertIn("Named by the owner", sections(self.template(), 2)["Testers"])

    def test_excludes_ha_writes_releases_topologies_and_trust_profiles(self) -> None:
        body = sections(self.template(), 2)["Exclusions"]
        for item in ("HA", "Writes", "Other releases", "Other topologies", "Other trust profiles"):
            self.assertIn(f"- **{item}:**", body)

    def test_has_a_dated_decision_line_in_the_owners_words(self) -> None:
        body = sections(self.template(), 2)["Owner's decision"]
        self.assertIn("`<YYYY-MM-DD>`, in the owner's words", body)

    def test_says_it_passes_no_gate_or_matrix_cell(self) -> None:
        flat = " ".join(self.template().split())
        self.assertIn("This record passes no gate and marks no gate or qualification matrix cell as passed.", flat)
        self.assertIn("owner-verified", flat)

    def test_no_result_is_called_certified(self) -> None:
        for path in (PLAN, TEMPLATE):
            flat = " ".join(text(path).split())
            for match in CERTIFIED.finditer(flat):
                start = max(flat.rfind(". ", 0, match.start()), flat.rfind("| ", 0, match.start()), 0)
                with self.subTest(path=path.name, at=match.start()):
                    self.assertRegex(flat[start : match.start()], NEGATION, "only 'not' or 'never' certified")


class AlphaExitRecordTests(unittest.TestCase):
    """A record copied from the template passes what ``tools/release_record.py alpha-exit`` checks before
    it copies the record's known limitations, unchanged, into the release notes (Spec 006 section 11.6)."""

    TAG = "v0.1.0.dev7"
    COMMIT = "89abcdef" * 5
    RECORD = f"docs/releases/{TAG}.alpha-exit.md"
    DEVICE_RECORD = "docs/evidence/2026-12-10-srx4100-alpha-exit/README.md"
    VALUES: ClassVar[Dict[str, str]] = {
        "<tag>": TAG, "<version>": TAG[1:], "<platform>": "srx4100", "<date>": "2026-12-10"
    }

    def filled(self) -> str:
        """The template as a copy would be: its note deleted, every placeholder replaced."""
        record = "\n".join(line for line in text(TEMPLATE).splitlines() if not line.startswith(">")) + "\n"
        for placeholder, value in self.VALUES.items():
            record = record.replace(placeholder, value)
        count = 1
        while count:  # a placeholder may hold another: the inner one goes first
            record, count = PLACEHOLDER.subn("filled", record)
        return record

    def test_every_placeholder_is_filled(self) -> None:
        self.assertNotIn("<", self.filled())

    def test_a_filled_copy_passes_record_limitations(self) -> None:
        module = release_record()
        limitations = module.record_limitations(self.filled(), self.TAG, self.RECORD)
        self.assertIn(BLOB + self.DEVICE_RECORD, limitations, "the limitations link the device record")
        self.assertIn("J-Web", limitations)
        notes = "\n".join([module.NOTES_TITLE.format(tag=self.TAG), "", module.ALPHA_EXIT_SLOT, ""])
        updated = module.alpha_exit_notes(
            notes, tag=self.TAG, repo="robertsonc/jwicket", commit=self.COMMIT, path=self.RECORD,
            limitations=limitations,
        )
        self.assertNotIn(module.ALPHA_EXIT_SLOT, updated)
        self.assertIn(limitations, updated)

    def test_the_unfilled_section_is_one_item_per_line_with_absolute_links(self) -> None:
        module = release_record()
        body = sections(text(TEMPLATE), 2)["Known limitations"]
        module.check_no_relative_links(body, "the template's known limitations")
        module.check_unwrapped(body, "the template's known limitations")

    def test_the_known_limitations_links_resolve_here(self) -> None:
        checked = 0
        for line in sections(text(TEMPLATE), 2)["Known limitations"].splitlines():
            for target in inline_targets(line):
                self.assertTrue(target.startswith(BLOB), target)
                path, _, anchor = target[len(BLOB) :].partition("#")
                if "<" in path:  # the device record, named once the run has a date
                    continue
                checked += 1
                with self.subTest(target=target):
                    self.assertTrue((ROOT / path).is_file())
                    if anchor:
                        self.assertIn(anchor, anchors(ROOT / path))
        self.assertGreaterEqual(checked, 6)

    def test_the_known_limitations_name_the_cookie_gap(self) -> None:
        body = " ".join(sections(text(TEMPLATE), 2)["Known limitations"].split())
        self.assertIn("architecture, gap 8", body)
        self.assertIn("J-Web on the same management address", body)

    def test_step_seven_runs_alpha_exit_with_arguments_it_accepts(self) -> None:
        body = plan_steps()["7"]
        commands = [command_words(line) for line in fenced_lines(body)]
        runs = [words[2:] for words in commands if words[:2] == ["python3", "tools/release_record.py"]]
        self.assertEqual(len(runs), 1, "step 7 runs release_record.py once")
        args = release_record().parse_args(runs[0])
        self.assertEqual(args.command, "alpha-exit")
        self.assertEqual(args.record, "docs/releases/<tag>.alpha-exit.md")
        # Spec 006 section 11.6: that an immutable release's notes stay editable is inferred.
        self.assertIn("can still be edited is **inferred**", " ".join(body.split()))


class AlphaExitLinkTests(unittest.TestCase):
    def test_release_records_readme_links_both(self) -> None:
        targets = [t for line in text(RELEASES_README).splitlines() for t in inline_targets(line)]
        self.assertIn("alpha-exit-template.md", targets)
        self.assertIn("../test-plans/srx4100-alpha-exit.md", targets)

    def test_plan_and_template_link_each_other(self) -> None:
        self.assertIn("../releases/alpha-exit-template.md", inline_targets(" ".join(text(PLAN).split())))
        self.assertIn("../test-plans/srx4100-alpha-exit.md", inline_targets(" ".join(text(TEMPLATE).split())))

    def test_security_says_an_alpha_candidate_is_unsupported_and_lab_only(self) -> None:
        table = sections(text(SECURITY), 2)["Supported versions"]
        rows = [row for row in table_rows(table) if "Alpha Exit" in row[0]]
        self.assertEqual(len(rows), 1, "one supported-versions row for an alpha candidate")
        version, supported = rows[0][0], rows[0][1]
        self.assertTrue(supported.startswith("**No.**"))
        self.assertIn("Unsupported and lab only", supported)
        self.assertIn("docs/test-plans/srx4100-alpha-exit.md", inline_targets(version))
        self.assertIn("docs/releases/alpha-exit-template.md", inline_targets(version))


if __name__ == "__main__":
    unittest.main()
