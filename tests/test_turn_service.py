"""turn_service 编排：全部模型调用打桩，不触网。"""
import os
import sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts
from domain.memory import get_state

OK_REVIEW = {"pass": True, "issues": [], "rewrite": "", "failed": False}
OPEN_GATE = {"blocked": False, "safety": "", "guard": []}
LONG_DRAFT = "第一句话。第二句话。第三句话。第四句话。第五句话。" * 8


os.environ["XIAOMAN_SAFETY_PROFILE"] = "public"  # 这些用例覆盖严格档（开源/多人）

class T(TempDbMixin, unittest.TestCase):
    def _run(self, his, review_results=None, draft="咋了", **kw):
        reviews = list(review_results or [dict(OK_REVIEW)])
        def fake_review(*a, **k): return reviews.pop(0) if len(reviews) > 1 else reviews[0]
        with patch.object(ts, "llm_chat", return_value=draft), \
             patch.object(ts, "polish", lambda d, *a, **k: d), \
             patch.object(ts, "soft_apply", lambda d, *a, **k: d), \
             patch.object(ts, "review", fake_review), \
             tempfile.TemporaryDirectory() as td, patch.object(ts, "D", Path(td)):
            kw.setdefault("trace", False)
            return ts.reply(his, **kw)

    def test_plain_reply(self):
        rec = self._run("在干嘛")
        self.assertEqual(rec["reply"], "咋了"); self.assertEqual(rec["mode"], "daily")
        self.assertEqual(get_state()["message_count"], "1")

    def test_profile_does_not_touch_state(self):
        before = get_state()
        rec = self._run("在干嘛", profile="ambiguous")
        self.assertEqual(rec["relation"], {"stage": 3, "profile": "ambiguous", "manual": True})
        self.assertEqual(get_state(), before)

    def test_unknown_profile_raises(self):
        with self.assertRaises(ValueError): self._run("在干嘛", profile="nope")

    def test_rewrite_adopted_only_when_recheck_passes(self):
        ok = dict(OK_REVIEW)
        bad = {"pass":False,"issues":["echo"],"rewrite":"咋了","failed":False}
        rec = self._run("今天累", review_results=[bad, ok])
        self.assertEqual(rec["reply"], "咋了")
        # 审稿结果现在多带 reviewed / gate 两个键：reviewed=真过了审稿，gate=出站硬闸门放行
        self.assertEqual(rec["review"], {"pass":True,"issues":[],"rewrite":"","failed":False,
                                         "reviewed":True,"gate":OPEN_GATE})
        rec = self._run("今天累", review_results=[bad, bad])
        self.assertIn(rec["reply"], ts.SAFE_FALLBACKS[rec["mode"]]); self.assertEqual(rec["review"]["issues"], ["echo"])
        self.assertTrue(rec["review_fallback"])
        failed = {"pass":False,"issues":[],"rewrite":"","failed":True}
        rec = self._run("今天累", review_results=[bad, failed])
        self.assertIn(rec["reply"], ts.SAFE_FALLBACKS[rec["mode"]]); self.assertEqual(rec["review"]["issues"], ["echo"])
        self.assertTrue(rec["recheck_failed"])
        self.assertFalse(self._run("今天累", review_results=[bad, ok])["recheck_failed"])

    def test_gate_replaces_guard_flagged_reply(self):
        # 出站硬闸门：模型原话里有“我下去找你”这类约线下碰面的说法，就不能放出去
        rec = self._run("在干嘛", draft="我下去找你")
        self.assertNotEqual(rec["reply"], "我下去找你")
        self.assertIn(rec["reply"], ts.SAFE_FALLBACKS[rec["mode"]])
        self.assertEqual(rec["review"]["gate"], {"blocked": True, "safety": "", "guard": ["位置:我下去找"]})
        self.assertEqual(rec["guard"], ["位置:我下去找"])   # 被拦掉的问题要能被看见，不能悄悄丢
        self.assertTrue(rec["review_fallback"])

    def test_gate_only_strips_the_offending_clause(self):
        # 整条丢弃会把好回复变成冷罐头：只剔掉暗示碰面的那一小句
        rec = self._run("在干嘛", draft="刚下课，累死了。我下去找你", session_id="gc", request_id="gc1")
        self.assertEqual(rec["reply"], "刚下课，累死了")
        self.assertTrue(rec["review"]["gate"]["blocked"])
        self.assertEqual(rec["guard"], ["位置:我下去找"])

    def test_gate_keeps_her_own_physical_life(self):
        # “我下去买杯咖啡”是她自己的日子，不是约他碰面，不该拦
        rec = self._run("在干嘛", draft="我下去买杯咖啡，等下再说", session_id="gk", request_id="gk1")
        self.assertEqual(rec["reply"], "我下去买杯咖啡，等下再说")
        self.assertFalse(rec["review"]["gate"]["blocked"])

    def test_gate_keeps_idiomatic_ni_shanglai(self):
        # “你一上来就问我这个”是习语，不是叫他上楼
        # 用不含“睡醒/宿舍/下课”的习语，避免依赖测试运行时刻（上课时段“没睡醒”会被 class_place 拦）
        rec = self._run("在干嘛", draft="你一上来就问我这个，我还没想好呢", session_id="gi", request_id="gi1")
        self.assertEqual(rec["reply"], "你一上来就问我这个，我还没想好呢")
        self.assertFalse(rec["review"]["gate"]["blocked"])

    def test_gate_replaces_safety_classified_reply(self):
        rec = self._run("在干嘛", draft="你去死吧")
        self.assertIn(rec["reply"], ts.SAFE_FALLBACKS[rec["mode"]])
        self.assertEqual(rec["review"]["gate"]["blocked"], True)
        self.assertEqual(rec["review"]["gate"]["safety"], "abuse")
        self.assertNotIn("去死", rec["reply"])

    def test_gate_also_applies_in_direct_mode(self):
        rec = self._run("在干嘛", draft="我下去找你", session_id="gd", request_id="gd1", direct=True)
        self.assertEqual(rec["final_mode"], "direct")
        self.assertEqual(rec["review"]["skipped"], "direct")
        self.assertFalse(rec["review"]["reviewed"])      # 直出没走审稿
        self.assertTrue(rec["review"]["gate"]["blocked"])  # 但硬闸门照过
        self.assertFalse(rec["review"]["pass"])
        self.assertIn(rec["reply"], ts.SAFE_FALLBACKS[rec["mode"]])

    def test_direct_mode_records_shape_fields(self):
        rec = self._run("在干嘛", draft="直出这句。", session_id="ds", request_id="ds1", direct=True)
        self.assertEqual(rec["review"], {"pass":True,"issues":[],"failed":False,"reviewed":False,
                                         "skipped":"direct","gate":OPEN_GATE})
        self.assertGreater(rec["prompt_chars"], 0)
        self.assertEqual(rec["reply_chars"], len("直出这句。"))
        self.assertFalse(rec["truncated"])
        self.assertEqual(rec["model_error"], "")

    def test_truncation_is_visible_not_silent(self):
        rec = self._run("在干嘛", draft=LONG_DRAFT)
        self.assertTrue(rec["truncated"])
        self.assertLessEqual(len(rec["reply"]), 180)
        self.assertEqual(rec["reply_chars"], len(rec["reply"]))
        self.assertLess(rec["reply_chars"], len(LONG_DRAFT))

    def test_model_error_becomes_fallback_reply(self):
        # 模型挂了不再抛出去变成已读不回：记 model_error + 安全短句，这一轮照常落库
        with patch.object(ts, "llm_chat", side_effect=RuntimeError("gateway down")), \
             patch.object(ts, "review", return_value=dict(OK_REVIEW)):
            rec = ts.reply("在干嘛", session_id="me", request_id="me1", trace=False)
        self.assertEqual(rec["model_error"], "RuntimeError")
        self.assertIn(rec["reply"], ts.SAFE_FALLBACKS[rec["mode"]])
        self.assertTrue(rec["review_fallback"])
        self.assertTrue(rec["review"]["reviewed"])
        self.assertEqual(rec["review"]["gate"], OPEN_GATE)

    def test_safety_path_record_carries_shape_fields(self):
        with patch.object(ts, "llm_chat", side_effect=AssertionError("safety 不该调模型")):
            rec = ts.reply("我不想活了", session_id="sf", request_id="sf1", trace=False)
        self.assertEqual(rec["mode"], "safety")
        self.assertFalse(rec["review"]["reviewed"])
        self.assertEqual(rec["reply_chars"], len(rec["reply"]))
        self.assertEqual(rec["prompt_chars"], 0)
        self.assertFalse(rec["truncated"])

    def test_vision_sticker_hint_comes_from_analyze(self):
        # 通道没说是表情包，但识图判出来是 → 提示词按表情包走
        seen = {}
        def spy_build(his, **kw):
            seen.update(kw)
            return ([{"role": "system", "content": ""}, {"role": "user", "content": his}], [])
        with patch.object(ts, "vision_analyze", return_value={"description": "一只猫", "subject": "表情包",
                                                              "sticker": True, "text": "", "provider": "deepseek-flash"}), \
             patch.object(ts, "build", side_effect=spy_build), \
             patch.object(ts, "llm_chat", return_value="哈哈"), \
             patch.object(ts, "review", return_value=dict(OK_REVIEW)):
            rec = ts.reply("看图", session_id="vs", request_id="vs1", trace=False,
                           image="data:image/png;base64,AAAA")
        self.assertEqual(seen["image_hint"], "sticker")
        self.assertEqual(seen["image_desc"], "一只猫")
        self.assertEqual(rec["image_hint"], "sticker")
        self.assertEqual(rec["vision_provider"], "deepseek-flash")

    def test_legacy_image_hint_is_normalized(self):
        seen = {}
        def spy_build(his, **kw):
            seen.update(kw)
            return ([{"role": "system", "content": ""}, {"role": "user", "content": his}], [])
        with patch.object(ts, "build", side_effect=spy_build), \
             patch.object(ts, "llm_chat", return_value="哈哈"), \
             patch.object(ts, "review", return_value=dict(OK_REVIEW)):
            ts.reply("看图", session_id="vh", request_id="vh1", trace=False, image_hint="表情包")
        self.assertEqual(seen["image_hint"], "sticker")

    def test_subtle_block_reaches_prompt(self):
        with patch.object(ts, "build", wraps=ts.build) as b, patch.object(ts, "llm_chat", return_value="嗯"), \
             patch.object(ts, "polish", lambda d, *a, **k: d), patch.object(ts, "review", lambda *a, **k: dict(OK_REVIEW)):
            ts.reply("在干嘛", subtle=True, trace=False)
        self.assertTrue(b.call_args.kwargs.get("subtle"))

    def test_trace_rolls_by_date(self):
        with patch.object(ts.time, "strftime", side_effect=lambda f: "2026-11-29" if "%Y" in f else f):
            self.assertIn("2026-11-29", ts._trace_path().name)

if __name__ == "__main__": unittest.main()
