# -*- coding: utf-8 -*-
"""distfig 冒烟测试：一张图能画出来、文件不空、格数与分区符合 5/6/4。"""
import importlib
import json
import os
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_PKG = os.path.basename(_ROOT)
sys.path.insert(0, os.path.dirname(_ROOT))

City = importlib.import_module(_PKG).City
distfig = importlib.import_module(_PKG + ".distfig")


class TestDistFig(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        here = os.path.dirname(os.path.abspath(__file__))
        cfg = os.path.join(here, "..", "examples", "newtown_60km2.json")
        with open(cfg, encoding="utf-8") as f:
            cls.city = City(json.load(f)).compute()

    def test_plan_grid_counts(self):
        g, cols, rows = distfig.plan_grid(self.city)
        self.assertEqual(len(g), 15)
        self.assertEqual((cols, rows), (5, 3))
        cnt = {"A": 0, "B": 0, "C": 0}
        for c in g:
            cnt[c[1]] += 1
        self.assertEqual(cnt["A"], 5)
        self.assertEqual(cnt["B"], 6)
        self.assertEqual(cnt["C"], 4)

    def test_plan_grid_matches_city(self):
        g, _c, _r = distfig.plan_grid(self.city)
        self.assertEqual(sum(c[3] for c in g), self.city.feeder_n)
        self.assertEqual(sum(c[4] for c in g), self.city.open_n)
        self.assertEqual(sum(c[5] for c in g), self.city.group_n, "馈线组合计应等于 City.group_n")
        self.assertAlmostEqual(sum(c[2] for c in g), self.city.load, delta=1.0)

    def test_group_and_ring(self):
        """84 回 → 32 组（每组 2.625 回）、环网 71 回 + 放射 13 回。"""
        self.assertEqual(self.city.group_n, 32)
        self.assertEqual(self.city.ring_feeder_n, 71)
        self.assertEqual(self.city.radial_feeder_n, 13)
        self.assertAlmostEqual(self.city.feeder_per_group, 2.625, places=3)

    def test_draw_writes_pdf(self):
        fd, path = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        try:
            self.city.dist_figure(path)
            self.assertGreater(os.path.getsize(path), 20000)
        finally:
            os.path.exists(path) and os.remove(path)


if __name__ == "__main__":
    unittest.main()
