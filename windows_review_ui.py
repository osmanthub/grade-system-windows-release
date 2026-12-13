"""Windows review interface. Course storage is kept in the review app directory."""
from __future__ import annotations
import copy
import json
import math
import os
import tempfile
from pathlib import Path
from datetime import datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from windows_app import StudentRow, QuestionType, GroupItem, EditableTreeview, parse_points, clean_number, expanded_question_ids
from backend_generate import run as run_backend_generation, make_questions, make_groups, invert_groups
from statistics_pdf import preview_statistics, SECTIONS
from student_import_plan import run_payload

class ReviewFeatures:
    def _build_ui(self):
        self.review_fields = {k: tk.StringVar(value='0.650' if k == 'threshold' else '') for k in
            ['assessment_date','threshold','teacher','signature_date']}
        self.report_editors = {}
        self.selected_sections = {key:tk.BooleanVar(value=True) for key in SECTIONS}
        self.entry_scale = tk.StringVar(value='标准')
        self.entry_only = tk.BooleanVar(value=False)
        self.entry_location = tk.StringVar(value='点击单元格后双击或按 Enter 开始录入。')
        self.save_status = tk.StringVar(value='自动保存已就绪')
        self.entry_font_size = 11
        self.statistics_data = b''
        self.statistics_document = None
        self.stats_page = 0
        self.preview_job = None
        self._unreadable_draft = False
        super()._build_ui()
        self.notebook.bind('<<NotebookTabChanged>>', self.tab_changed)
        for variable in self.review_fields.values(): variable.trace_add('write',lambda *_:self.schedule_autosave())
        ttk.Label(self, textvariable=self.save_status, anchor='w').pack(fill='x',padx=16,pady=(0,3))

    def _basic_settings_tab(self,parent):
        outer=super()._basic_settings_tab(parent)
        # The scrollable document is the frame inside the canvas.
        canvas=next(x for x in outer.winfo_children() if isinstance(x,tk.Canvas))
        content=canvas.winfo_children()[0]
        form=self._section(content,'报告封面与达成标准')
        for index,(key,label) in enumerate([('teacher','任课教师'),('assessment_date','考评日期'),('signature_date','复核日期'),('threshold','达成标准')]):
            ttk.Label(form,text=label).grid(row=index//2,column=index%2*2,padx=8,pady=5,sticky='w')
            ttk.Entry(form,textvariable=self.review_fields[key],width=28).grid(row=index//2,column=index%2*2+1,padx=8,pady=5,sticky='ew')
        return outer

    def _score_entry_tab(self,parent):
        frame=ttk.Frame(parent,padding=6)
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
        ttk.Label(footer,text='↑ ↓ 换学生　Tab 下一格').pack(side='right')
        self.student_table_container=ttk.Frame(frame);self.student_table_container.pack(fill='both',expand=True)
        self.student_table=None
        self.student_xscroll=ttk.Scrollbar(self.student_table_container,orient='horizontal')
        self.student_yscroll=ttk.Scrollbar(self.student_table_container,orient='vertical')
        self.configure_student_table()
        return frame

    def configure_student_table(self):
        if getattr(self,'student_table',None): self.student_table._destroy_entry(commit=True)
        super().configure_student_table()
        self.apply_entry_display(commit=False)

    def apply_entry_display(self,commit=True):
        if commit: self.commit_editors()
        height,font,width={'紧凑':(28,10,70),'标准':(34,11,82),'放大':(48,14,118)}[self.entry_scale.get()]
        self.entry_font_size=font
        ttk.Style(self).configure('Scores.Treeview',rowheight=height,font=('Microsoft YaHei UI',font))
        tree=self.student_table
        columns=list(tree['columns'])
        tree['displaycolumns']=[c for c in columns if not self.entry_only.get() or c=='index' or c in tree.editable_columns]
        for i,q in enumerate(self.question_scores):
            col='q:'+q['qid'];tree.column(col,width=width,minwidth=60)
            tree.heading(col,text=f"{q['qid']}({clean_number(q['max_score'])})")
        if commit: self.schedule_autosave()

    def entry_focus(self,tree,item,column):
        if tree is not self.student_table:return
        row=int(item)
        if row>=len(self.students):return
        s=self.students[row]
        title=tree.heading(column,'text')
        self.entry_location.set(f'第 {row+1} 行　{s.student_id}　{s.name}　{title}')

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
        for i,typ in enumerate(self.question_types,7):
            indices=[j for j,q in enumerate(self.question_scores) if q['type_name']==typ.name]
            try:
                if any(not math.isfinite(float(student.scores[j])) or not 0<=float(student.scores[j])<=self.question_scores[j]['max_score'] for j in indices):values[i]=''
            except (ValueError,IndexError):values[i]=''
        return values

    def _statistics_tab(self,parent):
        frame=ttk.Frame(parent,padding=8);self.statistics_frame=frame
        side=ttk.Frame(frame,width=260,padding=10);side.pack(side='left',fill='y');side.pack_propagate(False)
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
        self.statistics_canvas.configure(yscrollcommand=scroll.set);self.statistics_canvas.pack(fill='both',expand=True)
        self.statistics_canvas.bind('<Configure>',self.schedule_render)
        self.statistics_canvas.bind('<MouseWheel>',lambda e:self.statistics_canvas.yview_scroll(-int(e.delta/120),'units'))
        return frame

    def statistics_selection_changed(self):self.refresh_statistics();self.schedule_autosave()

    def tab_changed(self,event=None):
        self.commit_editors()
        if self.notebook.index(self.notebook.select())==3:self.refresh_statistics()
        else:self.statistics_data=b''
        if self.notebook.index(self.notebook.select())==4:self.refresh_attainment()

    def refresh_statistics(self):
        if not hasattr(self,'statistics_canvas'):return
        self.statistics_data=b''
        if self.statistics_document:self.statistics_document.close();self.statistics_document=None
        self.statistics_canvas.delete('all');self.statistics_page_menu['values']=[]
        self.statistics_page_menu.set('');self.stats_page=0
        self.statistics_save.state(['disabled']);self.statistics_excel.state(['disabled'])
        self.previous_button.state(['disabled']);self.next_button.state(['disabled'])
        try:
            result=preview_statistics(self._build_config(True))
            self.statistics_summary.set(f"名单 {result['roster']} 人　期末录全 {result['complete']} 人\n\n平时均分　{result['usual']}\n期末均分　{result['exam']}\n总评均分　{result['total']}")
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
        self.stats_page=max(0,min(index,len(self.statistics_document)-1))
        self.statistics_page_menu.current(self.stats_page)
        self.previous_button.state(['!disabled'] if self.stats_page>0 else ['disabled'])
        self.next_button.state(['!disabled'] if self.stats_page<len(self.statistics_document)-1 else ['disabled'])
        self.statistics_canvas.yview_moveto(0);self.render_statistics_page()

    def render_statistics_page(self):
        self.preview_job=None
        if not self.statistics_document:return
        from PIL import ImageTk
        page=self.statistics_document[self.stats_page]
        try:
            width,height=page.get_size();cw=max(200,self.statistics_canvas.winfo_width()-24);ch=max(200,self.statistics_canvas.winfo_height()-24)
            factor=cw/width
            if self.stats_zoom.get()=='整页':factor=min(factor,ch/height)
            bitmap=page.render(scale=factor)
            try:self.statistics_image=ImageTk.PhotoImage(bitmap.to_pil().copy(),master=self)
            finally:bitmap.close()
            self.statistics_canvas.delete('all')
            x=max(12,(self.statistics_canvas.winfo_width()-self.statistics_image.width())//2)
            self.statistics_canvas.create_image(x,12,image=self.statistics_image,anchor='nw')
            self.statistics_canvas.configure(scrollregion=(0,0,self.statistics_canvas.winfo_width(),self.statistics_image.height()+24))
        finally:page.close()

    def save_statistics_pdf(self):
        if not self.statistics_data:return
        path=filedialog.asksaveasfilename(title='保存成绩统计报告',defaultextension='.pdf',filetypes=[('PDF','*.pdf')],initialfile=(self.course_var.get() or '未命名课程')+'_成绩统计报告.pdf')
        if path:
            try:Path(path).write_bytes(self.statistics_data)
            except OSError as exc:messagebox.showerror('保存失败',str(exc))

    def _attainment_tab(self,parent):
        outer,content=self._scrollable_tab(parent)
        self._heading(content,'课程目标达成度分析','平时成绩和期末题组得分按权重综合计算。教师意见随科目保存。')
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
            config=self._build_config(True);questions=make_questions(config['question_types']);ids={q.qid for q in questions}
            groups=make_groups(config['target_points'],ids,'课程目标')
            knowledge=make_groups(config['knowledge_points'],ids,'知识点')
            report=analyze(config,questions,invert_groups(knowledge),groups)
            text=f'学生 {len(report.students)} 人\n综合达成度 {report.attainment:.3f}\n达成标准 {report.threshold:.3f}\n\n'
            text+='\n'.join(f'目标 {g[0]}　{g[1]}　综合达成度 {g[-1]:.3f}' for g in report.groups)
        except Exception as exc:text=str(exc)
        self.attainment_summary_text.configure(state='normal');self.attainment_summary_text.delete('1.0','end');self.attainment_summary_text.insert('1.0',text);self.attainment_summary_text.configure(state='disabled')

    def recalculate_and_reload(self):
        self.update_question_total_label()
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
        return config

    def apply_config_dict(self,config,autosave_after_apply=True):
        self.commit_editors()
        previous=self.restoring_autosave;self.restoring_autosave=True
        try:
            for key,var in [('course_name',self.course_var),('class_name',self.class_var),('term',self.term_var)]:var.set(str(config.get(key,'')))
            for key,var,default in [('usual_weight',self.usual_weight_var,.3),('final_weight',self.final_weight_var,.7)]:var.set(str(config.get(key,default)))
            self.question_types=[];self.students=[]
            self.entry_scale.set({'compact':'紧凑','standard':'标准','enlarged':'放大'}.get(config.get('score_entry_scale'),'标准'))
            self.entry_only.set(bool(config.get('entry_only',False)))
            for k,v in self.selected_sections.items():v.set(k in config.get('statistics_sections',SECTIONS))
            info=config.get('report_info') or {}
            for k,v in self.review_fields.items():v.set(str(info.get(k,'0.650' if k=='threshold' else '')))
            for k,v in self.report_editors.items():v.delete('1.0','end');v.insert('1.0',str(info.get(k,'')))
            super().apply_config_dict(config,autosave_after_apply=False)
            for key,var,default in [('usual_weight',self.usual_weight_var,.3),('final_weight',self.final_weight_var,.7)]:var.set(str(config.get(key,default)))
            self.recalculate_and_reload()
        finally:self.restoring_autosave=previous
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
        if self._unreadable_draft:
            self.save_status.set('原草稿无法读取，请新建科目，原件已保留。');return
        try:
            super().save_autosaved_draft()
            self.save_status.set('已自动保存 '+datetime.now().strftime('%H:%M:%S'))
        except Exception as exc:self.save_status.set('保存失败，请重试。'+str(exc))

    def restore_autosaved_draft(self):
        # Invalid files are kept for recovery and must never be overwritten.
        if self.subject_drafts:self.current_subject_id=self.subject_drafts[0].id
        path=self.autosave_draft_path()
        if not path.exists():return
        try:
            config=json.loads(path.read_text(encoding='utf-8'))
            assert isinstance(config.get('students'),list) and isinstance(config.get('question_types'),list)
            self.apply_config_dict(config,autosave_after_apply=False)
        except Exception:self._unreadable_draft=True;self.save_status.set('草稿无法读取，原件已保留。')

    def on_close(self):
        self.commit_editors()
        super().on_close()

    def on_subject_selected(self,event=None):self.commit_editors();super().on_subject_selected(event)
    def save_current_subject_now(self):self.commit_editors();super().save_current_subject_now()

    def generate_products(self,focus):
        self.commit_editors()
        try:
            config=self._build_config(True);config['skip_word_report']=True
            if focus in ('score_sheet','docx'):
                extension='.xlsx' if focus=='score_sheet' else '.docx'
                path=filedialog.asksaveasfilename(title='保存学生成绩单' if focus=='score_sheet' else '保存课程目标达成度报告',defaultextension=extension,filetypes=[('报告文件','*'+extension)])
                if not path:return
                config['score_output_path' if focus=='score_sheet' else 'report_output_path']=str(Path(path).resolve())
            else:config=self.build_config();config['skip_word_report']=True
            with tempfile.TemporaryDirectory() as folder:
                source=Path(folder)/'config.json';source.write_text(json.dumps(config,ensure_ascii=False),encoding='utf-8')
                result=run_backend_generation(source)
            if focus not in ('score_sheet','docx'):self.remember_course_record(result)
            target=result.get('docx_path') if focus=='docx' else result.get('xlsx_path')
            messagebox.showinfo('已保存',str(target))
        except Exception as exc:messagebox.showerror('报告未生成',str(exc))

    def paste_students_from_clipboard(self):
        self.commit_editors()
        try:self.review_student_import(self.clipboard_get())
        except tk.TclError:return

    def review_student_import(self,text):
        try:
            result=run_payload({'text':text,'existing_students':self._build_config(True)['students'],'question_ids':[q['qid'] for q in self.question_scores]})
            counts=result['summary'];preview='\n'.join(str(x) for x in result['preview'][:12])
            if not messagebox.askokcancel('核对学生导入',f"匹配更新 {counts['matched']} 人，新增 {counts['new']} 人，跳过 {counts['skipped']} 行。\n\n{preview}\n\n仅导入名单时，保留已有成绩。确认导入？"):return
            self.backup_course('导入前')
            self.students=[StudentRow(x['student_id'],x['name'],x['gender'],x['usual'],x['scores']) for x in result['students']]
            self.student_count_var.set(str(len(self.students)));self.reload_student_table();self.recalculate_and_reload();self.schedule_autosave()
        except Exception as exc:messagebox.showerror('学生信息未导入',str(exc))

    def handle_pasted_block(self,tree,start_row,start_column,value):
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
        names=[t.name for t in types]
        if any(not n.strip() for n in names) or len(set(names))!=len(names):raise ValueError('题型名称不能为空或重复。')
        for t in types:parse_points(t.points,t.count)
        old_starts=[];start=0
        for t in self.question_types:old_starts.append(start);start+=t.count
        score_indices=[]
        for new_index,t in enumerate(types):
            old_index=mapping.get(new_index)
            for j in range(t.count):
                score_indices.append(old_starts[old_index]+j if old_index is not None and j<self.question_types[old_index].count else None)
        kept={i for i in score_indices if i is not None};removed=set(range(len(self.question_scores)))-kept
        if removed:
            linked=any(s.scores[i].strip() for s in self.students for i in removed if i<len(s.scores)) or any(set(expanded_question_ids(g.question_ids)) & {f'Q{i+1}' for i in removed} for g in self.target_items+self.knowledge_items)
            if linked and not messagebox.askokcancel('题型变更','将移除小题 '+ '、'.join(f'Q{i+1}' for i in sorted(removed))+'。保留变更前备份后继续？'):return
            self.backup_course('题型变更前')
        id_map={f'Q{old+1}':f'Q{new+1}' for new,old in enumerate(score_indices) if old is not None}
        for student in self.students:student.scores=[student.scores[i] if i is not None and i<len(student.scores) else '' for i in score_indices]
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
        self.commit_editors();super().add_student()
    def delete_student(self):
        self.commit_editors();super().delete_student();self.student_count_var.set(str(len(self.students)))
    def apply_imported_workbook(self,data):
        self.commit_editors();self.backup_course('Excel同步前')
        config=self._build_config(True)
        for key in ['course_name','class_name','student_count','usual_weight','final_weight','question_types','knowledge_points','target_points','students']:
            if key in data:config[key]=data[key]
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
        dialog=tk.Toplevel(self);dialog.title(kind.name+' · 小题满分');dialog.transient(self);dialog.grab_set()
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

    def load_subject_draft(self,subject_id):
        path=self.autosave_draft_path(subject_id)
        try:
            config=json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(config.get('students'),list) or not isinstance(config.get('question_types'),list):raise ValueError('科目数据不完整。')
            # Validate all question maxima before changing the active subject.
            for kind in config['question_types']:parse_points(str(kind.get('points','')),int(kind.get('count',0)))
        except Exception as exc:
            self.update_subject_combo();messagebox.showerror('科目未打开',str(exc));return
        self.current_subject_id=subject_id;self._unreadable_draft=False
        self.apply_config_dict(config,autosave_after_apply=False)
        self.current_course_record=None;self.update_course_archive_text();self.update_subject_combo()

    def create_new_subject(self):
        self.commit_editors();self.save_autosaved_draft()
        self.current_subject_id='subject-'+datetime.now().strftime('%Y%m%d%H%M%S%f')
        self._unreadable_draft=False
        self.reset_for_new_subject();self.save_autosaved_draft();self.update_subject_combo()
