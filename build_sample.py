from pathlib import Path

from grade_workbook import (
    build_questions,
    create_grade_workbook,
    parse_knowledge_points,
    parse_points_text,
)


def main() -> None:
    type_counts = {
        "选择题": 10,
        "填空题": 5,
        "计算题": 4,
        "证明题": 2,
    }
    type_points = {
        key: parse_points_text(value, type_counts[key])
        for key, value in {
            "选择题": "2",
            "填空题": "4",
            "计算题": "10",
            "证明题": "10",
        }.items()
    }
    questions = build_questions(type_counts, type_points)
    knowledge_points = parse_knowledge_points(
        """
金融数学基础概念: Q1,Q2,Q3,Q11
收益率与风险度量: Q4,Q5,Q12,Q16
定价与计算能力: Q6,Q7,Q8,Q17,Q18
证明与推导能力: Q19,Q20,Q21
""",
        {q.qid for q in questions},
    )
    create_grade_workbook(
        Path("examples") / "学生课业成绩分析模板_示例.xlsx",
        course_name="金融数学",
        class_name="2026春季教学班",
        usual_weight=0.30,
        final_weight=0.70,
        max_students=120,
        questions=questions,
        knowledge_points=knowledge_points,
    )


if __name__ == "__main__":
    main()
