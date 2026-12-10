"""release.yml builds only after the tagged commit passes ci.yml's checks again (Spec 006 section 11.3).

release.yml's ``build`` needs ``test`` and four gate jobs that run the commands of ci.yml's jobs of the
same names: ``lint`` (ruff, mypy), ``js`` (the browser-module tests, then regexvm and query with
modifier groups on), ``install-test`` (the YAML contract tests) and ``install-autospec`` (the
installer's tests against the real PyEZ, paramiko and scp signatures). These checks keep each gate
equal to its ci.yml job, step by step; keep anything that would let ``build`` run after a failed check
(``continue-on-error``, or an ``if:`` on ``build``, on a job it needs or on one of their steps) out of
release.yml; keep every other ci.yml job either matched by a release job or named in Spec 006 section
11.3 with the reason it runs only in ci.yml; keep ``make test-js`` running the js job's commands; and
keep the run with ``--js-regexp-modifiers`` failing, not skipping, where the engine has no modifier
groups. As ``lint`` runs ruff and mypy installed without hashes in the same run as ``build``, they also
keep ``attest`` and ``publish`` checking every file ``build`` uploads against ``build``'s outputs,
``RELEASE-NOTES.md`` included. The structural checks parse the YAML with PyYAML, as
tests/test_workflows.py's do, and skip or fail the same way without it.
"""

from __future__ import annotations

import re
import unittest
from typing import Any, Dict, List, Mapping, Tuple

from test_workflows import CI, RELEASE, REPO, load_workflow, needs_of, read, step_named, steps, uses_of, uses_values

# ci.yml's jobs that release.yml runs again under the same name, each before build.
GATES = ("lint", "js", "install-test", "install-autospec")
# ci.yml's jobs whose checks a release job makes: the release's own test (on 3.7, 3.9 and 3.13; ci.yml
# also runs 3.11), build (the bundle built twice and compared) and rebuild (reproduce's comparison).
MATCHED = {"test": "test", "bundle": "build", "reproduce": "rebuild"}
# ci.yml's jobs that release.yml does not run; Spec 006 section 11.3 gives the reason for each.
CI_ONLY = ("ansible", "actionlint", "container", "coverage")

MAKEFILE = REPO / "Makefile"
SPEC = REPO / "docs" / "specs" / "006-installation.md"
JS_TESTS = REPO / "tests" / "js"
REQUIRE_MODIFIERS = "JWICKET_REQUIRE_REGEXP_MODIFIERS"
# The JS test files with modifier-group tests, and the name each gives its "engine reads (?i:a)" flag.
MODIFIER_FILES = {"regexvm.test.mjs": "MODIFIERS", "query.test.mjs": "modifiers"}
JS_RUN = "node --test tests/js/*.test.mjs"
MODIFIER_RUN = "node --js-regexp-modifiers --test " + " ".join(f"tests/js/{name}" for name in MODIFIER_FILES)

Command = Tuple[str, Tuple[Tuple[str, str], ...], str]


def commands(job: Mapping[str, Any]) -> List[Command]:
    """``(run, env, working-directory)`` of every step that runs a script, in order."""
    found: List[Command] = []
    for step in steps(job):
        if "run" in step:
            env = tuple(sorted((str(k), str(v)) for k, v in (step.get("env") or {}).items()))
            found.append((str(step["run"]), env, str(step.get("working-directory", ""))))
    return found


def tool_versions(job: Mapping[str, Any]) -> Dict[str, str]:
    """The interpreter each setup action asks for: ``{"python": "3.12"}``, ``{"node": "22"}``."""
    versions: Dict[str, str] = {}
    for step in uses_of(job, "actions/setup-python"):
        versions["python"] = str(step["with"]["python-version"])
    for step in uses_of(job, "actions/setup-node"):
        versions["node"] = str(step["with"]["node-version"])
    return versions


def make_recipe(target: str) -> List[str]:
    """The recipe lines of a Makefile target, without their leading tab."""
    lines = read(MAKEFILE).splitlines()
    start = lines.index(f"{target}:") + 1
    recipe = []
    for line in lines[start:]:
        if not line.startswith("\t"):
            break
        recipe.append(line[1:])
    return recipe


def spec_section(heading: str) -> str:
    text = read(SPEC)
    start = text.index(f"\n{heading}")
    end = text.index("\n### ", start + 1)
    return text[start:end]


class TextChecks(unittest.TestCase):
    """Run without PyYAML."""

    def test_every_setup_node_keeps_no_cache(self) -> None:
        for path in (RELEASE, CI):
            text = read(path)
            with self.subTest(workflow=path.name):
                nodes = sum(1 for v in uses_values(text) if v.startswith("actions/setup-node@"))
                self.assertGreater(nodes, 0)
                no_cache = re.findall(r"(?m)^\s*package-manager-cache: false\s*$", text)
                self.assertEqual(len(no_cache), nodes)

    def test_the_modifier_tests_fail_without_modifier_groups_when_required(self) -> None:
        # Every JS test file that probes for modifier groups is in the run with the flag, and fails
        # there, instead of skipping or returning early, on an engine without them.
        probing = sorted(p.name for p in JS_TESTS.glob("*.test.mjs") if "new RegExp('(?i:a)')" in read(p))
        self.assertEqual(probing, sorted(MODIFIER_FILES))
        for name, flag in MODIFIER_FILES.items():
            source = read(JS_TESTS / name)
            with self.subTest(file=name):
                self.assertIn(f"if (process.env.{REQUIRE_MODIFIERS} === '1') {{", source)
                self.assertIn(f"assert.ok({flag}, ", source)
        for path in (RELEASE, CI):
            with self.subTest(workflow=path.name):
                self.assertIn(f'{REQUIRE_MODIFIERS}: "1"', read(path))

    def test_make_test_js_runs_the_js_jobs_commands(self) -> None:
        recipe = [line.replace("$(NODE)", "node") for line in make_recipe("test-js")]
        self.assertEqual(recipe, [JS_RUN, f"{REQUIRE_MODIFIERS}=1 {MODIFIER_RUN}"])
        self.assertIn("NODE ?= node", read(MAKEFILE).splitlines())

    def test_spec_names_every_gate_and_every_ci_only_job_with_its_reason(self) -> None:
        section = spec_section("### 11.3 Jobs")
        for name in GATES:
            with self.subTest(job=name):
                self.assertTrue(f"`{name}`" in section, f"Spec 006 section 11.3 does not name `{name}`")
        for name in CI_ONLY:
            with self.subTest(job=name):
                reason = re.search(rf"(?m)^- `{re.escape(name)}`: (.+)$", section)
                if reason is None:
                    self.fail(f"Spec 006 section 11.3 has no bullet giving the reason `{name}` runs only in ci.yml")
                self.assertGreaterEqual(len(reason.group(1).split()), 6, reason.group(0))

    def test_no_job_or_step_continues_on_error(self) -> None:
        # With continue-on-error a failed gate counts as passed, and build, then publish, would run.
        self.assertNotIn("continue-on-error", read(RELEASE))


class GateTests(unittest.TestCase):
    release: Dict[str, Any]
    ci: Dict[str, Any]

    @classmethod
    def setUpClass(cls) -> None:
        cls.release = load_workflow(RELEASE)["jobs"]
        cls.ci = load_workflow(CI)["jobs"]

    def test_build_waits_for_test_and_every_gate(self) -> None:
        needs = set(needs_of(self.release["build"]))
        self.assertLessEqual({"verify", "test", *GATES}, needs)
        for name in GATES:
            with self.subTest(job=name):
                self.assertEqual(needs_of(self.release[name]), ("verify",))

    def test_nothing_lets_build_run_after_a_failed_check(self) -> None:
        # A job whose needed job failed is skipped unless its if: continues it (always(), !cancelled(),
        # failure()), and a step with if: false makes its job pass without the check. publish then
        # sees only needs.build.result. So build and the jobs it needs have no if: at all, at job or
        # step level, and no job or step anywhere sets continue-on-error.
        for name in ("build", *needs_of(self.release["build"])):
            job = self.release[name]
            with self.subTest(job=name):
                self.assertNotIn("if", job)
                self.assertNotIn("continue-on-error", job)
                for step in steps(job):
                    self.assertNotIn("if", step, step.get("name", step.get("uses")))
        for name, job in self.release.items():
            with self.subTest(job=name):
                self.assertNotIn("continue-on-error", job)
                for step in steps(job):
                    self.assertNotIn("continue-on-error", step, step.get("name", step.get("uses")))

    def test_every_ci_job_is_a_gate_matched_or_named_as_ci_only(self) -> None:
        self.assertEqual(set(self.ci), set(GATES) | set(MATCHED) | set(CI_ONLY))
        for name in GATES + tuple(MATCHED.values()):
            with self.subTest(job=name):
                self.assertIn(name, self.release)
        for name in CI_ONLY:
            with self.subTest(job=name):
                self.assertNotIn(name, self.release)

    def test_each_gate_runs_its_ci_jobs_commands(self) -> None:
        for name in GATES:
            ours, theirs = self.release[name], self.ci[name]
            with self.subTest(job=name):
                self.assertEqual(commands(ours), commands(theirs))
                self.assertEqual(ours.get("env"), theirs.get("env"))
                self.assertEqual(tool_versions(ours), tool_versions(theirs))
                self.assertEqual(ours["runs-on"], theirs["runs-on"])

    def test_the_gates_check_out_the_tagged_commit_and_keep_no_cache(self) -> None:
        for name in GATES:
            job = self.release[name]
            with self.subTest(job=name):
                checkout = uses_of(job, "actions/checkout")
                self.assertEqual(len(checkout), 1)
                self.assertEqual(checkout[0]["with"]["ref"], "${{ github.sha }}")
                self.assertIs(checkout[0]["with"]["persist-credentials"], False)
                for step in uses_of(job, "actions/setup-python") + uses_of(job, "actions/setup-node"):
                    self.assertFalse({"cache", "cache-dependency-path"} & set(step["with"]))
                for step in uses_of(job, "actions/setup-node"):
                    self.assertIs(step["with"]["package-manager-cache"], False)
                self.assertNotIn("outputs", job)  # nothing a gate computes reaches build

    def test_the_js_jobs_run_the_modifier_tests_again_with_modifier_groups_required(self) -> None:
        for workflow, jobs in (("release.yml", self.release), ("ci.yml", self.ci)):
            with self.subTest(workflow=workflow):
                expected = [(JS_RUN, (), ""), (MODIFIER_RUN, ((REQUIRE_MODIFIERS, "1"),), "")]
                self.assertEqual(commands(jobs["js"]), expected)

    def test_the_release_lint_job_is_the_only_install_not_pinned_by_hash(self) -> None:
        # requirements-dev.txt pins ruff and mypy by version only; every other install in release.yml
        # requires hashes. A second unhashed install would need its own review.
        unhashed = []
        for name, job in self.release.items():
            for run, _, _ in commands(job):
                if "pip install" in run and "--require-hashes" not in run:
                    unhashed.append((name, run))
        self.assertEqual(unhashed, [("lint", "python -m pip install -r requirements-dev.txt")])

    def test_attest_and_publish_check_every_uploaded_file_against_build(self) -> None:
        # SHA256SUMS covers the four assets; the notes, which publish posts as the release text, are
        # checked against their own output, which only build's steps write.
        build = self.release["build"]
        upload = uses_of(build, "actions/upload-artifact")[0]["with"]
        self.assertEqual(
            upload["path"].split(),
            [
                "dist/jwicket.py",
                "dist/jwicket-install-op.py",
                "dist/jwicket_install-*.whl",
                "dist/requirements-install.txt",
                "dist/SHA256SUMS",
                "dist/RELEASE-NOTES.md",
            ],
        )
        self.assertEqual(build["outputs"]["notes_sha256"], "${{ steps.notes.outputs.notes_sha256 }}")
        names = [str(s.get("name", s.get("uses", ""))) for s in steps(build)]
        digest = step_named(build, "SHA-256 of the release notes")
        self.assertEqual(digest["id"], "notes")
        self.assertIn("notes_sha256=$(sha256sum dist/RELEASE-NOTES.md | cut -d ' ' -f 1)", digest["run"])
        self.assertIn('echo "notes_sha256=$notes_sha256" >> "$GITHUB_OUTPUT"', digest["run"])
        written = next(i for i, n in enumerate(names) if n.startswith("Release notes from"))
        uploaded = next(i for i, n in enumerate(names) if n.startswith("actions/upload-artifact@"))
        self.assertLess(written, names.index(digest["name"]))
        self.assertLess(names.index(digest["name"]), uploaded)
        for name, check in (("attest", "Check the downloaded assets"), ("publish", "Check the tag and the assets")):
            job = self.release[name]
            with self.subTest(job=name):
                self.assertEqual(job["env"]["EXPECTED_SUMS_SHA256"], "${{ needs.build.outputs.sums_sha256 }}")
                self.assertEqual(job["env"]["EXPECTED_NOTES_SHA256"], "${{ needs.build.outputs.notes_sha256 }}")
                script = step_named(job, check)["run"]
                self.assertIn("sha256sum -c SHA256SUMS", script)
                self.assertIn('if [ "$actual" != "$EXPECTED_SUMS_SHA256" ]; then', script)
                self.assertIn("notes=$(sha256sum RELEASE-NOTES.md | cut -d ' ' -f 1)", script)
                tail = script[script.index('if [ "$notes" != "$EXPECTED_NOTES_SHA256" ]; then') :]
                self.assertEqual(tail.splitlines()[2].strip(), "exit 1")
        # publish reads the notes only in steps after its check
        publish = [str(s.get("name", s.get("uses", ""))) for s in steps(self.release["publish"])]
        checked = next(i for i, n in enumerate(publish) if n.startswith("Check the tag and the assets"))
        for i, step in enumerate(steps(self.release["publish"])):
            if "RELEASE-NOTES.md" in str(step.get("run", "")):
                self.assertGreaterEqual(i, checked, publish[i])


if __name__ == "__main__":
    unittest.main()
