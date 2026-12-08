"""``jwicket-install open``: how to reach J-Wicket once it is installed (Spec 006 sections 6.2 step 4 and
7.5, UI-006-06). LAB ONLY.

``open`` prints the way in from this workstation's install record: ``https://<listen address>:<port>/``
and the SHA-256 fingerprint of the certificate the installer made, in the colon form browsers and
openssl print, to compare before accepting the self-signed certificate. The executor also reads
``GET /api/session`` there with the certificate pinned (C8's read) to say whether it answers.

The other access mode, ``--access tunnel`` (127.0.0.1 behind 'ssh -L'), was withdrawn by the owner on
2026-12-08 (governance D27): SSH forwarding can be locked down, and a lab SRX4100 running Junos
25.2R1-S1.4 refused it. For a record of an earlier tunnel install, ``open`` says so and how to move it to
TLS; it prints no 'ssh -L' line. This module was ``tunnel.py`` until then.

Pure: no I/O. The record is the workstation receipt (spec 7.10), found by the device's verified host key.
"""

from __future__ import annotations

from typing import Optional, Tuple

from . import plan

NO_RECORD = (
    "This workstation has no install record for this device (its records are keyed by the device's SSH host "
    "key). Browse to https://<listen address>:<port>/ and compare the certificate's SHA-256 fingerprint with "
    "the one the install printed."
)


def reach_lines(record: Optional[plan.Receipt], *, port: Optional[int] = None) -> Tuple[str, ...]:
    """What ``open`` prints for ``record`` (``port`` overrides the recorded daemon port)."""
    if record is None:
        return (NO_RECORD,)
    daemon_port: int = plan.DEFAULT_PORTS.get(record.access, plan.DEFAULT_PORT)
    if port is not None:
        daemon_port = port
    elif record.port is not None:
        daemon_port = record.port
    if record.access == "tls" and record.listen_address is not None:
        url = plan.listen_url(record.listen_address, daemon_port)
        where = f" (routing instance {record.routing_instance})" if record.routing_instance else ""
        if record.tls_cert_sha256 is None:
            fingerprint = "not recorded: compare it with the one the install printed"
        else:
            fingerprint = plan.fingerprint_display(record.tls_cert_sha256)
        lines = (
            f"J-Wicket {record.bundle_version} listens with TLS on "
            f"{plan.host_port(record.listen_address, daemon_port)}{where}.",
            f"Browse to {url} from a host that reaches that address. The certificate is self-signed: accept it "
            f"only if the browser shows this SHA-256 fingerprint: {fingerprint}",
        )
        expiry = plan.certificate_expiry(record.tls_cert_not_after)
        return lines + ((f"Warning: {expiry}.",) if expiry is not None else ())
    return (
        f"J-Wicket {record.bundle_version} listens on {plan.LOOPBACK}:{daemon_port} on the device only: "
        f"{plan.TUNNEL_WITHDRAWN}.",
    )
