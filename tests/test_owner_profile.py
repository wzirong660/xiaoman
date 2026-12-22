"""特调档案：只有 env 指向时才注入；off/不存在时不进提示词（干净版）。"""
from __future__ import annotations
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.prompt import build


class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self._old = os.environ.get("XIAOMAN_OWNER_PROFILE")
        self._dir = tempfile.TemporaryDirectory()
        self.p = Path(self._dir.name) / "profile.md"
        self.p.write_text("测试档案：他喜欢蓝色。", encoding="utf-8")

    def tearDown(self):
        if self._old is None:
            os.environ.pop("XIAOMAN_OWNER_PROFILE", None)
        else:
            os.environ["XIAOMAN_OWNER_PROFILE"] = self._old
        self._dir.cleanup()
        super().tearDown()

    def test_injected_when_path_set(self):
        os.environ["XIAOMAN_OWNER_PROFILE"] = str(self.p)
        s, _ = build("在吗", stage=2)
        self.assertIn("[他的私人档案", s[0]["content"])
        self.assertIn("他喜欢蓝色", s[0]["content"])

    def test_off_or_missing_stays_clean(self):
        os.environ["XIAOMAN_OWNER_PROFILE"] = "off"
        s, _ = build("在吗", stage=2)
        self.assertNotIn("[他的私人档案", s[0]["content"])

    def test_missing_file_stays_clean(self):
        os.environ["XIAOMAN_OWNER_PROFILE"] = "/nonexistent/profile.md"
        s, _ = build("在吗", stage=2)
        self.assertNotIn("[他的私人档案", s[0]["content"])

    def test_unset_stays_clean(self):
        os.environ.pop("XIAOMAN_OWNER_PROFILE", None)
        s, _ = build("在吗", stage=2)
        self.assertNotIn("[他的私人档案", s[0]["content"])


if __name__ == "__main__":
    unittest.main()
