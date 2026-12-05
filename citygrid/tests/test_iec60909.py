# -*- coding: utf-8 -*-
"""IEC 60909-0 短路电流单元测试。

每个期望值都能用计算器复算，写在注释里；测试不是给自己看的，是给客户复核的。
跑：cd <包所在目录> && python3 -m pytest <包名>/tests/test_iec60909.py -q
"""
import math
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, os.path.dirname(_ROOT))

import importlib

_PKG = os.path.basename(_ROOT)
sc = importlib.import_module(_PKG + ".iec60909")

_EX = os.path.join(_ROOT, "examples", "iec60909_10kv.json")


def net(**over):
    base = {
        "name": "t",
        "fault": {"un_kv": 10.0, "c_max": 1.10},
        "sources": [{"name": "grid", "ssc_mva": 5000, "un_kv": 110, "rx": 0.1}],
        "transformers": [{"name": "T1", "sr_mva": 50, "ukr_pct": 10.5,
                          "pkr_kw": 200, "un_hv_kv": 110, "un_lv_kv": 10}],
        "cables": [],
    }
    base.update(over)
    return base


class TestComponents(unittest.TestCase):

    def test_transformer_z(self):
        # Z = 10.5/100 · 10² / 50 = 0.21 Ω; R = 0.2 MW · 100 / 2500 = 0.008 Ω
        z = sc.transformer_z(10.5, 50, 10.0, 200)
        self.assertAlmostEqual(abs(z), 0.21, places=6)
        self.assertAlmostEqual(z.real, 0.008, places=6)
        self.assertAlmostEqual(z.imag, math.sqrt(0.21 ** 2 - 0.008 ** 2), places=6)

    def test_system_z(self):
        # Z = 1.1 · 110² / 5000 = 2.662 Ω, X = Z/√(1+0.01), R = 0.1·X
        z = sc.system_z(5000, 110, 0.1)
        self.assertAlmostEqual(abs(z), 2.662, places=6)
        self.assertAlmostEqual(z.real / z.imag, 0.1, places=9)

    def test_cable_parallel(self):
        # 0.125 Ω/km · 1.2 km / 3 = 0.05 Ω
        z = sc.cable_z(0.125, 0.080, 1.2, 3)
        self.assertAlmostEqual(z.real, 0.05, places=9)


class TestFault(unittest.TestCase):

    def setUp(self):
        self.f = sc.Fault(10.0, 1.10)

    def test_ik_single_transformer(self):
        # 手算：Z = 0.008+j0.20985 (T) + 0.00219+j0.02189 (grid, 归算到 10kV)
        #      = 0.01019+j0.23174, |Z| = 0.23196
        #      Ik'' = 1.1·10 / (1.732·0.23196) = 27.38 kA
        r = sc.solve(net())
        self.assertAlmostEqual(r["ik_ka"], 27.38, delta=0.02)

    def test_kappa(self):
        # R/X = 0.1 → κ = 1.02 + 0.98·e^(−0.3) = 1.7458
        self.assertAlmostEqual(self.f.kappa(complex(0.1, 1.0)), 1.7458, places=3)
        # pure reactance (R/X = 0) → upper limit κ = 2.0
        self.assertAlmostEqual(self.f.kappa(complex(0.0, 1.0)), 2.0, places=6)
        # pure resistance (R/X → ∞) → floor value κ = 1.02
        self.assertAlmostEqual(self.f.kappa(complex(1.0, 0.0)), 1.02, places=6)

    def test_ip(self):
        # ip = κ·√2·Ik''
        z = complex(0.1, 1.0)
        expect = self.f.kappa(z) * math.sqrt(2) * self.f.ik(z)
        self.assertAlmostEqual(self.f.ip(z), expect, places=9)

    def test_two_transformers_in_parallel(self):
        n = net(transformers=[
            {"name": "T1", "sr_mva": 50, "ukr_pct": 10.5, "pkr_kw": 200, "un_lv_kv": 10},
            {"name": "T2", "sr_mva": 50, "ukr_pct": 10.5, "pkr_kw": 200, "un_lv_kv": 10},
        ])
        r = sc.solve(n)
        # 并联后变压器阻抗减半 → 电流约为单台的 1.8 倍（受系统阻抗限制，不是 2 倍）
        single = sc.solve(net())["ik_ka"]
        self.assertGreater(r["ik_ka"], 1.7 * single)
        self.assertLess(r["ik_ka"], 1.95 * single)

    def test_cable_reduces_current(self):
        n = net(cables=[{"name": "c", "r_ohm_km": 0.125, "x_ohm_km": 0.08,
                         "length_km": 1.2, "parallel": 3}])
        self.assertLess(sc.solve(n)["ik_ka"], sc.solve(net())["ik_ka"])

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            sc.system_z(0, 110)
        with self.assertRaises(ValueError):
            sc.transformer_z(10.5, 0, 10)
        with self.assertRaises(ValueError):
            sc.transformer_z(1.0, 50, 10, 99999)      # Pkr cannot exceed Z


class TestExample(unittest.TestCase):

    def test_example_file_runs(self):
        r = sc.solve(sc.load_network(_EX))
        self.assertGreater(r["ik_ka"], 0)
        self.assertEqual(len(r["items"]), 5)          # grid + parallel pair + T1 + T2 + cable
        # 电压系数与并联关系必须自洽
        self.assertAlmostEqual(r["c_max"], 1.10, places=6)


if __name__ == "__main__":
    unittest.main()
