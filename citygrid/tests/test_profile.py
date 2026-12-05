# -*- coding: utf-8 -*-
"""电量侧爬坡测试（2.20.0）"""
import json
import os
import unittest

from citygrid import City
from citygrid import lcc
from citygrid import phasing

HERE = os.path.dirname(os.path.abspath(__file__))
EX = os.path.join(os.path.dirname(HERE), "examples")


def city():
    with open(os.path.join(EX, "newtown_60km2.json"), encoding="utf-8") as f:
        return City(json.load(f)).compute()


class TestProfile(unittest.TestCase):
    def setUp(self):
        self.c = city()
        self.full = lcc.run(self.c)
        self.run_ = lcc.run_profile(self.c)

    def test_load_at(self):
        """爬坡曲线：起点 60、终期 319，超出末年后保持终期"""
        self.assertEqual(lcc.load_at(2026), 60.0)
        self.assertEqual(lcc.load_at(2035), 319.0)
        self.assertEqual(lcc.load_at(2046), 319.0)
        self.assertEqual(lcc.load_at(2035, 250), 250.0)          # 不超过方案终期负荷

    def test_asset_ratio(self):
        """资产投产比例：2026 首笔之后 = 58000/289680，2035 达 1"""
        self.assertAlmostEqual(lcc.asset_ratio(2026), 58000 / 289680, places=9)
        self.assertAlmostEqual(lcc.asset_ratio(2035), 1.0, places=9)
        self.assertEqual(lcc.asset_ratio(2020), 0.0)

    def test_load_factor(self):
        """负荷率 = 爬坡电量 / 满负荷电量，新城约 82.9%"""
        self.assertAlmostEqual(self.run_["load_factor"], 0.829, delta=0.002)
        self.assertAlmostEqual(self.run_["e_total"],
                               self.full["e_total"] * self.run_["load_factor"], places=3)

    def test_lcc_down_unit_up(self):
        """LCC 降（分子）、度电升（分母降得更快），方向相反但两笔账都对"""
        self.assertLess(self.run_["lcc"], self.full["lcc"])
        self.assertGreater(self.run_["unit_cost"], self.full["unit_cost"])
        self.assertLess(self.run_["e_total"], self.full["e_total"])

    def test_phasing_diff_invariant(self):
        """爬坡口径不改变投资现值差，但 LCC 占比升高（分母效应）"""
        a = phasing.compare(self.c)
        b = phasing.compare(self.c, profile=True)
        self.assertAlmostEqual(a["d_inv"], b["d_inv"], places=4)
        self.assertGreater(b["d_ratio"], a["d_ratio"])
        self.assertGreater(b["lump"]["unit_cost"], a["lump"]["unit_cost"])


if __name__ == "__main__":
    unittest.main()
