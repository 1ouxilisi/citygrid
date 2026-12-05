# -*- coding: utf-8 -*-
"""2.41.0 G-05 定值参数化测试"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from citygrid.gen import City                    # noqa: E402
from citygrid import prot                        # noqa: E402

EX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples")


def _city(name):
    with open(os.path.join(EX, name), encoding="utf-8") as f:
        return City(json.load(f)).compute()


class TestIe(unittest.TestCase):
    def test_240mva_220kv(self):
        # 240MVA / (√3×230kV) = 602.5A
        self.assertAlmostEqual(prot.ie(240, prot.U220), 602.5, delta=0.2)

    def test_50mva_110kv(self):
        self.assertAlmostEqual(prot.ie(50, prot.U110), 251.0, delta=0.3)

    def test_150mva_10kv(self):
        # 3×50MVA 并联
        self.assertAlmostEqual(prot.ie(150, prot.U10), 8248.0, delta=2.0)


class TestCT(unittest.TestCase):
    def test_ratio_above_1p2(self):
        # Ie=602.5 → 需 723 → 标准档 750
        self.assertEqual(prot.ct_ratio(602.5), 750)

    def test_ratio_exact(self):
        self.assertEqual(prot.ct_ratio(500.0), 600)

    def test_ratio_small(self):
        self.assertEqual(prot.ct_ratio(50.0), 100)


class TestTableNewtown(unittest.TestCase):
    """新城 180MVA 主变：参数化后应与原硬编码 135.6A / 2711A 一致"""

    @classmethod
    def setUpClass(cls):
        cls.t = prot.table(_city("newtown_60km2.json"))

    def test_diff(self):
        self.assertAlmostEqual(self.t["rows"][0]["primary"], 135.6, delta=0.2)

    def test_quick(self):
        self.assertEqual(self.t["rows"][1]["primary"], 2711)

    def test_secondary_is_primary_over_ct(self):
        for r in self.t["rows"]:
            self.assertAlmostEqual(r["secondary"], r["primary"] / r["ct"], places=6)


class TestTableShanghai(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = prot.table(_city("shanghai_shibei.json"))

    def test_ie220(self):
        self.assertAlmostEqual(self.t["ie"]["220"], 602.5, delta=0.3)

    def test_diff_bigger_than_newtown(self):
        # 240MVA 差动定值必须大于新城 180MVA 的 135.6A
        self.assertGreater(self.t["rows"][0]["primary"], 150)

    def test_110_side_overcurrent(self):
        # 1.3 × 1204.9 = 1566A
        self.assertAlmostEqual(self.t["rows"][2]["primary"], 1566, delta=3)

    def test_feeder_quick(self):
        # 6.0MW 单回 → Ie=330A → 4Ie=1320A
        self.assertAlmostEqual(self.t["rows"][6]["primary"], 1320, delta=3)

    def test_nine_rows(self):
        self.assertEqual(len(self.t["rows"]), 9)


class TestCheck(unittest.TestCase):
    def test_sensitivity_ok(self):
        for name in ("newtown_60km2.json", "shanghai_shibei.json"):
            r = prot.check(_city(name))
            self.assertTrue(r["ok"], name)
            self.assertGreater(r["ratio"], 5)


if __name__ == "__main__":
    unittest.main()
