"""Generate synthetic grades only in a temporary directory and compare product contents."""
from __future__ import annotations
import base64, hashlib, json, os, subprocess, sys, tempfile, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend_generate import run
from backend_import_workbook import read_workbook
from statistics_pdf import preview_statistics

def fixture(directory):
    points = [2]*10 + [4]*5 + [6,8,12,14,10,10]
    assert sum(points)==100
    students = [dict(student_id=f"TEST-{i:03}", name=f"模拟{i:02}",gender="女" if i%2 else "男",
                     usual=str(60+i%40),scores=[str(float(max(0,m-(j+i)%(m+1)))) for j,m in enumerate(points)])
                for i in range(1,61)]
    students[0]['scores'][0]='1.5'
    students[1]['scores'][0]='0'
    return dict(course_name="跨平台验证课程",class_name="模拟班",term="模拟学期",student_count=len(students),
        output_dir=str(directory),skip_word_report=True,generated_at="2026-12-13 09:00",usual_weight=.3,final_weight=.7,
        report_info=dict(threshold="0.650",teacher="审核教师",assessment_date="2026-12-13",loss_analysis="模拟数据"),
        question_types=[dict(name=n,count=c,points=p) for n,c,p in [('选择',10,'2'),('填空',5,'4'),('计算',4,'6、8、12、14'),('证明',2,'10')]],
        knowledge_points=[dict(name='概念',question_ids='Q1-Q10'),dict(name='计算',question_ids='Q11-Q19')],
        target_points=[dict(name='目标一',question_ids='Q1-Q10'),dict(name='目标二',question_ids='Q11-Q19'),dict(name='目标三',question_ids='Q20,Q21')],
        students=students)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def parts(path):
    with zipfile.ZipFile(path) as z:
        result = {}
        for name in sorted(z.namelist()):
            if name=='docProps/core.xml':continue
            data=z.read(name)
            if name.endswith(('.xml','.rels')):
                data=ET.canonicalize(data.decode('utf-8')).encode()
            result[name]=sha(data)
        return result

def probe(folder,exe=None,merged=False):
    cfg=fixture(folder)
    if merged:
        names=["模拟甲班","模拟乙班"]
        cfg.update(class_scope="all",class_names=names,class_name="合并（模拟甲班、模拟乙班）")
        for i, row in enumerate(cfg["students"]):
            row["class_name"]=names[int(i>=16)]
            if i in (1,24,53):
                row["enrollment"]="重修"
        cfg["enrollment_scope"]="regular"
    request=folder/'config.json'
    def invoke(mode,value):
        if mode == 'import':
            if not exe: return read_workbook(value)
            arg=value
        else:
            request.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
            if not exe:
                if mode=='generate': return run(request)
                pdf=preview_statistics(value)
                return {**pdf,'pdf':base64.b64encode(pdf['pdf']).decode()}
            arg=request
        res=subprocess.run([str(exe),mode,str(arg)],capture_output=True,timeout=100)
        if res.returncode: raise RuntimeError(res.stderr.decode(errors="replace")[-500:]+res.stdout.decode(errors="replace")[-500:])
        return json.loads(res.stdout)
    out={}
    for key,args in [('scores',{'score_output_path':str(folder/'scores.xlsx')}),('word',{'report_output_path':str(folder/'report.docx')}),('workbook',{})]:
        r=invoke('generate',{**cfg,**args})
        assert r['ok'],r.get('error')
        path=Path(r['docx_path'] if key=='word' else r['xlsx_path'])
        out[key]=parts(path)
        if key=='workbook' and not merged:
            restored=invoke('import',path)['students']
            assert len(restored)==len(cfg['students'])
            for x,y in zip(restored,cfg['students']):
                assert all(x[k]==y[k] for k in ['name','student_id','gender','usual'])
                assert list(map(float,x['scores']))==list(map(float,y['scores']))
    stats=invoke('statistics',cfg)
    assert stats['exportable'] and stats['complete']==(57 if merged else 60) and len(stats['titles'])==(10 if merged else 8)
    pdf=base64.b64decode(stats['pdf'])
    (folder/'preview.pdf').write_bytes(pdf)
    out['pdf']=sha(pdf)
    out['summary']={k:stats[k] for k in ('titles','roster','complete','usual','exam','total')}
    out['source']={f.name:sha(f.read_bytes().replace(b'\r\n',b'\n')) for f in map(lambda name:Path(__file__).resolve().parents[1]/name,[
        'class_scope.py','enrollment_scope.py','grade_workbook.py','backend_generate.py','course_report.py','score_sheet.py','workbook_layout.py','statistics_pdf.py','assets/ReviewSans.ttf'])}
    return out

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        result=probe(Path(tmp),Path(sys.argv[2]) if len(sys.argv)>2 else None)
    with tempfile.TemporaryDirectory() as tmp:
        result['combined']=probe(Path(tmp),Path(sys.argv[2]) if len(sys.argv)>2 else None,True)
    Path(sys.argv[1]).write_text(json.dumps(result,sort_keys=True,ensure_ascii=False,indent=2),encoding='utf-8')
    print("60 students / 1260 scores roundtrip OK. 8 PDF pages.",result['pdf'])
    print("Merged 16 + 44 students, 3 retakes, 57 selected. 10 PDF pages.",result["combined"]["pdf"])
