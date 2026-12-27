"""她的人生故事库：够 50 条、能挑、能注入提示词。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain import her_stories

class T(unittest.TestCase):
    def test_count(self):
        self.assertGreaterEqual(len(her_stories.STORIES), 50)
        self.assertEqual(len({s["id"] for s in her_stories.STORIES}), len(her_stories.STORIES))
    def test_pick(self):
        s = her_stories.pick("你以前为什么学画", 2, seen=[], seed=1)
        self.assertIsNotNone(s); self.assertIn("[你以前的一件事", her_stories.block(s))
    def test_seen(self):
        seen=[s["id"] for s in her_stories.STORIES]
        self.assertIsNone(her_stories.pick("以前", 2, seen=seen))
