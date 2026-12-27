"""识图成功但她说"图没显示"：要用识图结果重生成。"""
from __future__ import annotations
import datetime
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts


class T(TempDbMixin, unittest.TestCase):
    def test_detection(self):
        self.assertTrue(any(w in "你发的图我这边没显示出来，是个什么" for w in ts.IMAGE_MISS_WORDS))
        self.assertFalse(any(w in "这表情挺好笑" for w in ts.IMAGE_MISS_WORDS))

    def test_remake_when_image_missed(self):
        # 模拟：识图成功，但模型第一句说没看到 → 第二次用识图结果重写
        replies = iter(["你发的图我这边没显示出来，是个什么？", "这表情，像不像半夜赶作业的我"])
        with patch.object(ts, "llm_chat", side_effect=lambda *a, **k: next(replies)), \
             patch.object(ts, "vision_analyze", return_value={"description": "一个黄色卡通形象趴在桌前", "sticker": True}):
            r = ts.reply("看看这个", history=[], trace=False, session_id="qq_img",
                         direct=True, image="data:image/png;base64,x", image_hint="sticker",
                         now_dt=datetime.datetime(2026, 12, 14, 23, 0))
        self.assertIn("表情", r["reply"])
        self.assertNotIn("没显示", r["reply"])

    def test_normal_image_reply_untouched(self):
        with patch.object(ts, "llm_chat", return_value="这表情挺好笑"), \
             patch.object(ts, "vision_analyze", return_value={"description": "一个黄色卡通形象", "sticker": True}):
            r = ts.reply("看看这个", history=[], trace=False, session_id="qq_img2",
                         direct=True, image="data:image/png;base64,x", image_hint="sticker")
        self.assertEqual(r["reply"], "这表情挺好笑")


if __name__ == "__main__":
    unittest.main()
