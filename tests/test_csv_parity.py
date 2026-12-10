"""The browser's CSV exports neutralise the same leading characters as the server's (SECURITY.md).

The server writes CSV cells through ``api._csv_cell``; Logs and Sessions build their CSV in the
browser through ``format.js`` ``csvCell``, which neutralises exactly ``CSV_FORMULA_LEAD``
(``tests/js/csv.test.mjs`` checks that over every UTF-16 code unit). This test reads that constant
from the shipped file and compares it with what ``_csv_cell`` actually does.
"""

from __future__ import annotations

import ast
import re
import unittest
from typing import Set

from jwicket import api
from jwicket.resources import STATIC_DIR

LEAD = re.compile(r"^export const CSV_FORMULA_LEAD = Object\.freeze\((\[[^\]\n]*\])\);$", re.MULTILINE)


def browser_lead() -> Set[str]:
    found = LEAD.findall((STATIC_DIR / "js" / "format.js").read_text(encoding="utf-8"))
    if len(found) != 1:
        raise AssertionError("format.js must define CSV_FORMULA_LEAD once, as Object.freeze([...]) on one line")
    # The JavaScript array of single-quoted one-character strings is also a Python literal.
    items = ast.literal_eval(found[0])
    if not isinstance(items, list) or not all(isinstance(c, str) and len(c) == 1 for c in items):
        raise AssertionError(f"CSV_FORMULA_LEAD is not a list of characters: {found[0]}")
    return set(items)


def server_lead() -> Set[str]:
    """Every BMP character that ``_csv_cell`` neutralises when a cell starts with it."""
    return {chr(cp) for cp in range(0x10000) if api._csv_cell(chr(cp) + "x") == "'" + chr(cp) + "x"}


class BrowserCsvParityTests(unittest.TestCase):
    def test_server_neutralises_the_documented_characters(self) -> None:
        self.assertEqual(server_lead(), {"=", "+", "-", "@", "\t", "\r"})

    def test_browser_neutralises_what_the_server_does(self) -> None:
        browser = browser_lead()
        server = server_lead()
        self.assertEqual(server - browser, set(), "the browser export must never neutralise less than the server")
        self.assertEqual(browser, server, "keep CSV_FORMULA_LEAD and api._csv_cell in step")


if __name__ == "__main__":
    unittest.main()
