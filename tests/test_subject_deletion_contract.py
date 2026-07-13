from __future__ import annotations

import unittest
from pathlib import Path


class SubjectDeletionContractTests(unittest.TestCase):
    def test_both_desktop_apps_expose_safe_current_subject_deletion(self) -> None:
        root = Path(__file__).resolve().parents[1]
        mac_source = (root / "native_mac_app" / "main.swift").read_text(encoding="utf-8")
        windows_source = (root / "windows_app.py").read_text(encoding="utf-8")

        self.assertIn("删除当前科目", mac_source)
        self.assertIn("deleteCurrentSubject", mac_source)
        self.assertIn("removeItem(at: draftURL)", mac_source)
        self.assertIn("subjectDrafts.removeAll", mac_source)
        self.assertIn("resetForNewSubject()", mac_source)

        self.assertIn("删除当前科目", windows_source)
        self.assertIn("def delete_current_subject", windows_source)
        self.assertIn("path.unlink()", windows_source)
        self.assertIn("self.subject_drafts = [item for item in self.subject_drafts if item.id != self.current_subject_id]", windows_source)
        self.assertIn("self.reset_for_new_subject()", windows_source)


if __name__ == "__main__":
    unittest.main()
