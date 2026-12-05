# -*- coding: utf-8 -*-
"""2.25.0 分区投资分摊与分区时序"""
import json
import os
import unittest

from citygrid import City
from citygrid import zoning

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(HERE, "examples", "newtown_60km2.json")


class TestZoning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = City(json.load(open(EX, encoding="utf-8"))).compute()

    def test_shares_sum_to_one(self):
        sh = zoning.shares(self.c)
        self.assertAlmostEqual(sum(z["share"] for z in sh), 1.0, places=9)
        self.assertAlmostEqual(sum(z["load"] for z in sh), self.c.load, places=6)
        for z in sh:
            self.assertGreater(z["load"], 0)

    def test_split_adds_up(self):
        sp = zoning.split(self.c)
        self.assertAlmostEqual(sp["shared"] + sp["network"], self.c.inv, places=6)
        self.assertAlmostEqual(sum(z["network"] for z in sp["rows"]), sp["network"], places=6)
        self.assertAlmostEqual(sum(z["total"] for z in sp["rows"]), self.c.inv, places=6)
        self.assertAlmostEqual(sp["shared_pct"] + sp["network"] / self.c.inv * 100, 100.0, places=6)

    def test_sequence_saves_and_bounds(self):
        s = zoning.sequence(self.c)
        self.assertGreater(s["save"], 0)
        self.assertLess(s["save_pct"], 20.0, "分区时序收益应明显小于整体分期的 17%")
        self.assertGreater(s["pv_seq"], s["shared"], "现值不可能低于不可分部分")
        self.assertLess(s["pv_seq"], s["pv_base"])

    def test_all_2026_no_saving(self):
        s = zoning.sequence(self.c, years={"ind": 0, "com": 0, "res": 0})
        self.assertAlmostEqual(s["save"], 0.0, places=6)
        self.assertAlmostEqual(s["pv_seq"], s["pv_base"], places=6)

    def test_autonomy_violates_capacity_ratio(self):
        a = zoning.autonomy(self.c)
        self.assertFalse(a["ok"], "每区各建一座 220kV 站应超容载比上限")
        self.assertGreater(a["ratio"], zoning.R220_MAX)
        self.assertEqual(a["d_n"], 1)
        self.assertAlmostEqual(a["d_inv"], self.c.st_cost + 5000, places=6)
        self.assertTrue(any(not z["ok"] for z in a["zone_ratio"]), "至少有一个分区自身超限")


if __name__ == "__main__":
    unittest.main()
