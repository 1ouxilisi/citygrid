# -*- coding: utf-8 -*-
"""R19 110kV 站级 N-1 备用率：站数少的小城市才会被这条卡住。"""
import json
import os
import unittest

from citygrid import check as ck
from citygrid.gen import City

HERE = os.path.dirname(os.path.abspath(__file__))
EX = os.path.join(os.path.dirname(HERE), "examples")


def load(name):
    return json.load(open(os.path.join(EX, name), encoding="utf-8"))


def rule(c, rid):
    return {x["id"]: x for x in ck.run(c)}[rid]


class TestR19(unittest.TestCase):
    def test_shanghai_passes(self):
        """上海 43 座 ×3×50：掉一座剩 6,300MVA，对 110kV 层负荷备用率 1.74。"""
        c = City(load("shanghai_shibei.json")).compute()
        self.assertEqual(c.n110, 43)
        self.assertAlmostEqual(c.station_cap110, 150.0)
        self.assertGreater(c.r110_n1s, 1.7)
        self.assertTrue(rule(c, "R19")["ok"])

    def test_town_three_stations_passes(self):
        """县域 3 座 ×2×40：掉一座剩 160MVA，对 132MW 是 1.15，刚够。"""
        c = City(load("town_25km2.json")).compute()
        self.assertEqual(c.n110, 3)
        self.assertAlmostEqual(c.station_cap110, 80.0)
        self.assertGreater(c.r110_n1s, 1.1)
        self.assertLess(c.r110_n1s, 1.2)
        self.assertTrue(rule(c, "R19")["ok"])

    def test_two_stations_fails(self):
        """压到 2 座：掉一座只剩 1 座，带不动本层负荷，备用率 0.58。"""
        cfg = load("town_25km2.json")
        cfg["mw_per_110"] = 200          # n110 = max(2, ceil(132/200)) = 2
        c = City(cfg).compute()
        self.assertEqual(c.n110, 2)
        self.assertAlmostEqual(c.cap110, 160.0)
        self.assertLess(c.r110_n1s, 0.6)
        self.assertFalse(rule(c, "R19")["ok"])


if __name__ == "__main__":
    unittest.main()
