# -*- coding: utf-8 -*-
"""2.36.0 改一座站要过八道关"""
import json
import os
import unittest

from citygrid import City
from citygrid import gates as G

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(HERE, "examples", "newtown_60km2.json")


class TestGates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = City(json.load(open(EX, encoding="utf-8"))).compute()
        cls.s = G.summary(cls.c)
        cls.m = {r["k"]: r for r in cls.s["rows"]}

    def test_eight(self):
        """八道关都在，编号连续"""
        self.assertEqual(len(self.s["rows"]), 8)
        self.assertEqual([r["k"] for r in self.s["rows"]], list(range(1, 9)))

    def test_all_pass_after(self):
        """处理完之后八关全部通过"""
        self.assertEqual(self.s["pass"], 8)
        self.assertTrue(all(r["ok1"] for r in self.s["rows"]))

    def test_three_actions(self):
        """需要动手的是三关：容载比、短路、保护定值"""
        need = [r["k"] for r in self.s["rows"] if r["tag"] in ("fix", "fixed")]
        self.assertEqual(sorted(need), [1, 2, 8])

    def test_short_over_before(self):
        """改前 24.71 在 25kA 内，改后 30.69 出界，靠柜提级接住"""
        self.assertFalse(self.m[2]["v1"] <= 25)
        self.assertGreater(self.m[2]["v1"], 25)
        self.assertLessEqual(self.m[2]["v1"], 31.5)

    def test_n1_local(self):
        """主变 N-1 是局部指标：该站 96%→76%，站与通道不变"""
        self.assertAlmostEqual(self.m[3]["v0"], .96, delta=.01)
        self.assertAlmostEqual(self.m[3]["v1"], 48.0 / 63, delta=.01)
        self.assertEqual(self.m[4]["v0"], self.m[4]["v1"])
        self.assertEqual(self.m[5]["v0"], self.m[5]["v1"])


if __name__ == "__main__":
    unittest.main()
