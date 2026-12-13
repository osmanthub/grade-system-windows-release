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


class CombinedImportTests(unittest.TestCase):
    def rosters(self):
        return [
            dict(id='a',class_name='甲班',report_notes={'reflection':'保留意见'},custom=7,students=[
                dict(student_id='001',name='测试甲',gender='女',usual='81',scores=['4','6'],memo='保留备注'),
                dict(student_id='',name='',gender='',usual='',scores=['','']),
            ]),
            dict(id='b',class_name='乙班',report_notes={},students=[
                dict(student_id='002',name='测试乙',gender='男',usual='90',scores=['5','7']),
            ]),
        ]

    def plan(self,source,rosters=None,question_ids=None):
        from class_scope import plan_combined_import
        return plan_combined_import(source,self.rosters() if rosters is None else rosters,['Q1','Q2'] if question_ids is None else question_ids)

    def test_distribute_by_class_and_preserve_metadata(self):
        original=self.rosters();before=deepcopy(original)
        result=self.plan('班级\t学号\t姓名\t性别\t平时成绩\tQ1\tQ2\n甲班\t001\t测试甲\t女\t\t0\t\n乙班\t003\t测试丙\t男\t83\t2\t3',original)
        self.assertEqual(original,before)
        self.assertEqual(result['summary'],dict(matched=1,new=1,skipped=0))
        a,b=result['rosters']
        self.assertEqual([a['id'],b['id']],['a','b'])
        self.assertEqual(a['report_notes'],before[0]['report_notes'])
        self.assertEqual(a['custom'],7)
        self.assertEqual(a['students'][0]['memo'],'保留备注')
        self.assertEqual(a['students'][0]['scores'],['0','6'])
        self.assertEqual(a['students'][0]['usual'],'81')
        self.assertEqual(b['students'][0],dict(before[1]['students'][0],enrollment='正常'))
        self.assertEqual(b['students'][1]['student_id'],'003')
        self.assertTrue(result['preview'][0].startswith('甲班'))
        self.assertIn('匹配更新',result['preview'][0])
        self.assertIn('新增',result['preview'][1])

    def test_id_only_score_headers_match_across_classes(self):
        result=self.plan('学号\tQ2\t平时分\n002\t0\t80\n001\t5.5\t')
        self.assertEqual(result['summary']['matched'],2)
        a,b=result['rosters']
        self.assertEqual(a['students'][0]['scores'],['4','5.5'])
        self.assertEqual(a['students'][0]['usual'],'81')
        self.assertEqual(b['students'][0]['scores'],['5','0'])
        self.assertEqual(b['students'][0]['usual'],'80')

    def test_class_aliases_and_csv_quoted_name(self):
        for alias in ['教学班','班级名称','班级']:
            result=self.plan(f'{alias},学号,姓名,性别\n甲班,003,"测试,三",女')
            self.assertEqual(result['rosters'][0]['students'][1]['name'],'测试,三')
            self.assertEqual(result['rosters'][0]['students'][1]['scores'],['',''])

    def test_blank_score_row_is_not_reused(self):
        original=self.rosters()
        orphan=dict(student_id='',name='',gender='',usual='0',scores=['1',''],memo='待确认身份')
        original[0]['students'][1]=deepcopy(orphan)
        result=self.plan('班级\t学号\t姓名\n甲班\t003\t测试丙',original)
        self.assertEqual(result['rosters'][0]['students'][1],dict(orphan,enrollment='正常'))
        self.assertEqual(result['rosters'][0]['students'][2]['student_id'],'003')
        self.assertEqual(len(original[0]['students']),2)

    def test_unusable_or_conflicting_rows_abort_transaction(self):
        cases=[
            '班级\t学号\t姓名\n不明班\t003\t测试丙',
            '班级\t学号\t姓名\n不明班\t\t',
            '班级\t学号\t姓名\n甲班\t002\t测试乙',
            '学号\t姓名\n001\t其他姓名',
            '学号\tQ1\n003\t1',
            '班级\t姓名\tQ1\n甲班\t测试丙\t1',
            '班级\t学号\t姓名\tQ1\n甲班\t\t测试丙\t1',
            '学号\tQ1\n001\t2\n001\t3',
            '学号\tQ1\n001\t2\n002\t3\n\t4',
        ]
        for source in cases:
            original=self.rosters();before=deepcopy(original)
            with self.subTest(source=source):
                with self.assertRaises(ValueError):self.plan(source,original)
                self.assertEqual(original,before)

    def test_existing_duplicate_ids_and_class_names_rejected(self):
        original=self.rosters()
        original[1]['students'][0]['student_id']='００１'
        with self.assertRaisesRegex(ValueError,'重复'):self.plan('学号\tQ1\n001\t0',original)
        original=self.rosters();original[1]['class_name']='甲班'
        with self.assertRaisesRegex(ValueError,'重复'):self.plan('学号\tQ1\n001\t0',original)

    def test_duplicate_or_unknown_question_headers_rejected(self):
        for source in ['学号\tQ1\tQ1\n001\t2\t3','学号\tQ9\n001\t1','学号\t姓名\t学生姓名\n001\t测试甲\t测试甲']:
            with self.assertRaises(ValueError):self.plan(source)

    def test_headerless_identity_matches_existing_ids(self):
        result=self.plan('001\t测试甲\t女\n002\t测试乙\t男')
        self.assertEqual(result['summary']['matched'],2)
        self.assertEqual(result['rosters'][0]['students'][0]['scores'],['4','6'])
        with self.assertRaises(ValueError):self.plan('003\t测试丙\t女')

    def test_preview_limited_and_reserved_rows_skipped(self):
        source='班级\t学号\t姓名\n甲班\t\t\n'+'\n'.join(f'甲班\t{100+i}\t测试{i}' for i in range(12))
        result=self.plan(source)
        self.assertEqual(result['summary'],dict(new=12,matched=0,skipped=1))
        self.assertEqual(len(result['preview']),8)
        self.assertTrue(all('甲班' in row for row in result['preview']))

    def test_existing_score_overflow_not_truncated(self):
        original=self.rosters();original[0]['students'][0]['scores']=['4','6','9']
        result=self.plan('学号\tQ1\n001\t2',original)
        self.assertEqual(result['rosters'][0]['students'][0]['scores'],['2','6','9'])

    def test_question_identifiers_resolve_actual_order(self):
        result=self.plan('学号\tQ3(10)\n001\t8',question_ids=['Q1','Q3'])
        self.assertEqual(result['rosters'][0]['students'][0]['scores'],['4','8'])


    def test_enrollment_columns_preserved_and_defaulted(self):
        original=self.rosters();original[0]['students'][0]['enrollment']='重修'
        result=self.plan('班级\t学号\t修读性质\n甲班\t001\t\n乙班\t002\t1\n乙班\t003\t否\n甲班\t004\t',original)
        a,b=result['rosters']
        self.assertEqual(a['students'][0]['enrollment'],'重修')
        self.assertEqual(a['students'][1]['enrollment'],'正常')
        self.assertEqual(b['students'][0]['enrollment'],'重修')
        self.assertEqual(b['students'][1]['enrollment'],'正常')
        self.assertNotIn('enrollment',original[1]['students'][0])
        self.assertIn('重修',result['preview'][0])


if __name__=='__main__':unittest.main()
