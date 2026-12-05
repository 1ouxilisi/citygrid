# -*- coding: utf-8 -*-
"""matrix 符合性矩阵测试：算例能全跑、规则取并集、xlsx 能写出来。"""
import importlib
import os
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_PKG = os.path.basename(_ROOT)
sys.path.insert(0, os.path.dirname(_ROOT))

matrix = importlib.import_module(_PKG + ".matrix")


class TestMatrix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases, cls.rules, cls.mat = matrix.collect(os.path.join(_ROOT, "examples"))

    def test_cases_and_rules(self):
        self.assertGreaterEqual(len(self.cases), 8)
        # R01a/R01b 分档后并集应为 19 条
        self.assertEqual(len(self.rules), 20)
        ids = [r[0] for r in self.rules]
        self.assertIn("R01a", ids)
        self.assertIn("R01b", ids)
        self.assertEqual(ids, sorted(ids))

    def test_newtown_baseline(self):
        """新城 16/19：容载比 R01a、110kV R02、10kV 并列 R07 不过。"""
        m = self.mat["newtown_60km2"]
        self.assertEqual(len(m), 19)
        bad = {k for k, v in m.items() if not v[0]}
        self.assertIn("R01a", bad)
        self.assertIn("R02", bad)
        self.assertIn("R07", bad)
        self.assertNotIn("R01b", m)          # 2 台站型不适用 3 台档规则

    def test_haiyan_not_applicable(self):
        self.assertIsNone(self.mat["real_haiyan_2025"])

    def test_write_xlsx(self):
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        try:
            matrix.write_xlsx(self.cases, self.rules, self.mat, path)
            self.assertGreater(os.path.getsize(path), 6000)
        finally:
            os.path.exists(path) and os.remove(path)


if __name__ == "__main__":
    unittest.main()
