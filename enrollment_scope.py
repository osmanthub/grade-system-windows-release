"""Explicit enrollment selection, independent from the selected teaching classes."""
from copy import deepcopy
from class_scope import identity, text

LABELS={'all':'全部学生（含重修）','regular':'正常修读学生','retake':'仅重修学生'}

def enrollment(value):
    value=text(value)
    if value in ('','正常','正常修读','初修','否','0'):return '正常'
    if value in ('重修','是','1'):return '重修'
    raise ValueError('修读性质应为“正常”或“重修”，请核对学生信息。')

def has_retakes(config):
    return any(enrollment(s.get('enrollment'))=='重修' for s in config.get('students') or [])

def select_students(config):
    result=deepcopy(config)
    scope=config.get('enrollment_scope') or 'regular'
    if scope not in LABELS:raise ValueError('请选择有效的修读统计范围。')
    rows=config.get('students') or []
    roster=[];ids=set()
    for row in rows:
        sid,name=text(row.get('student_id')),text(row.get('name'))
        kind=enrollment(row.get('enrollment'))
        if not (sid or name):
            if any(text(row.get(k)) for k in ('gender','usual')) or any(text(v) for v in row.get('scores') or []):
                raise ValueError('存在已有成绩而无姓名或学号的学生行，请核对后再统计。')
            continue
        if sid and identity(sid) in ids:raise ValueError('学生学号重复，请先核对名单。')
        if sid:ids.add(identity(sid))
        roster.append(row)
    selected=[s for s in roster if scope=='all' or (enrollment(s.get('enrollment'))=='重修')==(scope=='retake')]
    total=len(roster);retakes=sum(enrollment(s.get('enrollment'))=='重修' for s in roster)
    result['_enrollment_counts']=dict(total=total,regular=total-retakes,retake=retakes,selected=len(selected),scope=scope,label=LABELS[scope])
    result['_enrollment_class_counts']={name:sum(text(s.get('class_name'))==name for s in roster) for name in config.get('class_names') or []}
    result['_enrollment_notice']=f'修读统计范围为{LABELS[scope]}。原名单 {total} 人，其中重修 {retakes} 人，本次范围 {len(selected)} 人。' if retakes or scope=='retake' else ''
    result['students']=selected
    result['student_count']=len(selected)
    return result

def workbook_enrollment(workbook,config):
    """Normal students feed formula sheets; preserve retake inputs separately."""
    if not has_retakes(config):return
    from copy import copy
    from openpyxl.utils import get_column_letter
    ws=workbook['成绩录入'];col=ws.max_column+1
    ws.cell(4,col,'名单序号');ws.cell(4,col+1,'修读性质')
    for j in (col,col+1):ws.cell(4,j)._style=copy(ws.cell(4,4)._style)
    qs=sum(int(t['count']) for t in config['question_types'])
    sheet=workbook.create_sheet('重修成绩（不计统计）')
    sheet.append(['重修学生本次成绩，仅保存原始成绩，不进入课程统计与达成度。'])
    sheet.append(['名单序号','学号','姓名','性别','平时成绩','修读性质','教学班']+[f'Q{i}' for i in range(1,qs+1)])
    normalrow=5
    for order,row in enumerate(config.get('students') or [],1):
        if not (text(row.get('student_id')) or text(row.get('name'))):continue
        if enrollment(row.get('enrollment'))=='正常':
            ws.cell(normalrow,col,order);ws.cell(normalrow,col+1,'正常')
            normalrow+=1
        else:
            sheet.append([order,text(row.get('student_id')),text(row.get('name')),text(row.get('gender')),text(row.get('usual')),'重修',text(row.get('class_name'))]+[text(v) for v in row.get('scores') or []])
    for row in sheet.iter_rows(min_row=3):
        for cell in row:
            if isinstance(cell.value,str):cell.data_type='s'
    sheet.freeze_panes='E3';sheet.auto_filter.ref=f'A2:{get_column_letter(7+qs)}{sheet.max_row}'
    for i in range(1,8+qs):sheet.column_dimensions[get_column_letter(i)].width=20 if i in (2,3,7) else 12
    ws.column_dimensions[get_column_letter(col)].width=12;ws.column_dimensions[get_column_letter(col+1)].width=12
    ws.print_area=f'A1:{get_column_letter(col+1)}{ws.max_row}'
    note=workbook.create_sheet('修读统计说明')
    note.append(['成绩录入表及统计公式仅包含正常修读学生。重修学生保存在“重修成绩（不计统计）”工作表。'])
    note.append(['在重修工作表修改本次成绩后，使用 App 的 Excel 同步功能可恢复全部名单及修读性质。'])
    note.column_dimensions['A'].width=105
