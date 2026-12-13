from __future__ import annotations

import json
import re
import sys
import traceback
import math
from pathlib import Path

from openpyxl import load_workbook
from enrollment_scope import enrollment

from workbook_layout import (
    FIRST_SCORE_DATA_ROW,
    SCORE_GENDER_COL,
    SCORE_NAME_COL,
    SCORE_STUDENT_ID_COL,
    SCORE_USUAL_COL,
    TYPE_TOTAL_START_COL,
    locate_question_score_columns,
)


TYPE_START_ROW = 12
MAX_TYPE_SCAN = 40
QUESTION_START_ROW = 4
SCORE_START_ROW = FIRST_SCORE_DATA_ROW


def clean(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str) and value.startswith("="):
        return ""
    return str(value).strip()


def number(value, default=0.0) -> float:
    if value in (None, ""):
        return default
    if isinstance(value, str) and value.startswith("="):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def compact_points(values: list[float]) -> str:
    if not values:
        return "0"
    if any(not math.isfinite(value) or value <= 0 for value in values):
        raise ValueError("导入的小题满分必须为大于零的有限数值")
    def display(value):
        return str(int(value)) if float(value).is_integer() else repr(float(value))
    if all(value == values[0] for value in values):
        return display(values[0])
    return ",".join(display(value) for value in values)


def parse_question_number(qid: str) -> int | None:
    match = re.search(r"(\d+)", qid or "")
    return int(match.group(1)) if match else None


def split_labels(value: str) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in re.split(r"[、,，;；\n]+", value) if item.strip()]


def join_range(qids: list[str]) -> str:
    numbers = sorted({parse_question_number(qid) for qid in qids if parse_question_number(qid) is not None})
    if not numbers:
        return ",".join(qids)
    ranges: list[str] = []
    start = prev = numbers[0]
    for number in numbers[1:]:
        if number == prev + 1:
            prev = number
            continue
        ranges.append(f"Q{start}" if start == prev else f"Q{start}-Q{prev}")
        start = prev = number
    ranges.append(f"Q{start}" if start == prev else f"Q{start}-Q{prev}")
    return ",".join(ranges)


def read_workbook(path: Path) -> dict:
    wb = load_workbook(path, data_only=False)
    from class_scope import MARKER, SHEET
    if SHEET in wb.sheetnames or any(ws.cell(1,1).value==MARKER for ws in wb.worksheets):
        wb.close()
        raise ValueError("这是多班合并统计工作簿，不能同步回单班。请逐班打开原始工作簿修改成绩。")
    values_wb = load_workbook(path, data_only=True, read_only=True)
    try:
        for sheet in ("参数设置", "题目设置", "成绩录入"):
            if sheet not in wb.sheetnames:
                raise ValueError(f"缺少工作表：{sheet}")

        settings = wb["参数设置"]
        settings_values = values_wb["参数设置"]
        question_ws = wb["题目设置"]
        question_values = values_wb["题目设置"]
        score_ws = wb["成绩录入"]
        score_values = values_wb["成绩录入"]

        type_rows: list[tuple[str, int, float]] = []
        for row in range(TYPE_START_ROW, TYPE_START_ROW + MAX_TYPE_SCAN):
            name = clean(settings_values.cell(row, 1).value) or clean(settings.cell(row, 1).value)
            count = int(number(settings_values.cell(row, 2).value, number(settings.cell(row, 2).value, 0)))
            score = number(settings_values.cell(row, 3).value, number(settings.cell(row, 3).value, 0))
            if name and count > 0:
                type_rows.append((name, count, score))

        questions: list[dict] = []
        q_number = 1
        for qtype_default, count, score_default in type_rows:
            for _ in range(count):
                row = QUESTION_START_ROW + q_number - 1
                qid = clean(question_values.cell(row, 1).value) or f"Q{q_number}"
                qtype = clean(question_values.cell(row, 2).value) or clean(question_ws.cell(row, 2).value) or qtype_default
                max_score = number(question_values.cell(row, 3).value, number(question_ws.cell(row, 3).value, score_default))
                questions.append(
                    {
                        "qid": qid,
                        "type": qtype,
                        "max_score": max_score,
                        "knowledge": clean(question_values.cell(row, 4).value) or clean(question_ws.cell(row, 4).value),
                        "target": clean(question_values.cell(row, 5).value) or clean(question_ws.cell(row, 5).value),
                    }
                )
                q_number += 1

        if not questions:
            for row in range(QUESTION_START_ROW, question_ws.max_row + 1):
                qid = clean(question_values.cell(row, 1).value) or clean(question_ws.cell(row, 1).value)
                qtype = clean(question_values.cell(row, 2).value) or clean(question_ws.cell(row, 2).value)
                max_score = number(question_values.cell(row, 3).value, number(question_ws.cell(row, 3).value, 0))
                if not qid or not qtype or max_score <= 0:
                    continue
                questions.append(
                    {
                        "qid": qid,
                        "type": qtype,
                        "max_score": max_score,
                        "knowledge": clean(question_values.cell(row, 4).value) or clean(question_ws.cell(row, 4).value),
                        "target": clean(question_values.cell(row, 5).value) or clean(question_ws.cell(row, 5).value),
                    }
                )
        for question in questions:
            qid = question["qid"]
            qtype = question["type"]
            max_score = question["max_score"]
            if not qid or not qtype or not math.isfinite(max_score) or max_score <= 0:
                raise ValueError("题目设置包含缺失的题号、题型或无效满分，请核对后重新导入")

        ordered_types = []
        for name in [row[0] for row in type_rows] + [question["type"] for question in questions]:
            if name and name not in ordered_types:
                ordered_types.append(name)

        question_types = []
        for type_name in ordered_types:
            scores = [question["max_score"] for question in questions if question["type"] == type_name]
            if scores:
                question_types.append({"name": type_name, "count": len(scores), "points": compact_points(scores)})

        def grouped_items(field: str) -> list[dict]:
            groups: dict[str, list[str]] = {}
            order: list[str] = []
            for question in questions:
                for label in split_labels(question[field]):
                    if label not in groups:
                        groups[label] = []
                        order.append(label)
                    groups[label].append(question["qid"])
            return [{"name": label, "question_ids": join_range(groups[label])} for label in order]

        question_columns = locate_question_score_columns(score_ws, len(questions), score_values)
        original_order_column=next((cell.column for cell in score_ws[4] if clean(cell.value)=="名单序号"),None)
        enrollment_column=next((cell.column for cell in score_ws[4] if clean(cell.value)=="修读性质"),None)
        students = []
        for row in range(SCORE_START_ROW, score_ws.max_row + 1):
            student_id = clean(score_values.cell(row, SCORE_STUDENT_ID_COL).value) or clean(score_ws.cell(row, SCORE_STUDENT_ID_COL).value)
            name = clean(score_values.cell(row, SCORE_NAME_COL).value) or clean(score_ws.cell(row, SCORE_NAME_COL).value)
            gender = clean(score_values.cell(row, SCORE_GENDER_COL).value) or clean(score_ws.cell(row, SCORE_GENDER_COL).value)
            usual = clean(score_values.cell(row, SCORE_USUAL_COL).value) or clean(score_ws.cell(row, SCORE_USUAL_COL).value)
            scores = [
                clean(score_values.cell(row, question_columns.column_for(idx)).value) or clean(score_ws.cell(row, question_columns.column_for(idx)).value)
                for idx, _ in enumerate(questions)
            ]
            if student_id or name or any(score for score in scores):
                students.append({"student_id": student_id, "name": name, "gender": gender, "usual": usual, "scores": scores})
                if original_order_column:students[-1]["_original_order"]=int(score_ws.cell(row,original_order_column).value or (row-SCORE_START_ROW+1))
                if enrollment_column:students[-1]["enrollment"]=enrollment(clean(score_values.cell(row,enrollment_column).value) or clean(score_ws.cell(row,enrollment_column).value))

        if '重修成绩（不计统计）' in wb.sheetnames:
            if any(s.get('enrollment')=='重修' for s in students):raise ValueError('请在 App 中调整修读性质，正常成绩表的统计范围不能直接改为重修。')
            retakes=wb['重修成绩（不计统计）']
            for row in retakes.iter_rows(min_row=3,values_only=True):
                if not (clean(row[1]) or clean(row[2])):
                    if any(clean(x) for x in row[3:5]+row[7:]):raise ValueError('重修工作表有无姓名或学号的成绩，请先核对。')
                    continue
                if enrollment(clean(row[5]))!='重修':raise ValueError('请在 App 中调整修读性质，重修工作表应保留重修标记。')
                students.append(dict(student_id=clean(row[1]),name=clean(row[2]),gender=clean(row[3]),usual=clean(row[4]),scores=[clean(x) for x in row[7:7+len(questions)]],enrollment='重修',_original_order=int(row[0] or len(students)+1)))
            students.sort(key=lambda s:s.get('_original_order',len(students)+1))
            seen=set()
            for student in students:
                sid=student['student_id']
                if sid and sid in seen:raise ValueError('正常与重修名单之间存在重复学号，请核对后同步。')
                if sid:seen.add(sid)
        for student in students:student.pop('_original_order',None)
        return {
            "ok": True,
            "course_name": clean(settings_values["B3"].value) or clean(settings["B3"].value),
            "class_name": clean(settings_values["B4"].value) or clean(settings["B4"].value),
            "term": "",
            "student_count": max(int(number(settings_values["B7"].value, number(settings["B7"].value, len(students)))), len(students), 1),
            "usual_weight": number(settings_values["B5"].value, number(settings["B5"].value, 0.3)),
            "final_weight": number(settings_values["B6"].value, number(settings["B6"].value, 0.7)),
            "question_types": question_types,
            "knowledge_points": grouped_items("knowledge"),
            "target_points": grouped_items("target"),
            "students": students,
        }
    finally:
        values_wb.close()
        wb.close()


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(json.dumps({"ok": False, "error": "缺少 Excel 工作簿路径"}, ensure_ascii=False))
        return 2
    try:
        result = read_workbook(Path(argv[1]))
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception:
        print(json.dumps({"ok": False, "error": traceback.format_exc()}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
