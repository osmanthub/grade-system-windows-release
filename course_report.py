"""Build an independent Word report from the current Mac course, without an Excel round trip."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal as Dec, InvalidOperation
from pathlib import Path
from tempfile import NamedTemporaryFile
import os
import re

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT as WA, WD_CELL_VERTICAL_ALIGNMENT as VA, WD_ROW_HEIGHT_RULE as RH
from docx.enum.text import WD_TAB_ALIGNMENT as TA, WD_ALIGN_PARAGRAPH as PA
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, Mm, RGBColor

from enrollment_scope import select_students, enrollment
from class_scope import prepare_config, is_merged

from generate_course_attainment_report import m_math, m_text, m_frac, m_sum, m_sub

TEACHER_FIELDS = (
    ('loss_analysis', '失分原因'), ('reflection','教学反思'), ('improvement','改进措施'),
    ('follow_up','后续检验'), ('review','教师复核意见'),
)

def clean(value):
    return '' if value is None else str(value).strip()

def number(value, label, upper=None):
    if not clean(value):
        raise ValueError(f'{label}尚未填写，空白不能按零分处理。')
    try:
        x=Dec(clean(value))
    except InvalidOperation:
        raise ValueError(f'{label}需要填写数字。') from None
    if not x.is_finite() or x<0 or (upper is not None and x>upper):
        raise ValueError(f'{label}超出有效范围，请核对。')
    return x

def num(value):
    return format(Dec(str(value)).normalize(),'f')

def pct(value):
    return num(round(100*value, 4))+'%'

def percent(value):
    return f'{value:.2%}'

def qlist(items):
    return '、'.join('Q'+str(q['num']) for q in items)

def records_for_report(config, questions, usual_weight):
    students=[]
    ids=set()
    for i,student in enumerate(config.get('students',[]),1):
        sid=clean(student.get('student_id'))
        name=clean(student.get('name'))
        scores=list(student.get('scores') or [])
        usual=clean(student.get('usual'))
        if not (sid or name):
            if clean(student.get('gender')) or usual or any(clean(score) for score in scores):
                raise ValueError(f'第 {i} 行已有成绩，请先填写姓名或学号。')
            continue
        if sid and sid in ids:
            raise ValueError(f'第 {i} 行学号重复，请核对学生名单。')
        ids.add(sid)
        if len(scores)>len(questions) and any(clean(score) for score in scores[len(questions):]):
            raise ValueError(f'第 {i} 行成绩列数多于试题数量。')
        marks=[number(scores[j] if j<len(scores) else None,f'第 {i} 行 Q{j+1} 得分',q['full']) for j,q in enumerate(questions)]
        u=number(usual,f'第 {i} 行平时成绩',100) if usual or usual_weight else None
        students.append(dict(student_id=sid,name=name,gender=clean(student.get('gender')),usual=u,scores=marks,class_name=clean(student.get('class_name')),enrollment=enrollment(student.get('enrollment'))))
    if not students:
        raise ValueError('请先录入学生及成绩。')
    return students

@dataclass
class Report:
    config: dict
    info: dict
    students: list
    questions: list
    knowledge: dict
    groups: list
    usual_weight: Dec
    final_weight: Dec
    threshold: Dec
    usual_sum: Dec
    full: Dec
    attainment: Dec

def analyze(config,questions,knowledge,targets):
    config=select_students(dict(prepare_config(config),enrollment_scope="regular"))
    info={k:clean(v) for k,v in (config.get('report_info') or {}).items()}
    cut=number(info.get('threshold','0.650'),'达成标准',1)
    A=number(config.get('usual_weight',0.3),'平时权重',1)
    B=number(config.get('final_weight',0.7),'期末权重',1)
    if A+B != 1:raise ValueError('平时权重与期末权重之和应为 1。')
    if not targets:raise ValueError('请先在“题型与目标”设置课程目标和对应题号。')
    if len({t.name for t in targets})!=len(targets):raise ValueError('课程目标名称重复，请先核对。')
    owners={}
    for i,t in enumerate(targets,1):
        for key in t.question_ids:
            if key in owners:raise ValueError(f'{key} 同时对应多个目标，不能重复计分。请按评分点拆分后再生成报告。')
            owners[key]=i
    qs=[]
    for i,q in enumerate(questions,1):
        if q.qid not in owners:raise ValueError(f'{q.qid} 尚未对应课程目标。请在“题型与目标”补全题号。')
        full=number(q.max_score,f'{q.qid} 满分')
        if not full:raise ValueError(f'{q.qid} 满分应大于零。')
        qs.append(dict(num=i,kind=q.question_type,full=full,g=owners[q.qid]))
    records=records_for_report(config,qs,A)
    n=len(records)
    total=sum((r['usual'] or Dec(0) for r in records),Dec(0))
    for j,q in enumerate(qs):
        q['total']=sum(r['scores'][j] for r in records)
    M=sum(q['full'] for q in qs)
    groups=[]
    for i,t in enumerate(targets,1):
        items=[q for q in qs if q['g']==i]
        m=sum(q['full'] for q in items)
        score=sum(q['total'] for q in items)
        rate=score/(n*m)
        # Combine before division to avoid misclassifying an exact threshold.
        attainment=(A*total*m+B*score*100)/(100*n*m)
        caption=re.sub(r'^\s*(?:课程)?目标\s*'+str(i)+r'\s*[-—：:、.]\s*','',t.name)
        groups.append((i,caption,m,score/n,rate,m/M,attainment))
    # Complete, disjoint question sets and value-based weights give this exact equivalent.
    combined=(A*total*M+B*sum(q['total'] for q in qs)*100)/(100*n*M)
    return Report(config,info,records,qs,knowledge,groups,A,B,cut,total,M,combined)

def generate(config, questions, knowledge, targets):
    output=Path(config['report_output_path']).expanduser()
    if output.suffix.lower()!='.docx' or not output.is_absolute():
        raise ValueError('请选择 Word 格式的报告保存位置。')
    report=analyze(config,questions,knowledge,targets)
    document=render(report)
    output.parent.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile(dir=output.parent,suffix='.docx',delete=False) as f:
        temporary=Path(f.name)
    try:
        document.save(temporary)
        os.replace(temporary,output)
    finally:
        temporary.unlink(missing_ok=True)
    return dict(ok=True,docx_path=str(output),valid_students=len(report.students),goal_count=len(report.groups),question_count=len(questions),course_attainment=float(report.attainment))

SONG='Songti SC'; HEI='PingFang SC'; TNR='Times New Roman'; SANS='Arial'

def el(tag,**kw):
    e=OxmlElement('w:'+tag)
    for k,v in kw.items(): e.set(qn('w:'+k),str(v))
    return e
def run(p,s,size=11,bold=False,font=SONG,latin=TNR,space=0):
    r=p.add_run(str(s));r.font.name=latin;r.font.size=Pt(size);r.bold=bold;r.font.color.rgb=RGBColor.from_string('000000')
    pr=r._r.get_or_add_rPr();pr.rFonts.set(qn('w:eastAsia'),font)
    if space:pr.append(el('spacing',val=int(space*20)))
    pr.append(el('lang',val='en-US',eastAsia='zh-CN'))
    return r
def fmt(p,h=18,bef=0,aft=0,align='l'):
    p.alignment={'l':PA.LEFT,'c':PA.CENTER,'r':PA.RIGHT}[align]; f=p.paragraph_format
    f.space_before=Pt(bef);f.space_after=Pt(aft);f.line_spacing=Pt(h);f.widow_control=True
    p._p.get_or_add_pPr().append(el('snapToGrid',val='0'))
    return p
def border(p,side='bottom',sz=5,gap=3):
    b=el('pBdr');b.append(el(side,val='single',sz=sz,space=gap,color='000000'));p._p.get_or_add_pPr().append(b)
def field(p,code):
    r=run(p,'',10,False,HEI,SANS)
    r._r.append(el('fldChar',fldCharType='begin'))
    item=el('instrText');item.set(qn('xml:space'),'preserve');item.text=' '+code+' ';r._r.append(item)
    r._r.append(el('fldChar',fldCharType='separate'));t=el('t');t.text='1' if code=='PAGE' else '7';r._r.append(t);r._r.append(el('fldChar',fldCharType='end'))
def setrow(t,i,values,aligns,ht,sz=11,head=False,heavy=(),line=0,face=None):
    row=t.rows[i];row.height=Pt(ht);row.height_rule=RH.AT_LEAST
    if head:row._tr.get_or_add_trPr().append(el('tblHeader'))
    for j,(c,v,align) in enumerate(zip(row.cells,values,aligns)):
        p=fmt(c.paragraphs[0],max(sz+4,14),align=align)
        run(p,v,sz,head or j in heavy,face or (HEI if head else SONG),SANS if head else TNR)
        if line:
            b=el('tcBorders');b.append(el('bottom',val='single',sz=line,color='000000'));c._tc.get_or_add_tcPr().append(b)
def sub(b,idx='g'):return m_sub([m_text(b)],[m_text(idx)])
def frac(x,y):
    def pack(v):return [m_text(v)] if isinstance(v,str) else v
    return m_frac(pack(x),pack(y))

def cover_ornament():
    """Draw one small, data-independent line ornament without a graphics runtime."""
    from io import BytesIO
    from math import cos, sin, pi
    import struct
    import zlib

    # A family of ellipses, rendered in 1-bit black at about 900 dpi.
    width, height = 2688, 1152
    stride = 1 + width // 8
    scanlines = bytearray(height * stride)
    circle = [(cos(i*pi/1024), sin(i*pi/1024)) for i in range(2048)]
    for k in range(25):
        u = (k - 12) / 12
        theta = u * 1.14
        a, b = 510, 189
        x0, y0 = width / 2 + u * 940, height / 2
        dx = a * cos(theta)
        dy = a * sin(theta)
        ex = -b * sin(theta)
        ey = b * cos(theta)
        for c,s in circle:
            x = round(x0 + dx*c + ex*s)
            y = round(y0 + dy*c + ey*s)
            for row in range(y-2, y+3):
                offset = row * stride + 1
                for col in range(x-2,x+3):
                    scanlines[offset + col//8] |= 0x80 >> (col % 8)

    def chunk(kind, payload):
        return struct.pack('>I',len(payload)) + kind + payload + struct.pack('>I',zlib.crc32(kind+payload))
    head=struct.pack('>IIBBBBB',width,height,1,3,0,0,0)
    return BytesIO(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',head)+chunk(b'PLTE',b'\xff\xff\xff\0\0\0')+
                   chunk(b'IDAT',zlib.compress(scanlines,9))+chunk(b'IEND',b''))


def render(report):
    doc=Document()
    WIDTH=166
    config=report.config
    info=report.info
    merged=is_merged(config)
    records=report.students
    n=len(records)
    qs=report.questions
    groups=report.groups
    K=len(groups)
    A,B=report.usual_weight,report.final_weight
    M=report.full
    F=sum(q['total'] for q in qs)/n
    U=report.usual_sum/n
    D=report.attainment
    cut=report.threshold
    cut_label=f'{cut:.3f}' if cut==round(cut,3) else num(cut)
    finals=[sum(s['scores']) for s in records]
    totals=[A*(s['usual'] or 0)+B*exam for s,exam in zip(records,finals)]
    max_total=100*A+M*B
    full_usual=all(r['usual'] is not None for r in records)
    course=clean(config.get('course_name')) or '未命名课程'
    cohort=clean(config.get('class_name')) or '未填写班级'
    term=clean(config.get('term')) or '未填写学期'
    def entered(key):
        return info.get(key) or '待填写'
    def rate_of(q):
        return q['total']/(n*q['full'])
    def grp_total(i):
        return sum(q['total'] for q in qs if q['g']==i)
    def lowest(questions):
        minimum=min(rate_of(q) for q in questions)
        return [q for q in questions if rate_of(q)==minimum]
    def tab(p):
        p.paragraph_format.tab_stops.add_tab_stop(Mm(WIDTH-.25),TA.RIGHT)
    def start():
        sec=doc.sections[0];sec.page_width=Mm(210);sec.page_height=Mm(297)
        sec.left_margin=sec.right_margin=Mm(22);sec.top_margin=Mm(24);sec.bottom_margin=Mm(22)
        sec.header_distance=Mm(12);sec.footer_distance=Mm(12)
        for e in sec._sectPr.xpath('w:docGrid'):sec._sectPr.remove(e)
        for style in ['Normal','Heading 1','Heading 2','Title']:
            st=doc.styles[style];st.font.name=TNR;st.font.color.rgb=RGBColor(0,0,0);st.font.size=Pt(11)
            pr=st.element.get_or_add_rPr()
            for attr in list(pr.rFonts.attrib):
                if 'theme' in attr.lower(): del pr.rFonts.attrib[attr]
            pr.rFonts.set(qn('w:eastAsia'),SONG)
            for e in st.element.xpath('w:pPr/w:pBdr'):e.getparent().remove(e)
        props=doc.core_properties;props.title='课程目标达成度分析报告';props.subject=course+'课程考核档案';props.author='';props.last_modified_by='';props.comments=''
        cover()
        sec=doc.add_section(WD_SECTION.NEW_PAGE)
        fmt(doc.paragraphs[-1],1)
        sec.header.is_linked_to_previous=False
        sec.footer.is_linked_to_previous=False
        sec._sectPr.insert_element_before(el('pgNumType',start=1),'w:cols','w:docGrid')
        p=sec.header.paragraphs[0];p.style='Normal';fmt(p,14);tab(p)
        run(p,'课程考核档案',10,True,HEI,SANS,.8)
        run(p,'\t'+term,9.5,False,HEI,SANS)
        border(p,sz=10,gap=5)
        p=sec.footer.paragraphs[0];p.style='Normal';fmt(p,15);tab(p);border(p,'top',5,5)
        run(p,(course+'      课程目标达成度分析报告')+'\t',9.5,False,HEI,SANS)
        field(p,'PAGE');run(p,'   /   ',9.5,False,HEI,SANS);field(p,'PAGEREF ReportEnd')
    def title(s,meta,new=False):
        p=fmt(doc.add_paragraph(style='Heading 1'),39,0,4);p.paragraph_format.page_break_before=new
        run(p,s,25,True,SONG,TNR,.6)
        p=fmt(doc.add_paragraph(),20,1,13);run(p,meta,11,False,HEI,SANS)
    def section(k,s,bef=15):
        p=fmt(doc.add_paragraph(style='Heading 2'),24,bef,6)
        run(p,k+'    ',13,True,HEI,SANS);run(p,s,14,True,HEI)
    def body(s,bef=0,aft=0,size=11.5,h=20):
        p=fmt(doc.add_paragraph(),h,bef,aft);run(p,s,size)
        return p
    def note(s,bef=6):
        p=fmt(doc.add_paragraph(),16,bef,0);run(p,s,9.5,False,HEI,TNR)
    def table(widths,count,top=9,bottom=8,side=2):
        assert abs(sum(widths)-WIDTH)<0.001
        t=doc.add_table(rows=count,cols=len(widths));t.autofit=False;t.alignment=WA.CENTER
        pr=t._tbl.tblPr;w=pr.find(qn('w:tblW'));w.set(qn('w:type'),'dxa');w.set(qn('w:w'),str(Mm(WIDTH).twips))
        borders=el('tblBorders')
        for edge,size in [('top',top),('left',0),('bottom',bottom),('right',0),('insideH',0),('insideV',0)]:
            borders.append(el(edge,val='single' if size else 'nil',sz=size or 1,color='000000'))
        pr.append(borders)
        margins=el('tblCellMar')
        for edge,val in [('left',side),('right',side),('top',0),('bottom',0)]:margins.append(el(edge,w=Pt(val).twips,type='dxa'))
        pr.append(margins)
        for col,mm in zip(t.columns,widths):col.width=Mm(mm)
        for r in t.rows:
            r._tr.get_or_add_trPr().append(el('cantSplit'))
            for c,mm in zip(r.cells,widths):c.width=Mm(mm);c.vertical_alignment=VA.CENTER
        return t
    def cover():
        # The front sheet has its own margins and no running header or page number.
        p=fmt(doc.add_paragraph(),19,0,0)
        tab(p)
        run(p,'课程考核档案',11,True,HEI,SANS,2)
        run(p,'\t'+term,10.5,False,HEI,SANS)
        border(p,sz=11,gap=7)
        p=fmt(doc.add_paragraph(),106,73,17,'c')
        illustration=p.add_run().add_picture(cover_ornament(),width=Mm(74))
        illustration._inline.docPr.set('descr','椭圆族构成的黑白装饰纹样')
        p=fmt(doc.add_paragraph(),54,4,4,'c')
        run(p,'课程目标达成度分析报告',29,True,SONG,TNR,1.7)
        p=fmt(doc.add_paragraph(),41,3,0,'c')
        run(p,course,25 if len(course)<15 else 19,False,SONG,TNR,3 if len(course)<=8 else .6)

        # Use regular Word table cells so the cover remains editable in the exported file.
        fmt(doc.add_paragraph(),86)
        rows=[
            ('授课班级',cohort),
            ('任课教师',info.get('teacher') or ''),
            ('考评日期',info.get('assessment_date') or ''),
        ]
        t=table([23,35,85,23],len(rows),0,0,0)
        for i,(label,value) in enumerate(rows):
            row=t.rows[i]
            row.height=Pt(44)
            row.height_rule=RH.AT_LEAST
            for j,c in enumerate(row.cells):
                p=fmt(c.paragraphs[0],23,align='c')
                if j==1:
                    run(p,label,12,False,HEI,SANS,1.5)
                elif j==2:
                    run(p,value,14,False,SONG,TNR)
                    lines=el('tcBorders')
                    lines.append(el('bottom',val='single',sz=5,color='000000'))
                    c._tc.get_or_add_tcPr().append(lines)
        p=doc.sections[0].footer.paragraphs[0]
        p.style='Normal'
        fmt(p,18)
        tab(p)
        border(p,'top',5,7)
        run(p,'附录一    学生成绩明细表',9.5,False,HEI,SANS)
        run(p,'\t附录二    达成度计算公式与结果',9.5,False,HEI,SANS)

    def newsec(small):
        nonlocal WIDTH
        sec=doc.add_section(WD_SECTION.NEW_PAGE);fmt(doc.paragraphs[-1],1)
        for tag in sec._sectPr.xpath('w:pgNumType'):sec._sectPr.remove(tag)
        WIDTH=190 if small else 166
        sec.left_margin=sec.right_margin=Mm(10 if small else 22)
        sec.top_margin=Mm(11 if small else 24);sec.bottom_margin=Mm(12 if small else 22)
        sec.header_distance=Mm(5 if small else 12);sec.footer_distance=Mm(6 if small else 12)
        sec.header.is_linked_to_previous=False;sec.footer.is_linked_to_previous=False
        if small:
            fmt(sec.header.paragraphs[0],1)
            p=sec.footer.paragraphs[0];p.style='Normal';fmt(p,12);tab(p)
            run(p,'课程考核档案      学生成绩明细      供教学审核使用\t',8.5,False,HEI)
            field(p,'PAGE');run(p,'   /   ',9);field(p,'PAGEREF ReportEnd')
        else:
            from copy import deepcopy
            for hdr,old in [(sec.header,doc.sections[1].header),(sec.footer,doc.sections[1].footer)]:
                hdr._element.replace(hdr.paragraphs[0]._p,deepcopy(old.paragraphs[0]._p))
    def equation(parts,ht=36):
        p=fmt(doc.add_paragraph(),ht,1,2,'c')
        p.paragraph_format.line_spacing=None
        p.paragraph_format.space_before=Pt(2);p.paragraph_format.space_after=Pt(3)
        p._p.append(m_math([m_text(x) if isinstance(x,str) else x for x in parts]))
    def overview():
        title('课程考核与达成概况', f"{course}     {cohort}      考评日期  {entered('assessment_date')}")
        t = table([49, 42, 41, 34], 2, 12, 6)
        vals = [f'{D:.3f}', cut_label, f'{sum((g[6] >= cut for g in groups))} / {len(groups)}', n]
        setrow(t, 0, ['综合达成度', '达成标准', '达标数 / 目标数', '有效人数'], 'llll', 23, 10, face=HEI)
        setrow(t, 1, vals, 'llll', 34, 21, heavy=(0,))
        section('01', '期末试卷结构', 12)
        types = list(dict.fromkeys((q['kind'] for q in qs)))
        t = table([29, 32, 17, 25, 20, 19, 24], len(types) + 2, 8, 7)
        setrow(t, 0, ['题型', '题号', '题数', '每题分值', '总分', '占比', '得分率'], 'llrrrrr', 22, 10, True, line=5)
        for idx, typ in enumerate(types, 1):
            v = [q for q in qs if q['kind'] == typ]
            full = sum((q['full'] for q in v))
            qids = qlist(v) if len(v) == 1 else f"Q{v[0]['num']}–Q{v[-1]['num']}"
            vals = [typ, qids, len(v), num(v[0]['full']) if len({q['full'] for q in v}) == 1 else '见明细', num(full), pct(full / M), percent(sum((q['total'] for q in v)) / (n * full))]
            setrow(t, idx, vals, 'llrrrrr', 21, 10.5, line=4 if idx == len(types) else 0)
        setrow(t, len(types) + 1, ['全卷', ''] + [len(qs), '—', num(M), '100%', percent(F / M)], 'llrrrrr', 22, 10.5, heavy=(0, 4, 6))
        section('02', '分目标评价', 12)
        t = table([50, 21, 18, 22, 15, 21, 19], K + 1)
        setrow(t, 0, ['课程目标', '题组满分', '均分', '得分率', '权重', '达成度', '判定'], 'lrrrrrc', 22, 9.5, True, line=5)
        for i, name, m, avg, rate, w, d in groups:
            vals = [f'{i}    ' + name] + [num(m), f'{avg:.2f}', percent(rate), pct(w), f'{d:.3f}', '达标' if d >= cut else '未达标']
            setrow(t, i, vals, 'lrrrrrc', 27, 10.5, heavy=(5,), line=0 if i == K else 3)
        note('满分、均分和得分率均按期末题组计算。各目标达成度采用相同的平时得分率。' if A else '平时权重为零，各目标达成度按期末题组得分率计算。')
        section('03', '成绩构成与班级均分', 12)
        t=table([48,40,39,39],4)
        setrow(t,0,['考核项目','平时成绩','期末成绩','总评成绩'],'lrrr',21,10,True,line=5)
        setrow(t,1,['班级均分（分）',f'{U:.2f}' if full_usual else '—',f'{F:.2f}',f'{sum(totals)/n:.2f}'],'lrrr',22,11,heavy=(1,2,3))
        setrow(t,2,['成绩权重',pct(A),pct(B),'100%'],'lrrr',21,10.5,line=3)
        setrow(t,3,['计入总评均分（分）',f'{A*U:.2f}',f'{B*F:.2f}',f'{sum(totals)/n:.2f}'],'lrrr',22,10.5)
        note('目标权重取各题组满分占全卷满分的比例。综合达成度为各目标达成度的加权平均值。')
        if config['_enrollment_notice']:note(config['_enrollment_notice'])
        body(f'按设定标准 {cut_label}，本课程综合达成度为 {D:.3f}，判定为'+('达标。' if D>=cut else '未达标。'),6,size=11.5,h=19)

    def class_comparison():
        if not merged:return
        title('各班与合并达成度对照',f'{course}     {term}',new=True)
        body('各班使用同一份试卷、同一组课程目标和相同的考核权重。合并时汇总每名学生的平时成绩和各小题得分，每人计一次。')
        if config['_enrollment_notice']:note(config['_enrollment_notice'])
        note('名单人数包含重修生。有效人数只计正常修读学生。参与评价的平时成绩与期末各题均已录全，空白预留行不计入人数。')
        cohorts=[(name,[r for r in records if r['class_name']==name]) for name in config['class_names']]+[('全部班级合并',records)]
        t=table([45,18,23,26,27,27],len(cohorts)+1)
        setrow(t,0,['班级','名单人数','有效人数','平时均分','期末均分','综合达成度'],'lrrrrr',24,9.5,True,line=5)
        for row,(name,members) in enumerate(cohorts,1):
            count=len(members)
            u=sum((r['usual'] or Dec(0) for r in members),Dec(0))
            f=sum((sum(r['scores']) for r in members),Dec(0))
            original=config['_enrollment_counts']['total'] if name=='全部班级合并' else config['_enrollment_class_counts'].get(name,count)
            if not count:
                setrow(t,row,[name,original,0,'—','—','—'],'lrrrrr',25,10);continue
            d=(A*u*M+B*f*100)/(100*count*M)
            setrow(t,row,[name,original,count,f'{u/count:.2f}' if all(r['usual'] is not None for r in members) else '—',f'{f/count:.2f}',f'{d:.3f}'],'lrrrrr',25,10,heavy=(5,))
        note('合并达成度 ＝ 各班“有效人数 × 达成度”之和 ÷ 各班有效人数之和。计算采用未舍入的原始值，表中结果保留三位小数。')
        section('对照','各班分目标达成度',16)
        t=table([45,51,20,24,26],len(cohorts)*len(groups)+1)
        setrow(t,0,['班级','课程目标','题组满分','期末均分','达成度'],'llrrr',23,9.5,True,line=5)
        row=1
        for name,members in cohorts:
            count=len(members)
            u=sum((r['usual'] or Dec(0) for r in members),Dec(0))
            for i,caption,m,*_ in groups:
                indices=[j for j,q in enumerate(qs) if q['g']==i]
                score=sum((sum(r['scores'][j] for j in indices) for r in members),Dec(0))
                if not count:
                    setrow(t,row,[name,f'{i}  {caption}',num(m),'—','—'],'llrrr',23,9.5);row+=1;continue
                d=(A*u*m+B*score*100)/(100*count*m)
                setrow(t,row,[name,f'{i}  {caption}',num(m),f'{score/count:.2f}',f'{d:.3f}'],'llrrr',23,9.5,heavy=(4,))
                row+=1
        t.rows[0]._tr.get_or_add_trPr().append(el('tblHeader'))

    def distribution_page():
        title('平时、期末与总评成绩', f'{course}      {cohort}      统计人数  {n} 人', True)
        section('04','班级成绩概况',0)
        series = [
            ('平时成绩', [r['usual'] for r in records if r['usual'] is not None], Dec(100)),
            ('期末成绩', finals, M),
            ('总评成绩', totals, max_total),
        ]
        t = table([27,15,17,21,21,21,21,23],4)
        setrow(t,0,['考核项目','人数','满分','均分','中位数','最低分','最高分','标准差'],'lrrrrrrr',24,10,True,line=5)
        for i,(label,xs,full) in enumerate(series,1):
            if xs:
                sx = sorted(xs)
                mean = sum(xs)/len(xs)
                median = (sx[(len(xs)-1)//2]+sx[len(xs)//2])/2
                std = (sum((x-mean)**2 for x in xs)/(len(xs)-1)).sqrt() if len(xs)>1 else None
                summary = [f'{mean:.2f}',f'{median:.2f}',num(min(xs)),num(max(xs)),f'{std:.2f}' if std is not None else '—']
            else:
                summary = ['—']*5
            setrow(t,i,[label,len(xs),num(full)]+summary,'lrrrrrrr',27,11,heavy=(3,),line=3 if i<3 else 0)
        note('成绩单位为分。采用样本标准差，分母为该项人数减一，与统计工作簿一致。少于两人时不计算标准差。')
        section('05','各分数段人数与比例',15)
        t = table([40,42,42,42],7)
        setrow(t,0,['得分率区间','平时成绩','期末成绩','总评成绩'],'lccc',24,10,True,line=5)
        bands = [('90% 及以上',90,101),('80% 至不足 90%',80,90),('70% 至不足 80%',70,80),
                 ('60% 至不足 70%',60,70),('不足 60%',0,60)]
        for i,(label,lo,hi) in enumerate(bands,1):
            row=[label]
            for _,xs,full in series:
                count=sum(lo*full<=100*x<hi*full for x in xs)
                row.append(f'{count} 人　{count/len(xs):.2%}' if xs else '—')
            setrow(t,i,row,'lccc',24,10.5,line=4 if i==5 else 0)
        setrow(t,6,['合计']+[f'{len(xs)} 人　100%' if xs else '—' for _,xs,_ in series],'lccc',25,10.5,heavy=(0,))
        note('各列按该项满分划分区间，比例以本列人数为分母。分段使用原始成绩，百分数四舍五入后合计可能略有差异。')
        section('06','平时成绩如何计入达成度',14)
        if A:
            body(f'全班平时成绩合计 {num(report.usual_sum)} 分，满分合计 {n*100} 分，平时得分率为 {percent(U/100)}。按 {pct(A)} 计入总评后，平时成绩对总评均分的贡献为 {A*U:.2f} 分。',size=11,h=19)
            body(f'本课程按学生记录平时总分。计算各目标达成度时，平时部分统一采用 {percent(U/100)}，期末部分分别采用相应题组的得分率。平时成绩按目标权重折算的结果见附录二。',6,size=11,h=19)
            note('现有平时成绩不能区分学生在各个目标上的平时表现。若需分别评价，须按目标记录作业、测验等分项成绩。')
        else:
            body('本课程平时权重为零，已录入的平时成绩仅作描述统计。课程目标达成度由期末题组得分率确定。')
        if M!=100:
            note('总评按平时和期末原始分加权，达成度按各自得分率加权。试卷满分不是 100 分时，两者的尺度不同。')

    def questions_page(kp):
        show = bool(kp)
        meta = f'{course}        试卷满分  {num(M)} 分        试题数  {len(qs)} 道        有效人数  {n} 人'
        title('试题与课程目标对应表', meta, True)
        t = table([13, 18, 13, 15, 19, 26, 43, 19] if show else [16, 24, 19, 19, 24, 39, 25], len(qs) + 1, 10, 9, 1.5)
        hdr = ['题号', '题型', '满分', '均分', '得分率', '图示'] + (['知识点'] if show else []) + ['对应目标']
        align = 'llrrrclc' if show else 'llrrrcc'
        setrow(t, 0, hdr, align, 25, 9.5, True, line=5)
        for i, q in enumerate(qs, 1):
            key = f'Q{i}'
            avg = q['total'] / n
            rate = rate_of(q)
            vals = [key] + ([q['kind'], num(q['full']), f'{avg:.2f}', percent(rate), ''] + (['、'.join(kp.get(key, [])) or '—'] if show else []) + ['目标 ' + str(q['g'])])
            split = i < len(qs) and qs[i]['kind'] != q['kind']
            setrow(t, i, vals, align, 23.5, 10 if show else 10.5, line=5 if split else 0)
            p = t.cell(i, 5).paragraphs[0]
            fmt(p, 2)
            p.paragraph_format.space_after = Pt(4)
            p.paragraph_format.right_indent = Pt((Mm(26 if show else 39).pt - 3) * float(1 - rate))
            p.runs[0].font.size = Pt(1)
            if rate:
                border(p, sz=34, gap=0)
        if show:
            note(f'图示范围为 0 至 100%。已标注知识点的试题有 {len(kp)} 道，共 {len(qs)} 道。' + ('“—”表示尚未填写。' if len(kp) < len(qs) else ''))
        else:
            note('图示范围为 0 至 100%。本次试卷尚未标注有效知识点，仅按试题和课程目标统计。')
        section('07', '题组核对', 12)
        t = table([25, 89, 25, 27], K + 1)
        setrow(t, 0, ['课程目标', '对应题号', '合计分值', '得分率'], 'llrr', 22, 10, True, line=5)
        for i, name, m, avg, rate, w, d in groups:
            ids = qlist([q for q in qs if q['g'] == i])
            vals = ['目标 ' + str(i)] + [ids, num(m), f'{rate:.2%}']
            setrow(t, i, vals, 'llrr', 23, 10.5, line=0)
        note(f'{len(qs)} 道题各计入一个目标，题组满分合计 {num(M)} 分。题组得分率按总得分与总满分之比计算。')

    def goals_page():
        title('各课程目标达成情况',f'{course}      {cohort}      达成标准  {cut_label}',True)
        section('08','平时与期末对各目标的贡献',0)
        t=table([25,24,24,24,24,22,23],K+1)
        setrow(t,0,['目标','平时得分率','期末得分率','平时贡献','期末贡献','达成度','与标准之差'],'lrrrrrr',24,9.5,True,line=5)
        for i,name,m,avg,rate,w,d in groups:
            vals=[f'目标 {i}',percent(U/100) if A else '—',percent(rate),f'{A*U/100:.4f}',f'{B*rate:.4f}',f'{d:.3f}',f'{d-cut:+.3f}']
            setrow(t,i,vals,'lrrrrrr',26,10.5,heavy=(5,),line=3 if i<K else 0)
        note(f'平时贡献为平时得分率乘以 {pct(A)}，期末贡献为对应题组得分率乘以 {pct(B)}。两项相加得到该目标的达成度。' if A else '平时权重为零，期末题组得分率即为各目标达成度。')
        section('09','学生个人达成度分布',14)
        t=table([43,24,23,23,26,27],K+2)
        setrow(t,0,['评价项目','最低值','中位数','最高值','达到参考值','低于参考值'],'lrrrcc',23,9.5,True,line=5)
        def individual_row(i,label,cols,full):
            # Compare sums before division so exact ties count as meeting the reference.
            denom=100*full
            nums=sorted(A*(r['usual'] or 0)*full+B*100*sum(r['scores'][j] for j in cols) for r in records)
            mid=(nums[(n-1)//2]+nums[n//2])/(2*denom)
            count=sum(x>=cut*denom for x in nums)
            vals=[label,f'{nums[0]/denom:.3f}',f'{mid:.3f}',f'{nums[-1]/denom:.3f}',f'{count} 人',f'{n-count} 人']
            setrow(t,i,vals,'lrrrcc',25,10.5,heavy=(0,) if i>K else (),line=4 if i==K else 0)
        for i,name,m,*_ in groups:
            individual_row(i,f'目标 {i}',[j for j,q in enumerate(qs) if q['g']==i],m)
        individual_row(K+1,'综合达成度',range(len(qs)),M)
        note(f'逐人代入本人平时成绩和题组得分，以班级标准 {cut_label} 为参考值，等于参考值计入达到人数。人数分布供教学分析使用，课程目标的达标判定仍按班级均值作出。')
        section('10','各目标题组中得分率最低的试题',14)
        t=table([24,29,29,25,28,31],K+1,9,8,2)
        setrow(t,0,['课程目标','题组得分率','组内最低题','题型','该题均分','该题得分率'],'lrccrr',23,9.5,True,line=4)
        for i,name,m,avg,rate,w,d in groups:
            items=lowest([x for x in qs if x['g']==i])
            q=items[0]
            kinds='、'.join(dict.fromkeys(x['kind'] for x in items))
            vals=[f'目标 {i}',percent(rate),qlist(items),kinds,f"{q['total']/n:.2f}" if len(items)==1 else '见逐题表',percent(rate_of(q))]
            setrow(t,i,vals,'lrccrr',25,10.5,line=3 if i<K else 0)
        note('组内比较按单题得分率排序，得分率相同时并列列出。题组得分率由组内各题按满分加权计算。')

    def review_page():
        title('教学分析与改进',f"{course}     {cohort}      任课教师  {entered('teacher')}",True)
        section('11','统计结果与复核重点',0)
        low=lowest(qs)
        minimum=min(g[4] for g in groups)
        labels='、'.join('目标 '+str(g[0]) for g in groups if g[4]==minimum)
        below=[f'目标 {i}' for i,_,_,_,_,_,d in groups if d<cut]
        result=('、'.join(below)+'低于达成标准。' if below else f'{K} 个课程目标均达到设定标准。')
        body(f'综合达成度为 {D:.3f}，本课程设定的达成标准为 {cut_label}。{result}',size=11.5,h=20)
        below_count=sum(A*(r['usual'] or 0)*M+B*100*exam<cut*100*M for r,exam in zip(records,finals))
        body(f'全班 {n} 人中，个人综合达成度达到参考值的有 {n-below_count} 人，低于参考值的有 {below_count} 人。',4,size=11.5,h=20)
        body(f'期末题组中，{labels}得分率最低（{minimum:.2%}）。',4,size=11.5,h=20)
        if len(low)==1:
            item=low[0]
            body(f"全卷得分率最低的是 {qlist(low)}（{item['kind']}，目标 {item['g']}）。该题满分 {num(item['full'])} 分，均分 {item['total']/n:.2f} 分，得分率 {rate_of(item):.2%}。",4,size=11.5,h=20)
        else:
            body(f'全卷得分率并列最低的试题为 {qlist(low)}，得分率 {rate_of(low[0]):.2%}。',4,size=11.5,h=20)
        note('请对照课程大纲复核达成标准和题目归属，结合题干、评分点与学生作答分析失分原因。',5)
        section('12','任课教师分析与改进意见',15)
        for key,caption in TEACHER_FIELDS:
            p=fmt(doc.add_paragraph(),19,12,0)
            p.paragraph_format.keep_with_next=True
            run(p,caption,11.5,True,HEI)
            text=entered(key)
            for line in text.splitlines():
                p=body(line,3,2,11,20)
                if text=='待填写':border(p,sz=3,gap=2)
        p=fmt(doc.add_paragraph(),18,36)
        tab(p)
        run(p,'任课教师签名  __________________\t复核日期  '+(info.get('signature_date') or '______ 年 ____ 月 ____ 日'),11)
        note('附录一列出学生成绩明细。附录二列出达成度计算公式和结果。',16)

    def student_appendix():
        newsec(True)
        # Repeat identity and all three grades on each additional block of questions.
        compact=(n>65)
        marks_per_page=16
        def fill(cell,value,sz,height,bold,line,divider):
            p=fmt(cell.paragraphs[0],height,align='c')
            p.paragraph_format.widow_control=False
            run(p,value,sz,bold,HEI,SANS if bold or sz<7 else TNR)
            if line or divider:
                borders=el('tcBorders')
                if line:borders.append(el('bottom',val='single',sz=line,color='000000'))
                if divider:borders.append(el('right',val='single',sz=3,color='000000'))
                cell._tc.get_or_add_tcPr().append(borders)
        for start_col in range(0,len(qs),marks_per_page):
            block=qs[start_col:start_col+marks_per_page]
            p=fmt(doc.add_paragraph(style='Heading 1'),22,0,5)
            p.paragraph_format.page_break_before=bool(start_col)
            tab(p)
            run(p,'附录一    学生成绩明细表'+('（续）' if start_col else ''),15,True)
            run(p,f'\t{course}    {cohort}    {term}    {n} 人',8.5,False,HEI)
            fixed=[7,18,12,7,9,9,11]
            if len(block)<=12:fixed=[8,23,18,9,13,13,14]
            if merged:fixed=fixed+[18]
            first_question=len(fixed)
            widths=fixed+[(190-sum(fixed))/len(block)]*len(block)
            t=table(widths,n+3,8,8,0)
            spans=[(0,3,'学生信息'),(4,6,'课程成绩')]+([(7,7,'班级')] if merged else [])
            for j,q in enumerate(block,first_question):
                if j>first_question and block[j-first_question-1]['kind']==q['kind']:
                    left,_,label=spans[-1];spans[-1]=(left,j,label)
                else:spans.append((j,j,q['kind']))
            dividers={right for _,right,_ in spans[:-1]}
            for i,row in enumerate(t.rows):
                ht=12 if i<2 else (10 if i==n+2 else (8.45 if compact else min(19,690/n)))
                row.height=Pt(ht)
                row.height_rule=RH.AT_LEAST
                if i<2:row._tr.get_or_add_trPr().append(el('tblHeader'))
                if i==0:
                    cells=list(row.cells)
                    for left,right,label in reversed(spans):
                        c=cells[left] if left==right else cells[left].merge(cells[right])
                        c.width=Mm(sum(widths[left:right+1]))
                        if left>=first_question and right-left>=3:
                            pts={q['full'] for q in block[left-first_question:right-first_question+1]}
                            if len(pts)==1:label+=f'（每题 {num(pts.pop())} 分）'
                        # A single narrow column uses a smaller header, otherwise let long labels wrap.
                        fill(c,label,6 if left==right and widths[left]<8 else 7,10,True,3,right in dividers)
                    continue
                if i==1:
                    vals=['序号','学号','姓名','性别','平时','期末','总评']+(['班级'] if merged else [])+['Q'+str(q['num']) for q in block]
                elif i==n+2:
                    vals=['','合并均分' if merged else '班级均分','','',f'{U:.2f}' if all(r['usual'] is not None for r in records) else '—',f'{F:.2f}',f'{sum(totals)/n:.2f}']+([''] if merged else [])+[f"{q['total']/n:.2f}" for q in block]
                else:
                    r=records[i-2]
                    vals=[i-1,r['student_id'],r['name']+('（重修）' if r['enrollment']=='重修' else ''),r['gender'],num(r['usual']) if r['usual'] is not None else '—',num(finals[i-2]),num(totals[i-2])]+([r['class_name']] if merged else [])+[num(x) for x in r['scores'][start_col:start_col+len(block)]]
                for j,(cell,val) in enumerate(zip(row.cells,vals)):
                    size=7 if i==1 else (6.5 if i==n+2 else (7 if j in (1,2,3) else (7.5 if compact else 8)))
                    if j==1 and len(str(val))>11: size=6
                    if j>=first_question and len(str(val))>4: size=6
                    if merged and j==7:size=6.5
                    fill(cell,val,size,10 if i==1 else (9 if i==n+2 else (8.2 if compact else 10)),i==1 or j==6,6 if i==1 else (4 if i==n+1 else (3 if (i-1)%5==0 else 0)),j in dividers)
            p=fmt(doc.add_paragraph(),10,3,0)
            run(p,f'单位为分。期末成绩为全卷各题得分之和，总评成绩为平时成绩 × {pct(A)} ＋ 期末成绩 × {pct(B)}。',7.5,False,HEI)

    def calculation_appendix():
        newsec(False)
        p=fmt(doc.add_paragraph(style='Heading 1'),34,0,5)
        run(p,'附录二    达成度计算公式与结果',22,True)
        def heading(k,s):
            p=fmt(doc.add_paragraph(style='Heading 2'),21,7,3)
            run(p,k+'    '+s,12,True,HEI,SANS)
        def definition(parts):
            p=fmt(doc.add_paragraph(),16,1,2)
            for part in parts:
                if isinstance(part,str):run(p,part,10.5)
                else:p._p.append(m_math([part]))
        heading('01','平时成绩按目标权重折算')
        if A:
            definition([f'有效人数 N ＝ {n}，平时成绩总和 U ＝ {num(report.usual_sum)} 分，平时权重 α ＝ {pct(A)}，期末权重为 {pct(B)}。'])
            t=table([49,30,42,45],K+2,7,6,3)
            setrow(t,0,['课程目标','权重','折算满分（分）','折算均分（分）'],'lrrr',19,9.5,True,line=4)
            for i,name,m,avg,rate,w,d in groups:
                setrow(t,i,['目标 '+str(i),pct(w),num(round(100*w,4)),f'{U*w:.2f}'],'lrrr',18,10,line=3 if i==K else 0)
            setrow(t,K+1,['合计','100%','100',f'{U:.2f}'],'lrrr',18,10,heavy=(0,3))
            note('平时满分和均分按目标权重分配，未乘平时权重。各目标共用同一平时得分率 P。',3)
        else:
            definition([f'有效人数 N ＝ {n}，平时权重 α ＝ 0。平时成绩不参与评价，各目标的达成度等于期末题组得分率。'])
        heading('02','分目标达成度')
        definition([f'试卷满分 M ＝ {num(M)}。目标 g 的题组满分为 ',sub('M'),'，全班在该题组的得分总和为 ',sub('S'),'，得分率为 ',sub('R'),'。各题组互不重叠且覆盖全卷。按分值确定权重 ',sub('w'),'，记分目标达成度为 ',sub('A'),'。'])
        factors=['P=',frac('U','100N'),'，  '] if A else []
        equation(factors+[sub('R'),'=',frac([sub('S')],[m_text('N'),sub('M')]),'，  ',sub('w'),'=',frac([sub('M')],'M'),'，  ',sub('A'),'=αP+(1−α)' if A else '=',sub('R')])
        if A:definition([f'平时得分率 P ＝ {num(report.usual_sum)} ÷ {n*100} ≈ {percent(U/100)}。下表得分率按各目标的期末题组计算。'])
        t=table([19,19,26,22,22,16,19,23],K+1,8,8,1)
        setrow(t,0,['目标','单人满分','班级总得分','班级满分','得分率','权重','达成度','加权贡献'],'lrrrrrrr',20,9.5,True,line=5)
        for i,name,m,avg,rate,w,d in groups:
            vals=['目标 '+str(i),num(m),num(grp_total(i)),num(m*n),percent(rate),pct(w),f'{d:.3f}',f'{d*w:.6f}']
            setrow(t,i,vals,'lrrrrrrr',20,10,heavy=(6,),line=3 if i<K else 0)
        for i,name,m,avg,rate,w,d in groups:
            factors=[num(A)+'×',frac(num(report.usual_sum),str(n*100)),'+'] if A else []
            equation([sub('A',str(i)),'=']+factors+[num(B)+'×',frac(num(grp_total(i)),num(n*m)),'≈'+f'{d:.3f}'])
        heading('03','综合达成度与复核')
        left=['A=',m_sum([m_text('g=1')],[sub('w'),sub('A')],[m_text(str(K))])]
        if K<=4:
            for i,name,m,avg,rate,w,d in groups:
                left.extend([('=' if i==1 else '+'),frac(num(m),num(M)),sub('A',str(i))])
        equation(left+['≈'+f'{D:.6f}'])
        exam=sum(grp_total(i) for i,*_ in groups)
        definition([f'按本次分组与权重，可用全班平时和期末的总得分验算。全班期末总得分为 {num(exam)} 分。'])
        if M==100 and A:
            equation([frac(f'{num(A)}×{num(report.usual_sum)}+{num(B)}×{num(exam)}',f'{n}×100'),'≈'+f'{D:.6f}'])
        else:
            factors=[num(A)+'×',frac(num(report.usual_sum),str(n*100)),'+'] if A else []
            equation(factors+[num(B)+'×',frac(num(exam),num(n*M)),'≈'+f'{D:.6f}'])
        p=fmt(doc.add_paragraph(),18,3)
        run(p,f'综合达成度  {D:.3f}　　　达成标准  {cut_label}　　　判定  '+('达标' if D>=cut else '未达标'),11.5,True,HEI)
        note('加权贡献为目标权重与分目标达成度的乘积。加权与达标判定均使用未舍入值。',3)
        end=doc.paragraphs[-1]._p
        end.insert(1,el('bookmarkStart',id=0,name='ReportEnd'))
        end.append(el('bookmarkEnd',id=0))

    start()
    overview()
    class_comparison()
    distribution_page()
    questions_page(report.knowledge)
    goals_page()
    review_page()
    student_appendix()
    calculation_appendix()
    return doc
