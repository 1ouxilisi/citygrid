# -*- coding: utf-8 -*-
"""2.40.0 35kV 层能否补容载比"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from citygrid import City          # noqa: E402
from citygrid import split35 as S  # noqa: E402

EX = os.path.join(os.path.dirname(HERE), "examples")


def _city(name):
    with open(os.path.join(EX, name), encoding="utf-8") as f:
        return City(json.load(f)).compute()


class TestSplit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = _city("shanghai_shibei.json")

    def test_all_110_is_max(self):
        """掺 35kV 站，总容量必然下降"""
        s = S.split_rows(self.b)
        caps = [r["cap"] for r in s["rows"]]
        self.assertEqual(caps[-1], max(caps))
        self.assertAlmostEqual(caps[-1], 6450.0, places=6)

    def test_short_gap(self):
        """43 座全 110kV 仍差 70MVA"""
        s = S.split_rows(self.b)
        self.assertAlmostEqual(s["need"] - 6450.0, 69.7, delta=1.0)

    def test_mix_lower(self):
        """任一种含 35kV 的拆分都低于 6,450"""
        for r in S.split_rows(self.b)["rows"][:-1]:
            self.assertLess(r["cap"], 6450.0)


class TestRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = _city("newtown_60km2.json")
        cls.b = _city("shanghai_shibei.json")

    def test_shanghai_two_35(self):
        """上海缺 70MVA，一座 35kV 站（63MVA）不够，必须两座"""
        r = S.routes(self.b)
        self.assertEqual(r["add35"]["n"], 2)
        self.assertEqual(r["add110"]["n"], 1)

    def test_shanghai_rank(self):
        """上海：升主变 < 加 110kV < 加 35kV"""
        r = S.routes(self.b)
        self.assertLess(r["up"]["cost_high"], r["add110"]["cost"])
        self.assertLess(r["add110"]["cost"], r["add35"]["cost"])

    def test_newtown_rank(self):
        """新城：升主变 < 加 35kV < 加 110kV"""
        r = S.routes(self.a)
        self.assertLess(r["up"]["cost_high"], r["add35"]["cost"])
        self.assertLess(r["add35"]["cost"], r["add110"]["cost"])

    def test_saving(self):
        """上海升主变比加 110kV 站省 5,000 万以上"""
        r = S.routes(self.b)
        self.assertGreater(r["save_vs_110"], 5000.0)
        self.assertGreater(r["save_vs_35"], 7000.0)

    def test_cost_per_mva(self):
        """35kV 站单位造价高于 110kV 站"""
        c35 = S.C35 / (S.N35_PER * S.M35)
        self.b.st_cost_110
        c110 = self.b.st_cost_110 / (3 * 50.0)
        self.assertGreater(c35, c110)


if __name__ == "__main__":
    unittest.main()
