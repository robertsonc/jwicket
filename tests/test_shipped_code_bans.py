"""No shipped module starts a process or loads code (SECURITY.md, threat summary: the class of
CVE-2023-36844 and -36845, environment manipulation leading to code execution).

Two checks hold the claim, and this file tests both:

* ``tools/bundle.py`` refuses to build a module that imports a module that starts a process
  (``subprocess``, ``pty``, ``multiprocessing``, ``asyncio``, ``concurrent`` and others), loads
  objects or code (``pickle``, ``marshal``, ``shelve``, ``runpy``, ``code``, ``imp`` and others) or
  is ``builtins``, names an ``os`` exec, spawn, fork, ``system`` or ``popen`` function, or names
  ``eval``, ``exec``, ``compile``, ``__import__`` or ``__builtins__`` (``forbidden_uses``), so the
  release build itself stops on one;
* ``ShippedModuleTests`` walks every module the bundle embeds again, with its own, stricter rules
  (any attribute with such a function's name, ``getattr`` with such a name), and pins the two
  allowed exceptions: ``ctypes`` in ``pressure.py`` (``CDLL(None)``, the process's own C library,
  and ``sysctlbyname``: nothing is started) and ``importlib.import_module`` in ``app.py``'s probe,
  over the fixed ``PROBE_MODULES``.

Both read the source, so they catch the plain spellings, not every way Python can reach a function
(``getattr(os, "sys" + "tem")`` is not caught).
The on-box PyEZ, ncclient and paramiko are not J-Wicket modules and are not checked here; ncclient
and paramiko import ``subprocess`` themselves. The bundle's own importer compiles and executes the
module sources embedded in the bundle file, and nothing else (``BundleRuntimeTests``).
"""

from __future__ import annotations

import ast
import importlib
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any, Dict, List, Optional, Set

from jwicket import app

REPO = Path(__file__).resolve().parent.parent
TOOLS = REPO / "tools"
PACKAGE_DIR = REPO / "src" / "jwicket"

# The rules of this test, written out again rather than read from tools/bundle.py.
BANNED_MODULES = (
    "subprocess", "_posixsubprocess", "pty", "multiprocessing", "asyncio", "concurrent",
    "pickle", "_pickle", "marshal", "shelve",
    "runpy", "code", "codeop", "imp", "zipimport", "builtins", "_ctypes",
)
OS_FUNCTION = re.compile(r"^(system|popen|exec\w*|spawn\w*|fork\w*|posix_spawn\w*)\Z")
BANNED_BUILTINS = ("eval", "exec", "compile", "__import__")
BANNED_NAMES = (*BANNED_BUILTINS, "__builtins__")
ONLY_IN = {"ctypes": "jwicket.pressure", "importlib": "jwicket.app"}
# Everything pressure.py may take from ctypes: the types, CDLL, and the helpers that pass a buffer.
CTYPES_ATTRIBUTES = {"CDLL", "POINTER", "byref", "c_char_p", "c_int", "c_size_t", "c_ulong", "c_void_p", "sizeof"}
_NOT_A_LITERAL = object()


def bundle_tool() -> ModuleType:
    if str(TOOLS) not in sys.path:
        sys.path.append(str(TOOLS))
    return importlib.import_module("bundle")


def shipped_modules(package_dir: Path) -> Dict[str, Path]:
    """Module name to file for every module the bundle embeds, found without bundle.collect_modules:
    every .py file under the package, not under static/, minus bundle.EXCLUDED_MODULES."""
    excluded = bundle_tool().EXCLUDED_MODULES
    found: Dict[str, Path] = {}
    for path in sorted(package_dir.rglob("*.py")):
        rel = path.relative_to(package_dir)
        if rel.parts[0] == "static" or "__pycache__" in rel.parts:
            continue
        parts = list(rel.with_suffix("").parts)
        if parts[-1] == "__init__":
            parts = parts[:-1]
        name = ".".join(["jwicket", *parts])
        if not any(name == ex or name.startswith(ex + ".") for ex in excluded):
            found[name] = path
    return found


def literal(node: Optional[ast.AST]) -> Any:
    """The value of a literal node (ast.Str and ast.NameConstant on Python 3.7, ast.Constant later)."""
    if node is None:
        return _NOT_A_LITERAL
    try:
        return ast.literal_eval(node)
    except ValueError:
        return _NOT_A_LITERAL


def violations(module: str, source: str, filename: str) -> List[str]:
    """Every use of what no shipped module may use, as "file:line what"."""
    found: List[str] = []
    for node in ast.walk(ast.parse(source, filename=filename)):
        where = f"{filename}:{getattr(node, 'lineno', '?')}"
        tops: List[str] = []
        if isinstance(node, ast.Import):
            tops = [alias.name.split(".")[0] for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            tops = [node.module.split(".")[0]]
            if tops[0] in ("os", "posix"):
                found += [
                    f"{where} from {node.module} import {alias.name}"
                    for alias in node.names
                    if alias.name == "*" or OS_FUNCTION.match(alias.name)
                ]
        for top in tops:
            if top in BANNED_MODULES:
                found.append(f"{where} imports {top}")
            elif top in ONLY_IN and module != ONLY_IN[top]:
                found.append(f"{where} imports {top}, allowed only in {ONLY_IN[top]}")
        # Stricter than the build: any attribute with such a name, whatever object it is read from.
        if isinstance(node, ast.Attribute) and OS_FUNCTION.match(node.attr):
            found.append(f"{where} uses .{node.attr}")
        if isinstance(node, ast.Name) and node.id in BANNED_NAMES:
            found.append(f"{where} uses {node.id}")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr":
            name = literal(node.args[1]) if len(node.args) > 1 else _NOT_A_LITERAL
            if isinstance(name, str) and (OS_FUNCTION.match(name) or name in BANNED_NAMES):
                found.append(f"{where} getattr(..., {name!r})")
    return found


def parents_of(tree: ast.AST) -> Dict[ast.AST, ast.AST]:
    return {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}


def enclosing(node: ast.AST, parents: Dict[ast.AST, ast.AST], kind: Any) -> Optional[Any]:
    while node in parents:
        node = parents[node]
        if isinstance(node, kind):
            return node
    return None


class ShippedModuleTests(unittest.TestCase):
    def test_the_walk_covers_every_module_the_bundle_embeds(self) -> None:
        bundle = bundle_tool()
        walked = shipped_modules(PACKAGE_DIR)
        embedded = {m.name for m in bundle.collect_modules(bundle.PACKAGE_DIR)}
        self.assertEqual(set(walked), embedded)
        self.assertIn("jwicket.web.server", walked)
        self.assertNotIn("jwicket.devserver", walked)
        self.assertNotIn("jwicket.fixtures", walked)

    def test_no_shipped_module_starts_a_process_or_loads_code(self) -> None:
        found: List[str] = []
        for name, path in shipped_modules(PACKAGE_DIR).items():
            found += violations(name, path.read_text(encoding="utf-8"), str(path.relative_to(REPO)))
        self.assertEqual(found, [])

    def test_ctypes_in_pressure_reads_the_process_s_own_c_library_only(self) -> None:
        """The one ctypes use: CDLL(None) is the C library already in this process (no path, so no
        file is loaded by name), and only types, sizeof, byref and POINTER are taken besides."""
        tree = ast.parse((PACKAGE_DIR / "pressure.py").read_text(encoding="utf-8"))
        used: Set[str] = set()
        cdll: List[ast.Call] = []
        sysctl: List[ast.Call] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "ctypes":
                used.add(node.attr)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "CDLL":
                cdll.append(node)
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "sysctlbyname":
                sysctl.append(node)
        self.assertLessEqual(used, CTYPES_ATTRIBUTES, sorted(used - CTYPES_ATTRIBUTES))
        self.assertEqual(len(cdll), 1)
        self.assertEqual(len(cdll[0].args), 1)
        self.assertIsNone(literal(cdll[0].args[0]))
        self.assertEqual([k.arg for k in cdll[0].keywords], ["use_errno"])
        self.assertEqual([literal(call.args[0]) for call in sysctl], [b"kern.cp_time"])  # one fixed name

    def test_import_module_only_in_the_probe_over_fixed_names(self) -> None:
        tree = ast.parse((PACKAGE_DIR / "app.py").read_text(encoding="utf-8"))
        parents = parents_of(tree)
        attributes = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "importlib"
        ]
        self.assertEqual([a.attr for a in attributes], ["import_module"])
        call = parents[attributes[0]]
        assert isinstance(call, ast.Call)
        function = enclosing(call, parents, ast.FunctionDef)
        loop = enclosing(call, parents, ast.For)
        self.assertEqual(getattr(function, "name", None), "probe")
        assert isinstance(loop, ast.For)
        self.assertEqual(getattr(loop.iter, "id", None), "PROBE_MODULES")
        self.assertEqual(len(call.args), 1)
        self.assertIsInstance(call.args[0], ast.Name)
        self.assertEqual(getattr(call.args[0], "id", None), getattr(loop.target, "id", ""))  # the loop's name
        self.assertIsInstance(app.PROBE_MODULES, tuple)
        self.assertTrue(all(isinstance(n, str) for n in app.PROBE_MODULES))
        assigned = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "PROBE_MODULES" for t in node.targets)
        ]
        self.assertEqual(len(assigned), 1)
        self.assertEqual(literal(assigned[0].value), app.PROBE_MODULES)  # a literal tuple, assigned once

    def test_the_walk_finds_what_it_bans(self) -> None:
        for source in (
            "import subprocess",
            "import multiprocessing.pool as mp",
            "from pickle import loads",
            "import marshal, os",
            "from shelve import open as shelf",
            "def f():\n    import pty\n",
            "import os\nos.system('x')",
            "import os as o\no.execv('/bin/sh', ['sh'])",
            "from os import fork",
            "from posix import *",
            "x = os.posix_spawnp",
            "getattr(os, 'popen')('x')",
            "eval('1')",
            "exec('x = 1')",
            "compile('1', 'x', 'eval')",
            "__import__('os')",
            "import ctypes",
            "from importlib import import_module",
            "import asyncio\nasyncio.create_subprocess_exec('x')",
            "from concurrent.futures import ProcessPoolExecutor",
            "from _posixsubprocess import fork_exec",
            "import _pickle",
            "import builtins\nbuiltins.eval('1')",
            "from builtins import __import__ as imp",
            "__builtins__['eval']('1')",
            "import runpy",
            "import code",
            "from codeop import compile_command",
            "import imp",
            "import zipimport",
            "import _ctypes",
        ):
            with self.subTest(source=source):
                self.assertTrue(violations("jwicket.example", source, "example.py"), source)
        for source in ("import os\nos.getpid()", "re.compile('x')", "import json", "x.startswith('exec')",
                       "import codecs", "import threading", "from . import code"):
            with self.subTest(source=source):
                self.assertEqual(violations("jwicket.example", source, "example.py"), [])
        self.assertEqual(violations("jwicket.pressure", "import ctypes", "pressure.py"), [])
        self.assertEqual(violations("jwicket.app", "import importlib", "app.py"), [])


class BuildRefusalTests(unittest.TestCase):
    """The release build refuses what the walk above bans (tools/bundle.py forbidden_uses)."""

    def check(self, source: str, name: str = "jwicket.example") -> None:
        bundle = bundle_tool()
        relpath = name.replace(".", "/") + ".py"
        bundle._check_module(bundle.Module(name, relpath, False, source))

    def test_the_build_bans_at_least_what_this_test_bans(self) -> None:
        bundle = bundle_tool()
        self.assertLessEqual(set(BANNED_MODULES), set(bundle.FORBIDDEN_IMPORTS))
        self.assertLessEqual(set(BANNED_BUILTINS), set(bundle.FORBIDDEN_BUILTINS))
        self.assertLessEqual(set(BANNED_NAMES), set(bundle.FORBIDDEN_BUILTINS) | set(bundle.FORBIDDEN_NAMES))
        self.assertEqual(dict(bundle.RESTRICTED_IMPORTS), {k: (v,) for k, v in ONLY_IN.items()})
        for name in ("system", "popen", "execv", "execve", "execlp", "spawnv", "spawnlp", "fork", "forkpty",
                     "posix_spawn", "posix_spawnp"):
            self.assertTrue(bundle.FORBIDDEN_OS_FUNCTIONS.match(name), name)
        for name in ("getpid", "open", "stat", "fstat", "register_at_fork", "path"):
            self.assertIsNone(bundle.FORBIDDEN_OS_FUNCTIONS.match(name), name)

    def test_refused(self) -> None:
        bundle = bundle_tool()
        for source, why in (
            ("import subprocess", "line 1: imports subprocess, which no shipped module may use"),
            ("import os\nimport subprocess as sp", "line 2: imports subprocess, which"),
            ("from subprocess import run", "imports subprocess, which no shipped module may use"),
            ("import multiprocessing.pool", "imports multiprocessing.pool, which"),
            ("from pty import spawn", "imports pty, which"),
            ("import pickle", "imports pickle, which"),
            ("import marshal", "imports marshal, which"),
            ("import shelve", "imports shelve, which"),
            ("def f() -> None:\n    import subprocess\n", "line 2: imports subprocess"),
            ("import os\nos.system('x')", "line 2: uses os.system, which no shipped module may call"),
            ("import os\nos.popen('x')", "uses os.popen, which"),
            ("import os as o\no.execv('/bin/sh', ['sh'])", "uses o.execv, which"),
            ("import os.path\nos.spawnlp(0, 'x', 'x')", "uses os.spawnlp, which"),
            ("import os\nos.fork()", "uses os.fork, which"),
            ("import os\nos.posix_spawnp('x', ['x'], {})", "uses os.posix_spawnp, which"),
            ("import posix\nposix.fork()", "uses posix.fork, which"),
            ("from os import fork", "imports fork from os, which no shipped module may use"),
            ("from os import *", "imports * from os, which"),
            ("eval('1')", "uses the built-in eval, which no shipped module may call"),
            ("exec('x = 1')", "uses the built-in exec, which"),
            ("compile('1', 'x', 'eval')", "uses the built-in compile, which"),
            ("__import__('os')", "uses the built-in __import__, which"),
            ("import ctypes", "imports ctypes, which only jwicket.pressure may use"),
            ("from importlib import import_module", "imports importlib, which only jwicket.app may use"),
            ("import asyncio", "imports asyncio, which no shipped module may use"),
            ("from asyncio import create_subprocess_exec", "imports asyncio, which"),
            ("import asyncio.subprocess", "imports asyncio.subprocess, which"),
            ("from concurrent.futures import ProcessPoolExecutor", "imports concurrent.futures, which"),
            ("import concurrent.futures.process", "imports concurrent.futures.process, which"),
            ("import _posixsubprocess", "imports _posixsubprocess, which"),
            ("from _posixsubprocess import fork_exec", "imports _posixsubprocess, which"),
            ("import _pickle", "imports _pickle, which"),
            ("import builtins\nbuiltins.eval('1')", "line 1: imports builtins, which"),
            ("from builtins import __import__ as load", "imports builtins, which"),
            ("__builtins__['eval']('1')", "uses __builtins__, which no shipped module may use"),
            ("x = __builtins__.exec", "uses __builtins__, which"),
            ("import runpy", "imports runpy, which"),
            ("import code", "imports code, which"),
            ("from codeop import compile_command", "imports codeop, which"),
            ("import imp", "imports imp, which"),
            ("import zipimport", "imports zipimport, which"),
            ("import _ctypes", "imports _ctypes, which"),
        ):
            with self.subTest(source=source):
                with self.assertRaises(bundle.BuildError) as caught:
                    self.check(source)
                message = str(caught.exception)
                self.assertIn(why, message)
                self.assertTrue(message.startswith("src/jwicket/example.py line "), message)
                self.assertIn("(SECURITY.md, threat summary)", message)

    def test_allowed(self) -> None:
        for source, name in (
            ("import os\nos.getpid()\nos.path.join('a', 'b')", "jwicket.example"),
            ("import re\nre.compile('x')", "jwicket.example"),
            ("import codecs\nimport threading\nimport contextlib", "jwicket.example"),
            ("from . import code", "jwicket.example"),
            ("from . import settings", "jwicket.example"),
            ("import ctypes\nctypes.CDLL(None)", "jwicket.pressure"),
            ("import importlib\nimportlib.import_module('json')", "jwicket.app"),
        ):
            with self.subTest(source=source):
                self.check(source, name)

    def test_the_build_refuses_a_shipped_module_that_imports_subprocess(self) -> None:
        """The scratch change of the brief, made in a copy of the tree: one line added to api.py stops
        both the build and the walk."""
        bundle = bundle_tool()
        work = Path(tempfile.mkdtemp(prefix="jwicket-bans-"))
        self.addCleanup(shutil.rmtree, str(work), True)
        copy = work / "jwicket"
        shutil.copytree(str(PACKAGE_DIR), str(copy), ignore=shutil.ignore_patterns("static", "__pycache__"))
        api = copy / "api.py"
        text = api.read_text(encoding="utf-8")
        api.write_text(text + "import subprocess\n", encoding="utf-8")
        line = len(text.splitlines()) + 1
        self.assertEqual(len(bundle.collect_modules(PACKAGE_DIR)), len(shipped_modules(copy)))  # the copy is whole
        with self.assertRaises(bundle.BuildError) as caught:
            bundle.collect_modules(copy)
        self.assertIn(f"src/jwicket/api.py line {line}: imports subprocess", str(caught.exception))
        found = violations("jwicket.api", api.read_text(encoding="utf-8"), "api.py")
        self.assertEqual(found, [f"api.py:{line} imports subprocess"])


class BundleRuntimeTests(unittest.TestCase):
    """The generated file's own code: it imports none of the banned modules, and its only compile()
    and exec() are the importer's, on the module sources embedded in the file."""

    @classmethod
    def setUpClass(cls) -> None:
        bundle = bundle_tool()
        cls.tree = ast.parse(bundle.build(bundle.PACKAGE_DIR).text)

    def test_the_runtime_imports_no_banned_module(self) -> None:
        tops: Set[str] = set()
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                tops |= {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                tops.add(node.module.split(".")[0])
        self.assertEqual(tops & set(BANNED_MODULES), set())
        self.assertNotIn("ctypes", tops)

    def test_compile_and_exec_run_only_the_embedded_sources(self) -> None:
        """is_package, relpath, lines = _MODULES[name]; code = compile("".join(lines), ...);
        exec(code, module.__dict__): nothing else in the file compiles or executes anything."""
        parents = parents_of(self.tree)
        calls: Dict[str, ast.Call] = {}
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in BANNED_BUILTINS:
                self.assertNotIn(node.func.id, calls, "more than one call")
                calls[node.func.id] = node
        self.assertEqual(sorted(calls), ["compile", "exec"])
        methods = set()
        for call in calls.values():
            method = enclosing(call, parents, ast.FunctionDef)
            owner = enclosing(call, parents, ast.ClassDef)
            self.assertEqual((getattr(owner, "name", None), getattr(method, "name", None)),
                             ("_BundleImporter", "exec_module"))
            methods.add(method)
        (method,) = methods
        unpacked = [
            node for node in ast.walk(method)
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Subscript)
            and getattr(node.value.value, "id", None) == "_MODULES"
        ]
        self.assertEqual(len(unpacked), 1)
        target = unpacked[0].targets[0]
        assert isinstance(target, ast.Tuple)
        lines = getattr(target.elts[-1], "id", None)
        source = calls["compile"].args[0]
        assert isinstance(source, ast.Call) and isinstance(source.func, ast.Attribute)
        self.assertEqual((literal(source.func.value), source.func.attr), ("", "join"))
        self.assertEqual([getattr(a, "id", None) for a in source.args], [lines])
        compiled = parents[calls["compile"]]
        assert isinstance(compiled, ast.Assign)
        code = getattr(compiled.targets[0], "id", None)
        self.assertEqual(getattr(calls["exec"].args[0], "id", None), code)
        self.assertEqual(ast.dump(calls["exec"].args[1]), ast.dump(ast.parse("module.__dict__", mode="eval").body))


if __name__ == "__main__":
    unittest.main()
