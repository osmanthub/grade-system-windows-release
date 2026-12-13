from __future__ import annotations

import unittest

from student_import_plan import apply_student_import_plan, build_student_import_plan


class StudentImportPlanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.existing = [
            {
                "student_id": "2026001",
                "name": "旧姓名",
                "gender": "女",
                "usual": "90",
                "scores": ["4", "5", "6"],
            }
        ]
        self.questions = ["Q1", "Q2", "Q3"]

    def test_headered_three_columns_match_id_and_preserve_existing_scores(self) -> None:
        plan = build_student_import_plan(
            "学号\t姓名\t性别\n2026001\t张三\t男\n2026002\t李四\t女",
            self.existing,
            self.questions,
        )

        result = apply_student_import_plan(self.existing, plan, len(self.questions))

        self.assertEqual(plan["summary"], {"matched": 1, "new": 1, "skipped": 0})
        self.assertEqual(result[0]["name"], "张三")
        self.assertEqual(result[0]["gender"], "男")
        self.assertEqual(result[0]["usual"], "90")
        self.assertEqual(result[0]["scores"], ["4", "5", "6"])
        self.assertEqual(result[1]["student_id"], "2026002")

    def test_leading_index_column_is_not_treated_as_student_id(self) -> None:
        plan = build_student_import_plan("1\t2026001\t张三\t男", [], self.questions)

        self.assertEqual(plan["rows"][0]["student_id"], "2026001")
        self.assertEqual(plan["rows"][0]["name"], "张三")
        self.assertEqual(plan["rows"][0]["gender"], "男")

    def test_headered_complete_score_table_updates_only_listed_question_columns(self) -> None:
        plan = build_student_import_plan("学号\tQ2\n2026001\t9", self.existing, self.questions)

        result = apply_student_import_plan(self.existing, plan, len(self.questions))

        self.assertEqual(result[0]["scores"], ["4", "9", "6"])

    def test_ambiguous_headerless_input_requires_mapping(self) -> None:
        with self.assertRaisesRegex(ValueError, "列映射"):
            build_student_import_plan("张三\t男\t80", [], self.questions)

    def test_duplicate_student_ids_are_rejected_before_apply(self) -> None:
        with self.assertRaisesRegex(ValueError, "重复学号"):
            build_student_import_plan("学号\t姓名\nA01\t张三\nA01\t李四", [], self.questions)

    def test_rows_without_student_id_are_skipped_without_erasing_existing_data(self) -> None:
        plan = build_student_import_plan("学号\t姓名\n\t未知\n2026001\t张三", self.existing, self.questions)

        result = apply_student_import_plan(self.existing, plan, len(self.questions))

        self.assertEqual(plan["summary"], {"matched": 1, "new": 0, "skipped": 1})
        self.assertEqual(result, [{"student_id": "2026001", "name": "张三", "gender": "女", "usual": "90", "scores": ["4", "5", "6"], "enrollment": "正常"}])

    def test_new_students_fill_existing_blank_rows_before_appending(self) -> None:
        existing = self.existing + [
            {"student_id": "", "name": "", "gender": "", "usual": "", "scores": ["", "", ""]},
            {"student_id": "", "name": "", "gender": "", "usual": "", "scores": ["", "", ""]},
        ]
        plan = build_student_import_plan("学号\t姓名\t性别\n2026002\t李四\t女", existing, self.questions)

        result = apply_student_import_plan(existing, plan, len(self.questions))

        self.assertEqual(len(result), 3)
        self.assertEqual(result[1]["student_id"], "2026002")
        self.assertEqual(result[0]["scores"], ["4", "5", "6"])


    def test_retaking_label_survives_roster_only_paste(self):
        self.existing[0]['enrollment']='重修'
        self.existing[0]['memo']='保留学生备注'
        plan=build_student_import_plan('学号\t姓名\n2026001\t张三',self.existing,self.questions)
        result=apply_student_import_plan(self.existing,plan,len(self.questions))
        self.assertEqual(result[0]['enrollment'],'重修')
        self.assertEqual(result[0]['memo'],'保留学生备注')
        self.assertEqual(result[0]['scores'],['4','5','6'])

    def test_optional_enrollment_labels_and_default(self):
        for header in ['修读性质','修读类型','是否重修']:
            plan=build_student_import_plan(f'学号\t{header}\n2026001\t是\n2026002\t初修\n2026003\t',self.existing,self.questions)
            result=apply_student_import_plan(self.existing,plan,len(self.questions))
            self.assertEqual([s['enrollment'] for s in result],['重修','正常','正常'])
        with self.assertRaisesRegex(ValueError,'修读性质'):
            build_student_import_plan('学号\t修读性质\n2026001\t补考',self.existing,self.questions)

    def test_anonymous_score_row_is_preserved_when_adding(self):
        orphan=dict(student_id='',name='',gender='',usual='0',scores=['2','',''])
        existing=self.existing+[orphan]
        plan=build_student_import_plan('学号\t姓名\n2026002\t测试学生',existing,self.questions)
        result=apply_student_import_plan(existing,plan,len(self.questions))
        self.assertEqual(len(result),3)
        self.assertEqual(result[1]['scores'],['2','',''])
        self.assertEqual(result[1]['usual'],'0')
        self.assertEqual(result[1]['student_id'],'')
        self.assertEqual(result[2]['student_id'],'2026002')
        self.assertNotIn('enrollment',orphan)

    def test_class_rosters_payload_dispatch(self):
        from student_import_plan import run_payload
        rosters=[dict(id='one',class_name='测试班',report_notes={},students=self.existing)]
        result=run_payload(dict(class_rosters=rosters,text='学号\t修读性质\n2026001\t重修',question_ids=self.questions))
        self.assertTrue(result['ok'])
        self.assertEqual(result['rosters'][0]['students'][0]['enrollment'],'重修')
        self.assertEqual(result['summary'],dict(matched=1,new=0,skipped=0))
        self.assertNotIn('enrollment',self.existing[0])


if __name__ == "__main__":
    unittest.main()
