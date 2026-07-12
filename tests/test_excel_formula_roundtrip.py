from __future__ import annotations

import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import load_workbook

from backend_import_workbook import read_workbook
from grade_workbook import QuestionConfig, create_grade_workbook


SOFFICE = Path("/Users/osmant/.cache/codex-runtimes/codex-primary-runtime/dependencies/bin/override/soffice")


def make_workbook(directory: Path) -> Path:
    path = directory / "roundtrip.xlsx"
    questions = [
        QuestionConfig(qid="Q1", question_type="选择题", max_score=10),
        QuestionConfig(qid="Q2", question_type="计算题", max_score=10),
    ]
    create_grade_workbook(
        path,
        course_name="Excel 往返测试",
        class_name="测试班",
        usual_weight=0.3,
        final_weight=0.7,
        max_students=1,
        questions=questions,
        knowledge_points=[],
    )
    return path


class ExcelFormulaRoundTripTests(unittest.TestCase):
    def test_generated_workbook_contains_calculable_score_formulas(self) -> None:
        with TemporaryDirectory(dir="output/verification") as temp:
            path = make_workbook(Path(temp))
            workbook = load_workbook(path)
            scores = workbook["成绩录入"]
            scores["B5"] = "A001"
            scores["C5"] = "张三"
            scores["E5"] = 80
            scores.cell(5, 18, 8)
            scores.cell(5, 19, 9)
            workbook.save(path)
            workbook.close()

            formulas = load_workbook(path, data_only=False)["成绩录入"]
            self.assertTrue(str(formulas["F5"].value).startswith('=IF(COUNTA(B5:C5)=0,"",SUM('))
            self.assertTrue(str(formulas["G5"].value).startswith('=IF(COUNTA(B5:C5)=0,"",ROUND('))
            self.assertTrue(str(formulas["H5"].value).startswith("=IFERROR(IF(OR(COUNTA(B5:C5)=0,"))

            recalculated_dir = Path(temp) / "recalculated"
            recalculated_dir.mkdir()
            completed = subprocess.run(
                [str(SOFFICE), "--headless", "--convert-to", "xlsx", "--outdir", str(recalculated_dir), str(path)],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertIn(completed.returncode, (0, 1), completed.stderr)
            recalculated = recalculated_dir / path.name
            self.assertTrue(recalculated.exists(), completed.stdout + completed.stderr)
            values = load_workbook(recalculated, data_only=True)["成绩录入"]
            self.assertEqual(values["F5"].value, 17)
            self.assertEqual(values["G5"].value, 35.9)
            self.assertEqual(values["H5"].value, 8)

    def test_external_raw_edits_sync_by_question_identity(self) -> None:
        with TemporaryDirectory(dir="output/verification") as temp:
            path = make_workbook(Path(temp))
            workbook = load_workbook(path)
            scores = workbook["成绩录入"]
            scores["B5"] = "A-002"
            scores["C5"] = "王五"
            scores["D5"] = "男"
            scores["E5"] = 86
            q2_column = next(column for column in range(1, scores.max_column + 1) if "'题目设置'!A5" in str(scores.cell(4, column).value or ""))
            scores.cell(5, q2_column, 9)
            workbook.save(path)
            workbook.close()

            imported = read_workbook(path)
            self.assertEqual(imported["students"][0]["student_id"], "A-002")
            self.assertEqual(imported["students"][0]["name"], "王五")
            self.assertEqual(imported["students"][0]["gender"], "男")
            self.assertEqual(imported["students"][0]["usual"], "86")
            self.assertEqual(imported["students"][0]["scores"], ["", "9"])


if __name__ == "__main__":
    unittest.main()
