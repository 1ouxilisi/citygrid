# -*- coding: utf-8 -*-
"""2.33.0 横向位置：负荷密度与单站供荷的分位对比"""
import json
import os
import unittest

from citygrid import City
from citygrid import peer as PR

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(HERE, "examples", "newtown_60km2.json")


class TestPeer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = City(json.load(open(EX, encoding="utf-8"))).compute()
        cls.s = PR.summary(cls.c)

    def test_urban_floor(self):
        """建成区子集只收密度 ≥3 的，全域口径不能混进来"""
        self.assertGreaterEqual(self.s["n_den"], 5)
        for r in self.s["urban"]:
            self.assertGreaterEqual(r["den"], 3.0)

    def test_city_density(self):
        """本项目密度 5.32 MW/km²"""
        self.assertAlmostEqual(self.s["city"]["den"], 5.32, delta=0.05)

    def test_percentile(self):
        """密度与单站供荷都在 30~45 分位——中低水平"""
        for k in ("den_pct", "per_pct"):
            self.assertGreater(self.s[k], 0.30)
            self.assertLess(self.s[k], 0.45)

    def test_slot_gap(self):
        """6 座 100MVA 不够、7 座 100MVA 太多——两条路都跨不过 100 这一档"""
        s6, s7 = PR.slot(self.c, n=6), PR.slot(self.c, n=7)
        self.assertEqual(s6["fit"], [])
        self.assertEqual(s7["fit"], [])
        self.assertGreater(s6["need"][0], 100.0)   # 6 座需要 >100
        self.assertLess(s7["need"][1], 100.0)      # 7 座需要 <100

    def test_rank(self):
        """分位函数随取值单调"""
        arr = [1, 2, 3, 4, 5]
        self.assertLess(PR.rank(1, arr), PR.rank(3, arr))
        self.assertLess(PR.rank(3, arr), PR.rank(5, arr))


if __name__ == "__main__":
    unittest.main()
