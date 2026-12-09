"""The installer's test fakes keep the interfaces they stand in for (governance R-11).

tools/jwicket_install/transport.py declares what the executor needs from a session as four interfaces:
``Clock``, ``Netconf``, ``Ssh`` and ``Connector``. The executor's tests run against fakes of them
(tests/fakes_junos.py, and the op script's clock in tests/fakes_onbox.py); production runs the real
adapters. A fake that drifted from its interface would let a test pass on calls the real adapter
does not take.

Two checks hold them together. mypy, in CI's lint job, checks the fakes structurally: pyproject.toml
puts the fake modules in its run, and their harnesses pass each fake where its interface is expected.
These tests run wherever the unit tests do, Python 3.7 included, where the interfaces are plain
classes (transport.py): every method an interface declares exists on each fake and on the production
class, with the same parameter names, kinds and defaults. Parameter types are left to mypy.
"""

from __future__ import annotations

import inspect
import re
import unittest
from pathlib import Path
from typing import Any, List, Tuple

import fakes_junos
import fakes_onbox
import install_support  # noqa: F401 - puts tools/ on sys.path

from jwicket_install import transport

REPO = Path(__file__).resolve().parent.parent
# Each interface, then the classes that stand in for it: the fakes first, the production class last.
IMPLEMENTATIONS: Tuple[Tuple[type, Tuple[type, ...]], ...] = (
    (transport.Clock, (fakes_junos.FakeClock, fakes_onbox.FakeClock, transport.SystemClock)),
    (transport.Netconf, (fakes_junos.FakeNetconf, transport.PyezNetconf)),
    (transport.Ssh, (fakes_junos.FakeSsh, transport.OwnSsh)),
    (transport.Connector, (fakes_junos.FakeConnector, transport.RealConnector)),
)
# The modules mypy must check for its part of this (pyproject.toml, [tool.mypy] files).
TYPED_TEST_MODULES = ("tests/fakes_junos.py", "tests/fakes_onbox.py", "tests/install_support.py", "tests/helpers.py")


def declared_methods(interface: type) -> List[str]:
    """The public methods an interface class declares itself."""
    return sorted(
        name for name, value in vars(interface).items() if not name.startswith("_") and inspect.isfunction(value)
    )


def shape(function: Any) -> List[Tuple[str, Any, bool]]:
    """``(name, kind, has a default)`` for each parameter: what a call relies on, without the types."""
    parameters = inspect.signature(function).parameters.values()
    return [(p.name, p.kind, p.default is not inspect.Parameter.empty) for p in parameters]


class FakeInterfaceTests(unittest.TestCase):
    def test_every_interface_declares_methods(self) -> None:
        for interface, _ in IMPLEMENTATIONS:
            with self.subTest(interface=interface.__name__):
                self.assertTrue(declared_methods(interface))

    def test_each_fake_and_the_production_class_take_the_interfaces_calls(self) -> None:
        for interface, classes in IMPLEMENTATIONS:
            for method in declared_methods(interface):
                expected = shape(vars(interface)[method])
                for cls in classes:
                    where = f"{cls.__module__}.{cls.__qualname__}"
                    with self.subTest(interface=interface.__name__, cls=where, method=method):
                        found = getattr(cls, method, None)
                        self.assertTrue(inspect.isfunction(found), f"{cls.__qualname__} has no method {method}")
                        self.assertEqual(shape(found), expected)

    def test_a_drifted_fake_is_caught(self) -> None:
        class DriftedSsh:
            def put(self, data: bytes, path: str) -> None: ...

        self.assertNotEqual(shape(DriftedSsh.put), shape(transport.Ssh.put))
        self.assertIsNone(getattr(DriftedSsh, "veriexec", None))

    def test_mypy_checks_the_fake_modules(self) -> None:
        # Without this, the structural check mypy makes would end silently if a module left its run.
        text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
        mypy = re.search(r"(?ms)^\[tool\.mypy\]\n(.*?)(?=^\[)", text)
        self.assertIsNotNone(mypy, "pyproject.toml has no [tool.mypy] table")
        assert mypy is not None
        files = re.search(r"(?ms)^files = \[(.*?)\]", mypy.group(1))
        self.assertIsNotNone(files, "[tool.mypy] lists no files")
        assert files is not None
        listed = re.findall(r'"([^"]+)"', files.group(1))
        for module in TYPED_TEST_MODULES:
            with self.subTest(module=module):
                self.assertIn(module, listed)
                self.assertTrue((REPO / module).is_file())
        self.assertRegex(mypy.group(1), r"(?m)^strict = true$")


if __name__ == "__main__":
    unittest.main()
