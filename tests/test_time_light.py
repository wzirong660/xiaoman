"""时间守卫：光线轴（月份窗口）+ 重写失败回落；两条路径都要测。"""
from __future__ import annotations
import datetime, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import application.turn_service as ts
D = datetime.datetime

class T(unittest.TestCase):
    def test_mismatch_month(self):
        self.assertTrue(ts._light_mismatch("刚出画室，天都黑透了", 9, 12))
        self.assertFalse(ts._light_mismatch("外面漆黑", 7, 12))       # 冬天 07:00 过渡带
        self.assertTrue(ts._light_mismatch("外面漆黑", 9, 12))
        self.assertFalse(ts._light_mismatch("天黑了", 18, 6))         # 六月 18 点还亮
        self.assertTrue(ts._light_mismatch("天亮了", 23, 12))
        self.assertFalse(ts._light_mismatch("画室这会儿就剩我一个了，灯管嗡嗡响", 19, 12))
    def test_day_rewrite(self):
        old = ts._rewrite; ts._rewrite = lambda *a, **k: "刚出画室，外面还亮着"
        try:
            out = ts._time_fix([], "", "刚出画室，天都黑透了", D(2026, 12, 14, 9, 42), "p")
            self.assertIn("亮", out)
        finally:
            ts._rewrite = old
    def test_fallback_when_rewrite_fails(self):
        old = ts._rewrite; ts._rewrite = lambda *a, **k: ""
        try:
            out = ts._time_fix([], "", "大天亮了，我出门", D(2026, 12, 14, 23, 0), "p")
            self.assertNotEqual(out.count("晚上"), 2, out)
            self.assertIn("还没亮", out)
            out = ts._time_fix([], "", "天亮了，我该睡了", D(2026, 12, 14, 3, 0), "p")
            self.assertNotIn("早上", out); self.assertIn("还没亮", out)
            out = ts._time_fix([], "", "都半夜了你怎么还在", D(2026, 12, 14, 14, 0), "p")
            self.assertTrue(out); self.assertNotIn("半夜", out)
            out = ts._time_fix([], "", "外面漆黑，我刚出画室", D(2026, 12, 14, 7, 0), "p")
            self.assertEqual(out, "")
            out = ts._time_fix([], "", "刚出画室，天都黑透了", D(2026, 12, 14, 9, 42), "p")
            self.assertIn("亮着", out)
        finally:
            ts._rewrite = old
    def test_evening_light_kept(self):
        old = ts._rewrite; ts._rewrite = lambda *a, **k: "不该调用"
        try:
            out = ts._time_fix([], "", "画室这会儿就剩我一个了，灯管嗡嗡响", D(2026, 12, 13, 19, 45), "p")
            self.assertEqual(out, "")
        finally:
            ts._rewrite = old
