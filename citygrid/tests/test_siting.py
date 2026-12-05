# -*- coding: utf-8 -*-
"""2.31.0 站址：2 座 220kV 是不是几何唯一解"""
import json
import math
import os
import unittest

from citygrid import City
from citygrid import siting as S

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(HERE, "examples", "newtown_60km2.json")


class TestSiting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = City(json.load(open(EX, encoding="utf-8"))).compute()
        cls.cov = S.coverage(cls.c)
        cls.cov8 = S.coverage(cls.c, h=8.0)

    def test_no_site_in_narrow_box(self):
        """12×5 的规划区里，没有任何点满足 5km 站距"""
        self.assertEqual(self.cov["n"], 0)
        self.assertLess(self.cov["max_min_dist"], S.R_MIN)

    def test_gap(self):
        """两座站间距约 5.4km，本身刚过 5km"""
        self.assertAlmostEqual(self.cov["gap"], 5.40, places=1)
        self.assertGreater(self.cov["gap"], S.R_MIN)

    def test_eight_km_only_corners(self):
        """放到 12×8，能满足 5km 的只有四角，且对供电距离零改善"""
        self.assertGreater(self.cov8["n"], 0)
        self.assertLess(self.cov8["area_km2"], 2.0)
        r = [x for x in S.tradeoff(self.c, (5.0,), 8.0)][0]
        self.assertLess(r["gain"] or 0, 0.01)

    def test_relax_needed(self):
        """要真正改善供电距离，站距得放宽到 3.0km 以下"""
        tq = S.tradeoff(self.c)
        real = [r for r in tq if (r["gain"] or 0) > 0.01]
        self.assertTrue(real)
        self.assertLessEqual(real[0]["r_min"], 3.0)
        self.assertGreater(real[0]["gain"], 0.10)

    def test_third_station_not_worth(self):
        """第 3 座即使放宽到 3km 塞进去，线损收益也只有投资的五分之一"""
        s = S.summary(self.c)
        e = s["eff"]
        self.assertIsNotNone(e)
        self.assertGreater(e["ratio"], 4.0)
        self.assertLess(e["pv"], e["inv"] / 4.0)


if __name__ == "__main__":
    unittest.main()
