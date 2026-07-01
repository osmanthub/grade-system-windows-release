from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

from backend_generate import run as run_backend_generation
from backend_import_workbook import read_workbook
from generate_course_attainment_report import compute_goal_results, read_workbook_data


def _numeric_list(values: list[str]) -> list[float]:
    return [float(value) for value in values]


class ExcelSyncSafetyTests(unittest.TestCase):
    def test_extended_type_columns_roundtrip_without_reordering_question_scores(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            config = {
                "course_name": "同步安全测试",
                "class_name": "测试班",
                "term": "2025-2026-2",
                "student_count": 2,
                "usual_weight": 0.3,
                "final_weight": 0.7,
                "output_dir": str(temp_dir),
                "question_types": [
                    {"name": f"题型{i}", "count": 1, "points": str(i)}
                    for i in range(1, 13)
                ],
                "knowledge_points": [
                    {"name": "知识点A", "question_ids": "Q1-Q6"},
                    {"name": "知识点B", "question_ids": "Q7-Q12"},
                ],
                "target_points": [
                    {"name": "课程目标1", "question_ids": "Q1-Q4"},
                    {"name": "课程目标2", "question_ids": "Q5-Q12"},
                ],
                "students": [
                    {
                        "student_id": "2026001",
                        "name": "张三",
                        "gender": "男",
                        "usual": "88",
                        "scores": [str(i) for i in range(1, 13)],
                    },
                    {
                        "student_id": "2026002",
                        "name": "李四",
                        "gender": "女",
                        "usual": "92",
                        "scores": [str(i / 2) for i in range(1, 13)],
                    },
                ],
            }
            config_path = temp_dir / "config.json"
            config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

            result = run_backend_generation(config_path)
            workbook_path = Path(result["xlsx_path"])

            imported = read_workbook(workbook_path)
            self.assertEqual([item["name"] for item in imported["question_types"]], [f"题型{i}" for i in range(1, 13)])
            self.assertEqual(imported["students"][0]["student_id"], "2026001")
            self.assertEqual(imported["students"][0]["name"], "张三")
            self.assertEqual(_numeric_list(imported["students"][0]["scores"]), [float(i) for i in range(1, 13)])
            self.assertEqual(_numeric_list(imported["students"][1]["scores"]), [i / 2 for i in range(1, 13)])

            report_data = read_workbook_data(workbook_path)
            self.assertEqual(report_data["students"][0]["id"], "2026001")
            self.assertEqual(report_data["students"][0]["name"], "张三")
            self.assertEqual(report_data["students"][0]["scores"], [float(i) for i in range(1, 13)])
            goals, course_attainment = compute_goal_results(report_data)
            self.assertEqual([goal.name for goal in goals], ["课程目标1", "课程目标2"])
            self.assertIsNotNone(course_attainment)

    def test_external_excel_edit_is_read_by_question_identity_not_fixed_column(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            temp_dir = Path(temp)
            config = {
                "course_name": "外部编辑测试",
                "class_name": "测试班",
                "student_count": 1,
                "usual_weight": 0.4,
                "final_weight": 0.6,
                "output_dir": str(temp_dir),
                "question_types": [
                    {"name": f"题型{i}", "count": 1, "points": "10"}
                    for i in range(1, 12)
                ],
                "knowledge_points": [{"name": "知识点", "question_ids": "Q1-Q11"}],
                "target_points": [{"name": "课程目标", "question_ids": "Q1-Q11"}],
                "students": [
                    {
                        "student_id": "2026999",
                        "name": "王五",
                        "gender": "男",
                        "usual": "80",
                        "scores": ["1"] * 11,
                    }
                ],
            }
            config_path = temp_dir / "config.json"
            config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
            result = run_backend_generation(config_path)
            workbook_path = Path(result["xlsx_path"])

            workbook = load_workbook(workbook_path)
            score_sheet = workbook["成绩录入"]
            q_columns = {}
            for col in range(1, score_sheet.max_column + 1):
                header = str(score_sheet.cell(4, col).value or "")
                if "'题目设置'!A14" in header or "'题目设置'!$A$14" in header:
                    q_columns["Q11"] = col
            self.assertIn("Q11", q_columns, "测试工作簿应能在成绩录入标题中定位 Q11")
            score_sheet.cell(5, q_columns["Q11"], 9)
            workbook.save(workbook_path)
            workbook.close()

            imported = read_workbook(workbook_path)
            self.assertEqual(imported["students"][0]["student_id"], "2026999")
            self.assertEqual(float(imported["students"][0]["scores"][10]), 9.0)
            self.assertEqual([float(value) for value in imported["students"][0]["scores"][:10]], [1.0] * 10)

    def test_scores_export_to_selected_output_dir_and_sync_back(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            output_dir = Path(temp) / "指定输出文件夹"
            config = {
                "course_name": "指定输出测试",
                "class_name": "几何1班",
                "term": "2026春",
                "student_count": 2,
                "usual_weight": 0.3,
                "final_weight": 0.7,
                "output_dir": str(output_dir),
                "question_types": [
                    {"name": "选择题", "count": 2, "points": "5"},
                    {"name": "证明题", "count": 1, "points": "10"},
                ],
                "knowledge_points": [{"name": "知识点A", "question_ids": "Q1-Q3"}],
                "target_points": [{"name": "课程目标1", "question_ids": "Q1-Q3"}],
                "students": [
                    {"student_id": "A001", "name": "甲", "gender": "女", "usual": "91", "scores": ["5", "4", "8"]},
                    {"student_id": "A002", "name": "乙", "gender": "男", "usual": "85", "scores": ["4", "5", "7"]},
                ],
            }
            config_path = Path(temp) / "config.json"
            config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

            result = run_backend_generation(config_path)
            workbook_path = Path(result["xlsx_path"])

            self.assertTrue(workbook_path.exists())
            self.assertEqual(workbook_path.parent.parent, output_dir)
            self.assertTrue(Path(result["config_path"]).exists())

            imported = read_workbook(workbook_path)
            self.assertEqual(imported["course_name"], "指定输出测试")
            self.assertEqual(imported["students"][0]["student_id"], "A001")
            self.assertEqual(imported["students"][1]["name"], "乙")
            self.assertEqual(_numeric_list(imported["students"][0]["scores"]), [5.0, 4.0, 8.0])
            self.assertEqual(_numeric_list(imported["students"][1]["scores"]), [4.0, 5.0, 7.0])


if __name__ == "__main__":
    unittest.main()
