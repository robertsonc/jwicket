"""The gh floor and P-B's self-hosted-runner refusal (Spec 006 section 8.9; docs/install.md).

The install guide requires gh 2.93.0 or later (GitHub's token-handling advisory GHSA-8xvp-7hj6-mcj9).
The workstation installer reads ``gh --version`` once and, below the floor or when the version cannot be
read, records P-A and P-B as failed and goes on to P-C and P-D; ``tools/release_record.py record`` and
``fetch`` refuse such a gh before any download. P-B carries ``--deny-self-hosted-runners``, and the docs
show the same command. Every ``gh`` and ``git`` call goes to a recording stand-in: no network, no device.
"""

from __future__ import annotations

import importlib
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any, Dict, List, Optional, Sequence, Tuple
from unittest import mock

import fakes_junos as f

from jwicket_install import provenance

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS = REPO_ROOT / "tools"
TAG = "v0.1.0.dev1"
REPO = "owner/jwicket"
COMMIT = "a1" * 20  # fakes_junos.make_bundle's source ref


def _load(name: str) -> ModuleType:
    if str(TOOLS) not in sys.path:
        sys.path.append(str(TOOLS))
    return importlib.import_module(name)


release_record = _load("release_record")


def gh_says(version: str) -> str:
    return f"gh version {version} (fake)\nhttps://github.com/cli/cli/releases/tag/v{version}\n"


class Runner:
    """Records each argument list. ``gh --version`` answers ``version``; ``answers`` match by prefix."""

    def __init__(self, version: Tuple[int, str], answers: Optional[Dict[str, Tuple[int, str]]] = None) -> None:
        self.version = version
        self.answers = answers or {}
        self.calls: List[List[str]] = []

    def __call__(self, argv: Sequence[str], **kwargs: Any) -> Tuple[int, str]:
        assert isinstance(argv, list) and all(isinstance(a, str) for a in argv), argv
        assert "shell" not in kwargs and isinstance(kwargs.get("timeout"), int) and kwargs["timeout"] > 0
        self.calls.append(list(argv))
        if argv[1:] == ["--version"]:
            return self.version
        for prefix, answer in self.answers.items():
            if " ".join(argv[1:]).startswith(prefix):
                return answer
        return 1, ""


def which(name: str) -> Optional[str]:
    return {"gh": "/usr/bin/gh", "git": "/usr/bin/git"}.get(name)


class StubFetcher(provenance.Fetcher):
    def __init__(self, files: Dict[str, bytes]) -> None:
        super().__init__()
        self.files = files

    def get(self, url: str, limit: int = provenance.MAX_DOWNLOAD_BYTES, *, extra_hosts: Any = frozenset()) -> bytes:
        if url not in self.files:
            raise provenance.ProvenanceError(f"download refused: HTTP 404 for {url}")
        return self.files[url]


class InstallerGhFloorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data = f.make_bundle()
        self.identity = f.bundle_identity(self.data)
        self.path = Path("/tmp/jwicket.py")
        sums = f"{self.identity.file_sha256}  jwicket.py\n".encode("ascii")
        self.record = StubFetcher({provenance.record_url(REPO, TAG): sums})

    def establish(self, runner: Runner, fetcher: Optional[provenance.Fetcher] = None) -> Any:
        return provenance.establish(
            self.data,
            self.identity,
            self.path,
            provenance.Sources(repo=REPO, tag=TAG),
            runner=runner,
            fetcher=fetcher or StubFetcher({}),
            which=which,
        )

    def test_an_old_gh_fails_p_a_and_p_b_and_p_c_still_vouches(self) -> None:
        runner = Runner((0, gh_says("2.89.0")), {f"release verify-asset {TAG}": (0, ""), "attestation": (0, "")})
        prov, attempts = self.establish(runner, self.record)
        self.assertEqual(prov.kind, "release-record")
        self.assertEqual(runner.calls, [["/usr/bin/gh", "--version"]])  # neither verify ran
        failed = [(a.source, a.outcome, a.detail) for a in attempts if a.source in ("P-A", "P-B")]
        self.assertEqual([(s, o) for s, o, _ in failed], [("P-A", "failed"), ("P-B", "failed")])
        for _, _, detail in failed:
            self.assertIn("gh older than 2.93.0", detail)
            self.assertIn("2.89.0", detail)
        self.assertEqual([a.source for a in attempts], ["P-A", "P-B", "P-C"])

    def test_an_unreadable_version_counts_as_too_old(self) -> None:
        for answer in ((1, ""), (0, "gh version DEV\n"), (0, ""), (124, ""), (0, "gh version 2.93\n")):
            with self.subTest(answer=answer):
                runner = Runner(answer, {f"release verify-asset {TAG}": (0, "")})
                prov, attempts = self.establish(runner)
                self.assertEqual(prov.kind, "none")
                self.assertEqual(runner.calls, [["/usr/bin/gh", "--version"]])
                self.assertTrue(all("gh older than 2.93.0" in a.detail for a in attempts if a.source in ("P-A", "P-B")))

    def test_the_version_is_read_once_and_the_floor_admits_p_a(self) -> None:
        for version in ("2.93.0", "2.97.0", "2.100.1", "3.0.0"):
            with self.subTest(version=version):
                runner = Runner((0, gh_says(version)), {f"release verify-asset {TAG}": (0, "")})
                prov, _ = self.establish(runner)
                self.assertEqual(prov.kind, "immutable-release")
                self.assertEqual([c[1:2] for c in runner.calls], [["--version"], ["release"]])

    def test_p_b_denies_self_hosted_runners(self) -> None:
        runner = Runner((0, gh_says("2.97.0")), {"attestation verify": (0, ""), "api repos/": (0, "ahead\n")})
        prov, _ = self.establish(runner)
        self.assertEqual(prov.kind, "attestation")
        attest = [c for c in runner.calls if c[1:3] == ["attestation", "verify"]]
        self.assertEqual(len(attest), 1)
        self.assertEqual(
            attest[0],
            provenance.p_b_argv("/usr/bin/gh", self.path, REPO, TAG, COMMIT),
        )
        self.assertEqual(attest[0][-1], "--deny-self-hosted-runners")
        self.assertEqual(attest[0][attest[0].index("--source-digest") + 1], COMMIT)

    def test_no_gh_is_still_a_skip_and_runs_nothing(self) -> None:
        runner = Runner((0, gh_says("2.97.0")))
        prov, attempts = provenance.establish(
            self.data,
            self.identity,
            self.path,
            provenance.Sources(repo=REPO, tag=TAG, use_gh=False),
            runner=runner,
            fetcher=self.record,
            which=which,
        )
        self.assertEqual(prov.kind, "release-record")
        self.assertEqual(runner.calls, [])
        self.assertIn(("P-A", "skipped"), [(a.source, a.outcome) for a in attempts])

    def test_versions_parse_strictly(self) -> None:
        cases = {
            gh_says("2.93.0"): (2, 93, 0),
            "gh version 2.100.12 (2027-01-01)\n": (2, 100, 12),
            "gh version v2.93.1\n": (2, 93, 1),
            "  gh version 2.93.0\n": (2, 93, 0),
            "gh version 2.93.0-rc.1\n": None,  # a pre-release of the floor may predate the fix: refused
            "gh version 2.930\n": None,
            "gh version DEV\n": None,
            "GitHub CLI 2.93.0\n": None,
            "\nnothing\n": None,
            "": None,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(provenance.parse_gh_version(text), expected)
                self.assertEqual(release_record.parse_gh_version(text), expected)


class VersionOnly:
    """release_record's runner: answers ``gh --version``; anything after it fails the test."""

    def __init__(self, stdout: bytes, status: int = 0) -> None:
        self.stdout = stdout
        self.status = status
        self.calls: List[List[str]] = []

    def __call__(self, argv: Sequence[str], timeout: int, stdin: Optional[bytes]) -> subprocess.CompletedProcess[bytes]:
        assert timeout > 0
        self.calls.append(list(argv))
        if list(argv[1:]) == ["--version"]:
            return subprocess.CompletedProcess(list(argv), self.status, self.stdout, b"")
        raise AssertionError(f"ran {argv} after an old gh")


class ReleaseRecordGhFloorTests(unittest.TestCase):
    def runner(self, stdout: bytes, status: int = 0) -> VersionOnly:
        return VersionOnly(stdout, status)

    @mock.patch.object(release_record.shutil, "which", lambda name: f"/fake/bin/{name}")
    def test_record_and_fetch_refuse_an_old_gh_before_any_download(self) -> None:
        for stdout, status in ((gh_says("2.92.9").encode(), 0), (b"gh version DEV\n", 0), (b"", 1)):
            for verify in ("attestation", "signature", "record"):
                with self.subTest(stdout=stdout, verify=verify), tempfile.TemporaryDirectory() as tmp:
                    run = self.runner(stdout, status)
                    with self.assertRaises(release_record.RecordError) as caught:
                        release_record.fetch_verified(TAG, REPO, Path(tmp), verify=verify, runner=run)
                    self.assertIn("2.93.0", str(caught.exception))
                    self.assertEqual(run.calls, [["/fake/bin/gh", "--version"]])
                    self.assertEqual(list(Path(tmp).iterdir()), [])

    @mock.patch.object(release_record.shutil, "which", lambda name: f"/fake/bin/{name}")
    def test_the_command_exits_1_with_an_old_gh(self) -> None:
        run = self.runner(gh_says("2.89.0").encode())
        with mock.patch.object(release_record, "run_tool", run), self.assertLogs(
            "jwicket.release_record", "ERROR"
        ) as logs:
            self.assertEqual(release_record.main(["record", "--tag", TAG, "--repo", REPO]), 1)
        self.assertIn("gh older than 2.93.0 (2.89.0)", logs.output[0])
        self.assertEqual(run.calls, [["/fake/bin/gh", "--version"]])

    @mock.patch.object(release_record.shutil, "which", lambda name: f"/fake/bin/{name}")
    def test_the_floor_itself_passes(self) -> None:
        self.assertEqual(release_record.check_gh_version(self.runner(gh_says("2.93.0").encode())), (2, 93, 0))


class FloorAndCommandInTheDocsTests(unittest.TestCase):
    """Docs, template and code say the same floor and the same P-B command."""

    def read(self, relative: str) -> str:
        return (REPO_ROOT / relative).read_text(encoding="utf-8")

    def test_one_floor_everywhere(self) -> None:
        self.assertEqual(provenance.GH_MIN_VERSION, release_record.GH_MIN_VERSION)
        floor = ".".join(str(part) for part in provenance.GH_MIN_VERSION)
        self.assertIn(f"use an up-to-date version, at least {floor}.", self.read("docs/install.md"))
        self.assertIn(f"use `gh` {floor} or later", self.read(".github/release-notes-lab-only.md"))
        self.assertIn(f"P-A and P-B need `gh` {floor} or later", self.read("docs/specs/006-installation.md"))

    def test_the_p_b_command_in_the_docs_is_the_installers(self) -> None:
        def shown(repo: str, tag: str) -> str:
            return " ".join(provenance.p_b_argv("gh", Path("<file>"), repo, tag, "<commit>"))

        self.assertIn(f"`{shown('@@REPO@@', '@@TAG@@')}`", self.read(".github/release-notes-lab-only.md"))
        self.assertIn(f"`{shown('<owner>/<repo>', '<tag>')}`", self.read("docs/install.md"))
        self.assertIn(f"`{shown('<owner>/<repo>', '<tag>')}`", self.read("docs/specs/006-installation.md"))

    def test_every_release_job_runs_on_a_github_hosted_runner(self) -> None:
        """--deny-self-hosted-runners holds only while the attest job runs on a GitHub-hosted runner."""
        workflow = self.read(".github/workflows/release.yml")
        self.assertNotIn("self-hosted", workflow)
        runners = re.findall(r"^\s*runs-on:\s*(\S.*?)\s*$", workflow, re.MULTILINE)
        self.assertGreaterEqual(len(runners), 6)
        oses = re.findall(r"^\s*-?\s*os:\s*\[?\s*(\S+?)\s*\]?\s*$", workflow, re.MULTILINE)
        self.assertTrue(oses)
        for value in [*runners, *oses]:
            with self.subTest(value=value):
                self.assertTrue(value == "${{ matrix.os }}" or re.match(r"^ubuntu-[0-9]{2}\.04$", value), value)


if __name__ == "__main__":
    unittest.main()
