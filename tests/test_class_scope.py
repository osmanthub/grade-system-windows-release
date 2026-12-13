from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from docx import Document
from openpyxl import load_workbook

from backend_generate import run, make_questions, make_groups, invert_groups
from backend_import_workbook import read_workbook
from class_scope import prepare_config, class_counts, MARKER, SHEET
from course_report import analyze
from statistics_pdf import preview_statistics


def course():
    config=dict(course_name='模拟课程',term='测试学期',class_name='合并（甲班、乙班）',class_scope='all',class_names=['甲班','乙班'],usual_weight=.3,final_weight=.7,
                question_types=[dict(name='计算题',count=1,points='100')],knowledge_points=[dict(name='基础知识',question_ids='Q1')],target_points=[dict(name='课程目标1',question_ids='Q1')],
                generated_at='2026-12-13 09:00',skip_word_report=True,report_info={'threshold':'0.650'},students=[])
    for i in range(4):
        config['students'].append(dict(class_name='甲班' if i==0 else '乙班',student_id=f'000{i+1}',name=f'测试学生{i+1}',gender='男',usual='100' if i==0 else '0',scores=['100' if i==0 else '0']))
    return config


class ClassScopeTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)

    def generate(self,config,**updates):
        config=deepcopy(config)
        config.update(output_dir=str(self.root/'out'),**updates)
        path=self.root/'input.json'
        path.write_text(json.dumps(config,ensure_ascii=False),encoding='utf-8')
        return run(path)

    def test_unequal_classes_weight_by_students(self):
        config=course()
        before=deepcopy(config)
        result=preview_statistics(config)
        self.assertEqual(config,before)
        self.assertEqual(result['exam'],'25.00 分')
        self.assertEqual(result['total'],'25.00 分')
        self.assertEqual([(c['roster'],c['contributing']) for c in result['class_counts']],[(1,1),(3,3)])
        self.assertEqual(result['pages'][0]['section'],'class_scope')
        qs=make_questions(config['question_types'])
        groups=make_groups(config['target_points'],{'Q1'},'课程目标')
        report=analyze(config,qs,{},groups)
        self.assertEqual(float(report.attainment),.25)
        self.assertEqual([r['class_name'] for r in report.students],['甲班','乙班','乙班','乙班'])

    def test_partial_class_preview_and_formal_output_block(self):
        config=course()
        config['students'][-1]['scores']=['']
        result=preview_statistics(config)
        self.assertEqual(result['complete'],3)
        self.assertEqual(result['exam'],'33.33 分')
        self.assertFalse(result['exportable'])
        self.assertEqual(result['class_counts'][1]['contributing'],2)
        for updates in [{},{'report_output_path':str(self.root/'report.docx')},{'score_output_path':str(self.root/'scores.xlsx')}]:
            with self.assertRaises(ValueError):self.generate(config,**updates)

    def test_missing_usual_block_merged_formal(self):
        config=course()
        config['students'][-1]['usual']=''
        result=preview_statistics(config)
        self.assertEqual(result['complete'],4)
        self.assertFalse(result['exportable'])
        self.assertEqual(result['class_counts'][1]['attainment_contributing'],2)
        with self.assertRaises(ValueError):self.generate(config)

    def test_identity_scope_rejections(self):
        mutations=[
            lambda c:c.update(class_names=['甲班','甲班']),
            lambda c:c.update(class_names=['甲班','乙班','空班']),
            lambda c:c['students'][1].update(class_name='其他班'),
            lambda c:c['students'][1].update(student_id='0001'),
            lambda c:c['students'][1].update(student_id='',name=''),
        ]
        for mutation in mutations:
            config=course();mutation(config)
            with self.assertRaises(ValueError):prepare_config(config)

    def test_blank_rows_removed_without_changing_order(self):
        config=course()
        config['students'].insert(0,dict(class_name='甲班',student_id='',name='',scores=['']))
        clean=prepare_config(config)
        self.assertEqual(clean['student_count'],4)
        self.assertEqual(clean['students'][0]['student_id'],'0001')

    def test_single_class_cannot_carry_other_class(self):
        config=course();config.pop('class_scope');config['class_names']=['甲班'];config['class_name']='甲班'
        with self.assertRaises(ValueError):prepare_config(config)
        config['students']=config['students'][:1]
        self.assertEqual(len(prepare_config(config)['students']),1)
        result=preview_statistics(config)
        self.assertEqual(result['exam'],'100.00 分')
        self.assertFalse(any(p['section']=='class_scope' for p in result['pages']))

    def test_combined_excel_marked_and_not_importable(self):
        result=self.generate(course())
        path=Path(result['xlsx_path'])
        wb=load_workbook(path)
        self.addCleanup(wb.close)
        self.assertEqual(wb[SHEET]['A1'].value,MARKER)
        self.assertEqual(wb['成绩录入']['B5'].value,'0001')
        self.assertEqual(wb['成绩录入']['R5'].value,100)
        self.assertEqual(wb[SHEET]['A4'].value,'甲班')
        self.assertEqual(wb[SHEET]['B5'].value,3)
        with self.assertRaisesRegex(ValueError,'不能同步回单班'):read_workbook(path)

    def test_merged_score_sheet_contains_per_student_class(self):
        result=self.generate(course(),score_output_path=str(self.root/'scores.xlsx'))
        wb=load_workbook(result['xlsx_path'])
        self.addCleanup(wb.close)
        ws=wb['学生成绩单']
        self.assertEqual(ws.cell(5,9).value,'班级')
        self.assertEqual([ws.cell(row,9).value for row in range(7,11)],['甲班','乙班','乙班','乙班'])
        self.assertEqual(wb[SHEET]['A7'].value,'成绩明细行号')
        self.assertEqual(wb[SHEET]['A8'].value,7)

    def test_word_has_comparison_and_class_appendix(self):
        result=self.generate(course(),report_output_path=str(self.root/'report.docx'))
        doc=Document(result['docx_path'])
        paragraphs='\n'.join(p.text for p in doc.paragraphs)
        self.assertIn('各班与合并达成度对照',paragraphs)
        tables=[[ [cell.text for cell in row.cells] for row in table.rows] for table in doc.tables]
        comparison=next(t for t in tables if t[0][0]=='班级' and '综合达成度' in t[0])
        self.assertEqual(comparison[-1][-1],'0.250')
        appendix=next(t for t in tables if len(t)>2 and t[1][:3]==['序号','学号','姓名'])
        self.assertEqual(appendix[1][7],'班级')
        self.assertEqual([r[7] for r in appendix[2:6]],['甲班','乙班','乙班','乙班'])


if __name__=='__main__':unittest.main()
