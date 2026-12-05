# -*- coding: utf-8 -*-
"""投资×达产联合网格测试（2.23.0）"""
import json
import os
import unittest

from citygrid import City
from citygrid import sens

HERE = os.path.dirname(os.path.abspath(__file__))
EX = os.path.join(os.path.dirname(HERE), "examples")


def city():
    with open(os.path.join(EX, "newtown_60km2.json"), encoding="utf-8") as f:
        return City(json.load(f)).compute()


class TestGrid(unittest.TestCase):
    def setUp(self):
        self.g = sens.grid(city())

    def test_shape_and_center(self):
        """5×5 网格，中心就是基准"""
        self.assertEqual(len(self.g["mat"]), 5)
        self.assertEqual(len(self.g["mat"][0]), 5)
        self.assertAlmostEqual(self.g["mat"][2][2], self.g["base"], places=9)

    def test_extremes(self):
        """最好在 -10% 且提前 2 年，最坏在 +10% 且推后 2 年"""
        self.assertEqual(tuple(self.g["best_at"]), (0.90, 2))
        self.assertEqual(tuple(self.g["worst_at"]), (1.10, -2))
        self.assertAlmostEqual(self.g["best"], 0.1246, delta=0.0001)
        self.assertAlmostEqual(self.g["worst"], 0.1687, delta=0.0001)

    def test_diagonal(self):
        """对角线即同向恶化路径，从最好走到最坏"""
        d = self.g["diag"]
        self.assertEqual(d, sorted(d))
        self.assertAlmostEqual(d[0], self.g["best"], places=9)
        self.assertAlmostEqual(d[-1], self.g["worst"], places=9)

    def test_marginals_monotonic(self):
        """只动投资、只动工期两条边都单调"""
        self.assertEqual(self.g["inv_only"], sorted(self.g["inv_only"]))
        self.assertEqual(self.g["shift_only"], sorted(self.g["shift_only"]))

    def test_superposition(self):
        """两项偏移近似可加：单独之和与联合值差不到 1.5 个百分点"""
        b = self.g["base"]
        a = (self.g["inv_only"][-1] / b - 1) * 100
        c = (self.g["shift_only"][-1] / b - 1) * 100
        both = (self.g["worst"] / b - 1) * 100
        self.assertLess(abs(both - (a + c)), 1.5)


if __name__ == "__main__":
    unittest.main()
