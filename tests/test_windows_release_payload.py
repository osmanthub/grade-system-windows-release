from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path
import re

from scripts.verify_windows_release_payload import find_user_data_entries


class WindowsReleasePayloadTests(unittest.TestCase):
    def _write_archive(self, names: list[str]) -> Path:
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        archive = Path(root.name) / "release.zip"
        with zipfile.ZipFile(archive, "w") as package:
            for name in names:
                package.writestr(name, "fixture")
        return archive

    def test_runtime_only_archive_is_accepted(self) -> None:
        archive = self._write_archive(
            [
                "学生一体化成绩系统/学生一体化成绩系统.exe",
                "学生一体化成绩系统/_internal/docx/templates/default.docx",
                "学生一体化成绩系统/README.md",
            ]
        )

        self.assertEqual(find_user_data_entries(archive), [])

    def test_course_draft_and_exported_workbook_are_rejected(self) -> None:
        archive = self._write_archive(
            [
                "学生一体化成绩系统/课程配置.json",
                "学生一体化成绩系统/output/学生成绩.xlsx",
                "学生一体化成绩系统/学生一体化成绩系统.exe",
            ]
        )

        self.assertEqual(
            find_user_data_entries(archive),
            [
                "学生一体化成绩系统/output/学生成绩.xlsx",
                "学生一体化成绩系统/课程配置.json",
            ],
        )

    def test_windows_build_stops_when_payload_scan_fails(self) -> None:
        build_script = Path("scripts/build_windows_setup.ps1").read_text(encoding="utf-8")

        self.assertRegex(
            build_script,
            re.compile(
                r"verify_windows_release_payload\.py \$PortableZipPath\s*"
                r"if \(\$LASTEXITCODE -ne 0\) \{\s*"
                r'throw "Windows release payload verification failed"',
                re.MULTILINE,
            ),
        )


if __name__ == "__main__":
    unittest.main()
