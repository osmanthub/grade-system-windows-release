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
    def setUp(self):
        # Unanticipated modal dialogs must fail CI promptly rather than hang.
        self.callback_errors=[]
        previous=self.app.report_callback_exception
        self.app.report_callback_exception=lambda kind,value,trace:self.callback_errors.append(str(value))
        self.addCleanup(setattr,self.app,'report_callback_exception',previous)
        for name in ['showinfo','showwarning','showerror','askokcancel','askyesno','askyesnocancel','askretrycancel']:
            blocker=patch('tkinter.messagebox.'+name,side_effect=AssertionError('Unexpected modal dialog: '+name))
            blocker.start();self.addCleanup(blocker.stop)
    def tearDown(self):
        self.assertEqual(self.callback_errors,[],f'Tk callback errors: {self.callback_errors}')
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

    def test_three_classes_and_removal(self):
        c=self.app;c.apply_config_dict(self.config())
        c.add_teaching_class('第二班');c.add_teaching_class('第三班')
        self.assertEqual(len(c.class_rosters),3)
        with patch('windows_review_ui.messagebox.askyesno',return_value=True),patch('windows_review_ui.messagebox.showerror') as error:
            c.remove_teaching_class()
            error.assert_not_called()
        self.assertEqual(len(c.class_rosters),2)
        self.assertEqual(c.class_var.get(),'审核测试')
        self.assertEqual(c.students[1].scores,['2','3','5'])
        self.assertTrue(list((c.subject_draft_dir()/'移除教学班前').glob('*.json')))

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
        incoming=self.config();incoming['class_name']='同步测试班（模拟学期）';incoming['students']=copy.deepcopy(incoming['students'][:1]);incoming['students'][0]['student_id']='T005'
        c.apply_imported_workbook(incoming)
        self.assertEqual(c.class_var.get(),'同步测试班')
        self.assertEqual(c.students[0].student_id,'T005')
        with self.assertRaises(ValueError):c.apply_imported_workbook(dict(incoming,class_scope='all'))
        saved=copy.deepcopy(c._build_config(True))
        for key,bad_value in [('class_name','审核测试'),('class_name','同步测试班（其他学期）'),('course_name','另一门课程')]:
            wrong=copy.deepcopy(incoming);wrong[key]=bad_value
            with patch.object(c,'backup_course') as backup:
                with self.assertRaises(ValueError):c.apply_imported_workbook(wrong)
                backup.assert_not_called()
            self.assertEqual(c._build_config(True),saved)
        # ASCII parentheses from an Excel editor identify the same term.
        c.apply_imported_workbook(dict(incoming,class_name='同步测试班(模拟学期)'))
        bad=copy.deepcopy(incoming);bad['question_types'][0]['points']='4'
        with self.assertRaises(ValueError):c.apply_imported_workbook(bad)
        c.switch_teaching_class(first)
        self.assertEqual([s.scores for s in c.students],first_scores)
        self.assertEqual(c.students[0].student_id,'T001')

    def test_external_snapshot_keeps_original_multiclass_draft(self):
        from windows_app import StudentRow
        c=self.app;c.apply_config_dict(self.config());first=c.active_class_id
        c.add_teaching_class('原课程第二班');c.students=[StudentRow('T006','模拟学生六','女','83',['1','3','5'])]
        c.student_count_var.set('1');c.reload_student_table()
        original_id=c.current_subject_id
        self.assertTrue(c.save_autosaved_draft())
        original_path=c.autosave_draft_path();original=json.loads(original_path.read_text())
        source=Path(self.scratch.name)/'external-course.json'
        source.write_text(json.dumps(self.config(),ensure_ascii=False),encoding='utf-8')
        c.apply_config_file(source)
        self.assertNotEqual(c.current_subject_id,original_id)
        self.assertEqual(len(c.class_rosters),1)
        self.assertTrue(c.save_autosaved_draft())
        retained=json.loads(original_path.read_text())
        self.assertEqual(retained['class_rosters'],original['class_rosters'])
        self.assertEqual(len(retained['class_rosters']),2)
        self.assertEqual(retained['active_class_id'],original['active_class_id'])
        c.load_subject_draft(original_id)
        self.assertEqual(len(c.class_rosters),2)
        self.assertEqual(c.students[0].student_id,'T006')
        c.switch_teaching_class(first)
        self.assertEqual(c.students[0].student_id,'T001')

    def test_external_snapshot_stops_on_failed_save_or_combined_output(self):
        c=self.app;c.apply_config_dict(self.config());c.add_teaching_class('保存失败测试班')
        original_id=c.current_subject_id;before=copy.deepcopy(c._build_config(True))
        source=Path(self.scratch.name)/'external-safe.json'
        source.write_text(json.dumps(self.config(),ensure_ascii=False),encoding='utf-8')
        with patch.object(c,'save_autosaved_draft',return_value=False):
            with self.assertRaises(OSError):c.apply_config_file(source)
        self.assertEqual(c.current_subject_id,original_id)
        self.assertEqual(c._build_config(True),before)
        source.write_text(json.dumps(dict(self.config(),class_scope='all'),ensure_ascii=False),encoding='utf-8')
        with patch.object(c,'save_autosaved_draft') as save:
            with self.assertRaises(ValueError):c.apply_config_file(source)
            save.assert_not_called()
        self.assertEqual(c.current_subject_id,original_id)
        self.assertEqual(c._build_config(True),before)

    def test_broken_multiclass_draft_does_not_change_active_subject(self):
        c=self.app;c.apply_config_dict(self.config());c.add_teaching_class('坏档保护测试班')
        original_id=c.current_subject_id;before=copy.deepcopy(c._build_config(True))
        self.assertTrue(c.save_autosaved_draft())
        empty=copy.deepcopy(before);empty['class_rosters']=[]
        duplicate=copy.deepcopy(before);duplicate['class_rosters'][1]['id']=duplicate['class_rosters'][0]['id']
        missing_students=copy.deepcopy(before);missing_students['class_rosters'][1]['students']='损坏数据'
        for index,damaged in enumerate([empty,duplicate,missing_students]):
            damaged_id=f'broken-multi-{index}'
            damaged_path=c.autosave_draft_path(damaged_id)
            damaged_path.write_text(json.dumps(damaged,ensure_ascii=False),encoding='utf-8')
            original_bytes=damaged_path.read_bytes()
            with patch('windows_review_ui.messagebox.showerror') as error:
                c.load_subject_draft(damaged_id);error.assert_called_once()
            self.assertEqual(c.current_subject_id,original_id)
            self.assertEqual(c._build_config(True),before)
            self.assertTrue(c.save_autosaved_draft())
            self.assertEqual(damaged_path.read_bytes(),original_bytes)
        saved=json.loads(c.autosave_draft_path(original_id).read_text())
        self.assertEqual(saved['class_rosters'],before['class_rosters'])

    def test_basic_settings_safe_rows_and_navigation(self):
        c=self.app;c.apply_config_dict(self.config());c.notebook.select(0);c.update()
        original=copy.deepcopy(c.students)
        c.settings_class_name.set('基本设置第一班');c.settings_class_rows.set('1')
        with patch('windows_review_ui.messagebox.showinfo'):
            c.class_apply_button.invoke()
        self.assertEqual(c.students,original)
        self.assertEqual(c.class_var.get(),'基本设置第一班')
        c.settings_class_rows.set('4');c.class_apply_button.invoke()
        self.assertEqual(len(c.students),4);self.assertEqual(c.students[:2],original)
        self.assertEqual(c.students[2].scores,['','',''])
        c.basic_next_button.invoke();self.assertEqual(c.notebook.index(c.notebook.select()),1)
        c.notebook.select(0);c.basic_entry_button.invoke();self.assertEqual(c.notebook.index(c.notebook.select()),2)
        for width,height in [(1320,860),(1160,720)]:
            c.geometry(f'{width}x{height}');c.notebook.select(0);c.update()
            for control in [c.class_apply_button,c.class_add_button,c.basic_next_button,c.basic_entry_button]:
                self.assertLessEqual(control.winfo_rootx()+control.winfo_width(),c.winfo_rootx()+c.winfo_width())
                self.assertLessEqual(control.winfo_rooty()+control.winfo_height(),c.winfo_rooty()+c.winfo_height())
        c.geometry('1320x860')

    def test_basic_settings_three_class_full_workflow(self):
        from statistics_pdf import preview_statistics
        from zipfile import ZipFile
        c=self.app;config=self.config();config.update(students=[],student_count=0)
        c.apply_config_dict(config);c.notebook.select(0);c.update()
        ids=[]
        for index in range(3):
            name=f'流程第{index+1}班'
            if index:
                c.class_add_button.invoke()
                c.settings_class_name.set(name);c.class_apply_button.invoke()
                self.assertEqual(c.students,[])
            else:
                c.settings_class_name.set(name);c.settings_class_rows.set(str(len(c.students)));c.class_apply_button.invoke()
            ids.append(c.active_class_id)
            c.settings_class_rows.set('1');c.class_apply_button.invoke()
            c.basic_entry_button.invoke();c.update()
            with patch('windows_review_ui.messagebox.askokcancel',return_value=True),patch('windows_review_ui.messagebox.showerror') as error:
                c.review_student_import(f'学号\t姓名\t性别\nFLOW{index}\t模拟流程学生{index}\t女')
                error.assert_not_called()
            row=next(i for i,x in enumerate(c.students) if x.student_id==f'FLOW{index}')
            for column,value in [('usual',str(80+index)),('q:Q1','1'),('q:Q2','2'),('q:Q3',str(3+index))]:
                c.on_table_edit(c.student_table,str(row),column,value)
            c.notebook.select(0);c.update()
            values=c.class_settings_table.item(ids[-1],'values')
            self.assertEqual(tuple(map(int,values[2:])),(1,1,1))
            result=preview_statistics(c._output_config());self.assertTrue(result['exportable']);self.assertEqual(result['complete'],1)
        third=copy.deepcopy(c._build_config(True)['class_rosters'][2])
        c.class_settings_table.selection_set(ids[0]);c.settings_class_selected();c.update()
        self.assertEqual(c.students[0].student_id,'FLOW0')
        c.report_scope.set('all');c.report_scope_changed()
        all_config=c._output_config();self.assertEqual(all_config['class_names'],['流程第1班','流程第2班','流程第3班'])
        self.assertEqual(preview_statistics(all_config)['complete'],3)
        for scope in ['all','current']:
            c.report_scope.set(scope);c.report_scope_changed()
            for kind,ext in [('score_sheet','xlsx'),('docx','docx')]:
                path=Path(self.scratch.name)/f'workflow-{scope}.{ext}'
                with patch('windows_review_ui.filedialog.asksaveasfilename',return_value=str(path)),patch('windows_review_ui.messagebox.showinfo'),patch('windows_review_ui.messagebox.showerror') as error:
                    c.generate_products(kind);error.assert_not_called()
                self.assertTrue(path.is_file())
                with ZipFile(path) as z:xml=''.join(z.read(n).decode('utf-8') for n in z.namelist() if n.endswith('.xml'))
                self.assertIn('FLOW0',xml)
                self.assertEqual('FLOW2' in xml,scope=='all')
            with patch('windows_review_ui.messagebox.showinfo') as info,patch('windows_review_ui.messagebox.showerror') as error:
                c.generate_products('xlsx');error.assert_not_called()
            workbook=Path(info.call_args[0][1]);self.assertTrue(workbook.is_file())
            with ZipFile(workbook) as z:xml=''.join(z.read(n).decode('utf-8') for n in z.namelist() if n.endswith('.xml'))
            self.assertIn('FLOW0',xml);self.assertEqual('FLOW2' in xml,scope=='all')
        self.assertEqual(c._build_config(True)['class_rosters'][2],third)
        c.save_autosaved_draft();saved=json.loads(c.autosave_draft_path().read_text())
        c.apply_config_dict(self.config());self.assertEqual(len(c.class_rosters),1)
        self.assertEqual(preview_statistics(c._output_config())['complete'],2)
        c.apply_config_dict(saved);self.assertEqual(len(c.class_rosters),3)
        c.switch_teaching_class(ids[2]);self.assertEqual(c.students[0].student_id,'FLOW2')
        self.assertEqual(c.students[0].scores,['1','2','5'])

    def test_combined_entry_routes_edits_paste_and_restore(self):
        from windows_app import StudentRow
        c=self.app;c.apply_config_dict(self.config());first=c.active_class_id
        c.add_teaching_class('合班录入二班');second=c.active_class_id
        c.students=[StudentRow('COM2','模拟合班学生二','男','80',['1','2','3'])]
        c.student_count_var.set('1');c.reload_student_table()
        c.add_teaching_class('合班录入三班');third=c.active_class_id
        c.add_student();c.switch_teaching_class(first)
        c.notebook.select(2);c.update();c.entry_scope.set('all');c.entry_scope_changed();c.update()
        self.assertEqual(len(c.student_table.get_children()),4)
        self.assertIsNotNone(c.frozen_class_table)
        self.assertEqual(c.frozen_class_table.item('2','values'),('合班录入二班',))
        self.assertNotIn('class',c.student_table.editable_columns)
        self.assertEqual(c.report_scope.get(),'current')
        c.on_table_edit(c.student_table,'1','q:Q1','0')
        c.on_table_edit(c.student_table,'2','q:Q3','4')
        c.on_table_edit(c.student_table,'2','enrollment','重修')
        c.student_table.start_edit('2','usual');c.update()
        c.student_table._entry.delete(0,'end');c.student_table._entry.insert(0,'91')
        # Radio changes its variable before committing the last edit.
        c.entry_scope.set('current');c.entry_scope_changed();c.update()
        self.assertEqual(c.students[0].usual,'90')
        self.assertEqual(next(r for r in c.class_rosters if r['id']==second)['students'][0]['usual'],'91')
        c.entry_scope.set('all');c.entry_scope_changed();c.update()
        with patch('windows_review_ui.messagebox.askokcancel',return_value=True),patch('windows_review_ui.messagebox.showerror') as error:
            c.review_student_import('班级\t学号\t姓名\t性别\t平时成绩\tQ1\tQ2\tQ3\n合班录入三班\tCOM3\t模拟合班学生三\t女\t88\t2\t3\t5')
            c.review_student_import('学号\tQ2\nT001\t1\nCOM2\t3')
            error.assert_not_called()
        before=copy.deepcopy(c._build_config(True)['class_rosters'])
        with patch('windows_review_ui.messagebox.showerror') as error:
            c.review_student_import('学号\t姓名\nUNKNOWN\t无法归班');error.assert_called_once()
        self.assertEqual(c._build_config(True)['class_rosters'],before)
        with patch('windows_review_ui.messagebox.showinfo') as info:
            c.add_student();c.delete_student();self.assertEqual(info.call_count,2)
        self.assertEqual(c._build_config(True)['class_rosters'],before)
        with self.assertRaises(ValueError):c.apply_imported_workbook(self.config())
        self.assertEqual(len(c._output_config()['students']),2)
        c.report_scope.set('all');c.report_scope_changed()
        self.assertEqual(len(c._output_config()['students']),4)
        c.save_autosaved_draft();saved=json.loads(c.autosave_draft_path().read_text())
        self.assertEqual(saved['entry_scope'],'all')
        c.apply_config_dict(saved);self.assertEqual(c._build_config(True)['class_rosters'],before)
        c.switch_teaching_class(second);self.assertEqual(c.entry_scope.get(),'current')
        self.assertEqual(c.students[0].scores,['1','3','4']);self.assertEqual(c.students[0].usual,'91')
        self.assertEqual(c.students[0].enrollment,'重修')
        c.switch_teaching_class(third);self.assertEqual(c.students[0].student_id,'COM3')
        self.assertEqual(c.students[0].scores,['2','3','5'])
        c.entry_scope.set('all');c.entry_scope_changed();c.notebook.select(0);c.update()
        self.assertEqual(c.entry_scope.get(),'current')
        self.assertTrue(list((c.subject_draft_dir()/'合班导入前').glob('*.json')))

    def test_enrollment_filter_persists_without_hiding_entry_rows(self):
        from statistics_pdf import preview_statistics
        c=self.app;c.apply_config_dict(self.config());c.notebook.select(2);c.update()
        self.assertEqual(c.enrollment_scope.get(),'regular')
        c.on_table_edit(c.student_table,'1','enrollment','重修')
        for scope in ['regular','retake','all']:
            c.enrollment_scope.set(scope);c.enrollment_scope_changed()
            self.assertEqual(len(c.students),2)
            self.assertEqual(len(c._output_config()['students']),2)
            result=preview_statistics(c._output_config())
            self.assertEqual(result['roster'],2 if scope=='all' else 1)
        c.enrollment_scope.set('retake');c.enrollment_scope_changed();c.save_autosaved_draft()
        saved=json.loads(c.autosave_draft_path().read_text())
        c.apply_config_dict(saved)
        self.assertEqual(c.enrollment_scope.get(),'retake')
        self.assertEqual(c.students[1].enrollment,'重修')
        c.enrollment_scope.set('all')
        config=self.config();config['students'][1].update(enrollment='重修',usual='',scores=['','',''])
        c.apply_config_dict(config)
        self.assertEqual(c.enrollment_scope.get(),'regular')
        result=preview_statistics(c._output_config())
        self.assertTrue(result['exportable']);self.assertEqual(result['complete'],1)
        self.assertEqual(len(c.students),2)
        c.enrollment_scope.set('all');c.refresh_attainment()
        self.assertIn('学生 1 人',c.attainment_summary_text.get('1.0','end'))

    def test_instant_class_buttons_rename_and_three_class_reopen(self):
        c=self.app;config=self.config();config.update(class_name='',students=[],student_count=0)
        c.apply_config_dict(config);c.notebook.select(0);c.update()
        c.combined_notes['reflection']='保留合并意见'
        c.class_add_button.invoke();c.update()
        self.assertEqual([r['class_name'] for r in c.class_rosters],['教学班 1','教学班 2'])
        self.assertEqual(c.class_var.get(),'教学班 2')
        self.assertTrue(c.settings_name_entry.selection_present())
        c.settings_class_name.set('直接编辑第二班')
        c.class_add_button.invoke();c.update()
        self.assertEqual([r['class_name'] for r in c.class_rosters],['教学班 1','直接编辑第二班','教学班 3'])
        self.assertEqual(c.class_settings_table.selection(),(c.active_class_id,))
        self.assertIn('3',c.class_count_text.get())
        self.assertEqual(c.combined_notes['reflection'],'保留合并意见')
        c.save_autosaved_draft();saved=json.loads(c.autosave_draft_path().read_text())
        c.reset_for_new_subject();c.apply_config_dict(saved)
        self.assertEqual(len(c.class_rosters),3);self.assertEqual(c.class_var.get(),'教学班 3')
        self.assertEqual(c.combined_notes['reflection'],'保留合并意见')
        import tkinter as tk
        page=c.nametowidget(c.notebook.tabs()[0])
        canvas=next(child for child in page.winfo_children() if isinstance(child,tk.Canvas))
        canvas.yview_moveto(1);c.update()
        self.assertTrue(c.class_add_button.winfo_ismapped());self.assertTrue(c.class_remove_button.winfo_ismapped())
        self.assertLess(c.class_add_button.winfo_rooty(),canvas.winfo_rooty())
        canvas.yview_moveto(0)
        for width,height in [(1320,860),(1160,720)]:
            c.geometry(f'{width}x{height}');c.update()
            for button in [c.class_add_button,c.class_remove_button]:
                self.assertTrue(button.winfo_ismapped())
                self.assertLessEqual(button.winfo_rooty()+button.winfo_height(),c.winfo_rooty()+c.winfo_height())
        c.geometry('1320x860')

    def test_empty_class_delete_locks_and_preserves_other_data(self):
        from windows_app import StudentRow
        c=self.app;c.apply_config_dict(self.config());first=c.active_class_id
        original=copy.deepcopy(c.students);c.combined_notes['reflection']='删除空班也保留'
        c.add_teaching_class('锁定测试空班');second=c.active_class_id
        c.students=[StudentRow('','','','',['','',''])];c.student_count_var.set('1');c.reload_student_table()
        c.refresh_class_settings();self.assertFalse(c.class_remove_button.instate(['disabled']))
        for field,value in [('student_id','ID'),('name','姓名'),('gender','女'),('usual','0'),('enrollment','重修'),('scores',['0','',''])]:
            blank=StudentRow('','','','',['','','']);setattr(blank,field,value);c.students=[blank]
            c.refresh_class_settings();self.assertTrue(c.class_remove_button.instate(['disabled']))
            self.assertTrue(c.class_delete_status.get().startswith('不能删除'))
            with patch('windows_review_ui.messagebox.showinfo') as info,patch('windows_review_ui.messagebox.askyesno') as confirmation:
                c.remove_teaching_class();info.assert_called_once();confirmation.assert_not_called()
            self.assertEqual(len(c.class_rosters),2)
        c.students=[StudentRow('','','','',['','',''])]
        c.report_editors['reflection'].insert('1.0','已有单班教师意见');c.refresh_class_settings()
        self.assertTrue(c.class_remove_button.instate(['disabled']))
        with patch('windows_review_ui.messagebox.showinfo'),patch('windows_review_ui.messagebox.askyesno') as confirmation:
            c.remove_teaching_class();confirmation.assert_not_called()
        c.report_editors['reflection'].delete('1.0','end');c.refresh_class_settings()
        before=copy.deepcopy(c._build_config(True))
        with patch('windows_review_ui.messagebox.askyesno',return_value=False) as confirmation:
            c.remove_teaching_class()
            self.assertEqual(confirmation.call_args.kwargs['default'],'no')
            self.assertIn('锁定测试空班',confirmation.call_args.args[1])
        self.assertEqual(c._build_config(True),before)
        with patch('windows_review_ui.messagebox.askyesno',return_value=True):c.remove_teaching_class()
        self.assertEqual(c.active_class_id,first);self.assertEqual(c.students,original)
        self.assertEqual(c.combined_notes['reflection'],'删除空班也保留')
        self.assertTrue(c.class_remove_button.instate(['disabled']))
        with patch('windows_review_ui.messagebox.showinfo'),patch('windows_review_ui.messagebox.askyesno') as confirmation:
            c.remove_teaching_class();confirmation.assert_not_called()
        self.assertTrue(list((c.subject_draft_dir()/'移除教学班前').glob('*.json')))

    def test_live_class_rename_switch_close_and_duplicate_protection(self):
        c=self.app;c.apply_config_dict(self.config());first=c.active_class_id
        c.add_teaching_class('第二班');c.add_teaching_class('第三班');third=c.active_class_id
        c.notebook.select(0);c.update()
        c.settings_class_rows.set('5')
        c.settings_class_name.set('第三班即时改名')
        self.assertEqual(c.settings_class_rows.get(),'5')
        self.assertEqual(c.class_var.get(),'第三班即时改名')
        self.assertEqual(c.class_settings_table.item(third,'values')[0],'第三班即时改名')
        c.class_settings_table.selection_set(first);c.settings_class_selected();c.update()
        self.assertEqual(next(r for r in c.class_rosters if r['id']==third)['class_name'],'第三班即时改名')
        c.switch_teaching_class(third)
        c.settings_class_name.set('关闭前直接改名')
        with patch.object(c,'destroy') as destroy:c.on_close();destroy.assert_called_once()
        saved=json.loads(c.autosave_draft_path().read_text())
        self.assertEqual(next(r for r in saved['class_rosters'] if r['id']==third)['class_name'],'关闭前直接改名')
        c.apply_config_dict(saved)
        self.assertEqual(c.settings_class_name.get(),'关闭前直接改名')
        c.settings_class_name.set('审核测试')
        c.refresh_class_settings();c.save_autosaved_draft()
        self.assertEqual(c.settings_class_name.get(),'审核测试')
        self.assertIn('已存在',c.class_name_status.get())
        self.assertEqual(c.class_var.get(),'关闭前直接改名')
        c.switch_teaching_class(first)
        self.assertEqual(c.class_var.get(),'审核测试')
        self.assertEqual(next(r for r in c.class_rosters if r['id']==third)['class_name'],'关闭前直接改名')

    def test_delete_subject_requires_save_and_backup(self):
        c=self.app;c.apply_config_dict(self.config());c.add_teaching_class('整课删除测试班')
        c.combined_notes['reflection']='整课合并意见';c.save_autosaved_draft()
        original_id=c.current_subject_id;path=c.autosave_draft_path();old_bytes=path.read_bytes()
        with patch('windows_review_ui.messagebox.askyesno',return_value=False) as confirm,patch.object(c,'save_autosaved_draft') as save,patch.object(c,'backup_course') as backup:
            c.delete_current_subject();save.assert_not_called();backup.assert_not_called()
            self.assertEqual(confirm.call_args.kwargs['default'],'no')
            self.assertIn('备份',confirm.call_args.args[1])
        self.assertEqual(path.read_bytes(),old_bytes)
        with patch('windows_review_ui.messagebox.askyesno',return_value=True),patch.object(c,'save_autosaved_draft',return_value=False),patch.object(c,'backup_course') as backup,patch('windows_review_ui.messagebox.showerror'):
            c.delete_current_subject();backup.assert_not_called()
        self.assertEqual(path.read_bytes(),old_bytes);self.assertEqual(c.current_subject_id,original_id)
        with patch('windows_review_ui.messagebox.askyesno',return_value=True),patch.object(c,'backup_course',side_effect=OSError('模拟备份失败')),patch('windows_review_ui.messagebox.showerror') as error:
            c.delete_current_subject();error.assert_called_once()
        self.assertTrue(path.exists());self.assertEqual(c.current_subject_id,original_id)
        before=json.loads(path.read_text());folder=c.subject_draft_dir()/'删除科目前'
        with patch('windows_review_ui.messagebox.askyesno',return_value=True):c.delete_current_subject()
        self.assertFalse(path.exists());self.assertNotEqual(c.current_subject_id,original_id)
        backups=[json.loads(p.read_text()) for p in folder.glob(original_id+'_*.json')]
        self.assertTrue(backups)
        self.assertEqual(backups[-1]['class_rosters'],before['class_rosters'])
        self.assertEqual(backups[-1]['combined_notes']['reflection'],'整课合并意见')

    def test_feedback_ui_copy_save_privacy_and_session_restore(self):
        import codecs
        c=self.app;c.apply_config_dict(self.config());c.notebook.select(2);c.update()
        before=copy.deepcopy(c._build_config(True))
        if c.feedback_window is not None and c.feedback_window.winfo_exists():c.feedback_window.destroy()
        c.feedback_window=None
        with patch('windows_review_ui.platform.win32_ver',return_value=('11','10.0.22631','','')):
            c.feedback_button.invoke();c.update()
        self.assertIn('v2.3.4',c.title());self.assertIn('v2.3.4',c.feedback_window.title())
        self.assertEqual(c.feedback_stage.get(),'成绩录入')
        self.assertEqual(c.feedback_type.get(),'使用问题')
        c.feedback_type.set('改进建议')
        c.feedback_problem.insert('1.0','建议放大录入格。')
        c.feedback_steps.insert('1.0','打开录入页，然后选择一个单元格。')
        c.feedback_expected.insert('1.0','希望看清当前录入位置。')
        c.feedback_copy_button.invoke();c.update()
        text=c.clipboard_get()
        self.assertIn('版本：v2.3.4',text);self.assertIn('系统：Windows 11 10.0.22631',text)
        self.assertIn('本地时间：',text);self.assertIn('使用环节：成绩录入',text)
        self.assertIn('反馈类型：改进建议',text);self.assertIn('建议放大录入格。',text)
        self.assertIn('微信',c.feedback_notice.get())
        self.assertIn('将使用反馈发给作者',c.feedback_window.title())
        self.assertIn('将使用反馈发给作者',text)
        self.assertIn('发给作者',c.feedback_notice.get())
        for private in ['模拟课程','审核测试','模拟学期','模拟教师','T001','T002','模拟学生一',self.scratch.name]:self.assertNotIn(private,text)
        destination=Path(self.scratch.name)/'feedback-ui.txt'
        with patch('windows_review_ui.filedialog.asksaveasfilename',return_value=str(destination)) as choose:
            c.feedback_save_button.invoke()
            self.assertRegex(choose.call_args.kwargs['initialfile'],r'v2\.3\.4_\d{8}_\d{6}\.txt$')
        self.assertIn('发给作者',c.feedback_notice.get())
        self.assertTrue(destination.read_bytes().startswith(codecs.BOM_UTF8))
        self.assertEqual(destination.read_text(encoding='utf-8-sig'),text)
        c.close_feedback();c.update();self.assertEqual(c.feedback_window.state(),'withdrawn')
        c.feedback_button.invoke();c.update()
        self.assertEqual(c.feedback_text(),text)
        self.assertEqual(c._build_config(True),before)
        c.save_autosaved_draft();saved=json.loads(c.autosave_draft_path().read_text())
        self.assertNotIn('建议放大录入格',json.dumps(saved,ensure_ascii=False))
        c.close_feedback()

    def test_feedback_required_field_current_page_and_all_pages_button(self):
        from windows_review_ui import FEEDBACK_STAGES
        c=self.app;c.apply_config_dict(self.config())
        c.geometry('1160x720');c.update()
        self.addCleanup(c.geometry,'1320x860')
        for index in range(5):
            c.notebook.select(index);c.update()
            self.assertTrue(c.feedback_button.winfo_ismapped())
            self.assertLessEqual(c.feedback_button.winfo_rooty()+c.feedback_button.winfo_height(),c.winfo_rooty()+c.winfo_height())
            if c.feedback_window is not None and c.feedback_window.winfo_exists():c.feedback_window.destroy()
            c.feedback_window=None;c.feedback_button.invoke();c.update()
            self.assertEqual(c.feedback_stage.get(),FEEDBACK_STAGES[index+1])
            c.feedback_window.geometry('650x620');c.update()
            for widget in (c.feedback_copy_button,c.feedback_save_button,c.feedback_problem,c.feedback_steps,c.feedback_expected):
                self.assertTrue(widget.winfo_ismapped(),str(widget))
                self.assertGreater(widget.winfo_height(),10)
            c.close_feedback()
        c.open_feedback();c.clipboard_clear();c.clipboard_append('反馈未填写前的剪贴板')
        c.feedback_copy_button.invoke()
        self.assertEqual(c.clipboard_get(),'反馈未填写前的剪贴板')
        self.assertIn('请填写',c.feedback_notice.get())
        with patch('windows_review_ui.filedialog.asksaveasfilename') as choose:
            c.feedback_save_button.invoke();choose.assert_not_called()
        c.feedback_problem.insert('1.0','测试取消保存。')
        with patch('windows_review_ui.filedialog.asksaveasfilename',return_value=''):
            c.feedback_save_button.invoke()
        self.assertEqual(c.feedback_problem.get('1.0','end-1c'),'测试取消保存。')
        c.close_feedback()

    def test_public_sample_three_class_empty_course_walkthrough(self):
        from backend_generate import make_questions,make_groups,invert_groups
        from course_report import analyze
        from statistics_pdf import preview_statistics
        source=Path(__file__).resolve().parents[1]/'docs'/'审核示例_v2.3.4'/'模拟成绩_三班.txt'
        sample=source.read_text(encoding='utf-8-sig')
        c=self.app;c.reset_for_new_subject();c.notebook.select(0);c.update()
        self.assertEqual(c.students,[]);self.assertEqual(c.question_types,[])
        self.assertEqual(len(c.class_rosters),1)
        c.course_var.set('公开审核示例课程');c.term_var.set('模拟学期')
        c.output_dir_var.set(self.scratch.name)
        c.usual_weight_var.set('0.30');c.final_weight_var.set('0.70')
        class_ids=[]
        for index,name in enumerate(['示例一班','示例二班','示例三班']):
            if index:c.class_add_button.invoke();c.update()
            c.settings_class_name.set(name);c.settings_class_rows.set('0');c.class_apply_button.invoke()
            class_ids.append(c.active_class_id)
            self.assertEqual(c.students,[])
        self.assertEqual([r['class_name'] for r in c.class_rosters],['示例一班','示例二班','示例三班'])
        c.basic_next_button.invoke();c.update()
        self.assertEqual(c.notebook.index(c.notebook.select()),1)
        c.add_question_type()
        for column,value in [('name','计算题'),('count','3'),('points','20、30、50')]:
            c.on_table_edit(c.question_type_table,'0',column,value)
        self.assertEqual([q['max_score'] for q in c.question_scores],[20,30,50])
        for index,(name,questions) in enumerate([('目标一','Q1-Q2'),('目标二','Q3')]):
            c.add_target()
            c.on_table_edit(c.target_table,str(index),'name',name)
            c.on_table_edit(c.target_table,str(index),'question_ids',questions)
        c.commit_editors();c.notebook.select(0);c.update();c.basic_entry_button.invoke();c.update()
        self.assertEqual(c.notebook.index(c.notebook.select()),2)
        c.entry_scope.set('all');c.entry_scope_changed();c.update()
        self.assertEqual(c.student_table.get_children(),())
        c.clipboard_clear();c.clipboard_append(sample)
        with patch('windows_review_ui.messagebox.askokcancel',return_value=True) as confirm,patch('windows_review_ui.messagebox.showerror') as error:
            c.paste_students_from_clipboard();error.assert_not_called();confirm.assert_called_once()
        c.update()
        self.assertEqual(len(c.student_table.get_children()),6)
        self.assertEqual([len(r['students']) for r in c.class_rosters],[2,2,2])
        self.assertEqual([c.frozen_class_table.item(str(i),'values')[0] for i in range(6)],['示例一班']*2+['示例二班']*2+['示例三班']*2)
        self.assertEqual(c.class_rosters[1]['students'][1]['scores'][0],'0')
        self.assertEqual(c.class_rosters[2]['students'][1]['student_id'],'T006')
        self.assertEqual(c.class_rosters[2]['students'][1]['enrollment'],'重修')
        self.assertEqual(c.enrollment_scope.get(),'regular')
        self.assertEqual(preview_statistics(c._output_config())['roster'],1)
        c.report_scope.set('all');c.report_scope_changed();c.notebook.select(3);c.update()
        output=c._output_config();result=preview_statistics(output)
        self.assertEqual(output['class_names'],['示例一班','示例二班','示例三班'])
        self.assertEqual(len(output['students']),6)
        self.assertEqual(result['roster'],5);self.assertEqual(result['complete'],5)
        self.assertEqual(result['total'],'78.60 分');self.assertTrue(result['exportable'])
        self.assertIn('78.60',c.statistics_summary.get())
        questions=make_questions(output['question_types']);qids={q.qid for q in questions}
        targets=make_groups(output['target_points'],qids,'课程目标')
        knowledge=make_groups(output['knowledge_points'],qids,'知识点')
        report=analyze(output,questions,invert_groups(knowledge),targets)
        self.assertEqual(len(report.students),5);self.assertAlmostEqual(float(report.attainment),0.786,places=6)
        c.notebook.select(4);c.update();c.refresh_attainment()
        self.assertIn('综合达成度 0.786',c.attainment_summary_text.get('1.0','end'))
        c.save_autosaved_draft();subject_id=c.current_subject_id;c.load_subject_draft(subject_id)
        self.assertEqual([r['id'] for r in c.class_rosters],class_ids)
        self.assertEqual([len(r['students']) for r in c.class_rosters],[2,2,2])
        self.assertEqual(c.class_rosters[2]['students'][1]['enrollment'],'重修')

class HeadlessRoutingTest(unittest.TestCase):
    def test_feedback_formatter_is_explicit_and_requires_problem(self):
        from windows_review_ui import format_review_feedback
        metadata=dict(version='2.3.4',system='Windows 11 10.0.22631',local_time='2026-12-13 10:00:00',stage='基本设置',category='使用问题')
        with self.assertRaises(ValueError):format_review_feedback(**metadata,problem='  ')
        text=format_review_feedback(**metadata,problem='找不到按钮。')
        self.assertIn('版本：v2.3.4',text)
        self.assertIn('操作步骤：\n未填写',text);self.assertIn('期望结果：\n未填写',text)
        self.assertIn('不会自动发送',text);self.assertIn('请勿填写真实学生信息',text)

    def test_empty_class_record_guard_preserves_zero_and_notes(self):
        from windows_review_ui import ReviewFeatures
        blank=dict(student_id='',name='',gender='',usual='',scores=['',''],enrollment='正常')
        self.assertFalse(ReviewFeatures.class_contains_record([blank,blank],{}))
        for changes in [dict(student_id='1'),dict(name='姓名'),dict(gender='女'),dict(usual=0),dict(scores=[0,'']),dict(enrollment='重修')]:
            self.assertTrue(ReviewFeatures.class_contains_record([dict(blank,**changes)],{}))
        self.assertTrue(ReviewFeatures.class_contains_record([blank],{'reflection':'单班意见'}))

    def test_combined_model_writes_only_origin_class(self):
        from types import SimpleNamespace
        from windows_app import StudentRow
        from windows_review_ui import ReviewFeatures
        first=StudentRow('HEAD1','模拟甲','女','80',['1'])
        second=StudentRow('HEAD2','模拟乙','男','90',['2'],'重修')
        rows=[dict(id='a',students=[dict(student_id='HEAD1',scores=['1'])]),dict(id='b',students=[dict(student_id='HEAD2',scores=['2'])])]
        table=object()
        model=SimpleNamespace(student_table=table,entry_rows=[('a',0,first),('b',0,second)],active_class_id='a',class_rosters=rows,question_scores=[dict(qid='Q1')])
        ReviewFeatures.update_model_value(model,table,1,'q:Q1','0')
        self.assertEqual(first.scores,['1']);self.assertEqual(rows[1]['students'][0]['scores'],['0'])
        self.assertEqual(rows[1]['students'][0]['enrollment'],'重修')
        ReviewFeatures.update_model_value(model,table,0,'usual','85')
        self.assertEqual(first.usual,'85');self.assertEqual(second.usual,'90')

if __name__=='__main__':unittest.main()
