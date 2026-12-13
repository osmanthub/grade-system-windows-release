from __future__ import annotations

import json
import re
import sys
import traceback
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook
from enrollment_scope import workbook_enrollment, has_retakes, enrollment, select_students
from class_scope import prepare_config, is_merged, require_complete, add_class_sheet

from generate_course_attainment_report import build_report, compute_goal_results, read_workbook_data
from grade_workbook import (
    KnowledgePointConfig,
    build_questions,
    create_grade_workbook,
    parse_points_text,
)
from workbook_layout import (
    SCORE_GENDER_COL,
    SCORE_NAME_COL,
    SCORE_STUDENT_ID_COL,
    SCORE_USUAL_COL,
    locate_question_score_columns,
)


FIRST_DATA_ROW = 5


def safe_filename(text: str) -> str:
    cleaned = re.sub(r"[\\/:*?\"<>|]+", "_", text.strip())
    return cleaned or "未命名课程"


def course_folder_name(course_name: str, class_name: str, term: str) -> str:
    parts = [safe_filename(part) for part in (course_name, class_name, term) if str(part).strip()]
    return "_".join(parts) or "未命名课程"


def make_questions(question_types: list[dict]) -> list:
    type_counts: dict[str, int] = {}
    type_points: dict[str, list[float]] = {}
    for index, item in enumerate(question_types, 1):
        qtype = str(item.get("name", "")).strip()
        if not qtype:
            if not item.get("count") and not item.get("points"):
                continue
            raise ValueError(f"第 {index} 行题型名称为空，请填写或删除该行")
        if qtype in type_counts:
            raise ValueError(f"题型“{qtype}”重复，请合并到同一行或使用不同名称")
        raw_count = str(item.get("count") or "0").strip()
        if not re.fullmatch(r"\d+", raw_count):
            raise ValueError(f"题型“{qtype}”的题数应为非负整数")
        count = int(raw_count)
        points_text = str(item.get("points") or "")
        if count == 0:
            continue
        type_counts[qtype] = count
        try:
            type_points[qtype] = parse_points_text(points_text, count)
        except ValueError as error:
            raise ValueError(f"题型“{qtype}”的分值设置有误。{error}") from None
    questions = build_questions(type_counts, type_points)
    if not questions:
        raise ValueError("至少需要配置 1 道期末考试题")
    return questions


def question_number(token: str) -> int | None:
    cleaned = (
        token.strip()
        .upper()
        .replace("Q", "")
        .replace("第", "")
        .replace("题", "")
    )
    return int(cleaned) if cleaned.isdigit() else None


def expand_question_ids(raw_ids) -> list[str]:
    if isinstance(raw_ids, str):
        tokens = [part.strip().upper() for part in re.split(r"[、,，;；\s]+", raw_ids) if part.strip()]
    else:
        tokens = [str(part).strip().upper() for part in raw_ids if str(part).strip()]
    ids: list[str] = []
    for token in tokens:
        range_token = (
            token.replace("－", "-")
            .replace("—", "-")
            .replace("~", "-")
        )
        parts = [part for part in range_token.split("-") if part]
        if len(parts) == 2:
            start = question_number(parts[0])
            end = question_number(parts[1])
            if start is not None and end is not None and start <= end:
                ids.extend(f"Q{number}" for number in range(start, end + 1))
                continue
        number = question_number(token)
        if number is not None:
            ids.append(f"Q{number}")
        else:
            ids.append(token)
    return list(dict.fromkeys(ids))


def make_groups(items: list[dict], valid_qids: set[str], label: str) -> list[KnowledgePointConfig]:
    groups: list[KnowledgePointConfig] = []
    for index, item in enumerate(items, start=1):
        name = str(item.get("name", "")).strip()
        ids = expand_question_ids(item.get("question_ids", []))
        if not name and not ids:
            continue
        if not name:
            raise ValueError(f"{label}第 {index} 行名称为空")
        if not ids:
            raise ValueError(f"{label}第 {index} 行没有配置题号")
        unknown = [qid for qid in ids if qid not in valid_qids]
        if unknown:
            raise ValueError(f"{label}第 {index} 行包含不存在的题号：{', '.join(unknown)}")
        groups.append(KnowledgePointConfig(name=name, question_ids=tuple(ids)))
    return groups


def invert_groups(groups: list[KnowledgePointConfig]) -> dict[str, list[str]]:
    mapping: dict[str, list[str]] = {}
    for group in groups:
        for qid in group.question_ids:
            mapping.setdefault(qid, []).append(group.name)
    return mapping


def write_question_labels(path: Path, knowledge_points, target_points) -> None:
    wb = load_workbook(path)
    ws = wb["题目设置"]
    qid_to_knowledge = invert_groups(knowledge_points)
    qid_to_targets = invert_groups(target_points)
    for row in range(4, ws.max_row + 1):
        qid = f"Q{row - 3}"
        if qid in qid_to_knowledge:
            ws.cell(row, 4, "、".join(qid_to_knowledge[qid]))
        if qid in qid_to_targets:
            ws.cell(row, 5, "、".join(qid_to_targets[qid]))
    wb.save(path)


def to_float_or_none(value):
    if value is None or value == "":
        return None
    return float(value)


def write_student_scores(path: Path, students: list[dict], question_count: int) -> None:
    wb = load_workbook(path)
    ws = wb["成绩录入"]
    question_columns = locate_question_score_columns(ws, question_count)
    for offset, student in enumerate(students):
        row = FIRST_DATA_ROW + offset
        ws.cell(row, SCORE_STUDENT_ID_COL, str(student.get("student_id", "")).strip())
        ws.cell(row, SCORE_NAME_COL, str(student.get("name", "")).strip())
        ws.cell(row, SCORE_GENDER_COL, str(student.get("gender", "")).strip())
        usual = to_float_or_none(student.get("usual"))
        if usual is not None:
            ws.cell(row, SCORE_USUAL_COL, usual)
        scores = student.get("scores") or []
        for q_offset in range(question_count):
            value = scores[q_offset] if q_offset < len(scores) else None
            value = to_float_or_none(value)
            if value is not None:
                ws.cell(row, question_columns.column_for(q_offset), value)
    wb.save(path)


def run(config_path: Path) -> dict:
    config = prepare_config(json.loads(config_path.read_text(encoding="utf-8")))
    course_name = str(config.get("course_name") or "未命名课程").strip()
    class_name = str(config.get("class_name") or "未命名教学班").strip()
    term = str(config.get("term") or "").strip()
    display_class = f"{class_name}（{term}）" if term else class_name
    usual_weight = float(config.get("usual_weight", 0.3))
    final_weight = float(config.get("final_weight", 0.7))
    students = config.get("students") or []
    max_students = max(int(config.get("student_count") or len(students) or 1), len(students), 1)
    questions = make_questions(config.get("question_types") or [])
    if config.get("score_output_path"):
        require_complete(config, [q.max_score for q in questions])
    valid_qids = {question.qid for question in questions}
    items = config.get("knowledge_points") or []
    if config.get("report_output_path") or config.get("score_output_path"):
        if sum(int(t.get("count", 0)) for t in config["question_types"]) != len(questions):
            raise ValueError("请检查重复或未命名的题型。")
    if config.get("score_output_path"):
        import score_sheet
        return score_sheet.generate(config, questions)
    if config.get("report_output_path"):
        import course_report
        items = [k for k in items if str(k.get("name","")).strip() not in {"", "新知识点", "未设置", "待填写"}]
        knowledge = make_groups(items, valid_qids, "知识点")
        targets = make_groups(config.get("target_points") or [], valid_qids, "课程目标")
        return course_report.generate(config, questions, invert_groups(knowledge), targets)
    statistics_config=select_students(dict(config,enrollment_scope="regular"))
    if not statistics_config['students']:
        raise ValueError('没有正常修读学生，无法生成课程统计工作簿。可先保存全名单成绩单。')
    require_complete(statistics_config,[q.max_score for q in questions])
    if has_retakes(config):
        students=statistics_config['students']
        max_students=max(1,len(students))
    knowledge_points = make_groups(items, valid_qids, "知识点")
    target_points = make_groups(config.get("target_points") or [], valid_qids, "课程目标")

    output_root = Path(config.get("output_dir") or Path.home() / "Documents" / "学生课业成绩分析输出").expanduser()
    output_root.mkdir(parents=True, exist_ok=True)
    if config.get("course_dir"):
        course_dir = Path(config["course_dir"]).expanduser()
    else:
        course_dir = output_root / course_folder_name(course_name, class_name, term)
    course_dir.mkdir(parents=True, exist_ok=True)
    base_name = safe_filename(course_name)
    xlsx_path = course_dir / f"{base_name}_学生成绩统计分析.xlsx"
    docx_path = course_dir / f"{base_name}_课程目标达成度分析报告.docx"
    saved_config_path = course_dir / "课程配置.json"
    course_record_path = course_dir / "课程流程记录.json"

    created = create_grade_workbook(
        xlsx_path,
        course_name=course_name,
        class_name=display_class,
        usual_weight=usual_weight,
        final_weight=final_weight,
        max_students=max_students,
        questions=questions,
        knowledge_points=knowledge_points,
    )
    write_question_labels(created, knowledge_points, target_points)
    write_student_scores(created, students, len(questions))
    if is_merged(config) or has_retakes(config):
        wb=load_workbook(created)
        workbook_enrollment(wb,config)
        add_class_sheet(wb,statistics_config,[q.max_score for q in questions])
        wb.save(created)
        wb.close()

    data = read_workbook_data(created)
    results, course_attainment = compute_goal_results(data)
    if not config.get("skip_word_report"):
        if is_merged(config) or has_retakes(config) or config.get("enrollment_scope","all")!="all":
            import course_report
            word_config=dict(config,report_output_path=str(docx_path))
            course_report.generate(word_config,questions,invert_groups(knowledge_points),target_points)
        else:
            build_report(data, results, course_attainment, docx_path)
    word_result = "" if config.get("skip_word_report") else str(docx_path)
    valid_students = sum(1 for student in data["students"] if student["has_scores"])
    updated_at = datetime.now().isoformat(timespec="seconds")
    saved_config = dict(config)
    saved_config["output_dir"] = str(output_root)
    saved_config["course_dir"] = str(course_dir)
    saved_config["last_xlsx_path"] = str(created)
    saved_config["last_docx_path"] = word_result
    saved_config_path.write_text(json.dumps(saved_config, ensure_ascii=False, indent=2), encoding="utf-8")

    course_record = {
        "course_name": course_name,
        "class_name": class_name,
        "term": term,
        "course_dir": str(course_dir),
        "config_path": str(saved_config_path),
        "xlsx_path": str(created),
        "docx_path": word_result,
        "valid_students": valid_students,
        "question_count": len(questions),
        "goal_count": len(results),
        "course_attainment": course_attainment,
        "updated_at": updated_at,
    }
    if is_merged(config):
        course_record.update(class_scope="all",class_names=config["class_names"])
    course_record_path.write_text(json.dumps(course_record, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "ok": True,
        "xlsx_path": str(created),
        "docx_path": word_result,
        "course_dir": str(course_dir),
        "config_path": str(saved_config_path),
        "course_record_path": str(course_record_path),
        "valid_students": valid_students,
        "question_count": len(questions),
        "course_attainment": course_attainment,
        "goal_count": len(results),
    }


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(json.dumps({"ok": False, "error": "缺少配置文件路径"}, ensure_ascii=False))
        return 2
    try:
        result = run(Path(argv[1]))
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception:
        print(json.dumps({"ok": False, "error": traceback.format_exc()}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
