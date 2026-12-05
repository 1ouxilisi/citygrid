# -*- coding: utf-8 -*-
"""2.26.0 电价本地化：真实价目、逐时加权、峰谷比收窄"""
import json
import os
import unittest

from citygrid import City
from citygrid import tariff

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(HERE, "examples", "newtown_60km2.json")


class TestSchedule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = City(json.load(open(EX, encoding="utf-8"))).compute()
        cls.yn = tariff.schedule("yn_2026_03")
        cls.bs = tariff.schedule("bs_2026_10")
        cls.sc = tariff.schedule("schematic")

    def test_nominal_three_one_but_effective_narrower(self):
        for s in (self.yn, self.bs):
            self.assertAlmostEqual(s["ratio_nominal"], 3.0, places=6)
            self.assertLess(tariff.effective_ratio(s), 2.0,
                            "输配与基金不浮动，实际峰谷比应明显窄于 3:1")
        self.assertGreater(tariff.effective_ratio(self.yn), tariff.effective_ratio(self.bs),
                           "基准价越低，固定部分占比越大，峰谷比越窄")

    def test_hour_tiers_are_eight_each(self):
        from collections import Counter
        cnt = Counter(tariff.HOUR_TIER_YN)
        self.assertEqual(len(tariff.HOUR_TIER_YN), 24)
        for k in ("peak", "flat", "valley"):
            self.assertEqual(cnt[k], 8, f"{k} 时段应为 8 小时")
        te = tariff.tier_energy(self.yn)
        for k in te:
            self.assertEqual(te[k]["hours"], 8)

    def test_loss_price_above_flat(self):
        for s in (self.yn, self.bs, self.sc):
            lp = tariff.hourly_loss_price(s)
            self.assertGreater(lp, s["flat"], "损耗往峰堆，加权电价应高于平价")
            self.assertLess(lp, s["peak"])

    def test_loss_concentrated_in_peak(self):
        te = tariff.tier_energy(self.yn)
        self.assertGreater(te["peak"]["loss_pct"], te["peak"]["energy_pct"],
                           "峰段承担的损耗占比应高于其电量占比")
        self.assertLess(te["valley"]["loss_pct"], te["valley"]["energy_pct"])

    def test_real_tariff_lowers_unit_cost(self):
        r = tariff.compare_schedules(self.c)
        rows = {x["key"]: x for x in r["rows"]}
        self.assertLess(rows["yn_2026_03"]["unit_cost"], rows["schematic"]["unit_cost"])
        self.assertLess(rows["bs_2026_10"]["unit_cost"], rows["yn_2026_03"]["unit_cost"])
        self.assertGreater(rows["yn_2026_03"]["uplift"], 0.0)
        self.assertLess(rows["yn_2026_03"]["uplift"], rows["schematic"]["uplift"],
                        "真实浮动规则下溢价应小于几何构造")


if __name__ == "__main__":
    unittest.main()
