"""Qwen 审阅 P0-1：安全闸拦下的轮次 V4 不得替换；V4 文本必须过 safety/prox；违规回 V3。"""
from __future__ import annotations
import json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from application import canary
from domain import memory

SID = "qq_1234567890"   # 10 位测试号（owner 正则）


class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self._td = tempfile.TemporaryDirectory()
        td = Path(self._td.name)
        self._old_cfg, self._old_log = canary.CONFIG, canary.LOG_DIR
        canary.CONFIG = td / "cfg.json"; canary.LOG_DIR = td / "logs"
        canary.CONFIG.write_text(json.dumps({"enabled": True, "rate": 1.0, "max_per_day": 2,
                                             "worker_url": "http://127.0.0.1:8890/candidate", "skip_keywords": []}), encoding="utf-8")
        memory.add_message_pair(SID, "OK", "嗯。你午饭吃的啥", request_id="r0")
        memory.add_message_pair(SID, "泡面\n嘿嘿", "又泡面。加蛋没", request_id="r1")

    def tearDown(self):
        canary.CONFIG, canary.LOG_DIR = self._old_cfg, self._old_log
        self._td.cleanup(); super().tearDown()

    def _rec(self, gate_blocked=False, **kw):
        d = {"reply": "又泡面。加蛋没", "review": {"gate": {"blocked": gate_blocked}}}
        d.update(kw); return d

    def _log(self):
        p = Path(canary.LOG_DIR)
        files = list(p.glob("canary-*.jsonl")) if p.exists() else []
        return [json.loads(x) for f in files for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]

    def test_gate_blocked_never_replaces(self):
        with patch.object(canary, "_call_worker", side_effect=AssertionError("worker must not be called")):
            self.assertIsNone(canary.maybe_replace("泡面\n嘿嘿", self._rec(gate_blocked=True), SID, "r1"))

    def test_review_fallback_never_replaces(self):
        with patch.object(canary, "_call_worker", side_effect=AssertionError("worker must not be called")):
            self.assertIsNone(canary.maybe_replace("泡面\n嘿嘿", self._rec(review_fallback=True), SID, "r1"))

    def test_v4_prox_and_safety_rejected(self):
        for bad_reply in ("那我下去找你啊",):
            with patch.object(canary, "_call_worker", return_value={"ok": True, "reply": bad_reply}):
                self.assertIsNone(canary.maybe_replace("泡面\n嘿嘿", self._rec(), SID, "r1"))
            log = self._log()[-1]
            self.assertIn("candidate_rejected:", log.get("error", ""))
            self.assertFalse(log.get("sent"))

    def test_v4_lunch_tonight_rejected(self):
        with patch.object(canary, "_call_worker", return_value={"ok": True, "reply": "泡面啊，你今晚就吃这个？"}):
            self.assertIsNone(canary.maybe_replace("泡面\n嘿嘿", self._rec(), SID, "r1"))
        err = self._log()[-1].get("error", "")
        self.assertTrue("meal_mismatch" in err or "time_meal" in err, err)

    def test_delivery_failure_rolls_back_and_refunds(self):
        with patch.object(canary, "_call_worker", return_value={"ok": True, "reply": "泡面啊，中午就吃这个？", "decision": {}, "memories": []}):
            got = canary.maybe_replace("泡面\n嘿嘿", self._rec(), SID, "r1")
        self.assertIsNotNone(got)
        self.assertEqual(canary.sent_today(), 1)
        rb = canary.on_delivery(SID, "r1", False, "ws_down")
        self.assertFalse(rb.get("delivered")); self.assertTrue(rb.get("rolled_back"))
        rows = memory.recent_messages(SID, 6)
        self.assertTrue(any(r["content"] == "又泡面。加蛋没" for r in rows), rows)
        self.assertFalse(any(r["content"] == "泡面啊，中午就吃这个？" for r in rows))
        self.assertEqual(canary.sent_today(), 0)
        self.assertTrue(any(x.get("rolled_back") for x in self._log()))

    def test_low_confidence_rejected(self):
        with patch.object(canary, "_call_worker", return_value={"ok": True, "reply": "泡面啊，中午就吃这个？",
                                                                 "decision": {"judgment": {"confidence": 0.1}}, "memories": []}):
            self.assertIsNone(canary.maybe_replace("泡面\n嘿嘿", self._rec(), SID, "r1"))
        self.assertIn("low_confidence", self._log()[-1].get("error", ""))

    def test_clean_v4_replaces_and_records(self):
        with patch.object(canary, "_call_worker", return_value={"ok": True, "reply": "泡面啊，中午就吃这个？", "decision": {}, "memories": []}):
            got = canary.maybe_replace("泡面\n嘿嘿", self._rec(), SID, "r1")
        self.assertIsNotNone(got); self.assertEqual(got["reply"], "泡面啊，中午就吃这个？")
        self.assertTrue(self._log()[-1].get("sent"))
        rows = memory.recent_messages(SID, 4)
        self.assertTrue(any(r["content"] == "泡面啊，中午就吃这个？" for r in rows))


if __name__ == "__main__":
    unittest.main()
