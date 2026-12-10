#!/usr/bin/env python3
"""Read-only external M4 C8 verifier. Never sends HTTP before exact leaf pin matches.

Run only against an authorized lab management IPv4. No device configuration,
credentials, cookies, trust store modification, SSH or proxy. Python 3.7+.
This matches C8's certificate-pin trust model, not general CA/hostname PKI;
verify the independently captured certificate's SAN and validity separately.
"""
import argparse
import hashlib
import hmac
import http.client
import ipaddress
import json
import re
import socket
import ssl
import sys

PORT = 9443
MAX_RESPONSE = 65536


def verify(address, version, build, fingerprint):
    ip = ipaddress.IPv4Address(address)
    if (str(ip) != address or ip.is_unspecified or ip.is_loopback or
            ip.is_multicast or ip.is_link_local or ip.is_reserved):
        raise ValueError("use the actual canonical lab management IPv4 address")
    if not re.fullmatch(r"[0-9a-fA-F]{16}", build):
        raise ValueError("build must be the first 16 hex characters of payload_sha256")
    if not version or any(c.isspace() for c in version):
        raise ValueError("supply the exact bundle version without the tag's v prefix")
    if not (re.fullmatch(r"[0-9a-fA-F]{64}", fingerprint) or
            re.fullmatch(r"(?:[0-9a-fA-F]{2}:){31}[0-9a-fA-F]{2}", fingerprint)):
        raise ValueError("pin must be 64 hex digits or 32 colon-separated hex pairs")
    pin = fingerprint.replace(":", "").lower()
    # A self-signed certificate is authenticated by an out-of-band SHA-256 pin.
    # Never send an application request until that exact certificate matches.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    with socket.create_connection((address, PORT), timeout=5) as raw:
        raw.settimeout(10)
        with context.wrap_socket(raw, server_hostname=address) as tls:
            peer = tls.getpeercert(binary_form=True)
            if not peer:
                raise ValueError("NO PEER CERTIFICATE: no HTTP request sent")
            actual = hashlib.sha256(peer).hexdigest()
            if not hmac.compare_digest(actual, pin):
                raise ValueError("PIN MISMATCH: expected {}, got {}; no HTTP request sent".format(pin, actual))
            tls_version = tls.version()
            if tls_version not in ("TLSv1.2", "TLSv1.3"):
                raise ValueError("unexpected TLS protocol: {}; no HTTP request sent".format(tls_version))
            # Use this already authenticated socket for the one fixed request.
            # HTTPResponse does not reconnect or follow redirects.
            request = ("GET /api/session HTTP/1.1\r\nHost: {}:{}\r\n"
                       "Accept: application/json\r\nConnection: close\r\n\r\n").format(address, PORT)
            tls.sendall(request.encode("ascii"))
            response = http.client.HTTPResponse(tls)
            try:
                response.begin()
                if response.status != 200:
                    raise ValueError("HTTP {} (expected 200)".format(response.status))
                data = response.read(MAX_RESPONSE + 1)
                if len(data) > MAX_RESPONSE:
                    raise ValueError("response exceeded {} bytes".format(MAX_RESPONSE))
                result = json.loads(data.decode("utf-8"))
                if not isinstance(result, dict):
                    raise ValueError("expected a JSON object")
                if result.get("version") != version:
                    raise ValueError("version mismatch: expected {!r}, got {!r}".format(version, result.get("version")))
                if result.get("build") != build.lower():
                    raise ValueError("build mismatch: expected {!r}, got {!r}".format(build.lower(), result.get("build")))
                return {"status": "PASS", "address": address, "port": PORT,
                        "tls_version": tls_version, "certificate_sha256": actual,
                        "http_status": response.status, "version": version,
                        "build": build.lower()}
            finally:
                response.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("address", help="authorized lab management IPv4")
    parser.add_argument("version", help="bundle version, e.g. 0.1.0.devN")
    parser.add_argument("build", help="first 16 payload SHA-256 hex digits")
    parser.add_argument("fingerprint", help="independently captured on-box SHA-256 certificate fingerprint")
    args = parser.parse_args()
    try:
        report = verify(args.address, args.version, args.build, args.fingerprint)
    except (OSError, ValueError, http.client.HTTPException) as exc:
        print("FAIL: {}".format(exc), file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
