from __future__ import annotations

from collections import Counter
from pathlib import Path
import sys

from openpyxl import load_workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from grade_workbook import DEFAULT_MAX_QUESTIONS, DEFAULT_MAX_TYPES, DEFAULT_QUESTION_TYPES
from grade_workbook import _build_analysis_sheet, _build_chart_sheet, _build_knowledge_sheet, _style_sheet
from grade_workbook import _exam_total_formula, _question_type_formula


def repair_workbook(path: str | Path, max_questions: int = DEFAULT_MAX_QUESTIONS) -> Path:
    """
    Repair an existing workbook so score-input headers reference question settings.

    The repair keeps existing course settings, manually edited question rows, and
    entered score data. It replaces fixed score headers/formulas with formulas
    linked to 参数设置 and 题目设置.
    """
    path = Path(path)
    wb = load_workbook(path)
    wb.calculation.calcMode = "auto"
    wb.calculation.fullCalcOnLoad = True
    wb.calculation.forceFullCalc = True

    settings = wb["参数设置"]
    question = wb["题目设置"]
    score = wb["成绩录入"]

    existing_questions = _read_existing_questions(question)
    _repair_settings(settings, existing_questions, max_questions)
    _repair_question_sheet(question, existing_questions, max_questions, DEFAULT_MAX_TYPES)
    active_type_count = _count_active_types(settings)
    _repair_score_sheet(score, max_students=max(score.max_row - 4, 120), max_questions=max_questions, max_types=DEFAULT_MAX_TYPES, active_type_count=active_type_count)
    _rebuild_derived_sheets(wb, max_students=max(score.max_row - 4, 120), max_questions=max_questions, max_types=DEFAULT_MAX_TYPES)

    for sheet_name in ("参数设置", "题目设置", "成绩录入", "数据分析", "知识点分析", "图表输出"):
        _style_sheet(wb[sheet_name])

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def _read_existing_questions(ws) -> list[tuple[str, str, float | int | None, str | None, str | None]]:
    rows = []
    for row in range(4, ws.max_row + 1):
        qid = ws.cell(row, 1).value
        question_type = ws.cell(row, 2).value
        max_score = ws.cell(row, 3).value
        knowledge = ws.cell(row, 4).value
        target = ws.cell(row, 5).value
        if qid or question_type or max_score or knowledge or target:
            rows.append((qid, question_type, max_score, knowledge, target))
    return rows


def _is_plain_question_type(value) -> bool:
    return isinstance(value, str) and bool(value.strip()) and not value.strip().startswith("=")


def _is_manual_score(value) -> bool:
    return value not in (None, "") and not (isinstance(value, str) and value.strip().startswith("="))


def _repair_settings(ws, questions, max_questions):
    existing_settings = [
        (ws.cell(row, 1).value, ws.cell(row, 2).value, ws.cell(row, 3).value)
        for row in range(12, 12 + DEFAULT_MAX_TYPES)
    ]
    existing_counts = {qtype: count for qtype, count, _ in existing_settings if qtype not in (None, "") and count not in (None, "")}
    existing_scores = {qtype: score for qtype, _, score in existing_settings if qtype not in (None, "") and score not in (None, "")}

    valid_questions = [(qid, qtype, score, knowledge, target) for qid, qtype, score, knowledge, target in questions if _is_plain_question_type(qtype)]
    type_counts = Counter(qtype for _, qtype, _, _, _ in valid_questions if qtype)
    first_scores = {}
    for _, qtype, score, _, _ in valid_questions:
        if qtype and qtype not in first_scores and _is_manual_score(score):
            first_scores[qtype] = score

    ws["A1"] = "学生课业成绩分析与评价系统 - 参数设置"
    ws["A1"].font = Font(name="Microsoft YaHei", bold=True, size=15, color="1F2937")

    labels = [
        ("A7", "预留学生人数"),
        ("A8", "期末试卷满分"),
        ("B8", _exam_total_formula(DEFAULT_MAX_TYPES)),
        ("A9", "题目总数"),
        ("B9", f"=SUM(B12:B{11 + DEFAULT_MAX_TYPES})"),
        ("A11", "题型"),
        ("B11", "题目数量"),
        ("C11", "默认每题满分"),
        ("E11", "题型起始题号辅助"),
    ]
    for cell, value in labels:
        ws[cell] = value
    ws["D8"] = "计算方式：期末试卷满分 = 各题型题目数量 × 默认每题满分 后求和。"
    ws["D9"] = None

    if ws["B7"].value in (None, ""):
        ws["B7"] = 120

    ordered_types = list(DEFAULT_QUESTION_TYPES)
    for _, qtype, _, _, _ in valid_questions:
        if qtype and qtype not in ordered_types:
            ordered_types.append(qtype)
    for qtype, _, _ in existing_settings:
        if qtype not in (None, "") and qtype not in ordered_types:
            ordered_types.append(qtype)

    for idx in range(DEFAULT_MAX_TYPES):
        offset = 12 + idx
        question_type = ordered_types[idx] if idx < len(ordered_types) else ""
        ws.cell(offset, 1, question_type)
        ws.cell(offset, 2, type_counts.get(question_type, existing_counts.get(question_type, "")))
        ws.cell(offset, 3, first_scores.get(question_type, existing_scores.get(question_type, "")))
        ws.cell(offset, 5, f'=IF(A{offset}="",999999,SUM($B$12:B{offset})-N(B{offset})+1)')

    note_row = 13 + DEFAULT_MAX_TYPES
    ws.cell(note_row, 1, "说明")
    ws.cell(note_row, 2, "可在题型区继续新增题型；修改题型数量或默认满分后，请同步检查“题目设置”表。")
    ws.cell(note_row + 1, 2, "“成绩录入”标题会引用“题目设置”自动联动；数据分析和图表也引用这些动态区域。")
    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 70
    ws.column_dimensions["C"].width = 18
    ws.column_dimensions["D"].width = 58
    ws.column_dimensions["E"].hidden = True


def _repair_question_sheet(ws, existing_questions, max_questions, max_types):
    headers = ["题号", "题型", "满分", "所属知识点", "培养目标", "知识点唯一辅助", "培养目标唯一辅助", "知识点序号", "培养目标序号"]
    for col, header in enumerate(headers, start=1):
        ws.cell(3, col, header)

    existing_by_slot = {
        idx: (qid, qtype, max_score, knowledge, target)
        for idx, (qid, qtype, max_score, knowledge, target) in enumerate(existing_questions, start=1)
    }

    for slot in range(1, max_questions + 1):
        row = 3 + slot
        old = existing_by_slot.get(slot)
        ws.cell(row, 1, f'=IF(ROW()-3<=\'参数设置\'!$B$9,"Q"&ROW()-3,"")')
        ws.cell(
            row,
            2,
            _question_type_formula(row, max_types),
        )
        if old and _is_manual_score(old[2]):
            ws.cell(row, 3, old[2])
        else:
            ws.cell(
                row,
                3,
                f'=IF($A{row}="","",IFERROR(INDEX(\'参数设置\'!$C$12:$C${11 + max_types},MATCH($B{row},\'参数设置\'!$A$12:$A${11 + max_types},0)),""))',
            )
        ws.cell(row, 4, old[3] if old else None)
        ws.cell(row, 5, old[4] if old else None)
        ws.cell(row, 6, f'=IF($D{row}="","",IF(COUNTIF($D$4:$D{row},$D{row})=1,$D{row},""))')
        ws.cell(row, 7, f'=IF($E{row}="","",IF(COUNTIF($E$4:$E{row},$E{row})=1,$E{row},""))')
        ws.cell(row, 8, f'=IF($F{row}="","",COUNT($H$3:H{row - 1})+1)')
        ws.cell(row, 9, f'=IF($G{row}="","",COUNT($I$3:I{row - 1})+1)')

    for row in range(4 + max_questions, ws.max_row + 1):
        for col in range(1, 10):
            ws.cell(row, col, None)

    widths = [12, 14, 12, 40, 32, 18, 18, 12, 12]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    for col in range(6, 10):
        ws.column_dimensions[get_column_letter(col)].hidden = True
    ws.freeze_panes = "A4"


def _repair_score_sheet(ws, max_students: int, max_questions: int, max_types: int, active_type_count: int):
    type_start_col = 7
    question_start_col = type_start_col + max_types
    question_end_col = question_start_col + max_questions - 1
    if ws.max_column < question_end_col:
        ws.insert_cols(ws.max_column + 1, question_end_col - ws.max_column)

    ws["A2"] = "蓝色列为教师录入项；题目标题引用“题目设置”自动联动；黑色公式列由 Excel 自动计算。"
    try:
        ws.merge_cells("A2:F2")
    except ValueError:
        pass
    ws["A2"].alignment = Alignment(vertical="center", wrap_text=True)
    fixed_headers = ["学号", "姓名", "性别", "平时分", "期末考试分数", "总评分数"]
    for col, header in enumerate(fixed_headers, start=1):
        ws.cell(4, col, header)

    for offset in range(max_types):
        col = type_start_col + offset
        settings_row = 12 + offset
        cell = ws.cell(4, col, f'=IFERROR(IF(\'参数设置\'!A{settings_row}="","",\'参数设置\'!A{settings_row}&"得分"),"")')
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(col)].width = 16
        ws.column_dimensions[get_column_letter(col)].hidden = offset >= active_type_count

    for offset in range(max_questions):
        col = question_start_col + offset
        question_row = 4 + offset
        cell = ws.cell(
            4,
            col,
            f'=IF(\'题目设置\'!A{question_row}="","",\'题目设置\'!A{question_row}&CHAR(10)&\'题目设置\'!B{question_row}&CHAR(10)&"满分"&\'题目设置\'!C{question_row})',
        )
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(col)].width = 14

    first_data_row = 5
    last_data_row = first_data_row + max_students - 1
    q_first = get_column_letter(question_start_col)
    q_last = get_column_letter(question_end_col)

    for row in range(first_data_row, last_data_row + 1):
        ws.cell(row, 5, f'=IF(COUNTA(A{row}:B{row})=0,"",SUMPRODUCT(--(\'题目设置\'!$A$4:$A$63<>""),{q_first}{row}:{q_last}{row}))')
        ws.cell(row, 6, f'=IF(COUNTA(A{row}:B{row})=0,"",ROUND(D{row}*\'参数设置\'!$B$5+E{row}*\'参数设置\'!$B$6,2))')
        for offset in range(max_types):
            col = type_start_col + offset
            settings_row = 12 + offset
            ws.cell(row, col, f'=IFERROR(IF(OR(COUNTA(A{row}:B{row})=0,\'参数设置\'!A{settings_row}=""),"",SUMPRODUCT(--(\'题目设置\'!$B$4:$B$63=\'参数设置\'!A{settings_row}),{q_first}{row}:{q_last}{row})),"")')

    input_font = Font(name="Microsoft YaHei", color="0000FF")
    formula_font = Font(name="Microsoft YaHei", color="000000")
    for row in range(first_data_row, last_data_row + 1):
        for col in list(range(1, 5)) + list(range(question_start_col, question_end_col + 1)):
            ws.cell(row, col).font = input_font
        for col in [5, 6] + list(range(type_start_col, type_start_col + max_types)):
            ws.cell(row, col).font = formula_font
            ws.cell(row, col).fill = PatternFill("solid", fgColor="F3F4F6")

    _add_score_validation(ws, first_data_row, last_data_row, question_start_col, max_questions)
    ws.freeze_panes = f"{get_column_letter(question_start_col)}5"
    ws.row_dimensions[1].height = 28
    ws.row_dimensions[2].height = 34
    ws.row_dimensions[4].height = 64
    for row in range(first_data_row, last_data_row + 1):
        ws.row_dimensions[row].height = 24
    for idx, width in enumerate([18, 14, 10, 12, 16, 14], start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width


def _add_score_validation(ws, first_data_row, last_data_row, question_start_col, max_questions):
    gender_dv = DataValidation(type="list", formula1='"男,女"', allow_blank=True)
    ws.add_data_validation(gender_dv)
    gender_dv.add(f"C{first_data_row}:C{last_data_row}")

    regular_score_dv = DataValidation(type="decimal", operator="between", formula1="0", formula2="100", allow_blank=True)
    ws.add_data_validation(regular_score_dv)
    regular_score_dv.add(f"D{first_data_row}:D{last_data_row}")

    warning_fill = PatternFill("solid", fgColor="FDE2E2")
    for offset in range(max_questions):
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


def _rebuild_derived_sheets(wb, max_students: int, max_questions: int, max_types: int):
    analysis_index = wb.sheetnames.index("数据分析") if "数据分析" in wb.sheetnames else len(wb.sheetnames)
    if "数据分析" in wb.sheetnames:
        wb.remove(wb["数据分析"])
    analysis = wb.create_sheet("数据分析", analysis_index)
    _build_analysis_sheet(analysis, questions=[], max_students=max_students, max_question_slots=max_questions, max_type_slots=max_types)

    knowledge_index = wb.sheetnames.index("知识点分析") if "知识点分析" in wb.sheetnames else len(wb.sheetnames)
    if "知识点分析" in wb.sheetnames:
        wb.remove(wb["知识点分析"])
    knowledge = wb.create_sheet("知识点分析", knowledge_index)
    _build_knowledge_sheet(knowledge, questions=[], knowledge_points=[], max_students=max_students, max_question_slots=max_questions)

    chart_index = wb.sheetnames.index("图表输出") if "图表输出" in wb.sheetnames else len(wb.sheetnames)
    if "图表输出" in wb.sheetnames:
        wb.remove(wb["图表输出"])
    chart = wb.create_sheet("图表输出", chart_index)
    knowledge_count = _count_knowledge_rows(wb["知识点分析"]) if "知识点分析" in wb.sheetnames else 0
    dummy_knowledge = [object() for _ in range(knowledge_count)]
    _build_chart_sheet(chart, questions=[], knowledge_points=dummy_knowledge, max_question_slots=max_questions, max_type_slots=max_types)


def _count_knowledge_rows(ws) -> int:
    count = 0
    for row in range(5, ws.max_row + 1):
        if ws.cell(row, 1).value not in (None, "", "尚未配置"):
            count += 1
    return count


def _count_active_types(ws) -> int:
    count = 0
    for row in range(12, 12 + DEFAULT_MAX_TYPES):
        if ws.cell(row, 1).value not in (None, ""):
            count += 1
    return count


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("用法: python repair_existing_template.py <xlsx文件路径>")
        return 2
    repaired = repair_workbook(argv[1])
    print(repaired)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
