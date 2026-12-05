"""2.16.0：全寿命周期成本。"""
import json, os, unittest
from citygrid import City, lcc

EX = os.path.join(os.path.dirname(__file__), "..", "examples")


def load(name):
    with open(os.path.join(EX, name), encoding="utf-8") as f:
        return City(json.load(f)).compute()


class TestLCC(unittest.TestCase):

    def test_newtown_numbers(self):
        r = lcc.run(load("newtown_60km2.json"))
        self.assertAlmostEqual(r["inv_static"], 289665, delta=15)
        self.assertAlmostEqual(r["e_year"], 178785, delta=100)      # 万 kWh ≈ 17.88 亿
        self.assertAlmostEqual(r["c_loss"], 178785 * .058 * .60, delta=50)
        self.assertAlmostEqual(r["lcc"] / 432196, 1.0, delta=.01)

    def test_unit_cost_range(self):
        """度电输配电成本落在 0.10~0.15 元/kWh。"""
        r = lcc.run(load("newtown_60km2.json"))
        self.assertGreater(r["unit_cost"], 0.10)
        self.assertLess(r["unit_cost"], 0.15)

    def test_third_station_costs_more(self):
        a = lcc.run(load("newtown_60km2.json"))
        b = lcc.run(load("newtown_60km2_220kv3.json"))
        self.assertGreater(b["lcc"], a["lcc"])
        self.assertAlmostEqual((b["inv_static"] - a["inv_static"]) / 1e4, 2.2, delta=.05)

    def test_higher_rate_lower_lcc(self):
        """折现率越高，远期运行费现值越低。"""
        c = load("newtown_60km2.json")
        self.assertLess(lcc.run(c, rate=0.08)["lcc"], lcc.run(c, rate=0.04)["lcc"])

    def test_shares_sum(self):
        r = lcc.run(load("newtown_60km2.json"))
        self.assertAlmostEqual(r["share_inv"] + r["share_run"], 100, delta=1.5)
