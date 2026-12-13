from __future__ import annotations

import csv
import io
import json
import re
import sys
import traceback
from copy import deepcopy
from typing import Any


HEADER_ALIASES = {
    "序号": "index",
    "编号": "index",
    "学号": "student_id",
    "studentid": "student_id",
    "id": "student_id",
    "姓名": "name",
    "学生姓名": "name",
    "name": "name",
    "性别": "gender",
    "gender": "gender",
    "平时分": "usual",
    "平时成绩": "usual",
    "过程性成绩": "usual",
    "usual": "usual",
    "修读性质": "enrollment",
    "修读类型": "enrollment",
    "是否重修": "enrollment",
    "enrollment": "enrollment",
}


def _clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


def normalize_enrollment(value: Any, default: str = "") -> str:
    """Normalize an optional enrollment label, leaving omitted updates empty."""
    import unicodedata
    raw=unicodedata.normalize("NFKC", _clean(value)).lower()
    if not raw:return default
    if raw in {"正常","正常修读","初修","首次修读","普通","否","0","false","no","n"}:
        return "正常"
    if raw in {"重修","是","1","true","yes","y"}:
        return "重修"
    raise ValueError(f"修读性质“{_clean(value)}”无法识别，请填写“正常”或“重修”。")


def _normalized_header(value: str) -> str:
    return _clean(value).lower().replace(" ", "").replace("　", "").replace("（", "(").replace("）", ")")


def _question_index(value: str, question_ids: list[str]) -> int | None:
    match = re.match(r"^q\s*(\d+)(?:\b|\D)", _normalized_header(value), flags=re.IGNORECASE)
    if not match:
        return None
    qid = f"Q{int(match.group(1))}"
    try:
        return question_ids.index(qid)
    except ValueError:
        return None


def parse_clipboard_table(text: str) -> list[list[str]]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if not normalized.strip():
        raise ValueError("剪贴板中没有可导入的学生信息。")
    delimiter = "\t" if "\t" in normalized else ","
    rows = [[_clean(value) for value in row] for row in csv.reader(io.StringIO(normalized), delimiter=delimiter)]
    rows = [row for row in rows if any(value for value in row)]
    if not rows:
        raise ValueError("剪贴板中没有可导入的学生信息。")
    return rows


def _header_mapping(row: list[str], question_ids: list[str]) -> dict[str, Any] | None:
    mapping: dict[str, Any] = {"questions": {}}
    recognized = 0
    for index, raw in enumerate(row):
        header = _normalized_header(raw)
        alias = HEADER_ALIASES.get(header)
        if alias:
            mapping[alias] = index
            recognized += 1
            continue
        question = _question_index(header, question_ids)
        if question is not None:
            mapping["questions"][question] = index
            recognized += 1
    return mapping if recognized >= 2 else None


def _looks_like_gender(value: str) -> bool:
    return _normalized_header(value) in {"男", "女", "m", "f", "male", "female"}


def _looks_like_index(value: str) -> bool:
    return bool(re.fullmatch(r"[1-9]\d{0,3}", _clean(value)))


def _headerless_mapping(row: list[str], question_ids: list[str], column_mapping: dict[str, int] | None) -> dict[str, Any]:
    if column_mapping:
        mapping = {"questions": {}}
        for key, index in column_mapping.items():
            if key.startswith("Q") and key[1:].isdigit():
                q_index = int(key[1:]) - 1
                if 0 <= q_index < len(question_ids):
                    mapping["questions"][q_index] = int(index)
            elif key in {"student_id", "name", "gender", "usual", "enrollment"}:
                mapping[key] = int(index)
        if "student_id" not in mapping:
            raise ValueError("无表头导入需要指定“学号”列映射。")
        return mapping

    offset = 1 if len(row) >= 4 and _looks_like_index(row[0]) and _looks_like_gender(row[3]) else 0
    if len(row) >= offset + 3 and _looks_like_gender(row[offset + 2]):
        return {"student_id": offset, "name": offset + 1, "gender": offset + 2, "questions": {}}
    raise ValueError("无法判断无表头数据的列映射。请使用带“学号、姓名、性别”表头的 Excel 内容。")


def _value_at(row: list[str], index: int | None) -> str:
    return _clean(row[index]) if index is not None and 0 <= index < len(row) else ""


def build_student_import_plan(
    text: str,
    existing_students: list[dict[str, Any]],
    question_ids: list[str],
    column_mapping: dict[str, int] | None = None,
) -> dict[str, Any]:
    table = parse_clipboard_table(text)
    mapping = _header_mapping(table[0], question_ids)
    data_rows = table[1:] if mapping else table
    if mapping is None:
        mapping = _headerless_mapping(table[0], question_ids, column_mapping)
    if "student_id" not in mapping:
        raise ValueError("导入内容缺少“学号”列。为保护已有成绩，系统不会按姓名猜测学生身份。")

    existing_ids = {_clean(student.get("student_id")) for student in existing_students if _clean(student.get("student_id"))}
    rows: list[dict[str, Any]] = []
    preview: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    summary = {"matched": 0, "new": 0, "skipped": 0}
    has_score_columns = bool(mapping["questions"])

    for source_row_number, values in enumerate(data_rows, start=2 if table is not data_rows else 1):
        student_id = _value_at(values, mapping.get("student_id"))
        if not student_id:
            summary["skipped"] += 1
            preview.append({"source_row": source_row_number, "status": "跳过", "reason": "学号为空"})
            continue
        if student_id in seen_ids:
            raise ValueError(f"导入内容中存在重复学号：{student_id}。为保护成绩，未执行导入。")
        seen_ids.add(student_id)
        scores: dict[int, str] = {q_index: _value_at(values, column) for q_index, column in mapping["questions"].items()}
        status = "匹配更新" if student_id in existing_ids else "新增"
        summary["matched" if student_id in existing_ids else "new"] += 1
        row = {
            "source_row": source_row_number,
            "student_id": student_id,
            "name": _value_at(values, mapping.get("name")),
            "gender": _value_at(values, mapping.get("gender")),
            "usual": _value_at(values, mapping.get("usual")),
            "enrollment": normalize_enrollment(_value_at(values, mapping.get("enrollment"))),
            "score_updates": scores,
            "has_score_columns": has_score_columns,
            "status": status,
        }
        rows.append(row)
        preview.append({"source_row": source_row_number, "status": status, "student_id": student_id, "name": row["name"], "gender": row["gender"], "enrollment": row["enrollment"]})

    if not rows:
        raise ValueError("没有可导入的有效学号。现有学生成绩保持不变。")
    return {"rows": rows, "preview": preview, "summary": summary, "has_header": table is not data_rows, "has_score_columns": has_score_columns}


def _normalized_student(student: dict[str, Any], question_count: int) -> dict[str, Any]:
    scores = [_clean(value) for value in list(student.get("scores") or [])]
    scores.extend([""] * max(0, question_count - len(scores)))
    result=deepcopy(student)
    result.update({
        "student_id": _clean(student.get("student_id")),
        "name": _clean(student.get("name")),
        "gender": _clean(student.get("gender")),
        "usual": _clean(student.get("usual")),
        "scores": scores,
        "enrollment": normalize_enrollment(student.get("enrollment"), default="正常"),
    })
    return result


def apply_student_import_plan(existing_students: list[dict[str, Any]], plan: dict[str, Any], question_count: int) -> list[dict[str, Any]]:
    result = [_normalized_student(student, question_count) for student in deepcopy(existing_students)]
    by_id = {student["student_id"]: student for student in result if student["student_id"]}
    blank_rows = [student for student in result
                  if not any(student[key] for key in ("student_id", "name", "gender", "usual"))
                  and not any(student["scores"]) and student["enrollment"] == "正常"]

    for update in plan["rows"]:
        student = by_id.get(update["student_id"])
        if student is None:
            if blank_rows:
                student = blank_rows.pop(0)
            else:
                student = _normalized_student({}, question_count)
                result.append(student)
        for field in ("student_id", "name", "gender", "usual", "enrollment"):
            value = _clean(update.get(field))
            if value:
                student[field] = value
        by_id[student["student_id"]] = student
        for question_index, value in update.get("score_updates", {}).items():
            if 0 <= int(question_index) < question_count and value != "":
                student["scores"][int(question_index)] = _clean(value)
    return result


def run_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if "class_rosters" in payload:
        from class_scope import plan_combined_import
        return {"ok": True, **plan_combined_import(payload.get("text") or "", payload["class_rosters"], payload.get("question_ids") or [])}
    existing_students = payload.get("existing_students") or []
    question_ids = payload.get("question_ids") or []
    plan = build_student_import_plan(payload.get("text") or "", existing_students, question_ids, payload.get("column_mapping"))
    plan["students"] = apply_student_import_plan(existing_students, plan, len(question_ids))
    return {"ok": True, **plan}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(json.dumps({"ok": False, "error": "用法：student_import_plan.py <导入配置.json>"}, ensure_ascii=False))
        return 2
    try:
        payload = json.loads(open(argv[1], encoding="utf-8").read())
        print(json.dumps(run_payload(payload), ensure_ascii=False))
        return 0
    except Exception:
        print(json.dumps({"ok": False, "error": traceback.format_exc()}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
