import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

class WindowsReviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch=tempfile.TemporaryDirectory()
        cls.env=patch.dict(os.environ,{'APPDATA':cls.scratch.name})
        cls.env.start()
        from windows_app import GradeWindowsApp
        cls.app=GradeWindowsApp()
        cls.app.update()
    @classmethod
    def tearDownClass(cls):
        cls.app.destroy();cls.env.stop();cls.scratch.cleanup()
    def config(self):
        return dict(course_name='模拟课程',class_name='审核测试',term='模拟学期',student_count=2,usual_weight=.3,final_weight=.7,
            output_dir=self.scratch.name,question_types=[dict(name='选择题',count=2,points='2、3'),dict(name='证明题',count=1,points='5')],
            target_points=[dict(name='目标1',question_ids='Q1-Q3')],knowledge_points=[],statistics_sections=['overview','question'],
            report_info={'teacher':'模拟教师','threshold':'0.650'},students=[
                dict(student_id='T001',name='模拟学生一',gender='女',usual='90',scores=['1','2','4']),
                dict(student_id='T002',name='模拟学生二',gender='男',usual='80',scores=['2','3','5'])])
    def test_00_clean(self):
        self.assertEqual(self.app.students,[])
        self.assertEqual(self.app.course_var.get(),'')
        self.assertIn('审核版',str(self.app.autosave_draft_path()))
    def test_preview_and_missing(self):
        c=self.app;c.apply_config_dict(self.config());c.notebook.select(3);c.update();c.refresh_statistics();c.update()
        self.assertTrue(c.statistics_data);self.assertEqual(len(c.statistics_document),2)
        self.assertTrue(c.statistics_image.width()>100)
        import pypdfium2
        d=pypdfium2.PdfDocument(c.statistics_data);self.assertEqual(len(d),2);d.close()
        c.show_statistics_page(1);self.assertEqual(c.statistics_page_menu.current(),1)
        c.students[0].scores[0]='';c.refresh_statistics();self.assertFalse(c.statistics_data)
        self.assertFalse(c.has_complete_exam(c.students[0]));self.assertEqual(c.student_values(0,c.students[0])[5],'')
        c.apply_config_dict({**self.config(),'statistics_sections':[]});c.refresh_statistics();self.assertFalse(c.statistics_data)
        self.assertTrue(all(not v.get() for v in c.selected_sections.values()))
    def test_edit_and_save(self):
        c=self.app;c.apply_config_dict(self.config());c.notebook.select(2);c.update()
        c.entry_only.set(True);c.apply_entry_display();c.update()
        self.assertNotIn('final',c.student_table['displaycolumns'])
        self.assertIn('q:Q1',c.student_table['displaycolumns'])
        c.student_table.start_edit('0','q:Q1');c.update()
        entry=c.student_table._entry;self.assertIsNotNone(entry)
        entry.delete(0,'end');entry.insert(0,'0');c.live_table_edit(c.student_table)
        c.save_autosaved_draft()
        saved=json.loads(c.autosave_draft_path().read_text())
        self.assertEqual(saved['students'][0]['scores'][0],'0')
        self.assertEqual(saved['report_info']['teacher'],'模拟教师')
        c.commit_editors();c.entry_scale.set('放大');c.apply_entry_display()
        self.assertEqual(c.entry_font_size,14)
        c.student_table.start_edit('0','q:Q3');c.update();self.assertIsNotNone(c.student_table._entry)
        c.commit_editors()
    def test_type_remap(self):
        from windows_app import QuestionType
        c=self.app;c.apply_config_dict(self.config())
        with patch('windows_review_ui.messagebox.askokcancel',return_value=True):
            c.change_types([QuestionType('证明题',1,'5')],{0:1})
        self.assertEqual(c.students[0].scores,['4'])
        self.assertEqual(c.students[1].scores,['5'])
        self.assertEqual(c.target_items[0].question_ids,'Q1')
    def test_import_roster_preserves_grades(self):
        c=self.app;c.apply_config_dict(self.config());before=copy.deepcopy(c.students)
        with patch('windows_review_ui.messagebox.askokcancel',return_value=True),patch('windows_review_ui.messagebox.showerror') as error:
            c.review_student_import('学号\t姓名\t性别\nT001\t修改姓名\t女')
            error.assert_not_called()
        self.assertEqual(c.students[0].name,'修改姓名')
        self.assertEqual(c.students[0].scores,before[0].scores)
        self.assertEqual(c.students[1],before[1])
    def test_zero_weight_and_reports(self):
        c=self.app;config=self.config();config.update(usual_weight=0,final_weight=1)
        c.apply_config_dict(config)
        self.assertEqual(c.total_score(c.students[0]),7)
        self.assertEqual(c._build_config(True)['usual_weight'],0)
        c.refresh_attainment()
        self.assertIn('综合达成度',c.attainment_summary_text.get('1.0','end'))
        for kind,ext in [('score_sheet','xlsx'),('docx','docx')]:
            path=Path(self.scratch.name)/('review.'+ext)
            with patch('windows_review_ui.filedialog.asksaveasfilename',return_value=str(path)),patch('windows_review_ui.messagebox.showinfo'),patch('windows_review_ui.messagebox.showerror') as error:
                c.generate_products(kind);error.assert_not_called()
            self.assertTrue(path.is_file())

    def test_multiclass_switch_merge_and_notes(self):
        from windows_app import StudentRow
        c=self.app;c.apply_config_dict(self.config());c.notebook.select(2);c.update()
        first=c.active_class_id
        c.report_editors['reflection'].insert('1.0','第一班意见')
        c.student_table.start_edit('0','q:Q1');c.update()
        c.student_table._entry.delete(0,'end');c.student_table._entry.insert(0,'0')
        c.add_teaching_class('第二班');second=c.active_class_id
        self.assertNotEqual(first,second);self.assertEqual(c.students,[])
        self.assertEqual(c.report_editors['reflection'].get('1.0','end-1c'),'')
        c.students=[StudentRow('T003','模拟学生三','女','85',['2','2','4']),StudentRow('','','','',['','',''])]
        c.student_count_var.set('2');c.reload_student_table()
        c.report_editors['reflection'].insert('1.0','第二班意见')
        single=c._output_config()
        self.assertNotIn('class_rosters',single);self.assertNotIn('class_names',single)
        self.assertEqual([s['student_id'] for s in single['students']],['T003',''])
        c.report_scope.set('all');c.report_scope_changed()
        self.assertEqual(c.report_editors['reflection'].get('1.0','end-1c'),'')
        c.report_editors['reflection'].insert('1.0','合并意见')
        combined=c._output_config()
        self.assertEqual(combined['class_scope'],'all')
        self.assertEqual(combined['class_names'],['审核测试','第二班'])
        self.assertEqual(len(combined['students']),4)
        self.assertEqual(combined['students'][0]['scores'][0],'0')
        self.assertEqual(combined['students'][2]['class_name'],'第二班')
        self.assertEqual(combined['report_info']['reflection'],'合并意见')
        self.assertEqual(c.students[0].student_id,'T003')
        c.report_scope.set('current');c.report_scope_changed()
        self.assertEqual(c.report_editors['reflection'].get('1.0','end-1c'),'第二班意见')
        c.switch_teaching_class(first)
        self.assertEqual(c.students[0].scores[0],'0')
        self.assertEqual(c.report_editors['reflection'].get('1.0','end-1c'),'第一班意见')
        c.save_autosaved_draft();saved=json.loads(c.autosave_draft_path().read_text())
        c.reset_for_new_subject();c.apply_config_dict(saved)
        self.assertEqual(len(c.class_rosters),2);self.assertEqual(c.active_class_id,first)
        self.assertEqual(c.combined_notes['reflection'],'合并意见')

    def test_multiclass_question_changes(self):
        from windows_app import StudentRow,QuestionType
        c=self.app;c.apply_config_dict(self.config());first=c.active_class_id
        c.add_teaching_class('迁移测试班');second=c.active_class_id
        c.students=[StudentRow('T004','模拟学生四','男','90',['2','1','3'])];c.student_count_var.set('1');c.reload_student_table()
        with patch('windows_review_ui.messagebox.askokcancel',return_value=True):
            c.change_types([QuestionType('证明题',1,'5')],{0:1})
        self.assertEqual(c.students[0].scores,['3'])
        c.switch_teaching_class(first)
        self.assertEqual([s.scores for s in c.students],[['4'],['5']])
        self.assertEqual(c.target_items[0].question_ids,'Q1')
        c.switch_teaching_class(second);self.assertEqual(c.students[0].scores,['3'])

    def test_multiclass_import_only_current(self):
        c=self.app;c.apply_config_dict(self.config());first=c.active_class_id
        first_scores=copy.deepcopy([s.scores for s in c.students])
        c.add_teaching_class('同步测试班')
        incoming=self.config();incoming['students']=copy.deepcopy(incoming['students'][:1]);incoming['students'][0]['student_id']='T005'
        c.apply_imported_workbook(incoming)
        self.assertEqual(c.class_var.get(),'同步测试班')
        self.assertEqual(c.students[0].student_id,'T005')
        with self.assertRaises(ValueError):c.apply_imported_workbook(dict(incoming,class_scope='all'))
        bad=copy.deepcopy(incoming);bad['question_types'][0]['points']='4'
        with self.assertRaises(ValueError):c.apply_imported_workbook(bad)
        c.switch_teaching_class(first)
        self.assertEqual([s.scores for s in c.students],first_scores)
        self.assertEqual(c.students[0].student_id,'T001')

if __name__=='__main__':unittest.main()
