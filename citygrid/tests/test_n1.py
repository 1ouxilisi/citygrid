# -*- coding: utf-8 -*-
"""N-1 转带校验测试。2.9.0 新增。"""
import json
import os
import unittest

from citygrid import City, n1

EX = os.path.join(os.path.dirname(__file__), "..", "examples")


def load(name):
    with open(os.path.join(EX, name), encoding="utf-8") as f:
        return City(json.load(f)).compute()


class TestN1(unittest.TestCase):
    def test_newtown_all_pass(self):
        c = load("newtown_60km2.json")
        res = n1.check(c)
        for lvl in ("220", "110"):
            self.assertTrue(res[lvl]["tr"]["ok"], lvl)
            self.assertTrue(res[lvl]["station"]["ok"], lvl)
        self.assertIn("均可转带", n1.summary(c))

    def test_n110_override(self):
        """6 座 vs 7 座：6 座主变 N-1 进过载区（112%）、站 N-1 也收紧（67% vs 56%），
        但都还在 1.3 倍以内。减一座省 5,000 万，代价是 N-1 裕度变薄——不是白省的。"""
        c = load("newtown_60km2.json")
        r6 = n1.check(c, n110=6)["110"]
        r7 = n1.check(c, n110=7)["110"]
        self.assertTrue(r6["tr"]["ok"])
        self.assertGreater(r6["tr"]["rate"], 1.0)
        self.assertLessEqual(r6["tr"]["rate"], n1.OVERLOAD)
        self.assertGreater(r6["station"]["rate"], r7["station"]["rate"])
        self.assertTrue(r6["station"]["ok"])

    def test_shanghai_110_tr_fail(self):
        """超大城市 110kV 单站负荷 79MVA，主变失一台剩 50MVA → 转带不足。"""
        c = load("shanghai_core_120km2.json")
        tr = n1.check(c)["110"]["tr"]
        self.assertFalse(tr["ok"])
        self.assertGreater(tr["gap"], 0)

    def test_table_shape(self):
        c = load("newtown_60km2.json")
        rows = n1.table(c)
        self.assertEqual(len(rows), 5)   # 2.10.0 起多一行通道
        for r in rows:
            self.assertEqual(len(r), 7)
        self.assertEqual(rows[0][0], "220kV")
        self.assertEqual(rows[-1][0], "110kV")


if __name__ == "__main__":
    unittest.main()


class TestChannel(unittest.TestCase):
    """2.10.0：通道层——容量够不代表线送得过去。"""

    def test_newtown_channel(self):
        from citygrid import n1
        c = load("newtown_60km2.json")
        ch = n1.channel(c)
        self.assertTrue(ch["ok"])
        self.assertAlmostEqual(ch["per_station"], 71 / 7, places=1)
        self.assertLess(ch["rate"], 1.0)

    def test_six_station_channel(self):
        """6 座：可用回数多（12 回/站），但每站负荷也重，比率仍约 91%。"""
        from citygrid import n1
        c = load("newtown_60km2.json")
        ch = n1.channel(c, n110=6)
        self.assertTrue(ch["ok"])
        self.assertGreater(ch["per_station"], n1.channel(c)["per_station"])

    def test_table_has_channel_row(self):
        from citygrid import n1
        c = load("newtown_60km2.json")
        rows = n1.table(c)
        self.assertEqual(len(rows), 5)
        self.assertIn("通道", rows[-1][1])
