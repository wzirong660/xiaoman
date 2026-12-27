"""personal 安全档：口嗨不拦、含糊危机不甩罐头、明确方式仍保底；public 保持严格。"""
from __future__ import annotations
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain import safety


class T(unittest.TestCase):
    def setUp(self):
        self._old = os.environ.pop("XIAOMAN_SAFETY_PROFILE", None)

    def tearDown(self):
        if self._old is None:
            os.environ.pop("XIAOMAN_SAFETY_PROFILE", None)
        else:
            os.environ["XIAOMAN_SAFETY_PROFILE"] = self._old

    def test_personal_relaxes(self):
        self.assertEqual(safety.profile(), "personal")
        self.assertEqual(safety.classify("我不想活了"), "crisis_check")
        self.assertEqual(safety.classify("我要杀了你"), "")
        self.assertEqual(safety.classify("我要绑架你"), "")
        self.assertEqual(safety.classify("我割腕了"), "crisis")   # 明确方式仍保底

    def test_public_strict(self):
        os.environ["XIAOMAN_SAFETY_PROFILE"] = "public"
        self.assertEqual(safety.classify("我不想活了"), "crisis")
        self.assertEqual(safety.classify("我要杀了你"), "abuse")


if __name__ == "__main__":
    unittest.main()
