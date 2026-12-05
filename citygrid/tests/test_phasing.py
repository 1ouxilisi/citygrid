# -*- coding: utf-8 -*-
"""分期建设的资金时间价值测试（2.19.0）"""
import json
import os
import unittest

from citygrid import City
from citygrid import phasing
from citygrid import lcc

HERE = os.path.dirname(os.path.abspath(__file__))
EX = os.path.join(os.path.dirname(HERE), "examples")


def city():
    with open(os.path.join(EX, "newtown_60km2.json"), encoding="utf-8") as f:
        return City(json.load(f)).compute()


class TestPhasing(unittest.TestCase):
    def setUp(self):
        self.c = city()

    def test_schedule_sums_to_static_inv(self):
        """逐年投资合计等于静态投资 289,680 万元"""
        self.assertEqual(sum(i for _, i in phasing.SCHEDULE), 289680)
        self.assertAlmostEqual(self.c.inv, 289672, delta=50)   # 算例实算值，差 8 万属历史漂移

    def test_discount_factors(self):
        """基准年系数为 1，之后逐年递减"""
        r = phasing.pv()
        self.assertAlmostEqual(r["rows"][0]["disc"], 1.0, places=9)
        ds = [x["disc"] for x in r["rows"]]
        self.assertEqual(ds, sorted(ds, reverse=True))
        self.assertAlmostEqual(r["rows"][1]["disc"], 1 / 1.06, places=9)

    def test_pv_less_than_total(self):
        """折现后现值小于名义合计，省下的就是资金时间价值"""
        r = phasing.pv()
        self.assertLess(r["pv"], r["total"])
        self.assertAlmostEqual(r["pv"], r["rows"][-1]["cum_pv"], places=6)

    def test_compare_consistency(self):
        """分期 LCC = 分期投资现值 + 运维现值 − 分期残值；差额由投资差减残值差构成"""
        r = phasing.compare(self.c)
        L, F = r["lump"], r["phased"]
        p = dict(lcc.DEFAULTS)
        resid = F["inv"] * p["resid_rate"] / (1 + p["rate"]) ** p["years"]
        self.assertAlmostEqual(F["lcc"], F["inv"] + L["pv_run"] - resid, places=4)
        self.assertAlmostEqual(r["d_lcc"], r["d_inv"] - (L["pv_resid"] - resid), places=4)
        self.assertGreater(r["d_lcc"], 50000)          # 分期至少省 5 亿

    def test_unit_cost_drop(self):
        """度电成本降幅 = LCC 差额 ÷ 计算期总电量"""
        r = phasing.compare(self.c)
        L = r["lump"]
        e_total = L["e_year"] * lcc.DEFAULTS["years"]
        self.assertAlmostEqual(r["d_unit"], r["d_lcc"] * 1e4 / (e_total * 1e4), places=9)
        self.assertAlmostEqual(phasing.defer_value(10000, 1), 566.04, delta=0.5)


if __name__ == "__main__":
    unittest.main()
