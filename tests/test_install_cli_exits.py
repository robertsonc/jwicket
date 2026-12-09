"""The installer's exit codes and messages for every failure ``cli.main`` turns into one (Spec 006
section 9.7, AC-006-30), and ``fetch`` (cli.cmd_fetch) without a network.

``MainExitTests`` replaces one command with a function that raises, so each handler in ``cli.main`` is
reached without a device; the fake console records what an operator would read. ``FetchTests``
replaces ``obtain_bundle`` (the download and the provenance checks, tested in
test_install_provenance.py) with its result, and checks what ``fetch`` writes. Nothing here talks to a
device or to the network.
"""

from __future__ import annotations

import hashlib
import json
import stat
import tempfile
import unittest
from pathlib import Path
from typing import Any, Callable, List, Tuple
from unittest import mock

import fakes_junos as f
from install_support import plan

from jwicket_install import cli, hostkeys, provenance, receipt, transport

COMMIT_CONFIRMED = "A pending 'commit confirmed' of this run, if any, rolls back at its deadline."


class CliCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.device = f.FakeDevice()
        self.harness = f.Harness(self.device, self.root)

    def run_cli(self, argv: List[str], **console_kwargs: Any) -> Tuple[int, f.FakeConsole]:
        console = f.FakeConsole(self.device, (), **console_kwargs)
        with mock.patch.object(receipt, "default_state_dir", return_value=self.harness.store.root):
            code = cli.main(argv, executor_factory=self.harness.factory(), console=console)
        self.assertIsNone(cli._FACTORY)  # the injection point is reset whatever happened
        return code, console


class MainExitTests(CliCase):
    """cli.main: each exception a command can raise becomes the exit code of 9.7 and one message."""

    STATUS = ("status", "--host", f.ADDRESS, "--user", f.USER)

    def raising(self, exc: BaseException, json_mode: bool = False) -> Tuple[int, f.FakeConsole]:
        def command(_args: Any, _console: Any) -> int:
            raise exc

        with mock.patch.dict(cli.COMMANDS, {"status": command}):
            return self.run_cli([*self.STATUS, *(["--json"] if json_mode else [])])

    def test_each_failure_has_its_exit_code_and_message(self) -> None:
        cases: List[Tuple[Callable[[], BaseException], int, str]] = [
            (lambda: cli.CliError("--host is required"), plan.EXIT_INPUT, "jwicket-install: --host is required"),
            (lambda: plan.InputError("bad user name"), plan.EXIT_INPUT, "jwicket-install: bad user name"),
            (lambda: receipt.StoreError("the state directory is not private"), plan.EXIT_INPUT,
             "jwicket-install: the state directory is not private"),
            (lambda: cli.Refused("root is refused"), plan.EXIT_REFUSED, "jwicket-install: root is refused"),
            (lambda: plan.PlanBlocked("R-STATEDIR blocks this plan"), plan.EXIT_REFUSED,
             "jwicket-install: R-STATEDIR blocks this plan"),
            (lambda: transport.ToolMissing("junos-eznc is not installed"), plan.EXIT_REFUSED,
             "jwicket-install: junos-eznc is not installed"),
            (lambda: hostkeys.HostKeyError("R-HOSTKEY: the key differs"), plan.EXIT_REFUSED,
             "jwicket-install: R-HOSTKEY: the key differs"),
            (lambda: provenance.ProvenanceError("SHA-256 mismatch"), plan.EXIT_INTEGRITY,
             "jwicket-install: SHA-256 mismatch. Exit 7: nothing was written to the device."),
            (lambda: transport.TransportError("lock refused"), plan.EXIT_DEVICE_REFUSED,
             f"jwicket-install: the device stopped answering or refused a step: lock refused. {COMMIT_CONFIRMED}"),
            (lambda: transport.DeviceRefused("commit refused"), plan.EXIT_DEVICE_REFUSED,
             f"jwicket-install: the device stopped answering or refused a step: commit refused. {COMMIT_CONFIRMED}"),
            (lambda: transport.SessionLost("session dropped"), plan.EXIT_DEVICE_REFUSED,
             f"jwicket-install: the device stopped answering or refused a step: session dropped. {COMMIT_CONFIRMED}"),
            (lambda: KeyboardInterrupt(), plan.EXIT_REFUSED,
             "jwicket-install: interrupted. A pending 'commit confirmed' rolls back at its deadline."),
        ]
        for make, expected, message in cases:
            for json_mode in (False, True):
                exc = make()
                with self.subTest(exception=type(exc).__name__, json=json_mode):
                    code, console = self.raising(exc, json_mode)
                    self.assertEqual(code, expected)
                    lines = console.text().splitlines()
                    self.assertEqual(lines, [plan.DEVICE_STATUS, message])  # DEVICE_STATUS first, then one line
                    if json_mode:
                        self.assertEqual(console.out.getvalue(), "")  # standard output stays a JSON channel
                    self.assertEqual(self.device.calls, [])

    def test_the_exit_codes_are_the_ones_spec_9_7_names(self) -> None:
        self.assertEqual(
            (plan.EXIT_OK, plan.EXIT_REFUSED, plan.EXIT_INPUT, plan.EXIT_GATE, plan.EXIT_DEVICE_REFUSED,
             plan.EXIT_CHECK_FAILED, plan.EXIT_UNEXPECTED_DIFF, plan.EXIT_INTEGRITY, plan.EXIT_UNINSTALL_INCOMPLETE),
            (0, 1, 2, 3, 4, 5, 6, 7, 8),
        )

    def test_tool_missing_is_a_refusal_not_a_device_failure(self) -> None:
        """ToolMissing is a TransportError; main handles it first, so a missing library is exit 1 and
        never claims the device stopped answering."""
        self.assertTrue(issubclass(transport.ToolMissing, transport.TransportError))
        code, console = self.raising(transport.ToolMissing("paramiko is not installed"))
        self.assertEqual(code, plan.EXIT_REFUSED)
        self.assertNotIn("commit confirmed", console.text())
        self.assertNotIn("stopped answering", console.text())

    def test_an_unexpected_exception_is_not_turned_into_an_exit_code(self) -> None:
        planted = ValueError("a defect")

        def command(_args: Any, _console: Any) -> int:
            raise planted

        with mock.patch.dict(cli.COMMANDS, {"status": command}), self.assertRaises(ValueError) as caught:
            self.run_cli(list(self.STATUS))
        self.assertIs(caught.exception, planted)
        self.assertIsNone(cli._FACTORY)


class FetchTests(CliCase):
    """cli.cmd_fetch: provenance 'none' writes nothing (exit 7); otherwise jwicket.py and SHA256SUMS,
    both mode 0600, and the downloaded copy in the state directory is not kept."""

    TAG = "v0.1.0.dev1"

    def setUp(self) -> None:
        super().setUp()
        self.data = f.make_bundle()
        self.identity = f.bundle_identity(self.data)
        self.sha = hashlib.sha256(self.data).hexdigest()
        self.download = self.harness.store.root / f"bundle-{self.sha[:16]}.py"
        receipt.write_private(self.download, self.data)
        self.out = self.root / "out"

    def fetch(self, prov: plan.Provenance, *extra: str) -> Tuple[int, f.FakeConsole]:
        artifact = (self.data, self.identity, prov, self.download)
        with mock.patch.object(cli, "obtain_bundle", return_value=artifact) as obtained:
            result = self.run_cli(["fetch", "--release", self.TAG, "--out", str(self.out), *extra])
        obtained.assert_called_once()
        return result

    def test_no_provenance_is_exit_7_and_writes_nothing(self) -> None:
        for extra in ((), ("--json",)):
            with self.subTest(extra=extra):
                code, console = self.fetch(plan.Provenance("none", (), False), *extra)
                self.assertEqual(code, plan.EXIT_INTEGRITY)
                message, override = plan.REFUSALS["R-PROVENANCE"]
                self.assertIn(f"R-PROVENANCE: {message} (override: {override}).", console.text())
                self.assertFalse(self.out.exists())
                self.assertEqual(console.out.getvalue() if extra else "", "")  # no JSON document
                self.assertEqual(self.device.calls, [])

    def test_a_vouched_bundle_is_written_private_with_its_checksum_line(self) -> None:
        code, console = self.fetch(f.provenance_ok())
        self.assertEqual(code, plan.EXIT_OK, console.text())
        bundle, sums = self.out / provenance.BUNDLE_NAME, self.out / provenance.SUMS_NAME
        self.assertEqual(bundle.read_bytes(), self.data)
        self.assertEqual(sums.read_text(encoding="ascii"), f"{self.sha}  jwicket.py\n")
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["SHA256SUMS", "jwicket.py"])
        for path in (bundle, sums):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600, path.name)
        self.assertEqual(stat.S_IMODE(self.out.stat().st_mode) & 0o077, 0)  # made 0700 (umask can only narrow)
        self.assertIn(f"wrote {bundle} (SHA-256 {self.sha}, provenance release-record)", console.text())
        self.assertNotIn(plan.NOT_EVIDENCE, console.text())
        self.assertFalse(self.download.exists())  # the per-tag download is not kept
        self.assertEqual(self.device.calls, [])

    def test_sha256sums_checks_with_the_usual_tool_format(self) -> None:
        """'<64 hex>  jwicket.py': the line sha256sum -c and shasum -a 256 -c read."""
        self.fetch(f.provenance_ok())
        line = (self.out / provenance.SUMS_NAME).read_text(encoding="ascii")
        digest, name = line.rstrip("\n").split("  ")
        self.assertEqual(hashlib.sha256((self.out / name).read_bytes()).hexdigest(), digest)

    def test_json_names_the_bundle_and_its_provenance(self) -> None:
        code, console = self.fetch(f.provenance_ok(), "--json")
        self.assertEqual(code, plan.EXIT_OK, console.text())
        document = json.loads(console.out.getvalue())
        self.assertEqual(
            document,
            {
                "schema": plan.PLAN_SCHEMA,
                "command": "fetch",
                "exit": 0,
                "file_sha256": self.sha,
                "version": self.identity.version,
                "provenance": "release-record",
                "evidence": True,
            },
        )
        self.assertIn(plan.DEVICE_STATUS, console.err.getvalue())
        self.assertIn("wrote ", console.err.getvalue())  # the human line goes to standard error

    def test_a_release_page_only_bundle_says_it_is_not_evidence(self) -> None:
        code, console = self.fetch(plan.Provenance("release-page-only", (), False), "--json")
        self.assertEqual(code, plan.EXIT_OK, console.text())
        self.assertIn(f"provenance release-page-only, {plan.NOT_EVIDENCE})", console.err.getvalue())
        document = json.loads(console.out.getvalue())
        self.assertEqual((document["provenance"], document["evidence"]), ("release-page-only", False))

    def test_fetch_needs_a_release(self) -> None:
        with mock.patch.object(cli, "obtain_bundle", side_effect=AssertionError("must not download")):
            code, console = self.run_cli(["fetch", "--out", str(self.out)])
        self.assertEqual(code, plan.EXIT_INPUT)
        self.assertIn("jwicket-install: fetch needs --release <tag>", console.text())
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
