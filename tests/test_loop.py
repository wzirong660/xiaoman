"""链路闭环 L0 对账 + L1 shadow：只对账/只记录，不应用 control、不碰生产。"""
from __future__ import annotations
import json, os, re, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from application import loop
from brain import loop_controller as lc
from domain import memory, stance
import application.turn_service as ts

SID = "qq_loop_test"


class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self._loop_tmp = tempfile.mkdtemp()
        os.environ["XIAOMAN_LOOP_DIR"] = self._loop_tmp
        os.environ["XIAOMAN_LOOP"] = "1"
        self._owner = loop.OWNER_RE
        loop.OWNER_RE = re.compile(r"qq_[a-z0-9_]+")   # 测试用非真实 QQ 号
        self._call = loop._call_control
        loop._call_control = lambda url, payload, timeout=45.0: {"ok": True, "control": lc.normalize_control(
            {"warmth": 0.8, "ask_budget": 0, "length": "short", "share_level": 0.1,
             "rule_cards": ["no_repeat"], "reason": "刚重复过", "confidence": 0.7})}

    def tearDown(self):
        loop.OWNER_RE = self._owner
        loop._call_control = self._call
        for k in ("XIAOMAN_LOOP_DIR", "XIAOMAN_LOOP"):
            os.environ.pop(k, None)
        super().tearDown()

    def test_controller_normalize_and_prompt(self):
        c = lc.normalize_control({"warmth": 9, "ask_budget": -1, "length": "x", "share_level": 2,
                                  "rule_cards": ["no_judge", "bad", "comfort_first", "no_ask", "no_repeat"], "reason": "r"})
        self.assertEqual(c["warmth"], 1.0); self.assertEqual(c["ask_budget"], 0); self.assertEqual(c["length"], "normal")
        self.assertEqual(c["rule_cards"], ["no_judge", "comfort_first", "no_ask"])
        msgs = lc.build_messages({"his": "今天好累", "sent_output": "那先歇会儿。", "last_output": "早。", "state": {}})
        self.assertIn("输出回脑", msgs[1]["content"]); self.assertIn("那先歇会儿", msgs[1]["content"])

    def test_l0_reconcile_canary_output(self):
        his = "我室友把我充电器拿走了也不说"
        v3 = "我先去食堂了，等会儿回来。"
        v4 = "他也没说一声？我先去食堂了，晚点说。"
        memory.add_message_pair(SID, his, v3, request_id="r1")
        ev = memory.add_event("V3事件：她要去宿舍", kind="她的事", source="对话", session_id=SID, at=__import__("time").time())
        ts._record_her_action("我先去食堂了，等会儿回来", SID)
        stance.record(SID, "以后打算考研还是工作", v3)
        info = loop.reconcile_canary({"event_write": {"written": True, "id": ev}}, his, v3, v4, SID, "r1")
        self.assertEqual(info["her_action"], "cleared_v3+recorded_v4")
        act = json.loads(memory.get_state(SID).get("her_action") or "{}")
        self.assertIn("晚点说", act.get("text", ""))
        recent_ids = [e.get("id") for e in memory.recent_events(20, session_id=SID)]
        self.assertNotIn(ev, recent_ids)             # V3 事件被删
        self.assertEqual(info["event"].get("removed_v3"), ev)
        self.assertTrue(info["event"].get("v4", {}).get("written") or info["event"].get("v4", {}).get("reason"))

    def test_l1_shadow_only_no_apply(self):
        before = dict(memory.get_state(SID))
        r = loop.record_turn(SID, "r1", "今天好累", "那先歇会儿。", "那先歇会儿。", "v3", {"guard": []})
        self.assertIsNotNone(r); self.assertEqual(r["event"]["track"], "v3")
        c = loop.shadow_control(r["payload"], SID, "r1")
        self.assertTrue(c["applied"] is False)
        self.assertEqual(c["result"]["control"]["warmth"], 0.8)
        self.assertEqual(c["result"]["control"]["rule_cards"], ["no_repeat"])
        after = dict(memory.get_state(SID))
        self.assertEqual(before.get("her_action"), after.get("her_action"))   # shadow 没应用
        s = loop.summary()
        self.assertEqual(s["turns"], 1); self.assertEqual(s["applied"], 0); self.assertEqual(s["shadow_controls"], 1)
        ev = loop.last_event(SID)
        self.assertEqual(ev["sent_output"], "那先歇会儿。")
        self.assertEqual(loop.last_control(SID)["result"]["control"]["warmth"], 0.8)

    def test_owner_filter(self):
        r = loop.record_turn("web_1", "r1", "x", "y", "y", "v3", {})
        self.assertIsNone(r)


if __name__ == "__main__":
    unittest.main()
