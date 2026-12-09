"""Status text that has to agree with the code and the evidence records.

* Every test a document cites by name (a ``SomethingTests`` class, ``SomethingTests.test_x`` or a
  ``test_x`` function, in backticks) exists under ``tests/``; a table cell that says the tests are
  planned is skipped. SECURITY.md once cited a ``TunnelTests`` class that no longer existed.
* Spec 004's UI table and the browser check of 2026-11-29 (``docs/evidence/2026-11-29-ac-004-20-
  browser-check``): a result the spec quotes is the record's, and no requirement the check
  exercised is still called open.
* The lab pre-release tags in the README's download example and in the container guide's commands
  have a release record in ``docs/releases``, the P-C source the installer reads
  (``tools/jwicket_install/provenance.py``), which the container needs because it has no ``gh``.
* Spec 006's row for the ``publish`` job names only ``gh release`` commands and REST methods that
  ``.github/workflows/release.yml`` uses.

Text checks only: nothing here reads a device or the network. Python 3.7 syntax.
"""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path
from typing import Dict, Iterator, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
SPEC_004 = ROOT / "docs" / "specs" / "004-live-sessions-and-logs.md"
SPEC_006 = ROOT / "docs" / "specs" / "006-installation.md"
BROWSER_CHECK = ROOT / "docs" / "evidence" / "2026-11-29-ac-004-20-browser-check" / "README.md"
RELEASES = ROOT / "docs" / "releases"
RELEASE_WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"

CITED_TEST = re.compile(r"`([A-Z]\w*Tests(?:\.test_\w+)?|test_\w+)`")
PLANNED = re.compile(r"\bplanned\b", re.IGNORECASE)
CELL_SPLIT = re.compile(r"(?<!\\)\|")
UI_ROW = re.compile(r"^\| (UI-004-\d\d) \|")
RESULT_WORDS = ("Pass", "Partial", "Fail", "Unknown", "Not built")
QUOTED_RESULT = re.compile(r"2026-11-29 check: (?:\*\*)?(Pass|Partial|Fail|Unknown|Not built)\b")
OPEN_STATUS = re.compile(r"\bopen\b(?! question)", re.IGNORECASE)
DEV_TAG = re.compile(r"\bv\d+\.\d+\.\d+\.dev\d+\b")
GH_RELEASE = re.compile(r"\bgh release ([a-z][a-z-]*)")
REST_METHOD = re.compile(r"`(GET|POST|PATCH|PUT|DELETE)\b")


def cited_documents() -> List[Path]:
    """The prose that cites tests: top-level guides, the docs tree except dated evidence records
    (which quote the tree as it was on their date) and the deployment guides."""
    docs = [ROOT / "README.md", ROOT / "SECURITY.md", ROOT / "CONTRIBUTING.md"]
    docs += sorted(p for p in (ROOT / "docs").rglob("*.md") if "evidence" not in p.relative_to(ROOT).parts)
    docs += sorted((ROOT / "deploy").rglob("README.md"))
    return [p for p in docs if p.is_file()]


def defined_tests() -> Tuple[Dict[str, Set[str]], Set[str]]:
    """Every class under tests/ with its method names, and every function name."""
    classes: Dict[str, Set[str]] = {}
    functions: Set[str] = set()
    for path in sorted(TESTS.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                methods = {n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
                classes.setdefault(node.name, set()).update(methods)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.add(node.name)
    return classes, functions


def cells(line: str) -> List[str]:
    """A table row's cells (escaped pipes stay inside their cell); any other line is one cell."""
    if not line.startswith("|"):
        return [line]
    return [c.strip() for c in CELL_SPLIT.split(line.strip())[1:-1]]


def ui_rows(path: Path) -> Dict[str, List[str]]:
    rows: Dict[str, List[str]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = UI_ROW.match(line)
        if match:
            rows[match.group(1)] = cells(line)
    return rows


def record_results() -> Dict[str, str]:
    """The browser check's result per requirement (second column, bold removed)."""
    results = {}
    for ident, row in ui_rows(BROWSER_CHECK).items():
        results[ident] = row[1].replace("*", "").strip()
    return results


def fenced_blocks(path: Path) -> Iterator[Tuple[int, str]]:
    inside = False
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.lstrip().startswith("```"):
            inside = not inside
            continue
        if inside:
            yield number, line


class CitedTestNameTests(unittest.TestCase):
    def test_every_cited_test_exists(self) -> None:
        classes, functions = defined_tests()
        missing = []
        seen = 0
        for path in cited_documents():
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                for cell in cells(line):
                    if PLANNED.search(cell):
                        continue
                    for name in CITED_TEST.findall(cell):
                        seen += 1
                        if "." in name:
                            owner, method = name.split(".", 1)
                            found = method in classes.get(owner, set())
                        elif name.endswith("Tests"):
                            found = name in classes
                        else:
                            found = name in functions
                        if not found:
                            missing.append(f"{path.relative_to(ROOT)}:{number}: {name}")
        self.assertGreater(seen, 100, "the documents cite hundreds of tests; is the pattern still right?")
        self.assertEqual(missing, [], "tests cited by name that no module under tests/ defines")

    def test_the_withdrawn_tunnel_refusal_is_cited_where_it_is_tested(self) -> None:
        # SECURITY.md's INV-10 row names the test that refuses --access tunnel (governance D27).
        security = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
        cli_tests = (TESTS / "test_install_cli.py").read_text(encoding="utf-8")
        name = "test_the_withdrawn_lab_token_and_tunnel_stop_before_the_device"
        self.assertIn(f"`{name}`", security)
        self.assertIn(f"def {name}(", cli_tests)
        self.assertNotIn("`TunnelTests`", security)


class BrowserCheckStatusTests(unittest.TestCase):
    def setUp(self) -> None:
        self.spec = ui_rows(SPEC_004)
        self.record = record_results()

    def test_the_record_and_the_spec_list_the_same_requirements(self) -> None:
        self.assertEqual(len(self.record), 29, "the 2026-11-29 check lists 29 requirements")
        self.assertEqual(sorted(self.spec), sorted(self.record))
        unknown = {k: v for k, v in self.record.items() if v not in RESULT_WORDS}
        self.assertEqual(unknown, {}, "results the record uses that this test does not know")

    def test_every_quoted_result_is_the_records(self) -> None:
        quoted = 0
        wrong = []
        for ident, row in self.spec.items():
            match = QUOTED_RESULT.search(row[-1])
            if match is None:
                continue
            quoted += 1
            if match.group(1) != self.record[ident]:
                wrong.append(f"{ident}: spec says {match.group(1)}, record says {self.record[ident]}")
        self.assertGreater(quoted, 10, "Spec 004 quotes the check's result for the rows it updated")
        self.assertEqual(wrong, [])

    def test_no_requirement_the_check_exercised_is_called_open(self) -> None:
        stale = [
            f"{ident}: {row[-1][:80]}"
            for ident, row in self.spec.items()
            if self.record[ident] in ("Pass", "Partial", "Fail") and OPEN_STATUS.search(row[-1])
        ]
        self.assertEqual(stale, [], "the 2026-11-29 browser check saw these in the views")


class ReleaseRecordTests(unittest.TestCase):
    def test_example_tags_have_a_release_record(self) -> None:
        missing = []
        seen = 0
        for path in (ROOT / "README.md", ROOT / "deploy" / "container" / "README.md"):
            for number, line in fenced_blocks(path):
                for tag in DEV_TAG.findall(line):
                    seen += 1
                    if not (RELEASES / f"{tag}.sha256sums").is_file():
                        missing.append(f"{path.relative_to(ROOT)}:{number}: {tag}")
        self.assertGreater(seen, 1, "the README and the container guide name a tag in their commands")
        self.assertEqual(missing, [], "example tags with no docs/releases/<tag>.sha256sums (P-C)")

    def test_provenance_reads_the_record_path_the_guides_name(self) -> None:
        provenance = (ROOT / "tools" / "jwicket_install" / "provenance.py").read_text(encoding="utf-8")
        self.assertIn("docs/releases/{tag}.sha256sums", provenance)


class PublishRowTests(unittest.TestCase):
    def publish_row(self) -> str:
        rows = [line for line in SPEC_006.read_text(encoding="utf-8").splitlines() if line.startswith("| `publish` |")]
        self.assertEqual(len(rows), 1, "Spec 006 section 11.3 has one row for the publish job")
        return rows[0]

    def test_every_gh_release_command_named_is_in_the_workflow(self) -> None:
        workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")
        named = set(GH_RELEASE.findall(self.publish_row()))
        self.assertTrue(named, "the row names gh release verify and verify-asset")
        missing = sorted(verb for verb in named if f"gh release {verb} " not in workflow)
        self.assertEqual(missing, [], "gh release commands Spec 006 names that release.yml does not run")

    def test_every_rest_method_named_is_in_the_workflow(self) -> None:
        workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")
        named = set(REST_METHOD.findall(self.publish_row()))
        self.assertTrue({"POST", "PATCH", "DELETE"} <= named, named)
        missing = sorted(method for method in named if f"--method {method} " not in workflow)
        self.assertEqual(missing, [], "REST methods Spec 006 names that release.yml does not send")


if __name__ == "__main__":
    unittest.main()
