"""2.14.0：短路电流按实际并联台数折算。"""
import json, os, unittest
from citygrid import City

EX = os.path.join(os.path.dirname(__file__), "..", "examples")


def load(name):
    with open(os.path.join(EX, name), encoding="utf-8") as f:
        return City(json.load(f)).compute()


class TestIkUnits(unittest.TestCase):

    def test_baseline_unchanged(self):
        """2 台站型的历史值不得漂移。"""
        c = load("newtown_60km2.json")
        self.assertAlmostEqual(c.ik110, 8.1, places=1)
        self.assertAlmostEqual(c.ik10s, 24.6, places=1)
        self.assertAlmostEqual(c.ik10p, 44.7, places=1)

    def test_same_capacity_same_ik110(self):
        """同容量下换台数分配，110kV 母线短路电流不变（等值阻抗只取决于总容量）。"""
        a = load("newtown_60km2.json")
        b = load("newtown_60km2_220kv_3x120.json")
        self.assertAlmostEqual(a.ik110, b.ik110, places=2)

    def test_more_units_higher_parallel_ik(self):
        """台数越多，并列短路电流越大。"""
        v = [load(f"shanghai_core_{t}.json").ik10p for t in ("120km2", "3x50", "4x50")]
        self.assertLess(v[0], v[1])
        self.assertLess(v[1], v[2])

    def test_split_lower_than_parallel(self):
        for t in ("120km2", "3x50", "4x50", "3x63"):
            c = load(f"shanghai_core_{t}.json")
            self.assertLess(c.ik10s, c.ik10p)

    def test_4x50_exceeds_20ka(self):
        """4×50 的并列短路 20.7kA 越过 20kA 限值，3×50 的 19.4kA 还在限内。"""
        self.assertGreater(load("shanghai_core_4x50.json").ik10p, 20.0)
        self.assertLess(load("shanghai_core_3x50.json").ik10p, 20.0)


class TestReactorParallel(unittest.TestCase):
    """2.15.0：并列工况下电抗器按 1/n 折算，压不进 20kA。"""

    def test_newtown_cannot_reach_20(self):
        from citygrid import reactor
        c = load("newtown_60km2.json")
        pc = reactor.parallel_check(c)
        self.assertTrue(pc["need"])
        self.assertFalse(pc["ok"])
        self.assertGreater(pc["ik_after"], 20.0)
        self.assertAlmostEqual(pc["n_parallel"], 2)

    def test_single_branch_would_pass(self):
        """同样的电抗器按单支路（不并联）算却"能过"——正是这个错觉导致原结论错误。"""
        from citygrid import reactor
        c = load("newtown_60km2.json")
        s_lv = c.t220["mva"] / 3.0
        i = s_lv * 1000 / (3 ** 0.5 * 10.5)
        one = reactor.sizing(c.ik10p, 20.0, i, n_parallel=1)
        two = reactor.sizing(c.ik10p, 20.0, i, n_parallel=2)
        self.assertTrue(one["ok"])
        self.assertFalse(two["ok"])
        self.assertGreater(two["rate_calc"], one["rate_calc"] * 1.9)

    def test_cost_now_runtime_zero(self):
        from citygrid.checklist import remedies, cost_of
        c = load("newtown_60km2.json")
        self.assertEqual(remedies(c)["R07"][1], 0)
        self.assertEqual(remedies(c)["R07"][2], "运行")
        self.assertEqual(cost_of(c), -5000)
