# -*- coding: utf-8 -*-
"""2.29.0 停电时长分布：同一个 SAIDI 下的损失能差几倍"""
import json
import os
import unittest

from citygrid import City
from citygrid import duration as d

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(HERE, "examples", "newtown_60km2.json")


class TestDuration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = City(json.load(open(EX, encoding="utf-8"))).compute()
        cls.s = d.summary(cls.c)

    def test_saidi_all_equal(self):
        """四套分布的 SAIDI 严格都是 52min，比较才有意义"""
        for name, pts in d.PROFILES:
            self.assertAlmostEqual(d.saidi(pts), 52.0, places=6, msg=name)

    def test_linear_collapses(self):
        """把曲线换成线性 f=t/60，四套分布必须给出同一损失——说明差异全由形状产生"""
        r = d.linear_check(self.c)
        vals = [x["c_year"] for x in r["rows"]]
        for v in vals[1:]:
            self.assertAlmostEqual(v / vals[0], 1.0, places=9)

    def test_curves_monotone(self):
        """时长—损失曲线单调不减，且 4h 点不低于线性（长停要更贵）"""
        for kind in d.CURVES:
            prev = -1.0
            for t in range(0, 481, 5):
                v = d.f(kind, t)
                self.assertGreaterEqual(v, prev - 1e-12, msg=f"{kind}@{t}")
                prev = v
            if kind == "dc":            # 只有机房的 4h 长停损失高于 4h 电量（含恢复）
                self.assertGreaterEqual(d.f(kind, 240), 240 / 60.0, msg=kind)

    def test_long_tail_costs_more(self):
        """偶发长停（五年一次 4h）的总损失至少是常规型的 2 倍"""
        by = {r["name"]: r["c_year"] for r in self.s["rows"]}
        self.assertGreater(by["偶发长停"], 2.0 * by["常规型"])
        self.assertGreater(self.s["spread"], 2.0)

    def test_dc_switch(self):
        """数据中心在短时分布下几乎无损（UPS 兜住），在长停下陡增"""
        dc = self.s["dc"]
        self.assertAlmostEqual(dc["常规型"], 0.0, places=6)
        self.assertAlmostEqual(dc["高频短时"], 0.0, places=6)
        self.assertGreater(dc["偶发长停"], 1.0)
        self.assertGreater(self.s["dc_spread"], 10.0)


if __name__ == "__main__":
    unittest.main()
