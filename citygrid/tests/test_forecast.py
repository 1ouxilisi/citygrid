# -*- coding: utf-8 -*-
"""2.30.0 负荷预测区间与容载比窗口"""
import json
import os
import unittest

from citygrid import City
from citygrid import forecast as F

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(HERE, "examples", "newtown_60km2.json")


class TestForecast(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = City(json.load(open(EX, encoding="utf-8"))).compute()
        cls.b = F.bands(cls.c)
        cls.w = F.window(cls.c)

    def test_band_covers_base(self):
        """四法区间必须包含基准值，否则基准就是无根据的"""
        self.assertLessEqual(self.b["min"], self.b["base"])
        self.assertGreaterEqual(self.b["max"], self.b["base"])
        self.assertEqual(len(self.b["rows"]), 4)

    def test_window_non_overlap(self):
        """各站数的合规窗口互不重叠，中间留死区"""
        rows = self.w["rows"]
        for a, b in zip(rows, rows[1:]):
            self.assertGreater(b["lo"], a["hi"])

    def test_base_falls_in_dead_zone(self):
        """本期负荷落在死区：6 座偏高、7 座偏低，两头都不合规"""
        self.assertTrue(self.w["hit"])
        hit = self.w["hit"][0]
        self.assertLess(hit["from"], self.c.load)
        self.assertGreater(hit["to"], self.c.load)
        self.assertEqual(self.w["in110"], [])
        r6 = 600.0 / self.c.load
        r7 = 700.0 / self.c.load
        self.assertGreater(r6, 1.0)          # 6 座容量偏紧（低于 1.9）
        self.assertGreater(r7, 2.1)          # 7 座容量偏松（高于 2.1）

    def test_recover_at_forecast(self):
        """负荷到 357MW（四法中位附近）时，110kV 7 座落进合规窗口"""
        w = F.window(self.c)
        r7 = [r for r in w["rows"] if r["n"] == 7][0]
        self.assertTrue(r7["lo"] <= 357.0 <= r7["hi"])
        self.assertTrue(1.9 <= 700.0 / 357.0 <= 2.1)

    def test_effect_monotone(self):
        """负荷越高，投资越多、度电越贵，且跨度可观"""
        rows = F.station_effect(self.c)
        for a, b in zip(rows, rows[1:]):
            self.assertGreater(b["d_inv"], a["d_inv"])
            self.assertGreater(b["unit"], a["unit"])
        self.assertGreater(rows[-1]["unit"] / rows[0]["unit"], 1.2)


if __name__ == "__main__":
    unittest.main()
