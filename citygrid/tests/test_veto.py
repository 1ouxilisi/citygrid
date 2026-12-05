# -*- coding: utf-8 -*-
"""2.32.0 不该花的钱：六笔追加投入的统一结算"""
import json
import os
import unittest

from citygrid import City
from citygrid import veto as V

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(HERE, "examples", "newtown_60km2.json")


class TestVeto(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = City(json.load(open(EX, encoding="utf-8"))).compute()
        cls.it = V.items(cls.c)
        cls.st = V.stats(cls.c)

    def test_count_and_order(self):
        """六条都在，按倍数降序"""
        self.assertEqual(self.it["n"], 6)
        rs = [r["ratio"] for r in self.it["rows"]]
        self.assertEqual(rs, sorted(rs, reverse=True))

    def test_all_over_four(self):
        """没有一条低于 4 倍——不是个别算错，是系统性的"""
        self.assertTrue(self.st["all_over_4"])
        self.assertGreater(self.st["min"], 4.0)

    def test_scale_veto(self):
        """五条的投入已超过全场损失总额，任何产电比都不成立"""
        self.assertGreaterEqual(self.st["over_total"], 5)
        for r in self.it["rows"]:
            if r["over"]:
                self.assertGreater(r["inv"], self.it["base_out"])

    def test_voell_needed(self):
        """要翻本，加权产电比至少得涨到 4 倍以上"""
        self.assertGreater(self.st["voell_min"], 150)
        self.assertGreater(self.st["voell_min"] / self.it["voell"], 4.0)

    def test_total(self):
        """整体投入是收益的 6 倍以上"""
        self.assertGreater(self.st["inv_sum"] / self.st["ben_sum"], 6.0)


if __name__ == "__main__":
    unittest.main()
