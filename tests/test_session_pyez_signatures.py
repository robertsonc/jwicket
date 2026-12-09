"""The daemon's PyEZ calls (src/jwicket/junos/session.py) against the real junos-eznc signatures.

test_session.py drives ``PyEzUserSession`` and ``PyEzLocalSession`` with hand-written fake Device
classes, which accept whatever the session passes. ``DaemonPyezSignatureTests`` checks the same calls
against ``unittest.mock.create_autospec`` of the pinned junos-eznc (requirements-install.txt, as
test_install_autospec.py does for the installer), and reads the library's own source where PyEZ takes
``**kvargs``: a keyword PyEZ never reads would be ignored without an error, so the password-only sign-in
(no keys, no ~/.ssh/config) depends on each one being read. The tests skip when junos-eznc is not
installed and fail instead with ``JWICKET_REQUIRE_PYEZ=1`` (the CI ``install-autospec`` job).

A passing test shows the calls fit the pinned library; it proves nothing about the PyEZ on a device,
which qualification Q-AUTH-01 checks.
"""

from __future__ import annotations

import inspect
import os
import re
import types
import unittest
from typing import Any, Dict, Optional, Set
from unittest import mock
from unittest.mock import create_autospec

from jwicket.junos import session as S

REQUIRE = os.environ.get("JWICKET_REQUIRE_PYEZ") == "1"

# What PyEzUserSession.open passes to Device(); test_session.py checks the values.
OPEN_KEYWORDS = {"host", "port", "user", "passwd", "gather_facts", "conn_open_timeout", "look_for_keys", "ssh_config"}


def _pyez() -> Optional[bool]:
    try:
        import jnpr.junos  # noqa: F401
    except ImportError as exc:
        if REQUIRE:
            raise AssertionError(f"JWICKET_REQUIRE_PYEZ=1 but junos-eznc is missing: {exc}") from exc
        return None
    return True


def _read_keywords(function: Any) -> Set[str]:
    """The names a PyEZ function reads from its ``**kvargs`` (``kvargs.get("name"`` in its source)."""
    return set(re.findall(r'kvargs\.get\(\s*"([a-z_]+)"', inspect.getsource(function)))


def _named_parameters(function: Any) -> Set[str]:
    kinds = (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
    return {p.name for p in inspect.signature(function).parameters.values() if p.kind in kinds}


@unittest.skipUnless(_pyez(), "junos-eznc is not installed (JWICKET_REQUIRE_PYEZ=1 fails instead)")
class DaemonPyezSignatureTests(unittest.TestCase):
    def setUp(self) -> None:
        from jnpr.junos import Device
        from jnpr.junos.rpcmeta import _RpcMetaExec

        self.Device = Device
        self.RpcMetaExec = _RpcMetaExec

    def autospec_device(self) -> Any:
        device_cls = create_autospec(self.Device)
        dev = device_cls.return_value
        dev.rpc = create_autospec(self.RpcMetaExec, instance=True)  # Device.__init__ sets self.rpc
        dev.__enter__.return_value = dev
        return device_cls

    def open_user_session(self, device_cls: Any) -> S.PyEzUserSession:
        with mock.patch.object(S, "_import_pyez", return_value=device_cls):
            return S.PyEzUserSession.open(host="127.0.0.1", port=830, user="alice", password="pw", timeout_s=30)

    def test_every_keyword_open_passes_is_one_device_init_reads(self) -> None:
        device_cls = self.autospec_device()
        self.open_user_session(device_cls)
        device_cls.assert_called_once()
        args, kwargs = device_cls.call_args
        self.assertEqual(args, ())
        self.assertEqual(set(kwargs), OPEN_KEYWORDS)
        read = _read_keywords(self.Device.__init__)
        self.assertTrue(set(kwargs) <= read, f"Device.__init__ never reads {sorted(set(kwargs) - read)}")

    def test_device_open_reads_gather_facts(self) -> None:
        device_cls = self.autospec_device()
        self.open_user_session(device_cls)
        device_cls.return_value.open.assert_called_once_with(gather_facts=False)
        self.assertIn("gather_facts", _read_keywords(self.Device.open))
        self.assertEqual(device_cls.return_value.timeout, 30)

    def test_password_is_a_property_whose_setter_releases_the_stored_password(self) -> None:
        prop = inspect.getattr_static(self.Device, "password")
        self.assertIsInstance(prop, property)
        self.assertIsNotNone(prop.fset)

        seen: Dict[str, Any] = {}

        class Offline(self.Device):  # type: ignore[misc,name-defined]
            """The real Device, constructed for real; open() only records and never connects."""

            def open(self, *vargs: Any, **kvargs: Any) -> Any:
                seen["open"] = (vargs, kvargs)
                seen["password at open"] = self._auth_password
                self._conn = types.SimpleNamespace(timeout=None)
                return self

        with mock.patch.object(S, "_import_pyez", return_value=Offline):
            session = S.PyEzUserSession.open(host="127.0.0.1", port=830, user="alice", password="pw", timeout_s=30)
        dev = session._dev
        self.assertEqual(seen["open"], ((), {"gather_facts": False}))
        self.assertEqual(seen["password at open"], "pw")
        self.assertIsNone(dev._auth_password)  # the session's own setter call released it
        self.assertIsNone(dev.password)
        self.assertEqual(dev._conn.timeout, 30)
        # The keywords took effect in the real constructor: no key search, the null ssh_config.
        self.assertIs(dev._look_for_keys, False)
        self.assertEqual(dev._ssh_config, os.devnull)
        self.assertEqual((dev._hostname, dev._port, dev._auth_user), ("127.0.0.1", 830, "alice"))

    def test_get_config_takes_filter_xml_and_options(self) -> None:
        named = _named_parameters(self.RpcMetaExec.get_config)
        self.assertTrue({"filter_xml", "options"} <= named, named)
        expected = mock.call(filter_xml=S.INVENTORY_FILTER, options=dict(S.CONFIG_OPTIONS))

        user_cls = self.autospec_device()
        self.open_user_session(user_cls).get_configuration(S.INVENTORY_FILTER)
        local_cls = self.autospec_device()
        with mock.patch.object(S, "_import_pyez", return_value=local_cls):
            S.PyEzLocalSession("lab-token", 30).get_configuration(S.INVENTORY_FILTER)
        for device_cls in (user_cls, local_cls):
            get_config = device_cls.return_value.rpc.get_config
            self.assertEqual(get_config.call_args_list, [expected])
            # get_config also takes **kwargs, so check each keyword is a named parameter, not swallowed.
            self.assertTrue(set(get_config.call_args[1]) <= named)

    def test_the_local_device_is_made_with_no_arguments(self) -> None:
        device_cls = self.autospec_device()
        with mock.patch.object(S, "_import_pyez", return_value=device_cls):
            S.PyEzLocalSession("lab-token", 30).get_configuration(S.INVENTORY_FILTER)
        device_cls.assert_called_once_with()
        dev = device_cls.return_value
        dev.__enter__.assert_called_once_with()
        dev.__exit__.assert_called_once_with(None, None, None)
        self.assertEqual(dev.timeout, 30)
        inspect.signature(self.Device).bind()  # no required parameter

    def test_no_arguments_means_the_local_device_only_on_junos(self) -> None:
        """Device() is the local device only where PyEZ detects Junos (ON_JUNOS); elsewhere it refuses
        rather than connecting somewhere. Constructing it opens no connection."""

        class OnJunos(self.Device):  # type: ignore[misc,name-defined]
            ON_JUNOS = True

        local = OnJunos()
        self.assertEqual(local._hostname, "localhost")
        self.assertIsNone(local._auth_user)
        self.assertIsNone(local._auth_password)
        self.assertIsNone(local._ssh_config)  # no ~/.ssh/config of the daemon account is read
        self.assertIs(self.Device.ON_JUNOS, False)  # this workstation
        with self.assertRaises(ValueError):
            self.Device()


if __name__ == "__main__":
    unittest.main()
