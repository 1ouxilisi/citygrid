# -*- coding: utf-8 -*-
"""R18 站级 N-1 备用率：mix 站型（3×180）不能按默认 2 台算。"""
import json
import os
import unittest

from citygrid import check as ck
from citygrid import n1
from citygrid.gen import City

HERE = os.path.dirname(os.path.abspath(__file__))
EX = os.path.join(os.path.dirname(HERE), "examples")


def load(name):
    return json.load(open(os.path.join(EX, name), encoding="utf-8"))


class TestR18(unittest.TestCase):
    def test_default_station_passes(self):
        """4×2×180：掉一座剩 1080MVA，对 594MVA 负荷备用率 1.82。"""
        c = City(load("chenggong_72km2.json")).compute()
        self.assertAlmostEqual(c.cap_station_max, 360.0)
        self.assertGreater(c.r220_n1s, 1.7)
        r = {x["id"]: x for x in ck.run(c)}
        self.assertTrue(r["R18"]["ok"])

    def test_three_unit_station_fails(self):
        """2×3×180：掉一座只剩 540MVA，带不动 594MVA，备用率 0.91。"""
        cfg = load("chenggong_72km2.json")
        cfg.pop("transformer_220", None)
        cfg["transformer_220_mix"] = {"540": 2}
        c = City(cfg).compute()
        self.assertAlmostEqual(c.cap_station_max, 540.0)
        self.assertAlmostEqual(c.units_max_station, 3.0)
        self.assertLess(c.r220_n1s, 1.0)
        r = {x["id"]: x for x in ck.run(c)}
        self.assertFalse(r["R18"]["ok"])

    def test_n1_uses_real_unit_count(self):
        """n1 的主变 N-1 要按 3 台算：掉一台剩 360MVA ≥ 单站负荷 297MVA。"""
        cfg = load("chenggong_72km2.json")
        cfg.pop("transformer_220", None)
        cfg["transformer_220_mix"] = {"540": 2}
        c = City(cfg).compute()
        s = n1.check(c)["220"]
        self.assertEqual(s["n_per"], 3)
        self.assertTrue(s["tr"]["ok"])
        # 站 N-1 落到短时过载区间（110%），不是硬性不足
        self.assertTrue(s["station"]["ok"])
        self.assertGreater(s["station"]["rate"], 1.0)


if __name__ == "__main__":
    unittest.main()
