"""每天聊天记录 + 他的话题库：能导出、能区分问句/话题、归档也能读。"""
from __future__ import annotations
import datetime, json, os, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory

class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self._env = {k: os.environ.get(k) for k in ("XIAOMAN_DB", "XIAOMAN_DAILY_CHAT_DIR", "XIAOMAN_CHAT_BANK_DIR", "QQ_OWNER")}
        self._base = Path(self._tmp.name)
        os.environ["XIAOMAN_DB"] = str(memory.DB)
        os.environ["XIAOMAN_DAILY_CHAT_DIR"] = str(self._base / "daily")
        os.environ["XIAOMAN_CHAT_BANK_DIR"] = str(self._base / "bank")
        os.environ["QQ_OWNER"] = "10001"
    def tearDown(self):
        for k, v in self._env.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
        super().tearDown()
    def test_export_and_bank(self):
        sid = "qq_10001"
        at = datetime.datetime(2026, 12, 14, 12, 30).timestamp()
        memory.add_message_pair(sid, "你今天吃了吗", "吃了，食堂的土豆丝盖饭", request_id="r1")
        memory.add_message_pair(sid, "我最近好穷", "月底都这样", request_id="r2")
        db = memory._db()
        db.execute("UPDATE messages SET at=? WHERE request_id='r1' AND role='user'", (at,))
        db.execute("UPDATE messages SET at=? WHERE request_id='r1' AND role='assistant'", (at + 1,))
        db.execute("UPDATE messages SET at=? WHERE request_id='r2' AND role='user'", (at + 60,))
        db.execute("UPDATE messages SET at=? WHERE request_id='r2' AND role='assistant'", (at + 61,))
        db.commit(); db.close()
        from scripts import daily_chat
        res = daily_chat.export_day("2026-12-14", sid)
        self.assertEqual(res["messages"], 4)
        md = (self._base / "daily" / "2026-12-14.md").read_text(encoding="utf-8")
        self.assertIn("你今天吃了吗", md)
        bank = daily_chat.build_bank(sid)
        self.assertEqual(bank["total"], 2)
        rows = [json.loads(x) for x in (self._base / "bank" / "questions.jsonl").read_text(encoding="utf-8").splitlines()]
        q = next(x for x in rows if x["text"] == "你今天吃了吗")
        self.assertTrue(q["is_question"]); self.assertEqual(q["topic"], "日常")
        self.assertIn("土豆丝", q["reply"])
        money = next(x for x in rows if x["text"] == "我最近好穷")
        self.assertEqual(money["topic"], "钱")
