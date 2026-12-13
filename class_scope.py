"""Validate explicit class scope without reading any other saved course."""
from copy import deepcopy
from decimal import Decimal, InvalidOperation
import unicodedata

MARKER = "GRADE_SYSTEM_ALL_CLASSES_V1"
SHEET = "班级对照（合并只读）"


def text(value):
    return "" if value is None else str(value).strip()


def identity(value):
    return unicodedata.normalize("NFKC", text(value)).casefold()


def is_merged(config):
    return config.get("class_scope") == "all"


def prepare_config(config):
    """Copy and validate only the explicitly supplied roster and class list."""
    result=deepcopy(config)
    merged=is_merged(config)
    current=text(config.get("class_name"))
    if not merged:
        if config.get("class_scope") not in (None,"","single"):
            raise ValueError("班级范围无法识别，请重新选择单班或合并班级。")
        extra=config.get("class_names") or []
        if len(extra)>1 or (extra and text(extra[0])!=current):
            raise ValueError("单班输出包含其他班级标识，请重新选择。")
        for student in config.get("students") or []:
            member=text(student.get("class_name"))
            if member and member!=current:
                raise ValueError("单班输出包含其他班级的学生，已停止生成。")
        return result
    names=[text(value) for value in config.get("class_names") or []]
    if not names or any(not name for name in names):
        raise ValueError("合并输出须明确列出所选班级，班级名称不能为空。")
    if len(set(map(identity,names)))!=len(names):
        raise ValueError("合并班级存在同名班，请先区分班级名称。")
    groups={name:[] for name in names}
    ids=set()
    for index,student in enumerate(config.get("students") or [],1):
        row=deepcopy(student)
        sid,name=text(row.get("student_id")),text(row.get("name"))
        member=text(row.get("class_name"))
        if not (sid or name):
            if any(text(row.get(key)) for key in ("gender","usual")) or any(text(v) for v in row.get("scores") or []):
                raise ValueError(f"合并名单第 {index} 行已有成绩或信息，请先填写学号或姓名。")
            # Fully blank reserved rows do not contribute to any denominator.
            continue
        if member not in groups:
            raise ValueError(f"合并名单第 {index} 行的班级未在所选范围内。")
        if sid and identity(sid) in ids:
            raise ValueError(f"合并名单第 {index} 行学号重复，请核对跨班名单。")
        if sid:ids.add(identity(sid))
        row.update(student_id=sid,name=name,class_name=member)
        groups[member].append(row)
    empty=[name for name,rows in groups.items() if not rows]
    if empty:
        raise ValueError("所选班级没有有效学生名单，请先录入名单或切回当前班。")
    result["class_names"]=names
    result["class_name"]=current or "合并（"+"、".join(names)+"）"
    result["students"]=[row for name in names for row in groups[name]]
    result["student_count"]=len(result["students"])
    return result


def valid_number(value,maximum):
    try:
        number=Decimal(text(value))
        return number.is_finite() and 0<=number<=Decimal(str(maximum))
    except (InvalidOperation,ValueError,TypeError):
        return False


def complete_exam(student,fulls):
    marks=student.get("scores") or []
    return bool(fulls) and len(marks)==len(fulls) and all(valid_number(v,m) for v,m in zip(marks,fulls))


def class_counts(config,fulls):
    if not is_merged(config):return []
    if not valid_number(config.get("usual_weight",.3),1):
        raise ValueError("平时成绩权重应为 0 至 1 之间的数。")
    alpha=Decimal(str(config.get("usual_weight",.3)))
    result=[]
    for name in config["class_names"]:
        members=[s for s in config["students"] if s["class_name"]==name]
        exam=sum(complete_exam(s,fulls) for s in members)
        attained=sum(complete_exam(s,fulls) and (alpha==0 or valid_number(s.get("usual"),100)) for s in members)
        result.append(dict(class_name=name,roster=len(members),complete=exam,contributing=exam,attainment_contributing=attained))
    return result


def require_complete(config,fulls):
    if not is_merged(config):return
    counts=class_counts(config,fulls)
    if any(row["attainment_contributing"]!=row["roster"] for row in counts):
        raise ValueError("合并输出仍有期末漏录、无效成绩或有权重的平时成绩未录全，请逐班补齐后生成正式文件。")


def add_class_sheet(workbook,config,fulls,first_data_row=5):
    if not is_merged(config):return
    from openpyxl.styles import Font,Alignment
    ws=workbook.create_sheet(SHEET)
    ws.append([MARKER,"合并工作簿，仅供统计审核，不能同步回单班。"])
    ws.append(["课程",text(config.get("course_name")),"范围",text(config.get("class_name"))])
    ws.append(["班级","名单人数","期末录全人数","期末统计人数","达成度有效人数"])
    for c in class_counts(config,fulls):
        ws.append([c[k] for k in ("class_name","roster","complete","contributing","attainment_contributing")])
    ws.append([])
    ws.append(["成绩明细行号","班级","学号","姓名"])
    for i,s in enumerate(config["students"],first_data_row):
        ws.append([i,s["class_name"],text(s.get("student_id")),text(s.get("name"))])
    for row in ws:
        for cell in row:
            if isinstance(cell.value,str):cell.data_type="s"
            cell.font=Font(name="宋体",size=10,bold=cell.row in (1,3))
            cell.alignment=Alignment(vertical="center",wrap_text=True)
    for key,width in {"A":24,"B":35,"C":24,"D":24,"E":20}.items():ws.column_dimensions[key].width=width
    ws.freeze_panes="B4"
    ws.sheet_view.showGridLines=False
    ws.sheet_properties.pageSetUpPr.fitToPage=True
    ws.page_setup.fitToWidth=1
    ws.print_options.horizontalCentered=True
