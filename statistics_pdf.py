"""Shared, offline statistics PDF used by macOS and Windows review releases.

All figures are built from fully entered exam rows. Empty fields remain missing.
The returned PDF is the exact document that the UI previews and subsequently saves.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
import math
from pathlib import Path
import re
import statistics
import sys

from grade_workbook import parse_points_text
from enrollment_scope import select_students
from class_scope import prepare_config, is_merged, class_counts

SECTIONS = {
    "overview": "总体成绩统计",
    "distribution": "成绩分布与正态曲线",
    "gender": "男女生成绩统计",
    "questionType": "题型成绩统计",
    "question": "每道题得分率统计",
    "knowledge": "知识点期末得分率",
    "target": "课程目标题组期末得分率",
}
WIDTH, HEIGHT = 595, 842


@dataclass
class Page:
    key: str
    title: str
    rows: list
    chart_title: str = ""
    bars: list | None = None
    maximum: float = 100.0
    unit: str = "%"
    scores: list | None = None


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(str(value).strip())
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _clean(value):
    return str(int(round(value))) if abs(value-round(value)) < 0.000001 else f"{value:.2f}"


def _mean(values):
    return sum(values) / len(values) if values else 0.0


def _ids(text, strict=False):
    tokens = re.split(r"[、,，;；\s]+", str(text).upper().strip()) if isinstance(text, str) else text or []
    result = set()
    for raw in tokens:
        token = str(raw).strip().upper().replace("－", "-").replace("—", "-").replace("~", "-")
        match = re.fullmatch(r"Q?(\d+)(?:-Q?(\d+))?", token)
        if match:
            a, b = int(match[1]), int(match[2] or match[1])
            if 0 < a <= b <= 16384:
                result.update(f"Q{n}" for n in range(a, b+1))
                continue
        if token and strict:
            raise ValueError(f"题号“{token}”无法识别，请使用 Q1、Q2 或 Q1-Q5。")
    return result


def _questions(config):
    result, seen = [], set()
    for index, item in enumerate(config.get("question_types") or [], 1):
        name = str(item.get("name", "")).strip()
        raw = str(item.get("count", "")).strip()
        if not name or name in seen:
            raise ValueError(f"第 {index} 行题型名称为空或重复，请核对。")
        if not raw.isdigit() or not 0 < int(raw) <= 16384:
            raise ValueError(f"第 {index} 行题数应为正整数。")
        seen.add(name)
        points = parse_points_text(str(item.get("points", "")), int(raw))
        for value in points:
            result.append((f"Q{len(result)+1}", name, value))
    if len(result) > 16384:
        raise ValueError("题目数量过多，请核对试卷设置。")
    return result


def _font():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    font = root / "assets" / "ReviewSans.ttf"
    if getattr(sys, "frozen", False) and not font.is_file():
        raise ValueError("内置报告字体缺失，请重新安装完整审核包。")
    name = "ReviewSans" if font.is_file() else "STSong-Light"
    if name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(name, str(font)) if font.is_file() else UnicodeCIDFont(name))
    return name


def _layout_text(text, width, size, minimum):
    from reportlab.pdfbase import pdfmetrics
    text=str(text).replace("\n", " ").replace("\r", " ")
    font=_font()
    while pdfmetrics.stringWidth(text,font,size)>width and size>minimum:
        size=max(minimum,size-.25)
    parts,current=[],""
    for ch in text:
        if current and pdfmetrics.stringWidth(current+ch,font,size)>width:
            parts.append(current)
            current=ch
        else:
            current+=ch
    return size,parts+[current]


def _text_height(text,width,size,minimum):
    size,parts=_layout_text(text,width,size,minimum)
    return len(parts)*(size+1)


def _row_height(row):
    return max(23,max(_text_height(row[0],168,10,7),_text_height(row[1],307,10,7))+8)


def _render(pages, config, missing):
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    output = BytesIO()
    pdf = canvas.Canvas(output, pagesize=(WIDTH, HEIGHT), pageCompression=1, invariant=1)
    pdf.setTitle("学生成绩统计报告")
    pdf.setAuthor("")
    pdf.setCreator("学生一体化成绩系统 2.3.3")
    font = _font()
    generated = str(config.get("generated_at") or datetime.now().strftime("%Y-%m-%d %H:%M"))

    def line(text, x, top, width, size=10.5, minimum=8, gray=0):
        size, parts = _layout_text(str(text), width, size, minimum)
        pdf.setFillGray(gray)
        pdf.setFont(font, size)
        for offset, part in enumerate(parts):
            pdf.drawString(x, HEIGHT-top-size-offset*(size+1), part)
        return len(parts)*(size+1)

    def bars(page, top):
        values = page.bars or []
        if not values:
            return
        line(page.chart_title, 70, top+16, 455, 13, 10)
        label_width = min(201, max(76, max(len(str(label)) for label, _ in values)*12+12))
        bar_x, track_width = 70+label_width, max(20, 455-label_width-96)
        maximum = max(page.maximum, max(value for _, value in values), 1)
        y = top+42
        for label, value in values:
            label_height = line(label, 70, y-2, label_width-10, 11, 7.5, gray=0.38)
            pdf.setFillGray(0.80)
            pdf.roundRect(bar_x, HEIGHT-y-15, track_width, 8, 4, fill=1, stroke=0)
            extent = track_width*max(0, min(value/maximum, 1))
            if extent > 0:
                pdf.setFillGray(0)
                pdf.roundRect(bar_x, HEIGHT-y-15, max(3, extent), 8, 4, fill=1, stroke=0)
            line(f"{_clean(value)}{page.unit}", bar_x+track_width+10, y-2, 86, 11)
            y += max(22, label_height+4)

    def distribution(page, top):
        scores = page.scores
        mean = _mean(scores)
        sd = statistics.stdev(scores) if len(scores)>1 else 0
        full = page.maximum
        line("期末分数分布（等宽分组）与正态参考曲线", 78, top+22, 439, 12, 10)
        line(f"均值 {_clean(mean)}，标准差 {_clean(sd)}，样本 {len(scores)} 人", 78, top+44, 439, 10, gray=.35)
        x, y, width, height = 94, HEIGHT-(top+74)-(765-top-126), 411, 765-top-126
        bands = [sum(full*i/5 <= score and (score <= full*(i+1)/5 if i==4 else score < full*(i+1)/5) for score in scores) for i in range(5)]
        density_scale = len(scores)*full/5
        peak = density_scale/(sd*math.sqrt(2*math.pi)) if sd else 0
        ymax = max(*bands, peak, 1)
        pdf.setStrokeGray(.35)
        pdf.setLineWidth(.7)
        pdf.line(x, y, x+width, y)
        pdf.line(x, y, x, y+height)
        for i, count in enumerate(bands):
            column = width/5
            bar_height = height*count/ymax*.78
            pdf.setFillGray(.77)
            pdf.rect(x+i*column+1, y, column-2, bar_height, fill=1, stroke=0)
            label = f"[{_clean(full*i/5)}, {_clean(full*(i+1)/5)}" + ("]" if i==4 else ")")
            line(label, x+i*column+4, HEIGHT-y+6, column-6, 9)
            line(f"{count} 人", x+i*column+column/2-11, HEIGHT-y-bar_height-16, column-6, 9, gray=.35)
        if len(scores)>1 and sd>0:
            curve = pdf.beginPath()
            start, end = max(0, mean-3*sd), min(full, mean+3*sd)
            for i in range(97):
                score = start+(end-start)*i/96
                density = math.exp(-.5*((score-mean)/sd)**2)/(sd*math.sqrt(2*math.pi))
                point = (x+score/full*width, y+density*density_scale/ymax*height*.78)
                curve.moveTo(*point) if i==0 else curve.lineTo(*point)
            pdf.setStrokeGray(0)
            pdf.setLineWidth(1.5)
            pdf.drawPath(curve)
        else:
            line("样本不足或分数相同，未绘制正态参考曲线。", 78, 754, 439, 9, gray=.35)

    for number, page in enumerate(pages, 1):
        line("学生成绩统计报告", 52, 42, 491, 19, 19)
        course = "    ".join(f"{label}　{config.get(key) or '未填写'}" for label, key in [("课程", "course_name"), ("班级", "class_name"), ("学期", "term")])
        line(course, 52, 76, 491, 10, 8)
        line(page.title, 52, 116, 491, 15, 12)
        columns = 2 if page.key in {"overview", "distribution"} else 1
        count = math.ceil(len(page.rows)/columns)
        cell_width = 491/columns
        row_heights = [23]*count
        if columns == 1:
            row_heights = [_row_height(row) for row in page.rows]
        for index, (label, value) in enumerate(page.rows):
            col, row = divmod(index, count)
            height = row_heights[row]
            x, top = 52+col*cell_width, 150+sum(row_heights[:row])
            split = 120 if columns==2 else 178
            pdf.setStrokeGray(.88)
            pdf.setLineWidth(.5)
            pdf.rect(x, HEIGHT-top-height, cell_width, height, fill=0, stroke=1)
            line(label, x+6, top+4, split-10, 10, 7)
            line(value, x+split, top+4, cell_width-split-6, 10, 7)
        chart_top = max(278, 175+sum(row_heights))
        distribution(page, chart_top) if page.scores is not None else bars(page, chart_top)
        footer = f"生成时间　{generated}    第 {number} 页"
        if missing:
            footer += f"    预览另有 {missing} 人待核对"
        line(footer, 52, 800, 491, 9, 8, gray=.3)
        pdf.showPage()
    pdf.save()
    return output.getvalue()


def preview_statistics(config: dict) -> dict:
    """Build a preview and identify whether the whole roster is ready for export.

    ``generated_at`` is optional printable text. With the same text, settings,
    embedded font and ReportLab version the PDF is byte-for-byte reproducible.
    Empty selection and missing exams return a readable state, not a stale PDF.
    ``pages`` is extra plain metadata useful for numerical consistency checks.
    """
    config = select_students(prepare_config(config))
    roster = [s for s in config.get("students", []) if str(s.get("student_id", "")).strip() or str(s.get("name", "")).strip()]
    output = dict(pdf=b"", titles=[], roster=len(roster), complete=0, usual="待录全", exam="待录全", total="待录全", message="", exportable=False, pages=[])
    output["enrollment_counts"] = config["_enrollment_counts"]
    if not roster:
        output["message"] = config["_enrollment_notice"] + "当前范围没有学生，请调整修读范围。"
        return output
    if config.get("question_type_edits"):
        raise ValueError("请先在“题型与目标”中应用题型设置。")
    alpha, beta = _number(config.get("usual_weight", .3)), _number(config.get("final_weight", .7))
    if alpha is None or beta is None or alpha<0 or beta<0 or abs(alpha+beta-1)>1e-6:
        raise ValueError("请检查成绩权重，两项应为 0 至 1 之间的数且和为 1。")
    questions = _questions(config)
    if not questions:
        output["message"] = "请先设置期末试题，再录入各题得分。"
        return output
    full = sum(q[2] for q in questions)
    if not math.isfinite(full) or full <= 0:
        raise ValueError("试卷满分无效，请核对小题分值。")
    complete = []
    for student in roster:
        values = [_number(value) for value in student.get("scores", [])]
        if len(values)==len(questions) and all(value is not None and 0<=value<=q[2] for value, q in zip(values, questions)):
            complete.append((student, values))
    output["complete"] = len(complete)
    output["class_counts"] = class_counts(config,[q[2] for q in questions])
    missing = len(roster)-len(complete)
    if not complete:
        output["message"] = "尚无完整的期末成绩。请核对空白、非数字或超出满分的题目。"
        return output
    finals = [sum(values) for _, values in complete]
    usual = [_number(s.get("usual", "")) for s, _ in complete]
    usual_ready = all(v is not None and 0<=v<=100 for v in usual)
    output["usual"] = f"{_mean(usual):.2f} 分" if usual_ready else "待录全"
    output["exam"] = f"{_mean(finals):.2f} 分"
    output["total"] = f"{_mean([alpha*(u or 0)+beta*f for u,f in zip(usual,finals)]):.2f} 分" if usual_ready or alpha==0 else "待录全"
    if missing:
        output["message"] = f"仅预览已录全的学生。另有 {missing} 人缺分或分数无效，请核对后再导出。"
    chosen = set(config.get("statistics_sections", SECTIONS))
    if not chosen:
        output["message"] = "勾选统计项目后，即可查看相应表格和图表。"
        return output
    knowledge = [g for g in config.get("knowledge_points", []) if str(g.get("name", "")).strip() not in {"", "新知识点", "未设置", "待填写"}]
    targets = config.get("target_points") or []
    selected = [key for key in SECTIONS if key in chosen and (key!="knowledge" or knowledge) and (key!="target" or targets)]
    if not selected:
        output["message"] = "所选项目尚未设置对应题组，请补充题组。"
        return output
    pages = []
    qid_set = {q[0] for q in questions}
    covered = set().union(*[_ids(g.get("question_ids", "")) for g in knowledge]) & qid_set if knowledge else set()
    def add_chunks(key, title, rows, values, chart_title):
        chunks, start = [], 0
        while start < len(rows):
            end = start
            while end < min(start+12,len(rows)):
                proposed = rows[start:end+1]
                label_width = min(201, max(76, max(len(str(v[0])) for v in values[start:end+1])*12+12))
                label_heights = [max(22, _text_height(v[0],label_width-10,11,7.5)+4) for v in values[start:end+1]]
                end_y = max(278,175+sum(_row_height(row) for row in proposed))+42+sum(label_heights)
                if end>start and end_y>765:
                    break
                end+=1
            chunks.append((start,end))
            start=end
        for n,(start,end) in enumerate(chunks,1):
            suffix=f"（{n}）" if len(chunks)>1 else ""
            pages.append(Page(key,title+suffix,rows[start:end],chart_title,values[start:end]))
    for position, key in enumerate(selected):
        title = "一二三四五六七"[position]+"、"+SECTIONS[key]
        if key=="overview":
            mean, maximum, minimum = _mean(finals), max(finals), min(finals)
            median = statistics.median(finals)
            passed = sum(v>=full*.6 for v in finals)
            rows = [("有效学生人数", f"{len(complete)} 人"), ("试卷满分", f"{_clean(full)} 分"), ("平时平均分", output["usual"]), ("总评平均分", output["total"]), ("期末平均分", f"{_clean(mean)} 分"), ("最高分", f"{_clean(maximum)} 分"), ("最低分", f"{_clean(minimum)} 分"), ("中位数", f"{_clean(median)} 分"), ("样本方差", _clean(statistics.variance(finals)) if len(finals)>1 else "—"), ("样本标准差", _clean(statistics.stdev(finals)) if len(finals)>1 else "—"), ("期末达到满分 60%", f"{passed} 人"), ("期末达线比例", f"{100*passed/len(finals):.1f}%"), ("已标注知识点", f"{len(covered)} / {len(questions)} 题"), ("平时与期末权重", f"{_clean(alpha*100)}% 与 {_clean(beta*100)}%")]
            pages.append(Page(key, title, rows, "期末成绩关键指标", [("平均分", mean), ("最高分",maximum), ("最低分",minimum), ("中位数", median)], full, "分"))
        elif key=="distribution":
            rates = [v/full*100 for v in finals]
            bands = [("不足60%", 0, 60), ("60%至不足70%", 60, 70), ("70%至不足80%", 70, 80), ("80%至不足90%", 80, 90), ("90%及以上", 90, 101)]
            rows = []
            for label, lo, hi in bands:
                count = sum(lo<=v<hi for v in rates)
                rows.append((label, f"{count} 人（{count/len(rates)*100:.1f}%）"))
            pages.append(Page(key, title, rows, maximum=full, scores=finals))
        elif key=="gender":
            cohorts = [("总体", complete), ("男生", [(s,v) for s,v in complete if "男" in str(s.get("gender", ""))]), ("女生", [(s,v) for s,v in complete if "女" in str(s.get("gender", ""))]), ("未分类", [(s,v) for s,v in complete if not any(g in str(s.get("gender", "")) for g in ["男","女"])])]
            rows, values = [], []
            for name, members in cohorts:
                if members:
                    mean = _mean([sum(v) for _,v in members])
                    rows.append((name, f"{len(members)} 人，期末平均 {_clean(mean)} 分"))
                    values.append((name,mean))
            pages.append(Page(key, title, rows, "期末平均分对比", values, full, "分"))
        elif key in {"questionType", "question"}:
            groups = [(name,[i for i,q in enumerate(questions) if q[1]==name]) for name in dict.fromkeys(q[1] for q in questions)] if key=="questionType" else [(q[0],[i]) for i,q in enumerate(questions)]
            rows, values = [], []
            for name, indices in groups:
                possible = sum(questions[i][2] for i in indices)
                mean = _mean([sum(v[i] for i in indices) for _,v in complete])
                rate = mean/possible*100
                rows.append((name, f"满分 {_clean(possible)}，均分 {_clean(mean)}，得分率 {rate:.2f}%"))
                values.append((name, rate))
            add_chunks(key, title, rows, values, "题型平均得分率" if key=="questionType" else "单题平均得分率")
        else:
            rows, values = [], []
            for group in knowledge if key=="knowledge" else targets:
                ids = _ids(group.get("question_ids", ""), strict=True)
                indices = [i for i,q in enumerate(questions) if q[0] in ids]
                possible = sum(questions[i][2] for i in indices)
                mean = _mean([sum(v[i] for i in indices) for _,v in complete])
                name = str(group.get("name", ""))
                if not indices or not ids.issubset(qid_set):
                    raise ValueError(f"题组“{name}”含有缺失或无效题号，请到“题型与目标”核对。")
                rate = mean/possible*100
                raw_ids = group.get("question_ids", "")
                labels = raw_ids if isinstance(raw_ids,str) else ",".join(raw_ids)
                rows.append((name,f"{labels}　得分率 {rate:.2f}%"))
                values.append((name,rate))
            add_chunks(key,title,rows,values,"平均得分率")
    if config["_enrollment_notice"]:
        pages.insert(0,Page("enrollment","修读性质与统计范围",[("统计范围",config["_enrollment_notice"]),("完整成绩", "成绩单及完整工作簿保留全部学生。本报告按选定范围统计。")]))
    counts=class_counts(config,[q[2] for q in questions])
    if counts:
        totals=config.get("_enrollment_class_counts",{})
        scope_rows=[(c["class_name"],f"原名单 {totals.get(c['class_name'],c['roster'])} 人，本次统计范围 {c['roster']} 人，期末录全 {c['complete']} 人") for c in counts]
        scope_rows.append(("合并计算口径","按学生汇总，每人计一次。漏录不记为零分。期末统计预览只计算各题已录全的学生。"))
        for i in range(0,len(scope_rows),12):
            pages.insert(i//12,Page("class_scope","合并班级与统计范围"+(f"（{i//12+1}）" if len(scope_rows)>12 else ""),scope_rows[i:i+12]))
        if any(c['attainment_contributing']!=c['roster'] for c in counts):
            missing=max(missing,sum(c['roster']-c['attainment_contributing'] for c in counts))
            output['message']="合并范围中仍有期末或有权重的平时成绩未录全，请逐班核对后导出。"
    output['class_counts']=counts
    output.update(pdf=_render(pages,config,missing), titles=[p.title for p in pages], exportable=missing==0, pages=[dict(section=p.key, title=p.title, rows=p.rows, bars=p.bars or []) for p in pages])
    if not missing and len(chosen)>len(selected):
        output["message"] = "未设置的题组已略过。"
    return output
