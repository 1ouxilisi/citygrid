# -*- coding: utf-8 -*-
"""AI 层护栏的单元测试。

这一组测试的立场很明确：模型可以写文字，但不许碰数字、不许碰规则。
每条测试都对应一个真实的失败模式，不是为覆盖率凑数。
跑：cd <包所在目录> && python3 -m pytest <包名>/tests/test_ai_layer.py -q
"""
import importlib
import json
import re
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, os.path.dirname(_ROOT))

_PKG = os.path.basename(_ROOT)
g = importlib.import_module(_PKG + ".aiguard")
ex = importlib.import_module(_PKG + ".explain")
ck = importlib.import_module(_PKG + ".check")
gen = importlib.import_module(_PKG + ".gen")

_EX = os.path.join(_ROOT, "examples", "shanghai_shibei.json")


class TestNumberAudit(unittest.TestCase):
    def test_clean_text_passes(self):
        allow = g.whitelist({"load": 5719.0, "r": 2.0143})
        txt = "负荷 5719 MW，220kV 容载比 2.01，需在说明中披露。"
        self.assertEqual(g.audit(txt, allow), [])

    def test_invented_number_caught(self):
        """模型自己算了个 2.05，必须被拦住。"""
        allow = g.whitelist({"r": 2.0143})
        bad = g.audit("容载比 2.05，略超上限。", allow)
        self.assertEqual([v for v, _ in bad], [2.05])

    def test_citation_not_flagged(self):
        """IEC/GB 编号、条款号、规则号、年份都不是计算值，不能误报。"""
        allow = g.whitelist({"x": 1.0})
        txt = ("按 IEC 60909-0:2016 §6.3.3 与 GB/T 50293—2014 表6.2.5，"
               "规则 R01a 于 2026 年复核。")
        self.assertEqual(g.audit(txt, allow), [])

    def test_thousand_separator_normalised(self):
        allow = g.whitelist({"inv": 1880.0})
        self.assertEqual(g.audit("投资 1,880 万元。", allow), [])

    def test_rounding_tolerated(self):
        """内核 32.275 写成 32.28 是排版，不是编造。"""
        allow = g.whitelist({"ik": 32.275})
        self.assertEqual(g.audit("10kV 母线 32.28 kA。", allow), [])

    def test_fake_precision_caught(self):
        """但多造一位精度就是模型在编：32.2812 不在白名单。"""
        allow = g.whitelist({"ik": 32.275})
        self.assertEqual([v for v, _ in g.audit("32.2812 kA", allow)], [32.2812])

    def test_raise_reports_offender(self):
        allow = g.whitelist({"r": 2.0143})
        with self.assertRaises(g.ForeignNumber) as cm:
            g.assert_clean("容载比 2.05", allow, where="说明第 2 段")
        self.assertIn("2.05", str(cm.exception))
        self.assertIn("说明第 2 段", str(cm.exception))

    def test_walks_objects(self):
        """City 这类计算对象要能被递归展开，否则白名单全靠手填。"""
        allow = g.whitelist({"a": {"b": [{"c": 7.5}]}})
        self.assertIn(7.5, allow)
        self.assertIn(10.0, allow)  # 电压等级常量在册


class TestRulesSchema(unittest.TestCase):
    GOOD = {"rules": [{"id": "R01a", "item": "220kV 容载比",
                       "limit": 2.0, "op": "<=", "basis": "GB/T 50293",
                       "level": "warn"}]}

    def test_good_passes(self):
        norm = g.check_rules(self.GOOD)
        self.assertEqual(norm[0]["id"], "R01a")
        self.assertEqual(norm[0]["op"], "<=")

    def test_default_op(self):
        r = {"rules": [{"id": "R99", "item": "x", "limit": 1, "basis": "y"}]}
        self.assertEqual(g.check_rules(r)[0]["op"], "<=")

    def test_unknown_key_rejected(self):
        bad = json.loads(json.dumps(self.GOOD))
        bad["rules"][0]["formula"] = "sqrt(3)*U*I"
        with self.assertRaises(g.RulesRejected) as cm:
            g.check_rules(bad)
        self.assertIn("formula", str(cm.exception))

    def test_duplicate_id_rejected(self):
        bad = json.loads(json.dumps(self.GOOD))
        bad["rules"].append(dict(bad["rules"][0]))
        with self.assertRaises(g.RulesRejected) as cm:
            g.check_rules(bad)
        self.assertIn("重复", str(cm.exception))

    def test_bad_op_rejected(self):
        bad = json.loads(json.dumps(self.GOOD))
        bad["rules"][0]["op"] = "="
        with self.assertRaises(g.RulesRejected):
            g.check_rules(bad)

    def test_non_numeric_limit_rejected(self):
        bad = json.loads(json.dumps(self.GOOD))
        bad["rules"][0]["limit"] = "1.7~2.0"
        with self.assertRaises(g.RulesRejected):
            g.check_rules(bad)

    def test_empty_rejected(self):
        with self.assertRaises(g.RulesRejected):
            g.check_rules({"rules": []})


class TestExplainSelfAudit(unittest.TestCase):
    """模板层自己也要过审计——它就是接模型时该抄的写法。"""

    @classmethod
    def setUpClass(cls):
        cls.city = gen.City(json.load(open(_EX))).compute()
        cls.issues = ck.run(cls.city)
        cls.sm = ck.summary(cls.issues)

    def test_explain_is_clean(self):
        txt = ex.explain_all(self.issues, self.sm)
        allow = g.whitelist(self.city, self.issues, self.sm)
        self.assertEqual(g.audit(txt, allow), [])

        # 英文备忘录是同一条线上的另一半：对外文本不许夹中文、不许漏条。
        em = importlib.import_module(_PKG + ".enmemo")
        memo = em.memo(self.city, self.issues, self.sm, project="case", version="x")
        self.assertIsNone(re.search(r"[\u4e00-\u9fff]", memo),
                          "英文备忘录里出现了中文——英文客户看不懂的那半句最容易漏")
        for i in self.issues:
            self.assertIn("| %s |" % i["id"], memo)
        for i in self.issues:
            if not i["ok"]:
                self.assertIn(i["id"], memo.split("## 3.")[1])

        # 短路那一档的说明同理：只有一个判断（按档位够不够），且必须与算出的 Ik'' 一致。
        sn = importlib.import_module(_PKG + ".scnote")
        iec = importlib.import_module(_PKG + ".iec60909")
        net = iec.read_excel(os.path.join(_HERE, "..", "examples", "iec60909_10kv.xlsx"))
        res = iec.solve(net)
        txt = sn.note(res, net, project="case", version="x", sheet="input.xlsx")
        self.assertIsNone(re.search(r"[\u4e00-\u9fff]", txt),
                          "短路说明是英文客户直接读的，不许夹中文")
        self.assertIn("%.2f kA" % res["ik_ka"], txt)
        # 论断必须跟着数走：38.08 kA 下只有 40 kA 档 holds
        holds = [ln for ln in txt.splitlines() if ln.endswith("| holds |")]
        self.assertEqual(len(holds), 1)
        self.assertIn("40 kA", holds[0])
        self.assertIn("40 kA**", txt.split("First rating that holds")[1])

        # 交付消息里的数必须跟着这一单走，不能是从样例抄的三处
        msg = sn.delivery_message(res)
        self.assertIsNone(re.search(r"[\u4e00-\u9fff]", msg))
        self.assertIn("%.2f kA" % res["ik_ka"], msg)
        self.assertIn("First rating that holds: 40 kA", msg)
        fake = dict(res, ik_ka=27.4)                   # 换个结果，判断也得跟着换
        self.assertIn("31.5 kA", sn.delivery_message(fake))

    def test_mention_all_failures(self):
        txt = ex.explain_all(self.issues, self.sm)
        for i in self.issues:
            if not i["ok"]:
                self.assertIn(i["id"], txt)

    def test_severity_order(self):
        txt = ex.explain_all(self.issues, self.sm)
        err = [i for i in self.issues if not i["ok"] and i.get("level") == "error"]
        if err:
            self.assertLess(txt.index(err[0]["id"]), txt.index("R01a"))

    def test_all_pass_branch(self):
        fake = [{"id": "R01a", "item": "x", "value": 1.9, "limit": "1.7 ~ 2.0",
                 "ok": True, "advice": "", "basis": "y", "level": "warn"}]
        txt = ex.explain_all(fake)
        self.assertIn("直接进入下一阶段", txt)

    def test_consequence_categories(self):
        self.assertIn("开关柜", ex.consequence("R04"))
        self.assertIn("投资", ex.consequence("R01a"))
        self.assertIn("配变", ex.consequence("R14"))
        self.assertEqual(ex.consequence("R99"), ex._GENERIC)


if __name__ == "__main__":
    unittest.main()
