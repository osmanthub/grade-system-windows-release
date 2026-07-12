from __future__ import annotations

import unittest

from student_import_plan import apply_student_import_plan, build_student_import_plan


class StudentImportPlanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.existing = [
            {
                "student_id": "2026001",
                "name": "旧姓名",
                "gender": "女",
                "usual": "90",
                "scores": ["4", "5", "6"],
            }
        ]
        self.questions = ["Q1", "Q2", "Q3"]

    def test_headered_three_columns_match_id_and_preserve_existing_scores(self) -> None:
        plan = build_student_import_plan(
            "学号\t姓名\t性别\n2026001\t张三\t男\n2026002\t李四\t女",
            self.existing,
            self.questions,
        )

        result = apply_student_import_plan(self.existing, plan, len(self.questions))

        self.assertEqual(plan["summary"], {"matched": 1, "new": 1, "skipped": 0})
        self.assertEqual(result[0]["name"], "张三")
        self.assertEqual(result[0]["gender"], "男")
        self.assertEqual(result[0]["usual"], "90")
        self.assertEqual(result[0]["scores"], ["4", "5", "6"])
        self.assertEqual(result[1]["student_id"], "2026002")

    def test_leading_index_column_is_not_treated_as_student_id(self) -> None:
        plan = build_student_import_plan("1\t2026001\t张三\t男", [], self.questions)

        self.assertEqual(plan["rows"][0]["student_id"], "2026001")
        self.assertEqual(plan["rows"][0]["name"], "张三")
        self.assertEqual(plan["rows"][0]["gender"], "男")

    def test_headered_complete_score_table_updates_only_listed_question_columns(self) -> None:
        plan = build_student_import_plan("学号\tQ2\n2026001\t9", self.existing, self.questions)

        result = apply_student_import_plan(self.existing, plan, len(self.questions))

        self.assertEqual(result[0]["scores"], ["4", "9", "6"])

    def test_ambiguous_headerless_input_requires_mapping(self) -> None:
        with self.assertRaisesRegex(ValueError, "列映射"):
            build_student_import_plan("张三\t男\t80", [], self.questions)

    def test_duplicate_student_ids_are_rejected_before_apply(self) -> None:
        with self.assertRaisesRegex(ValueError, "重复学号"):
            build_student_import_plan("学号\t姓名\nA01\t张三\nA01\t李四", [], self.questions)

    def test_rows_without_student_id_are_skipped_without_erasing_existing_data(self) -> None:
        plan = build_student_import_plan("学号\t姓名\n\t未知\n2026001\t张三", self.existing, self.questions)

        result = apply_student_import_plan(self.existing, plan, len(self.questions))

        self.assertEqual(plan["summary"], {"matched": 1, "new": 0, "skipped": 1})
        self.assertEqual(result, [{"student_id": "2026001", "name": "张三", "gender": "女", "usual": "90", "scores": ["4", "5", "6"]}])

    def test_new_students_fill_existing_blank_rows_before_appending(self) -> None:
        existing = self.existing + [
            {"student_id": "", "name": "", "gender": "", "usual": "", "scores": ["", "", ""]},
            {"student_id": "", "name": "", "gender": "", "usual": "", "scores": ["", "", ""]},
        ]
        plan = build_student_import_plan("学号\t姓名\t性别\n2026002\t李四\t女", existing, self.questions)

        result = apply_student_import_plan(existing, plan, len(self.questions))

        self.assertEqual(len(result), 3)
        self.assertEqual(result[1]["student_id"], "2026002")
        self.assertEqual(result[0]["scores"], ["4", "5", "6"])


if __name__ == "__main__":
    unittest.main()
