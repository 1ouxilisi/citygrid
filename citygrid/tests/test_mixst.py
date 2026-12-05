# -*- coding: utf-8 -*-
"""2.34.0 容载比的解：错配一座站"""
import json
import os
import unittest

from citygrid import City
from citygrid import mixst as M

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(HERE, "examples", "newtown_60km2.json")


class TestMixst(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = City(json.load(open(EX, encoding="utf-8"))).compute()
        cls.s = M.summary(cls.c)

    def test_base_short(self):
        """现状 6×100=600，容载比 1.879，低于下限 1.9"""
        self.assertAlmostEqual(self.s["base_r"], 1.879, delta=0.002)
        self.assertLess(self.s["base_r"], M.LO)

    def test_best(self):
        """最小增量是 1 座升 2×63，总 626MVA，r=1.96 合规"""
        b = self.s["best"]
        self.assertEqual(b["k"], 1)
        self.assertEqual(b["up"], 126.0)
        self.assertAlmostEqual(b["r"], 1.961, delta=0.002)
        self.assertTrue(M.LO <= b["r"] <= M.HI)

    def test_cost_range(self):
        """代价 312~936 万，只换主变"""
        b = self.s["best"]
        self.assertEqual(b["gain"], 26.0)
        self.assertAlmostEqual(b["cost_low"], 312.0, delta=1)
        self.assertAlmostEqual(b["cost_high"], 936.0, delta=1)

    def test_seven_over(self):
        """7×100=700 超上限，且站址不可行"""
        o = [x for x in self.s["options"] if x["tot"] == 700.0][0]
        self.assertFalse(o["ok"])
        self.assertGreater(o["r"], M.HI)

    def test_saving(self):
        """比第 7 座省 7,000 万以上"""
        self.assertGreater(self.s["save_vs_7"], 7000)


if __name__ == "__main__":
    unittest.main()
