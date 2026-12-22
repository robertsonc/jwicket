"""tools/pr_issue_check.py: a pull request says which issues it closes (CONTRIBUTING.md)."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Tuple
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import pr_issue_check  # noqa: E402

TEMPLATE = REPO / ".github" / "pull_request_template.md"


class NamesIssueTests(unittest.TestCase):
    def test_accepted(self) -> None:
        for text in (
            "Fixes #12",
            "Text before.\r\n\r\nFixes #12, fixes #15\r\n",
            "- Closes: #7",
            "This resolves #3.",
            "FIXED #4",
            "Refs #170: the lab run is left.",
            "No issue",
            "## Issues\n\nNo issue. Requested directly by the owner.",
            "- No issue: a typo",
            "No issue - a typo",
            "No issue \u2014 a typo",
            "```\ncode\n```\nFixes #9",
            "<!-- note -->Fixes #9",
        ):
            with self.subTest(text=text):
                self.assertTrue(pr_issue_check.names_issue(text))

    def test_refused(self) -> None:
        for text in (
            "",
            "Follow-up to #184 and #151.",
            "Fixes the parser.",
            "Fixes #N",
            "Fixes #0",
            "Prefixes #12",
            "No issues found in testing",
            "No issue was found in testing",
            "There is no issue",
            "<!-- Fixes #12 -->",
            "<!-- never closed\nFixes #12",
            "Write `Fixes #12` here",
            "```\nFixes #12\n```",
            "~~~\nNo issue\n",
        ):
            with self.subTest(text=text):
                self.assertFalse(pr_issue_check.names_issue(text))

    def test_the_unfilled_template_is_refused_and_a_filled_one_passes(self) -> None:
        template = TEMPLATE.read_text(encoding="utf-8")
        self.assertFalse(pr_issue_check.names_issue(template))
        self.assertEqual(template.count("## Issues\n"), 1)
        for line in ("Fixes #12", "Refs #12", "No issue"):
            with self.subTest(line=line):
                self.assertTrue(pr_issue_check.names_issue(template.replace("## Issues\n", f"## Issues\n\n{line}\n")))


class MainTests(unittest.TestCase):
    def run_main(self, event: Any) -> Tuple[int, str]:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "event.json"
            path.write_text(event if isinstance(event, str) else json.dumps(event), encoding="utf-8")
            return self.call({"GITHUB_EVENT_PATH": str(path)})

    def call(self, environ: Any) -> Tuple[int, str]:
        out = io.StringIO()
        with mock.patch.object(pr_issue_check.logging, "basicConfig"), contextlib.redirect_stdout(out):
            return pr_issue_check.main(environ), out.getvalue()

    def test_exit_status(self) -> None:
        self.assertEqual(self.run_main({"pull_request": {"body": "Fixes #1"}})[0], 0)
        for body in ("Something else", None):
            with self.subTest(body=body):
                status, out = self.run_main({"pull_request": {"body": body}})
                self.assertEqual(status, 1)
                self.assertTrue(out.startswith("::error "))
                self.assertEqual(out.count("\n"), 1)  # an annotation is one line

    def test_the_description_is_never_printed(self) -> None:
        # A line that starts with "::" would be a command to the runner.
        self.assertNotIn("add-mask", self.run_main({"pull_request": {"body": "::add-mask::x"}})[1])

    def test_a_bad_event_is_an_error_not_a_pass(self) -> None:
        for event in ("not json", [], {}, {"pull_request": {}}, {"pull_request": {"body": 5}}):
            with self.subTest(event=event), self.assertLogs("jwicket.pr_issue_check", "ERROR"):
                self.assertEqual(self.run_main(event)[0], 2)
        for environ in ({}, {"GITHUB_EVENT_PATH": "/nonexistent/event.json"}):
            with self.subTest(environ=environ), self.assertLogs("jwicket.pr_issue_check", "ERROR"):
                self.assertEqual(self.call(environ)[0], 2)


if __name__ == "__main__":
    unittest.main()
