"""The daemon refuses to start, exit status 2, when it cannot listen or cannot load its TLS pair, and
leaves startup-refused.txt naming the cause (app.py serve and record_startup_refusal).

These run ``python -m jwicket --config <file>`` in a child process, as FailClosedTests in
test_result_files.py does for a missing settings file, because ``main()`` sets the process umask.
The installer's check C4 ends on that file and quotes its first line (tools/jwicket_install/health.py
``refused_start``), so each test also passes the file's text through the installer's own reading and
checks the line an operator would see. Nothing here talks to a device.
"""

from __future__ import annotations

import errno
import os
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import List, Optional, Tuple

import install_support

from jwicket import __version__
from jwicket.settings import ServerSettings, check_tls_files
from jwicket.web.server import make_tls_context
from jwicket_install import health, receipt

REPO = install_support.REPO
TIMEOUT_S = 120


def openssl_pair(directory: Path, name: str) -> Optional[Tuple[Path, Path]]:
    """A throwaway self-signed certificate and its key (mode 0600), made with the openssl command as
    test_http_server and test_api_build do; None if the command is missing or fails."""
    openssl = shutil.which("openssl")
    if openssl is None:
        return None
    cert, key = directory / f"{name}.crt", directory / f"{name}.key"
    proc = subprocess.run(  # noqa: S603 - fixed argument list, no shell
        [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=127.0.0.1",
         "-keyout", str(key), "-out", str(cert)],
        capture_output=True, timeout=60, check=False,
    )
    if proc.returncode != 0:
        return None
    for path in (cert, key):
        os.chmod(path, 0o600)
    return cert, key


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class StartupRefusalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp(prefix="jwicket-refusal-"))
        self.addCleanup(shutil.rmtree, str(self.work), True)
        self.state = self.work / "state"
        self.state.mkdir()
        os.chmod(self.state, 0o700)

    def start(self, server: List[str]) -> Tuple[int, str]:
        ini = self.state / "jwicket.ini"
        ini.write_text("[server]\n" + "".join(f"{line}\n" for line in server) + "[auth]\n[log]\n", encoding="utf-8")
        os.chmod(ini, 0o600)
        env = {**os.environ, "PYTHONPATH": str(REPO / "src")}
        proc = subprocess.run(  # noqa: S603 - fixed argument list, no shell, this interpreter
            [sys.executable, "-m", "jwicket", "--config", str(ini)],
            cwd=str(self.work), capture_output=True, text=True, timeout=TIMEOUT_S, check=False, env=env,
        )
        return proc.returncode, proc.stderr

    def refusal(self, code: int, err: str, extra_files: Tuple[str, ...] = ()) -> str:
        """The refusal's reason, after the checks every refusal shares."""
        self.assertEqual(code, 2, err)
        note = self.state / "startup-refused.txt"
        text = note.read_text(encoding="utf-8")
        prefix = f"jwicket {__version__} refused to start: "
        self.assertTrue(text.startswith(prefix), text)
        self.assertTrue(text.endswith("\n") and text.count("\n") == 1, text)
        reason = text[len(prefix):-1]
        self.assertIn(f"startup refused: {reason}", err)  # the same words on standard error
        self.assertEqual(stat.S_IMODE(note.stat().st_mode), 0o600)
        self.assertEqual(sorted(p.name for p in self.state.iterdir()),
                         sorted(("jwicket.ini", "startup-refused.txt", *extra_files)))
        return reason

    def operator_line(self) -> str:
        """What the installer prints for C4 when it finds this file (workstation.py reads it the same way)."""
        text = (self.state / "startup-refused.txt").read_text(encoding="utf-8")
        result = health.refused_start(receipt.safe_line(text), 3)
        self.assertEqual((result.check, result.status), ("C4", health.FAIL))
        return f"{result.check} {result.status}: {result.detail}"

    def test_a_port_already_in_use_is_refused(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as holder:
            holder.bind(("127.0.0.1", 0))  # no SO_REUSEADDR, and listening: nobody else may bind it
            holder.listen(1)
            port = int(holder.getsockname()[1])
            code, err = self.start(["bind = 127.0.0.1", f"port = {port}"])
            reason = self.refusal(code, err)
            self.assertEqual(reason, f"cannot listen on 127.0.0.1:{port}: {os.strerror(errno.EADDRINUSE)}")
            self.assertEqual(holder.getsockname()[1], port)
        self.assertRegex(
            self.operator_line(),
            rf"^C4 fail: startup-refused\.txt: jwicket \S+ refused to start: cannot listen on 127\.0\.0\.1:{port}: "
            r".+ \(after 3 s\)\Z",
        )

    def test_a_certificate_and_key_that_do_not_match_are_refused(self) -> None:
        first = openssl_pair(self.state, "first")
        second = openssl_pair(self.state, "second")
        if first is None or second is None:
            self.skipTest("the openssl command is not available")
        cert, key = first[0], second[1]
        port = free_port()
        code, err = self.start(["bind = 127.0.0.1", f"port = {port}", f"tls_cert = {cert}", f"tls_key = {key}"])
        reason = self.refusal(code, err, ("first.crt", "first.key", "second.crt", "second.key"))
        # OpenSSL's own words follow and differ between versions; the next test shows that each file
        # passes the checks and each pair loads, so the crossed pair is what is refused.
        self.assertTrue(reason.startswith(f"cannot load TLS certificate {cert} / key {key}: "), reason)
        self.assertNotIn("listening on", err)
        self.assertRegex(self.operator_line(), r"^C4 fail: startup-refused\.txt: jwicket \S+ refused to start: "
                                               r"cannot load TLS certificate ")

    def test_each_pair_loads_and_only_the_crossed_pair_is_refused(self) -> None:
        """The control for the test above, in this process and without a listener: both pairs pass the
        file checks and load; the crossed files pass the file checks too, and only loading them together
        fails."""
        first = openssl_pair(self.state, "first")
        second = openssl_pair(self.state, "second")
        if first is None or second is None:
            self.skipTest("the openssl command is not available")
        for cert, key in (first, second):
            check_tls_files(ServerSettings(tls_cert=cert, tls_key=key))
            make_tls_context(str(cert), str(key))
        check_tls_files(ServerSettings(tls_cert=first[0], tls_key=second[1]))  # each file is trusted
        with self.assertRaises(ssl.SSLError):
            make_tls_context(str(first[0]), str(second[1]))


if __name__ == "__main__":
    unittest.main()
