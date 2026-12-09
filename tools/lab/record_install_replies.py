"""Lab only: record the workstation installer's read replies from a lab device (Q-INST-01).

The installer's fixtures (tests/fixtures/install/) are synthetic. This tool reads the same replies from
a real lab device, so recorded sets can sit beside them. It runs on a workstation or the lab server,
never on the device, and is not part of the bundle or the installer wheel. It uses the installer's own
PyEZ stack (requirements-install.txt) and the installer's constants, imported from this checkout's
``tools/jwicket_install``.

What it sends, and nothing else: the closed tuple ``FIXED_REQUESTS``, built once from the installer's
constants, plus ``get-rollback-information`` for one chosen history entry ``n`` in both argument orders
(``rollback_requests``). These are the preflight's reads (``workstation.Executor._preflight`` and
``_delta``), the extension-service status read of the steps after it, and one extra rollback read that
the installer never sends:

* the facts reads: ``get-software-information`` (also the Junos release for SOURCE.md),
  ``get-chassis-cluster-status``, ``get-chassis-inventory`` and the flow-session summary;
* ``get-configuration`` of the committed database, raw and with ``inherit="inherit"``, each with the
  installer's select-only filter ``transport.CONFIG_FILTER`` and nothing else;
* ``get-commit-information``;
* ``file-list detail`` of ``plan.READ_DIRS`` and ``plan.S1_SCRIPT_DIRS``;
* ``get-sha256-checksum-information`` of the files whose checksums the preflight reads (the three
  J-Wicket JET files, ``jwicket.ini`` and ``tls.crt``; never ``tls.key``);
* the extension-service status of ``jwicket.py``, which the steps after the preflight read
  (``transport.read_jet_status``: the health checks, upgrade, restart, status and uninstall):
  ``jet-application-status`` and the installer's fixed fallback, the ``command`` RPC with
  ``transport.JET_STATUS_COMMAND``;
* ``get-rollback-information`` with ``rollback`` n and ``compare`` n+1, the installer's order
  (``workstation.Executor._delta``; ``op_template.OpExecutor._delta`` sends the same on the box). It
  gave what entry n added as ``+`` on vSRX 24.4R2.21 over NETCONF and on SRX4100 25.2R1-S1.4 through
  the CLI (docs/evidence/2026-12-09-srx4100-rollback-direction). Then the other order, ``rollback``
  n+1 and ``compare`` n: the extra read the installer never sends, kept for the direction check. Side
  by side, the two replies show which order gives entry n's own change over NETCONF on the release
  recorded.

``check_request`` is the one choke point. It runs on every request before any connection is made, and
again in ``PyezChannel.send`` before the request leaves. It refuses ``file-show`` (it reads any file the
account can), any ``get-configuration`` without the fixed filter (never the whole configuration), any
name or argument that ``transport.check_rpc`` refuses as a read (every write), and anything that is not
one of the fixed requests. There is no option that adds a request.

Trust and credentials, as ``tools/lab/signin_matrix.py`` and the installer do them:

* The device's SSH host key must match the SHA-256 fingerprint given with ``--host-key`` (the form
  ``ssh-keygen -l`` prints). It is read with a bare key exchange, where nothing is sent but the key
  exchange; on a mismatch the tool stops. NETCONF is then opened through PyEZ with
  ``hostkey_verify=True`` and a generated SSH configuration that trusts only that key
  (``hostkeys.pinned_files``), so a session that presents another key is refused before any request.
* An SSH agent or key (``--identity-file``) by default; a password only from a ``getpass`` prompt
  (``--password-prompt``) or from an env file (``--env-file``: ``JWICKET_<ROLE>_USERNAME`` and
  ``JWICKET_<ROLE>_PASSWORD``, the names signin_matrix.py reads), which must be a private file of this
  account (mode 0600: anything readable or writable by group or others is refused). No password is
  ever taken from the command line, written, logged or printed.

What it writes, in the new directory given with ``--out`` (created 0700, files 0600, never
overwritten): one file per reply, named as in tests/fixtures/install/README.md, holding the whole
``<rpc-reply>`` as ncclient received it, after redaction; and ``SOURCE.md``, one row per request (file,
request, arguments, account class, Junos release, date), which rollback read is the installer's order,
and the exact request XML. Redaction masks the text of every element named in ``state.SECRET_LEAVES``
(the parser's own list); in configuration text (the rollback deltas' ``<configuration-output>``, a
command's ``<output>``), the value of every statement named there and every value on a line Junos marks
``## SECRET-DATA``; Junos ``$8$`` and ``$9$`` secrets and crypt-style hashes (``$6$`` and the like); and
the user part of URLs. It then parses the result and refuses to write a reply in which any of them is
left. Identifiers (host name, serial numbers, addresses, account names) are kept as the device sent
them: review the files before committing any.

The rollback deltas are the one reply no select-only filter bounds: they hold whatever history entry n
changed. ``--rollback-sequence`` has no default, so the operator chooses an entry whose change they know,
and the owner reads both deltas line by line, for secrets in a form the tool does not know as well as
for identifiers, before a set is committed.

Run it (the installer's virtual environment has PyEZ; ``make install-tool`` makes it)::

    ~/.local/share/jwicket-install/bin/python tools/lab/record_install_replies.py \\
        --host <lab device> --user <account> --account-class super-user \\
        --host-key SHA256:<fingerprint> --rollback-sequence <n> --out <new directory>

Exit 0 when every request was answered and written (an error reply is an answer, and is recorded);
1 when the host key did not match, NETCONF did not open, or a reply was not recorded or not written; 2
on a usage error. Running it against a lab device is a device read the owner approves first.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import getpass
import hashlib
import hmac
import os
import re
import shutil
import stat
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Sequence, Tuple, Union
from xml.sax.saxutils import escape, quoteattr

TOOLS = Path(__file__).resolve().parent.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))  # this checkout's installer, ahead of any installed wheel

import jwicket_install  # noqa: E402 - tools/ must be on sys.path first
from jwicket_install import hostkeys, plan, state, transport  # noqa: E402

ArgValue = Union[str, bool]
HostKey = Tuple[str, bytes]

# As jwicket_install.cli.HOST_RE: a host name or IPv4 address, never user@ or a path.
HOST_RE = re.compile(r"^(?:[A-Za-z0-9][A-Za-z0-9._-]{0,252}|[0-9]{1,3}(?:\.[0-9]{1,3}){3})\Z")
ACCOUNT_CLASS_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
ROLE_RE = re.compile(r"^[a-z][a-z0-9]{0,15}\Z")
# Key types a known_hosts line names; --host-key-type steers the key exchange to one of them.
HOST_KEY_TYPES = ("ssh-ed25519", "ecdsa-sha2-nistp256", "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521", "ssh-rsa")
REDACTED = "REDACTED"
SOURCE_FILE = "SOURCE.md"


class Refused(ValueError):
    """A request the recorder never sends. Raised before anything is sent."""


class RedactionError(ValueError):
    """A reply that could not be parsed, or still holds secret material after redaction: not written."""


def utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- the fixed requests -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Request:
    """One request, every part fixed. ``args`` are INSTALL_RPCS argument names (True: an empty element)
    in the order PyEZ sends them; ``attributes`` and a filter ``body`` belong to get-configuration only,
    and the ``command`` RPC's ``body`` is its fixed CLI text."""

    file: str
    rpc: str
    args: Tuple[Tuple[str, ArgValue], ...] = ()
    attributes: Tuple[Tuple[str, str], ...] = ()
    body: str = ""
    note: str = ""

    def xml(self) -> str:
        """The request element exactly as it is sent (without the <rpc> wrapper ncclient adds)."""
        attrs = "".join(f" {name}={quoteattr(value)}" for name, value in self.attributes)
        inner: List[str] = []
        for name, value in self.args:
            inner.append(f"<{name}/>" if value is True else f"<{name}>{escape(str(value))}</{name}>")
        if self.rpc == "get-configuration":
            inner.append(self.body)
        elif self.body:
            inner.append(escape(self.body))
        if not inner:
            return f"<{self.rpc}{attrs}/>"
        return f"<{self.rpc}{attrs}>{''.join(inner)}</{self.rpc}>"

    def arguments(self) -> str:
        """The arguments for SOURCE.md, in words."""
        if self.rpc == "get-configuration":
            options = ", ".join(f'{name}="{value}"' for name, value in self.attributes)
            digest = hashlib.sha256(self.body.encode("utf-8")).hexdigest()[:12]
            return f"{options}; filter `transport.CONFIG_FILTER` (SHA-256 {digest}...)"
        if self.rpc == "command":
            return f"`{self.body}`"
        parts = [name if value is True else f"{name} `{value}`" for name, value in self.args]
        return ", ".join(parts) or "none"


def _list_file(directory: str) -> str:
    """tests/fixtures/install's name for a file-list reply: /var/db/scripts/jet -> file-list-var-db-scripts-jet.xml."""
    return "file-list-" + directory.strip("/").replace("/", "-") + ".xml"


# The files whose checksums the preflight reads (workstation.Executor._preflight): the J-Wicket JET files,
# the settings and the certificate. Never the key: its checksum is not read (OPX-04).
CHECKSUM_PATHS: Tuple[str, ...] = (
    *(f"{plan.JET_DIR}/{name}" for name in plan.JWICKET_JET_FILES),
    plan.SETTINGS_PATH,
    plan.TLS_CERT_PATH,
)
CONFIG_ATTRIBUTES: Tuple[Tuple[Tuple[str, str], ...], ...] = (
    (("database", "committed"),),
    (("database", "committed"), ("inherit", "inherit")),
)

FIXED_REQUESTS: Tuple[Request, ...] = (
    Request("software-information.xml", "get-software-information"),
    Request("chassis-cluster-status.xml", "get-chassis-cluster-status"),
    Request("chassis-inventory.xml", "get-chassis-inventory"),
    Request("flow-session-summary.xml", "get-flow-session-information", (("summary", True),)),
    Request("config-raw.xml", "get-configuration", attributes=CONFIG_ATTRIBUTES[0], body=transport.CONFIG_FILTER),
    Request("config-inherited.xml", "get-configuration", attributes=CONFIG_ATTRIBUTES[1], body=transport.CONFIG_FILTER),
    Request("commit-information.xml", "get-commit-information"),
    *(
        Request(_list_file(d), "file-list", (("detail", True), ("path", d)))
        for d in (*plan.READ_DIRS, *plan.S1_SCRIPT_DIRS)
    ),
    *(
        Request(f"sha256-{p.rpartition('/')[2]}.xml", "get-sha256-checksum-information", (("path", p),))
        for p in CHECKSUM_PATHS
    ),
    Request("jet-application-status.xml", "jet-application-status", (("application-name", plan.DAEMON_FILE),)),
    Request("jet-status-command.xml", "command", body=transport.JET_STATUS_COMMAND, note="the installer's fallback"),
)
# The oldest entry whose delta can be read: n+1 must be a rollback Junos keeps (workstation.Executor._delta).
MAX_SEQUENCE = transport.MAX_ROLLBACK - 1
INSTALLER_ORDER = "the installer's order"
OTHER_ORDER = "the extra read the installer never sends, kept for the direction check"


def rollback_requests(sequence: int) -> Tuple[Request, Request]:
    """History entry ``sequence``'s delta both ways: (rollback n, compare n+1) as the installer sends it
    (workstation.Executor._delta), then (rollback n+1, compare n), the extra read the installer never
    sends, kept for the direction check."""
    if isinstance(sequence, bool) or not isinstance(sequence, int) or not 0 <= sequence <= MAX_SEQUENCE:
        raise Refused(f"the rollback sequence must be a whole number from 0 to {MAX_SEQUENCE}")
    newer, older = str(sequence), str(sequence + 1)
    return (
        Request(
            f"rollback-{newer}-compare-{older}.xml",
            "get-rollback-information",
            (("rollback", newer), ("compare", older)),
            note=INSTALLER_ORDER,
        ),
        Request(
            f"rollback-{older}-compare-{newer}.xml",
            "get-rollback-information",
            (("rollback", older), ("compare", newer)),
            note=OTHER_ORDER,
        ),
    )


ALLOWED_REQUESTS: FrozenSet[Request] = frozenset(
    (*FIXED_REQUESTS, *(r for n in range(MAX_SEQUENCE + 1) for r in rollback_requests(n)))
)
# file-show reads any file the account can read; the recorder never sends it, whatever its argument.
REFUSED_RPCS = frozenset({"file-show"})


def requests_for(sequence: int) -> Tuple[Request, ...]:
    """Everything one run sends, in order."""
    return (*FIXED_REQUESTS, *rollback_requests(sequence))


def check_request(request: Request) -> None:
    """The choke point: raise Refused unless ``request`` is one of the fixed reads. Nothing is sent first."""
    if not isinstance(request, Request):
        raise Refused("only a recorder Request can be sent")
    if request.rpc in REFUSED_RPCS:
        raise Refused(f"{request.rpc} is never sent: it reads any file the account can read")
    if request.rpc == "get-configuration" and (
        request.body != transport.CONFIG_FILTER or request.attributes not in CONFIG_ATTRIBUTES or request.args
    ):
        raise Refused(
            "get-configuration is sent only with the installer's select-only filter (transport.CONFIG_FILTER) "
            "and the committed database: never the whole configuration"
        )
    try:
        transport.check_rpc(request.rpc, dict(request.args), "read")
    except ValueError as exc:
        raise Refused(f"{exc}; the recorder sends reads only") from exc
    if request not in ALLOWED_REQUESTS:
        raise Refused(f"this {request.rpc} request is not one of the recorder's fixed requests")


# --- redaction ----------------------------------------------------------------------------------------

_SECRET_NAMES = "|".join(sorted((re.escape(n) for n in state.SECRET_LEAVES), key=len, reverse=True))
# An element named in state.SECRET_LEAVES (with or without a prefix), not self-closing, and its content.
SECRET_ELEMENT_RE = re.compile(
    r"<(?P<tag>(?:[A-Za-z_][\w.-]*:)?(?:" + _SECRET_NAMES + r"))"
    r"(?P<attrs>(?:\s[^<>]*)?)(?<!/)>(?P<body>.*?)</(?P=tag)\s*>",
    re.DOTALL,
)
# Junos $8$ (master-password) and $9$ secrets and crypt-style hashes ($1$, $5$, $6$, bcrypt, yescrypt, sha1).
HASH_RE = re.compile(r"\$(?:1|5|6|7|8|9|y|2[abxy]?|sha1|md5)\$[^\s<\"']*")
# The user (and password) part of a URL: scheme://user:password@host.
USERINFO_RE = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)([^/@\s<>\"']+)@")

# Elements whose content is configuration or CLI text, not XML: the rollback deltas (<configuration-output>
# inside <rollback-information>, which workstation.Executor._delta reads with transport.output_text) and a
# command's <output>. A secret there is a statement in the text, which SECRET_ELEMENT_RE never sees.
TEXT_TAGS = ("rollback-information", "configuration-output", "output")
TEXT_ELEMENT_RE = re.compile(
    r"<(?P<tag>(?:[A-Za-z_][\w.-]*:)?(?:" + "|".join(TEXT_TAGS) + r"))"
    r"(?P<attrs>(?:\s[^<>]*)?)(?<!/)>(?P<body>.*?)</(?P=tag)\s*>",
    re.DOTALL,
)
# A value in configuration text: a quoted string (its quotes raw or entity-encoded) or one word. In the
# reply as received a word stops at markup and takes a whole entity (the ';' of '&amp;' does not end it);
# in parsed text there is neither.
_QUOTED = r'"[^"\n]*"|&quot;(?:(?!&quot;)[^\n])*?&quot;'
_RAW_VALUE = _QUOTED + r'|(?:[^\s;{}\[\]<"&]|&(?:#[0-9]+|#x[0-9A-Fa-f]+|[A-Za-z]+);)+'
_PARSED_VALUE = _QUOTED + r'|[^\s;{}\[\]"]+'
_MASKED_VALUES = (REDACTED, f'"{REDACTED}"', f"&quot;{REDACTED}&quot;")


class _TextRules:
    """Masking for configuration text, in Junos's own text form (``show | compare``):

    * on a line Junos marks ``## SECRET-DATA``, every quoted string and the value before the ``;``;
    * after a statement named in ``state.SECRET_LEAVES`` (``community``, ``secret``, ``authentication-key``
      and the rest), its value, on any line and in an ``[edit ...]`` header. An SNMP community name is a
      secret in clear text with no marker (inferred from Junos's configuration form; Q-INST-01). This errs
      toward masking: a BGP ``community`` name, or the key id after ``authentication-key``, is masked too.
    """

    def __init__(self, value: str) -> None:
        self.statement = re.compile(
            r"(?<![\w-])(?:" + _SECRET_NAMES + r")[ \t]+(?:(?:ascii-text|hexadecimal)[ \t]+)?"
            r"(?P<value>" + value + r")"
        )
        self.quoted = re.compile(r"(?P<value>" + _QUOTED + r")")
        self.last = re.compile(r"(?P<value>" + value + r")[ \t]*;[ \t]*\Z")
        self.secret_data = re.compile(r"^(?P<line>[^\n]*?)(?P<mark>[ \t]*##[ \t]*SECRET-DATA[ \t\r]*)$", re.MULTILINE)

    def mask(self, text: str) -> Tuple[str, int, int]:
        """(the text, the number of values masked, the ``## SECRET-DATA`` lines with no value to mask)."""
        masked = 0
        bare = 0

        def value(match: re.Match[str]) -> str:
            nonlocal masked
            found = match.group("value")
            if found in _MASKED_VALUES:
                return match.group(0)
            masked += 1
            if found.startswith("&quot;"):
                replacement = f"&quot;{REDACTED}&quot;"
            elif found.startswith('"'):
                replacement = f'"{REDACTED}"'
            else:
                replacement = REDACTED
            start = match.start("value") - match.start()
            return match.group(0)[:start] + replacement + match.group(0)[start + len(found) :]

        def secret_line(match: re.Match[str]) -> str:
            nonlocal bare
            line, quoted = self.quoted.subn(value, match.group("line"))
            line, last = self.last.subn(value, line)
            if not quoted and not last:
                bare += 1
            return line + match.group("mark")

        text = self.secret_data.sub(secret_line, text)
        text = self.statement.sub(value, text)
        return text, masked, bare


_RAW_TEXT_RULES = _TextRules(_RAW_VALUE)
_PARSED_TEXT_RULES = _TextRules(_PARSED_VALUE)


@dataclass(frozen=True)
class Redaction:
    text: str
    elements: int = 0
    hashes: int = 0
    userinfo: int = 0
    statements: int = 0

    @property
    def total(self) -> int:
        return self.elements + self.hashes + self.userinfo + self.statements


def _local(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _userinfo_left(value: str) -> bool:
    return any(match.group(2) != REDACTED for match in USERINFO_RE.finditer(value))


def redact(raw: str) -> Redaction:
    """Mask secret material in one reply, keeping every other byte; raise RedactionError when the result
    does not parse (4 MB cap, no DTD: state.parse_xml) or still holds a secret leaf's text, a secret
    statement's value in configuration text, a hash or URL user information anywhere a parser would see it."""
    elements = 0
    statements = 0

    def mask(match: re.Match[str]) -> str:
        nonlocal elements
        if not match.group("body").strip():
            return match.group(0)
        elements += 1
        return f"<{match.group('tag')}{match.group('attrs')}>{REDACTED}</{match.group('tag')}>"

    def mask_text(match: re.Match[str]) -> str:
        nonlocal statements
        body, masked, _ = _RAW_TEXT_RULES.mask(match.group("body"))
        statements += masked
        whole, start, end = match.group(0), match.start("body") - match.start(), match.end("body") - match.start()
        return whole[:start] + body + whole[end:]

    text = SECRET_ELEMENT_RE.sub(mask, raw)
    text = TEXT_ELEMENT_RE.sub(mask_text, text)
    text, hashes = HASH_RE.subn(REDACTED, text)
    text, userinfo = USERINFO_RE.subn(rf"\g<1>{REDACTED}@", text)
    try:
        root = state.parse_xml(text)
    except state.ReplyError as exc:
        raise RedactionError(f"the reply cannot be checked: {exc}") from exc
    for node in root.iter():
        name = _local(node.tag)
        if name in state.SECRET_LEAVES and (len(node) or (node.text or "").strip() not in ("", REDACTED)):
            raise RedactionError(f"a {name} element is left unmasked")
        if name in TEXT_TAGS:
            _, left, bare = _PARSED_TEXT_RULES.mask("".join(node.itertext()))
            if left or bare:
                raise RedactionError(f"a secret in the configuration text of a {name} element is left unmasked")
        for value in (node.text, node.tail, *node.attrib.values()):
            if value and (HASH_RE.search(value) or _userinfo_left(value)):
                raise RedactionError("a hash or URL user information is left unmasked")
    return Redaction(text, elements, hashes, userinfo, statements)


# --- sending ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Login:
    """How to sign in: an SSH agent or key, or a password from a prompt or a private env file."""

    user: str
    identity_file: Optional[str] = None
    password: Optional[str] = field(default=None, repr=False)

    def __repr__(self) -> str:
        shown = "set" if self.password else "none"
        return f"Login(user={self.user!r}, identity_file={self.identity_file!r}, password={shown})"


class Channel:
    """What the recorder needs from a NETCONF session: send one Request, get the raw <rpc-reply> text."""

    def send(self, request: Request) -> str:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError


def _raw_reply(reply: Any) -> str:
    """The reply text ncclient received: RPCReply.xml, inside the NCElement PyEZ's device handler returns
    (as docs/evidence/2026-12-07-srx4100-g1-reads/raw/capture_rel01.py read it)."""
    inner = getattr(reply, "_NCElement__result", reply)
    text = getattr(inner, "xml", None)
    if not isinstance(text, str):
        raise transport.TransportError("ncclient returned no raw reply text")
    return text


class PyezChannel(Channel):
    """NETCONF through PyEZ, pinned to one verified host key. Its only way to send is ``send``, which
    passes every request through ``check_request`` first. ncclient's raise mode is NONE, so an
    ``rpc-error`` comes back as a reply to record rather than an exception."""

    def __init__(
        self,
        host: str,
        port: int,
        login: Login,
        ssh_config: str,
        *,
        device_factory: Optional[Callable[..., Any]] = None,
        errors: Any = None,
        raise_none: Any = None,
    ) -> None:
        self._host = host
        self._port = port
        self._login = login
        self._ssh_config = ssh_config
        self._device_factory = device_factory
        self._errors = errors
        self._raise_none = raise_none
        self._dev: Any = None

    def device_kwargs(self) -> Dict[str, Any]:
        """As transport.PyezNetconf.device_kwargs: hostkey_verify and the pinned SSH configuration."""
        kwargs: Dict[str, Any] = {
            "host": self._host,
            "user": self._login.user,
            "port": self._port,
            "hostkey_verify": True,
            "ssh_config": self._ssh_config,
            "conn_open_timeout": plan.TIMEOUTS["netconf-open"],
            "gather_facts": False,
        }
        if self._login.identity_file:
            kwargs["ssh_private_key_file"] = self._login.identity_file
        if self._login.password:
            kwargs["passwd"] = self._login.password
        return kwargs

    def open(self) -> None:
        factory, errors, raise_none = self._device_factory, self._errors, self._raise_none
        if factory is None or errors is None or raise_none is None:
            try:
                from jnpr.junos import Device
                from jnpr.junos import exception as ez_errors
                from ncclient.operations import RaiseMode
            except ImportError as exc:
                raise transport.ToolMissing(
                    "junos-eznc is not installed in this Python: run this tool with the installer's virtual "
                    "environment (make install-tool)"
                ) from exc
            factory = factory or Device
            errors = errors or ez_errors
            raise_none = RaiseMode.NONE if raise_none is None else raise_none
        dev = factory(**self.device_kwargs())
        try:
            dev.open()
        except errors.ConnectError as exc:
            if transport._host_key_rejected(exc):
                raise transport.HostKeyRejected(
                    f"NETCONF on port {self._port} presented another host key than the pinned one; nothing was sent"
                ) from exc
            raise transport.TransportError(f"NETCONF on port {self._port} did not open: {_message(exc)}") from exc
        dev.timeout = plan.TIMEOUTS["rpc"]
        dev._conn.raise_mode = raise_none
        self._dev = dev

    def send(self, request: Request) -> str:
        check_request(request)
        if self._dev is None:
            raise transport.SessionLost("NETCONF is not open")
        try:
            reply = self._dev._conn.rpc(request.xml())
        except Exception as exc:  # a timeout or a lost session: recorded as not answered, never retried
            raise transport.TransportError(f"{request.rpc}: {_message(exc)}") from exc
        return _raw_reply(reply)

    def close(self) -> None:
        if self._dev is not None:
            with contextlib.suppress(Exception):  # closing is best effort and never masks the result
                self._dev.close()
            self._dev = None


def _message(exc: BaseException) -> str:
    return plan.sanitize_display(str(exc) or type(exc).__name__, 200)


def verify_host_key(
    host: str, port: int, pin: str, key_type: Optional[str], fetch: Callable[[str, int, Sequence[str]], HostKey]
) -> HostKey:
    """The key the port presents (a bare key exchange: nothing else is sent), if its SHA-256 fingerprint
    is ``pin``; else HostKeyError."""
    types = hostkeys.algorithms_for([key_type]) if key_type else ()
    key = fetch(host, port, types)
    seen = hostkeys.fingerprint(key)
    if not hmac.compare_digest(seen.encode("ascii"), pin.encode("ascii")):
        raise hostkeys.HostKeyError(
            f"port {port} presented the {key[0]} key {seen}, not the pinned {pin}: nothing was sent. If the pin is "
            "for another key type, give --host-key-type"
        )
    return key


# --- recording ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Row:
    request: Request
    time: str
    written: bool
    redaction: Optional[Redaction] = None
    problem: str = ""


def check_out(out: Path) -> None:
    """``out`` is new (in an existing directory) or an empty private directory of this account; never a
    link. Checked before the device is contacted."""
    if out.is_symlink():
        raise ValueError(f"--out {out} is a symbolic link")
    if not out.exists():
        if not out.parent.is_dir():
            raise ValueError(f"--out {out}: {out.parent} is not a directory")
        return
    if not out.is_dir() or any(out.iterdir()):
        raise ValueError(f"--out {out} exists and is not an empty directory: recorded sets are never mixed")
    info = out.stat()
    if info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError(f"--out {out} is not a private directory of this account (chmod 700)")


def prepare_out(out: Path) -> None:
    """A new private directory (0700), or an empty one of this account."""
    check_out(out)
    if not out.exists():
        out.mkdir(mode=0o700)


def write_private(path: Path, data: bytes) -> None:
    """A new file, mode 0600, never following a link or replacing a file. Every byte is written (os.write
    may write fewer), or the file is removed and the error raised: a truncated reply is never left."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    complete = False
    try:
        view = memoryview(data)
        while view:
            written = os.write(fd, view)
            if written <= 0:
                raise OSError(errno.EIO, f"{path.name}: the write made no progress")
            view = view[written:]
        complete = True
    finally:
        os.close(fd)
        if not complete:
            with contextlib.suppress(OSError):
                path.unlink()


def record(
    channel: Channel,
    requests: Sequence[Request],
    out: Path,
    *,
    account_class: str,
    now: Callable[[], str] = utc,
) -> List[Row]:
    """Check every request, then send each and write its reply and SOURCE.md. A request the recorder
    refuses raises before the first one is sent or ``out`` is touched."""
    for request in requests:
        check_request(request)
    if not ACCOUNT_CLASS_RE.match(account_class):
        raise ValueError("--account-class must be a login class name, such as super-user")
    prepare_out(out)
    rows: List[Row] = []
    software: Optional[str] = None
    for request in requests:
        try:
            raw = channel.send(request)
        except transport.TransportError as exc:
            rows.append(Row(request, now(), False, problem=f"not answered: {exc}"))
            continue
        received = now()
        try:
            result = redact(raw)
        except RedactionError as exc:
            rows.append(Row(request, received, False, problem=f"not written: {exc}"))
            continue
        data = result.text.encode("utf-8")
        write_private(out / request.file, data)
        rows.append(Row(request, received, True, result))
        if request.rpc == "get-software-information":
            software = result.text
    facts = state.facts_from_replies(software, None, None, None)
    write_private(out / SOURCE_FILE, source_text(rows, account_class, facts.junos_version, facts.model).encode())
    return rows


def source_text(rows: Sequence[Row], account_class: str, release: Optional[str], model: Optional[str]) -> str:
    """SOURCE.md: one row per request, then the exact requests. Not reviewed until the owner reviews it."""
    shown = release or "unknown"
    times = [r.time for r in rows]
    lines = [
        f"# Recorded installer replies: {model or 'unknown model'}, Junos {shown}",
        "",
        f"Recorded {times[0] if times else 'never'} to {times[-1] if times else 'never'} (UTC, this workstation's "
        "clock) by `tools/lab/record_install_replies.py` with the requests of `jwicket_install` "
        f"{jwicket_install.__version__} (this checkout), over NETCONF through PyEZ, with the device's host key "
        "pinned. The Junos release is the device's own `junos-version`; the account class is as the operator "
        "stated it (the tool does not read it). Each file is the whole `<rpc-reply>` as ncclient received it, "
        "after redaction.",
        "",
        "The two `get-rollback-information` rows are history entry n's delta both ways. Rollback n, compare n+1 is "
        f"{INSTALLER_ORDER}, which gave what entry n added as `+` on vSRX 24.4R2.21 over NETCONF and on SRX4100 "
        "25.2R1-S1.4 through the CLI (`docs/evidence/2026-12-09-srx4100-rollback-direction/`). Rollback n+1, "
        f"compare n is {OTHER_ORDER}: read the two replies side by side to see which order gives entry n's own "
        "change on this release.",
        "",
        "Status: recorded by the tool, not reviewed. Nothing here answers a Q-INST-01 item until the owner "
        "reviews it.",
        "",
        "| File | Request | Arguments | Account class | Junos release | Date (UTC) | Redacted |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        request = row.request
        problem = plan.sanitize_display(row.problem, 160).replace("|", "/")
        name = f"`{request.file}`" if row.written else f"not written ({problem})"
        arguments = request.arguments() + (f" ({request.note})" if request.note else "")
        masked = str(row.redaction.total) if row.redaction is not None else "n/a"
        lines.append(f"| {name} | `{request.rpc}` | {arguments} | {account_class} | {shown} | {row.time} | {masked} |")
    redactions = [r.redaction for r in rows if r.redaction is not None]
    lines += [
        "",
        "Redaction: the text of "
        f"{sum(r.elements for r in redactions)} element(s) named in `jwicket_install.state.SECRET_LEAVES`, "
        f"{sum(r.statements for r in redactions)} value(s) in configuration text (of a statement named there, "
        "such as an SNMP community name, or on a line Junos marks `## SECRET-DATA`), "
        f"{sum(r.hashes for r in redactions)} hash(es) (Junos type 8 and 9 secrets and crypt-style hashes) and "
        f"{sum(r.userinfo for r in redactions)} URL user part(s) were replaced with `{REDACTED}`. The masking in "
        "configuration text errs toward masking (a BGP community name is masked too). The two rollback deltas "
        "are not bounded by a select-only filter: they hold whatever the history entry changed, so read them line "
        "by line for secrets in a form the tool does not know before committing them. Identifiers (host name, "
        "serial numbers, addresses, account names) are as the device sent them: review them before committing "
        "these files.",
        "",
        "## Requests as sent",
        "",
        "```",
        *(f"{row.request.file}: {row.request.xml()}" for row in rows),
        "```",
        "",
    ]
    return "\n".join(lines)


# --- credentials (as tools/lab/signin_matrix.py) ------------------------------------------------------


def read_env(path: Path) -> Dict[str, str]:
    """``KEY=VALUE`` lines (``export`` and matching quotes allowed; ``#`` comments and blanks skipped)."""
    values: Dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, sep, value = line.partition("=")
        if not sep:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def check_private_file(path: Path) -> None:
    """Refuse an env file that is a link, not this account's, or readable or writable by group or others."""
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"--env-file {path} is not a regular file")
    info = path.stat()
    if info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError(
            f"--env-file {path} must be a private file of this account (mode {oct(stat.S_IMODE(info.st_mode))}; "
            "chmod 600)"
        )


def resolve_login(
    args: argparse.Namespace, values: Dict[str, str], ask: Callable[[str], str] = getpass.getpass
) -> Tuple[str, Login]:
    """The device and the login. ``values`` receives the env file's lines; the caller clears it."""
    if args.env_file is not None:
        if args.password_prompt or args.identity_file or args.user:
            raise ValueError("--env-file gives the account and its password: leave out --user, --identity-file "
                             "and --password-prompt")  # fmt: skip
        if not ROLE_RE.match(args.role or ""):
            raise ValueError("give --role with --env-file (the <ROLE> of JWICKET_<ROLE>_USERNAME, e.g. root)")
        check_private_file(args.env_file)
        values.update(read_env(args.env_file))
        role = args.role.upper()
        user = values.get(f"JWICKET_{role}_USERNAME", "")
        password = values.get(f"JWICKET_{role}_PASSWORD", "")
        if not user or not password:
            raise ValueError(f"the env file has no JWICKET_{role}_USERNAME and _PASSWORD pair")
        login = Login(plan.validate_user(user), password=password)
        host = args.host or values.get("JWICKET_SRX_HOST", "")
    else:
        if not args.user:
            raise ValueError("give --user, or --env-file with --role")
        identity: Optional[str] = None
        if args.identity_file is not None:
            path = Path(args.identity_file).expanduser()
            if not path.is_file():
                raise ValueError(f"--identity-file {args.identity_file} is not a file")
            identity = str(path)
        password_typed: Optional[str] = None
        if args.password_prompt:
            if not sys.stdin.isatty():
                raise ValueError("--password-prompt needs a terminal")
            password_typed = ask(f"SSH password for {args.user}: ")
        login = Login(plan.validate_user(args.user), identity, password_typed)
        host = args.host or ""
    if not HOST_RE.match(host):
        raise ValueError("give --host (a host name or IPv4 address), or JWICKET_SRX_HOST in the env file")
    return host, login


# --- command line -------------------------------------------------------------------------------------


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Lab only: record the installer's read replies (Q-INST-01). Reads only.",
        allow_abbrev=False,  # no prefix of --password-prompt stands for it
    )
    ap.add_argument("--host", default=None, help="the lab device; default JWICKET_SRX_HOST from --env-file")
    ap.add_argument("--port", type=int, default=22, help="NETCONF over SSH (default 22, as the installer)")
    ap.add_argument("--host-key", required=True, metavar="SHA256:...", help="the device's SSH host-key fingerprint")
    ap.add_argument("--host-key-type", choices=HOST_KEY_TYPES, default=None, help="the pinned key's type")
    ap.add_argument("--user", default=None, help="the device account (an SSH agent or key signs in)")
    ap.add_argument("--identity-file", default=None, help="an SSH private key file, instead of the agent")
    ap.add_argument("--password-prompt", action="store_true", help="type the account's password at a prompt")
    ap.add_argument("--env-file", type=Path, default=None, help="a mode-0600 KEY=VALUE file with the account")
    ap.add_argument("--role", default=None, help="with --env-file: <ROLE> of JWICKET_<ROLE>_USERNAME, e.g. root")
    ap.add_argument("--account-class", required=True, help="the account's login class, recorded in SOURCE.md")
    ap.add_argument(
        "--rollback-sequence",
        type=int,
        required=True,
        help=f"the history entry n (0..{MAX_SEQUENCE}) whose delta is read both ways: rollback n, compare n+1 "
        f"({INSTALLER_ORDER}), then rollback n+1, compare n ({OTHER_ORDER}); no filter bounds a delta, so choose "
        "an entry whose change you know",
    )
    ap.add_argument("--out", type=Path, required=True, help="a new directory for the replies and SOURCE.md")
    return ap


def check_arguments(args: argparse.Namespace) -> Tuple[str, Tuple[Request, ...]]:
    """The pinned fingerprint and the run's requests, each checked; --port, --account-class and --out too."""
    if not 1 <= args.port <= 65535:
        raise ValueError(f"--port {args.port} is outside 1..65535")
    pin = hostkeys.validate_fingerprints([args.host_key.rstrip("=")])[0]
    requests = requests_for(args.rollback_sequence)
    for request in requests:
        check_request(request)
    if not ACCOUNT_CLASS_RE.match(args.account_class):
        raise ValueError("--account-class must be a login class name, such as super-user")
    check_out(args.out)
    return pin, requests


def main(
    argv: Optional[Sequence[str]] = None,
    *,
    fetch: Optional[Callable[[str, int, Sequence[str]], HostKey]] = None,
    channel_factory: Optional[Callable[[str, int, Login, str], Channel]] = None,
    ask: Callable[[str], str] = getpass.getpass,
) -> int:
    """Every check that needs no device first (exit 2), then the host key, NETCONF and the recording."""
    args = parser().parse_args(argv)
    values: Dict[str, str] = {}
    try:
        pin, requests = check_arguments(args)
        host, login = resolve_login(args, values, ask)
    except (OSError, ValueError, hostkeys.HostKeyError, plan.InputError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        values.clear()

    run_dir = Path(tempfile.mkdtemp(prefix="jwicket-record-"))  # 0700: the pinned known_hosts and ssh_config
    channel: Optional[Channel] = None
    try:
        try:
            key = verify_host_key(host, args.port, pin, args.host_key_type, fetch or transport.fetch_host_key)
            _, ssh_config = hostkeys.pinned_files(run_dir, host, [args.port], key)
            if channel_factory is not None:
                channel = channel_factory(host, args.port, login, str(ssh_config))
            else:
                pyez = PyezChannel(host, args.port, login, str(ssh_config))
                pyez.open()
                channel = pyez
        except (hostkeys.HostKeyError, transport.TransportError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"Host key {pin} matched on port {args.port}; sending {len(requests)} read requests.")
        try:
            rows = record(channel, requests, args.out, account_class=args.account_class)
        except OSError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
    finally:
        if channel is not None:
            channel.close()
        shutil.rmtree(run_dir, ignore_errors=True)
    missing = [r for r in rows if not r.written]
    for row in missing:
        print(f"{row.request.file}: {row.problem}", file=sys.stderr)
    print(
        f"Wrote {len(rows) - len(missing)} of {len(rows)} replies and {SOURCE_FILE} to {args.out}. They keep "
        "identifiers (host name, serial numbers, addresses): review them before committing any."
    )
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
