from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from docx import Document
from openpyxl import load_workbook
from tests.test_class_scope import course
from backend_generate import run, make_questions, make_groups
from backend_import_workbook import read_workbook
from course_report import analyze
from statistics_pdf import preview_statistics
from enrollment_scope import select_students

class EnrollmentTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.folder=Path(self.temp.name)
        self.config=course()
        self.config['students'][0]['enrollment']='重修'
    def generate(self,config,**kwargs):
        cfg=deepcopy(config);cfg.update(output_dir=str(self.folder),**kwargs)
        p=self.folder/'request.json';p.write_text(json.dumps(cfg,ensure_ascii=False))
        return run(p)
    def report(self,config):
        return analyze(config,make_questions(config['question_types']),{},make_groups(config['target_points'],{'Q1'},'目标'))
    def test_default_and_three_scopes(self):
        original=deepcopy(self.config)
        for scope,n,rate in [('all',4,'0.25'),('regular',3,'0'),('retake',1,'1')]:
            c=dict(self.config,enrollment_scope=scope)
            r=self.report(c)
            self.assertEqual(len(r.students),3);self.assertEqual(r.attainment,Decimal('0'))
            p=preview_statistics(c)
            self.assertEqual(p['roster'],n);self.assertEqual(p['enrollment_counts']['retake'],1)
            self.assertTrue(p['exportable']);self.assertIn('修读性质与统计范围',p['titles'])
        self.assertEqual(self.config,original)
    def test_no_matching_students_and_unknown_label(self):
        config=course();config['enrollment_scope']='retake'
        r=preview_statistics(config);self.assertFalse(r['exportable']);self.assertEqual(r['complete'],0)
        self.assertEqual(len(self.report(config).students),4)
        config['students'][0]['enrollment']='旁听'
        with self.assertRaises(ValueError):select_students(config)
    def test_default_excludes_retake(self):
        self.assertEqual(preview_statistics(self.config)['roster'],3)
        self.assertEqual(len(self.report(self.config).students),3)

    def test_incomplete_retake_does_not_block_workbook(self):
        config=deepcopy(self.config);config.pop('class_scope');config.pop('class_names')
        for student in config['students']:student.pop('class_name',None)
        config['students'][0].update(usual='',scores=[''])
        result=self.generate(config)
        rows=read_workbook(Path(result['xlsx_path']))['students']
        self.assertEqual(len(rows),4)
        self.assertEqual(rows[0]['enrollment'],'重修')
        self.assertEqual(rows[0]['scores'],[''])
        self.assertEqual(rows[0]['usual'],'')

    def test_duplicates_outside_scope_still_rejected(self):
        self.config['students'][1]['student_id']=self.config['students'][0]['student_id']
        with self.assertRaises(ValueError):preview_statistics(dict(self.config,enrollment_scope='regular'))
    def test_incomplete_excluded_student_does_not_block_selected_report(self):
        self.config['students'][0]['scores']=['']
        cfg=dict(self.config,enrollment_scope='regular')
        result=self.generate(cfg,report_output_path=str(self.folder/'regular.docx'))
        self.assertEqual(result['valid_students'],3)
        self.assertEqual(self.generate(dict(cfg,enrollment_scope='all'),report_output_path=str(self.folder/'all.docx'))['valid_students'],3)
    def test_zero_selected_class_is_displayed_without_division_by_zero(self):
        for scope in ['regular','retake']:
            result=self.generate(dict(self.config,enrollment_scope=scope),report_output_path=str(self.folder/(scope+'.docx')))
            doc=Document(result['docx_path'])
            texts='\n'.join(p.text for p in doc.paragraphs)+'\n'+'\n'.join(c.text for t in doc.tables for row in t.rows for c in row.cells)
            self.assertIn('原名单 4 人',texts);self.assertIn('甲班',texts);self.assertIn('乙班',texts)
            self.assertIn('—',texts)
    def test_scores_and_workbook_preserve_all_students(self):
        config=deepcopy(self.config);config.pop('class_scope');config.pop('class_names');config['class_name']='甲班'
        for s in config['students']:s.pop('class_name')
        config['enrollment_scope']='regular'
        result=self.generate(config)
        restored=read_workbook(Path(result['xlsx_path']))
        self.assertEqual(len(restored['students']),4)
        self.assertEqual([s['enrollment'] for s in restored['students']],['重修','正常','正常','正常'])
        wb=load_workbook(result['xlsx_path']);self.addCleanup(wb.close)
        self.assertIn('修读统计说明',wb.sheetnames)
        self.assertIn('重修成绩（不计统计）',wb.sheetnames)
        self.assertEqual(wb['成绩录入']['B5'].value,'0002')
        self.assertEqual(wb['重修成绩（不计统计）']['B3'].value,'0001')
        result=self.generate(config,score_output_path=str(self.folder/'scores.xlsx'))
        wb=load_workbook(result['xlsx_path']);self.addCleanup(wb.close);ws=wb.active
        self.assertEqual(ws.max_row,10)
        self.assertEqual(ws.cell(5,ws.max_column).value,'修读性质');self.assertEqual(ws.cell(7,ws.max_column).value,'重修')

if __name__=='__main__':unittest.main()
