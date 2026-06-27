from __future__ import annotations

import csv
import io
import traceback
import sys
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from openpyxl import load_workbook

from generate_course_attainment_report import build_report, compute_goal_results, read_workbook_data
from grade_workbook import (
    DEFAULT_QUESTION_TYPES,
    build_questions,
    KnowledgePointConfig,
    create_grade_workbook,
    parse_knowledge_points,
    parse_points_text,
)


DEFAULT_OUTPUT_NAME = "学生课业成绩分析模板.xlsx"
DEFAULT_REPORT_NAME = "课程目标达成度分析报告.docx"
SCORE_FIRST_DATA_ROW = 5
SCORE_QUESTION_START_COL = 17


def default_output_dir() -> Path:
    return Path.home() / "Documents" / "学生课业成绩分析输出"


def log_path() -> Path:
    path = default_output_dir()
    path.mkdir(parents=True, exist_ok=True)
    return path / "app启动日志.txt"


def write_startup_log(message: str) -> None:
    with log_path().open("a", encoding="utf-8") as handle:
        handle.write(message.rstrip() + "\n")


class GradeApp(tk.Tk):
    """Desktop app for generating a dynamic grade-analysis Excel workbook."""

    def __init__(self) -> None:
        super().__init__()
        try:
            write_startup_log("开始启动学生成绩分析评价 App")
            self.title("学生课业成绩分析与评价")
            self.geometry("1180x900")
            self.minsize(980, 760)

            self.type_count_vars: dict[str, tk.StringVar] = {}
            self.type_score_vars: dict[str, tk.StringVar] = {}

            self.course_var = tk.StringVar(value="金融数学")
            self.class_var = tk.StringVar(value="2026春季教学班")
            self.usual_weight_var = tk.StringVar(value="0.30")
            self.final_weight_var = tk.StringVar(value="0.70")
            self.max_students_var = tk.StringVar(value="120")
            self.output_var = tk.StringVar(value=str(default_output_dir() / DEFAULT_OUTPUT_NAME))
            self.report_xlsx_var = tk.StringVar(value="")
            self.report_output_var = tk.StringVar(value=str(default_output_dir() / DEFAULT_REPORT_NAME))

            self._build_ui()
            write_startup_log("界面构建完成")
        except Exception:
            error_text = traceback.format_exc()
            write_startup_log("界面构建失败：\n" + error_text)
            self._build_startup_error_ui(error_text)

    def _build_startup_error_ui(self, error_text: str) -> None:
        self.title("学生课业成绩分析与评价 - 启动错误")
        self.geometry("900x560")
        frame = ttk.Frame(self, padding=18)
        frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(frame, text="程序启动时遇到错误", font=("Arial", 18, "bold")).pack(anchor="w", pady=(0, 10))
        ttk.Label(frame, text=f"错误日志已保存到：{log_path()}", wraplength=820).pack(anchor="w", pady=(0, 10))
        text = tk.Text(frame, height=22, wrap="word")
        text.pack(fill=tk.BOTH, expand=True)
        text.insert("1.0", error_text)
        text.configure(state="disabled")

    def _build_ui(self) -> None:
        container = ttk.Frame(self, padding=16)
        container.pack(fill=tk.BOTH, expand=True)
        container.columnconfigure(0, weight=1)
        container.rowconfigure(3, weight=1)
        container.rowconfigure(4, weight=1)

        title = ttk.Label(container, text="学生课业成绩分析与评价", font=("Microsoft YaHei", 18, "bold"))
        title.grid(row=0, column=0, sticky="w", pady=(0, 8))

        self._build_basic_frame(container).grid(row=1, column=0, sticky="ew", pady=(0, 10))
        self._build_question_frame(container).grid(row=2, column=0, sticky="ew", pady=(0, 10))
        self._build_knowledge_frame(container).grid(row=3, column=0, sticky="nsew", pady=(0, 10))
        self._build_student_frame(container).grid(row=4, column=0, sticky="nsew", pady=(0, 10))
        self._build_actions(container).grid(row=5, column=0, sticky="ew", pady=(0, 10))
        self._build_report_frame(container).grid(row=6, column=0, sticky="ew")

    def _build_basic_frame(self, parent: ttk.Frame) -> ttk.LabelFrame:
        frame = ttk.LabelFrame(parent, text="一、课程与总评参数", padding=12)
        for col in range(6):
            frame.columnconfigure(col, weight=1)

        ttk.Label(frame, text="课程名称").grid(row=0, column=0, sticky="w")
        ttk.Entry(frame, textvariable=self.course_var).grid(row=1, column=0, sticky="ew", padx=(0, 10))

        ttk.Label(frame, text="班级/教学班").grid(row=0, column=1, sticky="w")
        ttk.Entry(frame, textvariable=self.class_var).grid(row=1, column=1, sticky="ew", padx=(0, 10))

        ttk.Label(frame, text="平时分权重").grid(row=0, column=2, sticky="w")
        ttk.Entry(frame, textvariable=self.usual_weight_var).grid(row=1, column=2, sticky="ew", padx=(0, 10))

        ttk.Label(frame, text="期末权重").grid(row=0, column=3, sticky="w")
        ttk.Entry(frame, textvariable=self.final_weight_var).grid(row=1, column=3, sticky="ew", padx=(0, 10))

        ttk.Label(frame, text="预留学生人数").grid(row=0, column=4, sticky="w")
        ttk.Entry(frame, textvariable=self.max_students_var).grid(row=1, column=4, sticky="ew")

        return frame

    def _build_question_frame(self, parent: ttk.Frame) -> ttk.LabelFrame:
        frame = ttk.LabelFrame(parent, text="二、题型数量与每题满分", padding=12)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)

        hint = "每行格式：题型: 题目数量: 每题满分设置。例如 选择题: 10: 2，也可写 计算题: 4: 8,10,12,10。"
        ttk.Label(frame, text=hint).grid(row=0, column=0, sticky="w", pady=(0, 6))

        self.question_type_text = tk.Text(frame, height=8, wrap="word", font=("Microsoft YaHei", 11))
        self.question_type_text.grid(row=1, column=0, sticky="nsew")
        self.question_type_text.insert(
            "1.0",
            "选择题: 10: 2\n"
            "填空题: 5: 4\n"
            "计算题: 4: 10\n"
            "证明题: 2: 10",
        )

        return frame

    def _build_knowledge_frame(self, parent: ttk.Frame) -> ttk.LabelFrame:
        frame = ttk.LabelFrame(parent, text="三、知识点与课程培养目标题组设置", padding=12)
        frame.columnconfigure(0, weight=1)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(1, weight=1)

        kp_hint = (
            "每行格式：知识点名称: Q1,Q2,Q5。题号按全卷顺序通排，"
            "例如默认配置下 Q1-Q10 为选择题，Q11-Q15 为填空题。"
        )
        ttk.Label(frame, text=kp_hint).grid(row=0, column=0, sticky="w", pady=(0, 6))

        self.knowledge_text = tk.Text(frame, height=9, wrap="word", font=("Microsoft YaHei", 11))
        self.knowledge_text.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        self.knowledge_text.insert(
            "1.0",
            "金融数学基础概念: Q1,Q2,Q3,Q11\n"
            "收益率与风险度量: Q4,Q5,Q12,Q16\n"
            "定价与计算能力: Q6,Q7,Q8,Q17,Q18\n"
            "证明与推导能力: Q19,Q20,Q21",
        )

        target_hint = "每行格式：培养目标名称: Q1,Q2,Q5。报告会优先按这里设置的培养目标计算课程目标达成度。"
        ttk.Label(frame, text=target_hint).grid(row=0, column=1, sticky="w", pady=(0, 6))

        self.target_text = tk.Text(frame, height=9, wrap="word", font=("Microsoft YaHei", 11))
        self.target_text.grid(row=1, column=1, sticky="nsew")
        self.target_text.insert(
            "1.0",
            "课程目标1-理解基本概念: Q1,Q2,Q3,Q11,Q12\n"
            "课程目标2-掌握计算方法: Q4,Q5,Q6,Q7,Q16,Q17,Q18\n"
            "课程目标3-具备推理论证能力: Q8,Q9,Q10,Q19,Q20,Q21",
        )

        return frame

    def _build_student_frame(self, parent: ttk.Frame) -> ttk.LabelFrame:
        frame = ttk.LabelFrame(parent, text="四、学生信息与成绩录入", padding=12)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(2, weight=1)

        hint = (
            "可直接粘贴 Excel 表格。推荐列：学号、姓名、性别、平时分、Q1、Q2、...；"
            "如果没有表头，则默认前 4 列为学号/姓名/性别/平时分，后面依次为 Q1 起的题目得分。"
        )
        ttk.Label(frame, text=hint).grid(row=0, column=0, sticky="w", pady=(0, 6))

        button_frame = ttk.Frame(frame)
        button_frame.grid(row=1, column=0, sticky="e", pady=(0, 6))
        ttk.Button(button_frame, text="生成成绩录入表头", command=self._insert_score_header).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(button_frame, text="校验成绩数据", command=self._validate_score_text).grid(row=0, column=1)

        self.score_text = tk.Text(frame, height=8, wrap="none", font=("Menlo", 11))
        self.score_text.grid(row=2, column=0, sticky="nsew")
        self._insert_score_header(clear=True)

        return frame

    def _build_actions(self, parent: ttk.Frame) -> ttk.Frame:
        frame = ttk.Frame(parent)
        frame.columnconfigure(0, weight=1)

        path_frame = ttk.Frame(frame)
        path_frame.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        path_frame.columnconfigure(1, weight=1)
        ttk.Label(path_frame, text="输出文件").grid(row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(path_frame, textvariable=self.output_var).grid(row=0, column=1, sticky="ew", padx=(0, 8))
        ttk.Button(path_frame, text="选择位置", command=self._choose_output).grid(row=0, column=2)

        button_frame = ttk.Frame(frame)
        button_frame.grid(row=1, column=0, sticky="e")
        ttk.Button(button_frame, text="预览题号", command=self._preview_questions).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(button_frame, text="生成 Excel 模板", command=self._generate).grid(row=0, column=1, padx=(0, 8))
        ttk.Button(button_frame, text="生成 Excel 统计与 Word 报告", command=self._generate_all).grid(row=0, column=2)

        return frame

    def _build_report_frame(self, parent: ttk.Frame) -> ttk.LabelFrame:
        frame = ttk.LabelFrame(parent, text="五、课程目标达成度报告", padding=12)
        frame.columnconfigure(1, weight=1)

        ttk.Label(frame, text="已填写成绩的 Excel").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=(0, 8))
        ttk.Entry(frame, textvariable=self.report_xlsx_var).grid(row=0, column=1, sticky="ew", padx=(0, 8), pady=(0, 8))
        ttk.Button(frame, text="选择 Excel", command=self._choose_report_xlsx).grid(row=0, column=2, pady=(0, 8))

        ttk.Label(frame, text="Word 报告输出").grid(row=1, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(frame, textvariable=self.report_output_var).grid(row=1, column=1, sticky="ew", padx=(0, 8))
        ttk.Button(frame, text="选择位置", command=self._choose_report_output).grid(row=1, column=2)

        button_frame = ttk.Frame(frame)
        button_frame.grid(row=2, column=0, columnspan=3, sticky="e", pady=(10, 0))
        ttk.Button(button_frame, text="生成 Word 达成度报告", command=self._generate_report).grid(row=0, column=0)

        return frame

    def _choose_output(self) -> None:
        selected = filedialog.asksaveasfilename(
            title="保存 Excel 模板",
            defaultextension=".xlsx",
            initialfile=DEFAULT_OUTPUT_NAME,
            filetypes=[("Excel 工作簿", "*.xlsx")],
        )
        if selected:
            self.output_var.set(selected)
            self.report_xlsx_var.set(selected)
            self.report_output_var.set(str(self._default_report_path(Path(selected))))

    def _choose_report_xlsx(self) -> None:
        selected = filedialog.askopenfilename(
            title="选择已填写成绩的 Excel 工作簿",
            filetypes=[("Excel 工作簿", "*.xlsx *.xlsm"), ("所有文件", "*.*")],
        )
        if selected:
            self.report_xlsx_var.set(selected)
            self.report_output_var.set(str(self._default_report_path(Path(selected))))

    def _choose_report_output(self) -> None:
        selected = filedialog.asksaveasfilename(
            title="保存课程目标达成度分析报告",
            defaultextension=".docx",
            initialfile=DEFAULT_REPORT_NAME,
            filetypes=[("Word 文档", "*.docx")],
        )
        if selected:
            self.report_output_var.set(selected)

    def _preview_questions(self) -> None:
        try:
            questions = self._collect_questions()
        except Exception as exc:
            messagebox.showerror("参数错误", str(exc))
            return

        lines = []
        for question_type in self._collect_question_type_names():
            qids = [q.qid for q in questions if q.question_type == question_type]
            if qids:
                lines.append(f"{question_type}: {qids[0]} - {qids[-1]}，共 {len(qids)} 题")
            else:
                lines.append(f"{question_type}: 0 题")
        total_score = sum(q.max_score for q in questions)
        messagebox.showinfo("题号预览", "\n".join(lines) + f"\n\n期末试卷满分：{total_score:g}")

    def _generate(self) -> None:
        try:
            questions = self._collect_questions()
            valid_qids = {q.qid for q in questions}
            knowledge_points = parse_knowledge_points(self.knowledge_text.get("1.0", "end"), valid_qids)
            target_points = self._parse_target_points(valid_qids)
            usual_weight = float(self.usual_weight_var.get().strip())
            final_weight = float(self.final_weight_var.get().strip())
            max_students = int(self.max_students_var.get().strip())
            output_path = Path(self.output_var.get()).expanduser()

            created = create_grade_workbook(
                output_path,
                course_name=self.course_var.get().strip() or "未命名课程",
                class_name=self.class_var.get().strip() or "未命名教学班",
                usual_weight=usual_weight,
                final_weight=final_weight,
                max_students=max_students,
                questions=questions,
                knowledge_points=knowledge_points,
            )
            self._write_question_labels(created, knowledge_points, target_points)
        except Exception as exc:
            messagebox.showerror("生成失败", str(exc))
            return

        self.report_xlsx_var.set(str(created))
        self.report_output_var.set(str(self._default_report_path(created)))
        messagebox.showinfo("生成成功", f"Excel 模板已生成：\n{created}")

    def _generate_report(self) -> None:
        try:
            xlsx_path = Path(self.report_xlsx_var.get()).expanduser()
            if not xlsx_path.exists():
                raise ValueError("请先选择已经填写成绩的 Excel 工作簿")
            output_path = Path(self.report_output_var.get()).expanduser()
            if output_path.suffix.lower() != ".docx":
                output_path = output_path.with_suffix(".docx")

            data = read_workbook_data(xlsx_path)
            results, course_attainment = compute_goal_results(data)
            generated = build_report(data, results, course_attainment, output_path)
            valid_students = sum(1 for student in data["students"] if student["has_scores"])
        except Exception as exc:
            messagebox.showerror("报告生成失败", str(exc))
            return

        if valid_students == 0:
            messagebox.showwarning(
                "报告已生成",
                f"Word 报告已生成：\n{generated}\n\n但未检测到有效学生题目得分，报告中的达成度数值显示为“待计算”。",
            )
        else:
            messagebox.showinfo("报告生成成功", f"Word 达成度报告已生成：\n{generated}")

    def _generate_all(self) -> None:
        try:
            questions = self._collect_questions()
            valid_qids = {q.qid for q in questions}
            knowledge_points = parse_knowledge_points(self.knowledge_text.get("1.0", "end"), valid_qids)
            target_points = self._parse_target_points(valid_qids)
            student_rows = self._parse_score_rows(questions)
            usual_weight = float(self.usual_weight_var.get().strip())
            final_weight = float(self.final_weight_var.get().strip())
            max_students = max(int(self.max_students_var.get().strip()), len(student_rows), 1)
            output_path = Path(self.output_var.get()).expanduser()
            if output_path.suffix.lower() != ".xlsx":
                output_path = output_path.with_suffix(".xlsx")

            created = create_grade_workbook(
                output_path,
                course_name=self.course_var.get().strip() or "未命名课程",
                class_name=self.class_var.get().strip() or "未命名教学班",
                usual_weight=usual_weight,
                final_weight=final_weight,
                max_students=max_students,
                questions=questions,
                knowledge_points=knowledge_points,
            )
            self._write_question_labels(created, knowledge_points, target_points)
            self._write_student_scores(created, student_rows, len(questions))

            report_path = Path(self.report_output_var.get()).expanduser()
            if not str(report_path).strip():
                report_path = self._default_report_path(created)
            if report_path.suffix.lower() != ".docx":
                report_path = report_path.with_suffix(".docx")
            data = read_workbook_data(created)
            results, course_attainment = compute_goal_results(data)
            generated_report = build_report(data, results, course_attainment, report_path)
            valid_students = sum(1 for student in data["students"] if student["has_scores"])
        except Exception as exc:
            messagebox.showerror("生成失败", str(exc))
            return

        self.output_var.set(str(created))
        self.report_xlsx_var.set(str(created))
        self.report_output_var.set(str(generated_report))
        if valid_students == 0:
            messagebox.showwarning(
                "已生成",
                f"Excel 统计工作簿已生成：\n{created}\n\nWord 报告已生成：\n{generated_report}\n\n但未检测到有效学生题目得分，报告达成度显示为“待计算”。",
            )
        else:
            messagebox.showinfo(
                "生成成功",
                f"Excel 统计工作簿已生成：\n{created}\n\nWord 达成度报告已生成：\n{generated_report}\n\n有效学生人数：{valid_students}",
            )

    def _collect_questions(self):
        type_counts: dict[str, int] = {}
        type_points: dict[str, list[float]] = {}
        for question_type, count_text, points_text in self._parse_question_type_lines():
            count = int(count_text)
            if count < 0:
                raise ValueError(f"{question_type} 的题目数量不能为负数")
            points = parse_points_text(points_text, count)
            type_counts[question_type] = count
            type_points[question_type] = points

        questions = build_questions(type_counts, type_points)
        if not questions:
            raise ValueError("至少需要配置 1 道期末考试题目")
        if sum(q.max_score for q in questions) <= 0:
            raise ValueError("试卷满分必须大于 0")
        return questions

    def _parse_question_type_lines(self) -> list[tuple[str, str, str]]:
        rows: list[tuple[str, str, str]] = []
        for line_no, raw_line in enumerate(self.question_type_text.get("1.0", "end").splitlines(), start=1):
            line = raw_line.strip().replace("：", ":")
            if not line:
                continue
            parts = [part.strip() for part in line.split(":", 2)]
            if len(parts) != 3:
                raise ValueError(f"题型设置第 {line_no} 行格式错误，应为 题型: 数量: 分值")
            question_type, count_text, points_text = parts
            if not question_type:
                raise ValueError(f"题型设置第 {line_no} 行题型名称为空")
            rows.append((question_type, count_text, points_text))
        if not rows:
            raise ValueError("至少需要配置 1 类题型")
        if len(rows) > 10:
            raise ValueError("当前模板最多支持 10 类题型")
        return rows

    def _collect_question_type_names(self) -> list[str]:
        try:
            return [row[0] for row in self._parse_question_type_lines()]
        except Exception:
            return list(DEFAULT_QUESTION_TYPES)

    def _parse_target_points(self, valid_qids: set[str]) -> list[KnowledgePointConfig]:
        return parse_knowledge_points(self.target_text.get("1.0", "end"), valid_qids)

    def _insert_score_header(self, clear: bool = False) -> None:
        try:
            questions = self._collect_questions()
            qids = [question.qid for question in questions]
        except Exception:
            qids = [f"Q{i}" for i in range(1, 22)]
        header = "\t".join(["学号", "姓名", "性别", "平时分"] + qids)
        if clear:
            self.score_text.delete("1.0", "end")
            self.score_text.insert("1.0", header + "\n")
            return
        current = self.score_text.get("1.0", "end").strip()
        if current and not messagebox.askyesno("替换表头", "是否清空当前成绩录入区并重新生成表头？"):
            return
        self.score_text.delete("1.0", "end")
        self.score_text.insert("1.0", header + "\n")

    def _validate_score_text(self) -> None:
        try:
            questions = self._collect_questions()
            rows = self._parse_score_rows(questions)
        except Exception as exc:
            messagebox.showerror("成绩数据错误", str(exc))
            return
        if not rows:
            messagebox.showwarning("成绩数据校验", "当前没有检测到学生成绩数据。")
            return
        messagebox.showinfo("成绩数据校验", f"检测到 {len(rows)} 名学生，{len(questions)} 道题。成绩格式可写入 Excel。")

    def _parse_score_rows(self, questions) -> list[dict]:
        raw_text = self.score_text.get("1.0", "end").strip()
        if not raw_text:
            return []

        table_rows = self._split_table_text(raw_text)
        table_rows = [[cell.strip() for cell in row] for row in table_rows if any(cell.strip() for cell in row)]
        if not table_rows:
            return []

        qids = [question.qid.upper() for question in questions]
        header = [cell.strip().upper() for cell in table_rows[0]]
        has_header = self._looks_like_score_header(header, qids)
        data_rows = table_rows[1:] if has_header else table_rows
        header_map = {name: idx for idx, name in enumerate(header)} if has_header else {}

        students = []
        for row_no, row in enumerate(data_rows, start=2 if has_header else 1):
            if not any(cell.strip() for cell in row):
                continue
            if has_header:
                student_id = self._cell_by_names(row, header_map, ["学号", "学生学号", "ID", "STUDENTID"])
                name = self._cell_by_names(row, header_map, ["姓名", "学生姓名", "NAME"])
                gender = self._cell_by_names(row, header_map, ["性别", "GENDER"])
                usual_raw = self._cell_by_names(row, header_map, ["平时分", "平时成绩", "平时", "USUAL"])
                score_values = []
                for qid in qids:
                    idx = header_map.get(qid)
                    score_values.append(row[idx].strip() if idx is not None and idx < len(row) else "")
            else:
                if len(row) < 4:
                    raise ValueError(f"成绩录入第 {row_no} 行至少需要 4 列：学号、姓名、性别、平时分")
                student_id, name, gender, usual_raw = [row[idx].strip() for idx in range(4)]
                score_values = [row[idx].strip() for idx in range(4, min(len(row), 4 + len(qids)))]
                score_values.extend([""] * (len(qids) - len(score_values)))

            if not student_id and not name:
                continue
            usual = self._parse_optional_float(usual_raw, f"第 {row_no} 行平时分")
            scores = [self._parse_optional_float(value, f"第 {row_no} 行 {qid}") for qid, value in zip(qids, score_values)]
            students.append(
                {
                    "student_id": student_id,
                    "name": name,
                    "gender": gender,
                    "usual": usual,
                    "scores": scores,
                }
            )
        return students

    def _split_table_text(self, text: str) -> list[list[str]]:
        sample = text.splitlines()[0] if text.splitlines() else ""
        if "\t" in sample:
            return list(csv.reader(io.StringIO(text), delimiter="\t"))
        try:
            dialect = csv.Sniffer().sniff(text[:2048], delimiters=",，;；")
            return list(csv.reader(io.StringIO(text), dialect))
        except csv.Error:
            normalized = text.replace("，", ",").replace("；", ";")
            delimiter = ";" if ";" in sample else ","
            return list(csv.reader(io.StringIO(normalized), delimiter=delimiter))

    def _looks_like_score_header(self, header: list[str], qids: list[str]) -> bool:
        header_set = set(header)
        fixed_matches = header_set & {"学号", "学生学号", "姓名", "学生姓名", "性别", "平时分", "平时成绩"}
        q_matches = header_set & set(qids)
        return bool(fixed_matches) or bool(q_matches)

    def _cell_by_names(self, row: list[str], header_map: dict[str, int], names: list[str]) -> str:
        for name in names:
            idx = header_map.get(name.upper())
            if idx is not None and idx < len(row):
                return row[idx].strip()
        return ""

    def _parse_optional_float(self, value: str, label: str) -> float | None:
        text = str(value).strip()
        if text == "":
            return None
        try:
            return float(text)
        except ValueError as exc:
            raise ValueError(f"{label} 不是有效数字：{value}") from exc

    def _write_question_labels(
        self,
        workbook_path: Path,
        knowledge_points: list[KnowledgePointConfig],
        target_points: list[KnowledgePointConfig],
    ) -> None:
        wb = load_workbook(workbook_path)
        ws = wb["题目设置"]
        qid_to_knowledge = self._invert_label_groups(knowledge_points)
        qid_to_targets = self._invert_label_groups(target_points)
        max_row = ws.max_row
        for row in range(4, max_row + 1):
            qid_formula_or_value = ws.cell(row, 1).value
            if isinstance(qid_formula_or_value, str) and qid_formula_or_value.startswith("="):
                qid = f"Q{row - 3}"
            else:
                qid = str(qid_formula_or_value or "").strip().upper()
            if not qid:
                continue
            if qid in qid_to_knowledge:
                ws.cell(row, 4, "、".join(qid_to_knowledge[qid]))
            if qid in qid_to_targets:
                ws.cell(row, 5, "、".join(qid_to_targets[qid]))
        wb.save(workbook_path)

    def _write_student_scores(self, workbook_path: Path, student_rows: list[dict], question_count: int) -> None:
        if not student_rows:
            return
        wb = load_workbook(workbook_path)
        ws = wb["成绩录入"]
        for offset, student in enumerate(student_rows):
            row = SCORE_FIRST_DATA_ROW + offset
            ws.cell(row, 1, student["student_id"])
            ws.cell(row, 2, student["name"])
            ws.cell(row, 3, student["gender"])
            if student["usual"] is not None:
                ws.cell(row, 4, student["usual"])
            for q_offset in range(question_count):
                value = student["scores"][q_offset] if q_offset < len(student["scores"]) else None
                if value is not None:
                    ws.cell(row, SCORE_QUESTION_START_COL + q_offset, value)
        wb.save(workbook_path)

    def _invert_label_groups(self, groups: list[KnowledgePointConfig]) -> dict[str, list[str]]:
        mapping: dict[str, list[str]] = {}
        for group in groups:
            for qid in group.question_ids:
                mapping.setdefault(qid, []).append(group.name)
        return mapping

    def _default_report_path(self, xlsx_path: Path) -> Path:
        stem = xlsx_path.stem.replace("学生课业成绩分析模板", "课程目标达成度分析报告")
        if stem == xlsx_path.stem:
            stem = f"{xlsx_path.stem}_课程目标达成度分析报告"
        return xlsx_path.with_name(f"{stem}.docx")


def main() -> int:
    app = GradeApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
