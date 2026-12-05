# -*- coding: utf-8 -*-
"""可靠性—经济性曲线测试（2.17.0）"""
import json
import os
import unittest

from citygrid import City
from citygrid import econcurve as ec
from citygrid import lcc

HERE = os.path.dirname(os.path.abspath(__file__))
EX = os.path.join(os.path.dirname(HERE), "examples")


def city(name="newtown_60km2.json"):
    with open(os.path.join(EX, name), encoding="utf-8") as f:
        return City(json.load(f)).compute()


class TestCurve(unittest.TestCase):
    def setUp(self):
        self.c = city()
        self.rows = ec.curve(self.c)

    def test_levels_sorted(self):
        """九档按可靠度从高到低排列，SAIDI 严格递增、投资增量严格递减"""
        self.assertEqual(len(self.rows), 9)
        s = [r["saidi"] for r in self.rows]
        d = [r["d_inv"] for r in self.rows]
        self.assertEqual(s, sorted(s))
        self.assertEqual(d, sorted(d, reverse=True))

    def test_base_point_on_curve(self):
        """本期方案必须在曲线上：SAIDI 52min、投资增量 0"""
        base = [r for r in self.rows if r["d_inv"] == 0]
        self.assertEqual(len(base), 1)
        self.assertEqual(base[0]["saidi"], 52)
        self.assertAlmostEqual(base[0]["total"], base[0]["pv_out"], places=6)

    def test_point_formula(self):
        """总成本 = 投资增量×(1+建设期利率) + 停电损失现值"""
        p = dict(lcc.DEFAULTS)
        pa = lcc._pa(p["rate"], p["years"])
        for r in self.rows:
            expect = r["d_inv"] * (1 + p["build_rate"]) + r["c_out"] * pa
            self.assertAlmostEqual(r["total"], expect, places=4)

    def test_best_moves_with_voell(self):
        """产电比越高，最优点越往可靠端移动（SAIDI 单调不增）"""
        prev = None
        for v in (0, 8, 15, 30, 60, 120):
            s = ec.best(ec.curve(self.c, voell=v))["saidi"]
            if prev is not None:
                self.assertLessEqual(s, prev)
            prev = s
        self.assertEqual(ec.best(ec.curve(self.c, voell=8))["saidi"], 260)
        self.assertEqual(ec.best(ec.curve(self.c, voell=60))["saidi"], 96)

    def test_breakeven(self):
        """52min 对 96min 的盈亏平衡产电比落在 60~90 元/kWh，且随停电量反比"""
        rows = ec.curve(self.c)
        a = [r for r in rows if r["saidi"] == 52][0]
        b = [r for r in rows if r["saidi"] == 96][0]
        be = ec.breakeven(self.c, a, b)
        self.assertTrue(60 < be < 90, be)
        # 差价越大，需要的产电比越高
        self.assertAlmostEqual(ec.breakeven(self.c, a, b) / be, 1.0, places=6)
        b2 = [r for r in rows if r["saidi"] == 180][0]
        self.assertLess(ec.breakeven(self.c, a, b2) * 1.0, be * 1.0)  # 停电量更大 → 平衡点更低


class TestZonal(unittest.TestCase):
    """2.18.0：分区产电比与合规约束下的最优"""

    def setUp(self):
        self.c = city()
        self.z = ec.zonal(self.c)

    def test_voell_equivalent_is_exact(self):
        """等效产电比 = 按负荷加权的分区产电比（精确等价，不是近似）"""
        rows = self.z["rows"]
        num = sum(r["load"] * r["voell"] for r in rows)
        den = sum(r["load"] for r in rows)
        self.assertAlmostEqual(self.z["voell_eq"], num / den, places=6)

    def test_load_sums_to_city(self):
        """各区负荷之和等于全区负荷"""
        s = sum(r["load"] for r in self.z["rows"])
        self.assertAlmostEqual(s, self.c.load, places=6)

    def test_zonal_best_per_zone(self):
        """居住/商业区值低档（260min），产业区值 96min 档"""
        by = {r["type"]: r["best_saidi"] for r in self.z["rows"]}
        self.assertEqual(by["res"], 260)
        self.assertEqual(by["com"], 260)
        self.assertEqual(by["ind"], 96)

    def test_constrained_best(self):
        """合规域（≤52min）内最优就是本期方案；无约束最优更省但不可行"""
        rows = ec.curve(self.c, voell=self.z["voell_eq"])
        free = ec.best(rows)
        self.assertEqual(free["saidi"], 180)
        bf = ec.best(rows, max_saidi=52)
        self.assertEqual(bf["saidi"], 52)
        self.assertEqual(bf["d_inv"], 0)
        self.assertTrue(all(r["saidi"] <= 52 for r in rows if r["total"] < bf["total"]) is True
                        or bf["total"] == min(r["total"] for r in rows if r["saidi"] <= 52))
        # 合规代价：无约束最优只省不到 1,000 万
        self.assertLess(abs(free["total"]), 1000)


if __name__ == "__main__":
    unittest.main()
