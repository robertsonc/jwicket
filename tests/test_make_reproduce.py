"""``make reproduce`` takes an interpreter as a command or a path, and compares every build (issue #147).

The target's recipe runs for real, in a temporary tree that holds a copy of the Makefile, stub build
tools and a stub ``git``. The stubs write a few bytes for each asset and record which interpreter ran
them, so a run takes a fraction of a second and needs no repository, no network and no second Python
version. The interpreters are real virtual environments, whose executables are all named ``python``.
The real build tools are run by CI's ``reproduce`` job and by the owner before a release.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
import venv
from pathlib import Path
from typing import Dict, List

REPO = Path(__file__).resolve().parent.parent
MAKE = shutil.which("make")
ASSETS = ["jwicket.py", "jwicket-install-op.py", "jwicket_install-9.9-py3-none-any.whl", "requirements-install.txt"]

# What each stub tool does: write its asset, and log the environment that ran it and the asset's path.
# DIFFER names the one environment whose assets get other bytes.
STUB_COMMON = """\
import json, os, sys

def write(path):
    prefix = os.path.realpath(sys.prefix)
    with open(path, "w") as handle:
        handle.write("other" if prefix == os.environ.get("DIFFER") else "same")
    with open(os.environ["BUILD_LOG"], "a") as handle:
        handle.write(json.dumps([prefix, path]) + "\\n")

def option(name):
    return sys.argv[sys.argv.index(name) + 1]
"""
STUBS = {
    "src/jwicket/__init__.py": '__version__ = "9.9"\n',
    "tools/stub.py": STUB_COMMON,
    "tools/bundle.py": 'import stub\nstub.write(stub.option("--out"))\n',
    "tools/jwicket_install/__init__.py": "",
    "tools/jwicket_install/build_op.py": 'import stub\nstub.write(stub.option("--out"))\n',
    "tools/build_wheel.py": 'import stub\nstub.write(stub.option("--out") + "/jwicket_install-9.9-py3-none-any.whl")\n',
    "requirements-install.txt": "# none\n",
}
STUB_GIT = '#!/bin/sh\ncase "$1" in rev-parse) echo 0123abcd ;; *) echo 1700000000 ;; esac\n'


@unittest.skipUnless(MAKE and shutil.which("sha256sum"), "make reproduce needs make and sha256sum")
class MakeReproduceTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="jw-reproduce-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.tree = self.root / "tree"
        for name, text in STUBS.items():
            path = self.tree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        shutil.copy(str(REPO / "Makefile"), str(self.tree / "Makefile"))
        commands = self.root / "commands"
        commands.mkdir()
        (commands / "git").write_text(STUB_GIT, encoding="utf-8")
        (commands / "git").chmod(0o755)
        self.venvs: Dict[str, Path] = {}
        for name in ("one", "two"):
            self.venvs[name] = self.root / name
            venv.EnvBuilder(symlinks=True, with_pip=False).create(str(self.venvs[name]))
        self.log = self.root / "builds.log"
        # Not the variables of a `make test` that runs this test; a bare `python` is environment one's.
        self.env = {key: value for key, value in os.environ.items() if not key.startswith(("MAKE", "MFLAGS", "PYTHON"))}
        self.env.update(
            PATH=os.pathsep.join([str(self.venvs["one"] / "bin"), str(commands), self.env["PATH"]]),
            BUILD_LOG=str(self.log),
            PYTHONDONTWRITEBYTECODE="1",
        )

    def python(self, name: str) -> str:
        return str(self.venvs[name] / "bin" / "python")

    def reproduce(self, *pythons: str, **env: str) -> subprocess.CompletedProcess[str]:
        assert MAKE is not None
        return subprocess.run(  # noqa: S603 - a fixed argv, no shell
            [MAKE, "reproduce", "PYTHONS=" + " ".join(pythons)],
            cwd=str(self.tree),
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=120,
        )

    def assert_reproduced(self, pythons: List[str], prefixes: List[str]) -> None:
        """Each of ``pythons`` built the four assets once, in its own directory, and all were compared."""
        before = set(self.root.rglob("*"))
        result = self.reproduce(*pythons)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(before - set(self.root.rglob("*")), set(), "make reproduce deleted something")

        (run,) = (self.tree / "build").iterdir()
        outs = [run / str(index) for index in range(1, len(pythons) + 1)]
        self.assertEqual(sorted(run.iterdir()), outs)
        for out in outs:
            self.assertEqual(sorted(p.name for p in out.iterdir()), sorted([*ASSETS, "SHA256SUMS"]))
            sums = (out / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
            self.assertEqual([line.split()[1] for line in sums], ASSETS)

        # The environment that ran each tool, and the directory it built into.
        builds = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        expected = [
            [str(self.venvs[prefix]), str((out / asset).relative_to(self.tree))]
            for prefix, out in zip(prefixes, outs)
            for asset in ASSETS[:3]
        ]
        self.assertEqual(builds, expected)

        relative = run.relative_to(self.tree)
        lines = result.stdout.splitlines()
        self.assertEqual(
            lines[: len(pythons)],
            [f"reproduce: {python} ok ({relative}/{index})" for index, python in enumerate(pythons, 1)],
        )
        self.assertEqual(lines[-1], f"reproduce: all equal ({relative})")

    def test_a_bare_name(self) -> None:
        self.assert_reproduced(["python"], ["one"])

    def test_an_absolute_path(self) -> None:
        self.assert_reproduced([self.python("two")], ["two"])

    def test_a_bare_name_and_an_absolute_path(self) -> None:
        self.assert_reproduced(["python", self.python("two")], ["one", "two"])

    def test_two_virtual_environments_whose_executables_are_both_python(self) -> None:
        self.assert_reproduced([self.python("one"), self.python("two")], ["one", "two"])

    def test_a_relative_path_stays_out_of_the_build_directory_name(self) -> None:
        self.assert_reproduced(["../one/bin/python", "../two/bin/python"], ["one", "two"])

    def test_a_difference_names_both_interpreters_and_keeps_both_builds(self) -> None:
        one, two = self.python("one"), self.python("two")
        result = self.reproduce(one, two, DIFFER=str(self.venvs["two"]))
        self.assertNotEqual(result.returncode, 0)
        (run,) = (self.tree / "build").iterdir()
        relative = run.relative_to(self.tree)
        self.assertIn(f"reproduce: {two} ({relative}/2) differs from {one} ({relative}/1)\n", result.stderr)
        self.assertNotIn("all equal", result.stdout)
        for out in (run / "1", run / "2"):
            self.assertTrue((out / "SHA256SUMS").is_file())

    def test_a_path_with_a_space_fails_and_deletes_nothing(self) -> None:
        # PYTHONS is a list separated by spaces: the documented limit is a failure, never a false pass.
        spaced = self.root / "with space"
        spaced.symlink_to(self.venvs["one"], target_is_directory=True)
        before = set(self.root.rglob("*"))
        result = self.reproduce(str(spaced / "bin" / "python"))
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("all equal", result.stdout)
        self.assertEqual(before - set(self.root.rglob("*")), set())


if __name__ == "__main__":
    unittest.main()
