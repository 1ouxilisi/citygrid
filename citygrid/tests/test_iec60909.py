# -*- coding: utf-8 -*-
"""IEC 60909-0 短路电流单元测试。

每个期望值都能用计算器复算，写在注释里；测试不是给自己看的，是给客户复核的。
跑：cd <包所在目录> && python3 -m pytest <包名>/tests/test_iec60909.py -q
"""
import math
import os
import sys
import tempfile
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

    def test_ik_single_transformer_plain(self):
        # K_T switched off — this is the line a client can check on a calculator:
        # Z = 0.008+j0.20985 (T) + 0.00219+j0.02189 (grid, 归算到 10kV)
        #   = 0.01019+j0.23174, |Z| = 0.23196
        # Ik'' = 1.1·10 / (1.732·0.23196) = 27.38 kA
        r = sc.solve(net(apply_kt=False))
        self.assertAlmostEqual(r["ik_ka"], 27.38, delta=0.02)

    def test_k_t(self):
        # x_T = 0.20985/2.0 = 0.10493 → K_T = 0.95·1.1/(1+0.6·0.10493) = 0.98311
        self.assertAlmostEqual(sc.k_t(10.5, 50, 10.0, 200), 0.98311, places=5)
        self.assertAlmostEqual(sc.k_t(10.5, 50, 10.0, 200, c_max=1.05), 0.98311 * 1.05 / 1.10, places=5)

    def test_k_t_lowers_impedance(self):
        # 校正后 Z_T 变小 → Ik'' 变大，约 1.6%（单台）到 1.0%（含电缆）
        plain = sc.solve(net(apply_kt=False))["ik_ka"]
        corrected = sc.solve(net())["ik_ka"]
        self.assertGreater(corrected, plain)
        self.assertAlmostEqual(corrected / plain, 1.0157, delta=0.002)
        self.assertAlmostEqual(sc.solve(net())["k_t"], 0.98311, places=5)

        # 对外文案里那个"过/不过翻面"的例子必须真能复现，否则就是在客户面前编数：
        # 80 MVA / 11% / 5000 MVA 系统，不校正 39.83 kA（40 kA 柜过），校正后 40.52 kA（超）。
        n = {"fault": {"un_kv": 10, "c_max": 1.1},
             "sources": [{"name": "grid", "ssc_mva": 5000, "un_kv": 110, "rx": 0.1}],
             "transformers": [{"name": "T1", "sr_mva": 80, "ukr_pct": 11,
                               "pkr_kw": 200, "un_lv_kv": 10}]}
        plain = sc.solve(dict(n, apply_kt=False))["ik_ka"]
        corr = sc.solve(dict(n, apply_kt=True))["ik_ka"]
        self.assertAlmostEqual(plain, 39.83, delta=0.02)
        self.assertAlmostEqual(corr, 40.52, delta=0.02)
        self.assertLessEqual(plain, 40.0)          # 不校正：40 kA 柜"过"
        self.assertGreater(corr, 40.0)             # 校正后：同一面柜"超"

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


class TestExcel(unittest.TestCase):
    """工程师不填 JSON。四个平表就是全部输入格式，必须能原样往返。"""

    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.xlsx = os.path.join(self.dir, "net.xlsx")

    def test_roundtrip_matches_json(self):
        net = sc.load_network(_EX)
        sc.write_template(self.xlsx, net)
        back = sc.read_excel(self.xlsx)
        a, b = sc.solve(net), sc.solve(back)
        self.assertAlmostEqual(a["ik_ka"], b["ik_ka"], places=6)
        self.assertEqual(len(back["transformers"]), 2)
        self.assertEqual(len(back["cables"]), 1)

    def test_blank_template_can_be_filled(self):
        # 空模板导出 → 至少读到 Fault 表里的 Un 与 c
        sc.write_template(self.xlsx)
        with self.assertRaises(ValueError):          # 没有电源，算不出来
            sc.read_excel(self.xlsx)

        # 客户表是合同的一半：列位一挪、量纲一错，按位置取值的结果安静地错。
        # 这里钉住三种真会发生的破坏，每种都要被抓到且能读懂。
        from openpyxl import load_workbook
        sc.write_template(self.xlsx, sc.load_network(_EX))

        wb = load_workbook(self.xlsx)
        ws = wb["Sources"]
        ws["B1"], ws["C1"] = "Un_kV", "Ssc_MVA"           # 整列对调
        ws["B2"], ws["C2"] = 110, 5000
        wb.save(self.xlsx)
        msg = "\n".join(sc.validate_workbook(self.xlsx))
        self.assertIn("Sources!B: expected 'Ssc_MVA'", msg)

        sc.write_template(self.xlsx, sc.load_network(_EX))
        wb = load_workbook(self.xlsx)
        for r in (2, 3):
            wb["Transformers"].cell(row=r, column=3).value = 0.105   # 百分数写成小数
        wb.save(self.xlsx)
        msg = "\n".join(sc.validate_workbook(self.xlsx))
        self.assertIn("looks like a fraction", msg)

        sc.write_template(self.xlsx, sc.load_network(_EX))
        wb = load_workbook(self.xlsx)
        wb["Fault"]["B2"] = 0                              # 电压填 0 → 结果会是 0 kA
        wb.save(self.xlsx)
        msg = "\n".join(sc.validate_workbook(self.xlsx))
        self.assertIn("nominal voltage must be > 0", msg)

        # 合规表必须一条问题都不报，否则体检本身会拦掉正常客户
        sc.write_template(self.xlsx, sc.load_network(_EX))
        self.assertEqual(sc.validate_workbook(self.xlsx), [])

    def test_write_result_workbook(self):
        r = sc.solve(sc.load_network(_EX))
        out = os.path.join(self.dir, "result.xlsx")
        sc.write_excel(r, out)
        from openpyxl import load_workbook
        wb = load_workbook(out)
        self.assertEqual(wb.sheetnames, ["Result", "Impedance", "Meta"])
        vals = {row[0]: row[2] for row in wb["Result"].iter_rows(values_only=True) if row and row[0]}
        self.assertAlmostEqual(vals["Initial symmetrical current Ik''"], round(r["ik_ka"], 3), places=3)


class TestTraceability(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def test_meta_sheet_carries_version_and_boundaries(self):
        r = sc.solve(sc.load_network(_EX))
        out = os.path.join(self.dir, "meta.xlsx")
        sc.write_excel(r, out)
        from openpyxl import load_workbook
        wb = load_workbook(out)
        self.assertIn("Meta", wb.sheetnames)
        blob = " ".join(str(c.value) for row in wb["Meta"].iter_rows()
                        for c in row if c.value)
        self.assertIn("IEC 60909-0", blob)
        self.assertIn("K_T", blob)
        self.assertIn("Ik''", blob)
        self.assertIn("Not covered", blob)

    def test_version_matches_pyproject(self):
        import re
        root = os.path.dirname(_ROOT)
        with open(os.path.join(root, "pyproject.toml"), encoding="utf-8") as f:
            txt = f.read()
        m = re.search(r'^version = "([^"]+)"', txt, re.M)
        self.assertIsNotNone(m)
        pkg = importlib.import_module(_PKG)
        self.assertEqual(m.group(1), pkg.__version__)


class TestExample(unittest.TestCase):

    def test_example_file_runs(self):
        r = sc.solve(sc.load_network(_EX))
        self.assertGreater(r["ik_ka"], 0)
        self.assertEqual(len(r["items"]), 5)          # grid + parallel pair + T1 + T2 + cable
        # 电压系数与并联关系必须自洽
        self.assertAlmostEqual(r["c_max"], 1.10, places=6)


if __name__ == "__main__":
    unittest.main()
