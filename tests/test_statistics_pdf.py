from copy import deepcopy
import unittest

from statistics_pdf import preview_statistics, SECTIONS


def sample():
    return {
        "course_name": "模拟课程", "class_name": "审核测试班", "term": "测试学期",
        "usual_weight": .3, "final_weight": .7, "generated_at": "2026-12-13 09:00",
        "question_types": [{"name":"计算题", "count":3, "points":"5,7.5,12.5"}],
        "knowledge_points": [{"name":"基本概念", "question_ids":"Q1,Q2"}],
        "target_points": [{"name":"课程目标一", "question_ids":"Q1-Q3"}],
        "students": [
            {"student_id":"0001", "name":"测试甲", "gender":"男", "usual":"90", "scores":["5","7.5","12.5"]},
            {"student_id":"0002", "name":"测试乙", "gender":"女", "usual":"70", "scores":["0","2.5","7.5"]},
        ],
    }


class StatisticsPDFTests(unittest.TestCase):
    def test_complete_outputs_and_reproducible_pdf(self):
        value=preview_statistics(sample())
        self.assertEqual(value["roster"],2)
        self.assertEqual(value["complete"],2)
        self.assertEqual(value["usual"],"80.00 分")
        self.assertEqual(value["exam"],"17.50 分")
        self.assertEqual(value["total"],"36.25 分")
        self.assertTrue(value["exportable"])
        self.assertEqual(len(value["titles"]),7)
        self.assertTrue(value["pdf"].startswith(b"%PDF-"))
        self.assertEqual(value["pdf"],preview_statistics(sample())["pdf"])
        rows=dict(value["pages"][0]["rows"])
        self.assertEqual(rows["样本方差"],"112.50")
        self.assertEqual(rows["期末达线比例"],"50.0%")
        question=value["pages"][4]
        self.assertEqual(question["bars"][0],("Q1",50.0))
        self.assertAlmostEqual(question["bars"][1][1],200/3)
        self.assertEqual(question["bars"][2],("Q3",80.0))

    def test_missing_invalid_scores_are_not_zero(self):
        for missing in ["", "NaN", "Inf", "-1", "99", "不及格", None, True]:
            config=sample()
            config["students"][1]["scores"][0]=missing
            value=preview_statistics(config)
            self.assertEqual(value["complete"],1,missing)
            self.assertEqual(value["exam"],"25.00 分",missing)
            self.assertFalse(value["exportable"],missing)
            self.assertIn("另有 1 人",value["message"])
            self.assertTrue(value["pdf"])

    def test_partial_identity_rows_and_unentered_rows(self):
        config=sample()
        config["students"].append({"student_id":"", "name":"", "scores":["","",""]})
        value=preview_statistics(config)
        self.assertEqual(value["roster"],2)
        config["students"][-1]["name"]="测试丙"
        value=preview_statistics(config)
        self.assertEqual(value["roster"],3)
        self.assertEqual(value["complete"],2)
        self.assertFalse(value["exportable"])

    def test_missing_usual_does_not_show_total(self):
        config=sample()
        config["students"][1]["usual"]=""
        value=preview_statistics(config)
        self.assertEqual(value["usual"],"待录全")
        self.assertEqual(value["total"],"待录全")
        config.update(usual_weight=0,final_weight=1)
        value=preview_statistics(config)
        self.assertEqual(value["total"],"17.50 分")

    def test_selections_empty_and_absent(self):
        config=sample()
        config["statistics_sections"]=[]
        value=preview_statistics(config)
        self.assertEqual(value["titles"],[])
        self.assertEqual(value["pdf"],b"")
        self.assertFalse(value["exportable"])
        config["statistics_sections"]=["question"]
        value=preview_statistics(config)
        self.assertEqual(len(value["titles"]),1)
        self.assertEqual(value["pages"][0]["section"],"question")

    def test_21_question_pagination(self):
        config=sample()
        config["question_types"]=[{"name":"填空", "count":21, "points":"4"}]
        config["students"][0]["scores"]=["4"]*21
        config["students"][1]["scores"]=["2"]*21
        value=preview_statistics(config)
        self.assertEqual(len(value["pages"]),8)
        question=[p for p in value["pages"] if p["section"]=="question"]
        self.assertEqual([len(p["rows"]) for p in question],[12,9])
        self.assertEqual(question[1]["rows"][-1][0],"Q21")

    def test_invalid_settings(self):
        for updates in [dict(usual_weight=.3,final_weight=.8),dict(usual_weight="nan"),dict(question_type_edits={"0":{"points":"bad"}}),dict(target_points=[{"name":"目标", "question_ids":"Q9"}])]:
            config=sample()
            config.update(updates)
            with self.assertRaises(ValueError):
                preview_statistics(config)

    def test_invalid_group_token_is_not_silently_dropped(self):
        config=sample()
        config["target_points"]=[{"name":"课程目标", "question_ids":"Q1,错字"}]
        with self.assertRaises(ValueError):
            preview_statistics(config)

    def test_long_groups_preserve_text_and_paginate(self):
        config=sample()
        config["question_types"]=[{"name":"计算题", "count":60, "points":"2"}]
        config["students"][0]["scores"]=["2"]*60
        config["students"][1]["scores"]=["1"]*60
        label="空间解析几何基础知识与理论应用综合能力目标"
        ids=",".join(f"Q{i}" for i in range(1,61))
        config["target_points"]=[{"name":label+str(i),"question_ids":ids} for i in range(15)]
        config["statistics_sections"]=["target"]
        value=preview_statistics(config)
        self.assertGreaterEqual(len(value["pages"]),2)
        self.assertEqual(sum(len(page["rows"]) for page in value["pages"]),15)
        self.assertTrue(all(ids in row[1] for p in value["pages"] for row in p["rows"]))

    def test_blank_course(self):
        value=preview_statistics({"students":[]})
        self.assertEqual(value["complete"],0)
        self.assertFalse(value["exportable"])
        self.assertEqual(value["pdf"],b"")

    def test_single_and_identical_scores(self):
        for rows in [1,2]:
            config=sample()
            config["students"]=[dict(deepcopy(config["students"][0]),student_id=f"TEST{i}") for i in range(rows)]
            value=preview_statistics(config)
            self.assertTrue(value["pdf"])
            self.assertEqual(value["exam"],"25.00 分")


if __name__=="__main__":
    unittest.main()
