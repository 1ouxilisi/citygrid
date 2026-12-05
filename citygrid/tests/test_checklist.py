# -*- coding: utf-8 -*-
"""checklist 自检表测试。2.4.0 新增。"""
import json
import os
import tempfile
import unittest

from citygrid import City, check
from citygrid.checklist import rows, disclose, to_json, OK

EX = os.path.join(os.path.dirname(__file__), "..", "examples")


def load(name):
    with open(os.path.join(EX, name), encoding="utf-8") as f:
        return City(json.load(f)).compute()


class TestRows(unittest.TestCase):
    def test_shape(self):
        c = load("newtown_60km2.json")
        R = rows(c)
        self.assertEqual(len(R), 19)
        for r in R:
            self.assertEqual(len(r), 7)
            self.assertTrue(isinstance(r[0], str) and r[0].startswith("R"))

    def test_row_count_matches_engine(self):
        c = load("newtown_60km2.json")
        self.assertEqual(len(rows(c)), len(check.run(c)))

    def test_verdict_matches_ok(self):
        """结论文字必须与引擎 ok 一致——不能出现库说通过、表说超限。"""
        for name in ("newtown_60km2.json", "shanghai_core_120km2.json", "town_25km2.json"):
            c = load(name)
            res = {r["id"]: r for r in check.run(c)}
            for rid, item, _b, _l, val, verdict, _a in rows(c):
                self.assertEqual(verdict == OK, res[rid]["ok"], f"{name} {rid} {item} {val}")


class TestDisclose(unittest.TestCase):
    def test_newtown_three(self):
        c = load("newtown_60km2.json")
        items = [d[0] for d in disclose(c)]
        self.assertEqual(len(items), 3)
        self.assertIn("220kV 容载比", items[0])
        self.assertIn("110kV 容载比", items[1])
        self.assertIn("10kV", items[2])

    def test_compliant_case_silent(self):
        """全通过的算例不应有披露。"""
        c = load("shanghai_core_120km2.json")
        bad = [r for r in rows(c) if r[5] != OK]
        if bad:
            self.skipTest(f"shanghai 有 {len(bad)} 条超限，跳过")
        self.assertEqual(disclose(c), [])


class TestJson(unittest.TestCase):
    def test_roundtrip(self):
        c = load("newtown_60km2.json")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "sc.json")
            to_json(c, p)
            data = json.load(open(p, encoding="utf-8"))
        self.assertEqual(len(data["校核"]), 19)
        self.assertEqual(len(data["偏差披露"]), 3)
        self.assertEqual(set(data["校核"][0]), {"编号", "条目", "依据", "限值", "本方案", "结论", "处置"})
        self.assertGreater(data["负荷_MW"], 300)


if __name__ == "__main__":
    unittest.main()


class TestXlsx(unittest.TestCase):
    """2.5.0：xlsx 输出（评审要 Excel 交表）。"""

    def test_single_sheet(self):
        from openpyxl import load_workbook
        from citygrid.checklist import write_xlsx
        c = load("newtown_60km2.json")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.xlsx")
            write_xlsx(c, p)
            wb = load_workbook(p)
            ws = wb.active
            self.assertEqual(len(wb.sheetnames), 1)
            self.assertIn("自检表", ws["A1"].value)
            # 表头 + 19 行
            self.assertEqual(ws.cell(row=4, column=1).value, "编号")
            self.assertEqual(ws.cell(row=23, column=1).value, "R19")

    def test_book_sheets(self):
        from openpyxl import load_workbook
        from citygrid.checklist import write_book
        pairs = [(n.replace(".json", ""), load(n))
                 for n in ("newtown_60km2.json", "town_25km2.json")]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "b.xlsx")
            write_book(pairs, p)
            wb = load_workbook(p)
            self.assertEqual(len(wb.sheetnames), 3)          # 汇总 + 2 方案
            self.assertEqual(wb.sheetnames[0], "汇总")

    def test_disclose_covers_all_bad(self):
        """披露条数必须等于超限条数，否则表里"见披露 N"会指向不存在的序号。"""
        for name in ("newtown_60km2.json", "town_25km2.json", "mega_100km2.json",
                     "metro_100km2.json", "real_futian_2017.json"):
            c = load(name)
            bad = [r for r in rows(c) if r[5] != OK]
            self.assertEqual(len(disclose(c)), len(bad), name)

    def test_book_summary_rows(self):
        from openpyxl import load_workbook
        from citygrid.checklist import write_book
        pairs = [(n.replace(".json", ""), load(n))
                 for n in ("newtown_60km2.json", "shanghai_core_120km2.json")]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.xlsx")
            write_book(pairs, p)
            ws = load_workbook(p)["汇总"]
            self.assertEqual(ws.cell(row=4, column=1).value, "newtown_60km2")
            self.assertEqual(ws.cell(row=5, column=1).value, "shanghai_core_120km2")


class TestDeviation(unittest.TestCase):
    """2.6.0：偏离幅度。"""

    def test_newtown_values(self):
        from citygrid.checklist import deviations
        c = load("newtown_60km2.json")
        dv = deviations(c)
        self.assertAlmostEqual(dv["R01a"][1], (2.2552 - 2.0) / 2.0 * 100, places=1)
        self.assertEqual(dv["R01a"][0], "高于上限")
        self.assertNotIn("R03", dv)          # 通过的规则不出现

    def test_low_side(self):
        """低于下限要用（限值 − 实际）/ 限值，方向不能写成超上限。"""
        from citygrid.checklist import deviations
        c = load("town_25km2.json")
        dv = deviations(c)
        self.assertEqual(dv["R02"][0], "低于下限")
        self.assertGreater(dv["R02"][1], 0)

    def test_worst(self):
        from citygrid.checklist import worst
        c = load("shanghai_core_120km2.json")
        self.assertIsNone(worst(c))          # 全过 → None
        c2 = load("newtown_60km2.json")
        rid, item, dr, pct = worst(c2)
        self.assertEqual(rid, "R07")
        self.assertGreater(pct, 100)

    def test_book_sort_dev(self):
        """按偏离排序后，第一行应是偏离最大的那个。"""
        from openpyxl import load_workbook
        from citygrid.checklist import write_book
        pairs = [(n.replace(".json", ""), load(n))
                 for n in ("shanghai_core_120km2.json", "newtown_60km2.json",
                           "mega_100km2.json")]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.xlsx")
            write_book(pairs, p, sort_key="dev")
            ws = load_workbook(p)["汇总"]
            self.assertEqual(ws.cell(row=4, column=1).value, "mega_100km2")
            self.assertEqual(ws.cell(row=6, column=1).value, "shanghai_core_120km2")


class TestRemedy(unittest.TestCase):
    """2.7.0：整改代价。"""

    def test_newtown_total(self):
        """新城：110kV 减 1 座省 5,000 万；并联短路改按运行措施（0 元）→ 净省 5,000 万。

        2.7.0 曾把"增设 220kV 站 22,000 万"算作容载比的整改代价，那是错的：
        加到 3 座容载比从 2.26 升到 3.38，离 2.0 更远。这条没有投资解。
        """
        from citygrid.checklist import cost_of, remedies
        c = load("newtown_60km2.json")
        rm = remedies(c)
        self.assertEqual(cost_of(c), -5000)
        self.assertEqual(rm["R01a"][1], 0)
        self.assertEqual(rm["R01a"][2], "等负荷")
        self.assertEqual(rm["R02"][1], -5000)
        self.assertEqual(rm["R02"][2], "减量")
        self.assertEqual(rm["R07"][1], 0)

    def test_compliant_zero(self):
        from citygrid.checklist import cost_of, remedies
        c = load("shanghai_core_120km2.json")
        self.assertEqual(remedies(c), {})
        self.assertEqual(cost_of(c), 0)

    def test_unsolvable_returns_none(self):
        """mega 的负荷密度超限属用地约束，投资无解 → 合计返回 None 而不是数字。"""
        from citygrid.checklist import cost_of, remedies
        c = load("mega_100km2.json")
        self.assertIsNone(remedies(c)["R03"][1])
        self.assertIsNone(cost_of(c))

    def test_run_solvable_zero(self):
        """运行可解的项代价记 0，不能被当成"没有措施"。"""
        from citygrid.checklist import remedies
        c = load("real_futian_2017.json")
        self.assertEqual(remedies(c)["R06"], ("主变分列运行", 0, "运行"))

    def test_no_station_build_for_ratio(self):
        """容载比超限绝不能建议增站——增站只会把容载比推得更高。"""
        from citygrid.checklist import remedies
        for name in ("newtown_60km2.json", "town_25km2.json", "metro_100km2.json"):
            rm = remedies(load(name))
            for rid in ("R01a", "R01b", "R02"):
                if rid in rm:
                    self.assertGreaterEqual(rm[rid][1], -5000, f"{name} {rid}")
                    self.assertNotIn("增设 220kV 站", rm[rid][0], f"{name} {rid}")
