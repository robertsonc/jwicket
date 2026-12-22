#!/usr/bin/env python3
"""Fail a pull request whose description does not say which issues it closes (CONTRIBUTING.md).

The description must hold at least one of these, outside HTML comments and code:

* a closing keyword and an issue number, such as ``Fixes #12``, for an issue the change finishes;
* ``Refs #12`` for an issue it only advances;
* a line that starts with ``No issue``, followed by nothing or by punctuation (``No issue. Typo.``).

It does not check that the issue exists or that the choice is right: that is for the reviewer.

Usage, in the workflow: ``python3 tools/pr_issue_check.py``. It reads the description from the event
file GitHub names in ``GITHUB_EVENT_PATH``, so the text never reaches a shell. Exit status: 0 the line
is there, 1 it is missing, 2 the event file cannot be read. Standard library only, Python 3.7 or later.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Mapping, Optional

LOG = logging.getLogger("jwicket.pr_issue_check")

EVENT_VARIABLE = "GITHUB_EVENT_PATH"

# Text GitHub does not show, or does not read for keywords. The template's own comments name the keywords.
_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
_FENCE = re.compile(r"^ {0,3}(```|~~~).*?(?:^ {0,3}\1[^\n]*$|\Z)", re.DOTALL | re.MULTILINE)
_INLINE_CODE = re.compile(r"`[^`\n]*`")

# GitHub's nine closing keywords, and Refs.
_KEYWORD = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?|refs):?[ \t]+#[1-9][0-9]*\b", re.IGNORECASE)
_NO_ISSUE = re.compile(r"^[ \t]*(?:[-*][ \t]+)?no issue[ \t]*(?:$|[.,:;(\u2013\u2014-])", re.IGNORECASE | re.MULTILINE)

HELP = (
    'The description names no issue. Add "Fixes #N" for each issue this finishes, "Refs #N" for each it only '
    'advances, or a line "No issue: why there is none". See "Close the issue with the fix" in CONTRIBUTING.md. '
    "Editing the description runs this check again."
)


class EventError(Exception):
    """The event file is missing, unreadable or not a pull request event."""


def visible_text(description: str) -> str:
    """The description without HTML comments, code blocks and inline code."""
    text = description.replace("\r\n", "\n")
    for pattern in (_COMMENT, _FENCE, _INLINE_CODE):
        text = pattern.sub(" ", text)
    return text


def names_issue(description: str) -> bool:
    """Whether the description closes or refers to an issue, or says there is none."""
    text = visible_text(description)
    return bool(_KEYWORD.search(text) or _NO_ISSUE.search(text))


def read_description(environ: Mapping[str, str]) -> str:
    """The pull request's description from GitHub's event file; empty when it has none."""
    name = environ.get(EVENT_VARIABLE)
    if not name:
        raise EventError(f"{EVENT_VARIABLE} is not set: this runs in a pull_request workflow")
    try:
        event = json.loads(Path(name).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise EventError(f"cannot read the event file {name}: {exc}") from exc
    pull_request = event.get("pull_request") if isinstance(event, dict) else None
    if not isinstance(pull_request, dict) or "body" not in pull_request:
        raise EventError(f"the event file {name} is not a pull request event")
    body = pull_request["body"]
    if body is None:  # GitHub sends null for an empty description
        return ""
    if not isinstance(body, str):
        raise EventError(f"the pull request's body in {name} is not text")
    return body


def main(environ: Optional[Mapping[str, str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="pr_issue_check: %(levelname)s %(message)s", stream=sys.stderr)
    try:
        description = read_description(os.environ if environ is None else environ)
    except EventError as exc:
        LOG.error("%s", exc)
        return 2
    if names_issue(description):
        print("ok: the description says which issues this closes or refers to, or that there is none")
        return 0
    print(f"::error title=No issue named::{HELP}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
