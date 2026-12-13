from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import re
import sys

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt
from openpyxl import load_workbook

from workbook_layout import (
    MAX_TYPE_SCAN,
    SCORE_NAME_COL,
    SCORE_GENDER_COL,
    SCORE_STUDENT_ID_COL,
    SCORE_USUAL_COL,
    TYPE_START_ROW,
    locate_question_score_columns,
)


DEFAULT_XLSX = Path("examples") / "学生课业成绩分析模板_示例.xlsx"
DEFAULT_OUTPUT = Path("output") / "课程目标达成度分析报告_自动生成.docx"
PASS_THRESHOLD = 0.65


@dataclass
class Question:
    qid: str
    qtype: str
    max_score: float
    knowledge: str
    target: str


@dataclass
class GoalResult:
    name: str
    question_ids: list[str]
    full_score: float
    avg_score: float | None
    exam_rate: float | None
    weight: float
    usual_full: float
    usual_avg: float | None
    attainment: float | None
    weight_source: str


def clean_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str) and value.startswith("="):
        return ""
    return str(value).strip()


def to_float(value, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    if isinstance(value, str) and value.startswith("="):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def split_labels(text: str) -> list[str]:
    if not text:
        return []
    parts = re.split(r"[、,，;/；\n]+", text)
    return [part.strip() for part in parts if part.strip()]


def normalize_label(text: str) -> str:
    return re.sub(r"\s+", "", text).strip()


def fmt_num(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "待计算"
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.{digits}f}"


def fmt_rate(value: float | None, digits: int = 3) -> str:
    if value is None:
        return "待计算"
    return f"{value:.{digits}f}"


def objective_text(name: str) -> str:
    cleaned = re.sub(r"^课程目标\s*\d+\s*[-:：、.]?\s*", "", name).strip()
    return cleaned or name


def read_workbook_data(path: Path) -> dict:
    wb = load_workbook(path, data_only=False)
    settings = wb["参数设置"]
    questions_ws = wb["题目设置"]
    score_ws = wb["成绩录入"]

    course_name = clean_text(settings["B3"].value) or "未命名课程"
    class_name = clean_text(settings["B4"].value) or "未命名班级"
    usual_weight = to_float(settings["B5"].value, 0.3)
    final_weight = to_float(settings["B6"].value, 0.7)

    type_rows = []
    question_sequence: list[tuple[str, float]] = []
    for row in range(TYPE_START_ROW, TYPE_START_ROW + MAX_TYPE_SCAN):
        qtype = clean_text(settings.cell(row, 1).value)
        count = int(to_float(settings.cell(row, 2).value, 0))
        score = to_float(settings.cell(row, 3).value, 0)
        if qtype and count > 0:
            type_rows.append((qtype, count, score, count * score))
            question_sequence.extend((qtype, score) for _ in range(count))

    questions: list[Question] = []
    for idx, (qtype_default, score_default) in enumerate(question_sequence, start=1):
        row = 3 + idx
        qid = f"Q{idx}"
        qtype = clean_text(questions_ws.cell(row, 2).value) or qtype_default
        max_score = to_float(questions_ws.cell(row, 3).value, score_default)
        if max_score <= 0:
            max_score = score_default
        knowledge = clean_text(questions_ws.cell(row, 4).value)
        target = clean_text(questions_ws.cell(row, 5).value)
        questions.append(Question(qid, qtype, max_score, knowledge, target))

    # Question-level overrides are the source of truth for variable-point types.
    type_rows = [
        (qtype, sum(q.qtype == qtype for q in questions), score,
         sum(q.max_score for q in questions if q.qtype == qtype))
        for qtype, _count, score, _total in type_rows
    ]

    question_columns = locate_question_score_columns(score_ws, len(questions))
    students = []
    for row in range(5, score_ws.max_row + 1):
        student_id = clean_text(score_ws.cell(row, SCORE_STUDENT_ID_COL).value)
        name = clean_text(score_ws.cell(row, SCORE_NAME_COL).value)
        if not student_id and not name:
            continue
        usual = to_float(score_ws.cell(row, SCORE_USUAL_COL).value, 0)
        scores = []
        has_question_score = False
        for offset, _question in enumerate(questions):
            raw = score_ws.cell(row, question_columns.column_for(offset)).value
            if raw not in (None, "") and not (isinstance(raw, str) and raw.startswith("=")):
                has_question_score = True
            scores.append(to_float(raw, 0))
        gender = clean_text(score_ws.cell(row, SCORE_GENDER_COL).value)
        students.append({"row": row, "id": student_id, "name": name, "gender": gender, "usual": usual, "scores": scores, "has_scores": has_question_score})

    return {
        "path": path,
        "course_name": course_name,
        "class_name": class_name,
        "usual_weight": usual_weight,
        "final_weight": final_weight,
        "type_rows": type_rows,
        "questions": questions,
        "students": students,
        "goal_weights": read_goal_weights(wb),
    }


def read_goal_weights(wb) -> dict[str, float]:
    weight_sheet = None
    for sheet_name in ("课程目标权重", "目标权重", "课程分目标权重"):
        if sheet_name in wb.sheetnames:
            weight_sheet = wb[sheet_name]
            break
    if weight_sheet is None:
        return {}

    weights: dict[str, float] = {}
    for row in range(1, weight_sheet.max_row + 1):
        goal = clean_text(weight_sheet.cell(row, 1).value)
        weight = to_float(weight_sheet.cell(row, 2).value, 0)
        if goal and weight > 0 and "目标" not in goal + clean_text(weight_sheet.cell(row, 2).value):
            weights[normalize_label(goal)] = weight

    total = sum(weights.values())
    if total > 1.000001:
        weights = {goal: weight / total for goal, weight in weights.items()}
    return weights


def compute_goal_results(data: dict) -> tuple[list[GoalResult], float | None]:
    questions: list[Question] = data["questions"]
    students = [student for student in data["students"] if student["has_scores"]]
    avg_usual = None
    if students:
        avg_usual = sum(student["usual"] for student in students) / len(students)

    target_labels = [label for question in questions for label in split_labels(question.target)]
    use_target = bool(target_labels)
    goal_map: OrderedDict[str, list[int]] = OrderedDict()
    for idx, question in enumerate(questions):
        labels = split_labels(question.target if use_target else question.knowledge)
        for label in labels:
            goal_map.setdefault(label, []).append(idx)

    # If no labels were configured, use question types so the report still exposes the exam structure.
    if not goal_map:
        for idx, question in enumerate(questions):
            goal_map.setdefault(question.qtype, []).append(idx)

    exam_total = sum(question.max_score for question in questions)
    configured_weights: dict[str, float] = data.get("goal_weights", {})
    fallback_weights: dict[str, float] = {}
    for goal, indices in goal_map.items():
        full_score = sum(questions[idx].max_score for idx in indices)
        fallback_weights[goal] = full_score / exam_total if exam_total else 0

    matched_configured_weights = {
        goal: configured_weights[normalize_label(goal)]
        for goal in goal_map
        if normalize_label(goal) in configured_weights
    }
    configured_total = sum(matched_configured_weights.values())

    results: list[GoalResult] = []
    for goal, indices in goal_map.items():
        full_score = sum(questions[idx].max_score for idx in indices)
        if configured_total > 0 and goal in matched_configured_weights:
            weight = matched_configured_weights[goal] / configured_total
            weight_source = "课程目标权重表"
        else:
            weight = fallback_weights[goal]
            weight_source = "题组分值占比"
        avg_score = None
        exam_rate = None
        attainment = None
        usual_full = 100 * weight
        usual_avg = avg_usual * weight if avg_usual is not None else None
        if students and full_score > 0:
            per_student_goal_scores = [sum(student["scores"][idx] for idx in indices) for student in students]
            avg_score = sum(per_student_goal_scores) / len(per_student_goal_scores)
            exam_rate = avg_score / full_score
            usual_rate = avg_usual / 100 if avg_usual is not None else 0
            attainment = data["usual_weight"] * usual_rate + data["final_weight"] * exam_rate
        results.append(
            GoalResult(
                name=goal,
                question_ids=[questions[idx].qid for idx in indices],
                full_score=full_score,
                avg_score=avg_score,
                exam_rate=exam_rate,
                weight=weight,
                usual_full=usual_full,
                usual_avg=usual_avg,
                attainment=attainment,
                weight_source=weight_source,
            )
        )

    valid = [result for result in results if result.attainment is not None]
    course_attainment = None
    if valid:
        course_attainment = sum(result.weight * result.attainment for result in valid) / sum(result.weight for result in valid)
    return results, course_attainment


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def set_cell_text(cell, text: str, bold: bool = False, font_size: float = 10.5) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    run = paragraph.add_run(text)
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(font_size)
    run.bold = bold
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def set_cell_width(cell, width_inches: float) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_width = tc_pr.find(qn("w:tcW"))
    if tc_width is None:
        tc_width = OxmlElement("w:tcW")
        tc_pr.append(tc_width)
    tc_width.set(qn("w:type"), "dxa")
    tc_width.set(qn("w:w"), str(round(width_inches * 1440)))


def prevent_row_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)


def add_table(
    doc: Document,
    headers: list[str],
    rows: list[list[str]],
    font_size: float = 10.5,
    column_widths: list[float] | None = None,
) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    if column_widths:
        table.autofit = False
    for idx, header in enumerate(headers):
        set_cell_text(table.rows[0].cells[idx], header, bold=True, font_size=font_size)
        set_cell_shading(table.rows[0].cells[idx], "D9EAF7")
    prevent_row_split(table.rows[0])
    for row_data in rows:
        cells = table.add_row().cells
        for idx, value in enumerate(row_data):
            set_cell_text(cells[idx], value, font_size=font_size)
        prevent_row_split(table.rows[-1])
    if column_widths:
        for idx, width in enumerate(column_widths):
            table.columns[idx].width = Inches(width)
            for cell in table.columns[idx].cells:
                set_cell_width(cell, width)
    doc.add_paragraph()


def add_raw_score_appendix(doc: Document, data: dict, students: list[dict]) -> None:
    questions: list[Question] = data["questions"]
    fixed_widths = [0.34, 0.90, 0.78, 0.34, 0.50, 0.50, 0.50]
    fixed_width = sum(fixed_widths)
    margin_width = 0.70
    desired_question_width = 0.52
    page_width = min(22.0, max(11.69, fixed_width + margin_width + len(questions) * desired_question_width))
    available_question_width = (page_width - margin_width - fixed_width) / max(1, len(questions))
    font_size = max(4.5, min(6.5, 8.5 - len(questions) * 0.125))

    section = doc.add_section(WD_SECTION.NEW_PAGE)
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width = Inches(page_width)
    section.page_height = Inches(8.27)
    section.top_margin = Inches(0.35)
    section.bottom_margin = Inches(0.35)
    section.left_margin = Inches(0.35)
    section.right_margin = Inches(0.35)

    add_caption(doc, f"附表1 学生原始成绩明细（Q1-Q{len(questions)}）")
    headers = ["序号", "学号", "姓名", "性别", "平时成绩", "期末成绩", "总评成绩"] + [question.qid for question in questions]
    question_rows = []
    for student_index, student in enumerate(students, start=1):
        exam_score = sum(student["scores"])
        total_score = data["usual_weight"] * student["usual"] + data["final_weight"] * exam_score
        question_rows.append([
            str(student_index),
            student["id"],
            student["name"],
            student.get("gender", ""),
            fmt_num(student["usual"]),
            fmt_num(exam_score),
            fmt_num(total_score),
            *[fmt_num(score) for score in student["scores"]],
        ])
    add_table(
        doc,
        headers,
        question_rows,
        font_size=font_size,
        column_widths=fixed_widths + [available_question_width] * len(questions),
    )


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    para = doc.add_heading(text, level=level)
    for run in para.runs:
        run.font.name = "Microsoft YaHei"
        run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")


def add_paragraph(doc: Document, text: str, bold_prefix: str | None = None) -> None:
    para = doc.add_paragraph()
    para.paragraph_format.first_line_indent = Inches(0.28)
    para.paragraph_format.line_spacing = 1.25
    if bold_prefix and text.startswith(bold_prefix):
        run = para.add_run(bold_prefix)
        run.bold = True
        rest = text[len(bold_prefix):]
        if rest:
            para.add_run(rest)
    else:
        para.add_run(text)
    for run in para.runs:
        run.font.name = "Microsoft YaHei"
        run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        run.font.size = Pt(11)


def add_caption(doc: Document, text: str) -> None:
    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    para.paragraph_format.space_before = Pt(2)
    para.paragraph_format.space_after = Pt(4)
    run = para.add_run(text)
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(10.5)
    run.bold = True


def m_el(tag: str):
    return OxmlElement(f"m:{tag}")


def m_text(text: str):
    run = m_el("r")
    text_el = m_el("t")
    text_el.text = text
    run.append(text_el)
    return run


def m_container(tag: str, children: list) -> object:
    element = m_el(tag)
    for child in children:
        element.append(child)
    return element


def m_sub(base: list, subscript: list):
    element = m_el("sSub")
    element.append(m_container("e", base))
    element.append(m_container("sub", subscript))
    return element


def m_sup(base: list, superscript: list):
    element = m_el("sSup")
    element.append(m_container("e", base))
    element.append(m_container("sup", superscript))
    return element


def m_subsup(base: list, subscript: list, superscript: list):
    element = m_el("sSubSup")
    element.append(m_container("e", base))
    element.append(m_container("sub", subscript))
    element.append(m_container("sup", superscript))
    return element


def m_frac(numerator: list, denominator: list):
    element = m_el("f")
    element.append(m_container("num", numerator))
    element.append(m_container("den", denominator))
    return element


def m_sum(lower: list, body: list, upper: list | None = None):
    element = m_el("nary")
    props = m_el("naryPr")
    chr_el = m_el("chr")
    chr_el.set(qn("m:val"), "∑")
    lim_loc = m_el("limLoc")
    lim_loc.set(qn("m:val"), "undOvr")
    props.append(chr_el)
    props.append(lim_loc)
    element.append(props)
    element.append(m_container("sub", lower))
    if upper is not None:
        element.append(m_container("sup", upper))
    element.append(m_container("e", body))
    return element


def m_math(children: list):
    math = m_el("oMath")
    for child in children:
        math.append(child)
    return math


def add_equation(doc: Document, children: list) -> None:
    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    para.paragraph_format.space_before = Pt(3)
    para.paragraph_format.space_after = Pt(3)
    math_para = m_el("oMathPara")
    math = m_el("oMath")
    for child in children:
        math.append(child)
    math_para.append(math)
    para._p.append(math_para)


def add_mixed_math_paragraph(doc: Document, parts: list[str | list]) -> None:
    para = doc.add_paragraph()
    para.paragraph_format.first_line_indent = Inches(0.28)
    para.paragraph_format.line_spacing = 1.25
    for part in parts:
        if isinstance(part, str):
            run = para.add_run(part)
            run.font.name = "Microsoft YaHei"
            run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
            run.font.size = Pt(11)
        else:
            para._p.append(m_math(part))


def eq_goal_full_score() -> list:
    return [
        m_sub([m_text("M")], [m_text("g")]),
        m_text("="),
        m_sum([m_text("j∈"), m_sub([m_text("J")], [m_text("g")])], [m_sub([m_text("M")], [m_text("j")])]),
    ]


def eq_goal_average_score() -> list:
    return [
        m_sub([m_text("X\u0305")], [m_text("g")]),
        m_text("="),
        m_sum(
            [m_text("j∈"), m_sub([m_text("J")], [m_text("g")])],
            [
                m_text("("),
                m_frac([m_text("1")], [m_text("n")]),
                m_sum([m_text("i=1")], [m_sub([m_text("x")], [m_text("ij")])], [m_text("n")]),
                m_text(")"),
            ],
        ),
    ]


def eq_exam_rate() -> list:
    return [
        m_subsup([m_text("R")], [m_text("g")], [m_text("exam")]),
        m_text("="),
        m_frac([m_sub([m_text("X\u0305")], [m_text("g")])], [m_sub([m_text("M")], [m_text("g")])]),
    ]


def eq_goal_attainment() -> list:
    return [
        m_sub([m_text("A")], [m_text("g")]),
        m_text("="),
        m_text("α·"),
        m_frac([m_text("P\u0305")], [m_text("100")]),
        m_text("+β·"),
        m_subsup([m_text("R")], [m_text("g")], [m_text("exam")]),
    ]


def eq_course_attainment() -> list:
    return [
        m_text("A="),
        m_sum([m_text("g=1")], [m_sub([m_text("w")], [m_text("g")]), m_sub([m_text("A")], [m_text("g")])], [m_text("G")]),
        m_text("，"),
        m_sum([m_text("g=1")], [m_sub([m_text("w")], [m_text("g")])], [m_text("G")]),
        m_text("=1"),
    ]


def eq_default_weight() -> list:
    return [
        m_sub([m_text("w")], [m_text("g")]),
        m_text("="),
        m_frac(
            [m_sub([m_text("M")], [m_text("g")])],
            [m_sum([m_text("h=1")], [m_sub([m_text("M")], [m_text("h")])], [m_text("G")])],
        ),
    ]


def build_report(data: dict, results: list[GoalResult], course_attainment: float | None, output_path: Path) -> Path:
    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(0.8)
    section.bottom_margin = Inches(0.8)
    section.left_margin = Inches(0.9)
    section.right_margin = Inches(0.9)

    styles = doc.styles
    styles["Normal"].font.name = "Microsoft YaHei"
    styles["Normal"]._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    styles["Normal"].font.size = Pt(11)

    course_name = data["course_name"]
    class_name = data["class_name"]
    generated_at = datetime.now().strftime("%Y年%m月%d日")
    students_with_scores = [student for student in data["students"] if student["has_scores"]]
    exam_total = sum(question.max_score for question in data["questions"])
    type_summary = "、".join(f"{qtype}{fmt_num(total)}分" for qtype, _count, _score, total in data["type_rows"])
    objective_names = [result.name for result in results]

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run(f"《{course_name}》 课程目标达成度分析报告")
    run.bold = True
    run.font.size = Pt(18)
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")

    add_paragraph(doc, f"《{course_name}》课程目标达成度分析报告依据本班成绩统计结果自动生成。报告以学生平时成绩、期末考试各题得分、知识点和课程目标对应题组为数据基础，用于评价课程目标达成情况，并为后续教学改进提供依据。")
    add_paragraph(doc, f"本课程期末考试试卷满分为 {fmt_num(exam_total)} 分，题型结构为：{type_summary or '尚未设置题型'}。统计样本为“{class_name}”中已录入有效成绩的学生，共 {len(students_with_scores)} 人。")
    add_paragraph(doc, "本课程的期末命题和成绩分析主要服务于以下课程目标：")
    if objective_names:
        for idx, name in enumerate(objective_names, start=1):
            add_paragraph(doc, f"课程目标{idx}：{objective_text(name)}。")
    else:
        add_paragraph(doc, "当前工作簿尚未设置课程目标，报告将以题型或知识点作为临时分析对象。")
    add_paragraph(doc, f"班级：{class_name}")
    add_paragraph(doc, f"考评时间：{generated_at}")
    add_paragraph(doc, f"本课程各目标的合格标准为 {PASS_THRESHOLD:.2f}，平时成绩权重为 {data['usual_weight']:.2f}，期末考试权重为 {data['final_weight']:.2f}。")
    add_paragraph(doc, "本分析样本为当前成绩录入表中的有效考生记录。")
    add_paragraph(doc, f"命题原则与结构：期末考试试卷包括 {len(data['type_rows'])} 种题型，具体题型、题目数量和分值由成绩处理程序中的题型设置生成，并与成绩录入、统计分析和课程目标达成度报告保持一致。")

    add_heading(doc, "1.课程目标与评价依据", 1)
    add_caption(doc, "表1 课程目标与考题对应矩阵")
    add_table(
        doc,
        ["课程目标", "对应考题", "期末分值", "评价依据"],
        [[result.name, ",".join(result.question_ids), fmt_num(result.full_score), "期末题组得分+平时成绩"] for result in results],
    )

    add_heading(doc, "2.课程分目标权重表", 1)
    add_caption(doc, "表2 课程分目标权重")
    add_table(
        doc,
        ["课程目标", "对应考题", "期末分值", "权重", "权重来源"],
        [[result.name, ",".join(result.question_ids), fmt_num(result.full_score), fmt_rate(result.weight, 3), result.weight_source] for result in results],
    )

    add_heading(doc, "3.题目与课程目标、知识点对应表", 1)
    add_caption(doc, "表3 题目与目标对应")
    question_rows = []
    for question in data["questions"]:
        question_rows.append([
            question.qid,
            question.qtype,
            fmt_num(question.max_score),
            question.knowledge or "未设置",
            question.target or "未设置",
        ])
    add_table(doc, ["题号", "题型", "满分", "知识点", "课程目标"], question_rows)

    add_heading(doc, "4.课程目标的分值及平均分", 1)
    add_caption(doc, "表4 课程目标的期末分值及平均分")
    add_table(
        doc,
        ["课程目标", "对应考题", "期末分值", "期末平均分", "期末得分率"],
        [[result.name, ",".join(result.question_ids), fmt_num(result.full_score), fmt_num(result.avg_score), fmt_rate(result.exam_rate)] for result in results],
    )

    add_heading(doc, "5.平时成绩分值及平均分与目标对应表", 1)
    add_caption(doc, "表5 课程目标与平时考核形式、分值及平均分")
    add_table(
        doc,
        ["课程目标", "平时分值", "平时平均分", "平时成绩说明"],
        [[result.name, fmt_num(result.usual_full), fmt_num(result.usual_avg), "按课程目标权重分配平时成绩"] for result in results],
    )

    add_heading(doc, "6.课程分目标达成度分析表", 1)
    add_caption(doc, "表6 课程目标达成度")
    attainment_rows = []
    for row_index, result in enumerate(results):
        attainment_rows.append([
            result.name,
            fmt_rate(result.weight, 3),
            fmt_num(result.usual_full),
            fmt_num(result.usual_avg),
            fmt_num(result.full_score),
            fmt_num(result.avg_score),
            fmt_rate(result.attainment),
            fmt_rate(course_attainment) if row_index == 0 else "",
        ])
    add_table(
        doc,
        ["课程目标", "权重", "平时分值", "平时平均分", "期末分值", "期末平均分", "课程分目标达成度", "课程目标达成度"],
        attainment_rows,
    )

    add_heading(doc, "7.计算方法说明", 1)
    weight_source_names = sorted({result.weight_source for result in results}) or ["题组分值占比"]
    add_mixed_math_paragraph(
        doc,
        [
            "设第 ",
            [m_text("i")],
            " 名学生第 ",
            [m_text("j")],
            " 道题得分为 ",
            [m_sub([m_text("x")], [m_text("ij")])],
            "，第 ",
            [m_text("j")],
            " 道题满分为 ",
            [m_sub([m_text("M")], [m_text("j")])],
            "。对课程分目标 ",
            [m_text("g")],
            "，其对应考题集合记为 ",
            [m_sub([m_text("J")], [m_text("g")])],
            "，则该分目标的期末分值为：",
        ],
    )
    add_equation(doc, eq_goal_full_score())
    add_mixed_math_paragraph(
        doc,
        [
            "若有效学生人数为 ",
            [m_text("n")],
            "，则分目标 ",
            [m_text("g")],
            " 的期末平均得分 ",
            [m_sub([m_text("X\u0305")], [m_text("g")])],
            " 按该目标题组内各题平均得分求和：",
        ],
    )
    add_equation(doc, eq_goal_average_score())
    add_mixed_math_paragraph(
        doc,
        [
            "因此，分目标 ",
            [m_text("g")],
            " 的期末得分率 ",
            [m_subsup([m_text("R")], [m_text("g")], [m_text("exam")])],
            " 为：",
        ],
    )
    add_equation(doc, eq_exam_rate())
    add_mixed_math_paragraph(
        doc,
        [
            "设平时成绩平均值为 ",
            [m_text("P\u0305")],
            "，平时成绩权重为 ",
            [m_text("α")],
            "，期末成绩权重为 ",
            [m_text("β")],
            "，则课程分目标达成度 ",
            [m_sub([m_text("A")], [m_text("g")])],
            " 为：",
        ],
    )
    add_equation(doc, eq_goal_attainment())
    add_mixed_math_paragraph(
        doc,
        [
            "课程目标达成度 ",
            [m_text("A")],
            " 是总体评价指标，即课程目标达成度=分目标达成度加权平均值。各分目标达成度 ",
            [m_sub([m_text("A")], [m_text("g")])],
            " 按权重 ",
            [m_sub([m_text("w")], [m_text("g")])],
            " 加权后得到总体达成度：",
        ],
    )
    add_equation(doc, eq_course_attainment())
    add_mixed_math_paragraph(
        doc,
        [
            "当前分目标权重来源为：",
            "、".join(weight_source_names),
            "。若工作簿提供“课程目标权重”工作表，则优先使用该表权重；否则默认按目标对应题组期末分值占比计算 ",
            [m_sub([m_text("w")], [m_text("g")])],
            "：",
        ],
    )
    add_equation(doc, eq_default_weight())

    if course_attainment is None:
        add_paragraph(doc, "通过上面的统计计算，当前工作簿中尚未检测到有效学生成绩录入数据，因此课程目标达成度直接评价值暂不能计算。完成学生平时成绩和各题得分录入后，重新生成报告即可得到本班课程目标达成度。")
    else:
        status = "高于" if course_attainment >= PASS_THRESHOLD else "低于"
        achieved_count = sum(1 for result in results if result.attainment is not None and result.attainment >= PASS_THRESHOLD)
        add_paragraph(doc, f"通过上面的统计计算，{course_name}课程目标达成度直接评价值为 {course_attainment:.3f}，{status} {PASS_THRESHOLD:.2f} 的合格标准。当前 {len(results)} 个课程分目标中，{achieved_count} 个达到合格标准。")
        for idx, result in enumerate(results, start=1):
            if result.attainment is None:
                continue
            status = "高于" if result.attainment >= PASS_THRESHOLD else "低于"
            add_paragraph(doc, f"（{idx}）“{result.name}”达成度直接评价值为 {result.attainment:.3f}，{status} {PASS_THRESHOLD:.2f} 的合格标准；对应考题为 {','.join(result.question_ids)}，期末得分率为 {fmt_rate(result.exam_rate)}。")

    add_paragraph(doc, "课程教学改进：", bold_prefix="课程教学改进：")
    if any(result.attainment is not None for result in results):
        weak_results = sorted([result for result in results if result.attainment is not None], key=lambda item: item.attainment)
        for idx, result in enumerate(weak_results[:3], start=1):
            add_paragraph(doc, f"（{idx}）围绕“{result.name}”对应题组（{','.join(result.question_ids)}）开展针对性讲评，重点分析低得分题目的概念理解、方法选择和规范表达问题。")
    else:
        add_paragraph(doc, "（1）完成成绩录入后，优先检查达成度较低的课程目标，结合对应题组开展试题讲评。")
        add_paragraph(doc, "（2）将课程目标与考题对应关系固定在题目设置表中，保证后续年级、班级之间可以进行横向比较。")
        add_paragraph(doc, "（3）保留平时成绩与期末成绩的权重设置，使课程目标达成度评价同时反映过程性评价和终结性评价。")

    add_paragraph(doc, "附：原始成绩统计表", bold_prefix="附：")
    if students_with_scores:
        add_raw_score_appendix(doc, data, students_with_scores)
    else:
        add_paragraph(doc, "当前未录入有效学生成绩，暂无原始成绩统计表。")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output_path)
    return output_path

def main(argv: list[str]) -> int:
    xlsx_path = Path(argv[1]) if len(argv) >= 2 else DEFAULT_XLSX
    output_path = Path(argv[2]) if len(argv) >= 3 else DEFAULT_OUTPUT
    if not xlsx_path.exists():
        print(f"找不到 xlsx 文件：{xlsx_path}", file=sys.stderr)
        return 2
    data = read_workbook_data(xlsx_path)
    results, course_attainment = compute_goal_results(data)
    generated = build_report(data, results, course_attainment, output_path)
    print(generated)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
