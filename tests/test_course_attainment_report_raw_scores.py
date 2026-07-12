from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from docx import Document

from backend_generate import run as run_backend_generation


class CourseAttainmentRawScoresTests(unittest.TestCase):
    def test_raw_score_appendix_keeps_summary_scores_with_each_question_group(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = {
                "course_name": "原始成绩附表测试",
                "class_name": "测试班",
                "term": "2026春",
                "student_count": 1,
                "usual_weight": 0.3,
                "final_weight": 0.7,
                "output_dir": str(root),
                "question_types": [{"name": "选择题", "count": 16, "points": "2"}],
                "knowledge_points": [{"name": "知识点", "question_ids": "Q1-Q16"}],
                "target_points": [{"name": "课程目标1", "question_ids": "Q1-Q16"}],
                "students": [
                    {
                        "student_id": "T001",
                        "name": "测试学生",
                        "gender": "女",
                        "usual": "90",
                        "scores": [str(index) for index in range(1, 17)],
                    }
                ],
            }
            config_path = root / "config.json"
            config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

            result = run_backend_generation(config_path)
            document = Document(result["docx_path"])
            question_tables = [
                table
                for table in document.tables
                if any(cell.text.strip().startswith("Q") for cell in table.rows[0].cells)
            ]
            headers = [cell.text.strip() for table in document.tables for cell in table.rows[0].cells]
            values = [cell.text.strip() for table in document.tables for row in table.rows[1:] for cell in row.cells]

            self.assertEqual(1, len(question_tables))
            table = question_tables[0]
            table_headers = [cell.text.strip() for cell in table.rows[0].cells]
            self.assertIn("平时成绩", table_headers)
            self.assertIn("期末成绩", table_headers)
            self.assertIn("总评成绩", table_headers)
            self.assertIn("Q16", table_headers)
            self.assertEqual(2, len(table.rows))
            header_runs = [
                run
                for cell in table.rows[0].cells
                for run in cell.paragraphs[0].runs
                if run.text
            ]
            self.assertTrue(all(run.font.size.pt <= 6.5 for run in header_runs))
            self.assertIn("Q1", headers)
            self.assertIn("Q16", headers)
            self.assertIn("16", values)
            self.assertTrue(all(section.page_width > section.page_height for section in document.sections[1:]))


if __name__ == "__main__":
    unittest.main()
