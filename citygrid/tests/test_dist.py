# -*- coding: utf-8 -*-
"""配网层单元测试（1.9.1）。

基线取《10kV 配电网网格化规划》《中性点接地与无功补偿》《配电自动化与通信》
三册的定稿数值：60km²/319.3MW → 84 回、72MVar、197.3A、R=20Ω、24/180/320、692 套。
改系数若导致这些数漂移，测试先报警，而不是等到文档对不上才发现。

包名不写死（解压后目录可能被改名，如 citygrid-1.9.1 → citygrid 或 cg）。
跑：cd <包所在目录> && python3 -m unittest discover -s <包名>/tests -v
"""
import importlib
import json
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)                 # 包根目录
_PKG = os.path.basename(_ROOT)                 # 包名，随目录改名
sys.path.insert(0, os.path.dirname(_ROOT))

_pkg = importlib.import_module(_PKG)
_dist = importlib.import_module(_PKG + ".dist")
_check = importlib.import_module(_PKG + ".check")
City = _pkg.City
feeders = _dist.feeders
reactive = _dist.reactive
cap_current = _dist.cap_current
grounding = _dist.grounding
terminals = _dist.terminals
plan = _dist.plan

CFG = os.path.join(_ROOT, "examples", "newtown_60km2.json")


class TestFeeders(unittest.TestCase):
    def test_groups(self):
        """馈线组：84 回 / 2.625 = 32 组；环网率 85% → 71 环网 + 13 放射。"""
        d = _dist.plan(319.3, 60)
        self.assertEqual(d["group_n"], 32)
        self.assertEqual(d["ring_feeder_n"], 71)
        self.assertEqual(d["radial_feeder_n"], 13)
        self.assertAlmostEqual(d["feeder_per_group"], 2.625, places=3)

    def test_newtown(self):
        n, per = feeders(319.3)
        self.assertEqual(n, 84, "84.03 回应取 84，不是 85")
        self.assertAlmostEqual(per, 3.80, places=2)

    def test_small_load_keeps_one(self):
        self.assertEqual(feeders(1.0)[0], 1)

    def test_scales_linearly(self):
        self.assertEqual(feeders(760)[0], 200)


class TestReactive(unittest.TestCase):
    def test_newtown(self):
        q, need, groups = reactive(319.3)
        self.assertEqual(q, 72.0, "67.4 应上取到 6 的倍数 72")
        self.assertEqual(groups, 12)
        self.assertAlmostEqual(need, 67.38, places=1)


class TestCapCurrent(unittest.TestCase):
    def test_newtown(self):
        # 50 回电缆×3.2km、34 回架空×4.0km，加站内 10%
        self.assertAlmostEqual(cap_current(160, 136), 197.34, places=1)

    def test_cable_dominates(self):
        self.assertGreater(cap_current(100, 0), cap_current(0, 100) * 40)


class TestGrounding(unittest.TestCase):
    def test_newtown_is_low_resistance(self):
        g = grounding(197.3)
        self.assertEqual(g["mode"], "小电阻")
        self.assertAlmostEqual(g["r_ohm"], 20.05, places=1)
        self.assertEqual(g["i_fault_a"], 288.0)

    def test_thresholds(self):
        self.assertEqual(grounding(5)["mode"], "不接地")
        self.assertEqual(grounding(60)["mode"], "消弧线圈")
        self.assertEqual(grounding(151)["mode"], "小电阻")


class TestTerminals(unittest.TestCase):
    def test_counts(self):
        t = terminals(24, 180, 84, 320)
        self.assertEqual((t["dtu"], t["ftu"], t["ttu"], t["total"]),
                         (204, 168, 320, 692))


class TestPlan(unittest.TestCase):
    def test_matches_three_docs(self):
        d = plan(319.3, 60)
        self.assertEqual(d["feeder_n"], 84)
        self.assertEqual(d["reactive_mvar"], 72.0)
        self.assertAlmostEqual(d["ic_a"], 197.3, places=1)
        self.assertEqual(d["open_n"], 24)
        self.assertEqual(d["ring_n"], 180)
        self.assertEqual(d["xfmr_n"], 320)
        self.assertEqual(d["terminals"]["total"], 692)

    def test_extremes_do_not_crash(self):
        for mw in (0.5, 5, 10, 100, 1000, 6400):
            d = plan(mw, 20)
            self.assertGreaterEqual(d["feeder_n"], 1)
            self.assertGreaterEqual(d["open_n"], 1)
            self.assertGreaterEqual(d["terminals"]["total"], 1)

    def test_more_load_more_feeders(self):
        self.assertLess(plan(200, 40)["feeder_n"], plan(400, 40)["feeder_n"])


class TestCityIntegration(unittest.TestCase):
    def setUp(self):
        with open(CFG, encoding="utf-8") as f:
            self.c = City(json.load(f))
        self.c.compute()

    def test_layer_attributes(self):
        self.assertEqual(self.c.feeder_n, 84)
        self.assertEqual(self.c.open_n, 24)
        self.assertEqual(self.c.ring_n, 180)
        self.assertEqual(self.c.term_total, 692)
        self.assertEqual(self.c.ground_mode, "小电阻")
        self.assertAlmostEqual(self.c.feeder_rate, 0.548, places=2)
        self.assertAlmostEqual(self.c.open_per_feeder, 3.5, places=2)

    def test_rules_r16_r17_pass(self):
        s = _check.summary(_check.run(self.c))
        bad_ids = {b["id"] for b in s["bad"]}
        self.assertNotIn("R16", bad_ids, "单回负载率应在 50%~60%")
        self.assertNotIn("R17", bad_ids, "每所带线应在 2.5~4.5 回")


if __name__ == "__main__":
    unittest.main()
