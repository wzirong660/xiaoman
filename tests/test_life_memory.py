"""成长史 / 生命记忆：硬事实校验、回忆、自学习追加、speaker 回忆注入。"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain import life_memory as lm  # noqa: E402
from brain import speaker  # noqa: E402


class T(unittest.TestCase):
    def test_history_v2_valid_if_present(self):
        d = lm.load()
        if not d.get("memories"):
            self.skipTest("life history private/not present")
        self.assertEqual(lm.validate_history(d), [])
        self.assertGreaterEqual(len(d["memories"]), 25)
        chs = {m["chapter"] for m in d["memories"]}
        self.assertEqual(chs, {c["id"] for c in lm.CHAPTERS})
        self.assertTrue(any("小学" in (m.get("tags") or []) for m in d["memories"]))

    def test_recall_synthetic(self):
        doc = lm.empty_doc()
        doc["memories"] = [
            {"id": "m-a", "chapter": "primary", "year": "2013", "age": "8", "title": "旧书店买马小跳", "scene": "小学门口旧书店",
             "sensory": "纸味", "people": "我", "event": "买了本马小跳", "feeling": "舍不得", "meaning": "后来爱逛旧书店",
             "tags": ["小学", "书", "旧书店"], "canon": "soft", "confidence": 0.8, "source": "reviewed"},
            {"id": "m-b", "chapter": "early", "year": "2010", "age": "5", "title": "年糕来家", "scene": "客厅", "sensory": "猫毛",
             "people": "爸爸", "event": "抱回一只猫", "feeling": "不敢碰", "meaning": "养东西轻手轻脚",
             "tags": ["小时候", "年糕", "猫"], "canon": "soft", "confidence": 0.8, "source": "reviewed"},
        ]
        self.assertEqual(lm.recall("小学读什么书", doc)[0]["id"], "m-a")
        self.assertEqual(lm.recall("年糕", doc)[0]["id"], "m-b")
        self.assertTrue(lm.recall("完全无关的词xyz", doc) == [])
        self.assertIn("旧书店", lm.memory_block(lm.recall("书", doc)))

    def test_recall_aliases(self):
        d = lm.load()
        if not d.get("memories"):
            self.skipTest("life history private/not present")
        self.assertEqual(lm.recall("你以后想干嘛？", d)[0]["id"], "m-college-5")
        got = [m["id"] for m in lm.recall("我有点想家了", d)]
        self.assertIn("m-college-4", got)

    def test_append_memory_and_invalid(self):
        doc = lm.empty_doc()
        mem = {"id": "m-lived-1", "chapter": "now", "year": "2026", "age": "21", "title": "他问我小学", "scene": "晚上宿舍",
               "sensory": "手机光", "people": "他", "event": "问我小学读什么", "feeling": "愣了一下", "meaning": "发现旧事还记得",
               "tags": ["现在", "他", "小学"], "canon": "soft", "confidence": 0.7, "source": "lived"}
        d2 = lm.append_memory(doc, mem)
        self.assertEqual(len(d2["memories"]), 1); self.assertEqual(d2["version"], "life-v1.1")
        d3 = lm.append_memory(d2, dict(mem))
        self.assertEqual(d3["memories"][1]["id"], "m-lived-1-2")
        with self.assertRaises(ValueError):
            lm.append_memory(doc, {"id": "bad", "chapter": "now"})

    def test_speaker_injects_memories(self):
        msgs = speaker.build_messages("年糕最近怎么样", [], {}, {"judgment": {"choice": "reply_short", "why": "问问猫"}, "chosen_stance": {"mode": "ask"}},
                                      memories=[{"age": "5", "year": "2010", "title": "年糕来家", "scene": "客厅", "event": "爸爸抱回猫", "meaning": "养东西轻手轻脚"}])
        payload = json.loads(msgs[1]["content"])
        self.assertTrue(payload["life_memories"]); self.assertEqual(payload["life_memories"][0]["title"], "年糕来家")


if __name__ == "__main__":
    unittest.main()
