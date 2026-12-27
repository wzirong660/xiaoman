"""统一输出链：任务门禁/回退/台账；不碰 QQ/生产 DB。"""
from __future__ import annotations
import os, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from application import output_chain as oc
from application import callbacks
from domain import tasks


class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self._out = tempfile.mkdtemp(); os.environ["XIAOMAN_OUTBOUND_DIR"] = self._out
        self._his = tempfile.mkdtemp(); os.environ["XIAOMAN_LOOP_DIR"] = self._his

    def tearDown(self):
        for k in ("XIAOMAN_OUTBOUND_DIR", "XIAOMAN_LOOP_DIR"):
            os.environ.pop(k, None)
        super().tearDown()

    def test_review_rewrite_and_ledger(self):
        text, vs, act = oc.review("行，晚上整点热乎的", "不是午饭吗", [], "qq_chain", kind="reply",
                                  rewrite=lambda t, b: "对，是午饭。", fallback="嗯。", log=False)
        self.assertEqual(text, "对，是午饭。"); self.assertEqual(act, "rewritten")
        self.assertTrue(any(x["code"] == "negation" for x in vs))
        oc.record("reply", "对，是午饭。", "不是午饭吗", "qq_chain", "r1", "v3", [], "sent")
        self.assertEqual(oc.read()[-1]["text"], "对，是午饭。")
        self.assertEqual(oc.read()[-1]["kind"], "reply")

    def test_task_suppressed_by_invariant(self):
        sid = "qq_task_gate"
        tasks.add_task(sid, "promise", time.time() - 1, {"text": "我在西陵区，过来找我", "quote": "x"})
        got = callbacks.collect_due_tasks(sid)
        self.assertEqual([x for x in got if x.get("kind") == "promise"], [])   # canon 违规 → 不发
        rows = oc.read()
        self.assertTrue(any(r.get("kind") == "promise" and r.get("action") == "suppressed" for r in rows))

    def test_task_ok_passes(self):
        sid = "qq_task_ok"
        tasks.add_task(sid, "promise", time.time() - 1, {"text": "到点了。你让我提醒你：记得带伞", "quote": "记得带伞"})
        got = callbacks.collect_due_tasks(sid)
        self.assertTrue(any(x.get("kind") == "promise" and "带伞" in x.get("text", "") for x in got))
        rows = oc.read()
        self.assertTrue(any(r.get("kind") == "promise" and r.get("action") == "ok" for r in rows))


if __name__ == "__main__":
    unittest.main()
