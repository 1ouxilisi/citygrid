# -*- coding: utf-8 -*-
"""损耗电价分时修正测试（2.21.0）"""
import json
import os
import unittest

from citygrid import City
from citygrid import lcc
from citygrid import tariff

HERE = os.path.dirname(os.path.abspath(__file__))
EX = os.path.join(os.path.dirname(HERE), "examples")


def city():
    with open(os.path.join(EX, "newtown_60km2.json"), encoding="utf-8") as f:
        return City(json.load(f)).compute()


class TestTariff(unittest.TestCase):
    def setUp(self):
        self.c = city()

    def test_no_spread_equals_flat(self):
        """峰谷比 1:1 时加权电价就等于平价，修正量为零"""
        self.assertAlmostEqual(tariff.loss_price(0.60, 1.0), 0.60, places=9)
        r = tariff.run_profile(self.c, ratio=1.0)
        b = lcc.run_profile(self.c, price=0.60)
        self.assertAlmostEqual(r["lcc"], b["lcc"], places=4)

    def test_uplift_positive_and_monotonic(self):
        """峰谷价差越大，损耗加权电价越高"""
        vals = [tariff.loss_price(0.60, x) for x in (1.0, 2.0, 3.0, 4.0)]
        self.assertEqual(vals, sorted(vals))
        self.assertGreater(vals[-1], vals[0])

    def test_loss_share_peak_dominates(self):
        """峰时损耗占比高于其时长占比（1/3），谷时低于 1/3"""
        s = {k: tariff.SHAPE[k] ** 2 * tariff.HOURS[k] for k in tariff.PERIODS}
        tot = sum(s.values())
        self.assertGreater(s["peak"] / tot, 0.5)
        self.assertLess(s["valley"] / tot, 0.15)

    def test_lcc_uplift(self):
        """新城 3:1 下 LCC 增加约 1.97 亿、度电 +0.0066"""
        b = lcc.run_profile(self.c, price=0.60)
        r = tariff.run_profile(self.c, ratio=3.0)
        self.assertAlmostEqual(r["uplift"], 0.366, delta=0.01)
        self.assertAlmostEqual(r["lcc"] - b["lcc"], 19696, delta=60)
        self.assertAlmostEqual(r["unit_cost"] - b["unit_cost"], 0.0066, delta=0.0002)

    def test_compare_shape(self):
        """扫描四档峰谷比，全部高于基准，且 1:1 与基准相等"""
        r = tariff.compare(self.c)
        self.assertEqual(len(r["rows"]), 4)
        self.assertAlmostEqual(r["rows"][0]["d_lcc"], 0.0, places=4)
        for x in r["rows"][1:]:
            self.assertGreater(x["d_lcc"], 0)


if __name__ == "__main__":
    unittest.main()
