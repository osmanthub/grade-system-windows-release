from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from copy import copy
from typing import Iterable
import math
import re
import unicodedata

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from workbook_layout import (
    SCORE_FINAL_COL,
    SCORE_GENDER_COL,
    SCORE_INDEX_COL,
    SCORE_NAME_COL,
    SCORE_STUDENT_ID_COL,
    SCORE_TOTAL_COL,
    SCORE_USUAL_COL,
    TYPE_TOTAL_START_COL,
)


DEFAULT_QUESTION_TYPES = ("选择题", "填空题", "计算题", "证明题")
QUESTION_TYPES = DEFAULT_QUESTION_TYPES
DEFAULT_MAX_QUESTIONS = 60
DEFAULT_MAX_TYPES = 10
DEFAULT_MAX_KNOWLEDGE_POINTS = 30


@dataclass(frozen=True)
class QuestionConfig:
    """Single exam question configuration."""

    qid: str
    question_type: str
    max_score: float


@dataclass(frozen=True)
class KnowledgePointConfig:
    """Knowledge point mapped to one or more question ids, e.g. Q1,Q2,Q6."""

    name: str
    question_ids: tuple[str, ...]


def parse_points_text(text: str, count: int) -> list[float]:
    """
    Parse score settings for one question type.

    Parameters
    ----------
    text:
        Supported formats:
        - "2" means every question has 2 points.
        - "2,2,4" means question-level points.
        - "2*10" means 10 questions, each with 2 points.
    count:
        Number of questions for this type.
    """
    if count <= 0:
        return []

    cleaned = unicodedata.normalize("NFKC", text).strip().replace("×", "*")
    if not cleaned:
        raise ValueError("请填写每题分值，统一分值填一个数，不同分值按题目顺序逐个填写")

    def positive_score(value: str) -> float:
        try:
            score = float(value.strip())
        except (ValueError, TypeError):
            raise ValueError(f"分值“{value}”不是有效数字") from None
        if not math.isfinite(score) or score <= 0:
            raise ValueError("每道小题的满分必须为大于零的有限数值")
        return score

    if "*" in cleaned:
        left, right = cleaned.split("*", 1)
        score = positive_score(left)
        if not re.fullmatch(r"\d+", right.strip()):
            raise ValueError("重复分值请填写为“分值*题数”，例如 5*3")
        repeat = int(right.strip())
        if repeat != count:
            raise ValueError(f"'{text}' 中的重复次数 {repeat} 与题目数量 {count} 不一致")
        return [score] * count

    if re.search(r"^[,、;]|[,、;]$|[,、;]\s*[,、;]", cleaned):
        raise ValueError("分值列表存在空项，请按题目顺序补全")
    parts = re.split(r"[,、;\s]+", cleaned)
    values = [positive_score(p) for p in parts]

    if len(values) == 1:
        return values * count
    if len(values) != count:
        raise ValueError(f"分值个数为 {len(values)}，但题目数量为 {count}")
    return values


def build_questions(type_counts: dict[str, int], type_points: dict[str, Iterable[float]]) -> list[QuestionConfig]:
    """Build sequential Q1...Qn configs from type-level counts and points."""
    questions: list[QuestionConfig] = []
    q_number = 1
    for question_type in type_counts:
        count = int(type_counts.get(question_type, 0))
        points = list(type_points.get(question_type, []))
        if count != len(points):
            raise ValueError(f"{question_type} 的题目数量与分值数量不一致")
        for score in points:
            if not math.isfinite(float(score)) or float(score) <= 0:
                raise ValueError(f"{question_type} 每道小题的满分必须为大于零的有限数值")
            questions.append(
                QuestionConfig(
                    qid=f"Q{q_number}",
                    question_type=question_type,
                    max_score=float(score),
                )
            )
            q_number += 1
    return questions


def parse_knowledge_points(text: str, valid_qids: set[str]) -> list[KnowledgePointConfig]:
    """
    Parse knowledge point mapping.

    Each non-empty line uses: 知识点名称: Q1,Q2,Q5
    Chinese colon and comma are also accepted.
    """
    points: list[KnowledgePointConfig] = []
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        line = line.replace("：", ":").replace("，", ",")
        if ":" not in line:
            raise ValueError(f"第 {line_no} 行缺少冒号，格式应为 知识点名称: Q1,Q2")
        name, ids_text = line.split(":", 1)
        name = name.strip()
        ids = tuple(part.strip().upper() for part in ids_text.split(",") if part.strip())
        if not name:
            raise ValueError(f"第 {line_no} 行知识点名称为空")
        if not ids:
            raise ValueError(f"第 {line_no} 行没有配置题号")
        unknown = [qid for qid in ids if qid not in valid_qids]
        if unknown:
            raise ValueError(f"第 {line_no} 行包含不存在的题号: {', '.join(unknown)}")
        points.append(KnowledgePointConfig(name=name, question_ids=ids))
    return points


def _ordered_question_types(questions: list[QuestionConfig]) -> list[str]:
    """Keep the input order so Q1...Qn continues to identify the same questions."""
    seen = set()
    ordered: list[str] = []
    for q in questions:
        if q.question_type not in seen:
            ordered.append(q.question_type)
            seen.add(q.question_type)
    return ordered


def _question_type_formula(row_idx: int, max_type_slots: int) -> str:
    """Excel formula mapping global question number to a question type row."""
    return f'=IF($A{row_idx}="","",IFERROR(LOOKUP(ROW()-3,\'参数设置\'!$E$12:$E${11 + max_type_slots},\'参数设置\'!$A$12:$A${11 + max_type_slots}),""))'


def _exam_total_formula(max_question_slots: int) -> str:
    return f"=SUM('题目设置'!C4:C{3 + max_question_slots})"


def create_grade_workbook(
    output_path: str | Path,
    *,
    course_name: str,
    class_name: str,
    usual_weight: float,
    final_weight: float,
    max_students: int,
    questions: list[QuestionConfig],
    knowledge_points: list[KnowledgePointConfig],
) -> Path:
    """
    Create an Excel workbook for score input, automatic summary, and analysis.

    Parameters
    ----------
    output_path:
        Target .xlsx file path.
    course_name:
        Course name displayed in workbook metadata.
    class_name:
        Class or teaching group name.
    usual_weight:
        Weight for regular score in total assessment, e.g. 0.30.
    final_weight:
        Weight for final exam score in total assessment, e.g. 0.70.
    max_students:
        Number of input rows reserved in the score sheet.
    questions:
        Sequential final-exam question configuration.
    knowledge_points:
        Knowledge point groups mapped to question ids.
    """
    if not questions:
        raise ValueError("至少需要配置 1 道题")
    if max_students <= 0:
        raise ValueError("学生行数必须为正数")
    if abs(usual_weight + final_weight - 1.0) > 1e-8:
        raise ValueError("平时分权重与期末权重之和必须等于 1")

    output_path = Path(output_path)
    max_question_slots = max(DEFAULT_MAX_QUESTIONS, len(questions))
    question_types = _ordered_question_types(questions)
    max_type_slots = max(DEFAULT_MAX_TYPES, len(question_types))
    wb = Workbook()
    wb.calculation.calcMode = "auto"
    wb.calculation.fullCalcOnLoad = True
    wb.calculation.forceFullCalc = True
    wb.remove(wb.active)

    settings_ws = wb.create_sheet("参数设置")
    question_ws = wb.create_sheet("题目设置")
    score_ws = wb.create_sheet("成绩录入")
    analysis_ws = wb.create_sheet("数据分析")
    kp_ws = wb.create_sheet("知识点分析")
    chart_ws = wb.create_sheet("图表输出")
    notes_ws = wb.create_sheet("数学原理")

    _build_settings_sheet(settings_ws, course_name, class_name, usual_weight, final_weight, max_students, questions, question_types, max_type_slots, max_question_slots)
    _build_question_sheet(question_ws, questions, knowledge_points, max_question_slots, max_type_slots)
    _build_score_sheet(score_ws, questions, usual_weight, final_weight, max_students, max_question_slots, max_type_slots, len(question_types))
    _build_analysis_sheet(analysis_ws, questions, max_students, max_question_slots, max_type_slots)
    _build_knowledge_sheet(kp_ws, questions, knowledge_points, max_students, max_question_slots)
    _build_chart_sheet(chart_ws, questions, knowledge_points, max_question_slots, max_type_slots)
    _build_notes_sheet(notes_ws)

    for ws in wb.worksheets:
        _style_sheet(ws)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)
    return output_path


def _build_settings_sheet(ws, course_name, class_name, usual_weight, final_weight, max_students, questions, question_types, max_type_slots, max_question_slots):
    ws["A1"] = "学生课业成绩分析与评价系统 - 参数设置"
    ws["A1"].font = Font(name="Microsoft YaHei", bold=True, size=15, color="1F2937")
    rows = [
        ("课程名称", course_name),
        ("班级/教学班", class_name),
        ("平时分权重", usual_weight),
        ("期末考试权重", final_weight),
        ("预留学生人数", max_students),
        ("期末试卷满分", _exam_total_formula(max_question_slots)),
        ("题目总数", f"=SUM(B12:B{11 + max_type_slots})"),
    ]
    for row_idx, (label, value) in enumerate(rows, start=3):
        ws.cell(row_idx, 1, label)
        ws.cell(row_idx, 2, value)
    ws["A11"] = "题型"
    ws["B11"] = "题目数量"
    ws["C11"] = "默认每题满分"
    ws["D11"] = "小题分值设置"
    ws["E11"] = "题型起始题号辅助"
    type_counts = {question_type: 0 for question_type in question_types}
    type_points: dict[str, list[float]] = {question_type: [] for question_type in question_types}
    for q in questions:
        type_counts[q.question_type] += 1
        type_points[q.question_type].append(q.max_score)

    for idx in range(max_type_slots):
        offset = 12 + idx
        question_type = question_types[idx] if idx < len(question_types) else ""
        points = type_points.get(question_type, [])
        default_score = points[0] if points else ""
        ws.cell(offset, 1, question_type)
        ws.cell(offset, 2, type_counts.get(question_type, ""))
        ws.cell(offset, 3, default_score)
        if points:
            ws.cell(offset, 4, "各题同分" if len(set(points)) == 1 else "逐题满分 " + "、".join(format(value, ".15g") for value in points))
        ws.cell(offset, 5, f'=IF(A{offset}="",999999,SUM($B$12:B{offset})-N(B{offset})+1)')

    note_row = 13 + max_type_slots
    ws.cell(note_row, 1, "说明")
    ws.cell(note_row, 2, "可新增题型。小题分值不同时，在“题目设置”逐题填写满分。修改数量后请核对全部题号、分值与成绩列。")
    ws.cell(note_row + 1, 2, "“成绩录入”标题会引用“题目设置”自动联动；数据分析和图表也引用这些动态区域。")
    ws.cell(8, 4, "期末试卷满分按“题目设置”的各题满分相加。默认满分仅用于同分值题。")
    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 70
    ws.column_dimensions["C"].width = 18
    ws.column_dimensions["D"].width = 58
    ws.column_dimensions["E"].hidden = True


def _build_question_sheet(ws, questions, knowledge_points, max_question_slots, max_type_slots):
    ws["A1"] = "题目设置"
    ws["A1"].font = Font(name="Microsoft YaHei", bold=True, size=15, color="1F2937")
    headers = ["题号", "题型", "满分", "所属知识点", "培养目标", "知识点唯一辅助", "培养目标唯一辅助", "知识点序号", "培养目标序号"]
    for col, header in enumerate(headers, start=1):
        ws.cell(3, col, header)

    qid_to_kps: dict[str, list[str]] = {q.qid: [] for q in questions}
    for kp in knowledge_points:
        for qid in kp.question_ids:
            qid_to_kps.setdefault(qid, []).append(kp.name)

    points_by_type: dict[str, set[float]] = {}
    for question in questions:
        points_by_type.setdefault(question.question_type, set()).add(question.max_score)
    for slot in range(1, max_question_slots + 1):
        row_idx = 3 + slot
        ws.cell(row_idx, 1, f'=IF(ROW()-3<=\'参数设置\'!$B$9,"Q"&ROW()-3,"")')
        ws.cell(
            row_idx,
            2,
            _question_type_formula(row_idx, max_type_slots),
        )
        ws.cell(
            row_idx,
            3,
            f'=IF($A{row_idx}="","",IFERROR(INDEX(\'参数设置\'!$C$12:$C${11 + max_type_slots},MATCH($B{row_idx},\'参数设置\'!$A$12:$A${11 + max_type_slots},0)),""))',
        )
        if slot <= len(questions):
            question = questions[slot - 1]
            if len(points_by_type[question.question_type]) > 1:
                ws.cell(row_idx, 3, question.max_score)
        qid = f"Q{slot}"
        ws.cell(row_idx, 4, "、".join(qid_to_kps.get(qid, [])))
        ws.cell(row_idx, 5, "")
        ws.cell(row_idx, 6, f'=IF($D{row_idx}="","",IF(COUNTIF($D$4:$D{row_idx},$D{row_idx})=1,$D{row_idx},""))')
        ws.cell(row_idx, 7, f'=IF($E{row_idx}="","",IF(COUNTIF($E$4:$E{row_idx},$E{row_idx})=1,$E{row_idx},""))')
        ws.cell(row_idx, 8, f'=IF($F{row_idx}="","",COUNT($H$3:H{row_idx - 1})+1)')
        ws.cell(row_idx, 9, f'=IF($G{row_idx}="","",COUNT($I$3:I{row_idx - 1})+1)')

    widths = [12, 14, 12, 40, 32, 18, 18, 12, 12]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    for col in range(6, 10):
        ws.column_dimensions[get_column_letter(col)].hidden = True
    ws.freeze_panes = "A4"


def _build_score_sheet(ws, questions, usual_weight, final_weight, max_students, max_question_slots, max_type_slots, active_type_count):
    ws["A1"] = "成绩录入"
    ws["A1"].font = Font(name="Microsoft YaHei", bold=True, size=15, color="1F2937")
    ws["A2"] = "蓝色列为教师录入项；序号、期末成绩、总评成绩和题型总分由 Excel 自动计算；题目标题引用“题目设置”自动联动。"
    ws.merge_cells("A2:G2")
    ws["A2"].alignment = Alignment(vertical="center", wrap_text=True)

    type_start_col = TYPE_TOTAL_START_COL
    question_start_col = type_start_col + max_type_slots
    first_data_row = 5
    last_data_row = first_data_row + max_students - 1

    fixed_headers = ["序号", "学号", "姓名", "性别", "平时分", "期末考试分数", "总评分数"]
    for col, header in enumerate(fixed_headers, start=1):
        ws.cell(4, col, header)

    for offset in range(max_type_slots):
        col = type_start_col + offset
        settings_row = 12 + offset
        cell = ws.cell(4, col, f'=IFERROR(IF(\'参数设置\'!A{settings_row}="","",\'参数设置\'!A{settings_row}&"得分"),"")')
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(col)].width = 16
        if offset >= active_type_count:
            ws.column_dimensions[get_column_letter(col)].hidden = True

    for offset in range(max_question_slots):
        col = question_start_col + offset
        question_row = 4 + offset
        cell = ws.cell(
            4,
            col,
            f'=IF(\'题目设置\'!A{question_row}="","",\'题目设置\'!A{question_row}&CHAR(10)&\'题目设置\'!B{question_row}&CHAR(10)&"满分"&\'题目设置\'!C{question_row})',
        )
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(col)].width = 14

    q_first = get_column_letter(question_start_col)
    q_last = get_column_letter(question_start_col + max_question_slots - 1)
    student_id_letter = get_column_letter(SCORE_STUDENT_ID_COL)
    name_letter = get_column_letter(SCORE_NAME_COL)
    usual_letter = get_column_letter(SCORE_USUAL_COL)
    final_letter = get_column_letter(SCORE_FINAL_COL)

    for row in range(first_data_row, last_data_row + 1):
        identity_range = f"{student_id_letter}{row}:{name_letter}{row}"
        ws.cell(row, SCORE_INDEX_COL, f'=IF(COUNTA({identity_range})=0,"",ROW()-4)')
        ws.cell(row, SCORE_FINAL_COL, f'=IF(COUNTA({identity_range})=0,"",SUM({q_first}{row}:{q_last}{row}))')
        ws.cell(row, SCORE_TOTAL_COL, f'=IF(COUNTA({identity_range})=0,"",ROUND({usual_letter}{row}*{usual_weight}+{final_letter}{row}*{final_weight},2))')

        for offset in range(max_type_slots):
            col = type_start_col + offset
            settings_row = 12 + offset
            ws.cell(row, col, f'=IFERROR(IF(OR(COUNTA({identity_range})=0,\'参数设置\'!A{settings_row}=""),"",SUMIF(\'题目设置\'!$B$4:$B${3 + max_question_slots},\'参数设置\'!A{settings_row},{q_first}{row}:{q_last}{row})),"")')

    _apply_score_validations(ws, questions, first_data_row, last_data_row, question_start_col, max_question_slots)
    _apply_input_formula_style(ws, questions, first_data_row, last_data_row, question_start_col, type_start_col, max_question_slots, max_type_slots)

    ws.freeze_panes = f"{get_column_letter(question_start_col)}5"
    ws.row_dimensions[1].height = 28
    ws.row_dimensions[2].height = 34
    ws.row_dimensions[4].height = 64
    for row in range(first_data_row, last_data_row + 1):
        ws.row_dimensions[row].height = 24

    widths = [8, 18, 14, 10, 12, 16, 14]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width


def _build_analysis_sheet(ws, questions, max_students, max_question_slots, max_type_slots):
    ws["A1"] = "数据分析"
    ws["A1"].font = Font(name="Microsoft YaHei", bold=True, size=15, color="1F2937")
    first_data_row = 5
    last_data_row = first_data_row + max_students - 1
    score_col = get_column_letter(SCORE_FINAL_COL)
    gender_col = get_column_letter(SCORE_GENDER_COL)
    id_col = get_column_letter(SCORE_STUDENT_ID_COL)
    score_range = f"'成绩录入'!{score_col}{first_data_row}:{score_col}{last_data_row}"
    gender_range = f"'成绩录入'!{gender_col}{first_data_row}:{gender_col}{last_data_row}"
    id_range = f"'成绩录入'!{id_col}{first_data_row}:{id_col}{last_data_row}"

    stat_rows = [
        ("样本人数", f"=COUNTA({id_range})"),
        ("总平均分（期末考试）", f"=IFERROR(AVERAGE({score_range}),\"\")"),
        ("男生平均分（期末考试）", f"=IFERROR(AVERAGEIF({gender_range},\"男\",{score_range}),\"\")"),
        ("女生平均分（期末考试）", f"=IFERROR(AVERAGEIF({gender_range},\"女\",{score_range}),\"\")"),
        ("统计方差 VAR.S", f"=IFERROR(VAR.S({score_range}),\"\")"),
        ("标准差 STDEV.S", f"=IFERROR(STDEV.S({score_range}),\"\")"),
        ("中位数", f"=IFERROR(MEDIAN({score_range}),\"\")"),
        ("期末考试最高分", f"=IFERROR(MAX({score_range}),\"\")"),
        ("期末考试最低分", f"=IFERROR(MIN({score_range}),\"\")"),
        ("及格人数（>=60）", f"=COUNTIF({score_range},\">=60\")"),
        ("及格率（>=60）", f"=IFERROR(B13/B4,\"\")"),
        ("优秀人数（>=85）", f"=COUNTIF({score_range},\">=85\")"),
        ("优秀率（>=85）", f"=IFERROR(B15/B4,\"\")"),
        ("不及格人数（<60）", f"=COUNTIF({score_range},\"<60\")"),
        ("不及格率（<60）", f"=IFERROR(B17/B4,\"\")"),
    ]
    ws["A3"] = "一、总体统计"
    for row_idx, (label, formula) in enumerate(stat_rows, start=4):
        ws.cell(row_idx, 1, label)
        ws.cell(row_idx, 2, formula)
    for row_idx in (14, 16, 18):
        ws.cell(row_idx, 2).number_format = "0.00%"

    ws["D3"] = "二、成绩分布"
    distribution_headers = ["分数段", "人数"]
    for col, header in enumerate(distribution_headers, start=4):
        ws.cell(4, col, header)
    bands = [
        ("0-59", f'=COUNTIFS({score_range},">=0",{score_range},"<60")'),
        ("60-69", f'=COUNTIFS({score_range},">=60",{score_range},"<70")'),
        ("70-79", f'=COUNTIFS({score_range},">=70",{score_range},"<80")'),
        ("80-84", f'=COUNTIFS({score_range},">=80",{score_range},"<85")'),
        ("85-100", f'=COUNTIFS({score_range},">=85",{score_range},"<=100")'),
    ]
    for row_idx, (label, formula) in enumerate(bands, start=5):
        ws.cell(row_idx, 4, label)
        ws.cell(row_idx, 5, formula)

    ws["D12"] = "三、性别均值对比"
    gender_headers = ["群体", "平均分"]
    for col, header in enumerate(gender_headers, start=4):
        ws.cell(13, col, header)
    gender_rows = [
        ("总体", "=B5"),
        ("男生", "=B6"),
        ("女生", "=B7"),
    ]
    for row_idx, (label, formula) in enumerate(gender_rows, start=14):
        ws.cell(row_idx, 4, label)
        ws.cell(row_idx, 5, formula)

    ws["A21"] = "四、每道题平均得分率"
    per_q_headers = ["题号", "题型", "满分", "平均分", "平均得分率"]
    for col, header in enumerate(per_q_headers, start=1):
        ws.cell(22, col, header)

    type_score_start_col = TYPE_TOTAL_START_COL
    question_start_col = type_score_start_col + max_type_slots
    for offset in range(max_question_slots):
        row = 23 + offset
        col_letter = get_column_letter(question_start_col + offset)
        q_range = f"'成绩录入'!{col_letter}{first_data_row}:{col_letter}{last_data_row}"
        question_row = 4 + offset
        ws.cell(row, 1, f'=IF(\'题目设置\'!A{question_row}="","",\'题目设置\'!A{question_row})')
        ws.cell(row, 2, f'=IF(\'题目设置\'!A{question_row}="","",\'题目设置\'!B{question_row})')
        ws.cell(row, 3, f'=IF(\'题目设置\'!A{question_row}="","",\'题目设置\'!C{question_row})')
        ws.cell(row, 4, f'=IF(A{row}="","",IFERROR(AVERAGE({q_range}),""))')
        ws.cell(row, 5, f'=IFERROR(D{row}/C{row},"")')
        ws.cell(row, 5).number_format = "0.00%"

    type_start_row = 23 + max_question_slots + 3
    ws.cell(type_start_row, 1, "五、题型得分率")
    headers = ["题型", "题型满分", "平均分", "平均得分率"]
    for col, header in enumerate(headers, start=1):
        ws.cell(type_start_row + 1, col, header)

    for offset in range(max_type_slots):
        row = type_start_row + 2 + offset
        input_col = get_column_letter(type_score_start_col + offset)
        type_range = f"'成绩录入'!{input_col}{first_data_row}:{input_col}{last_data_row}"
        settings_row = 12 + offset
        ws.cell(row, 1, f'=IF(\'参数设置\'!A{settings_row}="","",\'参数设置\'!A{settings_row})')
        ws.cell(row, 2, f'=SUMIF(\'题目设置\'!$B$4:$B${3 + max_question_slots},A{row},\'题目设置\'!$C$4:$C${3 + max_question_slots})')
        ws.cell(row, 3, f'=IF(A{row}="","",IFERROR(AVERAGE({type_range}),""))')
        ws.cell(row, 4, f'=IFERROR(C{row}/B{row},"")')
        ws.cell(row, 4).number_format = "0.00%"

    for col, width in enumerate([20, 18, 14, 14, 14], start=1):
        ws.column_dimensions[get_column_letter(col)].width = width


def _build_knowledge_sheet(ws, questions, knowledge_points, max_students, max_question_slots):
    ws["A1"] = "知识点分析"
    ws["A1"].font = Font(name="Microsoft YaHei", bold=True, size=15, color="1F2937")
    ws["A2"] = "知识点来自“题目设置”的“所属知识点”列；培养目标来自“培养目标”列。修改题目设置后，本表会随 Excel 公式自动联动。"
    ws.merge_cells("A2:L2")
    ws["A2"].alignment = Alignment(vertical="center", wrap_text=True)

    ws["A4"] = "一、知识点达成统计"
    ws.merge_cells("A4:E4")
    ws["G4"] = "二、培养目标达成统计"
    ws.merge_cells("G4:K4")
    headers = ["知识点", "包含题目", "知识点满分", "平均得分", "平均得分率"]
    for col, header in enumerate(headers, start=1):
        ws.cell(5, col, header)

    target_headers = ["培养目标", "包含题目", "目标满分", "平均得分", "平均得分率"]
    for col, header in enumerate(target_headers, start=7):
        ws.cell(5, col, header)

    question_last_row = 3 + max_question_slots
    analysis_last_row = 22 + max_question_slots
    knowledge_helper_start_col = 13
    target_helper_start_col = knowledge_helper_start_col + max_question_slots + 1
    knowledge_helper_end_col = knowledge_helper_start_col + max_question_slots - 1
    target_helper_end_col = target_helper_start_col + max_question_slots - 1
    knowledge_helper_end_letter = get_column_letter(knowledge_helper_end_col)
    target_helper_end_letter = get_column_letter(target_helper_end_col)

    for row_idx in range(6, 6 + DEFAULT_MAX_KNOWLEDGE_POINTS):
        ws.cell(
            row_idx,
            1,
            f'=IFERROR(INDEX(\'题目设置\'!$F$4:$F${question_last_row},MATCH(ROWS($A$6:A{row_idx}),\'题目设置\'!$H$4:$H${question_last_row},0)),"")',
        )
        ws.cell(
            row_idx,
            7,
            f'=IFERROR(INDEX(\'题目设置\'!$G$4:$G${question_last_row},MATCH(ROWS($G$6:G{row_idx}),\'题目设置\'!$I$4:$I${question_last_row},0)),"")',
        )
        ws.cell(row_idx, 2, f'=IF($A{row_idx}="","",{knowledge_helper_end_letter}{row_idx})')
        ws.cell(row_idx, 3, f'=IF($A{row_idx}="","",SUMIF(\'题目设置\'!$D$4:$D${question_last_row},$A{row_idx},\'题目设置\'!$C$4:$C${question_last_row}))')
        ws.cell(row_idx, 4, f'=IF($A{row_idx}="","",SUMIF(\'题目设置\'!$D$4:$D${question_last_row},$A{row_idx},\'数据分析\'!$D$23:$D${analysis_last_row}))')
        ws.cell(row_idx, 5, f'=IFERROR(D{row_idx}/C{row_idx},"")')
        ws.cell(row_idx, 5).number_format = "0.00%"
        ws.cell(row_idx, 8, f'=IF($G{row_idx}="","",{target_helper_end_letter}{row_idx})')
        ws.cell(row_idx, 9, f'=IF($G{row_idx}="","",SUMIF(\'题目设置\'!$E$4:$E${question_last_row},$G{row_idx},\'题目设置\'!$C$4:$C${question_last_row}))')
        ws.cell(row_idx, 10, f'=IF($G{row_idx}="","",SUMIF(\'题目设置\'!$E$4:$E${question_last_row},$G{row_idx},\'数据分析\'!$D$23:$D${analysis_last_row}))')
        ws.cell(row_idx, 11, f'=IFERROR(J{row_idx}/I{row_idx},"")')
        ws.cell(row_idx, 11).number_format = "0.00%"

        for offset in range(max_question_slots):
            question_row = 4 + offset
            knowledge_col = knowledge_helper_start_col + offset
            target_col = target_helper_start_col + offset
            knowledge_current = f'=IF($A{row_idx}="","",IF(\'题目设置\'!$D${question_row}=$A{row_idx},\'题目设置\'!$A${question_row},""))'
            target_current = f'=IF($G{row_idx}="","",IF(\'题目设置\'!$E${question_row}=$G{row_idx},\'题目设置\'!$A${question_row},""))'
            if offset == 0:
                ws.cell(row_idx, knowledge_col, knowledge_current)
                ws.cell(row_idx, target_col, target_current)
            else:
                prev_knowledge = f"{get_column_letter(knowledge_col - 1)}{row_idx}"
                prev_target = f"{get_column_letter(target_col - 1)}{row_idx}"
                knowledge_tmp = f"IF('题目设置'!$D${question_row}=$A{row_idx},'题目设置'!$A${question_row},\"\")"
                target_tmp = f"IF('题目设置'!$E${question_row}=$G{row_idx},'题目设置'!$A${question_row},\"\")"
                ws.cell(row_idx, knowledge_col, f'=IF($A{row_idx}="","",IF({prev_knowledge}="",{knowledge_tmp},IF({knowledge_tmp}="",{prev_knowledge},{prev_knowledge}&","&{knowledge_tmp})))')
                ws.cell(row_idx, target_col, f'=IF($G{row_idx}="","",IF({prev_target}="",{target_tmp},IF({target_tmp}="",{prev_target},{prev_target}&","&{target_tmp})))')

    widths = [24, 28, 14, 14, 14, 4, 24, 28, 14, 14, 14]
    for col, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col)].width = width
    for col in range(knowledge_helper_start_col, target_helper_end_col + 1):
        ws.column_dimensions[get_column_letter(col)].hidden = True
    ws.row_dimensions[2].height = 34


def _build_chart_sheet(ws, questions, knowledge_points, max_question_slots, max_type_slots):
    ws["A1"] = "图表输出"
    ws["A1"].font = Font(name="Microsoft YaHei", bold=True, size=15, color="1F2937")
    ws["A2"] = "图表引用“数据分析”和“知识点分析”表中的公式结果；录入成绩后，Excel 会同步刷新统计图。"
    ws.merge_cells("A2:N2")
    ws["A2"].alignment = Alignment(vertical="center", wrap_text=True)

    chart_notes = {
        "A4": "一、期末考试成绩分布：观察班级整体分数段结构，重点关注不及格段和高分段比例。",
        "K4": "二、性别平均分对比：用于比较总体、男生、女生期末平均表现。",
        "A26": "三、题型平均得分率：定位不同题型的得分强弱，辅助判断试卷结构与学生能力差异。",
        "K26": "四、每道题平均得分率：观察单题难度波动，得分率低的题目需要重点复盘。",
        "A52": "五、知识点平均得分率：按知识点题组汇总，诊断课程知识点掌握情况。",
        "K52": "六、培养目标平均得分率：按培养目标题组汇总，观察课程目标达成情况。",
    }
    for cell, text in chart_notes.items():
        ws[cell] = text
        ws[cell].font = Font(name="Microsoft YaHei", bold=True, color="1F2937")
        ws[cell].alignment = Alignment(vertical="center", wrap_text=True)

    _add_bar_chart(
        ws,
        title="期末考试成绩分布",
        data_sheet="数据分析",
        min_col=4,
        max_col=5,
        min_row=4,
        max_row=9,
        anchor="A6",
        x_axis_title="分数段",
        y_axis_title="人数",
    )
    _add_bar_chart(
        ws,
        title="性别平均分对比",
        data_sheet="数据分析",
        min_col=4,
        max_col=5,
        min_row=13,
        max_row=16,
        anchor="K6",
        x_axis_title="群体",
        y_axis_title="平均分",
    )

    type_header_row = 23 + max_question_slots + 4
    _add_bar_chart(
        ws,
        title="题型平均得分率",
        data_sheet="数据分析",
        min_col=1,
        max_col=4,
        min_row=type_header_row,
        max_row=type_header_row + max_type_slots,
        anchor="A28",
        x_axis_title="题型",
        y_axis_title="得分率",
        percent_axis=True,
    )

    question_header_row = 22
    _add_line_chart(
        ws,
        title="每道题平均得分率",
        data_sheet="数据分析",
        min_col=1,
        max_col=5,
        min_row=question_header_row,
        max_row=question_header_row + max_question_slots,
        anchor="K28",
        x_axis_title="题号",
        y_axis_title="得分率",
        percent_axis=True,
    )

    _add_bar_chart(
        ws,
        title="知识点平均得分率",
        data_sheet="知识点分析",
        min_col=1,
        max_col=5,
        min_row=5,
        max_row=5 + DEFAULT_MAX_KNOWLEDGE_POINTS,
        anchor="A54",
        x_axis_title="知识点",
        y_axis_title="得分率",
        percent_axis=True,
    )
    _add_bar_chart(
        ws,
        title="培养目标平均得分率",
        data_sheet="知识点分析",
        min_col=7,
        max_col=11,
        min_row=5,
        max_row=5 + DEFAULT_MAX_KNOWLEDGE_POINTS,
        anchor="K54",
        x_axis_title="培养目标",
        y_axis_title="得分率",
        percent_axis=True,
    )

    for col in range(1, 22):
        ws.column_dimensions[get_column_letter(col)].width = 12
    for row in (2, 4, 26, 52):
        ws.row_dimensions[row].height = 34


def _add_bar_chart(
    ws,
    *,
    title: str,
    data_sheet: str,
    min_col: int,
    max_col: int,
    min_row: int,
    max_row: int,
    anchor: str,
    x_axis_title: str,
    y_axis_title: str,
    percent_axis: bool = False,
):
    chart = BarChart()
    chart.type = "col"
    chart.style = 10
    chart.title = title
    chart.y_axis.title = y_axis_title
    chart.x_axis.title = x_axis_title
    chart.height = 13.5
    chart.width = 19

    value_col = max_col
    data = Reference(ws.parent[data_sheet], min_col=value_col, max_col=value_col, min_row=min_row, max_row=max_row)
    categories = Reference(ws.parent[data_sheet], min_col=min_col, min_row=min_row + 1, max_row=max_row)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(categories)
    chart.legend = None
    if percent_axis:
        chart.y_axis.numFmt = "0%"
    chart.height = 13.5
    chart.width = 19
    ws.add_chart(chart, anchor)


def _add_line_chart(
    ws,
    *,
    title: str,
    data_sheet: str,
    min_col: int,
    max_col: int,
    min_row: int,
    max_row: int,
    anchor: str,
    x_axis_title: str,
    y_axis_title: str,
    percent_axis: bool = False,
):
    chart = LineChart()
    chart.style = 13
    chart.title = title
    chart.y_axis.title = y_axis_title
    chart.x_axis.title = x_axis_title
    chart.height = 13.5
    chart.width = 19

    value_col = max_col
    data = Reference(ws.parent[data_sheet], min_col=value_col, max_col=value_col, min_row=min_row, max_row=max_row)
    categories = Reference(ws.parent[data_sheet], min_col=min_col, min_row=min_row + 1, max_row=max_row)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(categories)
    if chart.series:
        chart.series[0].marker.symbol = "circle"
    chart.legend = None
    if percent_axis:
        chart.y_axis.numFmt = "0%"
    chart.height = 13.5
    chart.width = 19
    ws.add_chart(chart, anchor)


def _build_notes_sheet(ws):
    ws["A1"] = "数学原理"
    ws["A1"].font = Font(name="Microsoft YaHei", bold=True, size=15, color="1F2937")
    rows = [
        ("1. 期末考试分数", "设第 i 名学生第 j 题得分为 x_{ij}，则期末考试分数 S_i = sum_{j=1}^m x_{ij}。"),
        ("2. 总评分数", "设平时分为 P_i，权重为 alpha，期末权重为 beta，且 alpha + beta = 1，则 G_i = alpha P_i + beta S_i。"),
        ("3. 平均分", "n 名学生期末平均分为 mean(S)= (1/n) sum_{i=1}^n S_i。男、女生平均分是在对应性别子样本上取均值。"),
        ("4. 统计方差", "样本方差 s^2 = (1/(n-1)) sum_{i=1}^n (S_i - mean(S))^2，Excel 中使用 VAR.S。"),
        ("5. 单题得分率", "第 j 题满分为 M_j，平均得分率 r_j = mean(x_j) / M_j。"),
        ("6. 知识点得分率", "若知识点 K 包含题组 J_K，则 R_K = sum_{j in J_K} mean(x_j) / sum_{j in J_K} M_j。"),
    ]
    for row_idx, (title, body) in enumerate(rows, start=3):
        ws.cell(row_idx, 1, title)
        ws.cell(row_idx, 2, body)
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 110
    for row in range(3, 3 + len(rows)):
        ws.cell(row, 2).alignment = Alignment(wrap_text=True, vertical="top")


def _apply_score_validations(ws, questions, first_data_row, last_data_row, question_start_col, max_question_slots):
    gender_dv = DataValidation(type="list", formula1='"男,女"', allow_blank=True)
    ws.add_data_validation(gender_dv)
    gender_letter = get_column_letter(SCORE_GENDER_COL)
    gender_dv.add(f"{gender_letter}{first_data_row}:{gender_letter}{last_data_row}")

    regular_score_dv = DataValidation(type="decimal", operator="between", formula1="0", formula2="100", allow_blank=True)
    ws.add_data_validation(regular_score_dv)
    usual_letter = get_column_letter(SCORE_USUAL_COL)
    regular_score_dv.add(f"{usual_letter}{first_data_row}:{usual_letter}{last_data_row}")

    for offset in range(max_question_slots):
        col_letter = get_column_letter(question_start_col + offset)
        question_row = 4 + offset
        score_dv = DataValidation(
            type="decimal",
            operator="between",
            formula1="0",
            formula2=f"'题目设置'!$C${question_row}",
            allow_blank=True,
        )
        ws.add_data_validation(score_dv)
        score_dv.add(f"{col_letter}{first_data_row}:{col_letter}{last_data_row}")

    warning_fill = PatternFill("solid", fgColor="FDE2E2")
    for offset in range(max_question_slots):
        col_letter = get_column_letter(question_start_col + offset)
        question_row = 4 + offset
        cell_range = f"{col_letter}{first_data_row}:{col_letter}{last_data_row}"
        ws.conditional_formatting.add(
            cell_range,
            CellIsRule(operator="greaterThan", formula=[f"'题目设置'!$C${question_row}"], fill=warning_fill),
        )
        ws.conditional_formatting.add(
            cell_range,
            CellIsRule(operator="lessThan", formula=["0"], fill=warning_fill),
        )


def _apply_input_formula_style(ws, questions, first_data_row, last_data_row, question_start_col, type_start_col, max_question_slots, max_type_slots):
    input_font = Font(name="Microsoft YaHei", color="0000FF")
    formula_font = Font(name="Microsoft YaHei", color="000000")
    input_cols = list(range(SCORE_STUDENT_ID_COL, SCORE_USUAL_COL + 1)) + list(range(question_start_col, question_start_col + max_question_slots))
    formula_cols = [SCORE_INDEX_COL, SCORE_FINAL_COL, SCORE_TOTAL_COL] + list(range(type_start_col, type_start_col + max_type_slots))

    for row in range(first_data_row, last_data_row + 1):
        for col in input_cols:
            ws.cell(row, col).font = input_font
        for col in formula_cols:
            ws.cell(row, col).font = formula_font
            ws.cell(row, col).fill = PatternFill("solid", fgColor="F3F4F6")


def _style_sheet(ws):
    default_header_fill = PatternFill("solid", fgColor="E9EEF6")
    thin = Side(style="thin", color="D8DEE8")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    for row in ws.iter_rows():
        for cell in row:
            cell.font = copy(cell.font)
            cell.font = Font(
                name="Microsoft YaHei",
                size=cell.font.sz or 11,
                bold=cell.font.bold,
                italic=cell.font.italic,
                color=cell.font.color,
            )
            cell.alignment = copy(cell.alignment)
            cell.alignment = Alignment(
                horizontal=cell.alignment.horizontal,
                vertical="center",
                wrap_text=cell.alignment.wrap_text,
            )
            if cell.value is not None:
                cell.border = border

    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 20)):
        for cell in row:
            if isinstance(cell.value, str) and (
                cell.value in {"题号", "题型", "满分", "所属知识点", "培养目标", "序号", "学号", "姓名", "性别", "平时分", "期末考试分数", "总评分数"}
                or str(cell.value).startswith("Q")
                or "分析" in str(cell.value)
                or "统计" in str(cell.value)
                or "得分率" in str(cell.value)
            ):
                cell.fill = default_header_fill
                cell.font = Font(name="Microsoft YaHei", bold=True)
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for row in ws.iter_rows():
        for cell in row:
            if isinstance(cell.value, str) and cell.value.startswith("=") and cell.number_format == "General":
                cell.number_format = "0.00"
            if "得分率" in str(ws.cell(cell.row, 1).value) or "得分率" in str(cell.value):
                cell.number_format = "0.00%"

    _apply_sheet_color_theme(ws)


def _fmt_num(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def _apply_sheet_color_theme(ws):
    title_fill = PatternFill("solid", fgColor="F5F7FA")
    input_fill = PatternFill("solid", fgColor="F7FAFF")
    formula_fill = PatternFill("solid", fgColor="F2F5F9")
    analysis_fill = PatternFill("solid", fgColor="EEF3FA")
    knowledge_fill = PatternFill("solid", fgColor="F4F1FA")
    target_fill = PatternFill("solid", fgColor="F1F7F2")
    chart_fill = PatternFill("solid", fgColor="F8F4ED")
    warning_fill = PatternFill("solid", fgColor="FFF8E8")
    title_font = Font(name="Microsoft YaHei", bold=True, color="1D1D1F", size=15)
    dark_bold = Font(name="Microsoft YaHei", bold=True, color="1D1D1F")

    if ws.max_row >= 1:
        ws["A1"].fill = title_fill
        ws["A1"].font = title_font

    if ws.title == "成绩录入":
        for col in range(SCORE_STUDENT_ID_COL, SCORE_USUAL_COL + 1):
            ws.cell(4, col).fill = input_fill
            ws.cell(4, col).font = dark_bold
        for col in range(1, ws.max_column + 1):
            if SCORE_STUDENT_ID_COL <= col <= SCORE_USUAL_COL:
                continue
            ws.cell(4, col).fill = formula_fill if col < TYPE_TOTAL_START_COL + DEFAULT_MAX_TYPES else input_fill
            ws.cell(4, col).font = dark_bold
        ws["A2"].fill = warning_fill
    elif ws.title == "题目设置":
        for col in range(1, 6):
            ws.cell(3, col).fill = input_fill if col in (4, 5) else analysis_fill
            ws.cell(3, col).font = dark_bold
    elif ws.title == "参数设置":
        for row in (11,):
            for col in range(1, 4):
                ws.cell(row, col).fill = input_fill
                ws.cell(row, col).font = dark_bold
    elif ws.title == "数据分析":
        for row in (3, 12, 21, 86):
            for col in range(1, 6):
                ws.cell(row, col).fill = analysis_fill
                ws.cell(row, col).font = dark_bold
    elif ws.title == "知识点分析":
        for col in range(1, 6):
            for row in (4, 5):
                ws.cell(row, col).fill = knowledge_fill
                ws.cell(row, col).font = dark_bold
        for col in range(7, 12):
            for row in (4, 5):
                ws.cell(row, col).fill = target_fill
                ws.cell(row, col).font = dark_bold
        ws["A2"].fill = warning_fill
    elif ws.title == "图表输出":
        for cell_ref in ("A2", "A4", "K4", "A26", "K26", "A52", "K52"):
            ws[cell_ref].fill = chart_fill
            ws[cell_ref].font = dark_bold
