"""settings.py file trust, without root: owners and links that only root could make on disk.

``test_settings.py`` and ``test_result_files.py`` give files away with ``chown``, so unless the suite
runs as root those tests skip or check only the half an ordinary account can set up (the unit-test
jobs in CI run as an ordinary account, not in a root container). Here the directory walk and the file
checks read stat results built by hand (as ``test_result_files.py``'s trust-rule test does): the
module's ``os`` is replaced by a stand-in whose ``lstat``, ``fstat`` and ``readlink`` answer from a
synthetic tree and which passes everything else to the real ``os``. Nothing on disk changes owner.
"""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from unittest import mock

from jwicket import settings as S
from jwicket.settings import ConfigError

ME = os.geteuid()
OTHER = ME + 1  # never root, never this account
ROOT = 0


def st(kind: int, mode: int, uid: int, ino: int = 7) -> os.stat_result:
    """An lstat result: (mode, ino, dev, nlink, uid, gid, size, atime, mtime, ctime)."""
    return os.stat_result((kind | mode, ino, 1, 1, uid, 0, 4096, 0, 0, 0))


def directory(uid: int = ROOT, mode: int = 0o755) -> os.stat_result:
    return st(stat.S_IFDIR, mode, uid)


def regular(uid: int = ME, mode: int = 0o644) -> os.stat_result:
    return st(stat.S_IFREG, mode, uid)


class Link:
    """A symbolic link in the synthetic tree: its owner and its target text."""

    def __init__(self, target: str, uid: int = ROOT) -> None:
        self.target = target
        self.stat = st(stat.S_IFLNK, 0o777, uid)


Entry = Union[os.stat_result, Link, OSError]


class SyntheticOs:
    """``os`` for jwicket.settings, with lstat and readlink answered from ``tree`` and fstat optionally
    replaced; every lstat is recorded so a test can see which names the walk looked at."""

    def __init__(self, tree: Dict[str, Entry], fstat: Optional[Any] = None) -> None:
        self.tree = tree
        self.looked: List[str] = []
        self._fstat = fstat

    def __getattr__(self, name: str) -> Any:
        return getattr(os, name)

    def lstat(self, path: Any) -> os.stat_result:
        key = os.fspath(path)
        self.looked.append(key)
        entry = self.tree.get(key)
        if entry is None:
            raise FileNotFoundError(2, "No such file or directory", key)
        if isinstance(entry, OSError):
            raise entry
        return entry.stat if isinstance(entry, Link) else entry

    def readlink(self, path: Any) -> str:
        entry = self.tree.get(os.fspath(path))
        if isinstance(entry, Link):
            return entry.target
        raise OSError(22, "Invalid argument", os.fspath(path))

    def fstat(self, fd: int) -> os.stat_result:
        return self._fstat(fd) if self._fstat is not None else os.fstat(fd)


class SyntheticWalkTests(unittest.TestCase):
    def walk(self, tree: Dict[str, Entry], path: str) -> SyntheticOs:
        fake = SyntheticOs(tree)
        with mock.patch.object(S, "os", fake):
            S.check_directories(Path(path), label="settings file")
        return fake

    def refused(self, tree: Dict[str, Entry], path: str) -> str:
        with mock.patch.object(S, "os", SyntheticOs(tree)), self.assertRaises(ConfigError) as caught:
            S.check_directories(Path(path), label="settings file")
        return str(caught.exception)

    def test_a_root_owned_absolute_link_is_followed(self) -> None:
        tree: Dict[str, Entry] = {
            "/": directory(),
            "/jw-etc": Link("/jw-real/etc"),
            "/jw-real": directory(),
            "/jw-real/etc": directory(ME, 0o700),
        }
        fake = self.walk(tree, "/jw-etc/jwicket.ini")
        self.assertEqual(fake.looked, ["/", "/jw-etc", "/jw-real", "/jw-real/etc"])

    def test_a_root_owned_relative_link_is_followed_from_its_directory(self) -> None:
        tree: Dict[str, Entry] = {
            "/": directory(),
            "/jw-var": directory(),
            "/jw-var/db": Link("../jw-data/db"),  # as /var -> private/var on macOS, but relative with ..
            "/jw-data": directory(),
            "/jw-data/db": directory(ME, 0o700),
        }
        fake = self.walk(tree, "/jw-var/db/jwicket.ini")
        self.assertEqual(fake.looked, ["/", "/jw-var", "/jw-var/db", "/jw-data", "/jw-data/db"])

    def test_a_chain_of_root_owned_links_is_followed(self) -> None:
        tree: Dict[str, Entry] = {"/": directory(), "/jw-a": Link("jw-b"), "/jw-b": Link("/jw-c"), "/jw-c": directory()}
        fake = self.walk(tree, "/jw-a/jwicket.ini")
        self.assertEqual(fake.looked, ["/", "/jw-a", "/jw-b", "/jw-c"])

    def test_a_link_another_account_owns_is_refused(self) -> None:
        # Only root's links are followed, so this account's link is refused too, unless it is root.
        for owner in sorted({ME, OTHER} - {ROOT}):
            tree: Dict[str, Entry] = {"/": directory(), "/jw-etc": Link("/jw-real", uid=owner), "/jw-real": directory()}
            with self.subTest(owner=owner):
                message = self.refused(tree, "/jw-etc/jwicket.ini")
                self.assertEqual(
                    message,
                    f"/jw-etc above settings file is a symbolic link owned by uid {owner}; only a link owned "
                    "by root is followed",
                )

    def test_a_link_loop_is_refused(self) -> None:
        for tree in (
            {"/": directory(), "/jw-loop": Link("/jw-loop")},
            {"/": directory(), "/jw-a": Link("jw-b"), "/jw-b": Link("jw-a")},
        ):
            with self.subTest(tree=sorted(tree)):
                message = self.refused(dict(tree), "/jw-loop/jwicket.ini" if "/jw-loop" in tree else "/jw-a/x.ini")
                self.assertIn("too many symbolic links above settings file", message)

    def test_forty_links_are_followed_and_the_forty_first_is_refused(self) -> None:
        def chain(links: int) -> Dict[str, Entry]:
            tree: Dict[str, Entry] = {"/": directory(), f"/jw-{links}": directory()}
            for i in range(links):
                tree[f"/jw-{i}"] = Link(f"/jw-{i + 1}")
            return tree

        self.assertEqual(S.MAX_SYMLINK_HOPS, 40)
        self.walk(chain(40), "/jw-0/jwicket.ini")
        self.assertIn("too many symbolic links", self.refused(chain(41), "/jw-0/jwicket.ini"))

    def test_an_unreadable_link_is_a_config_error(self) -> None:
        tree: Dict[str, Entry] = {"/": directory(), "/jw-etc": Link("/jw-real")}
        fake = SyntheticOs(tree)
        unreadable = PermissionError(13, "Permission denied")
        with mock.patch.object(S, "os", fake), mock.patch.object(fake, "readlink", side_effect=unreadable), \
                self.assertRaises(ConfigError) as caught:
            S.check_directories(Path("/jw-etc/jwicket.ini"), label="settings file")
        self.assertEqual(str(caught.exception), "/jw-etc above settings file cannot be read: Permission denied")
        self.assertIs(caught.exception.__cause__, unreadable)

    def test_an_unreadable_directory_is_a_config_error(self) -> None:
        tree: Dict[str, Entry] = {"/": directory(), "/jw-etc": PermissionError(13, "Permission denied")}
        message = self.refused(tree, "/jw-etc/jwicket.ini")
        self.assertEqual(message, "directory /jw-etc above settings file cannot be read: Permission denied")

    def test_a_file_on_the_way_is_not_a_directory(self) -> None:
        tree: Dict[str, Entry] = {"/": directory(), "/jw-file": regular()}
        message = self.refused(tree, "/jw-file/jwicket.ini")
        self.assertEqual(message, "/jw-file above settings file /jw-file/jwicket.ini is not a directory")

    def test_a_link_target_must_pass_the_same_rules(self) -> None:
        """Following a root-owned link does not trust what it points at: the target directory is checked."""
        tree: Dict[str, Entry] = {"/": directory(), "/jw-etc": Link("/jw-open"), "/jw-open": directory(OTHER)}
        message = self.refused(tree, "/jw-etc/jwicket.ini")
        self.assertIn(f"directory /jw-open above settings file is owned by uid {OTHER}", message)


class SyntheticOwnerTests(unittest.TestCase):
    """A file owned by another account is refused (settings.py _check_file_stat), by both checks."""

    def test_check_trusted_file_refuses_a_file_another_account_owns(self) -> None:
        tree: Dict[str, Entry] = {
            "/": directory(),
            "/jw-state": directory(ME, 0o700),
            "/jw-state/jwicket.ini": regular(OTHER),
        }
        with mock.patch.object(S, "os", SyntheticOs(tree)), self.assertRaises(ConfigError) as caught:
            S.check_trusted_file(Path("/jw-state/jwicket.ini"), label="TLS certificate", secret=False)
        self.assertEqual(
            str(caught.exception),
            f"TLS certificate /jw-state/jwicket.ini is owned by uid {OTHER}; it must belong to the account "
            f"J-Wicket runs as (uid {ME}) or to root",
        )

    def test_root_and_this_account_may_own_it(self) -> None:
        for owner in (ROOT, ME):
            tree: Dict[str, Entry] = {
                "/": directory(),
                "/jw-state": directory(ME, 0o700),
                "/jw-state/tls.key": regular(owner, 0o600),
            }
            with self.subTest(owner=owner), mock.patch.object(S, "os", SyntheticOs(tree)):
                S.check_trusted_file(Path("/jw-state/tls.key"), label="TLS private key", secret=True)

    def test_read_trusted_text_refuses_an_opened_file_another_account_owns(self) -> None:
        """The opened file's owner comes from fstat: a real file, reported as owned by another uid."""
        work = Path(tempfile.mkdtemp(prefix="jwicket-trust-"))
        self.addCleanup(shutil.rmtree, str(work), True)
        os.chmod(work, 0o700)
        path = work / "jwicket.ini"
        path.write_text("[server]\nport = 9443\n", encoding="utf-8")
        os.chmod(path, 0o644)
        self.assertEqual(S.load_settings(path).server.port, 9443)  # as itself, it is read

        def owned_by_another(fd: int) -> os.stat_result:
            values = list(os.fstat(fd))
            values[4] = OTHER
            return os.stat_result(values)

        fake = SyntheticOs({}, fstat=owned_by_another)
        with mock.patch.object(S, "os", fake), mock.patch.object(fake, "lstat", os.lstat), \
                mock.patch.object(fake, "readlink", os.readlink), self.assertRaises(ConfigError) as caught:
            S.load_settings(path)
        self.assertIn(f"settings file {path} is owned by uid {OTHER}", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
