# -*- coding: utf-8 -*-
"""2.38.0 换城市实测：通用性断言

这一版不是在验证一座城，是在验证「换一座城还成立」。
测试因此分成三类：
  1 反推参数是否自洽（43 座与 share_110 互为印证）
  2 两城的结构性结论是否同构（容载比都差 0.02、追加投入都不划算）
  3 移植后新城算例是否一点没动（回归）
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from citygrid import City                      # noqa: E402
from citygrid import shcompare as S            # noqa: E402
from citygrid import mixst, zrel, gates        # noqa: E402

EX = os.path.join(os.path.dirname(HERE), "examples")


def _city(name):
    with open(os.path.join(EX, name), encoding="utf-8") as f:
        return City(json.load(f)).compute()


class TestReverse(unittest.TestCase):
    """上海算例的三个参数是反推的，反推结果必须与真实座数一致"""

    @classmethod
    def setUpClass(cls):
        cls.b = _city("shanghai_shibei.json")

    def test_load_matches_peak(self):
        """密度法负荷与真实峰值 5,706MW 的偏差小于 1%"""
        self.assertLess(abs(self.b.load / 5706.0 - 1), 0.01)
        self.assertGreater(self.b.load, 5600)

    def test_station_count_43(self):
        """反推的每站供荷 79.8MW 让座数正好落在 43，与公开数据一致"""
        self.assertEqual(self.b.n110, 43)

    def test_share110(self):
        """220kV 直降占比大，110kV 只承担六成负荷"""
        self.assertAlmostEqual(self.b.share110, 0.60, places=6)
        self.assertAlmostEqual(self.b.load110 / self.b.load, 0.60, places=6)

    def test_three_winding(self):
        """单站 3×50=150MVA，不是新城的 2×50"""
        self.assertEqual(self.b.n110_built, 43)
        self.assertAlmostEqual(self.b.cap110 / self.b.n110, 150.0, places=6)


class TestSameShape(unittest.TestCase):
    """两个城市的结构性结论同构"""

    @classmethod
    def setUpClass(cls):
        cls.a = _city("newtown_60km2.json")
        cls.b = _city("shanghai_shibei.json")
        cls.c = S.compare(cls.a, cls.b)

    def test_both_under_limit(self):
        """容载比都差 0.02 到 1.9 下限"""
        ra, rb = self.c["newtown"]["mixst"]["base_r"], self.c["shanghai"]["mixst"]["base_r"]
        for r in (ra, rb):
            self.assertLess(r, 1.9)
            self.assertGreater(1.9 - r, 0.01)
            self.assertLess(1.9 - r, 0.03)

    def test_both_one_or_two_upgrades(self):
        """解法都是升一两座到 63MVA 单台"""
        ma, mb = self.c["newtown"]["mixst"], self.c["shanghai"]["mixst"]
        self.assertEqual(ma["best"]["up"] / 2, 63.0)
        self.assertEqual(mb["best"]["up"] / 3, 63.0)
        self.assertIn(mb["best"]["k"], (1, 2))

    def test_short_circuit_both_over(self):
        """短路升档后都越过 25kA 柜"""
        self.assertGreater(self.c["newtown"]["landing"]["up"]["after"], 25.0)
        self.assertGreater(self.c["shanghai"]["landing"]["up"]["after"], 25.0)

    def test_veto_all_over_one(self):
        """六笔追加投入在两个城市都不划算"""
        for key in ("newtown", "shanghai"):
            for r in S.ratios(self.c[key]["veto"]):
                self.assertGreater(r["ratio"], 1.0)

    def test_ratio_thinner_in_big_city(self):
        """规模越大倍数越薄：上海上限低于新城上限"""
        self.assertLess(S.ratios(self.c["shanghai"]["veto"])[0]["ratio"],
                        S.ratios(self.c["newtown"]["veto"])[0]["ratio"])

    def test_load_ratio(self):
        """负荷差 17.9 倍，表里如实写"""
        self.assertAlmostEqual(S.verdict(self.c)["load_x"], 17.9, places=1)


class TestPortability(unittest.TestCase):
    """移植没有伤及本体，且新增开关有效"""

    @classmethod
    def setUpClass(cls):
        cls.a = _city("newtown_60km2.json")
        cls.b = _city("shanghai_shibei.json")

    def test_newtown_untouched(self):
        """新城本期 6 座、r=1.879、方案 626MVA 全部不变"""
        m = mixst.summary(self.a)
        self.assertEqual(m["n"], 6)
        self.assertAlmostEqual(m["base_r"], 1.8793, places=3)
        self.assertAlmostEqual(m["best"]["tot"], 626.0, places=6)
        self.assertAlmostEqual(m["save_vs_7"], 7064.0, delta=1.0)

    def test_up_only(self):
        """存量城区只能提档，不出现「取消自动化」"""
        rows = zrel.best(self.b)
        for r in rows:
            self.assertGreaterEqual(r["pick"]["d_inv"], 0.0)

    def test_scale_investment(self):
        """可靠性改造投资随站数缩放：43 座是新城的 7 倍以上"""
        self.assertGreater(zrel._scale(self.b), 7.0)
        self.assertAlmostEqual(zrel._scale(self.a), 1.0, places=6)

    def test_gates_change_text(self):
        """八关的变更描述跟着算例走"""
        ga, gb = gates.run(self.a), gates.run(self.b)
        self.assertIn("2×50", ga["change"])
        self.assertIn("3×50", gb["change"])
        self.assertIn("3×63", gb["change"])

    def test_gates_pass(self):
        """上海八关七过一不过，不过的是短路"""
        g = gates.summary(self.b)
        self.assertEqual(g["pass"], 7)
        bad = [r["k"] for r in g["rows"] if not r["ok1"]]
        self.assertEqual(bad, [2])


if __name__ == "__main__":
    unittest.main()
