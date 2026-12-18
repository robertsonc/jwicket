"""CHANGELOG.md in the release notes, the standing known limitations, and the Alpha Exit step (Spec 006 11.6).

``tools/release_record.py notes`` fills ``@@CHANGES@@`` with the tag's CHANGELOG.md section and refuses
notes that could say something false about the release: a missing or empty section, a previous release
that is not the newest record in docs/releases/, or a hand-written "What changed since" that names
another release. ``alpha-exit`` prepares, after publication, the notes with the Alpha Exit record's link
and its known limitations; it reads the record with git through a fake runner here and never runs gh.
Nothing in this module touches the network or a device.
"""

from __future__ import annotations

import hashlib
import importlib
import io
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import ModuleType
from typing import List, Optional, Sequence
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
TOOLS = REPO / "tools"
GOOD_SHA = "0123456789abcdef0123456789abcdef01234567"
RECORD_SHA = "89abcdef0123456789abcdef0123456789abcdef"
REPO_NAME = "example-owner/jwicket"


def _load(name: str) -> ModuleType:
    if str(TOOLS) not in sys.path:
        sys.path.append(str(TOOLS))
    return importlib.import_module(name)


release_check = _load("release_check")
release_record = _load("release_record")

VERSION = "0.1.0.dev7"
TAG = f"v{VERSION}"

MINI_TEMPLATE = "\n".join(
    [
        "# J-Wicket @@TAG@@: LAB ONLY, pre-release, unsupported",
        "",
        "Source commit: `@@COMMIT@@`",
        "",
        "## What changed since @@PREVIOUS_TAG@@",
        "",
        "@@CHANGES@@",
        "",
        "## Known limitations",
        "",
        "- A standing limitation.",
        "",
        release_record.ALPHA_EXIT_SLOT,
        "",
        "```",
        "@@SHA256SUMS@@",
        "```",
        "",
    ]
)

SECTION_DEV7 = """### Changed

- **A change.** Described in plain words, with a path: `docs/install.md`.

### Known limitations

- A limitation of this release only."""


def changelog(*sections: str) -> str:
    return "# Changelog\n\nIntro text, not rendered.\n\n" + "\n\n".join(sections) + "\n"


def dev7_changelog(body: str = SECTION_DEV7) -> str:
    return changelog(
        "## Unreleased\n\n### Changed\n\n- Later work.\n\n### Known limitations\n\n- None yet.",
        f"## {TAG} (2026-12-10)\n\n{body}",
        "## v0.1.0.dev6 (2026-12-07)\n\n### Changed\n\n- Older.\n\n### Known limitations\n\n- Older.",
    )


def fake_bundle(version: str, commit: str) -> bytes:
    """Only the header lines release_record.bundle_header reads; no code."""
    return (
        '"""J-Wicket bundle (test stand-in)\n\n'
        f"jwicket version: {version}\n"
        f"source ref:      {commit}\n"
        f"payload sha256:  {'ab' * 32}\n"
        '"""\n'
    ).encode("ascii")


class NotesFixture(unittest.TestCase):
    """A dist directory, and a docs/releases stand-in with records up to v0.1.0.dev6."""

    version = VERSION

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="jwicket-changelog-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.records = self.tmp / "releases"
        self.records.mkdir()
        for dev in (3, 4, 5, 6):
            (self.records / f"v0.1.0.dev{dev}.sha256sums").write_text("x\n", encoding="ascii")
        (self.records / "README.md").write_text("not a record\n", encoding="ascii")
        self.dist = self.tmp / "dist"
        self.dist.mkdir()
        files = {
            "jwicket.py": fake_bundle(self.version, GOOD_SHA),
            "jwicket-install-op.py": b"op",
            f"jwicket_install-{self.version}-py3-none-any.whl": b"wheel",
            "requirements-install.txt": b"req\n",
        }
        lines = []
        for name, data in files.items():
            (self.dist / name).write_bytes(data)
            lines.append(f"{hashlib.sha256(data).hexdigest()}  {name}\n")
        (self.dist / "SHA256SUMS").write_text("".join(lines), encoding="ascii")

    def render(self, template: str = MINI_TEMPLATE, text: Optional[str] = None, tag: Optional[str] = None) -> str:
        assets = release_record.load_assets(self.dist, self.version)
        return release_record.render_notes(
            template,
            assets,
            tag=tag or f"v{self.version}",
            commit=GOOD_SHA,
            repo=REPO_NAME,
            constants={},
            changelog=dev7_changelog() if text is None else text,
            record_dir=self.records,
        )


class ReleaseNotesChangelogTests(NotesFixture):
    def test_the_section_renders_verbatim_under_the_previous_record(self) -> None:
        notes = self.render()
        self.assertIn("## What changed since v0.1.0.dev6\n\n" + SECTION_DEV7 + "\n\n## Known limitations", notes)
        self.assertNotIn("Intro text", notes)
        self.assertNotIn("Later work", notes)  # Unreleased is never copied
        self.assertNotIn("@@", notes)

    def test_a_version_with_no_section_fails(self) -> None:
        text = changelog("## v0.1.0.dev6\n\n### Changed\n\n- Older.\n\n### Known limitations\n\n- Older.")
        with self.assertRaisesRegex(release_record.RecordError, r"no '## v0\.1\.0\.dev7' section"):
            self.render(text=text)
        unreleased = changelog("## Unreleased\n\n" + SECTION_DEV7, "## v0.1.0.dev6\n\n" + SECTION_DEV7)
        with self.assertRaises(release_record.RecordError):
            self.render(text=unreleased)

    def test_an_empty_part_fails(self) -> None:
        cases = {
            "no Changed": "### Known limitations\n\n- One.",
            "empty Changed": "### Changed\n\n\n### Known limitations\n\n- One.",
            "no Known limitations": "### Changed\n\n- One.",
            "blank Known limitations": "### Changed\n\n- One.\n\n### Known limitations\n\n   \n",
            "empty section": "",
        }
        for label, body in cases.items():
            with self.subTest(label), self.assertRaises(release_record.RecordError):
                self.render(text=dev7_changelog(body))

    def test_stale_prior_version_text_fails(self) -> None:
        stale = MINI_TEMPLATE.replace(
            "## What changed since @@PREVIOUS_TAG@@", "## What changed since v0.1.0.dev5"
        )
        with self.assertRaisesRegex(release_record.RecordError, r"What changed since v0\.1\.0\.dev5"):
            self.render(template=stale)
        extra = MINI_TEMPLATE.replace(
            "## Known limitations", "What changed since `v0.1.0.dev4`:\n\n## Known limitations"
        )
        with self.assertRaises(release_record.RecordError):
            self.render(template=extra)
        in_section = SECTION_DEV7.replace("- **A change.**", "- What changed since v0.1.0.dev3: **a change.**")
        with self.assertRaises(release_record.RecordError):
            self.render(text=dev7_changelog(in_section))
        # Split over lines, as hard-wrapped text is, or by more than one space, it is still found.
        for spaced in ("What changed\nsince v0.1.0.dev5", "What\nchanged since v0.1.0.dev5",
                       "what  changed\tsince\n`v0.1.0.dev5`"):
            with self.subTest(spaced=spaced):
                with self.assertRaisesRegex(release_record.RecordError, r"since v0\.1\.0\.dev5"):
                    release_record.check_what_changed(spaced, "v0.1.0.dev6")
                wrapped = MINI_TEMPLATE.replace("## Known limitations", spaced + "\n\n## Known limitations")
                with self.assertRaises(release_record.RecordError):
                    self.render(template=wrapped)
        # Naming the previous record is what the heading does, so it is not stale.
        same = MINI_TEMPLATE.replace("## Known limitations", "What changed since v0.1.0.dev6.\n\n## Known limitations")
        self.assertIn("What changed since v0.1.0.dev6.", self.render(template=same))

    def test_the_previous_release_must_be_recorded_on_this_commit(self) -> None:
        (self.records / "v0.1.0.dev6.sha256sums").unlink()
        with self.assertRaisesRegex(release_record.RecordError, r"newest release record before it is .*dev5"):
            self.render()
        skipped = changelog(
            f"## {TAG}\n\n{SECTION_DEV7}",
            "## v0.1.0.dev5\n\n### Changed\n\n- Older.\n\n### Known limitations\n\n- Older.",
        )
        self.assertIn("What changed since v0.1.0.dev5", self.render(text=skipped))

    def test_records_are_ordered_as_releases_not_as_strings(self) -> None:
        for name in ("v0.1.0.dev10.sha256sums", "v0.1.0.dev9.sha256sums", "notes.txt"):
            (self.records / name).write_text("x\n", encoding="ascii")
        self.assertEqual(release_record.previous_record("v0.1.0.dev11", self.records), "v0.1.0.dev10")
        self.assertEqual(release_record.previous_record("v0.1.0.dev10", self.records), "v0.1.0.dev9")
        self.assertEqual(release_record.previous_record(TAG, self.records), "v0.1.0.dev6")
        with self.assertRaises(release_record.RecordError):
            release_record.previous_record("v0.1.0.dev3", self.records)

    def test_relative_links_and_placeholders_in_a_section_fail(self) -> None:
        for bad in ("[the guide](docs/install.md)", "[here](#known-limitations)", "[x](http://example.org/)",
                    "@@TAG@@", "a\r\nb"):
            body = SECTION_DEV7.replace("`docs/install.md`", bad)
            with self.subTest(bad=bad), self.assertRaises(release_record.RecordError):
                self.render(text=dev7_changelog(body))
        absolute = SECTION_DEV7.replace("`docs/install.md`", "[the guide](https://example.org/install)")
        self.assertIn("(https://example.org/install)", self.render(text=dev7_changelog(absolute)))

    def test_a_fresh_unreleased_passes_until_it_has_text(self) -> None:
        older = f"## {TAG} (2026-12-10)\n\n{SECTION_DEV7}"
        # What the version bump leaves: a new Unreleased with nothing, or only the part headings, in it.
        for fresh in ("## Unreleased", "## Unreleased\n\n### Changed\n\n### Known limitations\n"):
            with self.subTest(fresh=fresh):
                text = changelog(fresh, older)
                self.assertIsNone(release_record.unreleased_section(text))
                self.assertIn(SECTION_DEV7, self.render(text=text + "\n## v0.1.0.dev6\n\n" + SECTION_DEV7 + "\n"))
        self.assertIsNone(release_record.unreleased_section(changelog(older)))
        # With text it is checked as the next tag's section will be, and the message names Unreleased.
        named = r"the Unreleased section of CHANGELOG\.md"
        for partial in ("### Changed\n\n- A change.", "- A line before any part.", "### Known limitations\n\n- One."):
            with self.subTest(partial=partial), self.assertRaisesRegex(release_record.RecordError, named):
                release_record.unreleased_section(changelog("## Unreleased\n\n" + partial, older))
        linked = "## Unreleased\n\n" + SECTION_DEV7.replace("`docs/install.md`", "[the guide](docs/install.md)")
        with self.assertRaisesRegex(release_record.RecordError, r"Unreleased"):
            release_record.unreleased_section(changelog(linked, older))
        self.assertEqual(release_record.unreleased_section(changelog("## Unreleased\n\n" + SECTION_DEV7)), SECTION_DEV7)

    def test_a_wrapped_paragraph_or_list_item_fails(self) -> None:
        # The section is copied unchanged, so a hard wrap would show as a line break mid-sentence.
        wrapped = {
            "list item": SECTION_DEV7.replace("in plain words, with", "in plain words,\n  with"),
            "list item, no indent": SECTION_DEV7.replace("in plain words, with", "in plain words,\nwith"),
            "paragraph": SECTION_DEV7.replace("- **A change.**", "**The daemon:** a change\nover two lines."),
            "bold label carried on": SECTION_DEV7.replace("- **A change.**", "Before,\n**A change.**"),
        }
        for label, body in wrapped.items():
            with self.subTest(label), self.assertRaisesRegex(release_record.RecordError, r"on one line"):
                self.render(text=dev7_changelog(body))
        # Separate blocks on consecutive lines are not wraps: list items, a heading then text, code, a table.
        unwrapped = (
            "### Changed\n"
            "**The daemon:**\n\n"
            "- One.\n"
            "- Two.\n"
            "  - Two, nested.\n"
            "1. Numbered.\n\n"
            "```\n"
            "make test\n"
            "python3 tools/bundle.py --out dist/jwicket.py\n"
            "```\n"
            "After the code.\n"
            "~~~\n"
            "two lines\n"
            "of code\n"
            "~~~\n\n"
            "| A | B |\n"
            "| --- | --- |\n\n"
            "### Known limitations\n"
            "- One."
        )
        self.assertIn(unwrapped, self.render(text=dev7_changelog(unwrapped)))

    def test_stray_and_repeated_headings_fail(self) -> None:
        stray = dev7_changelog().replace("## v0.1.0.dev6 (2026-12-07)", "## Notes\n\n## v0.1.0.dev6")
        repeated = dev7_changelog() + f"\n## {TAG}\n\n{SECTION_DEV7}\n"
        for label, text in (("stray", stray), ("repeated", repeated)):
            with self.subTest(label), self.assertRaises(release_record.RecordError):
                self.render(text=text)

    def test_the_template_needs_its_slots(self) -> None:
        cases = {
            "no CHANGES": MINI_TEMPLATE.replace("@@CHANGES@@", ""),
            "two CHANGES": MINI_TEMPLATE.replace("@@CHANGES@@", "@@CHANGES@@\n\n@@CHANGES@@"),
            "no limitations block": MINI_TEMPLATE.replace("## Known limitations", "## Limitations"),
            "no Alpha Exit line": MINI_TEMPLATE.replace(release_record.ALPHA_EXIT_SLOT, ""),
            "Alpha Exit line inline": MINI_TEMPLATE.replace(
                release_record.ALPHA_EXIT_SLOT, "Note: " + release_record.ALPHA_EXIT_SLOT
            ),
            "another title": MINI_TEMPLATE.replace("LAB ONLY, pre-release", "pre-release"),
            "a wrapped line": MINI_TEMPLATE.replace("Source commit: `@@COMMIT@@`", "Source\ncommit: `@@COMMIT@@`"),
        }
        for label, template in cases.items():
            with self.subTest(label), self.assertRaises(release_record.RecordError):
                self.render(template=template)

    def test_the_cli_reads_the_changelog_and_record_dir_it_is_given(self) -> None:
        template = self.tmp / "template.md"
        template.write_text(MINI_TEMPLATE, encoding="utf-8")
        log = self.tmp / "CHANGELOG.md"
        log.write_text(dev7_changelog(), encoding="utf-8")
        out = self.tmp / "RELEASE-NOTES.md"
        plan = mock.Mock(**{name: f"text of {name}" for name in release_record.PLAN_CONSTANTS})
        argv = ["notes", "--dist", str(self.dist), "--tag", TAG, "--commit", GOOD_SHA, "--repo", REPO_NAME,
                "--template", str(template), "--changelog", str(log), "--record-dir", str(self.records),
                "--out", str(out)]
        with mock.patch.object(release_record, "load_plan", return_value=plan), mock.patch.object(
            release_record, "m4_unit_lines", return_value=[]
        ), mock.patch.object(release_record, "check_template_constants"), redirect_stdout(io.StringIO()):
            self.assertEqual(release_record.main(argv), 0)
        self.assertIn(SECTION_DEV7, out.read_text(encoding="utf-8"))
        log.write_text(changelog("## Unreleased\n\n" + SECTION_DEV7), encoding="utf-8")
        with mock.patch.object(release_record, "load_plan", return_value=plan), mock.patch.object(
            release_record, "m4_unit_lines", return_value=[]
        ), mock.patch.object(release_record, "check_template_constants"), self.assertLogs(
            "jwicket.release_record", "ERROR"
        ):
            self.assertEqual(release_record.main(argv), 1)


class RepositoryChangelogTests(unittest.TestCase):
    """The CHANGELOG.md and template in this checkout, as the release workflow will read them."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.text = release_record.DEFAULT_CHANGELOG.read_text(encoding="utf-8")
        cls.template = release_record.DEFAULT_TEMPLATE.read_text(encoding="utf-8")
        cls.version = release_check.read_init_version(REPO / "src" / "jwicket" / "__init__.py")

    def test_every_published_release_has_a_checked_section(self) -> None:
        sections = release_record.changelog_sections(self.text)
        records = sorted(
            (p.name[: -len(".sha256sums")] for p in release_record.DEFAULT_RECORD_DIR.glob("v*.sha256sums")),
            key=release_record.tag_key,
        )
        self.assertIn("v0.1.0.dev2", sections)  # published, though it has no record
        for tag in [*records, f"v{self.version}"]:
            with self.subTest(tag=tag):
                release_record.changelog_section(self.text, tag)
        self.assertNotIn("v0.1.0.dev1", sections)  # a draft, never published

    def test_sections_run_newest_first_after_unreleased(self) -> None:
        names = list(release_record.changelog_sections(self.text))
        tags = [name for name in names if name != release_record.CHANGELOG_UNRELEASED]
        self.assertEqual(tags, sorted(tags, key=release_record.tag_key, reverse=True))
        if release_record.CHANGELOG_UNRELEASED in names:
            self.assertEqual(names[0], release_record.CHANGELOG_UNRELEASED)
            # Unreleased becomes the next tag's section: once it has text it is held to the same rules.
            release_record.unreleased_section(self.text)

    def test_the_current_version_renders_from_this_checkout(self) -> None:
        tag = f"v{self.version}"
        values = release_record.changelog_values(self.text, tag, release_record.DEFAULT_RECORD_DIR)
        self.assertEqual(values["CHANGES"], release_record.changelog_section(self.text, tag))
        self.assertEqual(values["PREVIOUS_TAG"], release_record.previous_record(tag, release_record.DEFAULT_RECORD_DIR))
        release_record.check_template_slots(self.template)
        self.assertNotRegex(self.template, r"(?i)what\s+changed\s+since\s+`?v[0-9]")  # never hand-written again

    def test_the_templates_links_at_the_commit_name_files_in_this_checkout(self) -> None:
        # The notes link records at the tagged commit, so each must exist at that commit: this checkout.
        # A link to the tag's own release record is left out: that record reaches main after publication.
        paths = re.findall(r"\]\(https://github\.com/@@REPO@@/blob/(?:@@COMMIT@@|main)/([^)#\s]+)", self.template)
        self.assertIn("docs/evidence/2026-12-08-vsrx-dev6-browser-polling/README.md", paths)
        for path in paths:
            if "@@TAG@@" in path:
                continue
            with self.subTest(path=path):
                self.assertTrue((REPO / path).is_file(), path)

    def test_the_template_carries_the_standing_limitations(self) -> None:
        block = self.template[self.template.index("\n## Known limitations\n") : self.template.index("\n## Assets\n")]
        for fragment in (
            "Gate G1 has not passed",
            "Q-SEC-01",
            "Owner-verified, never certified",
            "R-17",
            "super-user-class account",
            "`set system scripts language python3`",
            "self-signed",
            "SHA-256 fingerprint",
            "D25",
            "`HA unknown`",
            "Multinode HA",
            "gap 3",
            "Only M1 and M3 have run on a device",
            release_record.ALPHA_EXIT_SLOT,
        ):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, block)

    def test_the_standing_limitations_match_the_code(self) -> None:
        if str(REPO / "src") not in sys.path:
            sys.path.insert(0, str(REPO / "src"))
        from jwicket import pressure, settings
        from jwicket.junos import sessions

        cap = sessions.MAX_UNFILTERED
        self.assertIn(f"at most {cap} match the request (`MAX_UNFILTERED` is {cap}, governance D25)", self.template)
        self.assertIn(f"limits lists to {pressure.P12_ELEVATED_CAP} matches", self.template)
        self.assertIn(f"at most {pressure.P14_FILTERED_CAP} matches per node", self.template)
        per_source = settings.AuthSettings().login_failures_per_source_per_min
        self.assertIn(f"({per_source} a minute by default)", self.template)
        try:
            plan = release_record.load_plan()
        except release_record.RecordError as exc:
            self.skipTest(f"jwicket_install.plan is not importable here: {exc}")
        self.assertIn("(M1) and its container (M3) have run on a device", plan.DEVICE_STATUS)
        self.assertIn(plan.DEVICE_STATUS, self.template)


class GitRunner:
    """Answers the two git reads of alpha-exit; anything else fails the test."""

    def __init__(self, record: bytes, on_main: bool = True) -> None:
        self.record = record
        self.on_main = on_main
        self.calls: List[List[str]] = []

    def __call__(self, argv: Sequence[str], timeout: int, stdin: Optional[bytes]) -> subprocess.CompletedProcess[bytes]:
        args = list(argv)
        self.calls.append(args)
        assert timeout > 0 and stdin is None
        assert args[0] == "/fake/bin/git" and args[1:3] == ["-C", str(release_record.REPO_ROOT)], args
        if args[3:5] == ["merge-base", "--is-ancestor"]:
            return subprocess.CompletedProcess(args, 0 if self.on_main else 1, b"", b"")
        if args[3] == "show":
            return subprocess.CompletedProcess(args, 0, self.record, b"")
        raise AssertionError(f"unexpected command {args}")


RECORD_PATH = "docs/evidence/2026-12-20-srx4100-alpha-exit/README.md"
LIMITATIONS = "- Restricted operators see `HA unknown` on this device.\n- Measured on one SRX4100 only."
RECORD = f"""# Alpha Exit record: {TAG} on a lab SRX4100

The candidate is `{TAG}`.

## Results

Not copied.

## Known limitations

{LIMITATIONS}

## Decision

Not copied either.
"""


@mock.patch.object(release_record.shutil, "which", lambda name: f"/fake/bin/{name}")
class AlphaExitTests(NotesFixture):
    def published(self) -> str:
        return self.render()

    def test_the_line_becomes_the_records_link_and_limitations(self) -> None:
        notes = self.published()
        runner = GitRunner(RECORD.encode("utf-8"))
        record = release_record.alpha_exit_record(RECORD_SHA, RECORD_PATH, runner)
        limitations = release_record.record_limitations(record, TAG, RECORD_PATH)
        self.assertEqual(limitations, LIMITATIONS)
        updated = release_record.alpha_exit_notes(
            notes, tag=TAG, repo=REPO_NAME, commit=RECORD_SHA, path=RECORD_PATH, limitations=limitations
        )
        self.assertNotIn(release_record.ALPHA_EXIT_SLOT, updated)
        self.assertIn(f"(https://github.com/{REPO_NAME}/blob/{RECORD_SHA}/{RECORD_PATH})", updated)
        self.assertIn(LIMITATIONS, updated)
        self.assertNotIn("Not copied", updated)
        self.assertIn("marks no gate or matrix cell passed", updated)
        before, after = notes.split(release_record.ALPHA_EXIT_SLOT)
        self.assertTrue(updated.startswith(before) and updated.endswith(after))
        self.assertEqual(
            runner.calls,
            [
                ["/fake/bin/git", "-C", str(release_record.REPO_ROOT), "merge-base", "--is-ancestor", RECORD_SHA,
                 "origin/main"],
                ["/fake/bin/git", "-C", str(release_record.REPO_ROOT), "show", f"{RECORD_SHA}:{RECORD_PATH}"],
            ],
        )
        with self.assertRaisesRegex(release_record.RecordError, "updated already"):
            release_record.alpha_exit_notes(
                updated, tag=TAG, repo=REPO_NAME, commit=RECORD_SHA, path=RECORD_PATH, limitations=limitations
            )

    def test_crlf_notes_from_github_are_accepted(self) -> None:
        notes = self.published().replace("\n", "\r\n")
        updated = release_record.alpha_exit_notes(
            notes, tag=TAG, repo=REPO_NAME, commit=RECORD_SHA, path=RECORD_PATH, limitations=LIMITATIONS
        )
        self.assertIn(LIMITATIONS, updated)

    def test_notes_of_another_tag_are_refused(self) -> None:
        notes = self.published()
        with self.assertRaisesRegex(release_record.RecordError, "not those of v0.1.0.dev8"):
            release_record.alpha_exit_notes(
                notes, tag="v0.1.0.dev8", repo=REPO_NAME, commit=RECORD_SHA, path=RECORD_PATH, limitations="x"
            )

    def test_a_record_not_on_main_or_not_for_this_tag_is_refused(self) -> None:
        with self.assertRaisesRegex(release_record.RecordError, "not on origin/main"):
            release_record.alpha_exit_record(RECORD_SHA, RECORD_PATH, GitRunner(RECORD.encode(), on_main=False))
        other = RECORD.replace(TAG, "v0.1.0.dev70")
        with self.assertRaisesRegex(release_record.RecordError, "does not name"):
            release_record.record_limitations(other, TAG, RECORD_PATH)
        for label, text in (
            ("no section", RECORD.replace("## Known limitations", "## Limits")),
            ("empty section", RECORD.replace(LIMITATIONS, "")),
            ("relative link", RECORD.replace("this device", "[this device](../device.md)")),
            ("wrapped", RECORD.replace("`HA unknown` on this device.", "`HA unknown` on\n  this device.")),
        ):
            with self.subTest(label), self.assertRaises(release_record.RecordError):
                release_record.record_limitations(text, TAG, RECORD_PATH)

    def test_bad_paths_and_commits_never_reach_git(self) -> None:
        runner = GitRunner(RECORD.encode())
        for commit, path in (
            (RECORD_SHA, "README.md"),
            (RECORD_SHA, "docs/../SECURITY.md"),
            (RECORD_SHA, "/etc/passwd"),
            (RECORD_SHA, "docs/evidence/record.txt"),
            (RECORD_SHA, "docs/evidence/-rf.md --output=x"),
            ("HEAD", RECORD_PATH),
            (RECORD_SHA[:12], RECORD_PATH),
        ):
            with self.subTest(commit=commit, path=path), self.assertRaises(release_record.RecordError):
                release_record.alpha_exit_record(commit, path, runner)
        self.assertEqual(runner.calls, [])

    def test_the_command_writes_the_file_prints_gh_release_edit_and_runs_no_gh(self) -> None:
        saved = self.tmp / "notes.md"
        saved.write_text(self.published(), encoding="utf-8")
        out = self.tmp / "notes alpha.md"
        runner = GitRunner(RECORD.encode("utf-8"))
        argv = ["alpha-exit", "--tag", TAG, "--repo", REPO_NAME, "--notes", str(saved), "--record", RECORD_PATH,
                "--record-commit", RECORD_SHA, "--out", str(out)]
        printed = io.StringIO()
        with mock.patch.object(release_record, "run_tool", runner), redirect_stdout(printed):
            self.assertEqual(release_record.main(argv), 0)
        self.assertIn(LIMITATIONS, out.read_text(encoding="utf-8"))
        self.assertEqual(out.stat().st_mode & 0o777, 0o644)
        self.assertIn(f"gh release edit {TAG} --repo {REPO_NAME} --notes-file '{out}'", printed.getvalue())
        self.assertIn("Nothing was sent to GitHub", printed.getvalue())
        self.assertTrue(all(call[0] == "/fake/bin/git" for call in runner.calls))
        self.assertEqual(
            release_record.release_edit_command(TAG, REPO_NAME, out),
            ["gh", "release", "edit", TAG, "--repo", REPO_NAME, "--notes-file", str(out)],
        )


if __name__ == "__main__":
    unittest.main()
