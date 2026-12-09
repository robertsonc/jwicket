#!/usr/bin/env python3
"""Release notes and the release record for J-Wicket lab pre-releases (Spec 006 sections 11.3 to 11.6).

Four subcommands, standard library only, never run on a device:

``notes``
    In the release workflow's ``build`` job: render ``dist/RELEASE-NOTES.md`` from
    ``.github/release-notes-lab-only.md``. Every value is checked before it is written: the files are
    hashed again and compared with ``SHA256SUMS``, the bundle header must name the tag's version and
    the source commit, and the template must carry the installer's texts verbatim (``PLAN_CONSTANTS``,
    read from ``jwicket_install.plan``: the device status, the posture warning, both access modes'
    warnings and root's one-time step for the state directory) and its M4 bootstrap lines, so the
    notes cannot drift from what the installer prints. ``@@CHANGES@@`` is the tag's section of
    ``CHANGELOG.md``, copied unchanged; the notes are refused when that section is missing, has an
    empty ``Changed`` or ``Known limitations`` part or a paragraph wrapped over lines, and when any
    "What changed since <tag>" in them names a release other than the newest release record in
    ``docs/releases/`` before this tag.

``record``
    After publication, by the owner (``make release-record TAG=<tag> REPO=<owner>/<repo>``):
    download the per-tag assets with ``gh``, check them against ``SHA256SUMS``, verify them with
    ``gh release verify`` and ``gh release verify-asset`` (the immutable release's attestation), or,
    in a private repository without attestations, check the owner's SSH signature of
    ``SHA256SUMS`` (``ssh-keygen -Y verify``), and write ``docs/releases/<tag>.sha256sums``: the
    verified ``SHA256SUMS``, byte for byte, so ``sha256sum -c`` reads it. A reviewed pull request puts
    it on ``main``, where provenance source P-C and the on-box installer's operators read it.

``fetch``
    For ``make container-context``: the same download and verification (or a comparison with the
    record on ``main``), then the installer wheel and ``requirements-install.txt`` are copied into
    an empty directory with a ``SHA256SUMS`` of those two files.

``alpha-exit``
    After publication, by the owner, once an Alpha Exit record for the tag is on ``main``: replace the
    notes' Alpha Exit line (``ALPHA_EXIT_SLOT``) with the record's link and its known limitations, in a
    copy of the published notes the owner saved, and print the ``gh release edit`` command that would
    publish it. It reads the record with local ``git`` only and never runs ``gh``.

``record`` and ``fetch`` first read ``gh --version`` and refuse a ``gh`` older than ``GH_MIN_VERSION``
(GitHub's token-handling advisory GHSA-8xvp-7hj6-mcj9, as the install guide says). Only network
reads happen here (``gh release download``, ``gh release verify``), each with a timeout and retried
with back-off; nothing is uploaded. Credentials stay with ``gh`` (its own login or ``GH_TOKEN``);
this tool never sees a token. Python 3.7 or later. Exit status: 0 done, 1 a check failed or a tool
it needs (gh, git, ssh-keygen) is not on PATH or ``gh`` is too old, 2 bad arguments.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib
import logging
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import release_check

LOG = logging.getLogger("jwicket.release_record")

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TEMPLATE = REPO_ROOT / ".github" / "release-notes-lab-only.md"
DEFAULT_RECORD_DIR = REPO_ROOT / "docs" / "releases"
DEFAULT_ALLOWED_SIGNERS = DEFAULT_RECORD_DIR / "allowed_signers"
DEFAULT_CHANGELOG = REPO_ROOT / "CHANGELOG.md"
SUMS_FILE = "SHA256SUMS"
SIGNATURE_FILE = "SHA256SUMS.sig"
BUNDLE_FILE = "jwicket.py"
OP_FILE = "jwicket-install-op.py"
REQUIREMENTS_FILE = "requirements-install.txt"
# The texts of jwicket_install.plan the template must carry verbatim (AC-006-10): the device status, the
# posture warning of 'language python3', the warning of the access mode (Spec 006 revision R2: tls opens
# an HTTPS listener on the management address; tunnel was withdrawn, governance D27) and root's one-time
# step for /var/db/jwicket (revision R4: a super-user-class account cannot create it, verified on that
# SRX4100).
PLAN_CONSTANTS = (
    "DEVICE_STATUS",
    "POSTURE_WARNING",
    "TLS_POSTURE_WARNING",
    "STATE_DIR_ROOT_STEP",
)

# The oldest gh the install guide allows (docs/install.md, GitHub's token-handling advisory
# GHSA-8xvp-7hj6-mcj9); jwicket_install.provenance holds the same floor for P-A and P-B.
GH_MIN_VERSION = (2, 93, 0)
GH_VERSION_TIMEOUT_S = 30

# CHANGELOG.md: one '## <tag>' section per release (optionally '## <tag> (<date>)') and '## Unreleased';
# each release section needs both parts below, each with at least one line of text.
CHANGELOG_UNRELEASED = "Unreleased"
CHANGELOG_PARTS = ("Changed", "Known limitations")
# The notes' standing limitations block (Spec 006 section 11.6), a heading line of its own.
KNOWN_LIMITATIONS_HEADING = "## Known limitations"
# The notes' Alpha Exit line: no placeholders, so the rendered notes carry it unchanged and
# 'alpha-exit' finds it in the published notes. The template must hold it once, as a whole line.
ALPHA_EXIT_SLOT = (
    "**Alpha Exit record:** none when these notes were built. If the owner records an Alpha Exit decision "
    "for this tag, this line is replaced after publication by the record's link and its known limitations."
)
NOTES_TITLE = "# J-Wicket {tag}: LAB ONLY, pre-release, unsupported"
# An Alpha Exit record: a Markdown file under docs/, named as git names it at a commit on main.
RECORD_PATH = re.compile(
    r"^docs/(?:[A-Za-z0-9][A-Za-z0-9._-]{0,99}/){0,6}[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.md\Z", re.ASCII
)

GH_TIMEOUT_S = 120
SSH_KEYGEN_TIMEOUT_S = 30
GIT_TIMEOUT_S = 30
READ_ATTEMPTS = 3
BACKOFF_S = 2.0
MAX_ASSET_BYTES = 16 * 1024 * 1024
HEADER_BYTES = 4096

REPO_PATTERN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}\Z", re.ASCII)
HEX64 = re.compile(r"^[0-9a-f]{64}\Z", re.ASCII)
SUMS_LINE = re.compile(r"^([0-9a-f]{64})  ([A-Za-z0-9][A-Za-z0-9._-]{0,127})\Z", re.ASCII)
PLACEHOLDER = re.compile(r"@@([A-Z0-9_]+)@@")
# ssh-keygen -Y principals and namespaces: plain tokens only, as the owner writes them.
SIGNER_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9@._+-]{0,127}\Z", re.ASCII)

_HEADER_VERSION = re.compile(r"^jwicket version: (\S+)$", re.MULTILINE)
_HEADER_SOURCE = re.compile(r"^source ref:      (\S.*)$", re.MULTILINE)
_HEADER_PAYLOAD = re.compile(r"^payload sha256:  ([0-9a-f]{64})$", re.MULTILINE)
_H2 = re.compile(r"^## (.*?)[ \t]*$", re.MULTILINE)
_H3 = re.compile(r"^### (.*?)[ \t]*$", re.MULTILINE)
_CHANGELOG_NAME = re.compile(r"^(\S+)(?: \([^()]*\))?\Z")
_TAG_PARTS = re.compile(r"^v([0-9]+)\.([0-9]+)\.([0-9]+)\.dev([0-9]+)\Z", re.ASCII)
_RECORD_FILE = re.compile(r"^(v[0-9]+\.[0-9]+\.[0-9]+\.dev[0-9]+)\.sha256sums\Z", re.ASCII)
# "What changed since <tag>", the tag with or without backticks, the words split by any whitespace (a
# hard-wrapped line too); what it names must be the previous record.
_WHAT_CHANGED = re.compile(r"what\s+changed\s+since\s+`?([^\s`]*)", re.IGNORECASE)
# A Markdown link whose target is not an absolute https URL: it would not resolve on the release page.
_RELATIVE_LINK = re.compile(r"\]\((?!https://)[^)]*\)")
# A line that starts a Markdown block of its own: a heading, a list item or a table row.
_BLOCK_START = re.compile(r"^(?:#{1,6}[ \t]|[ ]{0,8}(?:[-*+]|[0-9]{1,9}[.)])[ \t]|[ ]{0,3}\|)")
# A heading ends its block, so a paragraph may start on the next line.
_HEADING_LINE = re.compile(r"^#{1,6}[ \t]")
# A code-fence line; what is between two of them is code, which keeps its line breaks.
_FENCE_LINE = re.compile(r"^[ ]*(?:```|~~~)")
# 'gh --version' prints 'gh version <x.y.z> (<date>)' first (the format string 'gh version %s%s').
_GH_VERSION = re.compile(r"^gh version v?([0-9]+)\.([0-9]+)\.([0-9]+)(?=\s|\Z)", re.ASCII)


class RecordError(Exception):
    """A release check failed. The message says what and why."""


Runner = Callable[[Sequence[str], int, Optional[bytes]], "subprocess.CompletedProcess[bytes]"]


@dataclass(frozen=True)
class Assets:
    directory: Path
    version: str
    sums_text: str
    sums: Mapping[str, str]


# --- small helpers -------------------------------------------------------------------------------


def expected_assets(version: str) -> Tuple[str, ...]:
    """The four files ``SHA256SUMS`` lists, in the order the workflow writes them."""
    return (BUNDLE_FILE, OP_FILE, f"jwicket_install-{version}-py3-none-any.whl", REQUIREMENTS_FILE)


def wheel_file(version: str) -> str:
    return expected_assets(version)[2]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_tag(tag: str) -> str:
    if not release_check.TAG_PATTERN.match(tag):
        raise RecordError(f"tag {tag[:80]!r} does not match {release_check.TAG_PATTERN.pattern}")
    return tag[1:]


def validate_repo(repo: str) -> None:
    if not REPO_PATTERN.match(repo):
        raise RecordError(f"repository {repo[:120]!r} is not in owner/name form")


def parse_sums(text: str, version: str) -> Dict[str, str]:
    """Parse ``SHA256SUMS`` strictly: two-space ``sha256sum`` lines, exactly the expected files."""
    sums: Dict[str, str] = {}
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    for number, line in enumerate(lines, 1):
        match = SUMS_LINE.match(line)
        if not match:
            raise RecordError(f"{SUMS_FILE} line {number} is not '<64 hex>  <file name>'")
        digest, name = match.groups()
        if name in sums:
            raise RecordError(f"{SUMS_FILE} lists {name} twice")
        sums[name] = digest
    expected = set(expected_assets(version))
    if set(sums) != expected:
        missing = sorted(expected - set(sums))
        extra = sorted(set(sums) - expected)
        raise RecordError(f"{SUMS_FILE} must list exactly {sorted(expected)}; missing {missing}, unexpected {extra}")
    return sums


def check_files(directory: Path, sums: Mapping[str, str]) -> None:
    for name, digest in sorted(sums.items()):
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise RecordError(f"{name} is missing or not a regular file in {directory}")
        if path.stat().st_size > MAX_ASSET_BYTES:
            raise RecordError(f"{name} is larger than {MAX_ASSET_BYTES} bytes")
        actual = sha256_file(path)
        if actual != digest:
            raise RecordError(f"{name}: SHA-256 is {actual}, {SUMS_FILE} says {digest}")


def load_assets(directory: Path, version: str) -> Assets:
    sums_path = directory / SUMS_FILE
    try:
        raw = sums_path.read_bytes()
    except OSError as exc:
        raise RecordError(f"cannot read {sums_path}: {exc}") from exc
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError as exc:
        raise RecordError(f"{sums_path} is not ASCII") from exc
    sums = parse_sums(text, version)
    check_files(directory, sums)
    return Assets(directory, version, text, sums)


def bundle_header(path: Path) -> Tuple[str, str, str]:
    """``(version, source ref, payload sha256)`` from the bundle's generated docstring."""
    try:
        with path.open("rb") as handle:
            head = handle.read(HEADER_BYTES).decode("ascii", errors="replace")
    except OSError as exc:
        raise RecordError(f"cannot read {path}: {exc}") from exc
    version = _HEADER_VERSION.search(head)
    source = _HEADER_SOURCE.search(head)
    payload = _HEADER_PAYLOAD.search(head)
    if not (version and source and payload):
        raise RecordError(f"{path} has no bundle header with version, source ref and payload sha256")
    return version.group(1), source.group(1).strip(), payload.group(1)


def write_text_file(path: Path, data: bytes) -> None:
    """Write in one step, mode 0644: release notes and records are public, so world-readable on purpose."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp_path = Path(tmp)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        tmp_path.chmod(0o644)
        tmp_path.replace(path)
    except BaseException:
        # Not unlink(missing_ok=True): that is Python 3.8+, and the release tools run on 3.7.
        with contextlib.suppress(FileNotFoundError):
            tmp_path.unlink()
        raise


# --- release notes -------------------------------------------------------------------------------


def load_plan() -> Any:
    """The installer's plan module (tools/ is on sys.path when this file runs as a script)."""
    try:
        # Imported by name so this tool loads (and type-checks) without the installer package.
        return importlib.import_module("jwicket_install.plan")
    except ImportError as exc:
        raise RecordError(f"cannot import jwicket_install.plan for the warning texts and units: {exc}") from exc


def plan_constants(plan: Any = None) -> Mapping[str, str]:
    """Each of ``PLAN_CONSTANTS`` from the installer's plan module."""
    plan = load_plan() if plan is None else plan
    values: Dict[str, str] = {}
    for name in PLAN_CONSTANTS:
        value = getattr(plan, name, None)
        if not isinstance(value, str) or not value:
            raise RecordError(f"jwicket_install.plan.{name} is missing or not a string")
        values[name] = value
    return values


def check_template_constants(template: str, constants: Mapping[str, str]) -> None:
    """Each constant must appear verbatim, on one line, in the template (AC-006-10)."""
    for name, value in sorted(constants.items()):
        if value not in template:
            raise RecordError(
                f"the release-notes template does not carry jwicket_install.plan.{name} verbatim; "
                "copy the constant's exact text into .github/release-notes-lab-only.md"
            )


def m4_unit_lines(plan: Any, *, op_sha256: str, tag: str, repo: str) -> List[str]:
    """The Junos lines of the M4 units, as the installer's own plan renders them (P1: one plan).

    The template carries the units so that an operator needs no workstation to read them; this list
    is what each rendered line must equal, so the notes cannot drift from ``plan.py``. The device
    is unknown here, so the language statement is included (the notes say to leave it out when set).
    """
    try:
        bootstrap = plan.build_bootstrap(
            plan.Method.ONBOX_LOCAL, plan.Options(user="lab"), None, None, op_sha256=op_sha256
        )
        url = f"https://github.com/{repo}/releases/download/{tag}/{plan.OP_FILE}"
        lines = [statement.set_line(plan.Layout.DIRECT) for statement in bootstrap.add]
        lines.append(plan.cli_commit_confirmed(bootstrap.minutes, bootstrap.comment))
        lines.append(plan.cli_file_copy(url, plan.OP_PATH))
        lines.append(plan.cli_file_checksum(plan.OP_PATH))
    except (AttributeError, TypeError, ValueError) as exc:
        raise RecordError(f"cannot render the M4 bootstrap with jwicket_install.plan: {exc}") from exc
    return [str(line) for line in lines]


def check_m4_units(rendered: str, expected: Sequence[str]) -> None:
    present = set(rendered.splitlines())
    missing = [line for line in expected if line not in present]
    if missing:
        raise RecordError(
            "the release notes' M4 units differ from jwicket_install.plan; update "
            f".github/release-notes-lab-only.md so these lines appear exactly: {missing}"
        )


def tag_key(tag: str) -> Tuple[int, int, int, int]:
    """``v1.2.3.dev4`` as ``(1, 2, 3, 4)``, so tags sort as releases, not as strings."""
    match = _TAG_PARTS.match(tag)
    if match is None:
        raise RecordError(f"tag {tag[:80]!r} does not match {release_check.TAG_PATTERN.pattern}")
    major, minor, patch, dev = (int(part) for part in match.groups())
    return major, minor, patch, dev


def previous_record(tag: str, record_dir: Path) -> str:
    """The newest release record in ``record_dir`` older than ``tag``: the release the notes compare with."""
    key = tag_key(tag)
    try:
        names = sorted(path.name for path in record_dir.iterdir())
    except OSError as exc:
        raise RecordError(f"cannot list the release records in {record_dir}: {exc}") from exc
    older = []
    for name in names:
        match = _RECORD_FILE.match(name)
        path = record_dir / name
        if match and path.is_file() and not path.is_symlink() and tag_key(match.group(1)) < key:
            older.append(match.group(1))
    if not older:
        raise RecordError(
            f"no release record older than {tag} in {record_dir}: the notes have no release to compare with"
        )
    return max(older, key=tag_key)


def _split(text: str, heading: re.Pattern[str]) -> Tuple[str, List[Tuple[str, str]]]:
    """``(text before the first heading, [(heading, body), ...])``, each body stripped of blank edges."""
    matches = list(heading.finditer(text))
    head = text[: matches[0].start()] if matches else text
    parts = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        parts.append((match.group(1), text[match.end() : end].strip("\n")))
    return head, parts


def changelog_sections(text: str) -> Dict[str, str]:
    """``{tag or 'Unreleased': body}``. Any other '## ' heading, or a name twice, is an error: a stray
    heading would otherwise make the text under it part of the release above it."""
    sections: Dict[str, str] = {}
    for heading, body in _split(text, _H2)[1]:
        match = _CHANGELOG_NAME.match(heading)
        name = match.group(1) if match else ""
        if name != CHANGELOG_UNRELEASED and not release_check.TAG_PATTERN.match(name):
            raise RecordError(
                f"CHANGELOG.md heading '## {heading[:80]}' is neither '## {CHANGELOG_UNRELEASED}' nor a tag"
            )
        if name in sections:
            raise RecordError(f"CHANGELOG.md has two '## {name}' sections")
        sections[name] = body
    return sections


def check_no_relative_links(text: str, what: str) -> None:
    """The release page resolves no relative link; a path in backticks or an https URL is what works."""
    match = _RELATIVE_LINK.search(text)
    if match:
        raise RecordError(f"{what} has a link that is not an absolute https URL ({match.group(0)[:80]}); "
                          "the release page would not resolve it")


def check_unwrapped(text: str, what: str) -> None:
    """Each paragraph and list item on one line. Text copied unchanged into the release notes must not be
    hard-wrapped: the release page is taken to show every line break, as GitHub shows one in a comment
    (inferred), so a wrapped line would break mid-sentence there. Code fences are left alone."""
    previous = ""
    fenced = False
    for line in text.split("\n"):
        if _FENCE_LINE.match(line):
            fenced, previous = not fenced, ""
            continue
        if fenced:
            continue
        if line.strip() and previous.strip() and not _BLOCK_START.match(line):
            raise RecordError(
                f"{what} carries a paragraph or list item on to the next line ({line.strip()[:60]!r}); "
                "write each on one line, since the text is copied unchanged into the release notes"
            )
        previous = "" if _HEADING_LINE.match(line) else line


def check_section(body: str, name: str) -> str:
    """A CHANGELOG.md section's body, checked: both ``CHANGELOG_PARTS`` with text, no relative link, nothing
    that could be read as a placeholder, no hard-wrapped line. ``name`` is the tag, or ``Unreleased``, for
    the messages."""
    parts = dict(_split(body, _H3)[1])
    for part in CHANGELOG_PARTS:
        if not parts.get(part, "").strip():
            raise RecordError(f"the {name} section of CHANGELOG.md has no '### {part}' text")
    if "@@" in body or "\r" in body:
        raise RecordError(f"the {name} section of CHANGELOG.md contains '@@' or a carriage return")
    check_no_relative_links(body, f"the {name} section of CHANGELOG.md")
    check_unwrapped(body, f"the {name} section of CHANGELOG.md")
    return body


def changelog_section(text: str, tag: str) -> str:
    """The body of ``## <tag>`` in CHANGELOG.md, checked by :func:`check_section`."""
    tag_key(tag)
    body = changelog_sections(text).get(tag)
    if body is None:
        raise RecordError(
            f"CHANGELOG.md has no '## {tag}' section; the version bump renames '## {CHANGELOG_UNRELEASED}' to it"
        )
    return check_section(body, tag)


def unreleased_section(text: str) -> Optional[str]:
    """The body of ``## Unreleased``, or None when there is none or it holds no text yet.

    The version bump renames Unreleased to the new tag and starts a new one, which is empty, or holds
    only the part headings, until the next change; that passes. Once it holds any text it becomes the
    next tag's section, so it is held to the same rules now (:func:`check_section`)."""
    body = changelog_sections(text).get(CHANGELOG_UNRELEASED)
    if body is None:
        return None
    head, parts = _split(body, _H3)
    if not head.strip() and not any(part.strip() for _heading, part in parts):
        return None
    return check_section(body, CHANGELOG_UNRELEASED)


def previous_changelog_tag(text: str, tag: str) -> Optional[str]:
    """The newest release in CHANGELOG.md older than ``tag``, or None."""
    key = tag_key(tag)
    older = [name for name in changelog_sections(text) if name != CHANGELOG_UNRELEASED and tag_key(name) < key]
    return max(older, key=tag_key) if older else None


def changelog_values(changelog: str, tag: str, record_dir: Path) -> Dict[str, str]:
    """``CHANGES`` and ``PREVIOUS_TAG`` for the notes. The previous release in CHANGELOG.md must be the
    newest release record on this commit, so 'since' names the release the section was written against."""
    changes = changelog_section(changelog, tag)
    previous = previous_record(tag, record_dir)
    listed = previous_changelog_tag(changelog, tag)
    if listed != previous:
        raise RecordError(
            f"CHANGELOG.md's release before {tag} is {listed}, but the newest release record before it is "
            f"docs/releases/{previous}.sha256sums; record the previous release on main first, or fix CHANGELOG.md"
        )
    return {"CHANGES": changes, "PREVIOUS_TAG": previous}


def check_template_slots(template: str) -> None:
    """The parts of the template these notes rely on (Spec 006 section 11.6)."""
    lines = template.splitlines()
    if not lines or lines[0] != NOTES_TITLE.format(tag="@@TAG@@"):
        raise RecordError(f"the release-notes template must start with {NOTES_TITLE.format(tag='@@TAG@@')!r}")
    if template.count("@@CHANGES@@") != 1:
        raise RecordError("the release-notes template must hold @@CHANGES@@ (the tag's CHANGELOG.md section) once")
    if KNOWN_LIMITATIONS_HEADING not in lines:
        raise RecordError(f"the release-notes template has no '{KNOWN_LIMITATIONS_HEADING}' block")
    if lines.count(ALPHA_EXIT_SLOT) != 1:
        raise RecordError(
            "the release-notes template must hold the Alpha Exit line (ALPHA_EXIT_SLOT) once, on its own line"
        )
    check_unwrapped(template, "the release-notes template")


def check_what_changed(rendered: str, previous: str) -> None:
    """Every "What changed since <tag>" in the notes names the previous release record, and nothing else."""
    for match in _WHAT_CHANGED.finditer(rendered):
        named = match.group(1).rstrip(".,;:)")
        if named != previous:
            raise RecordError(
                f"the notes say 'What changed since {named[:40]}', but the previous release record is {previous}; "
                "remove the hand-written text and keep the changes in CHANGELOG.md"
            )


def render_template(template: str, values: Mapping[str, str]) -> str:
    """Replace ``@@NAME@@`` placeholders. Unknown or unused placeholders and leftovers are errors."""
    used = set(PLACEHOLDER.findall(template))
    unknown = sorted(used - set(values))
    if unknown:
        raise RecordError(f"the template uses unknown placeholders: {', '.join(unknown)}")
    rendered = PLACEHOLDER.sub(lambda m: values[m.group(1)], template)
    if "@@" in rendered:
        raise RecordError("the rendered notes still contain '@@'")
    return rendered


def notes_values(assets: Assets, *, tag: str, commit: str, repo: str) -> Dict[str, str]:
    version, source_ref, payload = bundle_header(assets.directory / BUNDLE_FILE)
    if version != assets.version:
        raise RecordError(f"the bundle header says jwicket {version}, the tag says {assets.version}")
    if source_ref != commit:
        raise RecordError(f"the bundle header records source ref {source_ref[:60]!r}, not {commit}")
    sums_sha256 = hashlib.sha256(assets.sums_text.encode("ascii")).hexdigest()
    wheel = wheel_file(assets.version)
    values = {
        "TAG": tag,
        "VERSION": assets.version,
        "COMMIT": commit,
        "REPO": repo,
        "PAYLOAD_SHA256": payload,
        "BUNDLE_SHA256": assets.sums[BUNDLE_FILE],
        "OP_SHA256": assets.sums[OP_FILE],
        "WHEEL_NAME": wheel,
        "WHEEL_SHA256": assets.sums[wheel],
        "REQUIREMENTS_SHA256": assets.sums[REQUIREMENTS_FILE],
        "SUMS_SHA256": sums_sha256,
        "SHA256SUMS": assets.sums_text.rstrip("\n"),
    }
    for key, value in values.items():
        if "@@" in value or "\r" in value:
            raise RecordError(f"value for {key} is not allowed in the notes")
    return values


def render_notes(
    template: str,
    assets: Assets,
    *,
    tag: str,
    commit: str,
    repo: str,
    constants: Mapping[str, str],
    m4_lines: Optional[Sequence[str]] = None,
    changelog: Optional[str] = None,
    record_dir: Path = DEFAULT_RECORD_DIR,
) -> str:
    """The notes; ``m4_lines`` (from :func:`m4_unit_lines`) must each appear as a whole line.
    ``changelog`` is CHANGELOG.md's text (read from the checkout when None)."""
    check_template_constants(template, constants)
    check_template_slots(template)
    if changelog is None:
        changelog = read_text(DEFAULT_CHANGELOG, "CHANGELOG.md")
    values = notes_values(assets, tag=tag, commit=commit, repo=repo)
    values.update(changelog_values(changelog, tag, record_dir))
    rendered = render_template(template, values)
    check_what_changed(rendered, values["PREVIOUS_TAG"])
    if m4_lines is not None:
        check_m4_units(rendered, m4_lines)
    return rendered


def read_text(path: Path, what: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise RecordError(f"cannot read {what} ({path}): {exc}") from exc


# --- downloading and verifying -------------------------------------------------------------------


def run_tool(argv: Sequence[str], timeout: int, stdin: Optional[bytes] = None) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(  # noqa: S603 - argument list, no shell; tags, names and paths are validated
        list(argv), input=stdin, capture_output=True, timeout=timeout, check=False
    )


def _find(tool: str) -> str:
    path = shutil.which(tool)
    if path is None or not Path(path).is_absolute():  # a relative result (an empty or '.' PATH entry) never runs
        raise RecordError(f"{tool} is not on PATH as an absolute path")
    return path


def read_with_retries(argv: Sequence[str], what: str, runner: Runner, timeout: int = GH_TIMEOUT_S) -> bytes:
    """Run a read-only network command, retrying with back-off; never used for a write."""
    last = ""
    for attempt in range(1, READ_ATTEMPTS + 1):
        try:
            proc = runner(argv, timeout, None)
        except subprocess.TimeoutExpired:
            last = f"timed out after {timeout} s"
        except OSError as exc:
            raise RecordError(f"{what}: cannot run {argv[0]}: {exc}") from exc
        else:
            if proc.returncode == 0:
                return proc.stdout
            last = proc.stderr.decode("utf-8", errors="replace").strip()[:400] or f"exit status {proc.returncode}"
        if attempt < READ_ATTEMPTS:
            delay = BACKOFF_S * (2 ** (attempt - 1))
            LOG.warning(
                "%s failed (attempt %d of %d: %s); retrying in %.0f s", what, attempt, READ_ATTEMPTS, last, delay
            )
            time.sleep(delay)
    raise RecordError(f"{what} failed after {READ_ATTEMPTS} attempts: {last}")


def parse_gh_version(output: str) -> Optional[Tuple[int, int, int]]:
    """``(major, minor, patch)`` from the first line of ``gh --version``, or None when it is not that form."""
    lines = output.strip().splitlines()
    match = _GH_VERSION.match(lines[0].strip()) if lines else None
    if match is None:
        return None
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def dotted(version: Sequence[int]) -> str:
    return ".".join(str(part) for part in version)


def check_gh_version(runner: Runner) -> Tuple[int, int, int]:
    """Refuse a gh older than ``GH_MIN_VERSION``, or one whose version cannot be read (fail closed)."""
    gh = _find("gh")
    floor = dotted(GH_MIN_VERSION)
    try:
        proc = runner([gh, "--version"], GH_VERSION_TIMEOUT_S, None)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RecordError(f"gh --version failed to run: {exc}; gh {floor} or later is required") from exc
    version = parse_gh_version(proc.stdout.decode("utf-8", errors="replace")) if proc.returncode == 0 else None
    if version is None:
        raise RecordError(
            f"cannot read gh's version (gh --version exited {proc.returncode}); gh {floor} or later is required "
            "(GHSA-8xvp-7hj6-mcj9, docs/install.md)"
        )
    if version < GH_MIN_VERSION:
        raise RecordError(
            f"gh older than {floor} ({dotted(version)}): update gh before verifying a release "
            "(GHSA-8xvp-7hj6-mcj9, docs/install.md)"
        )
    return version


def download(tag: str, repo: str, directory: Path, names: Sequence[str], runner: Runner) -> None:
    gh = _find("gh")
    argv = [gh, "release", "download", tag, "--repo", repo, "--dir", str(directory)]
    for name in names:
        argv += ["--pattern", name]
    read_with_retries(argv, f"gh release download {tag}", runner)
    present = sorted(p.name for p in directory.iterdir())
    if present != sorted(names):
        raise RecordError(f"the release {tag} provided {present}, expected {sorted(names)}")


def verify_attestation(tag: str, repo: str, assets: Assets, runner: Runner) -> List[str]:
    """P-A: the immutable release's attestation covers every asset, ``SHA256SUMS`` included."""
    gh = _find("gh")
    read_with_retries([gh, "release", "verify", tag, "--repo", repo], f"gh release verify {tag}", runner)
    checked = []
    for name in [*expected_assets(assets.version), SUMS_FILE]:
        path = assets.directory / name
        read_with_retries(
            [gh, "release", "verify-asset", tag, str(path), "--repo", repo], f"gh release verify-asset {name}", runner
        )
        checked.append(name)
    return checked


def verify_signature(
    assets: Assets, *, allowed_signers: Path, identity: str, namespace: str, runner: Runner
) -> None:
    """The owner's SSH signature of ``SHA256SUMS`` (private repositories without attestations, 11.5)."""
    if not SIGNER_TOKEN.match(identity) or not SIGNER_TOKEN.match(namespace):
        raise RecordError("--identity and --namespace must be plain tokens such as owner@example.org")
    if not allowed_signers.is_file():
        raise RecordError(f"{allowed_signers} does not exist; the owner's public key must be on main first")
    signature = assets.directory / SIGNATURE_FILE
    if not signature.is_file():
        raise RecordError(f"the release has no {SIGNATURE_FILE}")
    keygen = _find("ssh-keygen")
    argv = [keygen, "-Y", "verify", "-f", str(allowed_signers), "-I", identity, "-n", namespace, "-s", str(signature)]
    try:
        proc = runner(argv, SSH_KEYGEN_TIMEOUT_S, (assets.directory / SUMS_FILE).read_bytes())
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RecordError(f"ssh-keygen -Y verify failed to run: {exc}") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", errors="replace").strip()[:400]
        raise RecordError(f"the signature of {SUMS_FILE} does not verify for {identity}: {detail}")


def record_from_git(ref: str, tag: str, runner: Runner) -> bytes:
    """P-C: ``docs/releases/<tag>.sha256sums`` as committed on ``ref`` (normally origin/main)."""
    if not release_check.REF_PATTERN.match(ref):
        raise RecordError(f"{ref[:80]!r} is not a plain revision name")
    git = _find("git")
    argv = [git, "-C", str(REPO_ROOT), "show", f"{ref}:docs/releases/{tag}.sha256sums"]
    try:
        proc = runner(argv, GIT_TIMEOUT_S, None)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RecordError(f"git show failed to run: {exc}") from exc
    if proc.returncode != 0:
        raise RecordError(f"no release record for {tag} on {ref} (docs/releases/{tag}.sha256sums)")
    return proc.stdout


def fetch_verified(
    tag: str,
    repo: str,
    directory: Path,
    *,
    verify: str,
    runner: Runner,
    allowed_signers: Path = DEFAULT_ALLOWED_SIGNERS,
    identity: Optional[str] = None,
    namespace: Optional[str] = None,
    record_ref: str = "origin/main",
) -> Tuple[Assets, str]:
    version = validate_tag(tag)
    validate_repo(repo)
    if verify not in ("attestation", "signature", "record"):
        raise RecordError(f"unknown verification {verify!r}")
    names = [*expected_assets(version), SUMS_FILE]
    if verify == "signature":
        names.append(SIGNATURE_FILE)
    check_gh_version(runner)  # every path downloads with gh, so an old gh is refused before any read
    download(tag, repo, directory, names, runner)
    assets = load_assets(directory, version)
    if verify == "attestation":
        checked = verify_attestation(tag, repo, assets, runner)
        how = f"immutable-release attestation (gh release verify-asset: {', '.join(checked)})"
    elif verify == "signature":
        if identity is None or namespace is None:
            raise RecordError("--verify signature needs --identity and --namespace")
        verify_signature(assets, allowed_signers=allowed_signers, identity=identity, namespace=namespace, runner=runner)
        how = f"owner signature ({identity}, namespace {namespace})"
    elif verify == "record":
        if record_from_git(record_ref, tag, runner) != assets.sums_text.encode("ascii"):
            raise RecordError(f"{SUMS_FILE} differs from docs/releases/{tag}.sha256sums on {record_ref}")
        how = f"release record on {record_ref}"
    else:
        raise RecordError(f"unknown verification {verify!r}")
    return assets, how


def write_record(assets: Assets, tag: str, out_dir: Path) -> Tuple[Path, bool]:
    """Write ``<out_dir>/<tag>.sha256sums``. A record never changes: an existing different one is refused."""
    target = out_dir / f"{tag}.sha256sums"
    data = assets.sums_text.encode("ascii")
    if target.exists():
        if target.is_symlink() or target.read_bytes() != data:
            raise RecordError(f"{target} exists and differs from the verified {SUMS_FILE}; a record never changes")
        return target, False
    write_text_file(target, data)
    return target, True


def copy_container_context(assets: Assets, out_dir: Path) -> List[str]:
    """The installer wheel and requirements, with a SHA256SUMS of the two, into an empty directory."""
    if out_dir.exists() and (out_dir.is_symlink() or not out_dir.is_dir() or any(out_dir.iterdir())):
        raise RecordError(f"{out_dir} must be absent or an empty directory")
    out_dir.mkdir(parents=True, exist_ok=True)
    names = [wheel_file(assets.version), REQUIREMENTS_FILE]
    lines = []
    for name in names:
        shutil.copyfile(assets.directory / name, out_dir / name)
        lines.append(f"{assets.sums[name]}  {name}\n")
    write_text_file(out_dir / SUMS_FILE, "".join(lines).encode("ascii"))
    return names


# --- the Alpha Exit record, after publication ------------------------------------------------------


def alpha_exit_record(commit: str, path: str, runner: Runner, record_ref: str = "origin/main") -> str:
    """The Alpha Exit record's text at ``commit``, read with local git; ``commit`` must be on ``record_ref``,
    so the linked record is one a reviewed pull request put on main."""
    if not release_check.SHA_PATTERN.match(commit):
        raise RecordError("--record-commit must be a 40-character lowercase hexadecimal SHA")
    if not RECORD_PATH.match(path):
        raise RecordError(f"--record {path[:120]!r} is not a Markdown file under docs/")
    if not release_check.REF_PATTERN.match(record_ref):
        raise RecordError(f"{record_ref[:80]!r} is not a plain revision name")
    git = _find("git")
    try:
        ancestry = runner(
            [git, "-C", str(REPO_ROOT), "merge-base", "--is-ancestor", commit, record_ref], GIT_TIMEOUT_S, None
        )
        if ancestry.returncode != 0:
            raise RecordError(
                f"{commit[:12]} is not on {record_ref}: the record must be on main, by a reviewed pull request, first"
            )
        proc = runner([git, "-C", str(REPO_ROOT), "show", f"{commit}:{path}"], GIT_TIMEOUT_S, None)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RecordError(f"git failed to run: {exc}") from exc
    if proc.returncode != 0:
        raise RecordError(f"there is no {path} at {commit[:12]}")
    try:
        return proc.stdout.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise RecordError(f"{path} at {commit[:12]} is not UTF-8") from exc


def record_limitations(record: str, tag: str, path: str) -> str:
    """The record's ``## Known limitations`` section, checked like a CHANGELOG.md section; the record must
    name ``tag``, so a record for another release is not linked by mistake."""
    if re.search(re.escape(tag) + r"(?![0-9])", record) is None:
        raise RecordError(f"{path} does not name {tag}")
    body = dict(_split(record, _H2)[1]).get("Known limitations", "")
    if not body.strip():
        raise RecordError(f"{path} has no '## Known limitations' section with text")
    if "@@" in body or "\r" in body:
        raise RecordError(f"the known limitations of {path} contain '@@' or a carriage return")
    check_no_relative_links(body, f"the known limitations of {path}")
    check_unwrapped(body, f"the known limitations of {path}")
    return body


def alpha_exit_notes(notes: str, *, tag: str, repo: str, commit: str, path: str, limitations: str) -> str:
    """``notes`` with ``ALPHA_EXIT_SLOT`` replaced by the record's link and known limitations."""
    validate_tag(tag)
    validate_repo(repo)
    lines = notes.replace("\r\n", "\n").split("\n")
    if lines[0] != NOTES_TITLE.format(tag=tag):
        raise RecordError(f"the saved notes are not those of {tag}: they start {lines[0][:80]!r}")
    if lines.count(ALPHA_EXIT_SLOT) != 1:
        raise RecordError("the saved notes do not hold the Alpha Exit line once; were they updated already?")
    link = f"https://github.com/{repo}/blob/{commit}/{path}"
    replacement = (
        f"**Alpha Exit record:** [`{path}`]({link}), at commit `{commit[:12]}` on `main`, added to these notes "
        "after publication. An Alpha Exit decision marks no gate or matrix cell passed. The record's known "
        "limitations, copied unchanged:\n\n" + limitations
    )
    index = lines.index(ALPHA_EXIT_SLOT)
    return "\n".join([*lines[:index], replacement, *lines[index + 1 :]])


def release_edit_command(tag: str, repo: str, notes_file: Path) -> List[str]:
    """What the owner runs to publish the updated notes; this tool never runs it."""
    return ["gh", "release", "edit", tag, "--repo", repo, "--notes-file", str(notes_file)]


# --- command line --------------------------------------------------------------------------------


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="release_record.py", description="Release notes and records for lab pre-releases."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    notes = sub.add_parser("notes", help="render the release notes from the template (release workflow)")
    notes.add_argument("--dist", type=Path, required=True, help="directory with the assets and SHA256SUMS")
    notes.add_argument("--tag", required=True)
    notes.add_argument("--commit", required=True, help="the source commit (40 hex)")
    notes.add_argument("--repo", required=True, help="owner/name")
    notes.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE)
    notes.add_argument(
        "--changelog", type=Path, default=DEFAULT_CHANGELOG, help="its '## <tag>' section fills @@CHANGES@@"
    )
    notes.add_argument(
        "--record-dir", type=Path, default=DEFAULT_RECORD_DIR, help="the release records (docs/releases)"
    )
    notes.add_argument("--out", type=Path, required=True)

    for name, help_text in (
        ("record", "verify a published release and write docs/releases/<tag>.sha256sums"),
        ("fetch", "verify a published release and copy the wheel and requirements into a directory"),
    ):
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("--tag", required=True)
        cmd.add_argument("--repo", required=True, help="owner/name")
        choices = ["attestation", "signature"] + (["record"] if name == "fetch" else [])
        cmd.add_argument("--verify", choices=choices, default="attestation")
        cmd.add_argument("--allowed-signers", type=Path, default=DEFAULT_ALLOWED_SIGNERS)
        cmd.add_argument("--identity", help="the owner's principal in allowed_signers (--verify signature)")
        cmd.add_argument("--namespace", help="the signature namespace, e.g. jwicket-release@example.org")
        if name == "record":
            cmd.add_argument("--out-dir", type=Path, default=DEFAULT_RECORD_DIR)
        else:
            cmd.add_argument("--out-dir", type=Path, required=True)
            cmd.add_argument(
                "--record-ref", default="origin/main", help="where the release record is read (--verify record)"
            )

    alpha = sub.add_parser(
        "alpha-exit", help="add an Alpha Exit record's link and known limitations to saved release notes (no network)"
    )
    alpha.add_argument("--tag", required=True)
    alpha.add_argument("--repo", required=True, help="owner/name")
    alpha.add_argument(
        "--notes", type=Path, required=True,
        help="the published notes, saved with: gh release view <tag> --repo <owner/name> --json body --jq .body",
    )
    alpha.add_argument("--record", required=True, help="the Alpha Exit record's path in the repository, under docs/")
    alpha.add_argument("--record-commit", required=True, help="a commit on origin/main that holds the record (40 hex)")
    alpha.add_argument("--out", type=Path, required=True, help="where the updated notes are written")
    return parser.parse_args(argv)


def _notes(args: argparse.Namespace) -> int:
    version = validate_tag(args.tag)
    validate_repo(args.repo)
    if not release_check.SHA_PATTERN.match(args.commit):
        raise RecordError("--commit must be a 40-character lowercase hexadecimal SHA")
    assets = load_assets(args.dist, version)
    try:
        template = args.template.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise RecordError(f"cannot read the template {args.template}: {exc}") from exc
    changelog = read_text(args.changelog, "CHANGELOG.md")
    plan = load_plan()
    m4_lines = m4_unit_lines(plan, op_sha256=assets.sums[OP_FILE], tag=args.tag, repo=args.repo)
    text = render_notes(template, assets, tag=args.tag, commit=args.commit, repo=args.repo,
                        constants=plan_constants(plan), m4_lines=m4_lines, changelog=changelog,
                        record_dir=args.record_dir)
    write_text_file(args.out, text.encode("utf-8"))
    print(f"{args.out}: release notes for {args.tag} ({len(text)} characters)")
    return 0


def _record_or_fetch(args: argparse.Namespace) -> int:
    with tempfile.TemporaryDirectory(prefix="jwicket-release-") as tmp:
        assets, how = fetch_verified(
            args.tag,
            args.repo,
            Path(tmp),
            verify=args.verify,
            runner=run_tool,
            allowed_signers=args.allowed_signers,
            identity=args.identity,
            namespace=args.namespace,
            record_ref=getattr(args, "record_ref", "origin/main"),
        )
        print(f"{args.tag}: {SUMS_FILE} and every asset verified by {how}")
        if args.command == "record":
            target, written = write_record(assets, args.tag, args.out_dir)
            print(f"{target}: {'written' if written else 'already recorded, identical'}; "
                  "add it to main with a reviewed pull request")
        else:
            names = copy_container_context(assets, args.out_dir)
            print(f"{args.out_dir}: {', '.join(names)} and {SUMS_FILE}")
    return 0


def _alpha_exit(args: argparse.Namespace) -> int:
    validate_tag(args.tag)
    validate_repo(args.repo)
    notes = read_text(args.notes, "the saved release notes")
    record = alpha_exit_record(args.record_commit, args.record, run_tool)
    limitations = record_limitations(record, args.tag, args.record)
    text = alpha_exit_notes(
        notes, tag=args.tag, repo=args.repo, commit=args.record_commit, path=args.record, limitations=limitations
    )
    write_text_file(args.out, text.encode("utf-8"))
    print(f"{args.out}: the notes of {args.tag} with the Alpha Exit record {args.record} at {args.record_commit[:12]}")
    floor = dotted(GH_MIN_VERSION)
    print(f"Nothing was sent to GitHub. Read the file; to publish it, the owner runs (gh {floor} or later):")
    print("  " + " ".join(shlex.quote(word) for word in release_edit_command(args.tag, args.repo, args.out)))
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="release_record: %(levelname)s %(message)s", stream=sys.stderr)
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        if args.command == "notes":
            return _notes(args)
        if args.command == "alpha-exit":
            return _alpha_exit(args)
        return _record_or_fetch(args)
    except RecordError as exc:
        LOG.error("%s", exc)
        return 1
    except OSError as exc:
        LOG.error("file error: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
