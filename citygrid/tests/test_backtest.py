# -*- coding: utf-8 -*-
"""2.27.0 超支口径辨析：三套分布、链条自洽、重算"""
import json
import os
import unittest

from citygrid import City
from citygrid import backtest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(HERE, "examples", "newtown_60km2.json")


class TestBacktest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = City(json.load(open(EX, encoding="utf-8"))).compute()

    def test_three_bases_ordered(self):
        r = backtest.compare(self.c)
        rows = {x["key"]: x for x in r["rows"]}
        self.assertLess(rows["final"]["mean_s"], 1.0, "业主口径应为节余")
        self.assertGreater(rows["bid"]["mean_s"], 1.2, "承包口径应明显超支")
        self.assertLess(rows["final"]["p50"], rows["est"]["p50"])
        self.assertLess(rows["est"]["p50"], rows["bid"]["p50"])

    def test_chain_consistency(self):
        """概算 100 → 合同 68（低价中标）→ 结算超 30.58% ≈ 89，与业主口径节余 11% 相符"""
        disc = 0.68
        settle = disc * (1 + 0.3058)
        self.assertAlmostEqual(settle, backtest.BASES["final"]["mean"], delta=0.03,
                               msg="合同下浮 + 结算超额 应能回到决算/概算的节余水平")

    def test_probability_bounds(self):
        r = backtest.compare(self.c)
        for x in r["rows"]:
            self.assertGreaterEqual(x["p_gt15"], 0.0)
            self.assertLessEqual(x["p_gt15"], 1.0)
            self.assertLess(x["p10"], x["p50"])
            self.assertLess(x["p50"], x["p90"])

    def test_seed_reproducible(self):
        a = backtest.mc(self.c, "bid", n=800, seed=9)
        b = backtest.mc(self.c, "bid", n=800, seed=9)
        self.assertAlmostEqual(a["mean"], b["mean"], places=9)

    def test_linear_fit_exact(self):
        """度电成本对投资系数应严格线性，外推到 2 倍仍线性"""
        import numpy as np
        from citygrid import tariff, sens
        lp = tariff.hourly_loss_price(tariff.schedule("yn_2026_03"))
        ys = [sens._unit(self.c, lp, inv_scale=s) for s in (0.8, 1.0, 1.3, 1.6, 2.0)]
        k, b = np.polyfit((0.8, 1.0, 1.3, 1.6, 2.0), ys, 1)
        for s, y in zip((0.8, 1.0, 1.3, 1.6, 2.0), ys):
            self.assertAlmostEqual(k * s + b, y, places=6)


if __name__ == "__main__":
    unittest.main()
