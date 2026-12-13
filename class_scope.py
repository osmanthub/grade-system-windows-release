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


def plan_combined_import(text, rosters, question_ids):
    """Plan a clipboard import into explicit class rosters, without mutating them.

    Headered rows may contain only a student ID and score columns. Without a
    class column an ID must already identify exactly one student in the supplied
    rosters. New students require an explicit, known class. Existing empty score
    cells in the pasted content never clear recorded scores.
    """
    import re
    from student_import_plan import (
        HEADER_ALIASES, parse_clipboard_table, _normalized_header,
        _headerless_mapping, _question_index, normalize_enrollment,
    )
    clean=lambda value: "" if value is None else str(value).strip()
    table=parse_clipboard_table(text)
    if not isinstance(rosters,list) or not rosters:
        raise ValueError("请先建立并选择班级，再导入合班名单或成绩。")
    qids=[str(q).strip().upper() for q in question_ids]
    if len(set(qids))!=len(qids) or any(not re.fullmatch(r"Q[1-9]\d*",q) for q in qids):
        raise ValueError("试题编号无效或重复，请先核对题型设置。")
    result=deepcopy(rosters)
    classes,existing,roster_ids={},{},set()
    for group_index,group in enumerate(result):
        name=clean(group.get('class_name'))
        key=identity(name)
        if not name or key in classes:
            raise ValueError("班级名称为空或重复，请先区分班级后导入。")
        classes[key]=group_index
        roster_id=clean(group.get('id'))
        if roster_id and roster_id in roster_ids:
            raise ValueError("班级标识重复，请先核对班级设置。")
        if roster_id:roster_ids.add(roster_id)
        students=group.get('students')
        if students is None:
            students=[]
            group['students']=students
        if not isinstance(students,list):
            raise ValueError(f"“{name}”的学生名单格式无效。")
        for index,student in enumerate(students):
            if not isinstance(student,dict):
                raise ValueError(f"“{name}”第 {index+1} 行学生资料无效。")
            student['enrollment']=normalize_enrollment(student.get('enrollment'),default='正常')
            sid=clean(student.get('student_id'))
            if not sid:continue
            sid_key=identity(sid)
            if sid_key in existing:
                other_index,_=existing[sid_key]
                other_name=clean(result[other_index].get('class_name'))
                raise ValueError(f"现有名单学号 {sid} 重复，涉及“{other_name}”和“{name}”，请先核对。")
            existing[sid_key]=(group_index,index)

    class_aliases={'班级','教学班','班级名称','class','classname','class_name'}
    mapping={'questions':{}}
    recognized=0
    for index,raw in enumerate(table[0]):
        header=_normalized_header(unicodedata.normalize('NFKC',raw))
        alias='class_name' if header in class_aliases else HEADER_ALIASES.get(header)
        if alias:
            if alias in mapping:
                raise ValueError(f"导入表头重复填写了“{raw}”列，请保留一列。")
            mapping[alias]=index
            recognized+=1
            continue
        question=_question_index(header,qids)
        if question is not None:
            if question in mapping['questions']:
                raise ValueError(f"导入表头的 {qids[question]} 重复，请先核对。")
            mapping['questions'][question]=index
            recognized+=1
        elif re.match(r'^q\s*\d+(?:\b|\D)',header,re.I):
            raise ValueError(f"导入表头“{raw}”不在当前试卷题号范围内。")
    has_header=recognized>0
    if not has_header:
        mapping=_headerless_mapping(table[0],qids,None)
    if 'student_id' not in mapping:
        raise ValueError("导入内容缺少“学号”列。请补学号，以免同名学生被错误匹配。")
    rows=table[1:] if has_header else table
    summary={'matched':0,'new':0,'skipped':0}
    preview=[]
    seen=set()

    def value(row,key):
        column=mapping.get(key)
        return clean(row[column]) if column is not None and column<len(row) else ''

    def truly_blank(student):
        return not any(clean(student.get(key)) for key in ('student_id','name','gender','usual')) and not any(clean(v) for v in student.get('scores') or []) and student.get('enrollment','正常')=='正常'

    for source_row,row in enumerate(rows,start=2 if has_header else 1):
        sid,name,gender,usual=(value(row,key) for key in ('student_id','name','gender','usual'))
        explicit_class=value(row,'class_name')
        if explicit_class and identity(explicit_class) not in classes:
            raise ValueError(f"导入第 {source_row} 行的班级“{explicit_class}”不存在，请先建立该班或修正班名。")
        enrollment=normalize_enrollment(value(row,'enrollment'))
        scores={i:clean(row[col]) if col<len(row) else '' for i,col in mapping['questions'].items()}
        # A pure empty/headerless spacer may be ignored. A populated unidentified
        # row must not be silently assigned to a class or overwrite an empty slot.
        if not sid:
            if name or gender or usual or enrollment or any(scores.values()):
                raise ValueError(f"导入第 {source_row} 行缺少学号，请补全后再导入。")
            summary['skipped']+=1
            if len(preview)<8:
                preview.append(f"第 {source_row} 行　{explicit_class or '未填写班级'}　跳过空白记录")
            continue
        sid_key=identity(sid)
        if sid_key in seen:
            raise ValueError(f"导入内容学号 {sid} 重复，请核对是否在多个班出现。")
        seen.add(sid_key)
        group_index=None
        if explicit_class:
            group_index=classes.get(identity(explicit_class))
            if group_index is None:
                raise ValueError(f"导入第 {source_row} 行的班级“{explicit_class}”不存在，请先建立该班或修正班名。")
        location=existing.get(sid_key)
        if location:
            known_group,row_index=location
            known_name=clean(result[known_group]['class_name'])
            if group_index is not None and group_index!=known_group:
                raise ValueError(f"学号 {sid} 已属于“{known_name}”，导入却标为“{explicit_class}”，请核对同号异班。")
            group_index=known_group
            student=result[group_index]['students'][row_index]
            old_name=clean(student.get('name'))
            if name and old_name and identity(name)!=identity(old_name):
                raise ValueError(f"学号 {sid} 的姓名与“{known_name}”原名单不一致，请先核对姓名。")
            status='匹配更新'
            summary['matched']+=1
        else:
            if group_index is None:
                raise ValueError(f"学号 {sid} 尚不在现有名单，无法确定班级。请增加“班级”列后导入。")
            group=result[group_index]
            blank=next((index for index,s in enumerate(group['students']) if truly_blank(s)),None)
            if blank is None:
                student={'student_id':'','name':'','gender':'','usual':'','scores':['']*len(qids),'enrollment':'正常'}
                group['students'].append(student)
                blank=len(group['students'])-1
            else:
                student=group['students'][blank]
            student['student_id']=sid
            existing[sid_key]=(group_index,blank)
            status='新增'
            summary['new']+=1
        for key,entry in [('name',name),('gender',gender),('usual',usual),('enrollment',enrollment)]:
            if entry:student[key]=entry
        saved=list(student.get('scores') or [])
        # Existing excess columns are retained for the teacher to resolve rather
        # than being truncated by a roster update.
        saved.extend(['']*max(0,len(qids)-len(saved)))
        for index,entry in scores.items():
            if entry:saved[index]=entry
        student['scores']=saved
        if 'class_name' in student:student['class_name']=result[group_index]['class_name']
        if len(preview)<8:
            preview.append(f"{result[group_index]['class_name']}　{status}　{sid}　{clean(student.get('name'))}　{student.get('enrollment','正常')}")
    if not (summary['matched'] or summary['new']):
        raise ValueError("没有可导入的有效学号。请核对所复制的学生信息。")
    return {'rosters':result,'summary':summary,'preview':preview}
