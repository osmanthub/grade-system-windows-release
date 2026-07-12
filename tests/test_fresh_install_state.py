from __future__ import annotations

import unittest

from windows_app import fresh_course_defaults


class FreshInstallStateTests(unittest.TestCase):
    def test_fresh_install_has_no_course_or_grade_data(self) -> None:
        defaults = fresh_course_defaults()

        self.assertEqual(defaults["course_name"], "")
        self.assertEqual(defaults["class_name"], "")
        self.assertEqual(defaults["term"], "")
        self.assertEqual(defaults["student_count"], "0")
        self.assertEqual(defaults["question_types"], [])
        self.assertEqual(defaults["knowledge_items"], [])
        self.assertEqual(defaults["target_items"], [])
        self.assertEqual(defaults["students"], [])


if __name__ == "__main__":
    unittest.main()
