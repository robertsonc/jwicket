"""The op script's veriexec read without a process (Spec 006 section 6.5; SECURITY.md, installer properties).

``op_template.read_veriexec_sysctl`` calls ``sysctlbyname("security.mac.veriexec.state")`` through ``ctypes``
in the op script's own process, where it once ran ``/sbin/sysctl``. These tests drive the reader with a fake
``sysctlbyname`` made with ``ctypes.CFUNCTYPE`` and the prototype the reader declares, so the reader's own
buffer and size handling runs as it would against the C library; they run the executor's fallback to the
typed attestation; and they check by AST that no module the op script embeds starts a process. The AST
checks read the source, so they catch the plain spellings (import statements, ``os.<name>``), not a module
name passed to ``importlib.import_module`` or ``__import__``, or a name built at run time. A passing test
proves nothing about a device: whether an op script may import ``ctypes`` and make the call under veriexec
is unknown (Q-INST-05).
"""

from __future__ import annotations

import ast
import ctypes
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple
from unittest import mock

import fakes_onbox as f
import install_support

from jwicket_install import build_op, op_template, plan, state

PACKAGE = install_support.TOOLS / "jwicket_install"
VALUE = "loaded active enforce"
NAME = op_template.VERIEXEC_SYSCTL.decode("ascii")

# The prototype libc_sysctlbyname declares: int sysctlbyname(const char *, void *, size_t *, const void *,
# size_t).
PROTOTYPE = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_size_t),
    ctypes.c_void_p,
    ctypes.c_size_t,
)

# Modules that start a process, and os functions that do (as tests/test_shipped_code_bans.py bans them for
# the daemon bundle).
PROCESS_MODULES = frozenset({"subprocess", "_posixsubprocess", "pty", "multiprocessing", "asyncio", "concurrent"})
PROCESS_OS_PREFIXES = ("system", "popen", "exec", "spawn", "fork", "posix_spawn")
# Everything op_template may take from ctypes: CDLL, the types of the prototype, the buffer helpers, errno and
# the error ctypes raises for a bad argument (as CTYPES_ATTRIBUTES in tests/test_shipped_code_bans.py does for
# pressure.py). cdll, LoadLibrary, PyDLL and the other loaders are not in it.
OP_CTYPES_ATTRIBUTES = frozenset(
    {
        "ArgumentError",
        "CDLL",
        "POINTER",
        "byref",
        "c_char_p",
        "c_int",
        "c_size_t",
        "c_void_p",
        "create_string_buffer",
        "get_errno",
    }
)


class FakeSysctl:
    """A C-callable ``sysctlbyname``: it copies ``data`` into the caller's buffer as the kernel does, at
    most as many bytes as the caller's size says, sets the size to ``reported`` (by default the bytes
    copied) and returns ``status``. Every call is recorded as (name, the caller's size, new value, its size).
    An exception inside a ctypes callback would be printed and lost, so the callback raises nothing."""

    def __init__(self, data: bytes, status: int = 0, reported: Optional[int] = None) -> None:
        self.data = data
        self.status = status
        self.reported = reported
        self.calls: List[Tuple[bytes, int, Optional[int], int]] = []
        self.function = PROTOTYPE(self._call)  # kept on self: the callback must outlive each call

    def _call(self, name: bytes, oldp: Optional[int], oldlenp: Any, newp: Optional[int], newlen: int) -> int:
        capacity = int(oldlenp[0])
        self.calls.append((name, capacity, newp, newlen))
        copied = min(len(self.data), capacity)
        if copied and oldp is not None:
            ctypes.memmove(oldp, self.data, copied)
        oldlenp[0] = copied if self.reported is None else self.reported
        return self.status

    def read(self) -> Tuple[Optional[str], str]:
        return op_template.read_veriexec_with(self.function)


class ReaderTests(unittest.TestCase):
    """The reader's rules: a fixed name and buffer; refuse a failed call, an oversize reply or anything but
    printable ASCII up to the first NUL; drop the NUL."""

    def test_a_value_is_returned_without_its_nul(self) -> None:
        fake = FakeSysctl(VALUE.encode("ascii") + b"\0")
        self.assertEqual(fake.read(), (VALUE, ""))
        self.assertEqual(state.parse_veriexec(VALUE), VALUE, "the executor accepts the bare value")

    def test_the_call_uses_the_fixed_name_and_buffer_and_sets_nothing(self) -> None:
        fake = FakeSysctl(VALUE.encode("ascii") + b"\0")
        fake.read()
        fake.read()
        self.assertEqual(fake.calls, [(b"security.mac.veriexec.state", 256, None, 0)] * 2)

    def test_the_name_is_the_one_the_attestation_prompt_names(self) -> None:
        self.assertIsInstance(op_template.VERIEXEC_SYSCTL, bytes)
        self.assertEqual(plan.SHELL_VERIEXEC, "sysctl " + NAME)
        self.assertEqual(op_template.VERIEXEC_BUFFER, 256)

    def test_a_value_without_a_nul_is_read_to_the_reported_size(self) -> None:
        self.assertEqual(FakeSysctl(VALUE.encode("ascii")).read(), (VALUE, ""))
        beyond = FakeSysctl(VALUE.encode("ascii") + b" locked\xff", reported=len(VALUE))
        self.assertEqual(beyond.read(), (VALUE, ""), "bytes past the reported size are never read")

    def test_bytes_after_the_first_nul_are_dropped(self) -> None:
        self.assertEqual(FakeSysctl(b"loaded active\0\xff\xfe enforce").read(), ("loaded active", ""))

    def test_a_failed_call_is_refused(self) -> None:
        for status in (-1, 1):
            with self.subTest(status=status):
                text, why = FakeSysctl(VALUE.encode("ascii") + b"\0", status=status).read()
                self.assertIsNone(text)
                self.assertTrue(why.startswith(f"sysctlbyname({NAME}) failed: "), why)

    def test_a_reported_size_beyond_the_buffer_is_refused(self) -> None:
        for reported in (257, 4096, 2**31):
            with self.subTest(reported=reported):
                text, why = FakeSysctl(b"a" * 300, reported=reported).read()
                self.assertIsNone(text)
                self.assertIn(f"reported {reported} bytes, more than its 256-byte buffer", why)

    def test_a_reply_that_fills_the_buffer_exactly_is_read(self) -> None:
        self.assertEqual(FakeSysctl(b"a" * 256).read(), ("a" * 256, ""))

    def test_bytes_that_are_not_printable_ascii_are_refused(self) -> None:
        for data in (
            b"loaded active enf\xc3\xb6rce\0",
            b"loaded \xe2\x80\x8b active\0",
            b"loaded\nactive enforce\0",
            b"loaded\tactive\0",
            b"\x1b[2Jloaded active enforce\0",
            b"loaded\x7f\0",
            b"\xff\0",
        ):
            with self.subTest(data=data):
                text, why = FakeSysctl(data).read()
                self.assertIsNone(text)
                self.assertIn("not printable ASCII", why)

    def test_an_empty_value_is_refused(self) -> None:
        for data in (b"", b"\0", b"\0loaded active enforce"):
            with self.subTest(data=data):
                text, why = FakeSysctl(data).read()
                self.assertIsNone(text)
                self.assertIn("an empty value", why)

    def test_a_call_that_raises_is_refused(self) -> None:
        def raising(*args: Any) -> int:
            raise OSError(1, "Operation not permitted")

        text, why = op_template.read_veriexec_with(raising)
        self.assertIsNone(text)
        self.assertTrue(why.startswith(f"sysctlbyname({NAME}) could not be called: "), why)

    def test_without_ctypes_the_read_says_why(self) -> None:
        with mock.patch.dict(sys.modules, {"ctypes": None}):
            function, why = op_template.libc_sysctlbyname()
            self.assertIsNone(function)
            self.assertIn("ctypes does not import", why)
            self.assertEqual(op_template.read_veriexec_sysctl(), (None, why))

    def test_the_c_library_function_gets_the_declared_prototype(self) -> None:
        """``libc_sysctlbyname`` loads ``CDLL(None, use_errno=True)`` and sets the five argument types and
        the ``int`` result on the function it returns. The C library is replaced by one whose
        ``sysctlbyname`` is a real ctypes function (``getpid``, from a library object of its own, so no
        shared function is changed), so ctypes itself checks each assignment; this runs on glibc too, which
        has no ``sysctlbyname``."""
        real = ctypes.CDLL(None).getpid
        library = mock.NonCallableMock(spec=["sysctlbyname"], sysctlbyname=real)
        with mock.patch.object(ctypes, "CDLL", return_value=library) as cdll:
            function, why = op_template.libc_sysctlbyname()
        cdll.assert_called_once_with(None, use_errno=True)
        self.assertIs(function, real)
        self.assertEqual(why, "")
        self.assertEqual(
            list(real.argtypes),
            [
                ctypes.c_char_p,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_size_t),
                ctypes.c_void_p,
                ctypes.c_size_t,
            ],
        )
        self.assertIs(real.restype, ctypes.c_int)

    def test_the_host_c_library_read_returns_without_raising(self) -> None:
        """The real C library of this test host: macOS has sysctlbyname (without this name), glibc has
        none. Either way the read returns, and never raises. On glibc (the CI jobs) only the "not available"
        path runs here; the test above checks the declared types there."""
        function, why = op_template.libc_sysctlbyname()
        if function is None:
            self.assertIn("sysctlbyname", why)
        else:
            self.assertEqual(why, "")
            self.assertEqual(
                list(function.argtypes),
                [
                    ctypes.c_char_p,
                    ctypes.c_void_p,
                    ctypes.POINTER(ctypes.c_size_t),
                    ctypes.c_void_p,
                    ctypes.c_size_t,
                ],
            )
            self.assertIs(function.restype, ctypes.c_int)
        text, why = op_template.read_veriexec_sysctl()
        if text is None:
            self.assertTrue(why)
        else:
            self.assertIsNotNone(state.parse_veriexec(text), text)


class FallbackTests(unittest.TestCase):
    """OpExecutor with the reader: a refused read still falls back to the operator's typed attestation."""

    def test_a_read_value_needs_no_prompt(self) -> None:
        box = f.FakeBox()
        box.paste_bootstrap()
        fake = FakeSysctl(VALUE.encode("ascii") + b"\0")
        harness = f.Harness(box)
        self.assertEqual(harness.run(f.HOST, sysctl=fake.read), plan.EXIT_OK, harness.output)
        receipt = harness.receipt()
        self.assertEqual((receipt.veriexec_state, receipt.veriexec_source), (VALUE, "op script read"))
        assert harness.jcs is not None
        self.assertFalse(any(plan.SHELL_VERIEXEC in prompt for prompt in harness.jcs.asked()))

    def test_every_refused_read_falls_back_to_the_typed_attestation(self) -> None:
        fakes = {
            "failed": FakeSysctl(b"", status=-1),
            "oversize": FakeSysctl(b"a" * 300, reported=300),
            "not ascii": FakeSysctl(b"loaded \xff active\0"),
            "empty": FakeSysctl(b"\0"),
            "not a state": FakeSysctl(b"Loaded; rm -rf /\0"),
        }
        for label, fake in fakes.items():
            with self.subTest(label):
                box = f.FakeBox()
                box.paste_bootstrap()
                harness = f.Harness(box)
                self.assertEqual(harness.run(f.ENFORCING, f.HOST, sysctl=fake.read), plan.EXIT_OK, harness.output)
                assert harness.jcs is not None
                self.assertIn(plan.SHELL_VERIEXEC, harness.jcs.asked()[0])
                self.assertIn("This script could not read the veriexec state itself (", harness.output)
                self.assertIn("call sysctlbyname under veriexec is unknown, Q-INST-05", harness.output)
                receipt = harness.receipt()
                self.assertEqual((receipt.veriexec_state, receipt.veriexec_source), (VALUE, "read by hand"))

    def test_main_uses_the_sysctlbyname_reader_by_default(self) -> None:
        unavailable = (None, "the C library's sysctlbyname is not available: test")
        fake = FakeSysctl(VALUE.encode("ascii") + b"\0")
        for found, answers, source in (
            (unavailable, (f.ENFORCING, f.HOST), "read by hand"),
            ((fake.function, ""), (f.HOST,), "op script read"),
        ):
            with self.subTest(source=source):
                box = f.FakeBox()
                box.paste_bootstrap()
                harness = f.Harness(box)
                with mock.patch.object(op_template, "libc_sysctlbyname", return_value=found) as loader:
                    self.assertEqual(harness.run(*answers, sysctl=None), plan.EXIT_OK, harness.output)
                loader.assert_called_once_with()
                self.assertEqual(harness.receipt().veriexec_source, source)
                if found[0] is None:
                    self.assertIn("sysctlbyname is not available: test", harness.output)
        self.assertEqual(len(fake.calls), 1)

    def test_refused_without_an_attestation_is_r_veriexec(self) -> None:
        box = f.FakeBox()
        box.paste_bootstrap()
        harness = f.Harness(box)
        self.assertEqual(harness.run("", "", sysctl=FakeSysctl(b"", status=-1).read), plan.EXIT_REFUSED)
        self.assertIn("R-VERIEXEC", harness.output)
        self.assertEqual(box.writes(), [])


def _embedded() -> Iterator[Tuple[str, ast.Module]]:
    for stem in build_op.EMBEDDED:
        path = PACKAGE / f"{stem}.py"
        yield path.name, ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


_NOT_A_LITERAL = object()


def _literal(node: Optional[ast.AST]) -> Any:
    """The value of a literal node, else a marker. ``ast.literal_eval``, not ``ast.Constant``: Python 3.7
    (the box's, and a CI job's) parses ``None`` as ``ast.NameConstant``, which is no ``ast.Constant`` there."""
    if node is None:
        return _NOT_A_LITERAL
    try:
        return ast.literal_eval(node)
    except ValueError:
        return _NOT_A_LITERAL


def _process_uses(tree: ast.AST) -> List[str]:
    """Every import statement of a process-starting module, and every os function that starts or waits for
    a process, anywhere in the tree (inside functions too). A module name passed to
    ``importlib.import_module`` or ``__import__`` is not seen."""
    found: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend(a.name for a in node.names if a.name.split(".")[0] in PROCESS_MODULES)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module.split(".")[0] in PROCESS_MODULES:
                found.append(module)
            elif module == "os":
                found.extend(f"os.{a.name}" for a in node.names if a.name.startswith(PROCESS_OS_PREFIXES))
        elif (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "os"
            and node.attr.startswith(PROCESS_OS_PREFIXES)
        ):
            found.append(f"os.{node.attr}")
    return found


class NoProcessTests(unittest.TestCase):
    """No J-Wicket code of the op script starts a process (SECURITY.md, installer properties)."""

    def test_no_embedded_module_starts_a_process(self) -> None:
        for name, tree in _embedded():
            with self.subTest(module=name):
                self.assertEqual(_process_uses(tree), [])

    def test_the_op_template_imports_no_subprocess(self) -> None:
        tree = ast.parse((PACKAGE / "op_template.py").read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)
        self.assertNotIn("subprocess", imported)
        self.assertIn("ctypes", imported, "the veriexec read imports ctypes, lazily")
        self.assertFalse(hasattr(op_template, "SYSCTL_ARGV"))
        self.assertFalse(hasattr(op_template, "subprocess"))

    def test_the_generated_op_script_starts_no_process(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "jwicket.py"
            bundle.write_bytes(f.make_bundle())
            script = build_op.build(bundle, f.TAG, f.REPO)
        self.assertEqual(_process_uses(ast.parse(script.text)), [], "the prelude")
        for module in script.modules:
            with self.subTest(module=module.name):
                self.assertEqual(_process_uses(ast.parse(module.source)), [])

    def test_ctypes_is_only_the_veriexec_read_and_loads_no_library_by_path(self) -> None:
        """ctypes is imported, under its own name, only inside the two reader functions of op_template, and
        used only as ``ctypes.<name>`` with a name in OP_CTYPES_ATTRIBUTES. The one library loaded is
        ``CDLL(None, use_errno=True)``, the C library already in this process, and only ``sysctlbyname`` is
        taken from it, called with the fixed name ``VERIEXEC_SYSCTL`` (as tests/test_shipped_code_bans.py
        checks pressure.py's ctypes use)."""
        for name, tree in _embedded():
            template = name == "op_template.py"
            with self.subTest(module=name):
                importing = sorted(
                    {
                        function.name
                        for function in ast.walk(tree)
                        if isinstance(function, ast.FunctionDef)
                        for inner in ast.walk(function)
                        if isinstance(inner, ast.Import) and any(a.name.split(".")[0] == "ctypes" for a in inner.names)
                    }
                )
                expected = ["libc_sysctlbyname", "read_veriexec_with"] if template else []
                self.assertEqual(importing, expected)
                module_level = [a.name for node in tree.body if isinstance(node, ast.Import) for a in node.names]
                self.assertNotIn("ctypes", module_level)
                parents: Dict[ast.AST, ast.AST] = {
                    child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)
                }
                used: Set[str] = set()
                cdll: List[ast.Call] = []
                sysctl: List[ast.Call] = []
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom):
                        self.assertNotEqual((node.module or "").split(".")[0], "ctypes")
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            if alias.name.split(".")[0] == "ctypes":
                                self.assertEqual((alias.name, alias.asname), ("ctypes", None), "no alias, no submodule")
                    if isinstance(node, ast.Name) and node.id == "ctypes":
                        parent = parents.get(node)
                        self.assertIsInstance(parent, ast.Attribute, "ctypes is used only as ctypes.<name>")
                        assert isinstance(parent, ast.Attribute)
                        self.assertIs(parent.value, node)
                        used.add(parent.attr)
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "CDLL":
                        cdll.append(node)
                    if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "sysctlbyname":
                        sysctl.append(node)
                allowed = OP_CTYPES_ATTRIBUTES if template else frozenset()
                self.assertLessEqual(used, allowed, sorted(used - allowed))
                self.assertEqual(len(cdll), 1 if template else 0, "one library load, in op_template only")
                for call in cdll:
                    self.assertEqual(len(call.args), 1)
                    self.assertIsNone(_literal(call.args[0]), "CDLL(None): the C library already loaded")
                    self.assertEqual([k.arg for k in call.keywords], ["use_errno"])
                    self.assertIs(_literal(call.keywords[0].value), True)
                    taken = parents.get(call)
                    self.assertIsInstance(taken, ast.Attribute, "only an attribute is taken from the library")
                    assert isinstance(taken, ast.Attribute)
                    self.assertEqual(taken.attr, "sysctlbyname")
                fixed = [getattr(call.args[0], "id", None) if call.args else None for call in sysctl]
                self.assertEqual(fixed, ["VERIEXEC_SYSCTL"] if template else [], "one call, with the fixed name")

    def test_the_build_refuses_an_import_of_a_process_module(self) -> None:
        self.assertLessEqual(PROCESS_MODULES, build_op.NO_PROCESS)
        self.assertFalse(build_op.NO_PROCESS & build_op.STDLIB_37)
        cases = (
            ("subprocess", "\nimport subprocess\n"),
            ("subprocess", "\ndef _later() -> None:\n    import subprocess\n"),
            ("pty", "\nimport pty as _pty\n"),
            ("multiprocessing.pool", "\ndef _later() -> None:\n    from multiprocessing.pool import Pool\n"),
            ("concurrent.futures", "\nfrom concurrent.futures import ProcessPoolExecutor\n"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / "jwicket_install"
            package.mkdir()
            for stem in build_op.EMBEDDED:
                shutil.copyfile(str(PACKAGE / f"{stem}.py"), str(package / f"{stem}.py"))
            build_op.collect_modules(package)  # the copy builds as it is
            source = (package / "op_template.py").read_text(encoding="utf-8")
            for name, extra in cases:
                with self.subTest(module=name, lazy="def " in extra):
                    (package / "op_template.py").write_text(source + extra, encoding="utf-8")
                    with self.assertRaises(build_op.BuildError) as caught:
                        build_op.collect_modules(package)
                    message = str(caught.exception)
                    self.assertIn(f"imports {name}, a module that can start a process", message)
                    self.assertNotIn("standard library", message, "subprocess is in Python 3.7's standard library")


if __name__ == "__main__":
    unittest.main()
