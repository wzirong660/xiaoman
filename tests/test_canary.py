"""V4 canary：筛选/守卫/替换历史；不碰 QQ、不写内存。"""
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from _tmpdb import TempDbMixin
from application import canary
from domain import memory


class T(TempDbMixin, unittest.TestCase):
    def test_skip_and_canon(self):
        self.assertTrue(canary.skip_reason("你觉得我该不该去那个面试", {"skip_keywords": ["该不该", "面试"]}))
        self.assertEqual(canary.skip_reason("今天路上看到一只猫", {"skip_keywords": ["该不该"]}), "")
        self.assertIn("canon", canary.canon_fail("我老家在西陵区"))
        self.assertEqual(canary.canon_fail("像年糕啊。"), "")

    def test_guard_fabrication_and_stack(self):
        self.assertIn("fabricated", canary.guard_fail("我前两天在画室楼下也看见一只橘猫", "看到一只猫"))
        self.assertIn("json", canary.guard_fail('{"x": 1}', "在吗"))
        self.assertEqual(canary.guard_fail("像年糕啊。", "看到猫"), "")
        self.assertIn("boundary", canary.guard_fail("得看你自己想不想。", "我该不该去"))
        self.assertIn("boundary", canary.guard_fail("有人夸你，那确实可以高兴一下。", "被夸了"))
        self.assertIn("stacked", canary.guard_fail("我小学读马小跳，初中看草房子，高中去画室，大学在武汉，年糕留宜昌。", "在吗"))

    def test_replace_message(self):
        sid="qq_1234"; rid="req-test-1"
        memory.add_message_pair(sid, "今天路上看到一只猫", "旧轨回复", request_id=rid)
        n = memory.replace_assistant_message(sid, rid, "像年糕啊。", {"v4_canary": True})
        self.assertEqual(n, 1)
        rows = memory.recent_messages(sid, limit=2, with_meta=True)
        self.assertEqual(rows[-1]["content"], "像年糕啊。")
        self.assertIn("v4_canary", rows[-1]["meta"])
        self.assertEqual(rows[0]["content"], "今天路上看到一只猫")


if __name__ == "__main__":
    unittest.main()
