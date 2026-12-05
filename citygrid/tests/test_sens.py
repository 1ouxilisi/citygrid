# -*- coding: utf-8 -*-
"""度电成本敏感性排序测试（2.22.0）"""
import json
import os
import unittest

from citygrid import City
from citygrid import lcc
from citygrid import sens
from citygrid import tariff

HERE = os.path.dirname(os.path.abspath(__file__))
EX = os.path.join(os.path.dirname(HERE), "examples")


def city():
    with open(os.path.join(EX, "newtown_60km2.json"), encoding="utf-8") as f:
        return City(json.load(f)).compute()


class TestSens(unittest.TestCase):
    def setUp(self):
        self.c = city()
        self.r = sens.run(self.c)

    def test_nine_and_sorted(self):
        """九个参数，按跨度降序排列，跨度均大于零"""
        rows = self.r["rows"]
        self.assertEqual(len(rows), 9)
        spans = [x["span"] for x in rows]
        self.assertEqual(spans, sorted(spans, reverse=True))
        self.assertTrue(all(s > 0 for s in spans))

    def test_base_matches_latest(self):
        """基准与最新口径一致：爬坡 + 分时电价"""
        lp = tariff.loss_price(0.60, 3.0)
        ref = lcc.run_profile(self.c, price=lp)["unit_cost"]
        self.assertAlmostEqual(self.r["base"], ref, places=9)
        self.assertAlmostEqual(self.r["base"], 0.1437, delta=0.0002)

    def test_invest_symmetric(self):
        """静态投资 ±10% 的偏移量对称"""
        row = [x for x in self.r["rows"] if x["name"] == "静态投资"][0]
        self.assertAlmostEqual(abs(row["d_low"]), abs(row["d_high"]), places=6)

    def test_discount_rate_direction(self):
        """折现率 8% 的度电成本低于 4%（投资在前折不掉、运行成本被折狠）"""
        row = [x for x in self.r["rows"] if x["name"] == "折现率"][0]
        hi_rate = sens._unit(self.c, self.r["loss_price"], rate=0.08)
        lo_rate = sens._unit(self.c, self.r["loss_price"], rate=0.04)
        self.assertLess(hi_rate, lo_rate)
        self.assertAlmostEqual(min(row["low"], row["high"]), hi_rate, places=9)

    def test_top_two(self):
        """前两名是静态投资与达产节奏——都不是技术参数"""
        top = [x["name"] for x in self.r["rows"][:2]]
        self.assertEqual(set(top), {"静态投资", "达产节奏"})


if __name__ == "__main__":
    unittest.main()
