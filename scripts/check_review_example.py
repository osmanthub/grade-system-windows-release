"""Check the public fictional example with production import and export functions.

Run from the project root with a Python environment containing requirements-review.
Only the example text is read. Products are written to a fresh temporary directory.
"""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal as D
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend_generate import make_groups, make_questions, run
from course_report import analyze
from docx import Document
from openpyxl import load_workbook
from statistics_pdf import preview_statistics
from student_import_plan import run_payload


def example_config(directory: Path) -> dict:
    """Exercise the same combined-import dispatch used by both desktop clients."""
    source = ROOT / 'docs/审核示例_v2.3.4/模拟成绩_三班.txt'
    assert source.read_bytes().startswith(b'\xef\xbb\xbf')
    names = ['示例一班', '示例二班', '示例三班']
    empty = [dict(id=f'example-{i}', class_name=name, students=[], report_notes={})
             for i, name in enumerate(names, 1)]
    snapshot = deepcopy(empty)
    plan = run_payload(dict(text=source.read_text(encoding='utf-8-sig'),
                            class_rosters=empty, question_ids=['Q1', 'Q2', 'Q3']))
    assert empty == snapshot, 'Planning must not modify the source rosters'
    assert plan['ok'] and plan['summary'] == dict(matched=0, new=6, skipped=0)
    assert [len(group['students']) for group in plan['rosters']] == [2, 2, 2]
    students = [dict(row, class_name=group['class_name'])
                for group in plan['rosters'] for row in group['students']]
    assert [row['student_id'] for row in students] == [f'T{i:03}' for i in range(1, 7)]
    assert students[3]['scores'][0] == '0'
    assert [row['enrollment'] for row in students] == ['正常'] * 5 + ['重修']
    return dict(course_name='数学试讲', class_name='合并（示例一班、示例二班、示例三班）',
                class_scope='all', class_names=names, term='模拟学期', student_count=6,
                output_dir=str(directory), skip_word_report=True,
                usual_weight=.3, final_weight=.7, enrollment_scope='regular',
                generated_at='2026-12-13 18:00',
                report_info=dict(threshold='0.650', teacher='示例教师',
                                 assessment_date='2026-12-13'),
                question_types=[dict(name='计算题', count=3, points='20、30、50')],
                knowledge_points=[],
                target_points=[dict(name='课程目标一', question_ids='Q1-Q2'),
                               dict(name='课程目标二', question_ids='Q3')],
                students=students)


def validate(directory: Path) -> dict:
    config = example_config(directory)
    original = deepcopy(config)
    questions = make_questions(config['question_types'])
    targets = make_groups(config['target_points'], {'Q1', 'Q2', 'Q3'}, '课程目标')
    report = analyze(config, questions, {}, targets)
    assert len(report.students) == 5 and report.usual_sum == D('400')
    assert [g[3] for g in report.groups] == [D('38'), D('40')]
    assert [g[4] for g in report.groups] == [D('.760'), D('.800')]
    assert [g[6] for g in report.groups] == [D('.772'), D('.800')]
    assert report.attainment == D('.786') and report.threshold == D('.650')
    assert all(g[6] >= report.threshold for g in report.groups)

    stats = preview_statistics(config)
    assert stats['exportable'] and stats['roster'] == stats['complete'] == 5
    assert [stats[k] for k in ('usual', 'exam', 'total')] == ['80.00 分', '78.00 分', '78.60 分']
    assert [row['roster'] for row in stats['class_counts']] == [2, 2, 1]
    assert stats['enrollment_counts']['retake'] == 1
    assert stats['pdf'].startswith(b'%PDF-')
    (directory / '统计报告.pdf').write_bytes(stats['pdf'])

    def generate(**overrides):
        request = directory / 'request.json'
        request.write_text(json.dumps(dict(config, **overrides), ensure_ascii=False), encoding='utf-8')
        result = run(request)
        assert result['ok']
        return result

    scores = generate(score_output_path=str(directory / '学生成绩单.xlsx'))
    assert scores['student_count'] == 6
    wb = load_workbook(scores['xlsx_path'], data_only=True)
    try:
        ws = wb['学生成绩单']
        assert ws.max_row == 12
        assert [ws.cell(i, 2).value for i in range(7, 13)] == [f'T{i:03}' for i in range(1, 7)]
        assert [ws.cell(i, 6).value for i in range(7, 13)] == [100, 80, 60, 80, 70, 90]
        totals = [ws.cell(i, 7).value for i in range(7, 13)]
        assert totals == [100, 80, 60, 80, 73, 90]
        assert ws.cell(10, 8).value == 0
        assert ws.cell(12, 12).value == '重修'
    finally:
        wb.close()

    word = generate(report_output_path=str(directory / '课程目标达成度报告.docx'))
    assert word['valid_students'] == 5 and word['course_attainment'] == .786
    doc = Document(word['docx_path'])
    text = '\n'.join(p.text for p in doc.paragraphs)
    text += '\n' + '\n'.join(cell.text for table in doc.tables for row in table.rows for cell in row.cells)
    assert all(f'T{i:03}' in text for i in range(1, 6))
    assert 'T006' not in text and '示例己' not in text
    assert '0.772' in text and '0.800' in text and '0.786' in text

    full = generate()
    assert full['valid_students'] == 5
    wb = load_workbook(full['xlsx_path'], data_only=False)
    try:
        ws = wb['成绩录入']
        assert [ws.cell(i, 2).value for i in range(5, 10)] == [f'T{i:03}' for i in range(1, 6)]
        assert not any(cell.value == 'T006' for row in ws for cell in row)
        retakes = wb['重修成绩（不计统计）']
        assert retakes['B3'].value == 'T006' and retakes['F3'].value == '重修'
        assert [retakes.cell(3, i).value for i in (5, 8, 9, 10)] == ['90', '18', '27', '45']
    finally:
        wb.close()

    # Adding a display scope must never re-include retakes in attainment.
    all_stats = preview_statistics(dict(config, enrollment_scope='all'))
    assert all_stats['roster'] == 6 and all_stats['total'] == '80.50 分'
    assert analyze(dict(config, enrollment_scope='all'), questions, {}, targets).attainment == D('.786')
    assert config == original
    summary = dict(version='2.3.5', fictional=True, classes=3, entered_students=6,
                   retake_students=1, counted_students=5,
                   final_scores_all=[100,80,60,80,70,90], total_scores_all=totals,
                   usual_mean=80, final_mean=78, total_mean=78.6,
                   goal_rates=[.76,.8], goal_attainment=[.772,.8], course_attainment=.786,
                   threshold=.650, statistics_pages=len(stats['titles']),
                   pdf=str(directory / '统计报告.pdf'), score_sheet=scores['xlsx_path'],
                   word_report=word['docx_path'], full_workbook=full['xlsx_path'])
    (directory / 'check-result.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    return summary


if __name__ == '__main__':
    folder = Path(tempfile.mkdtemp(prefix='grade-example-235-'))
    print(json.dumps(validate(folder), ensure_ascii=False, indent=2))
