# -*- coding: utf-8 -*-
"""A/C/D 三个升级模块的测试：阈值覆盖、脏表体检、本地检索。

共同立场：三处都不许"看起来对"——覆盖必须实跑出结论变化，
体检必须把不确定标出来，检索必须给出文件与行号。
跑：cd <包所在目录> && python3 -m pytest <包名>/tests/test_upgrade.py -q
"""
import importlib
import json
import os
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_REPO = os.path.dirname(_ROOT)
sys.path.insert(0, os.path.dirname(_ROOT))

_PKG = os.path.basename(_ROOT)
sp = importlib.import_module(_PKG + ".spec")
pb = importlib.import_module(_PKG + ".probe")
ak = importlib.import_module(_PKG + ".ask")
gen = importlib.import_module(_PKG + ".gen")

_EX = os.path.join(_ROOT, "examples", "shanghai_shibei.json")


class TestSpec(unittest.TestCase):
    def test_allowed_excludes_fixed_numbers(self):
        keys = sp.allowed_keys()
        self.assertIn("r220_max2", keys)
        # R04 的上限写死为 40.0，不在可覆盖集合里——改它等于改标准
        self.assertNotIn("40.0", keys)

    def test_parse_basic(self):
        ov = sp.parse("r220_max2 = 2.1")
        self.assertEqual(ov, {"r220_max2": 2.1})

    def test_comments_and_fullwidth(self):
        ov = sp.parse("# 项目专用\nr220_max2 ＝ 2.1  # 总规放宽\n\n")
        self.assertAlmostEqual(ov["r220_max2"], 2.1)

    def test_unknown_symbol_lists_options(self):
        with self.assertRaises(sp.SpecError) as cm:
            sp.parse("r220_max = 2.1")
        msg = str(cm.exception)
        self.assertIn("未知", msg)
        self.assertIn("r220_max2", msg)

    def test_missing_equals(self):
        with self.assertRaises(sp.SpecError) as cm:
            sp.parse("r220_max2 2.1")
        self.assertIn("等号", str(cm.exception))

    def test_non_numeric(self):
        with self.assertRaises(sp.SpecError) as cm:
            sp.parse("r220_max2 = 两点一")
        self.assertIn("不是数字", str(cm.exception))

    def test_empty(self):
        with self.assertRaises(sp.SpecError):
            sp.parse("\n# 只有注释\n")

    def test_impact_flips_rule(self):
        city = gen.City(json.load(open(_EX))).compute()
        flipped = sp.impact(city, {"r220_max2": 2.1})
        ids = [f["id"] for f in flipped]
        self.assertIn("R01a", ids)
        r = [f for f in flipped if f["id"] == "R01a"][0]
        self.assertFalse(r["before_ok"])
        self.assertTrue(r["after_ok"])

    def test_impact_none_when_no_change(self):
        city = gen.City(json.load(open(_EX))).compute()
        self.assertEqual(sp.impact(city, {"r220_max2": 2.0}), [])

    def test_describe_has_basis(self):
        lines = sp.describe({"r220_max2": 2.1})
        self.assertTrue(lines)
        self.assertIn("R01a", lines[0])
        self.assertIn("GB/T", lines[0])


class TestConfirmSheet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.city = gen.City(json.load(open(_EX))).compute()
        cls.md = sp.sheet(cls.city, {"r220_max2": 2.1, "k10_allow": 25},
                          project="测例", version="x.y.z")

    def test_only_deviations_in_table(self):
        self.assertIn("r220_max2", self.md)
        # k10_allow 与默认一致，应移出主表
        self.assertIn("未构成偏离", self.md)
        body = self.md.split("## 未构成偏离")[0]
        self.assertNotIn("k10_allow", body)

    def test_basis_and_value_present(self):
        self.assertIn("GB/T 50293", self.md)
        self.assertIn("2.01", self.md)          # 实测值来自实算
        self.assertIn("不通过 → 通过", self.md)

    def test_signature_block(self):
        self.assertIn("设计方", self.md)
        self.assertIn("委托方", self.md)
        self.assertIn("一式两份", self.md)

    def test_no_deviation_case(self):
        md = sp.sheet(self.city, {}, project="空")
        self.assertIn("未采用任何偏离", md)


class TestProbe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "短路计算"
        ws.append(["110kV母线短路电流计算表（2016版）"])
        ws.append([])
        ws.append(["序号", "母线名称", "电压(kV)", "系统短路容量MVA",
                   "主变容量(MVA)", "Uk%", "Ik''(kA)", "备注"])
        for row in ([1, "A站", 110, 5000, 50, 10.5, 27.8, ""],
                    [2, "B站", 110, 4800, 50, 10.5, 26.1, "改造"]):
            ws.append(row)
        cls.path = os.path.join(tempfile.mkdtemp(), "dirty.xlsx")
        wb.save(cls.path)

    def test_header_skips_title_row(self):
        res = pb.scan(pb.read_table(self.path)["短路计算"])
        self.assertEqual(res["header"], 2)

    def test_field_guesses(self):
        cols = pb.scan(pb.read_table(self.path)["短路计算"])["cols"]
        by_name = {c["name"]: c for c in cols}
        self.assertEqual(by_name["电压(kV)"]["field"], "voltage_kv")
        self.assertEqual(by_name["电压(kV)"]["conf"], "H")
        self.assertEqual(by_name["主变容量(MVA)"]["field"], "mva")
        self.assertEqual(by_name["Uk%"]["field"], "uk_pct")
        self.assertEqual(by_name["Ik''(kA)"]["field"], "ik_ka")

    def test_unknown_column_low(self):
        cols = pb.scan(pb.read_table(self.path)["短路计算"])["cols"]
        note = [c for c in cols if c["name"] == "备注"][0]
        self.assertEqual(note["conf"], "L")
        self.assertIsNone(note["field"])

    def test_volt_ampere_confusion_warned(self):
        """列名写 V、值在几百上千：必须提示可能是伏特不是千伏。"""
        rows = [["母线", "电压(V)"], ["A", 110000], ["B", 110000]]
        cols = pb.scan(rows)["cols"]
        volt = [c for c in cols if c["name"] == "电压(V)"][0]
        self.assertEqual(volt["field"], "voltage_kv")
        self.assertTrue(any("伏特" in w for w in volt["warn"]))

    def test_report_marks_pending(self):
        txt = pb.report(self.path)
        self.assertIn("待确认", txt)
        self.assertIn("备注", txt)
        self.assertIn("置信度", txt)

    def test_empty_sheet_safe(self):
        self.assertEqual(pb.scan([])["cols"], [])


class TestAsk(unittest.TestCase):
    def test_hits_rule(self):
        hits = ak.search("容载比 上限", _REPO)
        self.assertTrue(hits)
        text = ak.render("容载比 上限", hits)
        self.assertIn("rules.json", text)

    def test_line_numbers(self):
        hits = ak.search("变压器阻抗校正", _REPO)
        self.assertTrue(hits)
        self.assertTrue(any(d["line"] > 0 for _, d in hits))

    def test_stopword_not_noisy(self):
        """只由疑问词组成的查询不该命中一堆标题。"""
        hits = ak.search("为什么", _REPO)
        self.assertLessEqual(len(hits), 1)

    def test_no_hit_message(self):
        hits = ak.search("zzz_不存在的词_zzz", _REPO)
        self.assertEqual(hits, [])
        self.assertIn("没有命中", ak.render("zzz", hits))


if __name__ == "__main__":
    unittest.main()
