"""The project's license, and where each release asset carries it (owner decision, 2026-12-10: Apache-2.0).

``LICENSE`` must stay the canonical apache.org text of the Apache License 2.0, byte for byte, appendix
included. ``NOTICE`` names the work and its copyright holder, "the J-Wicket authors". ``pyproject.toml``
declares the SPDX identifier. Of the release assets, the two single files a redistributor copies on their
own (the bundle, ``dist/jwicket.py``, and the on-box op script, ``dist/jwicket-install-op.py``) carry the
SPDX and copyright lines right after the shebang, and the installer wheel carries ``LICENSE`` and ``NOTICE``
in its ``.dist-info`` directory with ``License: Apache-2.0`` in its metadata.
"""

from __future__ import annotations

import hashlib
import io
import re
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.append(str(TOOLS))

import build_wheel  # noqa: E402 - tools/ is on sys.path now
import bundle  # noqa: E402
from jwicket_install import build_op  # noqa: E402

# SHA-256 of https://www.apache.org/licenses/LICENSE-2.0.txt, the canonical text.
APACHE_2_0_SHA256 = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
SPDX_LINE = "# SPDX-License-Identifier: Apache-2.0"
COPYRIGHT = "Copyright 2026 the J-Wicket authors"
EPOCH = 1764000000


def project_table(text: str) -> str:
    """The body of pyproject.toml's [project] table (no TOML library before Python 3.11)."""
    match = re.search(r"^\[project\]\n(.*?)(?=^\[|\Z)", text, re.MULTILINE | re.DOTALL)
    if match is None:
        raise AssertionError("pyproject.toml has no [project] table")
    return match.group(1)


class RepositoryFilesTests(unittest.TestCase):
    def test_license_is_the_canonical_apache_2_0_text(self) -> None:
        data = (REPO / "LICENSE").read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), APACHE_2_0_SHA256)

    def test_notice_names_the_work_the_holder_and_the_license(self) -> None:
        lines = (REPO / "NOTICE").read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[:2], ["J-Wicket", COPYRIGHT])
        self.assertTrue(any("Apache License" in line and "LICENSE" in line for line in lines[2:]))

    def test_pyproject_declares_apache_2_0(self) -> None:
        table = project_table((REPO / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertRegex(table, r'(?m)^license = "Apache-2\.0"$')
        self.assertRegex(table, r'(?m)^license-files = \["LICENSE", "NOTICE"\]$')


class ReleaseAssetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="jwicket-license-"))
        built = bundle.build(source_ref="abc123")
        cls.bundle_text = built.text
        path = cls.tmp / "jwicket.py"
        path.write_text(built.text, encoding="ascii")
        cls.op_text = build_op.build(path, f"v{built.version}", "owner/repo").text

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def check_head(self, text: str) -> None:
        lines = text.splitlines()
        self.assertEqual(lines[0], "#!/usr/bin/env python3")
        self.assertEqual(lines[1], SPDX_LINE)
        self.assertEqual(lines[2], f"# {COPYRIGHT}")
        self.assertTrue(lines[3].startswith('"""J-Wicket '), lines[3])

    def test_the_bundle_starts_with_the_spdx_line(self) -> None:
        self.check_head(self.bundle_text)
        self.assertEqual(bundle.LICENSE_HEADER, f"{SPDX_LINE}\n# {COPYRIGHT}\n")

    def test_the_op_script_starts_with_the_spdx_line(self) -> None:
        self.check_head(self.op_text)
        self.assertEqual(build_op.LICENSE_HEADER, bundle.LICENSE_HEADER)

    def test_the_wheel_carries_license_and_notice(self) -> None:
        wheel = build_wheel.build(TOOLS / "jwicket_install", source_date_epoch=EPOCH)
        dist_info = f"jwicket_install-{wheel.version}.dist-info"
        with zipfile.ZipFile(io.BytesIO(wheel.data)) as archive:
            for name in ("LICENSE", "NOTICE"):
                self.assertEqual(archive.read(f"{dist_info}/{name}"), (REPO / name).read_bytes(), name)
            metadata = archive.read(f"{dist_info}/METADATA").decode("utf-8")
        self.assertIn("\nLicense: Apache-2.0\n", metadata)
        self.assertIn("\nClassifier: License :: OSI Approved :: Apache Software License\n", metadata)

    def test_the_wheel_build_refuses_a_tree_without_the_license_files(self) -> None:
        with self.assertRaisesRegex(build_wheel.BuildError, "LICENSE"):
            build_wheel.build(TOOLS / "jwicket_install", source_date_epoch=EPOCH, license_dir=self.tmp)


if __name__ == "__main__":
    unittest.main()
