"""Two replies J-Wicket does not send, recorded on a lab SRX4100 (Junos 25.2R1-S1.4) as evidence.

``get-chassis-high-availability-information`` (``show chassis high-availability information``) and
``get-authorization-information`` (``show cli authorization``) were read at the CLI with
``| display xml`` as a super-user-class account on 9 December 2026
(tests/fixtures/recorded-srx4100-25.2R1-S1.4/SOURCE.md;
docs/evidence/2026-12-09-srx4100-reads/README.md). Neither RPC is in ``ALLOWED_RPCS``. These tests
pin what the replies hold and how J-Wicket's existing parsers and error patterns read them today, so
that a later reviewed change that allowlists either RPC starts from the recorded shape. How a
read-only-class account is answered was not recorded.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any, List
from xml.etree import ElementTree

from jwicket.junos import facts
from jwicket.junos.errors import RpcDenied, RpcFailed, RpcUnsupported, classify, classify_text
from jwicket.junos.session import ALLOWED_RPCS, check_rpc
from jwicket.junos.xmlutil import kid, kids, local, text, text_of

REC = Path(__file__).resolve().parent / "fixtures" / "recorded-srx4100-25.2R1-S1.4"
HA = "get-chassis-high-availability-information-not-configured"
AUTH = "get-authorization-information-super-user"
XNM = "http://xml.juniper.net/xnm/1.1/xnm"
HA_MESSAGE = "error: chassis high-availability mode not configured"


def whole(name: str) -> Any:
    return ElementTree.parse(REC / f"{name}.xml").getroot()


def payload(name: str) -> Any:
    """The reply body without the CLI's trailing <cli> element.

    These files are CLI ``| display xml`` output. Whether NETCONF returns the HA error in the reply
    body, as it does for the recorded cluster read, or as an rpc-error that PyEZ raises is not
    recorded; the tests below read the body one way and the message the other.
    """
    found = [k for k in kids(whole(name)) if local(k.tag) != "cli"]
    if len(found) != 1:
        raise AssertionError(f"{name}: expected one payload element, found {len(found)}")
    return found[0]


class RpcError(Exception):
    """Stands in for PyEZ's RpcError, which classify() recognises by message, not by import."""


class NotAllowlistedTests(unittest.TestCase):
    def test_neither_recorded_rpc_can_be_sent(self) -> None:
        # Adding either is a reviewed change (CONTRIBUTING.md), which updates this test.
        for rpc in ("get-chassis-high-availability-information", "get-authorization-information"):
            with self.subTest(rpc=rpc):
                self.assertNotIn(rpc, ALLOWED_RPCS)
                with self.assertRaises(RpcFailed):
                    check_rpc(rpc)


class HighAvailabilityReplyTests(unittest.TestCase):
    def test_reply_is_an_error_from_jsrpd(self) -> None:
        self.assertEqual([local(k.tag) for k in kids(whole(HA))], ["error", "cli"])
        error = payload(HA)
        self.assertEqual(error.tag, f"{{{XNM}}}error")
        self.assertEqual([local(k.tag) for k in kids(error)], ["parse", "source-daemon", "message"])
        self.assertEqual(text(error, "source-daemon"), "jsrpd")
        self.assertEqual(text(error, "message"), HA_MESSAGE)

    def test_cluster_parser_does_not_read_it_as_standalone(self) -> None:
        # The same daemon answers get-chassis-cluster-status on this device with "Chassis cluster is
        # not enabled", which facts.cluster reads as standalone. If this error also arrives in the
        # reply body (not recorded over NETCONF), it must not pass for that.
        with self.assertRaises(RpcFailed) as caught:
            facts.cluster(payload(HA))
        self.assertNotIsInstance(caught.exception, (RpcUnsupported, RpcDenied))

    def test_error_patterns_read_not_configured_as_failed(self) -> None:
        # Today's narrow patterns know "not enabled" and "permission denied", not "not configured".
        # Whether this reply means "standalone", "unsupported" or something else is not decided.
        for got in (classify_text(HA_MESSAGE), classify(RpcError(HA_MESSAGE))):
            with self.subTest(kind=type(got).__name__):
                self.assertIs(type(got), RpcFailed)
                self.assertEqual(got.kind, "failed")


class AuthorizationReplyTests(unittest.TestCase):
    def permissions(self) -> List[Any]:
        return list(kids(kid(payload(AUTH), "user-permission-list"), "user-permission-entry"))

    def test_reply_names_the_caller_and_class(self) -> None:
        info = payload(AUTH)
        self.assertEqual(local(info.tag), "authorization-information")
        self.assertEqual([local(k.tag) for k in kids(info)],
                         ["user-information", "user-permission-list", "command-authorization"])
        self.assertEqual(text(kid(info, "user-information"), "user"), "jwicket")
        self.assertEqual(text(kid(info, "user-information"), "user-class"), "super-user")

    def test_permission_bits_are_listed_one_entry_each(self) -> None:
        entries = self.permissions()
        names = [text(e, "permission-type") for e in entries]
        self.assertEqual(len(names), 44)
        self.assertEqual(len(set(names)), 44, "no permission is listed twice")
        for entry in entries:
            with self.subTest(permission=text(entry, "permission-type")):
                self.assertEqual([local(k.tag) for k in kids(entry)], ["permission-type", "permission-type-help"])
                self.assertTrue(text(entry, "permission-type-help"))
        # The super-user class is listed as its bits plus all-control, not as a single "all".
        self.assertNotIn("all", names)
        for bit in ("view", "view-configuration", "secret", "security", "maintenance", "shell", "all-control"):
            self.assertIn(bit, names)

    def test_allow_and_deny_expressions_are_reported(self) -> None:
        command = kid(payload(AUTH), "command-authorization")
        self.assertEqual({local(k.tag): text_of(k) for k in kids(command)},
                         {"allow-command": "none", "deny-command": "none",
                          "allow-config": "none", "deny-config": "none"})

    def test_reply_names_no_logical_or_tenant_system(self) -> None:
        # This reply names neither. Whether it names one for a caller bound to a logical or tenant
        # system is unknown: no such account was read.
        tags = {local(e.tag) for e in payload(AUTH).iter()}
        self.assertFalse({t for t in tags if "logical" in t or "tenant" in t or "lsys" in t})


if __name__ == "__main__":
    unittest.main()
