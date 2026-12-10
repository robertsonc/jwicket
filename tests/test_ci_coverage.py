"""Coverage reporting in CI and the coverage settings (WS-25; governance 2.6: CI is the only check in the interim).

ci.yml's ``coverage`` job runs the browser-module tests under Node's coverage instrumentation and writes
the per-file table to the step summary. It reports and sets no floor: instrumentation slows the code,
so the tests that hold a time budget can fail there, and the ``js`` job's run is the test result. The
step fails only when Node gives no coverage report; the checks below run its script against a stand-in
``node`` to hold that. The job is CI-only (Spec 006 section 11.3), and no job in ci.yml keeps a cache.

Python coverage is not measured in CI yet: coverage is not pinned by hash in requirements-dev.txt.
pyproject.toml already holds its settings for ``make coverage``: branches, ``src/jwicket`` and ``tools``,
a floor no lower than the one recorded, and device-only exclusions by pattern, each with its reason
and each matching exactly one line of code. ``make coverage-js`` runs the job's Node command.

The structural checks parse the YAML with PyYAML and skip or fail without it, as
tests/test_workflows.py's do.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from test_release_gates import make_recipe
from test_workflows import CI, RELEASE, REPO, load_workflow, needs_of, read, run_blocks, step_named, steps, uses_of

PYPROJECT = REPO / "pyproject.toml"
MAKEFILE = REPO / "Makefile"
# The floor recorded in pyproject.toml on 2026-12-09 (86.1% measured). It may rise, never fall.
RECORDED_FLOOR = 86
NODE_COVERAGE = "--experimental-test-coverage --test-coverage-include='src/jwicket/static/**'"
JS_FILES = "tests/js/*.test.mjs"
# What Node's tap reporter prints after the tests, in the form Node 23.7 gives (shortened).
COVERAGE_TABLE = """# start of coverage report
# -----------------------------------------------------------------
# file        | line % | branch % | funcs % | uncovered lines
# -----------------------------------------------------------------
# src         |        |          |         |
#  api.js     |  62.48 |    57.48 |   52.63 | 87-98 104-106
#  brand.js   | 100.00 |   100.00 |  100.00 |
# -----------------------------------------------------------------
# all files   |  81.24 |    78.74 |   76.32 |
# -----------------------------------------------------------------
# end of coverage report
"""


def toml_section(text: str, name: str) -> str:
    """The body of ``[name]`` in a TOML file: up to the next table header. Enough for pyproject.toml's
    plain keys; Python 3.7 has no tomllib."""
    match = re.search(rf"(?ms)^\[{re.escape(name)}\]\n(.*?)(?=^\[|\Z)", text)
    if match is None:
        raise AssertionError(f"pyproject.toml has no [{name}] table")
    return match.group(1)


def exclusions(report: str) -> List[Tuple[str, List[str]]]:
    """``(pattern, comment lines above it)`` for every string of ``exclude_also``."""
    block = re.search(r"(?ms)^exclude_also = \[\n(.*?)^\]", report)
    if block is None:
        raise AssertionError("[tool.coverage.report] has no exclude_also list")
    found: List[Tuple[str, List[str]]] = []
    comments: List[str] = []
    for line in block.group(1).splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            comments.append(stripped)
        elif stripped:
            value = re.fullmatch(r'("(?:[^"\\]|\\.)*"),', stripped)
            if value is None:
                raise AssertionError(f"exclude_also entry is not one basic string per line: {stripped!r}")
            found.append((json.loads(value.group(1)), comments))
            comments = []
    return found


def coverage_script() -> str:
    """The run: script of ci.yml that runs Node's coverage, found without PyYAML."""
    scripts = [script for _, script in run_blocks(read(CI)) if "--experimental-test-coverage" in script]
    if len(scripts) != 1:
        raise AssertionError(f"ci.yml should run Node's coverage in one step, not {len(scripts)}")
    return scripts[0]


class TextChecks(unittest.TestCase):
    """Run without PyYAML."""

    def test_no_ci_job_keeps_a_cache(self) -> None:
        # The lint job's pip cache is gone: requirements-dev.txt has no hashes, so nothing would check
        # the bytes a restored cache supplied. setup-node's own cache is off by package-manager-cache.
        text = read(CI)
        self.assertNotRegex(text, r"(?m)^\s*(cache|cache-dependency-path):")
        self.assertNotIn("actions/cache", text)

    def test_coverage_settings_measure_branches_of_the_daemon_and_the_tools(self) -> None:
        run = toml_section(read(PYPROJECT), "tool.coverage.run")
        self.assertRegex(run, r"(?m)^branch = true$")
        self.assertRegex(run, r'(?m)^source = \["src/jwicket", "tools"\]$')

    def test_the_floor_is_not_below_the_recorded_one(self) -> None:
        report = toml_section(read(PYPROJECT), "tool.coverage.report")
        floor = re.search(r"(?m)^fail_under = (\d+(?:\.\d+)?)$", report)
        self.assertIsNotNone(floor, "[tool.coverage.report] sets no fail_under")
        assert floor is not None
        self.assertGreaterEqual(float(floor.group(1)), RECORDED_FLOOR)

    def test_each_exclusion_has_a_reason_and_matches_one_line_of_code(self) -> None:
        # Device-only code is excluded here, not by pragmas; an exclusion that matched more, or nothing,
        # would hide code nobody chose to hide, or outlive the code it was written for.
        report = toml_section(read(PYPROJECT), "tool.coverage.report")
        found = exclusions(report)
        self.assertTrue(found)
        sources = [p for base in ("src/jwicket", "tools") for p in sorted((REPO / base).rglob("*.py"))]
        for pattern, comments in found:
            with self.subTest(pattern=pattern):
                self.assertGreaterEqual(len(" ".join(comments).split()), 12, "say why no test machine runs it")
                regex = re.compile(pattern)
                hits = [
                    f"{path.relative_to(REPO)}:{number}"
                    for path in sources
                    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
                    if regex.search(line)
                ]
                self.assertEqual(len(hits), 1, hits)

    def test_make_coverage_uses_the_settings_and_make_coverage_js_the_jobs_command(self) -> None:
        self.assertEqual(
            make_recipe("coverage"),
            ["PYTHONPATH=src $(COVERAGE) run -m unittest discover -s tests", "$(COVERAGE) report"],
        )
        self.assertIn("COVERAGE ?= $(PYTHON) -m coverage", read(MAKEFILE).splitlines())
        recipe = make_recipe("coverage-js")
        self.assertEqual(recipe, [f"-$(NODE) --test {NODE_COVERAGE} {JS_FILES}"])
        script = " ".join(coverage_script().split())
        self.assertIn(f"node --test {NODE_COVERAGE} \\ --test-reporter=tap {JS_FILES}", script)

    def test_make_coverage_data_is_ignored_by_git(self) -> None:
        self.assertIn(".coverage", read(REPO / ".gitignore").splitlines())


@unittest.skipIf(shutil.which("bash") is None, "the step's script needs bash")
class CoverageStepScriptTests(unittest.TestCase):
    """ci.yml's coverage script, run by bash as Actions runs it, against a stand-in ``node``."""

    def run_step(self, tap: str, code: int) -> Tuple[int, str, Optional[str]]:
        """Exit status, output, and the step summary (None when the script wrote none)."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bindir = root / "bin"
            bindir.mkdir()
            (root / "tap").write_text(tap, encoding="utf-8")
            node = bindir / "node"
            node.write_text(
                "#!/bin/sh\n"
                'if [ "$1" = "--version" ]; then echo v22.0.0; exit 0; fi\n'
                f'cat "{root / "tap"}"\n'
                f"exit {code}\n",
                encoding="utf-8",
            )
            node.chmod(0o755)
            summary = root / "summary.md"
            env: Dict[str, str] = dict(os.environ)
            env.update(
                PATH=f"{bindir}{os.pathsep}{env.get('PATH', '')}",
                RUNNER_TEMP=str(root),
                GITHUB_STEP_SUMMARY=str(summary),
            )
            proc = subprocess.run(  # noqa: S603 - fixed argument list, no shell, the workflow's own script
                ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", coverage_script()],  # noqa: S607
                cwd=str(REPO),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=60,
                check=False,
            )
            written = summary.read_text(encoding="utf-8") if summary.exists() else None
            return proc.returncode, proc.stdout, written

    def test_a_report_goes_to_the_summary_without_the_uncovered_lines(self) -> None:
        code, output, summary = self.run_step("TAP version 13\nok 1 - a\n" + COVERAGE_TABLE + "# fail 0\n", 0)
        self.assertEqual(code, 0, output)
        self.assertIn("87-98 104-106", output)  # the log keeps the full table
        assert summary is not None
        self.assertIn("### Browser-module coverage (Node v22.0.0, reporting only)", summary)
        self.assertIn("all files   |  81.24 |    78.74 |   76.32 \n", summary)
        self.assertNotIn("uncovered lines", summary)
        self.assertNotIn("87-98", summary)
        self.assertNotIn("failed tests", summary)

    def test_failed_tests_under_instrumentation_are_reported_not_fatal(self) -> None:
        tap = "TAP version 13\nnot ok 1 - a time budget\n" + COVERAGE_TABLE + "# fail 1\n"
        code, output, summary = self.run_step(tap, 1)
        self.assertEqual(code, 0, output)
        assert summary is not None
        self.assertIn("the run exited 1 (failed tests: 1)", summary)
        self.assertIn("the js job's run is the test result", summary)

    def test_no_coverage_report_fails_the_step(self) -> None:
        for code in (0, 1):
            with self.subTest(exit=code):
                status, output, summary = self.run_step("TAP version 13\nnot ok 1 - a\n# fail 1\n", code)
                self.assertEqual(status, 1, output)
                self.assertIn(f"::error::node --test gave no coverage report (exit {code})", output)
                self.assertIsNone(summary)


class CoverageJobTests(unittest.TestCase):
    """Parse the workflows (PyYAML)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.ci = load_workflow(CI)["jobs"]
        cls.release = load_workflow(RELEASE)["jobs"]

    def test_the_job_reports_with_the_js_jobs_node_and_no_more_rights(self) -> None:
        job = self.ci["coverage"]
        self.assertEqual(job["runs-on"], "ubuntu-24.04")
        self.assertNotIn("permissions", job)  # the workflow's contents: read
        self.assertLessEqual(job["timeout-minutes"], 15)
        node = uses_of(job, "actions/setup-node")[0]["with"]
        self.assertEqual(node["node-version"], uses_of(self.ci["js"], "actions/setup-node")[0]["with"]["node-version"])
        self.assertIs(node["package-manager-cache"], False)
        step = step_named(job, "coverage table")
        self.assertNotIn("continue-on-error", step)
        self.assertNotIn("if", step)
        self.assertEqual(" ".join(step["run"].split()), " ".join(coverage_script().split()))
        self.assertIn('>> "$GITHUB_STEP_SUMMARY"', step["run"])

    def test_coverage_blocks_nothing_and_is_not_a_release_gate(self) -> None:
        self.assertEqual(needs_of(self.ci["coverage"]), ())
        for name, job in self.ci.items():
            with self.subTest(job=name):
                self.assertNotIn("coverage", needs_of(job))
        self.assertNotIn("coverage", self.release)

    def test_no_setup_action_in_ci_keeps_a_cache(self) -> None:
        for name, job in self.ci.items():
            for step in uses_of(job, "actions/setup-python") + uses_of(job, "actions/setup-node"):
                with self.subTest(job=name, uses=step["uses"]):
                    self.assertFalse({"cache", "cache-dependency-path"} & set(step.get("with") or {}))
            for step in steps(job):
                self.assertNotIn("actions/cache", str(step.get("uses", "")))


if __name__ == "__main__":
    unittest.main()
