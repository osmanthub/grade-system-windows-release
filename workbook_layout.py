from __future__ import annotations

import re
from dataclasses import dataclass


SCORE_HEADER_ROW = 4
FIRST_SCORE_DATA_ROW = 5
SCORE_INDEX_COL = 1
SCORE_STUDENT_ID_COL = 2
SCORE_NAME_COL = 3
SCORE_GENDER_COL = 4
SCORE_USUAL_COL = 5
SCORE_FINAL_COL = 6
SCORE_TOTAL_COL = 7
TYPE_TOTAL_START_COL = 8
TYPE_START_ROW = 12
MAX_TYPE_SCAN = 80


@dataclass(frozen=True)
class QuestionColumnMap:
    columns_by_index: dict[int, int]

    def column_for(self, question_index: int) -> int:
        return self.columns_by_index[question_index]


def clean_cell_text(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def formula_or_text_question_index(value) -> int | None:
    """Return zero-based question index from a score-table header formula or text."""
    text = clean_cell_text(value)
    if not text:
        return None

    formula_match = re.search(r"题目设置'!\$?A\$?(\d+)", text)
    if formula_match:
        row_number = int(formula_match.group(1))
        question_index = row_number - 4
        return question_index if question_index >= 0 else None

    qid_match = re.match(r"^\s*Q\s*(\d+)\b", text, flags=re.IGNORECASE)
    if qid_match:
        question_index = int(qid_match.group(1)) - 1
        return question_index if question_index >= 0 else None

    return None


def locate_question_score_columns(score_ws, question_count: int, value_ws=None) -> QuestionColumnMap:
    """
    Locate score-entry columns by question identity, not by a fixed column number.

    Generated workbooks often store row-4 question headers as formulas, while
    workbooks saved by Excel may expose cached text like "Q1\\n选择题\\n满分2".
    This function accepts either representation and refuses ambiguous layouts.
    """
    if question_count <= 0:
        return QuestionColumnMap({})

    max_column = score_ws.max_column
    if value_ws is not None:
        max_column = max(max_column, value_ws.max_column)

    columns: dict[int, int] = {}
    duplicates: dict[int, list[int]] = {}
    for col in range(1, max_column + 1):
        candidates = []
        if value_ws is not None:
            candidates.append(value_ws.cell(SCORE_HEADER_ROW, col).value)
        candidates.append(score_ws.cell(SCORE_HEADER_ROW, col).value)
        question_index = next((idx for idx in (formula_or_text_question_index(value) for value in candidates) if idx is not None), None)
        if question_index is None or question_index >= question_count:
            continue
        if question_index in columns:
            duplicates.setdefault(question_index, [columns[question_index]]).append(col)
        else:
            columns[question_index] = col

    if duplicates:
        details = "; ".join(f"Q{idx + 1}: 列 {cols}" for idx, cols in sorted(duplicates.items()))
        raise ValueError(f"成绩录入表中存在重复题号列，已停止同步以保护成绩数据：{details}")

    missing = [f"Q{idx + 1}" for idx in range(question_count) if idx not in columns]
    if missing:
        preview = ", ".join(missing[:12])
        suffix = "..." if len(missing) > 12 else ""
        raise ValueError(f"成绩录入表中缺少题目得分列，已停止同步以保护成绩数据：{preview}{suffix}")

    return QuestionColumnMap(columns)
