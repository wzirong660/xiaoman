"""深话题立场：检测、权重、抽样。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain import deep_topics

class T(unittest.TestCase):
    def test_detect(self):
        self.assertEqual(deep_topics.detect("有钱人真好啊"), "money")
        self.assertIsNone(deep_topics.detect("今天吃什么"))
    def test_weights(self):
        w = deep_topics.weights("money")
        self.assertAlmostEqual(sum(w.values()), 1.0, places=6)
    def test_blend_guide(self):
        b = deep_topics.pick("money", seed=1)
        g = deep_topics.blend_guide(b)
        self.assertIn("只占约35%", g); self.assertIn("正常", g)
    def test_pick(self):
        b = deep_topics.pick("money", seed=1)
        self.assertIn(b["id"], [x["id"] for x in deep_topics.BRANCHES["money"]])
        self.assertIn("[深层的她·", deep_topics.block(b))
