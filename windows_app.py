from __future__ import annotations

import json
import math
import os
import re
import sys
import tempfile
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
import tkinter as tk
from tkinter import ttk

from backend_generate import run as run_backend_generation
from backend_import_workbook import read_workbook


APP_VERSION = "2.3.5"
APP_TITLE = f"学生一体化成绩系统 · 同事审核版 v{APP_VERSION}"


@dataclass
class QuestionType:
    name: str
    count: int
    points: str


@dataclass
class GroupItem:
    name: str
    question_ids: str


@dataclass
class StudentRow:
    student_id: str
    name: str
    gender: str
    usual: str
    scores: list[str]
    enrollment: str = "正常"


@dataclass
class CourseRecord:
    course_name: str
    class_name: str
    term: str
    course_dir: str
    config_path: str
    xlsx_path: str
    docx_path: str
    updated_at: str


@dataclass
class SubjectDraftRecord:
    id: str
    name: str
    updated_at: str


def default_output_dir() -> Path:
    return Path.home() / "Documents" / "学生成绩审核输出"


def app_support_dir() -> Path:
    root = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    path = Path(root) / "学生一体化成绩系统审核版"
    path.mkdir(parents=True, exist_ok=True)
    return path


def fresh_course_defaults() -> dict:
    """Return the empty state used by a first launch or a newly created subject."""
    return {
        "course_name": "",
        "class_name": "",
        "term": "",
        "student_count": "0",
        "usual_weight": "0.30",
        "final_weight": "0.70",
        "output_dir": str(default_output_dir()),
        "question_types": [],
        "knowledge_items": [],
        "target_items": [],
        "students": [],
    }


def clean_number(value: float) -> str:
    if not math.isfinite(value):
        return ""
    if abs(value - round(value)) < 0.000001:
        return str(int(round(value)))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def score_value(text: str) -> float:
    try:
        return float(str(text).strip())
    except (TypeError, ValueError):
        return 0.0


def average(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def standard_deviation(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = average(values)
    return math.sqrt(sum((value - mean) ** 2 for value in values) / (len(values) - 1))


def percentage(numerator: int, denominator: int) -> str:
    return "0%" if denominator <= 0 else f"{numerator / denominator * 100:.1f}%"


def parse_points(text: str, count: int) -> list[float]:
    from grade_workbook import parse_points_text
    return parse_points_text(text, count) if count else []


def question_number(token: str) -> int | None:
    cleaned = (
        str(token)
        .upper()
        .replace("Q", "")
        .replace("第", "")
        .replace("题", "")
        .strip()
    )
    return int(cleaned) if cleaned.isdigit() else None


def expanded_question_ids(text: str) -> list[str]:
    tokens = [part.strip() for part in re.split(r"[、,，;；\s]+", str(text or "")) if part.strip()]
    ids: list[str] = []
    for token in tokens:
        range_token = token.replace("－", "-").replace("—", "-").replace("~", "-")
        parts = [part for part in range_token.split("-") if part]
        if len(parts) == 2:
            start = question_number(parts[0])
            end = question_number(parts[1])
            if start is not None and end is not None and start <= end:
                ids.extend(f"Q{number}" for number in range(start, end + 1))
                continue
        number = question_number(token)
        if number is not None:
            ids.append(f"Q{number}")
    seen: set[str] = set()
    return [qid for qid in ids if not (qid in seen or seen.add(qid))]


class EditableTreeview(ttk.Treeview):
    def __init__(self, master, *, columns: list[str], editable_columns: set[str], on_edit, **kwargs):
        super().__init__(master, columns=columns, show="headings", **kwargs)
        self.editable_columns = editable_columns
        self.on_edit = on_edit
        self._entry: ttk.Entry | None = None
        self._edit_item = ""
        self._edit_column = ""
        self._active_column_index = 0

        self.bind("<Double-1>", self._begin_edit_from_click)
        self.bind("<Return>", self._begin_edit_from_keyboard)
        self.bind("<F2>", self._begin_edit_from_keyboard)
        self.bind("<Left>", lambda event: self._move_active(-1, 0))
        self.bind("<Right>", lambda event: self._move_active(1, 0))
        self.bind("<Up>", lambda event: self._move_active(0, -1))
        self.bind("<Down>", lambda event: self._move_active(0, 1))

    def set_active_cell(self, item: str, column_index: int) -> None:
        if not item:
            return
        self.selection_set(item)
        self.focus(item)
        self._active_column_index = max(0, min(column_index, len(self["columns"]) - 1))
        self.see(item)

    def editable_column_ids(self) -> list[str]:
        return [column for column in self["columns"] if column in self.editable_columns]

    def _begin_edit_from_click(self, event) -> str:
        item = self.identify_row(event.y)
        column_token = self.identify_column(event.x)
        if not item or not column_token:
            return "break"
        displayed = list(self["displaycolumns"])
        if displayed == ["#all"]: displayed = list(self["columns"])
        display_index = int(column_token.replace("#", "")) - 1
        if not 0 <= display_index < len(displayed): return "break"
        column = displayed[display_index]
        column_index = list(self["columns"]).index(column)
        self.set_active_cell(item, column_index)
        self.start_edit(item, column)
        return "break"

    def _begin_edit_from_keyboard(self, event=None) -> str:
        item = self.focus() or (self.selection()[0] if self.selection() else "")
        if item:
            column_id = self["columns"][self._active_column_index]
            self.start_edit(item, column_id)
        return "break"

    def start_edit(self, item: str, column_id: str) -> None:
        if column_id not in self.editable_columns:
            return
        if not self.exists(item): return
        self.see(item)
        displayed = list(self["displaycolumns"])
        if displayed == ["#all"]: displayed = list(self["columns"])
        if column_id not in displayed: return
        widths = [int(self.column(c, "width")) for c in displayed]
        offset = sum(widths[:displayed.index(column_id)])
        total = sum(widths)
        left = self.xview()[0] * total
        size = max(self.winfo_width()-4, 1)
        if offset < left or offset + widths[displayed.index(column_id)] > left + size:
            self.xview_moveto(max(0, min(offset, offset + widths[displayed.index(column_id)] - size)) / max(total,1))
        self.update_idletasks()
        bbox = self.bbox(item, column_id)
        if not bbox: return
        x, y, width, height = bbox
        values = list(self.item(item, "values"))
        column_index = list(self["columns"]).index(column_id)
        current = values[column_index] if column_index < len(values) else ""

        self._destroy_entry(commit=False)
        self._edit_item = item
        self._edit_column = column_id
        self._active_column_index = column_index
        if column_id == "enrollment":
            self._entry = ttk.Combobox(self, values=["正常", "重修"], state="readonly", font=("Microsoft YaHei UI", getattr(self.winfo_toplevel(), "entry_font_size", 11)))
            self._entry.set(current or "正常")
            self._entry.bind('<<ComboboxSelected>>', lambda event: self._commit_entry())
        else:
            self._entry = ttk.Entry(self, font=("Microsoft YaHei UI", getattr(self.winfo_toplevel(), "entry_font_size", 11)))
        if column_id != "enrollment": self._entry.insert(0, current)
        self._entry.place(x=x, y=y, width=width, height=height)
        self._entry.focus_set()
        self._entry.icursor(tk.END)
        self._entry.selection_range(0, tk.END)
        self._entry.bind("<Return>", lambda event: self._commit_entry())
        self._entry.bind("<Escape>", lambda event: self._destroy_entry(commit=False))
        self._entry.bind("<FocusOut>", lambda event: self._commit_entry())
        self._entry.bind("<Tab>", lambda event: self._commit_and_move(1, 0))
        self._entry.bind("<ISO_Left_Tab>", lambda event: self._commit_and_move(-1, 0))
        self._entry.bind("<Shift-Tab>", lambda event: self._commit_and_move(-1, 0))
        self._entry.bind("<Left>", lambda event: self._commit_and_move(-1, 0))
        self._entry.bind("<Right>", lambda event: self._commit_and_move(1, 0))
        self._entry.bind("<Up>", lambda event: self._commit_and_move(0, -1))
        self._entry.bind("<Down>", lambda event: self._commit_and_move(0, 1))
        owner = self.winfo_toplevel()
        if hasattr(owner, "live_table_edit"):
            self._entry.bind("<KeyRelease>", lambda event: owner.live_table_edit(self))
            owner.entry_focus(self, item, column_id)

    def _commit_entry(self, event=None) -> str:
        self._destroy_entry(commit=True)
        return "break"

    def _destroy_entry(self, commit: bool) -> None:
        if self._entry is None:
            return
        value = self._entry.get()
        entry = self._entry
        item = self._edit_item
        column = self._edit_column
        self._entry = None
        self._edit_item = ""
        self._edit_column = ""
        entry.destroy()
        if commit and item and column:
            self.on_edit(self, item, column, value)

    def _commit_and_move(self, dx: int, dy: int) -> str:
        item = self._edit_item
        column_index = self._active_column_index
        self._destroy_entry(commit=True)
        self.set_active_cell(item, column_index)
        self.after(10, lambda: self._move_active(dx, dy, edit=True))
        return "break"

    def _move_active(self, dx: int, dy: int, edit: bool = False) -> str:
        items = list(self.get_children(""))
        if not items:
            return "break"
        item = self.focus() or (self.selection()[0] if self.selection() else items[0])
        row_index = items.index(item) if item in items else 0
        column_index = self._active_column_index
        columns = list(self["columns"])
        max_steps = max(len(items) * len(columns), 1)

        for _ in range(max_steps):
            if dy < 0:
                if row_index == 0:
                    break
                row_index -= 1
            elif dy > 0:
                if row_index >= len(items) - 1:
                    break
                row_index += 1
            elif dx < 0:
                if column_index > 0:
                    column_index -= 1
                elif row_index > 0:
                    row_index -= 1
                    column_index = len(columns) - 1
                else:
                    break
            elif dx > 0:
                if column_index < len(columns) - 1:
                    column_index += 1
                elif row_index < len(items) - 1:
                    row_index += 1
                    column_index = 0
                else:
                    break
            target_column = columns[column_index]
            if target_column in self.editable_columns:
                target_item = items[row_index]
                self.set_active_cell(target_item, column_index)
                if edit:
                    self.after(10, lambda item=target_item, column=target_column: self.start_edit(item, column))
                return "break"
        return "break"


class GradeWindowsApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1320x860")
        self.minsize(1160, 720)

        defaults = fresh_course_defaults()
        self.question_types: list[QuestionType] = list(defaults["question_types"])
        self.knowledge_items: list[GroupItem] = list(defaults["knowledge_items"])
        self.target_items: list[GroupItem] = list(defaults["target_items"])
        self.question_scores: list[dict] = []
        self.students: list[StudentRow] = list(defaults["students"])
        self.current_course_record: CourseRecord | None = None
        self.recent_course_records: list[CourseRecord] = []
        self.subject_drafts: list[SubjectDraftRecord] = []
        self.current_subject_id = "default"
        self.updating_subject_combo = False
        self.autosave_job: str | None = None
        self.restoring_autosave = False

        self.course_var = tk.StringVar(value=defaults["course_name"])
        self.class_var = tk.StringVar(value=defaults["class_name"])
        self.term_var = tk.StringVar(value=defaults["term"])
        self.student_count_var = tk.StringVar(value=defaults["student_count"])
        self.usual_weight_var = tk.StringVar(value=defaults["usual_weight"])
        self.final_weight_var = tk.StringVar(value=defaults["final_weight"])
        self.output_dir_var = tk.StringVar(value=defaults["output_dir"])
        self.course_archive_var = tk.StringVar(value="尚未生成课程流程文件。")
        self.subject_var = tk.StringVar(value="未命名科目")

        self.basic_entries: list[ttk.Entry] = []
        self.autosave_variables = [
            self.course_var,
            self.class_var,
            self.term_var,
            self.student_count_var,
            self.usual_weight_var,
            self.final_weight_var,
            self.output_dir_var,
        ]
        for variable in self.autosave_variables:
            variable.trace_add("write", lambda *_: self.schedule_autosave())
        self.rebuild_questions_and_students(reset_students=True)
        self._configure_style()
        self._build_ui()
        self.load_course_index()
        self.load_subject_index()
        self.restore_autosaved_draft()
        self.update_subject_combo()
        self.update_course_archive_text()
        self.reload_question_goal_tables()
        self.recalculate_and_reload()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def _configure_style(self) -> None:
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("TNotebook.Tab", padding=(14, 6), font=("Microsoft YaHei UI", 9))
        style.configure("Section.TLabelframe", padding=12, font=("Microsoft YaHei UI", 9, "bold"))
        style.configure("Primary.TButton", padding=(10, 4))
        style.configure("TButton", padding=(8, 4), font=("Microsoft YaHei UI", 9))
        style.configure("TLabel", font=("Microsoft YaHei UI", 9))
        style.configure("TEntry", font=("Microsoft YaHei UI", 9))
        style.configure("Treeview", rowheight=28, font=("Microsoft YaHei UI", 10))
        style.configure("Treeview.Heading", font=("Microsoft YaHei UI", 10, "bold"))

    def _build_ui(self) -> None:
        switcher = ttk.Frame(self, padding=(14, 12, 14, 0))
        switcher.pack(fill=tk.X)
        ttk.Label(switcher, text="当前科目").pack(side=tk.LEFT, padx=(0, 8))
        self.subject_combo = ttk.Combobox(switcher, textvariable=self.subject_var, state="readonly", width=42)
        self.subject_combo.pack(side=tk.LEFT, padx=(0, 8))
        self.subject_combo.bind("<<ComboboxSelected>>", self.on_subject_selected)
        ttk.Button(switcher, text="新建科目", command=self.create_new_subject, style="Primary.TButton").pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(switcher, text="保存当前科目", command=self.save_current_subject_now).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Button(switcher, text="删除当前科目", command=self.delete_current_subject).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Label(switcher, text="切换科目前会自动保存当前科目。", foreground="#666666").pack(side=tk.LEFT)

        notebook = ttk.Notebook(self)
        self.notebook = notebook
        notebook.pack(fill=tk.BOTH, expand=True, padx=14, pady=(8, 14))
        notebook.add(self._basic_settings_tab(notebook), text="1. 基本设置")
        notebook.add(self._question_goal_tab(notebook), text="2. 题型与目标")
        notebook.add(self._score_entry_tab(notebook), text="3. 成绩录入")
        notebook.add(self._statistics_tab(notebook), text="4. 成绩统计报告")
        notebook.add(self._attainment_tab(notebook), text="5. 课程目标达成度分析")

    def _scrollable_tab(self, parent) -> tuple[ttk.Frame, ttk.Frame]:
        outer = ttk.Frame(parent)
        canvas = tk.Canvas(outer, highlightthickness=0)
        outer._vertical_view = canvas
        scrollbar = ttk.Scrollbar(outer, orient=tk.VERTICAL, command=canvas.yview)
        content = ttk.Frame(canvas, padding=16)
        window_id = canvas.create_window((0, 0), window=content, anchor="nw")
        horizontal = ttk.Scrollbar(outer, orient=tk.HORIZONTAL, command=canvas.xview)
        canvas.configure(yscrollcommand=scrollbar.set, xscrollcommand=horizontal.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        def fit_content(event):
            width = max(1, canvas.winfo_width())
            needed = content.winfo_reqwidth()
            wanted = max(needed, width)
            if int(float(canvas.itemcget(window_id, "width") or 0)) != wanted:
                canvas.itemconfigure(window_id, width=wanted)
            if needed > width and not horizontal.winfo_manager():
                horizontal.pack(side=tk.BOTTOM, fill=tk.X, before=canvas)
            elif needed <= width and horizontal.winfo_manager():
                horizontal.pack_forget()
            canvas.configure(scrollregion=canvas.bbox("all"))

        content.bind("<Configure>", fit_content)
        canvas.bind("<Configure>", fit_content)
        return outer, content

    def _heading(self, parent, title: str, subtitle: str) -> None:
        ttk.Label(parent, text=title, font=("Microsoft YaHei UI", 14, "bold")).pack(anchor="w", pady=(0, 2))
        ttk.Label(parent, text=subtitle, foreground="#666666", wraplength=1050, font=("Microsoft YaHei UI", 9)).pack(anchor="w", pady=(0, 10))

    def _section(self, parent, title: str) -> ttk.LabelFrame:
        frame = ttk.LabelFrame(parent, text=title, padding=12, style="Section.TLabelframe")
        frame.pack(fill=tk.X, pady=(0, 12))
        return frame

    def _basic_settings_tab(self, parent) -> ttk.Frame:
        outer, content = self._scrollable_tab(parent)
        self._heading(content, "基本设置", "填写课程、班级、学期、学生人数和成绩权重；后续成绩表、统计工作簿和 Word 报告都会引用这些信息。")
        section = self._section(content, "课程与评价参数")
        for col in range(4):
            section.columnconfigure(col, weight=1)

        fields = [
            ("课程名称", self.course_var),
            ("班级", self.class_var),
            ("学期", self.term_var),
            ("学生人数", self.student_count_var),
            ("平时分权重", self.usual_weight_var),
            ("期末权重", self.final_weight_var),
            ("输出目录", self.output_dir_var),
        ]
        for index, (label, variable) in enumerate(fields):
            row = index // 2
            col = (index % 2) * 2
            ttk.Label(section, text=label).grid(row=row, column=col, sticky="w", padx=(0, 8), pady=6)
            entry = ttk.Entry(section, textvariable=variable)
            entry.grid(row=row, column=col + 1, sticky="ew", padx=(0, 16), pady=6)
            self.basic_entries.append(entry)
            self._bind_basic_entry_navigation(entry)
        ttk.Button(section, text="选择...", command=self.choose_output_dir).grid(row=3, column=3, sticky="e", padx=(0, 16), pady=6)

        archive = self._section(content, "课程流程文件")
        ttk.Label(
            archive,
            textvariable=self.course_archive_var,
            foreground="#666666",
            wraplength=1000,
            justify=tk.LEFT,
        ).pack(fill=tk.X)
        actions = ttk.Frame(content)
        actions.pack(fill=tk.X)
        ttk.Button(actions, text="应用学生人数并生成成绩表", command=self.apply_student_count, style="Primary.TButton").pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(actions, text="打开课程文件夹", command=self.open_current_course_folder).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(actions, text="打开最近课程", command=self.open_recent_course_config).pack(side=tk.LEFT, padx=(0, 8))
        return outer

    def _bind_basic_entry_navigation(self, entry: ttk.Entry) -> None:
        entry.bind("<Down>", lambda event, e=entry: self._move_basic_focus(e, 1))
        entry.bind("<Right>", lambda event, e=entry: self._move_basic_focus(e, 1))
        entry.bind("<Tab>", lambda event, e=entry: self._move_basic_focus(e, 1))
        entry.bind("<Up>", lambda event, e=entry: self._move_basic_focus(e, -1))
        entry.bind("<Left>", lambda event, e=entry: self._move_basic_focus(e, -1))
        entry.bind("<Shift-Tab>", lambda event, e=entry: self._move_basic_focus(e, -1))

    def _move_basic_focus(self, entry: ttk.Entry, delta: int) -> str:
        if entry not in self.basic_entries:
            return "break"
        index = self.basic_entries.index(entry)
        target_index = max(0, min(index + delta, len(self.basic_entries) - 1))
        target = self.basic_entries[target_index]
        target.focus_set()
        target.icursor(tk.END)
        return "break"

    def _question_goal_tab(self, parent) -> ttk.Frame:
        outer, content = self._scrollable_tab(parent)
        self._heading(content, "题型与目标", "设置题型数量、每题分值、知识点题组和课程目标题组。题号按 Q1、Q2、Q3 通排，也支持 Q1-Q5。")

        type_section = self._section(content, "题型设置")
        self.question_total_label = ttk.Label(type_section, text="")
        self.question_total_label.pack(anchor="w", pady=(0, 8))
        self.question_type_table = EditableTreeview(
            type_section,
            columns=["name", "count", "points"],
            editable_columns={"name", "count", "points"},
            on_edit=self.on_table_edit,
            height=7,
        )
        self._setup_tree(self.question_type_table, [("name", "题型", 260), ("count", "题目数量", 160), ("points", "每题分值", 240)])
        self.question_type_table.pack(fill=tk.X)
        self._button_row(type_section, [("新增题型", self.add_question_type), ("删除题型", self.delete_question_type), ("应用题型并重建成绩表", self.apply_question_types)])

        knowledge_section = self._section(content, "知识点设置")
        self.knowledge_table = EditableTreeview(
            knowledge_section,
            columns=["name", "question_ids"],
            editable_columns={"name", "question_ids"},
            on_edit=self.on_table_edit,
            height=7,
        )
        self._setup_tree(self.knowledge_table, [("name", "知识点", 360), ("question_ids", "题目序号", 620)])
        self.knowledge_table.pack(fill=tk.X)
        self._button_row(knowledge_section, [("+ 添加一行知识点", self.add_knowledge), ("- 删除选中的知识点", self.delete_knowledge)])
        ttk.Label(
            knowledge_section,
            text="删除前请先点选知识点表中的一行；新增后会自动跳到新行，可直接填写知识点和题号。",
            foreground="#666666",
            wraplength=1000,
        ).pack(anchor="w", pady=(2, 0))

        target_section = self._section(content, "课程目标设置")
        self.target_table = EditableTreeview(
            target_section,
            columns=["name", "question_ids"],
            editable_columns={"name", "question_ids"},
            on_edit=self.on_table_edit,
            height=7,
        )
        self._setup_tree(self.target_table, [("name", "课程目标", 360), ("question_ids", "题目序号", 620)])
        self.target_table.pack(fill=tk.X)
        self._button_row(target_section, [("+ 添加一行课程目标", self.add_target), ("- 删除选中的课程目标", self.delete_target)])
        ttk.Label(
            target_section,
            text="删除前请先点选课程目标表中的一行；新增后会自动跳到新行，可直接填写课程目标和题号。",
            foreground="#666666",
            wraplength=1000,
        ).pack(anchor="w", pady=(2, 0))
        return outer

    def _score_entry_tab(self, parent) -> ttk.Frame:
        frame = ttk.Frame(parent, padding=16)
        self._heading(frame, "成绩录入", "输入学生信息、平时成绩和每道题得分。录入后可直接导出 Excel 到指定输出文件夹，也可从该 Excel 同步回系统。")
        toolbar = ttk.Frame(frame)
        toolbar.pack(fill=tk.X, pady=(0, 8))
        ttk.Button(toolbar, text="粘贴学生成绩", command=self.paste_students_from_clipboard).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(toolbar, text="选择输出文件夹", command=self.choose_output_dir).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(toolbar, text="导出当前成绩到 Excel", command=self.export_scores_to_excel, style="Primary.TButton").pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(toolbar, text="从 Excel 同步成绩", command=self.import_from_excel).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(toolbar, text="新增学生", command=self.add_student).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(toolbar, text="删除学生", command=self.delete_student).pack(side=tk.LEFT, padx=(0, 8))

        output_row = ttk.Frame(frame)
        output_row.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(output_row, text="输出目录：", foreground="#666666").pack(side=tk.LEFT)
        ttk.Label(output_row, textvariable=self.output_dir_var, foreground="#666666", wraplength=980).pack(side=tk.LEFT, fill=tk.X, expand=True)

        table_frame = ttk.Frame(frame)
        table_frame.pack(fill=tk.BOTH, expand=True)
        self.student_table_container = table_frame
        self.student_table = None
        self.student_xscroll = ttk.Scrollbar(table_frame, orient=tk.HORIZONTAL)
        self.student_yscroll = ttk.Scrollbar(table_frame, orient=tk.VERTICAL)
        self.configure_student_table()
        return frame

    def _statistics_tab(self, parent) -> ttk.Frame:
        frame = ttk.Frame(parent, padding=16)
        self._heading(frame, "成绩统计报告", "预览总体统计、成绩分布、男女生统计、题型统计和正态分布图；生成按钮会同时同步 Excel 和 Word 数据。")
        button_row = ttk.Frame(frame)
        button_row.pack(fill=tk.X, pady=(0, 10))
        ttk.Button(button_row, text="生成 Excel 成绩统计报告", command=lambda: self.generate_products("xlsx")).pack(side=tk.LEFT)
        preview = ttk.PanedWindow(frame, orient=tk.VERTICAL)
        preview.pack(fill=tk.BOTH, expand=True)
        text_frame = ttk.Frame(preview)
        self.grade_summary_text = tk.Text(text_frame, height=14, wrap="word", font=("Microsoft YaHei UI", 10))
        self.grade_summary_text.pack(fill=tk.BOTH, expand=True)
        preview.add(text_frame, weight=2)
        chart_frame = ttk.LabelFrame(preview, text="正态分布预览", padding=10)
        self.chart_canvas = tk.Canvas(chart_frame, height=260, bg="white", highlightthickness=1, highlightbackground="#d0d0d0")
        self.chart_canvas.pack(fill=tk.BOTH, expand=True)
        preview.add(chart_frame, weight=1)
        return frame

    def _attainment_tab(self, parent) -> ttk.Frame:
        frame = ttk.Frame(parent, padding=16)
        self._heading(frame, "课程目标达成度分析", "按知识点和课程目标题组统计得分率，并生成 Word 课程目标达成度分析报告。")
        button_row = ttk.Frame(frame)
        button_row.pack(fill=tk.X, pady=(0, 10))
        ttk.Button(button_row, text="生成 Word 课程目标达成度分析报告", command=lambda: self.generate_products("docx")).pack(side=tk.LEFT)
        self.attainment_summary_text = tk.Text(frame, wrap="word", font=("Microsoft YaHei UI", 10))
        self.attainment_summary_text.pack(fill=tk.BOTH, expand=True)
        return frame

    def _setup_tree(self, tree: EditableTreeview, columns: list[tuple[str, str, int]]) -> None:
        for column_id, title, width in columns:
            tree.heading(column_id, text=title)
            tree.column(column_id, width=width, minwidth=90, stretch=True)

    def _button_row(self, parent, buttons: list[tuple[str, object]]) -> None:
        row = ttk.Frame(parent)
        row.pack(anchor="w", pady=(8, 0))
        for text, command in buttons:
            ttk.Button(row, text=text, command=command).pack(side=tk.LEFT, padx=(0, 8))

    def rebuild_questions_and_students(self, reset_students: bool) -> None:
        self.question_scores = []
        q_number = 1
        for question_type in self.question_types:
            points = parse_points(question_type.points, question_type.count)
            for max_score in points:
                self.question_scores.append({"qid": f"Q{q_number}", "type_name": question_type.name, "max_score": max_score})
                q_number += 1
        desired_count = max(int(score_value(self.student_count_var.get())), 0)
        if reset_students or not self.students:
            self.students = [StudentRow("", "", "", "", [""] * len(self.question_scores)) for _ in range(desired_count)]
        else:
            if len(self.students) < desired_count:
                self.students.extend(StudentRow("", "", "", "", [""] * len(self.question_scores)) for _ in range(desired_count - len(self.students)))
            elif len(self.students) > desired_count:
                self.students = self.students[:desired_count]
            for student in self.students:
                if len(student.scores) < len(self.question_scores):
                    student.scores.extend([""] * (len(self.question_scores) - len(student.scores)))
                elif len(student.scores) > len(self.question_scores):
                    student.scores = student.scores[: len(self.question_scores)]

    def reload_question_goal_tables(self) -> None:
        self._reload_tree(self.question_type_table, [[item.name, item.count, item.points] for item in self.question_types])
        self._reload_tree(self.knowledge_table, [[item.name, item.question_ids] for item in self.knowledge_items])
        self._reload_tree(self.target_table, [[item.name, item.question_ids] for item in self.target_items])
        self.update_question_total_label()

    def _reload_tree(self, tree: ttk.Treeview, rows: list[list[object]]) -> None:
        for item in tree.get_children(""):
            tree.delete(item)
        for index, row in enumerate(rows):
            tree.insert("", tk.END, iid=str(index), values=row)

    def configure_student_table(self) -> None:
        if self.student_table is not None:
            self.student_table.destroy()

        columns = ["index", "student_id", "name", "gender", "usual", "final", "total", "enrollment"]
        columns.extend([f"type:{item.name}" for item in self.question_types])
        columns.extend([f"q:{question['qid']}" for question in self.question_scores])
        editable = {"student_id", "name", "gender", "usual", "enrollment"} | {f"q:{question['qid']}" for question in self.question_scores}
        self.student_table = EditableTreeview(
            self.student_table_container,
            columns=columns,
            editable_columns=editable,
            on_edit=self.on_table_edit,
            height=18,
            xscrollcommand=self.student_xscroll.set,
            yscrollcommand=self.student_yscroll.set,
        )
        self.student_xscroll.configure(command=self.student_table.xview)
        self.student_yscroll.configure(command=self.student_table.yview)
        titles = {
            "index": "序号",
            "student_id": "学号",
            "name": "姓名",
            "gender": "性别",
            "usual": "平时成绩",
            "final": "期末成绩",
            "total": "总评成绩",
            "enrollment": "修读性质",
        }
        for column in columns:
            if column.startswith("type:"):
                title = f"{column[5:]}总分"
                width = 110
            elif column.startswith("q:"):
                title = column[2:]
                width = 78
            else:
                title = titles[column]
                width = 56 if column == "index" else (120 if column not in {"student_id", "gender"} else 90)
            self.student_table.heading(column, text=title)
            self.student_table.column(column, width=width, minwidth=70, stretch=False)
        self.student_table.configure(style="Scores.Treeview")
        self.student_table.grid(row=0, column=0, sticky="nsew")
        self.student_yscroll.grid(row=0, column=1, sticky="ns")
        self.student_xscroll.grid(row=1, column=0, sticky="ew")
        self.student_table_container.rowconfigure(0, weight=1)
        self.student_table_container.columnconfigure(0, weight=1)
        self.reload_student_table()

    def reload_student_table(self) -> None:
        if self.student_table is None:
            return
        for item in self.student_table.get_children(""):
            self.student_table.delete(item)
        for index, student in enumerate(self.students):
            self.student_table.insert("", tk.END, iid=str(index), values=self.student_values(index, student))

    def student_values(self, row_index: int, student: StudentRow) -> list[str]:
        values = [
            str(row_index + 1),
            student.student_id,
            student.name,
            student.gender,
            student.usual,
            clean_number(self.final_score(student)),
            clean_number(self.total_score(student)),
            student.enrollment,
        ]
        values.extend(clean_number(self.type_score(student, item.name)) for item in self.question_types)
        values.extend(student.scores[index] if index < len(student.scores) else "" for index, _ in enumerate(self.question_scores))
        return values

    def on_table_edit(self, tree: ttk.Treeview, item: str, column: str, value: str) -> None:
        row = int(item)
        if "\t" in value or "\n" in value or "\r" in value:
            if self.handle_pasted_block(tree, row, column, value):
                return
        if tree is self.question_type_table and row < len(self.question_types):
            if column == "name":
                self.question_types[row].name = value
            elif column == "count":
                self.question_types[row].count = max(int(score_value(value)), 0)
            elif column == "points":
                self.question_types[row].points = value
            self.apply_question_types()
            return
        if tree is self.knowledge_table and row < len(self.knowledge_items):
            if column == "name":
                self.knowledge_items[row].name = value
            elif column == "question_ids":
                self.knowledge_items[row].question_ids = value
            self.reload_question_goal_tables()
            self.recalculate_and_reload()
            self.schedule_autosave()
            return
        if tree is self.target_table and row < len(self.target_items):
            if column == "name":
                self.target_items[row].name = value
            elif column == "question_ids":
                self.target_items[row].question_ids = value
            self.reload_question_goal_tables()
            self.recalculate_and_reload()
            self.schedule_autosave()
            return
        if tree is self.student_table and row < len(self.students):
            student = self.students[row]
            if column == "student_id":
                student.student_id = value
            elif column == "name":
                student.name = value
            elif column == "gender":
                student.gender = value
            elif column == "usual":
                student.usual = value
            elif column == "enrollment":
                student.enrollment = value if value in ("正常", "重修") else "正常"
            elif column.startswith("q:"):
                qid = column[2:]
                for index, question in enumerate(self.question_scores):
                    if question["qid"] == qid and index < len(student.scores):
                        student.scores[index] = value
                        break
            self.reload_student_table()
            self.recalculate_and_reload()
            self.schedule_autosave()

    def handle_pasted_block(self, tree: ttk.Treeview, start_row: int, start_column: str, value: str) -> bool:
        rows = self.parse_clipboard_rows(value)
        if not rows:
            return False
        columns = list(tree["columns"])
        try:
            start_column_index = columns.index(start_column)
        except ValueError:
            return False
        first_question_index = next((index for index, col in enumerate(columns) if str(col).startswith("q:")), len(columns))
        if tree is self.student_table and start_column_index <= first_question_index:
            self.apply_clipboard_rows_to_students(rows, start_row=start_row)
            self.student_count_var.set(str(len(self.students)))
            self.reload_student_table()
        else:
            self.apply_clipboard_grid(rows, tree, start_row, start_column_index)
            if tree is self.student_table:
                self.reload_student_table()
            elif tree is self.question_type_table:
                self.apply_question_types()
                return True
            else:
                self.reload_question_goal_tables()
        self.recalculate_and_reload()
        self.schedule_autosave()
        return True

    def apply_clipboard_rows_to_students(self, rows: list[list[str]], start_row: int = 0) -> None:
        if not rows:
            return
        has_header = self.row_looks_like_header(rows[0])
        data_rows = rows[1:] if has_header else rows
        if not data_rows:
            return
        mapping = self.clipboard_mapping(rows[0]) if has_header else self.inferred_clipboard_mapping(data_rows[0])
        parsed: list[StudentRow] = []
        for parts in data_rows:
            student = self.parse_clipboard_student(parts, mapping)
            if student.student_id.strip() or student.name.strip():
                parsed.append(student)
        if not parsed:
            return
        required_count = max(len(self.students), start_row + len(parsed))
        while len(self.students) < required_count:
            self.students.append(StudentRow("", "", "", "", [""] * len(self.question_scores)))
        for offset, student in enumerate(parsed):
            self.students[start_row + offset] = student

    def apply_clipboard_grid(self, rows: list[list[str]], tree: ttk.Treeview, start_row: int, start_column_index: int) -> None:
        columns = list(tree["columns"])
        for row_offset, parts in enumerate(rows):
            target_row = start_row + row_offset
            if target_row < 0 or target_row >= len(tree.get_children("")):
                continue
            target_column_index = start_column_index
            for cell_value in parts:
                while target_column_index < len(columns) and not self.is_editable_column(tree, columns[target_column_index]):
                    target_column_index += 1
                if target_column_index >= len(columns):
                    break
                self.update_model_value(tree, target_row, columns[target_column_index], cell_value)
                target_column_index += 1

    def is_editable_column(self, tree: ttk.Treeview, column: str) -> bool:
        if isinstance(tree, EditableTreeview):
            return column in tree.editable_columns
        return False

    def update_model_value(self, tree: ttk.Treeview, row: int, column: str, value: str) -> None:
        if tree is self.question_type_table and row < len(self.question_types):
            if column == "name":
                self.question_types[row].name = value
            elif column == "count":
                self.question_types[row].count = max(int(score_value(value)), 0)
            elif column == "points":
                self.question_types[row].points = value
        elif tree is self.knowledge_table and row < len(self.knowledge_items):
            if column == "name":
                self.knowledge_items[row].name = value
            elif column == "question_ids":
                self.knowledge_items[row].question_ids = value
        elif tree is self.target_table and row < len(self.target_items):
            if column == "name":
                self.target_items[row].name = value
            elif column == "question_ids":
                self.target_items[row].question_ids = value
        elif tree is self.student_table and row < len(self.students):
            student = self.students[row]
            if column == "student_id":
                student.student_id = value
            elif column == "name":
                student.name = value
            elif column == "gender":
                student.gender = value
            elif column == "usual":
                student.usual = value
            elif column == "enrollment":
                student.enrollment = value if value in ("正常", "重修") else "正常"
            elif column.startswith("q:"):
                qid = column[2:]
                for index, question in enumerate(self.question_scores):
                    if question["qid"] == qid and index < len(student.scores):
                        student.scores[index] = value
                        break

    def apply_student_count(self) -> None:
        self.rebuild_questions_and_students(reset_students=False)
        self.configure_student_table()
        self.recalculate_and_reload()
        self.schedule_autosave()

    def apply_question_types(self) -> None:
        self.rebuild_questions_and_students(reset_students=False)
        self.reload_question_goal_tables()
        self.configure_student_table()
        self.recalculate_and_reload()
        self.schedule_autosave()

    def add_question_type(self) -> None:
        self.question_types.append(QuestionType("新题型", 1, "10"))
        self.apply_question_types()

    def delete_question_type(self) -> None:
        selected = self.question_type_table.selection()
        if selected:
            index = int(selected[0])
            if 0 <= index < len(self.question_types):
                self.question_types.pop(index)
                self.apply_question_types()

    def add_knowledge(self) -> None:
        self.knowledge_items.append(GroupItem("新知识点", "Q1"))
        self.reload_question_goal_tables()
        self._select_tree_row(self.knowledge_table, len(self.knowledge_items) - 1, edit=True)
        self.schedule_autosave()

    def delete_knowledge(self) -> None:
        selected = self.knowledge_table.selection()
        if not selected:
            messagebox.showinfo("请选择知识点", "请先在知识点表中点选要删除的一行，再点击“- 删除选中的知识点”。")
            return
        index = int(selected[0])
        if 0 <= index < len(self.knowledge_items):
            self.knowledge_items.pop(index)
            self.reload_question_goal_tables()
            self._select_tree_row(self.knowledge_table, min(index, len(self.knowledge_items) - 1))
            self.recalculate_and_reload()
            self.schedule_autosave()

    def add_target(self) -> None:
        self.target_items.append(GroupItem("新课程目标", "Q1"))
        self.reload_question_goal_tables()
        self._select_tree_row(self.target_table, len(self.target_items) - 1, edit=True)
        self.schedule_autosave()

    def delete_target(self) -> None:
        selected = self.target_table.selection()
        if not selected:
            messagebox.showinfo("请选择课程目标", "请先在课程目标表中点选要删除的一行，再点击“- 删除选中的课程目标”。")
            return
        index = int(selected[0])
        if 0 <= index < len(self.target_items):
            self.target_items.pop(index)
            self.reload_question_goal_tables()
            self._select_tree_row(self.target_table, min(index, len(self.target_items) - 1))
            self.recalculate_and_reload()
            self.schedule_autosave()

    def _select_tree_row(self, tree: EditableTreeview, index: int, edit: bool = False) -> None:
        if index < 0:
            return
        item_id = str(index)
        if item_id not in tree.get_children(""):
            return
        tree.set_active_cell(item_id, 0)
        if edit:
            tree.after(50, lambda: tree.start_edit(item_id, tree["columns"][0]))

    def add_student(self) -> None:
        self.students.append(StudentRow("", "", "", "", [""] * len(self.question_scores)))
        self.student_count_var.set(str(len(self.students)))
        self.reload_student_table()
        self.schedule_autosave()

    def delete_student(self) -> None:
        selected = self.student_table.selection() if self.student_table else []
        if selected:
            index = int(selected[0])
            if 0 <= index < len(self.students):
                self.students.pop(index)
                self.student_count_var.set(str(len(self.students)))
                self.reload_student_table()
                self.recalculate_and_reload()
                self.schedule_autosave()

    def choose_output_dir(self) -> None:
        selected = filedialog.askdirectory(title="选择 Excel 和 Word 报告保存位置", initialdir=self.output_dir_var.get())
        if selected:
            self.output_dir_var.set(selected)
            self.schedule_autosave()

    def paste_students_from_clipboard(self) -> None:
        try:
            text = self.clipboard_get()
        except tk.TclError:
            return
        rows = self.parse_clipboard_rows(text)
        if not rows:
            return
        old_students = self.students
        self.students = []
        self.apply_clipboard_rows_to_students(rows, start_row=0)
        if self.students:
            self.student_count_var.set(str(len(self.students)))
            self.configure_student_table()
            self.recalculate_and_reload()
            self.schedule_autosave()
        else:
            self.students = old_students

    def parse_clipboard_rows(self, text: str) -> list[list[str]]:
        return [
            [part.strip() for part in line.split("\t")]
            for line in text.splitlines()
            if line.strip()
        ]

    def normalized_header(self, text: str) -> str:
        return str(text).lower().replace(" ", "").replace("　", "").replace("（", "(").replace("）", ")")

    def row_looks_like_header(self, row: list[str]) -> bool:
        hits = 0
        for raw in row:
            header = self.normalized_header(raw)
            if any(key in header for key in ("序号", "学号", "姓名", "性别", "平时", "期末", "总评")) or self.question_header_index(header) is not None:
                hits += 1
        return hits >= 2

    def inferred_clipboard_mapping(self, first_row: list[str]) -> dict:
        has_leading_index = self.first_clipboard_column_looks_like_index(first_row)
        base = 1 if has_leading_index else 0
        if self.looks_like_gender(self.value_at(first_row, base + 2)):
            student_id = base
            name = base + 1
            gender = base + 2
        elif self.looks_like_gender(self.value_at(first_row, base + 1)):
            student_id = None
            name = base
            gender = base + 1
        else:
            student_id = base
            name = base + 1
            gender = base + 2
        usual = gender + 1
        return {
            "student_id": student_id,
            "name": name,
            "gender": gender,
            "usual": usual,
            "questions": [usual + 1 + i for i in range(len(self.question_scores))],
        }

    def first_clipboard_column_looks_like_index(self, row: list[str]) -> bool:
        if len(row) < 4:
            return False
        first = self.value_at(row, 0)
        if not first.isdigit() or not (0 < int(first) < 10000):
            return False
        if self.looks_like_gender(self.value_at(row, 3)):
            return True
        if self.looks_like_gender(self.value_at(row, 2)):
            return True
        second = self.value_at(row, 1)
        third = self.value_at(row, 2)
        return self.looks_like_student_id(second) and not self.looks_like_student_id(third)

    def value_at(self, row: list[str], index: int) -> str:
        return str(row[index]).strip() if 0 <= index < len(row) else ""

    def looks_like_gender(self, value: str) -> bool:
        normalized = self.normalized_header(value)
        return normalized in {"男", "女", "m", "f", "male", "female"}

    def looks_like_student_id(self, value: str) -> bool:
        text = str(value).strip()
        if len(text) < 4:
            return False
        digits = "".join(char for char in text if char.isdigit())
        return len(digits) >= 4

    def clipboard_mapping(self, headers: list[str]) -> dict:
        mapping = {"student_id": None, "name": None, "gender": None, "usual": None, "enrollment": None, "questions": [None] * len(self.question_scores)}
        for index, raw in enumerate(headers):
            header = self.normalized_header(raw)
            if header in {"序号", "编号", "index", "no", "no."}:
                continue
            if mapping["student_id"] is None and ("学号" in header or header in {"studentid", "id"}):
                mapping["student_id"] = index
            elif mapping["name"] is None and ("姓名" in header or header == "name"):
                mapping["name"] = index
            elif mapping["gender"] is None and ("性别" in header or header == "gender"):
                mapping["gender"] = index
            elif header in {"修读性质", "修读类型", "enrollment"}:
                mapping["enrollment"] = index
            elif mapping["usual"] is None and ("平时" in header or "过程" in header or header == "usual"):
                mapping["usual"] = index
            elif any(key in header for key in ("期末", "总评", "总分", "平均", "得分率")):
                continue
            else:
                q_index = self.question_header_index(header)
                if q_index is not None and 0 <= q_index < len(self.question_scores):
                    mapping["questions"][q_index] = index
        if not any(value is not None for value in mapping["questions"]):
            cursor = max((mapping["usual"] if mapping["usual"] is not None else 3) + 1, 4)
            for q_index in range(len(self.question_scores)):
                while cursor < len(headers) and any(key in self.normalized_header(headers[cursor]) for key in ("期末", "总评", "总分")):
                    cursor += 1
                mapping["questions"][q_index] = cursor if cursor < len(headers) else None
                cursor += 1
        return mapping

    def question_header_index(self, header: str) -> int | None:
        cleaned = str(header).replace("第", "").replace("题", "").replace("得分", "").replace("分", "")
        if cleaned.startswith("q"):
            digits = ""
            for char in cleaned[1:]:
                if char.isdigit():
                    digits += char
                else:
                    break
            return int(digits) - 1 if digits and int(digits) > 0 else None
        if "题" in header:
            digits = ""
            for char in cleaned:
                if char.isdigit():
                    digits += char
                elif digits:
                    break
            return int(digits) - 1 if digits and int(digits) > 0 else None
        return None

    def parse_clipboard_student(self, parts: list[str], mapping: dict) -> StudentRow:
        def value(index):
            return parts[index] if index is not None and 0 <= index < len(parts) else ""

        scores = [value(index) for index in mapping["questions"]]
        return StudentRow(value(mapping["student_id"]), value(mapping["name"]), value(mapping["gender"]), value(mapping["usual"]), scores, value(mapping.get("enrollment")) or "正常")

    def import_from_excel(self) -> None:
        selected = filedialog.askopenfilename(
            title="选择已填写成绩的 Excel 工作簿",
            filetypes=[("Excel 工作簿", "*.xlsx *.xlsm"), ("所有文件", "*.*")],
            initialdir=self.output_dir_var.get(),
        )
        if not selected:
            return
        try:
            data = read_workbook(Path(selected))
            self.apply_imported_workbook(data)
            messagebox.showinfo("Excel 成绩已同步到 App", f"已读取：\n{selected}")
        except Exception as exc:
            messagebox.showerror("Excel 同步失败", str(exc))

    def export_scores_to_excel(self) -> None:
        self.generate_products("score_xlsx")

    def course_index_path(self) -> Path:
        return app_support_dir() / "课程记录索引.json"

    def subject_index_path(self) -> Path:
        return app_support_dir() / "科目草稿索引.json"

    def subject_draft_dir(self) -> Path:
        path = app_support_dir() / "科目草稿"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def autosave_draft_path(self, subject_id: str | None = None) -> Path:
        return self.subject_draft_dir() / f"{self.sanitized_subject_id(subject_id or self.current_subject_id)}.json"

    def schedule_autosave(self) -> None:
        if self.restoring_autosave:
            return
        if self.autosave_job:
            self.after_cancel(self.autosave_job)
        self.autosave_job = self.after(600, self.save_autosaved_draft)

    def save_autosaved_draft(self) -> None:
        self.autosave_job = None
        config = self._build_config(include_blank_students=True)
        config["autosaved_at"] = datetime.now().isoformat(timespec="seconds")
        config["subject_id"] = self.current_subject_id
        temp_path = self.autosave_draft_path().with_suffix(".tmp")
        temp_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        temp_path.replace(self.autosave_draft_path())
        self.upsert_subject_draft(self.current_subject_id, self.subject_display_name(config), str(config["autosaved_at"]))
        self.save_subject_index()
        self.update_subject_combo()

    def restore_autosaved_draft(self) -> None:
        if not self.subject_drafts:
            self.migrate_legacy_autosave_if_needed()
        if self.current_subject_id == "default" and self.subject_drafts:
            self.current_subject_id = self.subject_drafts[0].id
        path = self.autosave_draft_path()
        if not path.exists():
            return
        try:
            config = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return
        self.restoring_autosave = True
        try:
            self.apply_config_dict(config, autosave_after_apply=False)
        finally:
            self.restoring_autosave = False

    def legacy_autosave_draft_path(self) -> Path:
        return app_support_dir() / "自动保存草稿.json"

    def load_subject_index(self) -> None:
        path = self.subject_index_path()
        if not path.exists():
            self.subject_drafts = []
            return
        try:
            items = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            self.subject_drafts = []
            return
        self.subject_drafts = [
            SubjectDraftRecord(str(item.get("id") or ""), str(item.get("name") or "未命名科目"), str(item.get("updated_at") or ""))
            for item in items
            if item.get("id")
        ]

    def save_subject_index(self) -> None:
        data = [{"id": item.id, "name": item.name, "updated_at": item.updated_at} for item in self.subject_drafts]
        temp_path = self.subject_index_path().with_suffix(".tmp")
        temp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        temp_path.replace(self.subject_index_path())

    def upsert_subject_draft(self, subject_id: str, name: str, updated_at: str) -> None:
        record = SubjectDraftRecord(subject_id, name or "未命名科目", updated_at)
        self.subject_drafts = [item for item in self.subject_drafts if item.id != subject_id]
        self.subject_drafts.insert(0, record)

    def update_subject_combo(self) -> None:
        if not hasattr(self, "subject_combo"):
            return
        self.updating_subject_combo = True
        values = [item.name for item in self.subject_drafts] or ["未命名科目"]
        self.subject_combo.configure(values=values)
        selected = next((item.name for item in self.subject_drafts if item.id == self.current_subject_id), values[0])
        self.subject_var.set(selected)
        self.updating_subject_combo = False

    def subject_display_name(self, config: dict | None = None) -> str:
        course = str((config or {}).get("course_name") or self.course_var.get()).strip()
        klass = str((config or {}).get("class_name") or self.class_var.get()).strip()
        term = str((config or {}).get("term") or self.term_var.get()).strip()
        count = len((config or {}).get("class_rosters", getattr(self,"class_rosters",[])))
        if count > 1: klass = f"{count} 个教学班"
        parts = [value for value in [course, klass, term] if value]
        return " - ".join(parts) if parts else "未命名科目"

    def sanitized_subject_id(self, subject_id: str) -> str:
        value = re.sub(r"[^A-Za-z0-9_-]+", "_", subject_id).strip("_")
        return value or "default"

    def migrate_legacy_autosave_if_needed(self) -> None:
        legacy = self.legacy_autosave_draft_path()
        target = self.autosave_draft_path("default")
        if not legacy.exists() or target.exists():
            return
        try:
            config = json.loads(legacy.read_text(encoding="utf-8"))
        except Exception:
            return
        config["subject_id"] = "default"
        target.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        self.upsert_subject_draft("default", self.subject_display_name(config), str(config.get("autosaved_at") or ""))
        self.save_subject_index()

    def on_subject_selected(self, _event=None) -> None:
        if self.updating_subject_combo:
            return
        index = self.subject_combo.current()
        if not (0 <= index < len(self.subject_drafts)):
            return
        selected_id = self.subject_drafts[index].id
        if selected_id == self.current_subject_id:
            return
        self.save_autosaved_draft()
        self.load_subject_draft(selected_id)

    def save_current_subject_now(self) -> None:
        self.save_autosaved_draft()
        messagebox.showinfo("当前科目已保存", f"已保存：{self.subject_display_name()}")

    def create_new_subject(self) -> None:
        self.save_autosaved_draft()
        self.current_subject_id = f"subject-{datetime.now().strftime('%Y%m%d%H%M%S')}"
        self.reset_for_new_subject()
        self.save_autosaved_draft()
        self.update_subject_combo()

    def delete_current_subject(self) -> None:
        name = self.subject_display_name()
        confirmed = messagebox.askyesno(
            "删除当前科目",
            f"将删除科目“{name}”及其全部教学班的本地草稿。\n\n已导出的 Excel、Word、PDF 和课程文件夹不会删除。\n\n是否删除？",
        )
        if not confirmed:
            return
        path = self.autosave_draft_path()
        try:
            if path.exists():
                path.unlink()
            self.subject_drafts = [item for item in self.subject_drafts if item.id != self.current_subject_id]
            self.save_subject_index()
            self.current_subject_id = f"subject-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
            self.reset_for_new_subject()
            self.save_autosaved_draft()
            self.update_subject_combo()
        except Exception as exc:
            messagebox.showerror("删除科目失败", str(exc))

    def load_subject_draft(self, subject_id: str) -> None:
        self.current_subject_id = subject_id
        path = self.autosave_draft_path(subject_id)
        if not path.exists():
            self.reset_for_new_subject()
            self.save_autosaved_draft()
            return
        try:
            config = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return
        self.restoring_autosave = True
        try:
            self.apply_config_dict(config, autosave_after_apply=False)
        finally:
            self.restoring_autosave = False
        self.current_course_record = None
        self.update_course_archive_text()
        self.update_subject_combo()

    def reset_for_new_subject(self) -> None:
        self.restoring_autosave = True
        try:
            defaults = fresh_course_defaults()
            self.course_var.set(defaults["course_name"])
            self.class_var.set(defaults["class_name"])
            self.term_var.set(defaults["term"])
            self.student_count_var.set(defaults["student_count"])
            self.usual_weight_var.set(defaults["usual_weight"])
            self.final_weight_var.set(defaults["final_weight"])
            self.output_dir_var.set(defaults["output_dir"])
            self.question_types = list(defaults["question_types"])
            self.knowledge_items = list(defaults["knowledge_items"])
            self.target_items = list(defaults["target_items"])
            self.students = list(defaults["students"])
            self.current_course_record = None
            self.rebuild_questions_and_students(reset_students=True)
            self.reload_question_goal_tables()
            self.configure_student_table()
            self.recalculate_and_reload()
            self.update_course_archive_text()
        finally:
            self.restoring_autosave = False

    def on_close(self) -> None:
        try:
            self.save_autosaved_draft()
        finally:
            self.destroy()

    def load_course_index(self) -> None:
        path = self.course_index_path()
        if not path.exists():
            self.recent_course_records = []
            self.current_course_record = None
            return
        try:
            items = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            self.recent_course_records = []
            self.current_course_record = None
            return
        self.recent_course_records = [record for record in (self.course_record_from_dict(item) for item in items) if record]
        self.current_course_record = self.recent_course_records[0] if self.recent_course_records else None

    def save_course_index(self) -> None:
        data = [self.course_record_to_dict(record) for record in self.recent_course_records]
        self.course_index_path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def course_record_from_dict(self, item: dict) -> CourseRecord | None:
        course_dir = str(item.get("course_dir") or "")
        if not course_dir:
            return None
        return CourseRecord(
            course_name=str(item.get("course_name") or ""),
            class_name=str(item.get("class_name") or ""),
            term=str(item.get("term") or ""),
            course_dir=course_dir,
            config_path=str(item.get("config_path") or ""),
            xlsx_path=str(item.get("xlsx_path") or ""),
            docx_path=str(item.get("docx_path") or ""),
            updated_at=str(item.get("updated_at") or ""),
        )

    def course_record_to_dict(self, record: CourseRecord) -> dict:
        return {
            "course_name": record.course_name,
            "class_name": record.class_name,
            "term": record.term,
            "course_dir": record.course_dir,
            "config_path": record.config_path,
            "xlsx_path": record.xlsx_path,
            "docx_path": record.docx_path,
            "updated_at": record.updated_at,
        }

    def remember_course_record(self, result: dict) -> None:
        record = CourseRecord(
            course_name=self.course_var.get(),
            class_name=self.class_var.get(),
            term=self.term_var.get(),
            course_dir=str(result.get("course_dir") or ""),
            config_path=str(result.get("config_path") or ""),
            xlsx_path=str(result.get("xlsx_path") or ""),
            docx_path=str(result.get("docx_path") or ""),
            updated_at=datetime.now().isoformat(timespec="seconds"),
        )
        if not record.course_dir:
            return
        self.current_course_record = record
        self.recent_course_records = [item for item in self.recent_course_records if item.course_dir != record.course_dir]
        self.recent_course_records.insert(0, record)
        self.recent_course_records = self.recent_course_records[:20]
        self.save_course_index()
        self.update_course_archive_text()

    def update_course_archive_text(self) -> None:
        record = self.current_course_record
        if record and record.course_dir:
            self.course_archive_var.set(
                f"当前课程：{record.course_name or self.course_var.get()}\n"
                f"课程文件夹：{record.course_dir}\n"
                f"Excel：{record.xlsx_path or '尚未生成'}\n"
                f"Word：{record.docx_path or '尚未生成'}"
            )
        else:
            self.course_archive_var.set("尚未生成课程流程文件。点击“生成 Excel 成绩统计报告”或“生成 Word 课程目标达成度分析报告”后，系统会为当前课程建立独立文件夹并记录在软件中。")

    def open_current_course_folder(self) -> None:
        record = self.current_course_record
        if not record or not record.course_dir:
            messagebox.showinfo("尚未生成课程文件夹", "请先生成 Excel 成绩统计报告或 Word 课程目标达成度分析报告。")
            return
        path = Path(record.course_dir)
        if not path.exists():
            messagebox.showwarning("课程文件夹不存在", f"找不到课程文件夹：\n{path}")
            return
        os.startfile(path)

    def open_recent_course_config(self) -> None:
        selected = filedialog.askopenfilename(
            title="选择某门课文件夹中的“课程配置.json”",
            initialdir=self.output_dir_var.get(),
            filetypes=[("课程配置", "课程配置.json"), ("JSON 文件", "*.json"), ("所有文件", "*.*")],
        )
        if not selected:
            return
        try:
            self.apply_config_file(Path(selected))
            messagebox.showinfo("课程已打开", f"已恢复课程配置：\n{selected}")
        except Exception as exc:
            messagebox.showerror("打开课程失败", str(exc))

    def apply_config_file(self, path: Path) -> None:
        config = json.loads(path.read_text(encoding="utf-8"))
        self.apply_config_dict(config)
        course_dir = str(path.parent)
        self.current_course_record = CourseRecord(
            course_name=self.course_var.get(),
            class_name=self.class_var.get(),
            term=self.term_var.get(),
            course_dir=course_dir,
            config_path=str(path),
            xlsx_path=str(config.get("last_xlsx_path") or ""),
            docx_path=str(config.get("last_docx_path") or ""),
            updated_at=datetime.now().isoformat(timespec="seconds"),
        )
        self.recent_course_records = [item for item in self.recent_course_records if item.course_dir != course_dir]
        self.recent_course_records.insert(0, self.current_course_record)
        self.save_course_index()
        self.update_course_archive_text()
        self.schedule_autosave()

    def apply_config_dict(self, config: dict, autosave_after_apply: bool = True) -> None:
        if config.get("course_name"):
            self.course_var.set(str(config["course_name"]))
        if config.get("class_name"):
            self.class_var.set(str(config["class_name"]))
        if config.get("term"):
            self.term_var.set(str(config["term"]))
        if config.get("student_count") is not None:
            self.student_count_var.set(str(int(config.get("student_count") or 1)))
        if config.get("usual_weight") is not None:
            self.usual_weight_var.set(f"{float(config.get('usual_weight') or 0.3):.2f}")
        if config.get("final_weight") is not None:
            self.final_weight_var.set(f"{float(config.get('final_weight') or 0.7):.2f}")
        if config.get("output_dir"):
            self.output_dir_var.set(str(config["output_dir"]))
        if config.get("question_types"):
            self.question_types = [
                QuestionType(str(item.get("name", "")), int(item.get("count") or 0), str(item.get("points") or "0"))
                for item in config["question_types"]
                if item.get("name") and int(item.get("count") or 0) > 0
            ]
        self.rebuild_questions_and_students(reset_students=True)
        self.knowledge_items = [GroupItem(str(item.get("name", "")), str(item.get("question_ids", ""))) for item in config.get("knowledge_points", []) if item.get("name")]
        self.target_items = [GroupItem(str(item.get("name", "")), str(item.get("question_ids", ""))) for item in config.get("target_points", []) if item.get("name")]
        if config.get("students"):
            self.students = []
            for item in config["students"]:
                scores = [str(value) for value in (item.get("scores") or [])]
                if len(scores) < len(self.question_scores):
                    scores.extend([""] * (len(self.question_scores) - len(scores)))
                self.students.append(StudentRow(str(item.get("student_id", "")), str(item.get("name", "")), str(item.get("gender", "")), str(item.get("usual", "")), scores[: len(self.question_scores)], str(item.get("enrollment") or "正常")))
            self.student_count_var.set(str(len(self.students)))
        self.reload_question_goal_tables()
        self.configure_student_table()
        self.recalculate_and_reload()
        if autosave_after_apply:
            self.schedule_autosave()

    def apply_imported_workbook(self, data: dict) -> None:
        self.apply_config_dict({
            "course_name": data.get("course_name"),
            "class_name": data.get("class_name"),
            "student_count": data.get("student_count") or len(data.get("students", [])) or 1,
            "usual_weight": data.get("usual_weight") or 0.3,
            "final_weight": data.get("final_weight") or 0.7,
            "question_types": data.get("question_types") or [],
            "knowledge_points": data.get("knowledge_points") or [],
            "target_points": data.get("target_points") or [],
            "students": data.get("students") or [],
        })

    def valid_students(self) -> list[StudentRow]:
        return [student for student in self.students if student.student_id.strip() or student.name.strip()]

    def paper_total_score(self) -> float:
        return sum(question["max_score"] for question in self.question_scores)

    def final_score(self, student: StudentRow) -> float:
        return sum(score_value(value) for value in student.scores)

    def type_score(self, student: StudentRow, type_name: str) -> float:
        total = 0.0
        for index, question in enumerate(self.question_scores):
            if question["type_name"] == type_name and index < len(student.scores):
                total += score_value(student.scores[index])
        return total

    def total_score(self, student: StudentRow) -> float:
        usual_weight = score_value(self.usual_weight_var.get())
        final_weight = score_value(self.final_weight_var.get())
        return score_value(student.usual) * usual_weight + self.final_score(student) * final_weight

    def group_max_score(self, question_ids: str) -> float:
        ids = set(expanded_question_ids(question_ids))
        return sum(question["max_score"] for question in self.question_scores if question["qid"] in ids)

    def group_score(self, student: StudentRow, question_ids: str) -> float:
        ids = set(expanded_question_ids(question_ids))
        total = 0.0
        for index, question in enumerate(self.question_scores):
            if question["qid"] in ids and index < len(student.scores):
                total += score_value(student.scores[index])
        return total

    def distribution_bands(self, finals: list[float]) -> list[tuple[str, int]]:
        return [
            ("0-59", len([value for value in finals if value < 60])),
            ("60-69", len([value for value in finals if 60 <= value < 70])),
            ("70-79", len([value for value in finals if 70 <= value < 80])),
            ("80-89", len([value for value in finals if 80 <= value < 90])),
            ("90及以上", len([value for value in finals if value >= 90])),
        ]

    def recalculate_and_reload(self) -> None:
        self.update_question_total_label()
        valid = self.valid_students()
        finals = [self.final_score(student) for student in valid]
        self.grade_summary_text.delete("1.0", tk.END)
        self.grade_summary_text.insert("1.0", self.grade_statistics_summary(valid, finals))
        self.attainment_summary_text.delete("1.0", tk.END)
        self.attainment_summary_text.insert("1.0", self.attainment_summary(valid))
        self.draw_normal_chart(finals)

    def update_question_total_label(self) -> None:
        if not hasattr(self, "question_total_label"):
            return
        paper_total = self.paper_total_score()
        parts = []
        for question_type in self.question_types:
            max_score = sum(question["max_score"] for question in self.question_scores if question["type_name"] == question_type.name)
            parts.append(f"{question_type.name}：{question_type.count}题/{clean_number(max_score)}分")
        self.question_total_label.configure(text=f"题目总数：{len(self.question_scores)}    试卷总分：{clean_number(paper_total)}分    {'    '.join(parts)}")

    def grade_statistics_summary(self, valid: list[StudentRow], finals: list[float]) -> str:
        avg = average(finals)
        max_score = max(finals) if finals else 0.0
        min_score = min(finals) if finals else 0.0
        pass_count = len([value for value in finals if value >= 60])
        distribution = "    ".join(f"{label}：{count}人（{percentage(count, len(finals))}）" for label, count in self.distribution_bands(finals))
        male = [student for student in valid if "男" in student.gender]
        female = [student for student in valid if "女" in student.gender]
        type_lines = []
        for question_type in self.question_types:
            max_type_score = sum(question["max_score"] for question in self.question_scores if question["type_name"] == question_type.name)
            avg_type_score = average([self.type_score(student, question_type.name) for student in valid])
            rate = f"{avg_type_score / max_type_score * 100:.1f}%" if max_type_score > 0 else "0%"
            type_lines.append(f"{question_type.name}：满分 {clean_number(max_type_score)}，平均得分 {clean_number(avg_type_score)}，得分率 {rate}")
        return (
            f"课程：{self.course_var.get()}\n"
            f"班级：{self.class_var.get()}    学期：{self.term_var.get()}\n"
            f"题目数量：{len(self.question_scores)}    试卷满分：{clean_number(self.paper_total_score())}    已录入学生：{len(valid)}\n"
            f"期末平均分：{clean_number(avg)}    最高分：{clean_number(max_score)}    最低分：{clean_number(min_score)}\n"
            f"及格人数：{pass_count}    及格率：{percentage(pass_count, len(valid))}\n\n"
            f"成绩分布：\n{distribution}\n\n"
            f"男女生成绩统计：\n总体：{clean_number(avg)}    男生：{clean_number(average([self.final_score(s) for s in male]))}（{len(male)}人）    女生：{clean_number(average([self.final_score(s) for s in female]))}（{len(female)}人）\n\n"
            f"题型统计：\n" + "\n".join(type_lines)
        )

    def attainment_summary(self, valid: list[StudentRow]) -> str:
        usual_avg = average([score_value(student.usual) for student in valid])
        target_lines = []
        for item in self.target_items:
            max_score = self.group_max_score(item.question_ids)
            avg_score = average([self.group_score(student, item.question_ids) for student in valid])
            rate = f"{avg_score / max_score * 100:.1f}%" if max_score > 0 else "0%"
            target_lines.append(f"{item.name}：{item.question_ids}；题组满分 {clean_number(max_score)}，平均得分 {clean_number(avg_score)}，得分率 {rate}")
        knowledge_lines = []
        for item in self.knowledge_items:
            max_score = self.group_max_score(item.question_ids)
            avg_score = average([self.group_score(student, item.question_ids) for student in valid])
            rate = f"{avg_score / max_score * 100:.1f}%" if max_score > 0 else "0%"
            knowledge_lines.append(f"{item.name}：{item.question_ids}；得分率 {rate}")
        return (
            f"课程：{self.course_var.get()}\n"
            f"班级：{self.class_var.get()}    学期：{self.term_var.get()}\n"
            f"已录入学生：{len(valid)}    试卷满分：{clean_number(self.paper_total_score())}\n"
            f"平时分权重：{self.usual_weight_var.get()}    期末权重：{self.final_weight_var.get()}    平时分均值：{clean_number(usual_avg)}\n\n"
            "课程目标达成统计：\n"
            + ("\n".join(target_lines) if target_lines else "尚未设置课程目标。")
            + "\n\n知识点达成统计：\n"
            + ("\n".join(knowledge_lines) if knowledge_lines else "尚未设置知识点。")
        )

    def draw_normal_chart(self, finals: list[float]) -> None:
        if not hasattr(self, "chart_canvas"):
            return
        canvas = self.chart_canvas
        canvas.delete("all")
        width = max(canvas.winfo_width(), 700)
        height = max(canvas.winfo_height(), 240)
        margin_left, margin_right, margin_top, margin_bottom = 50, 25, 25, 40
        plot_w = width - margin_left - margin_right
        plot_h = height - margin_top - margin_bottom
        canvas.create_text(margin_left, 12, text="期末成绩直方图与正态曲线预览", anchor="w", fill="#333333", font=("Microsoft YaHei UI", 10, "bold"))
        if not finals:
            canvas.create_text(width / 2, height / 2, text="录入成绩后显示图表", fill="#777777")
            return
        paper_total = max(self.paper_total_score(), max(finals), 100)
        bands = self.distribution_bands(finals)
        max_count = max([count for _, count in bands] + [1])
        bar_w = plot_w / max(len(bands), 1) * 0.62
        for index, (label, count) in enumerate(bands):
            center_x = margin_left + (index + 0.5) * plot_w / len(bands)
            bar_h = plot_h * count / max_count
            x0 = center_x - bar_w / 2
            x1 = center_x + bar_w / 2
            y0 = margin_top + plot_h - bar_h
            y1 = margin_top + plot_h
            canvas.create_rectangle(x0, y0, x1, y1, fill="#5B8DEF", outline="")
            canvas.create_text(center_x, y1 + 16, text=label, fill="#444444", font=("Microsoft YaHei UI", 9))
            canvas.create_text(center_x, y0 - 10, text=str(count), fill="#444444", font=("Microsoft YaHei UI", 9))
        canvas.create_line(margin_left, margin_top + plot_h, margin_left + plot_w, margin_top + plot_h, fill="#999999")
        sd = standard_deviation(finals)
        mean = average(finals)
        if len(finals) >= 2 and sd > 0:
            start_x = max(0, mean - 3 * sd)
            end_x = min(paper_total, mean + 3 * sd)
            peak = math.exp(-0.5 * ((mean - mean) / sd) ** 2) / (sd * math.sqrt(2 * math.pi))
            points = []
            for step in range(97):
                score = start_x + (end_x - start_x) * step / 96
                density = math.exp(-0.5 * ((score - mean) / sd) ** 2) / (sd * math.sqrt(2 * math.pi))
                x = margin_left + score / paper_total * plot_w
                y = margin_top + plot_h - density / peak * plot_h * 0.9
                points.extend([x, y])
            canvas.create_line(*points, fill="#D64545", width=2, smooth=True)

    def build_config(self) -> dict:
        return self._build_config(include_blank_students=False)

    def _build_config(self, include_blank_students: bool) -> dict:
        saved_students = self.students if include_blank_students else self.valid_students()
        return {
            "course_name": self.course_var.get(),
            "class_name": self.class_var.get(),
            "term": self.term_var.get(),
            "student_count": int(score_value(self.student_count_var.get()) or len(self.students) or 1),
            "usual_weight": score_value(self.usual_weight_var.get()),
            "final_weight": score_value(self.final_weight_var.get()),
            "output_dir": self.output_dir_var.get(),
            "question_types": [{"name": item.name, "count": item.count, "points": item.points} for item in self.question_types],
            "knowledge_points": [{"name": item.name, "question_ids": item.question_ids} for item in self.knowledge_items],
            "target_points": [{"name": item.name, "question_ids": item.question_ids} for item in self.target_items],
            "students": [{"student_id": item.student_id, "name": item.name, "gender": item.gender, "usual": item.usual, "scores": item.scores, "enrollment": item.enrollment} for item in saved_students],
        }

    def generate_products(self, focus: str) -> None:
        try:
            self.recalculate_and_reload()
            Path(self.output_dir_var.get()).mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as handle:
                json.dump(self.build_config(), handle, ensure_ascii=False, indent=2)
                config_path = Path(handle.name)
            result = run_backend_generation(config_path)
            config_path.unlink(missing_ok=True)
            self.remember_course_record(result)
            xlsx = result.get("xlsx_path", "")
            docx = result.get("docx_path", "")
            if focus == "score_xlsx":
                messagebox.showinfo(
                    "学生成绩 Excel 已导出",
                    f"Excel 文件已保存到指定输出文件夹：\n{xlsx}\n\n后续可在 Excel 中修改成绩，保存后点击“从 Excel 同步成绩”读回系统。",
                )
            elif focus == "xlsx":
                messagebox.showinfo("Excel 成绩统计报告生成成功", f"Excel 文件：\n{xlsx}\n\n已同步生成 Word 达成度报告：\n{docx}")
            else:
                messagebox.showinfo("Word 课程目标达成度分析报告生成成功", f"Word 报告：\n{docx}\n\n已同步生成 Excel 成绩工作簿：\n{xlsx}")
        except Exception:
            messagebox.showerror("生成失败", traceback.format_exc())


# Keep one module identity when launched by the packaged entry point.
sys.modules.setdefault("windows_app", sys.modules[__name__])
from windows_review_ui import ReviewFeatures

class GradeWindowsApp(ReviewFeatures, GradeWindowsApp):
    pass


def main() -> int:
    app = GradeWindowsApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
