"""Export a standalone, static grade sheet from the current course draft."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import NamedTemporaryFile
import os

from enrollment_scope import has_retakes, enrollment
from class_scope import prepare_config, is_merged, require_complete, add_class_sheet
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.page import PageMargins


def _text(value):
    return "" if value is None else str(value).strip()


def _number(value, label, maximum=None, optional=False):
    raw = _text(value)
    if optional and not raw:
        return None
    try:
        result = Decimal(raw)
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label}需要填写有效数字。") from None
    if not result.is_finite() or result < 0 or (maximum is not None and result > maximum):
        raise ValueError(f"{label}超出有效范围，请核对。")
    return result


def _cell(ws, row, column, value):
    cell = ws.cell(row, column)
    if isinstance(value, str):
        cell.value = value
        cell.data_type = "s"
    elif value is not None:
        cell.value = float(value) if isinstance(value, Decimal) else value
    return cell


def generate(config, questions):
    """Return an independent .xlsx path, preserving missing scores as blanks."""
    config=prepare_config(config)
    merged=is_merged(config)
    retakes=has_retakes(config)
    require_complete(config,[q.max_score for q in questions])
    output = Path(config.get("score_output_path", "")).expanduser()
    if not output.is_absolute() or output.suffix.lower() != ".xlsx":
        raise ValueError("请选择 Excel 格式成绩单的完整保存位置。")
    if not questions:
        raise ValueError("请先配置期末试题。")
    if len({q.qid for q in questions}) != len(questions):
        raise ValueError("试题编号重复，请先核对。")
    fulls = [_number(q.max_score, f"{q.qid} 满分") for q in questions]
    if any(value == 0 for value in fulls):
        raise ValueError("每道试题的满分应大于零。")
    alpha = _number(config.get("usual_weight", 0.3), "平时成绩权重", 1)
    beta = _number(config.get("final_weight", 0.7), "期末成绩权重", 1)
    if alpha + beta != 1:
        raise ValueError("平时成绩权重与期末成绩权重之和应为 1。")
    records = []
    seen = set()
    for index, student in enumerate(config.get("students") or [], 1):
        sid, name, gender = [_text(student.get(key)) for key in ("student_id", "name", "gender")]
        raw_scores = list(student.get("scores") or [])
        usual_raw = student.get("usual")
        if not (sid or name):
            if gender or _text(usual_raw) or any(_text(value) for value in raw_scores):
                raise ValueError(f"第 {index} 行已有信息，请先填写学号或姓名。")
            continue
        if sid and sid in seen:
            raise ValueError(f"第 {index} 行学号重复，请核对学生名单。")
        if sid:
            seen.add(sid)
        if any(_text(value) for value in raw_scores[len(questions):]):
            raise ValueError(f"第 {index} 行有多余成绩列，请核对试题数量。")
        usual = _number(usual_raw, f"第 {index} 行平时成绩", 100, optional=True)
        scores = [
            _number(raw_scores[j] if j < len(raw_scores) else None,
                    f"第 {index} 行 {question.qid} 得分", fulls[j], optional=True)
            for j, question in enumerate(questions)
        ]
        final = sum(scores, Decimal(0)) if all(value is not None for value in scores) else None
        total = None
        if (alpha == 0 or usual is not None) and (beta == 0 or final is not None):
            total = alpha * (usual or Decimal(0)) + beta * (final or Decimal(0))
        records.append([len(records) + 1, sid, name, gender, usual, final, total] + scores + ([student["class_name"]] if merged else [])+([enrollment(student.get("enrollment"))] if retakes else []))
    if not records:
        raise ValueError("请先录入学生名单。")

    workbook = Workbook()
    ws = workbook.active
    ws.title = "学生成绩单"
    width = 7 + len(questions) + int(merged)+int(retakes)
    last_column = get_column_letter(width)
    metadata = [
        f"{_text(config.get('course_name')) or '未命名课程'} 学生成绩单",
        f"班级  {_text(config.get('class_name')) or '待填写'}    学期  {_text(config.get('term')) or '待填写'}    学生人数  {len(records)}",
        f"成绩权重    平时 {format((alpha * 100).normalize(), 'f')}%    期末 {format((beta * 100).normalize(), 'f')}%    总评 = 平时 × {format(alpha.normalize(), 'f')} + 期末 × {format(beta.normalize(), 'f')}",
        "空白表示尚未录入，零分按 0 显示。成绩单供查阅归档，修改成绩请回到 App 或完整成绩工作簿。",
    ]
    for row, text in enumerate(metadata, 1):
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=width)
        cell = _cell(ws, row, 1, text)
        cell.font = Font(name="宋体", size=18 if row == 1 else 10, bold=row == 1, color="000000")
        cell.alignment = Alignment(horizontal="center" if row == 1 else "left", vertical="center", wrap_text=True)
        ws.row_dimensions[row].height = 30 if row == 1 else 23
    headers = ["序号", "学号", "姓名", "性别", "平时", "期末", "总评"] + [q.qid for q in questions] + (["班级"] if merged else []) + (["修读性质"] if retakes else [])
    full_row = ["满分", "", "", "", Decimal(100), sum(fulls), alpha * 100 + beta * sum(fulls)] + fulls + ([""] if merged else []) + ([""] if retakes else [])
    thin = Side(style="thin", color="000000")
    hair = Side(style="hair", color="000000")
    for row, values in enumerate([headers, full_row] + records, 5):
        for column, value in enumerate(values, 1):
            cell = _cell(ws, row, column, value)
            cell.font = Font(name="宋体", size=10, bold=row <= 6 or column == 7, color="000000")
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = Border(bottom=thin if row <= 6 else hair)
            if column >= 5:
                cell.number_format = "General"
            elif column in (2, 3, 4):
                cell.number_format = "@"
        ws.row_dimensions[row].height = 23 if row <= 6 else 21
    for column in range(1, width + 1):
        ws.column_dimensions[get_column_letter(column)].width = {1: 7, 2: 19, 3: 13, 4: 8}.get(column, 10 if column <= 7 else 8)
    if merged:
        ws.column_dimensions[last_column].width=22
        add_class_sheet(workbook,config,fulls,first_data_row=7)
    ws.freeze_panes = "E7"
    ws.print_title_rows = "1:6"
    ws.print_options.horizontalCentered = True
    ws.print_area = f"A1:{last_column}{ws.max_row}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins = PageMargins(left=0.25, right=0.25, top=0.35, bottom=0.4, header=0.15, footer=0.15)
    ws.oddFooter.center.text = "第 &P 页 / 共 &N 页"
    ws.oddFooter.right.text = "供教学审核使用"
    ws.sheet_view.showGridLines = False

    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, suffix=".xlsx", delete=False) as handle:
        temporary = Path(handle.name)
    try:
        workbook.save(temporary)
        os.replace(temporary, output)
    finally:
        workbook.close()
        temporary.unlink(missing_ok=True)
    return {"ok": True, "xlsx_path": str(output), "student_count": len(records)}
