"""2.11.0：110kV 站型从 2 台到 3 台——加台数不是加站数。"""
import json, os, unittest
from citygrid import City, n1

EX = os.path.join(os.path.dirname(__file__), "..", "examples")


def load(name):
    with open(os.path.join(EX, name), encoding="utf-8") as f:
        return City(json.load(f)).compute()


class TestStationType(unittest.TestCase):

    def test_nper110_independent(self):
        """110kV 站型不再被 220kV 的 n_per 绑死。"""
        c = load("shanghai_core_3x50.json")
        self.assertEqual(c.n_per_station, 2)   # 220kV 仍 2 台
        self.assertEqual(c.n_per110, 3)        # 110kV 3 台
        self.assertAlmostEqual(c.cap110, c.n110 * 3 * 50, places=0)

    def test_three_units_fix_n1(self):
        """2×50 主变 N-1 158%，3×50 降到 79%。"""
        two = n1.check(load("shanghai_core_120km2.json"))["110"]["tr"]
        three = n1.check(load("shanghai_core_3x50.json"))["110"]["tr"]
        self.assertFalse(two["ok"])
        self.assertGreater(two["rate"], 1.5)
        self.assertTrue(three["ok"])
        self.assertLess(three["rate"], 0.85)

    def test_extra_transformer_costed(self):
        """第三台主变要花钱：42 座 × 1000 万 = 4.2 亿，单位投资同步抬升。"""
        a = load("shanghai_core_120km2.json")
        b = load("shanghai_core_3x50.json")
        self.assertAlmostEqual(b.extra_tr110 - a.extra_tr110, 42 * 1000, places=0)
        self.assertGreater(b.unit_inv, a.unit_inv)
        self.assertAlmostEqual(b.inv - a.inv, b.extra_tr110, places=0)


class TestTypeSpectrum(unittest.TestCase):
    """2.12.0：同站数下五种站型全谱，只有 3×50 落在交集里。"""

    TAGS = ["120km2", "2x63", "3x50", "3x63", "4x50"]

    def _all(self):
        return {t: load(f"shanghai_core_{t}.json") for t in self.TAGS}

    def test_only_3x50_passes_both(self):
        cs = self._all()
        good = []
        for t, c in cs.items():
            r_ok = 1.9 <= c.r110 <= 2.1
            n_ok = n1.check(c)["110"]["tr"]["rate"] <= 1.0
            if r_ok and n_ok:
                good.append(t)
        self.assertEqual(good, ["3x50"])

    def test_2x63_still_short(self):
        """换大容量不换台数：2×63 主变 N-1 仍 126%，靠过载兜住。"""
        c = load("shanghai_core_2x63.json")
        tr = n1.check(c)["110"]["tr"]
        self.assertGreater(tr["rate"], 1.0)
        self.assertLess(c.r110, 1.9)

    def test_oversized_rejected_by_ratio(self):
        """3×63 与 4×50 的 N-1 更宽松，但容载比越过上限。"""
        for t in ("3x63", "4x50"):
            c = load(f"shanghai_core_{t}.json")
            self.assertGreater(c.r110, 2.1)

    def test_cost_monotonic(self):
        """投资随容量单调增，3×50 是可行解里最便宜的一档。"""
        cs = self._all()
        self.assertLess(cs["120km2"].inv, cs["2x63"].inv)
        self.assertLess(cs["2x63"].inv, cs["3x50"].inv)
        self.assertLess(cs["3x50"].inv, cs["3x63"].inv)
        self.assertLess(cs["3x63"].inv, cs["4x50"].inv)


class TestType220(unittest.TestCase):
    """2.13.0：同容量下换台数分配——220kV 的主变 N-1 可以白捡。"""

    def test_same_capacity_better_n1(self):
        """2×3×120 与 2×2×180 同为 720MVA，主变 N-1 从 93% 降到 70%。"""
        a = load("newtown_60km2.json")
        b = load("newtown_60km2_220kv_3x120.json")
        self.assertAlmostEqual(a.cap220, b.cap220, places=0)
        self.assertAlmostEqual(a.r220, b.r220, places=3)
        ta = n1.check(a)["220"]["tr"]["rate"]
        tb = n1.check(b)["220"]["tr"]["rate"]
        self.assertAlmostEqual(ta, 0.93, places=2)
        self.assertAlmostEqual(tb, 0.70, places=2)

    def test_bay_cost_only(self):
        """同容量零增容费，只多两个主变间隔（800 万/个）。"""
        b = load("newtown_60km2_220kv_3x120.json")
        self.assertAlmostEqual(b.extra_tr220, 2 * 800, places=0)

    def test_more_capacity_worse_ratio(self):
        """2×2×240 的 N-1 也是 70%，但容载比从 2.26 涨到 3.01，得不偿失。"""
        c = load("newtown_60km2_220kv_2x240.json")
        self.assertGreater(c.r220, 3.0)
        self.assertAlmostEqual(n1.check(c)["220"]["tr"]["rate"], 0.70, places=2)
        self.assertGreater(c.extra_tr220, 800 * 2)
