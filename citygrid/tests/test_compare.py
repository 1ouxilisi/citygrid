# -*- coding: utf-8 -*-
"""compare 方案对比测试：2 座 vs 3 座 220kV，投资差须正好 2.2 亿元。"""
import importlib
import json
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_PKG = os.path.basename(_ROOT)
sys.path.insert(0, os.path.dirname(_ROOT))

City = importlib.import_module(_PKG).City
cmp_ = importlib.import_module(_PKG + ".compare")


def _load(name):
    p = os.path.join(_ROOT, "examples", name)
    with open(p, encoding="utf-8") as f:
        return City(json.load(f)).compute()


class TestCompare(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = _load("newtown_60km2.json")
        cls.b = _load("newtown_60km2_220kv3.json")
        cls.rows = cmp_.diff(cls.a, cls.b)
        cls.S = {r["name"]: r for r in cls.rows}

    def test_station_count(self):
        self.assertEqual(self.a.n220, 2)
        self.assertEqual(self.b.n220, 3)
        self.assertEqual(self.S["220kV 站数"]["a"], "2")
        self.assertEqual(self.S["220kV 站数"]["b"], "3")

    def test_ratio_direction(self):
        """2 座 2.26（不足）、3 座 3.38（过剩），两者都偏离但方向相反。"""
        self.assertAlmostEqual(self.a.r220, 2.26, places=2)
        self.assertAlmostEqual(self.b.r220, 3.38, places=2)
        self.assertIn("过高", self.S["220kV 容载比"]["judge"])

    def test_investment_delta(self):
        """多一座站 = 本体 17,000 + 进出线 5,000 = 22,000 万元 = 2.2 亿元。"""
        delta = self.S["静态投资"]["delta"]
        self.assertAlmostEqual(delta, 22000, delta=1)
        self.assertAlmostEqual(delta / 1e4, 2.2, places=2)

    def test_unit_cost_matches_project(self):
        """单位造价必须与全项目口径 9,073 元/kW 一致（A 方案）。"""
        self.assertAlmostEqual(self.a.unit_inv, 9073, delta=1)

    def test_short_circuit_unchanged(self):
        """多一座站不改善本站母线短路水平。"""
        self.assertAlmostEqual(self.a.ik220, self.b.ik220, places=3)
        self.assertAlmostEqual(self.a.ik110, self.b.ik110, places=3)


if __name__ == "__main__":
    unittest.main()
