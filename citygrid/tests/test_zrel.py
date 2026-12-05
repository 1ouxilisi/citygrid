# -*- coding: utf-8 -*-
"""2.28.0 分区可靠性：等效守恒下的枚举、边际成本、天花板"""
import json
import os
import unittest

from citygrid import City
from citygrid import zrel

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(HERE, "examples", "newtown_60km2.json")


class TestZRel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = City(json.load(open(EX, encoding="utf-8"))).compute()

    def test_uniform_wins_under_equal_reliability(self):
        """等效 SAIDI 不劣于 52 时，最优解就是全城统一 52"""
        e = zrel.equal(self.c, 52.0)
        self.assertGreater(e["feasible"], 0)
        self.assertAlmostEqual(e["saidi_eq"], 52.0, places=6)
        self.assertAlmostEqual(e["save"], 0.0, places=3)
        for r in e["rows"]:
            self.assertAlmostEqual(r["saidi"], 52.0, places=6)

    def test_marginal_cost_rising(self):
        """边际成本随可靠性提高而上升：越往高处走，每 min 越贵"""
        rows = zrel.marginal()
        vals = [r["per_min"] for r in rows]
        self.assertGreater(max(vals), 3 * min(vals), "最高档与最低档的边际成本应差 3 倍以上")
        # LEVELS 由高可靠到低可靠排列：最靠前的相邻档（12→18min）每 min 最贵
        self.assertGreater(rows[0]["per_min"], rows[-1]["per_min"])

    def test_ceiling_invest_exceeds_saving(self):
        k = zrel.ceiling(self.c)
        for r in k["rows"]:
            self.assertGreater(r["ratio"], 1.0, f"{r['name']} 投资应高于可省损失")
        self.assertTrue(any(r["impossible"] for r in k["rows"]))

    def test_equal_saidi_weighting(self):
        m = zrel.mix(self.c, targets={"ind": 18, "com": 47, "res": 96})
        tot = sum(r["load"] for r in m["rows"])
        exp = sum(r["load"] * r["pick"]["saidi"] for r in m["rows"]) / tot
        self.assertAlmostEqual(m["saidi_eq"], exp, places=6)
        self.assertGreater(m["saidi_eq"], 45.0)

    def test_base_loss_matches_econcurve(self):
        """统一 52min 的损失现值应与 2.18.0 的 7,668 万一致"""
        u = zrel.uniform(self.c, 52.0)
        self.assertAlmostEqual(u["pv_out"], 7668.0, delta=2.0)


if __name__ == "__main__":
    unittest.main()
