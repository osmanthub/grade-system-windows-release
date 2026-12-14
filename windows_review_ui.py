"""Windows review interface. Course storage is kept in the review app directory."""
from __future__ import annotations
import copy
import json
import math
import os
import platform
import tempfile
import uuid
import unicodedata
from pathlib import Path
from datetime import datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from backend_generate import run as run_backend_generation, safe_filename, make_questions, make_groups, invert_groups
from statistics_pdf import preview_statistics, SECTIONS
from windows_scroll import PageScroll
from student_import_plan import run_payload

FEEDBACK_STAGES=('安装与启动','基本设置','题型与目标','成绩录入','成绩统计报告','课程目标达成度分析','其他')
FEEDBACK_TYPES=('使用问题','改进建议','结果有误','其他')

def format_review_feedback(version,system,local_time,stage,category,problem,steps='',expected=''):
    """Explicit fields only: never inspect course models, files, accounts or logs."""
    if not str(problem).strip():raise ValueError('请填写“问题或建议”后再复制或保存。')
    return '\n'.join([
        '学生一体化成绩系统 · 同事审核版使用反馈',
        f'版本：v{version}',f'系统：{system}',f'本地时间：{local_time}',
        f'使用环节：{stage}',f'反馈类型：{category}','',
        '问题或建议：',str(problem).strip(),'',
        '操作步骤：',str(steps).strip() or '未填写','',
        '期望结果：',str(expected).strip() or '未填写','',
        '请勿填写真实学生信息。请通过微信将使用反馈发给作者。',
        '本反馈由使用者主动复制或保存，程序不会自动发送。',''])

class ReviewFeatures:
    def _build_ui(self):
        self.class_rosters=[{'id':str(uuid.uuid4()),'class_name':self.class_var.get(),'students':[], 'report_notes':{}}]
        self.active_class_id=self.class_rosters[0]['id']
        self.combined_notes={}
        self.report_scope=tk.StringVar(value='current')
        self.enrollment_scope=tk.StringVar(value='regular')
        self.scope_label=tk.StringVar(value='当前班')
        self._notes_owner=self.active_class_id
        self._loading_classes=False
        self.review_fields = {k: tk.StringVar(value='0.650' if k == 'threshold' else '') for k in
            ['assessment_date','threshold','teacher','signature_date']}
        self.report_editors = {}
        self.selected_sections = {key:tk.BooleanVar(value=True) for key in SECTIONS}
        self.entry_scale = tk.StringVar(value='标准')
        self.entry_only = tk.BooleanVar(value=False)
        self.entry_scope = tk.StringVar(value='current')
        self.entry_rows=[]
        self._table_combined=False
        self.frozen_class_table=None
        self.entry_location = tk.StringVar(value='点击单元格后双击或按 Enter 开始录入。')
        self.save_status = tk.StringVar(value='自动保存已就绪')
        self.entry_font_size = 11
        self.statistics_data = b''
        self.statistics_document = None
        self.stats_page = 0
        self.preview_job = None
        self._unreadable_draft = False
        self.page_scroll=PageScroll(self)
        super()._build_ui()
        self._class_toolbar()
        self.notebook.bind('<<NotebookTabChanged>>', self.tab_changed)
        for variable in self.review_fields.values(): variable.trace_add('write',lambda *_:self.schedule_autosave())
        # Reserve space before the notebook, whose requested size can exceed a laptop screen.
        status=ttk.Frame(self);status.pack(side='bottom',before=self.notebook,fill='x',padx=16,pady=(0,4))
        self.feedback_button=ttk.Button(status,text='使用反馈',command=self.open_feedback)
        self.feedback_button.pack(side='right')
        ttk.Label(status,textvariable=self.save_status,anchor='w').pack(side='left',fill='x',expand=True)
        self.feedback_window=None

    def open_feedback(self):
        if self.feedback_window is not None and self.feedback_window.winfo_exists():
            self.feedback_window.deiconify();self.feedback_window.lift();self.feedback_problem.focus_set();return
        dialog=tk.Toplevel(self);self.page_scroll.watch(dialog);self.feedback_window=dialog
        dialog.title(f'将使用反馈发给作者 · 同事审核版 v{APP_VERSION}')
        dialog.geometry('730x690');dialog.minsize(650,620);dialog.transient(self)
        dialog.protocol('WM_DELETE_WINDOW',self.close_feedback)
        release,version,*_=platform.win32_ver()
        system='Windows '+(' '.join(x for x in (release,version) if x) or '（系统版本未提供）')
        self.feedback_metadata=dict(version=APP_VERSION,system=system,local_time=datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        frame=ttk.Frame(dialog,padding=16);frame.pack(fill='both',expand=True)
        ttk.Label(frame,text='将使用反馈发给作者',font=('Microsoft YaHei UI',14,'bold')).pack(anchor='w')
        ttk.Label(frame,text=f"同事审核版 v{APP_VERSION}　{system}\n本地时间：{self.feedback_metadata['local_time']}",wraplength=660).pack(anchor='w',pady=(4,10))
        ttk.Label(frame,text='请勿填写真实学生信息。请通过微信将使用反馈发给作者。\n只包含下方填写内容和版本、系统版本、本地时间；不读取成绩、文件路径、账号或日志，不会自动发送。',wraplength=660,foreground='#765018').pack(fill='x',pady=(0,10))
        selectors=ttk.Frame(frame);selectors.pack(fill='x',pady=(0,8));selectors.columnconfigure(1,weight=1);selectors.columnconfigure(3,weight=1)
        page=self.notebook.index(self.notebook.select())
        self.feedback_stage=tk.StringVar(value=FEEDBACK_STAGES[page+1] if 0<=page<5 else '其他')
        self.feedback_type=tk.StringVar(value='使用问题')
        for column,title,variable,values in [(0,'使用环节',self.feedback_stage,FEEDBACK_STAGES),(2,'反馈类型',self.feedback_type,FEEDBACK_TYPES)]:
            ttk.Label(selectors,text=title).grid(row=0,column=column,padx=(0,6))
            ttk.Combobox(selectors,textvariable=variable,values=values,state='readonly',width=19).grid(row=0,column=column+1,sticky='ew',padx=(0,10))
        buttons=ttk.Frame(frame);buttons.pack(side='bottom',fill='x',pady=(6,0))
        self.feedback_notice=tk.StringVar()
        ttk.Label(frame,textvariable=self.feedback_notice,foreground='#765018',wraplength=600).pack(side='bottom',fill='x',pady=(7,3))
        fields=[]
        for title,height in [('问题或建议（必填）',3),('操作步骤（选填）',2),('期望结果（选填）',2)]:
            ttk.Label(frame,text=title).pack(anchor='w',pady=(5,2))
            holder=ttk.Frame(frame);holder.pack(fill='both',expand=True)
            editor=tk.Text(holder,height=height,wrap='word',undo=True,font=('Microsoft YaHei UI',10))
            scroll=ttk.Scrollbar(holder,orient='vertical',command=editor.yview);scroll._vertical_view=editor;editor.configure(yscrollcommand=scroll.set)
            scroll.pack(side='right',fill='y');editor.pack(side='left',fill='both',expand=True);fields.append(editor)
        self.feedback_problem,self.feedback_steps,self.feedback_expected=fields
        self.feedback_copy_button=ttk.Button(buttons,text='复制反馈',command=self.copy_feedback);self.feedback_copy_button.pack(side='left',padx=(0,8))
        self.feedback_save_button=ttk.Button(buttons,text='保存为 TXT…',command=self.save_feedback);self.feedback_save_button.pack(side='left')
        ttk.Button(buttons,text='关闭',command=self.close_feedback).pack(side='right')
        self.feedback_problem.focus_set()

    def feedback_text(self):
        return format_review_feedback(**self.feedback_metadata,stage=self.feedback_stage.get(),category=self.feedback_type.get(),
            problem=self.feedback_problem.get('1.0','end-1c'),steps=self.feedback_steps.get('1.0','end-1c'),expected=self.feedback_expected.get('1.0','end-1c'))

    def copy_feedback(self):
        try:
            text=self.feedback_text();self.clipboard_clear();self.clipboard_append(text)
            self.feedback_notice.set('已复制。请在微信中粘贴，将使用反馈发给作者。')
        except ValueError as exc:self.feedback_notice.set(str(exc));self.feedback_problem.focus_set()
        except tk.TclError:self.feedback_notice.set('未能复制，请重试或保存为 TXT。')

    def save_feedback(self):
        try:text=self.feedback_text()
        except ValueError as exc:self.feedback_notice.set(str(exc));self.feedback_problem.focus_set();return
        filename=f'学生成绩系统_使用反馈_v{APP_VERSION}_{datetime.now():%Y%m%d_%H%M%S}.txt'
        path=filedialog.asksaveasfilename(parent=self.feedback_window,title='保存使用反馈',initialfile=filename,defaultextension='.txt',filetypes=[('文本文件','*.txt')])
        if not path:return
        try:
            Path(path).write_text(text,encoding='utf-8-sig')
            self.feedback_notice.set('已保存使用反馈。请用微信把 TXT 文件发给作者。')
        except OSError:self.feedback_notice.set('保存失败，请检查保存位置后重试。')

    def close_feedback(self):
        if self.feedback_window is not None:self.feedback_window.withdraw()

    def _basic_settings_tab(self,parent):
        outer,content=self._scrollable_tab(parent)
        self._heading(content,'基本设置','先设置课程和第一个教学班，再设置题型与目标。只有多个教学班时才需要新增；各班共用课程参数。')
        common=self._section(content,'课程与评价参数（各教学班共用）')
        common.columnconfigure(1,weight=1);common.columnconfigure(3,weight=1)
        fields=[('课程名称',self.course_var),('学期',self.term_var),('平时分权重',self.usual_weight_var),('期末权重',self.final_weight_var),('输出目录',self.output_dir_var)]
        for i,(label,var) in enumerate(fields):
            ttk.Label(common,text=label).grid(row=i//2,column=i%2*2,sticky='w',padx=6,pady=4)
            entry=ttk.Entry(common,textvariable=var)
            entry.grid(row=i//2,column=i%2*2+1,sticky='ew',padx=6,pady=4)
            self.basic_entries.append(entry);self._bind_basic_entry_navigation(entry)
        ttk.Button(common,text='选择输出文件夹',command=self.choose_output_dir).grid(row=2,column=3,sticky='e',padx=6)
        section=self._section(content,'教学班设置')
        class_bar=ttk.Frame(outer,padding=(16,8,16,3))
        class_bar.pack(side='top',fill='x',before=outer.winfo_children()[0])
        class_actions=ttk.Frame(class_bar);class_actions.pack(fill='x',pady=(0,5))
        self.class_add_button=ttk.Button(class_actions,text='新增教学班',command=self.add_class_from_settings);self.class_add_button.pack(side='left',padx=(0,8))
        self.class_remove_button=ttk.Button(class_actions,text='删除所选班',command=self.remove_teaching_class);self.class_remove_button.pack(side='left',padx=(0,12))
        self.class_count_text=tk.StringVar(value='共 1 个教学班')
        ttk.Label(class_actions,textvariable=self.class_count_text,font=('Microsoft YaHei UI',10,'bold')).pack(side='left')
        self.class_delete_status=tk.StringVar()
        ttk.Label(class_bar,textvariable=self.class_delete_status,foreground='#765018',wraplength=940).pack(anchor='w',pady=(0,2))
        ttk.Label(section,text='选择一行切换录入班；录入行数只增加空白行。需要减少时，请到录入页核对后删除学生。',foreground='#666666',wraplength=940).pack(anchor='w',pady=(0,5))
        tableframe=ttk.Frame(section);tableframe.pack(fill='x')
        self.class_settings_table=ttk.Treeview(tableframe,columns=('name','rows','roster','exam','usual'),show='headings',height=3,selectmode='browse')
        for key,title,width in [('name','教学班',260),('rows','录入行数',100),('roster','有效名单',100),('exam','期末录全',100),('usual','平时已录',100)]:
            self.class_settings_table.heading(key,text=title);self.class_settings_table.column(key,width=width,minwidth=70,stretch=True)
        scroll=ttk.Scrollbar(tableframe,orient='vertical',command=self.class_settings_table.yview)
        scroll._vertical_view=self.class_settings_table
        self.class_settings_table.configure(yscrollcommand=scroll.set);scroll.pack(side='right',fill='y');self.class_settings_table.pack(fill='x',expand=True)
        self.class_settings_table.bind('<<TreeviewSelect>>',self.settings_class_selected)
        edit=ttk.Frame(section);edit.pack(fill='x',pady=7);edit.columnconfigure(1,weight=1)
        self._updating_class_name=False;self._class_name_dirty=False
        self.settings_class_name=tk.StringVar(value=self.class_var.get());self.settings_class_rows=tk.StringVar(value=self.student_count_var.get())
        self.class_name_status=tk.StringVar()
        ttk.Label(edit,text='当前班名称').grid(row=0,column=0,padx=(0,6))
        self.settings_name_entry=ttk.Entry(edit,textvariable=self.settings_class_name,width=25);self.settings_name_entry.grid(row=0,column=1,sticky='ew',padx=(0,8))
        ttk.Label(edit,text='预留录入行数').grid(row=0,column=2,padx=(0,6))
        self.settings_rows_entry=ttk.Entry(edit,textvariable=self.settings_class_rows,width=7);self.settings_rows_entry.grid(row=0,column=3,padx=(0,8))
        self.class_apply_button=ttk.Button(edit,text='保存班名与行数',command=self.apply_class_settings);self.class_apply_button.grid(row=0,column=4)
        ttk.Label(edit,textvariable=self.class_name_status,foreground='#9b3d22').grid(row=1,column=0,columnspan=5,sticky='w')
        self.settings_class_name.trace_add('write',self.class_name_edited)
        actions=ttk.Frame(section);actions.pack(fill='x')
        self.basic_next_button=ttk.Button(actions,text='下一步 · 题型与目标',command=lambda:self.navigate_from_settings(1));self.basic_next_button.pack(side='right',padx=(8,0))
        self.basic_entry_button=ttk.Button(actions,text='去录入当前班',command=lambda:self.navigate_from_settings(2));self.basic_entry_button.pack(side='right')
        form=self._section(content,'报告封面与达成标准')
        form.columnconfigure(1,weight=1);form.columnconfigure(3,weight=1)
        for index,(key,label) in enumerate([('teacher','任课教师'),('assessment_date','考评日期'),('signature_date','复核日期'),('threshold','达成标准')]):
            ttk.Label(form,text=label).grid(row=index//2,column=index%2*2,padx=8,pady=5,sticky='w')
            ttk.Entry(form,textvariable=self.review_fields[key],width=28).grid(row=index//2,column=index%2*2+1,padx=8,pady=5,sticky='ew')
        archive=self._section(content,'课程流程文件')
        ttk.Label(archive,textvariable=self.course_archive_var,foreground='#666666',wraplength=940).pack(fill='x')
        actions=ttk.Frame(archive);actions.pack(fill='x',pady=5)
        ttk.Button(actions,text='打开课程文件夹',command=self.open_current_course_folder).pack(side='left',padx=(0,8))
        ttk.Button(actions,text='打开最近课程',command=self.open_recent_course_config).pack(side='left')
        return outer

    def settings_class_selected(self,event=None):
        selected=self.class_settings_table.selection()
        if selected and selected[0]!=self.active_class_id:self.switch_teaching_class(selected[0])

    def refresh_class_settings(self):
        if not hasattr(self,'class_settings_table') or self._loading_classes:return
        table=self.class_settings_table
        ids={r['id'] for r in self.class_rosters}
        for old in table.get_children():
            if old not in ids:table.delete(old)
        for roster in self.class_rosters:
            students=self.students if roster['id']==self.active_class_id else self._students_from_rows(roster['students'])
            valid=[s for s in students if str(s.student_id).strip() and str(s.name).strip()]
            def usual_valid(student):
                try:return math.isfinite(float(student.usual)) and 0<=float(student.usual)<=100
                except (TypeError,ValueError):return False
            values=(self.class_var.get() if roster['id']==self.active_class_id else roster['class_name'],len(students),len(valid),sum(self.has_complete_exam(x) for x in valid),sum(usual_valid(x) for x in valid))
            if table.exists(roster['id']):table.item(roster['id'],values=values)
            else:table.insert('','end',iid=roster['id'],values=values)
        if table.selection()!=(self.active_class_id,):table.selection_set(self.active_class_id)
        table.see(self.active_class_id)
        focus=self.focus_get()
        changed=getattr(self,'_settings_owner',None)!=self.active_class_id
        self._settings_owner=self.active_class_id
        if changed or (not self._class_name_dirty and focus is not self.settings_name_entry):
            self._updating_class_name=True
            try:self.settings_class_name.set(self.class_var.get())
            finally:self._updating_class_name=False
            if changed:self._class_name_dirty=False;self.class_name_status.set('')
        if changed or focus is not self.settings_rows_entry:self.settings_class_rows.set(str(len(self.students)))
        reason=self.class_deletion_reason()
        self.class_count_text.set(f'共 {len(self.class_rosters)} 个教学班')
        self.class_delete_status.set('不能删除：'+reason if reason else '当前为空班，可删除；预留的空白录入行不算数据。')
        self.class_remove_button.configure(state='disabled' if reason else 'normal')

    def class_name_edited(self,*_):
        if self._updating_class_name or self._loading_classes:return
        if getattr(self,'_settings_owner',None)!=self.active_class_id:return
        name=self.settings_class_name.get().strip()
        if not name:
            self._class_name_dirty=True;self.class_name_status.set('班名不能为空，暂保留原班名。');return
        if any(r['id']!=self.active_class_id and r['class_name'].strip()==name for r in self.class_rosters):
            self._class_name_dirty=True;self.class_name_status.set('该班名已存在，暂保留原班名。');return
        self._class_name_dirty=False;self.class_name_status.set('')
        if name==self.class_var.get():return
        self.class_var.set(name);self._active_class()['class_name']=name
        pending_rows=self.settings_class_rows.get()
        self._sync_class_controls();self.settings_class_rows.set(pending_rows);self.schedule_autosave()

    def apply_class_settings(self):
        self.leave_combined_entry()
        name=self.settings_class_name.get().strip()
        try:
            rows=int(self.settings_class_rows.get())
            if rows<0 or rows>10000:raise ValueError()
        except ValueError:
            messagebox.showerror('行数未应用','请填写 0 到 10000 之间的整数。');return False
        if not name or any(r['id']!=self.active_class_id and r['class_name'].strip()==name for r in self.class_rosters):
            messagebox.showerror('班名未应用','教学班名称不能为空，也不能与已有教学班重名。');return False
        self.commit_editors();self.class_var.set(name)
        if rows<len(self.students):
            messagebox.showinfo('保留已有学生','行数小于已有录入行数，已保留所有学生。需要减少时，请在成绩录入页选中并删除。')
        self.student_count_var.set(str(max(rows,len(self.students))))
        self.apply_student_count()
        self._capture_class_state();self._sync_class_controls()
        return self.save_autosaved_draft()

    def apply_student_count(self):
        self.leave_combined_entry()
        self.commit_editors()
        try:rows=max(0,min(10000,int(self.student_count_var.get())))
        except ValueError:rows=len(self.students)
        while len(self.students)<rows:self.students.append(StudentRow('','','','',['']*len(self.question_scores)))
        self.student_count_var.set(str(len(self.students)))
        self.reload_student_table();self.recalculate_and_reload();self.schedule_autosave()

    def add_class_from_settings(self):
        if not self.settings_class_name.get().strip():self.settings_class_name.set(self.next_class_name())
        if self.apply_class_settings():self.add_teaching_class()

    def next_class_name(self,start=1):
        used={r['class_name'].strip() for r in self.class_rosters}
        number=start
        while f'教学班 {number}' in used:number+=1
        return f'教学班 {number}'

    @staticmethod
    def class_contains_record(students,notes):
        def filled(value):return value is not None and bool(str(value).strip())
        for row in students:
            if any(filled(row.get(key)) for key in ('student_id','name','gender','usual')):return True
            if any(filled(value) for value in row.get('scores',[])):return True
            if str(row.get('enrollment') or '').strip() not in ('','正常'):return True
        return any(filled(value) for value in notes.values())

    def class_deletion_reason(self):
        if len(self.class_rosters)<2:return '最后一个教学班必须保留。'
        active=self._active_class()
        students=[dict(student_id=s.student_id,name=s.name,gender=s.gender,usual=s.usual,scores=s.scores,enrollment=s.enrollment) for s in self.students]
        notes=active.get('report_notes',{})
        if self._notes_owner==self.active_class_id:
            notes={key:editor.get('1.0','end-1c') for key,editor in self.report_editors.items()}
        if self.class_contains_record(students,notes):return '所选班已有学生信息、成绩、重修标记或单班教师意见。'
        return ''

    def navigate_from_settings(self,index):
        if self.apply_class_settings():self.notebook.select(index)

    def _score_entry_tab(self,parent):
        frame=ttk.Frame(parent,padding=6)
        scope=ttk.Frame(frame);scope.pack(fill='x',pady=(0,6))
        ttk.Label(scope,text='录入范围').pack(side='left',padx=(0,8))
        ttk.Radiobutton(scope,text='当前班',variable=self.entry_scope,value='current',command=self.entry_scope_changed).pack(side='left')
        ttk.Radiobutton(scope,text='合班录入',variable=self.entry_scope,value='all',command=self.entry_scope_changed).pack(side='left',padx=(0,12))
        ttk.Label(scope,text='班级列固定显示；统计与报告范围由顶部单独选择。',foreground='#666666').pack(side='left')
        toolbar=ttk.Frame(frame);toolbar.pack(fill='x',pady=(0,6))
        for title,command in [('批量导入学生信息',self.paste_students_from_clipboard),('新增学生',self.add_student),('删除学生',self.delete_student),('另存学生成绩单',lambda:self.generate_products('score_sheet'))]:
            ttk.Button(toolbar,text=title,command=command).pack(side='left',padx=3)
        files=ttk.Menubutton(toolbar,text='Excel 与文件');files.pack(side='left',padx=3)
        menu=tk.Menu(files,tearoff=False);files.configure(menu=menu)
        for label,action in [('从 Excel 同步成绩',self.import_from_excel),('导出完整 Excel 工作簿',self.export_scores_to_excel),('选择输出文件夹',self.choose_output_dir)]: menu.add_command(label=label,command=action)
        scale=ttk.Combobox(toolbar,textvariable=self.entry_scale,values=['紧凑','标准','放大'],state='readonly',width=5)
        scale.pack(side='right',padx=3);scale.bind('<<ComboboxSelected>>',lambda _:self.apply_entry_display())
        ttk.Checkbutton(toolbar,text='仅看录入列',variable=self.entry_only,command=self.apply_entry_display).pack(side='right',padx=5)
        footer=ttk.Frame(frame);footer.pack(side='bottom',fill='x',pady=4)
        ttk.Label(footer,textvariable=self.entry_location).pack(side='left')
        ttk.Label(footer,text='Shift＋滚轮 横移　中键拖动　↑ ↓ 换学生　Tab 下一格').pack(side='right')
        self.student_table_container=ttk.Frame(frame);self.student_table_container.pack(fill='both',expand=True)
        self.student_table=None
        self.student_xscroll=ttk.Scrollbar(self.student_table_container,orient='horizontal')
        self.student_yscroll=ttk.Scrollbar(self.student_table_container,orient='vertical')
        self.configure_student_table()
        return frame

    def combined_entry(self):
        return hasattr(self,'entry_scope') and self.entry_scope.get()=='all'

    def entry_scope_changed(self):
        # The radio variable changes before the command; live edits have already
        # used the previous row mapping, so commit against that mapping first.
        self.commit_editors();self._capture_class_state()
        self.configure_student_table();self.schedule_autosave()

    def leave_combined_entry(self):
        if self.combined_entry():
            self.commit_editors();self.entry_scope.set('current');self.configure_student_table()

    def configure_student_table(self):
        if getattr(self,'student_table',None):self.student_table._destroy_entry(commit=True)
        if getattr(self,'frozen_class_table',None):self.frozen_class_table.destroy();self.frozen_class_table=None
        self._table_combined=self.combined_entry()
        super().configure_student_table()
        self.student_table_container.master._vertical_view=self.student_table
        if self.combined_entry():
            self.frozen_class_table=ttk.Treeview(self.student_table_container,columns=('class',),show='headings',height=18,style='Scores.Treeview',selectmode='none')
            self.frozen_class_table.heading('class',text='所属教学班（只读）')
            self.frozen_class_table.column('class',width=160,minwidth=120,stretch=False)
            self.frozen_class_table.grid(row=0,column=0,sticky='ns')
            self.student_table.grid(row=0,column=1,sticky='nsew');self.student_yscroll.grid(row=0,column=2,sticky='ns')
            self.student_xscroll.grid(row=1,column=1,sticky='ew')
            self.student_table_container.columnconfigure(0,weight=0);self.student_table_container.columnconfigure(1,weight=1)
            self.student_table.configure(yscrollcommand=self.sync_entry_scroll)
            self.student_yscroll.configure(command=self.student_table.yview)
            self.frozen_class_table._vertical_view=self.student_table
            self.frozen_class_table.bind('<Button-1>',lambda e:'break')
        else:
            self.student_table_container.columnconfigure(0,weight=1);self.student_table_container.columnconfigure(1,weight=0)
        self.student_xscroll.configure(command=self._move_entry_x)
        self.student_yscroll.configure(command=self._move_entry_y)
        self.reload_student_table();self.apply_entry_display(commit=False)

    def _move_entry_x(self,*args):
        self.student_table._destroy_entry(commit=True)
        self.student_table.xview(*args)

    def _move_entry_y(self,*args):
        self.student_table._destroy_entry(commit=True)
        self.student_table.yview(*args)

    def sync_entry_scroll(self,first,last):
        self.student_yscroll.set(first,last)
        if self.frozen_class_table:self.frozen_class_table.yview_moveto(first)

    def reload_student_table(self):
        if not getattr(self,'student_table',None):return
        self.entry_rows=[]
        if self.combined_entry():
            for roster in self.class_rosters:
                students=self.students if roster['id']==self.active_class_id else self._students_from_rows(roster['students'])
                self.entry_rows.extend((roster['id'],index,student) for index,student in enumerate(students))
        else:self.entry_rows=[(self.active_class_id,i,student) for i,student in enumerate(self.students)]
        for item in self.student_table.get_children():self.student_table.delete(item)
        frozen=getattr(self,'frozen_class_table',None)
        if frozen:
            for item in frozen.get_children():frozen.delete(item)
        names={r['id']:r['class_name'] for r in self.class_rosters}
        for row,(class_id,index,student) in enumerate(self.entry_rows):
            self.student_table.insert('','end',iid=str(row),values=self.student_values(row,student))
            if frozen:frozen.insert('','end',iid=str(row),values=(names[class_id],))

    def update_model_value(self,tree,row,column,value):
        if tree is getattr(self,'student_table',None) and self.entry_rows and 0<=row<len(self.entry_rows):
            class_id,index,student=self.entry_rows[row]
            if column in ('student_id','name','gender','usual','enrollment'):setattr(student,column,value if column!='enrollment' or value in ('正常','重修') else '正常')
            elif column.startswith('q:'):
                question=next((i for i,q in enumerate(self.question_scores) if q['qid']==column[2:]),None)
                if question is not None and question<len(student.scores):student.scores[question]=value
            if class_id!=self.active_class_id:
                roster=next(r for r in self.class_rosters if r['id']==class_id)
                roster['students'][index]=dict(student_id=student.student_id,name=student.name,gender=student.gender,usual=student.usual,scores=list(student.scores),enrollment=student.enrollment)
            return
        super().update_model_value(tree,row,column,value)

    def apply_entry_display(self,commit=True):
        if commit: self.commit_editors()
        height,font,width={'紧凑':(28,10,70),'标准':(34,11,82),'放大':(48,14,118)}[self.entry_scale.get()]
        self.entry_font_size=font
        ttk.Style(self).configure('Scores.Treeview',rowheight=height,font=('Microsoft YaHei UI',font))
        tree=self.student_table
        columns=list(tree['columns'])
        if 'enrollment' in columns:columns.remove('enrollment');columns.insert(4,'enrollment')
        tree['displaycolumns']=[c for c in columns if not self.entry_only.get() or c=='index' or c in tree.editable_columns]
        for i,q in enumerate(self.question_scores):
            col='q:'+q['qid'];tree.column(col,width=width,minwidth=60)
            tree.heading(col,text=f"{q['qid']}({clean_number(q['max_score'])})")
        if commit: self.schedule_autosave()

    def entry_focus(self,tree,item,column):
        if tree is not self.student_table:return
        row=int(item)
        if row>=len(self.entry_rows):return
        class_id,index,s=self.entry_rows[row]
        name=next(r['class_name'] for r in self.class_rosters if r['id']==class_id)
        title=tree.heading(column,'text')
        self.entry_location.set(f'{name}　第 {index+1} 行　{s.student_id}　{s.name}　{title}')

    def live_table_edit(self,tree):
        if tree is not self.student_table or tree._entry is None:return
        value=tree._entry.get()
        if any(c in value for c in '\t\r\n'):return
        self.update_model_value(tree,int(tree._edit_item),tree._edit_column,value)
        tree.set(tree._edit_item,tree._edit_column,value)
        self.schedule_autosave()

    def commit_editors(self):
        for name in ['student_table','question_type_table','knowledge_table','target_table']:
            table=getattr(self,name,None)
            if table:table._destroy_entry(commit=True)

    def has_complete_exam(self,student):
        if not self.question_scores or len(student.scores)!=len(self.question_scores):return False
        try:return all(math.isfinite(float(v)) and 0<=float(v)<=q['max_score'] for v,q in zip(student.scores,self.question_scores))
        except (TypeError,ValueError):return False

    def student_values(self,row,student):
        values=super().student_values(row,student)
        if not self.has_complete_exam(student):values[5]='';values[6]=''
        try:
            if float(self.usual_weight_var.get())>0 and not (0<=float(student.usual)<=100):values[6]=''
        except ValueError:values[6]=''
        for i,typ in enumerate(self.question_types,8):
            indices=[j for j,q in enumerate(self.question_scores) if q['type_name']==typ.name]
            try:
                if any(not math.isfinite(float(student.scores[j])) or not 0<=float(student.scores[j])<=self.question_scores[j]['max_score'] for j in indices):values[i]=''
            except (ValueError,IndexError):values[i]=''
        return values

    def _statistics_tab(self,parent):
        frame=ttk.Frame(parent,padding=8);self.statistics_frame=frame
        filterbar=ttk.Frame(frame,padding=(0,3,0,5));filterbar.pack(side='top',fill='x')
        ttk.Label(filterbar,text='统计学生范围').pack(side='left',padx=(0,8))
        for title,value in [('含重修','all'),('不含重修','regular'),('仅重修','retake')]:
            ttk.Radiobutton(filterbar,text=title,variable=self.enrollment_scope,value=value,command=self.enrollment_scope_changed).pack(side='left',padx=(0,8))
        ttk.Label(filterbar,text='成绩单保留全名单，Excel 只统计正常修读学生，重修成绩另表保留。',foreground='#666666').pack(side='left',padx=12)
        ttk.Label(frame,textvariable=self.scope_label,font=('Microsoft YaHei UI',11,'bold')).pack(side='top',fill='x',pady=(0,5))
        # Keep the last export buttons reachable on small or scaled displays.
        side_panel,side=self._scrollable_tab(frame)
        side_panel.pack(side='left',fill='y')
        side_panel._vertical_view.configure(width=262,height=1)
        self.statistics_options=side_panel._vertical_view
        side.configure(padding=8)
        ttk.Label(side,text='统计项目',font=('Microsoft YaHei UI',13,'bold')).pack(anchor='w',pady=(0,12))
        for key,title in SECTIONS.items():ttk.Checkbutton(side,text=title,variable=self.selected_sections[key],command=self.statistics_selection_changed).pack(anchor='w',pady=5)
        bottom=ttk.Frame(side);bottom.pack(side='bottom',fill='x')
        self.statistics_summary=tk.StringVar();self.statistics_notice=tk.StringVar()
        ttk.Label(bottom,textvariable=self.statistics_summary,wraplength=235).pack(fill='x',pady=8)
        ttk.Label(bottom,textvariable=self.statistics_notice,wraplength=235,foreground='#865b12').pack(fill='x',pady=8)
        self.statistics_save=ttk.Button(bottom,text='导出预览 PDF',command=self.save_statistics_pdf);self.statistics_save.pack(fill='x',pady=4)
        self.statistics_excel=ttk.Button(bottom,text='导出完整 Excel 工作簿',command=lambda:self.generate_products('xlsx'));self.statistics_excel.pack(fill='x',pady=4)
        ttk.Label(bottom,text='PDF 保存所选项目。Excel 包含完整工作表。',wraplength=235).pack(fill='x',pady=8)
        main=ttk.Frame(frame);main.pack(side='left',fill='both',expand=True,padx=(10,0))
        toolbar=ttk.Frame(main);toolbar.pack(fill='x',pady=(0,8))
        self.statistics_page_menu=ttk.Combobox(toolbar,state='readonly',width=34);self.statistics_page_menu.pack(side='left')
        self.statistics_page_menu.bind('<<ComboboxSelected>>',lambda _:self.show_statistics_page(self.statistics_page_menu.current()))
        self.previous_button=ttk.Button(toolbar,text='上一页',command=lambda:self.show_statistics_page(self.stats_page-1));self.previous_button.pack(side='left',padx=3)
        self.next_button=ttk.Button(toolbar,text='下一页',command=lambda:self.show_statistics_page(self.stats_page+1));self.next_button.pack(side='left',padx=3)
        self.stats_zoom=tk.StringVar(value='适合宽度')
        zoom=ttk.Combobox(toolbar,textvariable=self.stats_zoom,values=['适合宽度','整页'],state='readonly',width=8);zoom.pack(side='right')
        zoom.bind('<<ComboboxSelected>>',lambda _:self.render_statistics_page())
        body=ttk.Frame(main);body.pack(fill='both',expand=True)
        self.statistics_canvas=tk.Canvas(body,bg='#e9ecef',highlightthickness=0)
        scroll=ttk.Scrollbar(body,orient='vertical',command=self.statistics_canvas.yview);scroll.pack(side='right',fill='y')
        self.statistics_scrollbar=scroll
        self.statistics_layout=[];self.statistics_images={}
        self.statistics_layout_key=None;self.statistics_render_job=None
        self.statistics_canvas.configure(yscrollcommand=self._statistics_scrolled)
        self.statistics_canvas.pack(fill='both',expand=True)
        self.statistics_canvas.bind('<Configure>',self.schedule_render)
        frame._vertical_view=self.statistics_canvas
        return frame

    def statistics_selection_changed(self):self.refresh_statistics();self.schedule_autosave()

    def tab_changed(self,event=None):
        self.commit_editors()
        if self.notebook.index(self.notebook.select()) in (0,1):self.leave_combined_entry()
        if self.notebook.index(self.notebook.select())==3:self.refresh_statistics()
        else:self.statistics_data=b''
        if self.notebook.index(self.notebook.select())==4:self.refresh_attainment()

    def refresh_statistics(self):
        if not hasattr(self,'statistics_canvas'):return
        self.statistics_data=b''
        for name in ('preview_job','statistics_render_job'):
            pending=getattr(self,name,None)
            if pending:self.after_cancel(pending);setattr(self,name,None)
        self.statistics_layout=[];self.statistics_images={};self.statistics_layout_key=None
        self.statistics_image=None
        self.statistics_canvas.configure(scrollregion=(0,0,0,0))
        self.statistics_canvas.yview_moveto(0)
        if self.statistics_document:self.statistics_document.close();self.statistics_document=None
        self.statistics_canvas.delete('all');self.statistics_page_menu['values']=[]
        self.statistics_page_menu.set('');self.stats_page=0
        self.statistics_save.state(['disabled']);self.statistics_excel.state(['disabled'])
        self.previous_button.state(['disabled']);self.next_button.state(['disabled'])
        try:
            result=preview_statistics(self._output_config())
            self.statistics_summary.set(f"统计范围 {result['roster']} 人　期末录全 {result['complete']} 人\n\n平时均分　{result['usual']}\n期末均分　{result['exam']}\n总评均分　{result['total']}")
            self.statistics_notice.set(result.get('message',''))
            if not result['pdf']:
                self.statistics_canvas.create_text(30,60,text=result.get('message') or '请先录入成绩并勾选统计项目。',anchor='nw',width=600);return
            import pypdfium2
            self.statistics_document=pypdfium2.PdfDocument(result['pdf'])
            self.statistics_page_menu['values']=[f'{i+1} / {len(result["titles"])}　{title}' for i,title in enumerate(result['titles'])]
            if result['exportable']:
                self.statistics_data=result['pdf'];self.statistics_save.state(['!disabled']);self.statistics_excel.state(['!disabled'])
            self.show_statistics_page(0)
        except Exception as exc:
            self.statistics_summary.set('');self.statistics_notice.set(str(exc))
            self.statistics_canvas.create_text(30,60,text=str(exc),anchor='nw',width=650)

    def schedule_render(self,event=None):
        if self.preview_job:self.after_cancel(self.preview_job)
        self.preview_job=self.after(120,self.render_statistics_page)

    def show_statistics_page(self,index):
        if not self.statistics_document:return
        self._layout_statistics_pages()
        index=max(0,min(index,len(self.statistics_document)-1))
        top=self.statistics_layout[index]['top']-12
        self.statistics_canvas.yview_moveto(top/self.statistics_total_height)
        self._update_statistics_location()
        self._paint_statistics_pages()

    def _update_statistics_location(self):
        if not self.statistics_layout:return
        # The page crossing the upper reading line is current. A page gap
        # remains scrollable and does not force the canvas to snap to a page.
        from bisect import bisect_right
        line=self.statistics_canvas.canvasy(0)+24
        starts=[page['top'] for page in self.statistics_layout]
        self.stats_page=max(0,min(bisect_right(starts,line)-1,len(starts)-1))
        self.statistics_page_menu.current(self.stats_page)
        self.previous_button.state(['!disabled'] if self.stats_page>0 else ['disabled'])
        self.next_button.state(['!disabled'] if self.stats_page<len(starts)-1 else ['disabled'])

    def _statistics_scrolled(self,first,last):
        self.statistics_scrollbar.set(first,last)
        self._update_statistics_location()
        if self.statistics_layout and self.statistics_render_job is None:
            self.statistics_render_job=self.after_idle(self._paint_statistics_pages)

    def _layout_statistics_pages(self):
        if not self.statistics_document:return
        canvas=self.statistics_canvas
        cw=max(200,canvas.winfo_width()-24);ch=max(200,canvas.winfo_height()-24)
        key=(id(self.statistics_document),cw,ch,self.stats_zoom.get())
        if self.statistics_layout_key==key:return
        old=self.statistics_layout
        index=min(self.stats_page,len(old)-1) if old else 0
        fraction=(canvas.canvasy(0)-old[index]['top'])/old[index]['height'] if old else 0
        layout=[];top=12
        for i in range(len(self.statistics_document)):
            page=self.statistics_document[i]
            try:width,height=page.get_size()
            finally:page.close()
            factor=cw/width
            if self.stats_zoom.get()=='整页':factor=min(factor,ch/height)
            pw=math.ceil(width*factor);ph=math.ceil(height*factor)
            layout.append(dict(top=top,height=ph,width=pw,factor=factor))
            top+=ph+24
        canvas.delete('all');self.statistics_images={};self.statistics_image=None
        self.statistics_layout=layout;self.statistics_layout_key=key
        self.statistics_total_height=top-12
        for page in layout:
            x=max(12,(canvas.winfo_width()-page['width'])//2)
            canvas.create_rectangle(x,page['top'],x+page['width'],page['top']+page['height'],
                                    fill='white',outline='#d0d0d0')
        canvas.configure(scrollregion=(0,0,max(canvas.winfo_width(),cw+24),self.statistics_total_height))
        if old:
            target=layout[min(index,len(layout)-1)]
            canvas.yview_moveto(max(0,target['top']+fraction*target['height'])/self.statistics_total_height)
        self._update_statistics_location()

    def render_statistics_page(self):
        if self.preview_job:self.after_cancel(self.preview_job);self.preview_job=None
        if not self.statistics_document:return
        self._layout_statistics_pages()
        self._paint_statistics_pages()

    def _paint_statistics_pages(self):
        if self.statistics_render_job:
            self.after_cancel(self.statistics_render_job);self.statistics_render_job=None
        if not self.statistics_document or not self.statistics_layout:return
        from PIL import ImageTk
        canvas=self.statistics_canvas
        top=canvas.canvasy(0);bottom=top+canvas.winfo_height()
        visible=[i for i,page in enumerate(self.statistics_layout)
                 if page['top']+page['height']>=top and page['top']<=bottom]
        if not visible:return
        wanted=set(range(max(0,visible[0]-1),min(len(self.statistics_layout),visible[-1]+2)))
        for i in list(self.statistics_images):
            if i not in wanted:
                item,_=self.statistics_images.pop(i);canvas.delete(item)
        for i in sorted(wanted):
            if i in self.statistics_images:continue
            placement=self.statistics_layout[i]
            page=self.statistics_document[i]
            try:
                bitmap=page.render(scale=placement['factor'])
                try:image=ImageTk.PhotoImage(bitmap.to_pil().copy(),master=self)
                finally:bitmap.close()
            finally:page.close()
            x=max(12,(canvas.winfo_width()-image.width())//2)
            item=canvas.create_image(x,placement['top'],image=image,anchor='nw')
            self.statistics_images[i]=(item,image)
        self._update_statistics_location()
        self.statistics_image=self.statistics_images[self.stats_page][1]

    def save_statistics_pdf(self):
        if not self.statistics_data:return
        path=filedialog.asksaveasfilename(title='保存成绩统计报告',defaultextension='.pdf',filetypes=[('PDF','*.pdf')],initialfile=(self.course_var.get() or '未命名课程')+'_'+('全部班级' if self.report_scope.get()=='all' else self.class_var.get())+'_成绩统计报告.pdf')
        if path:
            try:Path(path).write_bytes(self.statistics_data)
            except OSError as exc:messagebox.showerror('保存失败',str(exc))

    def _attainment_tab(self,parent):
        outer,content=self._scrollable_tab(parent)
        self._heading(content,'课程目标达成度分析','平时成绩和期末题组得分按权重综合计算。达成度报告固定不含重修学生；成绩单仍保留全名单。')
        ttk.Label(content,textvariable=self.scope_label,font=('Microsoft YaHei UI',11,'bold')).pack(fill='x',pady=6)
        self._button_row(content,[('另存 Word 达成度报告',lambda:self.generate_products('docx'))])
        self.attainment_summary_text=tk.Text(content,height=13,wrap='word',font=('Microsoft YaHei UI',11));self.attainment_summary_text.pack(fill='x',pady=8)
        for key,label in [('loss_analysis','失分原因分析'),('reflection','教学反思'),('improvement','改进措施'),('follow_up','后续检验'),('review','复核意见')]:
            box=self._section(content,label);editor=tk.Text(box,height=4,wrap='word',font=('Microsoft YaHei UI',11));editor.pack(fill='x')
            editor.bind('<KeyRelease>',lambda _:self.schedule_autosave());self.report_editors[key]=editor
        return outer

    def refresh_attainment(self):
        if not hasattr(self,'attainment_summary_text'):return
        try:
            from course_report import analyze
            config=self._output_config();config['enrollment_scope']='regular';questions=make_questions(config['question_types']);ids={q.qid for q in questions}
            groups=make_groups(config['target_points'],ids,'课程目标')
            knowledge=make_groups(config['knowledge_points'],ids,'知识点')
            report=analyze(config,questions,invert_groups(knowledge),groups)
            text=f'学生 {len(report.students)} 人\n综合达成度 {report.attainment:.3f}\n达成标准 {report.threshold:.3f}\n\n'
            text+='\n'.join(f'目标 {g[0]}　{g[1]}　综合达成度 {g[-1]:.3f}' for g in report.groups)
        except Exception as exc:text=str(exc)
        self.attainment_summary_text.configure(state='normal');self.attainment_summary_text.delete('1.0','end');self.attainment_summary_text.insert('1.0',text);self.attainment_summary_text.configure(state='disabled')

    def recalculate_and_reload(self):
        self.update_question_total_label()
        if self._loading_classes:return
        self.refresh_class_settings()
        if hasattr(self,'notebook') and self.notebook.select():
            if self.notebook.index(self.notebook.select())==3:self.refresh_statistics()
        self.refresh_attainment()

    def _build_config(self,include_blank_students):
        config=super()._build_config(include_blank_students)
        config['report_info']={k:v.get() for k,v in self.review_fields.items()}
        config['report_info'].update({k:v.get('1.0','end-1c') for k,v in self.report_editors.items()})
        config['statistics_sections']=[k for k,v in self.selected_sections.items() if v.get()]
        config['score_entry_scale']={'紧凑':'compact','标准':'standard','放大':'enlarged'}[self.entry_scale.get()]
        config['entry_only']=self.entry_only.get()
        config['entry_scope']=self.entry_scope.get()
        self._capture_class_state()
        active=self._active_class()
        config['report_info'].update({k:active['report_notes'].get(k,'') for k in self.report_editors})
        config['class_rosters']=copy.deepcopy(self.class_rosters)
        config['active_class_id']=self.active_class_id
        config['combined_notes']=copy.deepcopy(self.combined_notes)
        config['report_scope']=self.report_scope.get()
        config['enrollment_scope']=self.enrollment_scope.get()
        return config

    def apply_config_dict(self,config,autosave_after_apply=True):
        self.validate_course_snapshot(config)
        if config.get('class_scope')=='all':
            raise ValueError('合并文件用于统计和归档，请打开分班配置继续录入。')
        self.commit_editors()
        rosters=copy.deepcopy(config.get('class_rosters'))
        if rosters is None:
            rosters=[dict(id=str(uuid.uuid4()),class_name=str(config.get('class_name') or ''),
                students=copy.deepcopy(config.get('students') or []),report_notes={k:str((config.get('report_info') or {}).get(k,'')) for k in self.report_editors})]
        if not isinstance(rosters,list) or not rosters:raise ValueError('教学班数据不完整。')
        seen=set()
        for roster in rosters:
            if not isinstance(roster,dict) or not isinstance(roster.get('students'),list):raise ValueError('教学班学生数据不完整。')
            roster['id']=str(roster.get('id') or uuid.uuid4())
            if roster['id'] in seen:raise ValueError('教学班标识重复，请核对配置。')
            seen.add(roster['id'])
            roster['class_name']=str(roster.get('class_name') or '')
            roster['report_notes']={k:str((roster.get('report_notes') or {}).get(k,'')) for k in self.report_editors}
        active_id=str(config.get('active_class_id') or rosters[0]['id'])
        if active_id not in seen:active_id=rosters[0]['id']
        active=next(r for r in rosters if r['id']==active_id)
        incoming=copy.deepcopy(config)
        incoming['class_name']=active['class_name'];incoming['students']=copy.deepcopy(active['students'])
        if 'class_rosters' in config:incoming['student_count']=len(active['students'])
        previous=self.restoring_autosave;self.restoring_autosave=True;self._loading_classes=True
        try:
            self.class_rosters=rosters;self.active_class_id=active_id
            self.combined_notes={k:str((config.get('combined_notes') or {}).get(k,'')) for k in self.report_editors}
            self.report_scope.set('all' if len(rosters)>1 and config.get('report_scope')=='all' else 'current')
            self.enrollment_scope.set(config.get('enrollment_scope') if config.get('enrollment_scope') in ('all','regular','retake') else 'regular')
            self._notes_owner=active_id
            for key,var in [('course_name',self.course_var),('class_name',self.class_var),('term',self.term_var)]:var.set(str(incoming.get(key) or ''))
            self.question_types=[];self.students=[]
            self.entry_scale.set({'compact':'紧凑','standard':'标准','enlarged':'放大'}.get(config.get('score_entry_scale'),'标准'))
            self.entry_only.set(bool(config.get('entry_only',False)))
            self.entry_scope.set('all' if len(rosters)>1 and config.get('entry_scope')=='all' else 'current')
            for k,v in self.selected_sections.items():v.set(k in config.get('statistics_sections',SECTIONS))
            info=config.get('report_info') or {}
            for k,v in self.review_fields.items():v.set(str(info.get(k,'0.650' if k=='threshold' else '')))
            self._load_report_notes()
            super().apply_config_dict(incoming,autosave_after_apply=False)
            if 'class_rosters' in config and not active['students']:
                self.students=[];self.student_count_var.set('0');self.reload_student_table()
            for key,var,default in [('usual_weight',self.usual_weight_var,.3),('final_weight',self.final_weight_var,.7)]:var.set(str(config.get(key,default)))
        finally:self.restoring_autosave=previous;self._loading_classes=False
        self._capture_class_state();self._sync_class_controls();self.recalculate_and_reload()
        if autosave_after_apply:self.schedule_autosave()

    def reset_for_new_subject(self):
        from windows_app import fresh_course_defaults
        defaults=fresh_course_defaults();defaults.update(knowledge_points=[],target_points=[],report_info={})
        self.current_course_record=None;self.apply_config_dict(defaults)

    def schedule_autosave(self):
        if getattr(self,'restoring_autosave',True):return
        if hasattr(self,'save_status'):self.save_status.set('正在自动保存…')
        super().schedule_autosave()

    def save_autosaved_draft(self):
        if self.autosave_job:
            self.after_cancel(self.autosave_job);self.autosave_job=None
        if self._unreadable_draft:
            self.save_status.set('原草稿无法读取，请新建科目，原件已保留。');return False
        try:
            super().save_autosaved_draft()
            self._sync_class_controls()
            self.save_status.set('已自动保存 '+datetime.now().strftime('%H:%M:%S'))
            return True
        except Exception as exc:
            self.save_status.set('保存失败，请重试。'+str(exc))
            return False

    def restore_autosaved_draft(self):
        # Invalid files are kept for recovery and must never be overwritten.
        if self.subject_drafts:self.current_subject_id=self.subject_drafts[0].id
        path=self.autosave_draft_path()
        if not path.exists():return
        try:
            config=json.loads(path.read_text(encoding='utf-8'))
            self.validate_course_snapshot(config)
            self.apply_config_dict(config,autosave_after_apply=False)
        except Exception:self._unreadable_draft=True;self.save_status.set('草稿无法读取，原件已保留。')

    def destroy(self):
        self.page_scroll.close()
        # Cancel callbacks before Tk forgets their command names. This matters
        # when a new application window is created in the same interpreter.
        for name in ('autosave_job','preview_job','statistics_render_job'):
            token=getattr(self,name,None)
            if token:
                self.after_cancel(token)
                setattr(self,name,None)
        if getattr(self,'statistics_document',None) is not None:
            self.statistics_document.close()
            self.statistics_document=None
        super().destroy()

    def on_close(self):
        self.commit_editors()
        super().on_close()

    def on_subject_selected(self,event=None):self.commit_editors();super().on_subject_selected(event)
    def save_current_subject_now(self):self.commit_editors();super().save_current_subject_now()

    def generate_products(self,focus):
        self.commit_editors()
        try:
            config=self._output_config();config['skip_word_report']=True
            if focus=='docx':config['enrollment_scope']='regular'
            if focus in ('score_sheet','docx'):
                extension='.xlsx' if focus=='score_sheet' else '.docx'
                prefix=safe_filename(config['course_name']+'_'+config['class_name'])
                name=prefix+('_学生成绩单' if focus=='score_sheet' else '_课程目标达成度报告')+extension
                path=filedialog.asksaveasfilename(initialfile=name,title='保存学生成绩单' if focus=='score_sheet' else '保存课程目标达成度报告',defaultextension=extension,filetypes=[('报告文件','*'+extension)])
                if not path:return
                config['score_output_path' if focus=='score_sheet' else 'report_output_path']=str(Path(path).resolve())
            else:config['skip_word_report']=True
            with tempfile.TemporaryDirectory() as folder:
                source=Path(folder)/'config.json';source.write_text(json.dumps(config,ensure_ascii=False),encoding='utf-8')
                result=run_backend_generation(source)
            if focus not in ('score_sheet','docx') and config.get('class_scope')!='all':self.remember_course_record(result)
            target=result.get('docx_path') if focus=='docx' else result.get('xlsx_path')
            messagebox.showinfo('已保存',str(target))
        except Exception as exc:messagebox.showerror('报告未生成',str(exc))

    def paste_students_from_clipboard(self):
        self.commit_editors()
        try:self.review_student_import(self.clipboard_get())
        except tk.TclError:return

    def review_student_import(self,text):
        if self.combined_entry():return self.review_combined_import(text)
        try:
            result=run_payload({'text':text,'existing_students':self._build_config(True)['students'],'question_ids':[q['qid'] for q in self.question_scores]})
            counts=result['summary'];preview='\n'.join(str(x) for x in result['preview'][:12])
            if not messagebox.askokcancel('核对学生导入',f"匹配更新 {counts['matched']} 人，新增 {counts['new']} 人，跳过 {counts['skipped']} 行。\n\n{preview}\n\n仅导入名单时，保留已有成绩。确认导入？"):return
            self.backup_course('导入前')
            self.students=[StudentRow(x['student_id'],x['name'],x['gender'],x['usual'],x['scores'],x.get('enrollment') or '正常') for x in result['students']]
            self.student_count_var.set(str(len(self.students)));self.reload_student_table();self.recalculate_and_reload();self.schedule_autosave()
        except Exception as exc:messagebox.showerror('学生信息未导入',str(exc))

    def require_single_entry(self,action):
        if not self.combined_entry():return False
        messagebox.showinfo('请切换到当前班录入',action+'需要分班操作。请先选择“当前班”，再在顶部选择对应教学班。');return True

    def import_from_excel(self):
        if not self.require_single_entry('Excel 成绩同步'):super().import_from_excel()

    def review_combined_import(self,text):
        from class_scope import plan_combined_import
        self.commit_editors();self._capture_class_state()
        try:
            result=plan_combined_import(text,copy.deepcopy(self.class_rosters),[q['qid'] for q in self.question_scores])
            count=result['summary']
            notice=f"匹配更新 {count['matched']} 人，新增 {count['new']} 人，跳过 {count['skipped']} 行。\n\n"+'\n'.join(result['preview'])+'\n\n请核对所属教学班，确认后应用。'
            if not messagebox.askokcancel('核对合班导入',notice):return
            self.backup_course('合班导入前')
            self.class_rosters=copy.deepcopy(result['rosters'])
            self.students=self._students_from_rows(self._active_class()['students'])
            self.student_count_var.set(str(len(self.students)))
            self.reload_student_table();self.recalculate_and_reload();self.save_autosaved_draft()
        except Exception as exc:messagebox.showerror('合班信息未导入',str(exc))

    def handle_pasted_block(self,tree,start_row,start_column,value):
        if tree is self.student_table and self._table_combined:
            self.after_idle(lambda:self.review_combined_import(value));return True
        if tree is self.student_table and start_column in ('student_id','name','gender'):
            self.after_idle(lambda:self.review_student_import(value));return True
        if tree is self.question_type_table:
            if start_column=='points':self.on_table_edit(tree,str(start_row),'points',value);return True
            messagebox.showinfo('请逐行修改题型','小题分值可按试卷顺序填写，名单请从成绩录入页导入。');return True
        return super().handle_pasted_block(tree,start_row,start_column,value)

    def backup_course(self,label):
        folder=self.subject_draft_dir()/label;folder.mkdir(parents=True,exist_ok=True)
        path=folder/(self.current_subject_id+'_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.json')
        path.write_text(json.dumps(self._build_config(True),ensure_ascii=False,indent=2),encoding='utf-8')

    def on_table_edit(self,tree,item,column,value):
        if tree is self.student_table and self._table_combined:
            if any(ch in value for ch in '\t\r\n'):
                self.handle_pasted_block(tree,int(item),column,value);return
            self.update_model_value(tree,int(item),column,value)
            row=int(item)
            if 0<=row<len(self.entry_rows):tree.item(item,values=self.student_values(row,self.entry_rows[row][2]))
            self.recalculate_and_reload();self.schedule_autosave();return
        if tree is self.question_type_table:
            row=int(item);types=copy.deepcopy(self.question_types)
            try:
                if column=='count':
                    number=int(value)
                    if number<=0:raise ValueError('小题数应为正整数。')
                    types[row].count=number
                elif column=='points':types[row].points=value
                elif column=='name':types[row].name=value.strip()
                self.change_types(types,{i:i for i in range(len(types))})
            except Exception as exc:messagebox.showerror('题型未修改',str(exc));self.reload_question_goal_tables()
            return
        super().on_table_edit(tree,item,column,value)

    def change_types(self,types,mapping):
        self.leave_combined_entry()
        names=[t.name for t in types]
        if any(not n.strip() for n in names) or len(set(names))!=len(names):raise ValueError('题型名称不能为空或重复。')
        for t in types:parse_points(t.points,t.count)
        self._capture_class_state()
        old_starts=[];start=0
        for t in self.question_types:old_starts.append(start);start+=t.count
        score_indices=[]
        for new_index,t in enumerate(types):
            old_index=mapping.get(new_index)
            for j in range(t.count):
                score_indices.append(old_starts[old_index]+j if old_index is not None and j<self.question_types[old_index].count else None)
        kept={i for i in score_indices if i is not None};removed=set(range(len(self.question_scores)))-kept
        if removed:
            linked=any(str(s['scores'][i]).strip() for roster in self.class_rosters for s in roster['students'] for i in removed if i<len(s['scores'])) or any(set(expanded_question_ids(g.question_ids)) & {f'Q{i+1}' for i in removed} for g in self.target_items+self.knowledge_items)
            if linked and not messagebox.askokcancel('题型变更','将移除小题 '+ '、'.join(f'Q{i+1}' for i in sorted(removed))+'。保留变更前备份后继续？'):return
            self.backup_course('题型变更前')
        id_map={f'Q{old+1}':f'Q{new+1}' for new,old in enumerate(score_indices) if old is not None}
        for roster in self.class_rosters:
            for student in roster['students']:
                student['scores']=[student['scores'][i] if i is not None and i<len(student['scores']) else '' for i in score_indices]
        self.students=self._students_from_rows(self._active_class()['students'])
        for group in self.knowledge_items+self.target_items:group.question_ids=','.join(id_map[q] for q in expanded_question_ids(group.question_ids) if q in id_map)
        self.question_types=types;self.apply_question_types()

    def add_question_type(self):
        types=copy.deepcopy(self.question_types);name='新题型';number=1
        while name in [t.name for t in types]:number+=1;name=f'新题型{number}'
        types.append(QuestionType(name,1,'10'));self.change_types(types,{i:i for i in range(len(types)-1)})

    def delete_question_type(self):
        self.commit_editors();selected=self.question_type_table.selection()
        if not selected:return
        index=int(selected[0]);types=copy.deepcopy(self.question_types);types.pop(index)
        self.change_types(types,{j:i for j,i in enumerate(i for i in range(len(self.question_types)) if i!=index)})

    def add_student(self):
        if self.require_single_entry('新增学生'):return
        self.commit_editors();super().add_student()
    def delete_student(self):
        if self.require_single_entry('删除学生'):return
        self.commit_editors();super().delete_student();self.student_count_var.set(str(len(self.students)))
    def apply_imported_workbook(self,data):
        if self.combined_entry():raise ValueError('Excel 同步请先切换到当前班录入，并选择对应教学班。')
        if data.get('class_scope')=='all' or data.get('class_names'):
            raise ValueError('合并工作簿不能同步到单个教学班。请使用该班的独立工作簿。')
        self.commit_editors();self._capture_class_state()
        incoming_types=[QuestionType(str(t['name']),int(t['count']),str(t['points'])) for t in data.get('question_types',[])]
        if len(self.class_rosters)>1:
            def normalized(value):return unicodedata.normalize('NFKC',str(value or '')).strip()
            if normalized(data.get('course_name'))!=normalized(self.course_var.get()):
                raise ValueError('同步工作簿的课程名称与当前课程不一致，未导入成绩。')
            class_name=self.class_var.get().strip()
            term=self.term_var.get().strip()
            allowed_names={normalized(class_name)}
            if term:allowed_names.add(normalized(class_name+'（'+term+'）'))
            if normalized(data.get('class_name')) not in allowed_names:
                raise ValueError('同步工作簿的教学班与当前教学班不一致。请先切换到该班，再同步成绩。')
            current=[(t.name,t.count,parse_points(t.points,t.count)) for t in self.question_types]
            received=[(t.name,t.count,parse_points(t.points,t.count)) for t in incoming_types]
            if current!=received:raise ValueError('同步工作簿的题型或分值与共用试卷不同。请先在 App 中调整题型，再同步各班成绩。')
        self.backup_course('Excel同步前')
        config=self._build_config(True)
        # Workbook sync only replaces the current class roster. Shared settings remain unchanged once multiple classes exist.
        keys=['course_name','usual_weight','final_weight','question_types','knowledge_points','target_points'] if len(self.class_rosters)==1 else []
        for key in keys:
            if key in data:config[key]=data[key]
        rows=copy.deepcopy(data.get('students') or [])
        for roster in config['class_rosters']:
            if roster['id']==self.active_class_id:roster['students']=rows
        config['students']=rows;config['student_count']=len(rows)
        self.apply_config_dict(config)

    def _question_goal_tab(self,parent):
        outer=super()._question_goal_tab(parent)
        panel=self.question_type_table.master
        ttk.Button(panel,text='逐题设分 / 修改题数',command=self.edit_question_points).pack(anchor='w',pady=5)
        label=ttk.Label(panel,text='同分填一个数，不同分按顺序填 5、7.5、12.5。更改题数与分值可使用上方设置窗口。',wraplength=950)
        label.pack(anchor='w')
        return outer

    def edit_question_points(self):
        selected=self.question_type_table.selection()
        if not selected:messagebox.showinfo('请选择题型','先点选需要设置的一行题型。');return
        row=int(selected[0]);kind=self.question_types[row]
        dialog=tk.Toplevel(self);self.page_scroll.watch(dialog);dialog.title(kind.name+' · 小题满分');dialog.transient(self);dialog.grab_set()
        frame=ttk.Frame(dialog,padding=18);frame.pack(fill='both',expand=True)
        number=tk.StringVar(value=str(kind.count))
        ttk.Label(frame,text='小题数量').pack(anchor='w');ttk.Entry(frame,textvariable=number).pack(fill='x',pady=(4,10))
        ttk.Label(frame,text='按题目顺序填写各小题满分，可从 Excel 复制一行或一列。').pack(anchor='w')
        points=tk.Text(frame,width=50,height=6);points.pack(fill='both',expand=True,pady=8);points.insert('1.0',kind.points)
        def apply():
            try:
                count=int(number.get())
                if not 1<=count<=16384:raise ValueError('题数应为 1 至 16384 的正整数。')
                value=points.get('1.0','end-1c');parse_points(value,count)
                types=copy.deepcopy(self.question_types);types[row]=QuestionType(kind.name,count,value)
                self.change_types(types,{i:i for i in range(len(types))});dialog.destroy()
            except Exception as exc:messagebox.showerror('分值未应用',str(exc),parent=dialog)
        ttk.Button(frame,text='应用分值',command=apply).pack(side='right',padx=5)
        ttk.Button(frame,text='取消',command=dialog.destroy).pack(side='right')

    def apply_config_file(self,path):
        path=Path(path)
        config=json.loads(path.read_text(encoding='utf-8'))
        self.validate_course_snapshot(config)
        if config.get('class_scope')=='all':
            raise ValueError('合并文件用于统计和归档，请从科目列表打开原课程，按教学班分别录入。')
        self.commit_editors()
        previous_id=self.current_subject_id
        previous_config=self._build_config(True)
        previous_record=self.current_course_record
        previous_unreadable=self._unreadable_draft
        if len(self.class_rosters)>1:
            if not self.save_autosaved_draft():
                raise OSError('当前多教学班课程尚未成功保存，已停止打开其他课程。')
            self.current_subject_id='subject-'+str(uuid.uuid4())
            self._unreadable_draft=False
        try:
            self.apply_config_dict(config,autosave_after_apply=False)
        except Exception:
            self.current_subject_id=previous_id
            self._unreadable_draft=previous_unreadable
            self.apply_config_dict(previous_config,autosave_after_apply=False)
            self.current_course_record=previous_record
            self.update_subject_combo();self.update_course_archive_text()
            raise
        course_dir=str(path.parent)
        self.current_course_record=CourseRecord(
            course_name=self.course_var.get(),class_name=self.class_var.get(),term=self.term_var.get(),
            course_dir=course_dir,config_path=str(path),xlsx_path=str(config.get('last_xlsx_path') or ''),
            docx_path=str(config.get('last_docx_path') or ''),updated_at=datetime.now().isoformat(timespec='seconds'))
        self.recent_course_records=[r for r in self.recent_course_records if r.course_dir!=course_dir]
        self.recent_course_records.insert(0,self.current_course_record)
        self.save_course_index();self.update_course_archive_text();self.schedule_autosave()

    def validate_course_snapshot(self,config):
        if not isinstance(config,dict) or not isinstance(config.get('students'),list) or not isinstance(config.get('question_types'),list):
            raise ValueError('课程配置缺少完整的学生或题型列表。')
        names=set()
        question_count=0
        for kind in config['question_types']:
            if not isinstance(kind,dict):raise ValueError('题型记录格式不正确。')
            name=str(kind.get('name') or '').strip()
            count=int(kind.get('count',0))
            if not name or name in names or count<0:raise ValueError('题型名称或题数不正确。')
            names.add(name);question_count+=count
            parse_points(str(kind.get('points','')),count)
        def validate_students(rows):
            if not isinstance(rows,list):raise ValueError('教学班学生列表不完整。')
            for row in rows:
                if not isinstance(row,dict) or not isinstance(row.get('scores',[]),list):raise ValueError('学生成绩记录格式不正确。')
                if len(row.get('scores',[]))>question_count:
                    raise ValueError('学生成绩列数超过试题数量，请核对原配置。')
        validate_students(config['students'])
        for field in ['report_info','combined_notes']:
            if field in config and not isinstance(config[field],dict):raise ValueError('报告意见格式不正确。')
        for field in ['target_points','knowledge_points']:
            if field in config and (not isinstance(config[field],list) or any(not isinstance(g,dict) for g in config[field])):
                raise ValueError('课程目标或知识点记录格式不正确。')
        if 'class_rosters' in config:
            rosters=config['class_rosters']
            if not isinstance(rosters,list) or not rosters:raise ValueError('教学班列表为空或格式不正确。')
            ids=set()
            for roster in rosters:
                if not isinstance(roster,dict):raise ValueError('教学班记录格式不正确。')
                identity=roster.get('id')
                if not isinstance(identity,str) or not identity.strip() or identity in ids:
                    raise ValueError('教学班标识为空或重复。')
                ids.add(identity);validate_students(roster.get('students'))
                if 'report_notes' in roster and not isinstance(roster['report_notes'],dict):raise ValueError('教学班报告意见格式不正确。')
            if config.get('active_class_id') and config['active_class_id'] not in ids:
                raise ValueError('当前教学班标识未出现在班级列表中。')

    def load_subject_draft(self,subject_id):
        path=self.autosave_draft_path(subject_id)
        try:
            config=json.loads(path.read_text(encoding='utf-8'))
            self.validate_course_snapshot(config)
            if config.get('class_scope')=='all':raise ValueError('合并输出快照不能作为单班草稿载入。')
        except Exception as exc:
            self.update_subject_combo();messagebox.showerror('科目未打开',str(exc));return
        self.commit_editors()
        previous_id=self.current_subject_id
        previous_config=self._build_config(True)
        previous_record=self.current_course_record
        previous_unreadable=self._unreadable_draft
        if subject_id!=previous_id and not self._unreadable_draft and not self.save_autosaved_draft():
            self.update_subject_combo();messagebox.showerror('科目未打开','当前科目尚未保存，请重试保存后再切换。');return
        self.current_subject_id=subject_id;self._unreadable_draft=False
        try:self.apply_config_dict(config,autosave_after_apply=False)
        except Exception as exc:
            self.current_subject_id=previous_id;self._unreadable_draft=previous_unreadable
            self.apply_config_dict(previous_config,autosave_after_apply=False)
            self.current_course_record=previous_record
            self.update_subject_combo();self.update_course_archive_text()
            messagebox.showerror('科目未打开',str(exc));return
        self.current_course_record=None;self.update_course_archive_text();self.update_subject_combo()

    def delete_current_subject(self):
        self.commit_editors()
        name=self.subject_display_name()
        if not messagebox.askyesno('删除当前科目',f'将删除科目“{name}”及其全部教学班的本地草稿。\n\n确认后先保存并备份整门课；备份失败不会删除。已导出文件保留。\n\n是否继续？',default='no'):return
        if not self.save_autosaved_draft():
            messagebox.showerror('科目未删除','保存失败，未执行删除。'+self.save_status.get());return
        try:self.backup_course('删除科目前')
        except Exception as exc:
            messagebox.showerror('科目未删除','整门课备份失败，未执行删除。'+str(exc));return
        path=self.autosave_draft_path()
        try:
            if path.exists():path.unlink()
            self.subject_drafts=[item for item in self.subject_drafts if item.id!=self.current_subject_id]
            self.save_subject_index()
            self.current_subject_id='subject-'+str(uuid.uuid4())
            self.reset_for_new_subject()
            if not self.save_autosaved_draft():raise OSError(self.save_status.get())
            self.update_subject_combo()
        except Exception as exc:messagebox.showerror('删除科目失败','删除前的完整备份已保存在“删除科目前”文件夹。'+str(exc))

    def create_new_subject(self):
        self.commit_editors();self.save_autosaved_draft()
        self.current_subject_id='subject-'+datetime.now().strftime('%Y%m%d%H%M%S%f')
        self._unreadable_draft=False
        self.reset_for_new_subject();self.save_autosaved_draft();self.update_subject_combo()

    def _active_class(self):
        return next(r for r in self.class_rosters if r['id']==self.active_class_id)

    def _students_from_rows(self,rows):
        def text(value):return '' if value is None else str(value)
        return [StudentRow(text(r.get('student_id')),text(r.get('name')),text(r.get('gender')),
            text(r.get('usual')),[text(v) for v in r.get('scores',[])],text(r.get('enrollment') or '正常')) for r in rows]

    def _stash_report_notes(self):
        if self._loading_classes:return
        notes={k:v.get('1.0','end-1c') for k,v in self.report_editors.items()}
        if self._notes_owner=='all':self.combined_notes=notes
        else:
            for roster in self.class_rosters:
                if roster['id']==self._notes_owner:roster['report_notes']=notes

    def _capture_class_state(self):
        if self._loading_classes:return
        active=self._active_class()
        active['class_name']=self.class_var.get().strip()
        active['students']=[dict(student_id=s.student_id,name=s.name,gender=s.gender,usual=s.usual,scores=list(s.scores),enrollment=s.enrollment) for s in self.students]
        self._stash_report_notes()

    def _load_report_notes(self):
        self._notes_owner='all' if self.report_scope.get()=='all' else self.active_class_id
        notes=self.combined_notes if self._notes_owner=='all' else self._active_class()['report_notes']
        for key,editor in self.report_editors.items():
            editor.delete('1.0','end');editor.insert('1.0',notes.get(key,''))

    def _class_toolbar(self):
        frame=ttk.Frame(self,padding=(14,4,14,0));frame.pack(before=self.notebook,fill='x')
        ttk.Label(frame,text='当前教学班').pack(side='left',padx=(0,8))
        self.class_combo=ttk.Combobox(frame,state='readonly',width=28)
        self.class_combo.pack(side='left',padx=(0,8));self.class_combo.bind('<<ComboboxSelected>>',self.class_selected)
        ttk.Label(frame,text='统计与报告范围').pack(side='left',padx=(8,6))
        ttk.Radiobutton(frame,text='当前班',value='current',variable=self.report_scope,command=self.report_scope_changed).pack(side='left')
        self.merge_radio=ttk.Radiobutton(frame,text='全部合并',value='all',variable=self.report_scope,command=self.report_scope_changed)
        self.merge_radio.pack(side='left')
        ttk.Label(frame,text='录入班级与输出范围独立',foreground='#666666').pack(side='right')
        self._sync_class_controls()

    def _sync_class_controls(self):
        self.refresh_class_settings()
        if not hasattr(self,'class_combo'):return
        names=[r['class_name'] or '未命名教学班' for r in self.class_rosters]
        self.class_combo['values']=names
        self.merge_radio.configure(state='normal' if len(names)>1 else 'disabled')
        self.class_combo.current(next(i for i,r in enumerate(self.class_rosters) if r['id']==self.active_class_id))
        self.scope_label.set('统计与报告范围　'+('全部教学班（'+'、'.join(names)+'）' if self.report_scope.get()=='all' else '当前班（'+(self.class_var.get() or '未命名教学班')+'）'))

    def class_selected(self,event=None):
        index=self.class_combo.current()
        if 0<=index<len(self.class_rosters):self.switch_teaching_class(self.class_rosters[index]['id'])

    def switch_teaching_class(self,class_id):
        self.leave_combined_entry()
        if class_id==self.active_class_id:return
        if not any(r['id']==class_id for r in self.class_rosters):raise ValueError('未找到该教学班。')
        self.commit_editors();self._capture_class_state()
        if not self.save_autosaved_draft():
            self._sync_class_controls()
            messagebox.showerror('教学班未切换',self.save_status.get());return
        self._loading_classes=True;previous=self.restoring_autosave;self.restoring_autosave=True
        try:
            self.active_class_id=class_id;self.report_scope.set('current')
            active=self._active_class();self.class_var.set(active['class_name'])
            self.students=self._students_from_rows(active['students'])
            self.student_count_var.set(str(len(self.students)))
            self._load_report_notes();self.reload_student_table()
            self.entry_location.set('当前录入教学班　'+(active['class_name'] or '未命名教学班'))
            self.current_course_record=None
        finally:self._loading_classes=False;self.restoring_autosave=previous
        self._sync_class_controls();self.recalculate_and_reload();self.update_course_archive_text();self.save_autosaved_draft()

    def add_teaching_class(self,name=None):
        self.leave_combined_entry()
        self.commit_editors();self._capture_class_state()
        if not self.class_var.get().strip():
            self.class_var.set(self.next_class_name());self._capture_class_state()
        if name is None:name=self.next_class_name(len(self.class_rosters)+1)
        name=str(name).strip()
        if not name or any(r['class_name'].strip()==name for r in self.class_rosters):
            messagebox.showerror('教学班未创建','名称不能为空，也不能与本课程的已有教学班重名。');return
        roster=dict(id=str(uuid.uuid4()),class_name=name,students=[],report_notes={})
        if not self.save_autosaved_draft():
            messagebox.showerror('未新增教学班',self.save_status.get());return
        self.class_rosters.append(roster)
        self.switch_teaching_class(roster['id'])
        if self.active_class_id==roster['id']:
            self.save_autosaved_draft()
            self.settings_name_entry.focus_set();self.settings_name_entry.selection_range(0,'end');self.settings_name_entry.icursor('end')
        else:
            self.class_rosters.pop();self._sync_class_controls()

    def remove_teaching_class(self):
        self.leave_combined_entry();self.commit_editors();self._capture_class_state()
        reason=self.class_deletion_reason()
        if reason:
            self._sync_class_controls();messagebox.showinfo('不能删除所选班',reason);return
        name=self._active_class()['class_name']
        if not messagebox.askyesno('删除空教学班',f'确定删除空教学班“{name}”？删除前将备份整门课，其他班和合并意见保留。',default='no'):return
        # Recheck after the modal dialog before saving or mutating any roster.
        reason=self.class_deletion_reason()
        if reason:
            self._sync_class_controls();messagebox.showinfo('不能删除所选班',reason);return
        if not self.save_autosaved_draft():
            messagebox.showerror('删除已停止',self.save_status.get());return
        backup=self._build_config(True)
        try:
            self.backup_course('移除教学班前')
            config=copy.deepcopy(backup)
            groups=[r for r in config['class_rosters'] if r['id']!=self.active_class_id]
            config.update(class_rosters=groups,active_class_id=groups[0]['id'],report_scope='current')
            self.apply_config_dict(config,autosave_after_apply=False)
            if not self.save_autosaved_draft():raise OSError(self.save_status.get())
        except Exception as exc:
            self.apply_config_dict(backup,autosave_after_apply=False)
            messagebox.showerror('教学班未删除',str(exc))

    def enrollment_scope_changed(self):
        self.commit_editors();self.statistics_data=b'';self.recalculate_and_reload();self.schedule_autosave()

    def report_scope_changed(self):
        self.commit_editors();self._capture_class_state()
        self._load_report_notes();self._sync_class_controls()
        self.statistics_data=b'';self.recalculate_and_reload();self.schedule_autosave()

    def _output_config(self):
        config=self._build_config(True)
        for key in ['class_rosters','active_class_id','combined_notes','report_scope','subject_id','autosaved_at']:
            config.pop(key,None)
        if self.report_scope.get()=='all':
            names=[r['class_name'].strip() for r in self.class_rosters]
            if any(not name for name in names) or len(set(names))!=len(names):
                raise ValueError('合并统计前，请给每个教学班填写不同且非空的名称。')
            config['class_scope']='all';config['class_names']=names
            label='、'.join(names)
            config['class_name']='合并（'+(label if len(label)<=38 else f'{len(names)} 个教学班')+'）'
            config['students']=[dict(copy.deepcopy(student),class_name=roster['class_name']) for roster in self.class_rosters for student in roster['students']]
            config['student_count']=len(config['students'])
            config['report_info'].update({k:self.combined_notes.get(k,'') for k in self.report_editors})
        else:
            config.pop('class_scope',None);config.pop('class_names',None)
            config['report_info'].update(self._active_class()['report_notes'])
        return config

# The shared model is imported after the mixin so either module can be imported first.
from windows_app import APP_VERSION, StudentRow, QuestionType, GroupItem, CourseRecord, EditableTreeview, parse_points, clean_number, expanded_question_ids
