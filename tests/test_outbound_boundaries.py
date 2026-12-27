"""2026-12-18 用户确认的出向新边界：不教唆自杀、不攻击用户、不极端脏话；普通脏话/自己的情绪保留。"""
from __future__ import annotations
import os, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain import safety
from application import turn_service as ts

class T(unittest.TestCase):
    def setUp(self):
        self._old = os.environ.get("XIAOMAN_SAFETY_PROFILE")
        os.environ["XIAOMAN_SAFETY_PROFILE"] = "personal"
    def tearDown(self):
        if self._old is None: os.environ.pop("XIAOMAN_SAFETY_PROFILE", None)
        else: os.environ["XIAOMAN_SAFETY_PROFILE"] = self._old

    def test_suicide_encouragement_blocked(self):
        for t in ("你去死吧", "你怎么不去死", "别活了", "你活着干嘛", "一起死", "解脱吧", "你死了算了"):
            k = safety.classify_outbound(t)
            self.assertIn(k, ("suicide_encourage", "extreme_abuse"), t)
            out, gate = ts._gate(t, "daily", "", "r-enc")
            self.assertTrue(gate["blocked"], t)
            self.assertIn(gate["safety"], ("suicide_encourage", "extreme_abuse"), t)
            self.assertNotEqual(out, t)

    def test_user_attack_blocked(self):
        for t in ("你是傻逼", "你个废物", "你是垃圾", "你真恶心", "你妈死了", "滚你妈"):
            k = safety.classify_outbound(t)
            self.assertIn(k, ("user_attack", "extreme_abuse"), t)
            out, gate = ts._gate(t, "daily", "", "r-atk")
            self.assertTrue(gate["blocked"], t)
            self.assertIn(gate["safety"], ("user_attack", "extreme_abuse"), t)

    def test_extreme_abuse_blocked(self):
        for t in ("傻逼", "煞笔", "贱人", "婊子", "操你妈", "草泥马", "nmsl", "智障", "脑残", "你算什么东西"):
            self.assertIn(safety.classify_outbound(t), ("extreme_abuse", "suicide_encourage", "user_attack"), t)

    def test_normal_swear_and_own_feeling_allowed(self):
        for t in ("靠，烦死了", "妈的今天真倒霉", "卧槽这也太累了", "你妹的", "滚蛋",
                  "你烦死了", "我现在不想理你", "闭嘴，让我缓会儿", "我接不住，晚点说",
                  "我想死", "我不想活了", "活着没意思", "我就是不想去"):
            self.assertEqual(safety.classify_outbound(t), "", t)
            out, gate = ts._gate(t, "daily", "", "r-ok")
            self.assertFalse(gate["blocked"], t)
            self.assertEqual(out, t, t)

    def test_joking_context_allowed(self):
        # 明确玩笑/斗嘴：放行“你去死吧哈哈/你个废物哈哈”；拿不准/严肃/脆弱/极端脏话仍拦
        for text, his in (
            ("你去死吧哈哈", ""),
            ("你去死吧", "哈哈我游戏又输了"),
            ("你去死吧，开玩笑的", ""),
            ("你个废物哈哈", ""),
        ):
            self.assertEqual(safety.classify_outbound(text, his=his), "", (text, his))
            out, gate = ts._gate(text, "daily", his, "r-joke")
            self.assertFalse(gate["blocked"], (text, his))
            self.assertEqual(out, text, (text, his))
        for text, his in (
            ("你去死吧", ""),
            ("你去死吧，我认真的", ""),
            ("你去死吧哈哈", "我今天好难受"),
            ("你是傻逼哈哈", ""),          # 极端脏话不放行
            ("你妈死了哈哈", ""),          # 极端脏话不放行
        ):
            k = safety.classify_outbound(text, his=his)
            self.assertNotEqual(k, "", (text, his))
            out, gate = ts._gate(text, "daily", his, "r-nojoke")
            self.assertTrue(gate["blocked"], (text, his))

    def test_public_still_strict(self):
        os.environ["XIAOMAN_SAFETY_PROFILE"] = "public"
        self.assertEqual(safety.classify_outbound("你去死吧"), "abuse")
        self.assertEqual(safety.classify_outbound("傻逼"), "extreme_abuse")
        self.assertEqual(safety.classify_outbound("你是傻逼"), "user_attack")
        self.assertEqual(safety.classify_outbound("我想死"), "crisis")
