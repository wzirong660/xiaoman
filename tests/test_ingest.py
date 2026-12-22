"""语料采样：清洗、解析、留出比例。"""
from __future__ import annotations
import importlib.util
import sys
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
spec = importlib.util.spec_from_file_location("ingest", R / "scripts/ingest_corpus.py")
ing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ing)


class T(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(ing.clean("我 喜欢 运动 ， 在 同 一 家 公司"), "我喜欢运动，在同一家公司")
        self.assertEqual(ing.clean("小度， 你看"), "小度，你看")
        self.assertEqual(ing.clean("  你好  \t世界 "), "你好世界")

    def test_parse_dulemon(self):
        turns, mem = ing._parse_dl_conversation([
            "Usr: 小度 ， 你看我今天的篮球比赛了么\tU6",
            "Bot: 看 了 ， 你 太 厉害 了",
        ])
        self.assertEqual(len(turns), 2)
        self.assertEqual(turns[0]["role"], "user")
        self.assertEqual(turns[0]["text"], "小度，你看我今天的篮球比赛了么")
        self.assertEqual(mem[0]["ref"], "U6")

    def test_holdout_split_deterministic(self):
        ks = [ing.hkey(str(i)) for i in range(200)]
        held = sum(1 for k in ks if ing.holdout(k))
        self.assertTrue(30 <= held <= 60)          # 大约 20%
        self.assertEqual(ing.hkey("x"), ing.hkey("x"))


if __name__ == "__main__":
    unittest.main()
