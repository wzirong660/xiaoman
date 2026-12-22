"""12-19 巡检：09:44 已发过消息/收拾过，10:04 别再说“刚睡醒”；被指出前后对不上要先认。"""
from __future__ import annotations
import datetime, sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import application.turn_service as ts

NOW = datetime.datetime(2026, 12, 19, 10, 4)
FIRST = (datetime.datetime(2026, 12, 19, 9, 44).timestamp(), "宿舍清完了，画架挪到阳台边，光线比早上好。")

class T(unittest.TestCase):
    def test_awake_rewrites_after_earlier_activity(self):
        seen = {}
        def fake(msgs, out, nudge, provider):
            seen["nudge"] = nudge; return "醒了一会儿了，脑子还糊着"
        with patch.object(ts, "_first_activity_today", return_value=FIRST), patch.object(ts, "_rewrite", fake):
            got = ts._awake_fix([], "周六啦大姐", "哦对，周六。刚睡醒脑子还糊着", "s", NOW, "p")
        self.assertEqual(got, "醒了一会儿了，脑子还糊着")
        self.assertIn("09:44", seen["nudge"]); self.assertIn("刚睡醒", seen["nudge"])

    def test_awake_no_activity_or_too_soon(self):
        with patch.object(ts, "_first_activity_today", return_value=None), patch.object(ts, "_rewrite", lambda *a, **k: "x"):
            self.assertEqual(ts._awake_fix([], "早", "刚睡醒", "s", NOW, "p"), "")
        with patch.object(ts, "_first_activity_today", return_value=(datetime.datetime(2026, 12, 19, 10, 3).timestamp(), "早。今天没课？")), \
             patch.object(ts, "_rewrite", lambda *a, **k: "x"):
            self.assertEqual(ts._awake_fix([], "早", "刚睡醒", "s", NOW, "p"), "")
        with patch.object(ts, "_first_activity_today", return_value=FIRST), patch.object(ts, "_rewrite", lambda *a, **k: "x"):
            self.assertEqual(ts._awake_fix([], "早", "早，今天没课？", "s", NOW, "p"), "")

    def test_own_it_when_called_out(self):
        seen = {}
        def fake(msgs, out, nudge, provider):
            seen["nudge"] = nudge; return "对，我9:44就起了，刚说刚睡醒说岔了，脑子还糊着"
        with patch.object(ts, "_first_activity_today", return_value=FIRST), patch.object(ts, "_rewrite", fake):
            got = ts._own_it_fix([], "你不是9:44就起来把东西收完了吗？", "那会儿清桌面呢，人醒了脑子没醒",
                                 "s", datetime.datetime(2026, 12, 19, 10, 20), "p")
        self.assertTrue(got.startswith("对")); self.assertIn("说岔", got)
        self.assertIn("别解释", seen["nudge"])
        with patch.object(ts, "_rewrite", lambda *a, **k: "x"):
            self.assertEqual(ts._own_it_fix([], "乱解释", "没解释，就是真没转过来", "s", NOW, "p"), "")
            self.assertEqual(ts._own_it_fix([], "你不是9:44就起来了吗", "对，我9:44就起了", "s", NOW, "p"), "")
