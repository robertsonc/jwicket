"""Spec 004 5.9 (#166): the reported RPC attempts against what the fake device received.

The lab driver reads a real fixture server over HTTP. The device's own call log is the independent
count: nothing here derives the expected numbers from the server's or the driver's accounting.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Tuple
from unittest.mock import patch

from jwicket import api, live, pressure
from jwicket.junos.errors import RpcDenied, RpcTimeout, SessionLost
from jwicket.web.http import COOKIE_PLAIN

from test_live import SUMMARY_OK, LiveHttpBase, SessionsDevice, csrf_token, xml
from test_re_load_phase2 import load

ADDRESS = "198.51.100.77"
FILTER = f"?src={ADDRESS}&dport=8443"
NONE = {"summary": 0, "gauge": 0, "list": 0}
OVER = live.sessmod.MAX_UNFILTERED + 1


def summary(n: int) -> Any:
    return xml(SUMMARY_OK.format(n=n))


def matching(n: int) -> Any:
    return xml(
        f"<flow-session-information><displayed-session-valid>{n}</displayed-session-valid>"
        f"<displayed-session-count>{n}</displayed-session-count></flow-session-information>"
    )


class RpcCountTests(LiveHttpBase):
    def setUp(self) -> None:
        super().setUp()
        self.lab = load("re_load_phase2")
        self.device = SessionsDevice(summary(12), filtered_summary=matching(3))
        token, self.session = self.app.sessions.create(
            user="op", backend="fixture", device=self.device, source="127.0.0.1"
        )
        cookie = f"{COOKIE_PLAIN}={token}"
        self.op = self.lab.Operator(f"http://127.0.0.1:{self.port}", "op", "x", self.lab.PinnedContext("00" * 32))
        # The fixture server is plain HTTP on loopback, so no proxy and no certificate pin apply.
        self.op.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.op.opener.addheaders = [("Cookie", cookie)]
        self.op.csrf = csrf_token(self.app, cookie)

    def device_log(self, since: int = 0) -> Dict[str, int]:
        """Classify the calls the device received by summary flag and filters, as a lab log would be."""
        counts = dict(NONE)
        for name, params in self.device.calls[since:]:
            self.assertEqual(name, "get-flow-session-information")
            filtered = "destination_port" in params
            if not params.get("summary"):
                counts["list"] += 1
            else:
                counts["gauge" if self.filtering and not filtered else "summary"] += 1
        return counts

    def read(self, query: str, after: float = 5.0) -> Tuple[Dict[str, Any], Dict[str, int]]:
        """One driver read, and what the device received for it."""
        self.clock.now += after
        self.filtering = bool(query)
        since = len(self.device.calls)
        return self.lab.summarize(self.op.sessions(query)), self.device_log(since)

    def check(self, brief: Dict[str, Any], received: Dict[str, int], status: str,
              expected: Tuple[int, int, int]) -> None:
        self.assertEqual((brief["status"], brief["table_status"]), (200, status))
        self.assertEqual(received, dict(zip(NONE, expected)))
        self.assertEqual(brief["rpc_attempts"], received)
        self.assertEqual(brief["new_rpc_attempts"], sum(received.values()))

    def test_full_filtered_and_refused_reads_match_the_device_log(self) -> None:
        self.check(*self.read(""), "ok", (1, 0, 1))
        # The unfiltered read's own summary is the gauge, so a filtered read soon after adds none.
        self.check(*self.read(FILTER), "ok", (1, 0, 1))
        self.check(*self.read(FILTER, after=live.GAUGE_TTL_S), "ok", (1, 1, 1))
        self.device.summary = summary(OVER)
        self.device.filtered_summary = matching(OVER)
        self.check(*self.read(""), "refused", (1, 0, 0))
        self.check(*self.read(FILTER, after=live.GAUGE_TTL_S), "refused", (1, 1, 0))

    def test_failed_calls_at_each_stage_match_the_device_log(self) -> None:
        self.device.summary = RpcTimeout("gauge timed out")
        # A gauge that fails is not kept, so the next filtered read tries it again.
        for _ in range(2):
            brief, received = self.read(FILTER)
            self.check(brief, received, "ok", (1, 1, 1))
            self.assertEqual(brief["summary_status"], "failed")
        self.device.filtered_summary = RpcTimeout("summary timed out")
        self.check(*self.read(FILTER), "count-unknown", (1, 1, 0))
        self.device.summary = summary(12)
        self.device.filtered_summary = matching(3)
        self.device.listing = RpcTimeout("list timed out")
        self.check(*self.read(FILTER), "failed", (1, 1, 1))
        self.device.listing = RpcDenied("list denied")
        self.check(*self.read(""), "denied", (1, 0, 1))
        self.device.summary = RpcDenied("summary denied")
        self.check(*self.read(""), "denied", (1, 0, 0))

    def test_shared_reads_count_once_by_sample_and_add_nothing_on_delivery(self) -> None:
        started, release = threading.Event(), threading.Event()
        rpc, wait = self.device.rpc, api._wait_for_read

        def hold_list(name: str, **params: Any) -> Any:
            if not params.get("summary"):
                started.set()
                release.wait(5)
            return rpc(name, **params)

        def joined(*args: Any) -> Any:
            release.set()
            return wait(*args)

        self.filtering = True
        self.clock.now += 5
        with patch.object(self.device, "rpc", hold_list), patch.object(api, "_wait_for_read", joined), \
                ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(self.op.sessions, FILTER)
            try:
                self.assertTrue(started.wait(5))
                replies = [self.op.sessions(FILTER)]
            finally:
                release.set()
            replies.insert(0, first.result())
        replies.append(self.op.sessions(FILTER))  # inside the reuse window: a cache hit
        deliveries = [self.lab.summarize(r) for r in replies]
        self.assertEqual([(b["reused"], b["joined"]) for b in deliveries],
                         [(False, False), (True, True), (True, False)])
        self.assertEqual(self.device_log(), {"summary": 1, "gauge": 1, "list": 1})
        self.assertEqual(len({b["sample_id"] for b in deliveries}), 1)
        for brief in deliveries:
            self.assertEqual(brief["rpc_attempts"], self.device_log())
            self.assertEqual(brief["timing_ms"], deliveries[0]["timing_ms"])
        self.assertEqual([b["new_rpc_attempts"] for b in deliveries], [3, 0, 0])

    def test_mixed_window_totals_by_sample_and_by_delivery_both_equal_the_device_log(self) -> None:
        self.filtering = True
        briefs: List[Dict[str, Any]] = []
        steps: Tuple[Tuple[Any, Any, float], ...] = (
            (matching(3), None, 5), (matching(3), None, 0.5), (matching(OVER), None, 5),
            (matching(3), RpcTimeout("slow"), 30), (RpcDenied("no"), None, 5), (matching(3), None, 5),
        )
        listing = self.device.listing
        for counted, answer, after in steps:
            self.device.filtered_summary, self.device.listing = counted, answer or listing
            briefs.append(self.read(FILTER, after=after)[0])
        self.assertEqual([b["table_status"] for b in briefs],
                         ["ok", "ok", "refused", "failed", "filter-rejected", "ok"])
        by_sample = {b["sample_id"]: b["rpc_attempts"] for b in briefs}
        self.assertEqual(len(by_sample), 5)  # the second delivery was a cache hit
        actual = self.device_log()
        self.assertEqual({k: sum(c[k] for c in by_sample.values()) for k in NONE}, actual)
        self.assertEqual(actual, {"summary": 5, "gauge": 2, "list": 3})
        self.assertEqual(sum(b["new_rpc_attempts"] for b in briefs), len(self.device.calls))

    def test_http_errors_after_device_work_are_unknown_not_zero(self) -> None:
        """An HTTP error carries no counts (Spec 004 5.9), though the device did receive calls. Those calls
        are the part of an RPC log that the reported attempts cannot account for."""
        def unknown(result: Tuple[Dict[str, Any], Dict[str, int]], status: int, reason: str,
                    expected: Tuple[int, int, int]) -> None:
            brief, received = result
            self.assertEqual((brief["status"], brief["reason"]), (status, reason))
            self.assertEqual(received, dict(zip(NONE, expected)))
            self.assertEqual((brief["sample_id"], brief["rpc_attempts"], brief["new_rpc_attempts"]), (None, {}, None))

        self.app._list_slot.acquire()
        try:
            with patch.object(api, "LIST_WAIT_S", 0.01):
                unknown(self.read(FILTER), 429, "busy", (1, 1, 0))
        finally:
            self.app._list_slot.release()

        with patch.object(live, "_level", return_value=pressure.HIGH):
            self.device.filtered_summary = matching(pressure.P14_FILTERED_CAP + 1)
            unknown(self.read(FILTER), 429, "pressure", (1, 0, 0))

        self.device.filtered_summary = matching(3)
        self.device.listing = SessionLost("lost")
        unknown(self.read(FILTER), 401, "session-lost", (1, 0, 1))

    def test_diagnostics_and_driver_records_hold_no_rows_filters_or_addresses(self) -> None:
        written: List[Dict[str, Any]] = []

        class Memory:
            def write(self, record: Dict[str, Any]) -> None:
                written.append(record)

        stop = threading.Event()
        headers: List[str] = []
        metas: List[Dict[str, Any]] = []
        send = self.op.sessions

        def once(query: str) -> Any:
            stop.set()
            return send(query)

        for listing in (self.device.listing, RpcTimeout(f"timeout reading {ADDRESS}")):
            self.device.listing = listing
            self.clock.now += 5
            stop.clear()
            with patch.object(self.op, "sessions", once):
                self.lab.poll(self.op, "3:filtered", FILTER, time.monotonic() + 30, Memory(), stop)
            _, sent, data = self.get("/api/sessions" + FILTER, self.op.opener.addheaders[0][1])
            self.assertTrue(data["meta"]["reused"])
            headers.append(sent["server-timing"])
            metas.append(data["meta"])
        self.assertEqual([r["table_status"] for r in written], ["ok", "failed"])
        for record in written:
            text = json.dumps(record)
            self.assertNotRegex(text, r"\d+\.\d+\.\d+\.\d+")
            self.assertNotIn(8443, record.values())
            for key, value in record.items():
                # Only numbers, flags, known codes and the opaque ID; no nested free text.
                if isinstance(value, dict):
                    self.assertIn(key, ("timing_ms", "thread_cpu_ms", "unattributed_ms", "rpc_attempts"))
                    self.assertTrue(all(isinstance(n, (int, float)) for n in value.values()), key)
                else:
                    self.assertIsInstance(value, (str, int, float, type(None)), key)
        stages = {"summary_rpc", "gauge_rpc", "list_wait", "list_rpc", "normalize", "read_total"}
        for meta in metas:
            self.assertRegex(meta["sample_id"], r"^[0-9a-f]{32}$")
            self.assertLessEqual(set(meta["timing_ms"]), stages)
            self.assertLessEqual(set(meta["thread_cpu_ms"]), stages)
            self.assertEqual(set(meta["rpc_attempts"]), set(NONE))
            measured = [*meta["timing_ms"].values(), *meta["thread_cpu_ms"].values(), *meta["rpc_attempts"].values()]
            self.assertTrue(all(isinstance(n, (int, float)) for n in measured))
        for header in headers:
            self.assertTrue(re.fullmatch(r"encode;dur=\d+\.\d{3}(, encode-thread-cpu;dur=\d+\.\d{3})?", header), header)
