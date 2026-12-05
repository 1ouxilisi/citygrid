# -*- coding: utf-8 -*-
"""2.24.0 蒙特卡洛：分布假设、分位数、超限概率"""
import json
import os
import unittest

from citygrid import City
from citygrid import sens

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(HERE, "examples", "newtown_60km2.json")


def _city():
    return City(json.load(open(EX, encoding="utf-8"))).compute()


class TestMC(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = _city()
        cls.r = sens.mc(cls.c, n=2000, seed=7)

    def test_quantiles_monotone(self):
        q = self.r["q"]
        for a, b in ((5, 10), (10, 25), (25, 50), (50, 75), (75, 90), (90, 95)):
            self.assertLessEqual(q[a], q[b], f"P{a} 应不大于 P{b}")

    def test_probability_bounds(self):
        for _t, v in self.r["p_gt"].items():
            self.assertGreaterEqual(v, 0.0)
            self.assertLessEqual(v, 1.0)
        pg = self.r["p_gt"]
        self.assertGreater(pg[0.15], pg[0.16], "阈值越高概率应越低")
        self.assertGreater(pg[0.16], pg[0.17])

    def test_seed_reproducible(self):
        a = sens.mc(self.c, n=800, seed=11)
        b = sens.mc(self.c, n=800, seed=11)
        self.assertAlmostEqual(a["mean"], b["mean"], places=9)

    def test_assumptions_ordering(self):
        lo = sens.mc(self.c, n=2000, seed=3, mu_inv=1.00, sd_inv=0.05, mu_shift=0.0, sd_shift=0.8)
        hi = sens.mc(self.c, n=2000, seed=3, mu_inv=1.10, sd_inv=0.10, mu_shift=-1.5, sd_shift=1.2)
        self.assertLess(lo["q"][50], self.r["q"][50])
        self.assertLess(self.r["q"][50], hi["q"][50])
        self.assertLess(lo["p_gt"][0.15], hi["p_gt"][0.15])

    def test_interpolation_matches_direct(self):
        """插值直线在均值点附近应与直接计算一致（投资方向近似线性）"""
        lp = self.r["loss_price"]
        direct = sens._unit(self.c, lp, shift=0, inv_scale=1.0)
        r = sens.mc(self.c, n=200, seed=5, mu_inv=1.0, sd_inv=0.0,
                    mu_shift=0.0, sd_shift=0.0, rho=0.0)
        self.assertAlmostEqual(r["mean"], direct, places=4)


if __name__ == "__main__":
    unittest.main()
