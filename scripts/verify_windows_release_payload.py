from __future__ import annotations

import sys
import zipfile
from pathlib import PurePosixPath


USER_DATA_FILE_NAMES = {
    "课程配置.json",
    "课程流程记录.json",
    "课程记录索引.json",
    "科目草稿索引.json",
    "自动保存草稿.json",
}
USER_DATA_SUFFIXES = {".xlsx", ".xlsm", ".csv", ".sqlite", ".db", ".pdf"}
USER_DATA_DIRECTORY_NAMES = {"科目草稿", "user_data_backups", "app_backups"}


def is_user_data_entry(name: str) -> bool:
    path = PurePosixPath(name.replace("\\", "/"))
    parts = path.parts
    if not parts or name.endswith("/"):
        return False
    if path.name in USER_DATA_FILE_NAMES:
        return True
    if any(part in USER_DATA_DIRECTORY_NAMES for part in parts):
        return True
    if "output" in parts:
        return True
    if path.suffix.lower() in USER_DATA_SUFFIXES:
        return True
    return path.suffix.lower() == ".docx" and "_internal" not in parts


def find_user_data_entries(archive_path: str | PurePosixPath) -> list[str]:
    with zipfile.ZipFile(archive_path) as archive:
        return sorted(name for name in archive.namelist() if is_user_data_entry(name))


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("Usage: verify_windows_release_payload.py <portable-release.zip>")
        return 2

    findings = find_user_data_entries(argv[1])
    if findings:
        print("Windows release payload contains user data:")
        print("\n".join(findings))
        return 1

    print("Windows release payload verified: no course, student, draft, export, or database data found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
