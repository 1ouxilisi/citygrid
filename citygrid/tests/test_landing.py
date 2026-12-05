# -*- coding: utf-8 -*-
"""2.35.0 混配站型的落地校核：短路这一关"""
import json
import os
import unittest

from citygrid import City
from citygrid import landing as L

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(HERE, "examples", "newtown_60km2.json")


class TestLanding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = City(json.load(open(EX, encoding="utf-8"))).compute()
        cls.s = L.summary(cls.c)

    def test_ik_50(self):
        """2×50 单台运行时 10kV 母线 24.7kA，与模型 24.65 吻合"""
        self.assertAlmostEqual(L.ik(50.0), 24.71, delta=0.1)
        self.assertAlmostEqual(self.s["up"]["before"], 24.71, delta=0.1)

    def test_ik_63(self):
        """升 2×63 后 30.7kA，涨 24%"""
        self.assertAlmostEqual(self.s["up"]["after"], 30.69, delta=0.1)
        self.assertGreater(self.s["up"]["rise_pct"], 20)

    def test_cabinet(self):
        """25kA 柜装不下，得提 31.5kA"""
        self.assertEqual(L.cabinet(24.71), 25.0)
        self.assertEqual(L.cabinet(30.69), 31.5)
        self.assertTrue(self.s["up"]["over25"])

    def test_extra(self):
        """16 面柜提级 +48 万"""
        self.assertEqual(self.s["up"]["extra"], 48.0)

    def test_still_cheaper(self):
        """总结算仍比第 7 座省 7,000 万以上"""
        self.assertLess(self.s["total_high"], 1100)
        self.assertGreater(self.s["save_vs_7"], 7000)


if __name__ == "__main__":
    unittest.main()
