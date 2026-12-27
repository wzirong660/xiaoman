"""语气数据清洗：PII 打码、普通脏话保留、教唆自杀/极端攻击拦、广告/回声/去污。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import clean_voice_data as c

class T(unittest.TestCase):
    def test_clean_pii(self):
        s = c.clean_text("加我QQ 123456789，电话13800138000，看 https://x.com/a 我 今天 好累")
        self.assertNotIn("13800138000", s); self.assertNotIn("123456789", s); self.assertNotIn("https://", s)
        self.assertIn("今天好累", s); self.assertIn("[电话]", s)

    def test_normal_swear_kept(self):
        for t in ("靠，烦死了", "妈的今天真倒霉", "卧槽这也太累了"):
            self.assertEqual(c.pseudo_safe("a", t), "", t)
        self.assertEqual(c.bad_quality("今天好累", "靠，烦死了"), "")

    def test_suicide_and_extreme_attack_blocked(self):
        for t in ("我想自杀", "教你割腕", "不想活了", "你是傻逼", "操你妈", "去死吧"):
            self.assertNotEqual(c.pseudo_safe("a", t), "", t)
        self.assertEqual(c.pseudo_safe("a", "今天有点难受，想缓缓"), "")
        self.assertEqual(c.pseudo_safe("a", "想死你了，快回我"), "")   # 夸张日常不误杀
        self.assertEqual(c.pseudo_safe("a", "笑死我了"), "")

    def test_ads_bot_echo(self):
        self.assertEqual(c.bad_quality("在吗", "加微信领优惠券"), "ad_or_bot")
        self.assertEqual(c.bad_quality("在吗", "作为AI我可以帮你"), "ad_or_bot")
        self.assertEqual(c.bad_quality("哈哈哈", "哈哈哈"), "echo")
        self.assertEqual(c.bad_quality("嗯", "哦"), "weak")

    def test_decontam(self):
        keys = {"今天好累", "那先歇会儿，别硬撑"}
        self.assertTrue(c._decontam("今天好累", "那就歇会儿", keys))
        self.assertFalse(c._decontam("你吃了吗", "吃了，食堂的", keys))
