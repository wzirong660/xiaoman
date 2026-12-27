"""决策层与事后兜底不再对冲；六道 fix 真的带着草稿重写。

对应 2026-12-10 外部评审必须修 #5 与建议 #1/#2/#3：
- plan() 曾要求句子里有"我"才算他在说难受，把"今天好累/累死了/心情不好"全漏了；
- plan() 注入"你也短、别追问"的同一轮，_half_step 会逼她"补一个真问题"；
- 六道 fix 曾只发 msgs+nudge，草稿从未进上下文，"把上面那句重写"在模型视角指向他说的话。
"""
import sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts
from domain import decision


class ComfortDetection(TempDbMixin, unittest.TestCase):
    def test_distress_without_first_person_is_caught(self):
        # 中文说难受常常不带"我"，而"今天好累"正是 docs/10 的验收探针第一条
        for his in ("今天好累", "累死了", "心情不好", "烦死了", "好累"):
            with self.subTest(his=his):
                p = decision.plan(his)
                self.assertTrue(p["comfort"], his)
                self.assertIn("先接住", p["hint"])

    def test_first_person_still_caught(self):
        for his in ("我难受", "我有点撑不住", "我被骂了"):
            with self.subTest(his=his):
                self.assertTrue(decision.plan(his)["comfort"])

    def test_questions_about_her_are_not_his_distress(self):
        for his in ("你是不是画烦了", "你烦不烦", "你累吗"):
            with self.subTest(his=his):
                self.assertFalse(decision.his_feeling(his))

    def test_plain_chat_is_not_distress(self):
        for his in ("在干嘛", "周末做什么", "今天没课干嘛"):
            with self.subTest(his=his):
                self.assertFalse(decision.plan(his)["comfort"])


class NoSameTurnContradiction(TempDbMixin, unittest.TestCase):
    def test_short_rule_yields_to_comfort(self):
        # "我难受"也是三个字：这时候要接住，不是要更短、更不是不许问
        p = decision.plan("我难受")
        self.assertIn("先接住", p["hint"])
        self.assertNotIn("别追问", p["hint"])
        self.assertFalse(p["short"])

    def test_short_rule_still_applies_to_plain_chat(self):
        p = decision.plan("嗯")
        self.assertIn("你也短", p["hint"])
        self.assertTrue(p["short"])

    def test_dead_end_respects_plan_short(self):
        # plan 说了"别追问"，事后兜底就不能判它死胡同再逼她补一个问题
        self.assertTrue(decision.plan("嗯")["short"])
        self.assertFalse(ts._dead_end("在呢，你说", "嗯", decision.plan("嗯")))
        self.assertTrue(ts._dead_end("在呢，你说", "嗯"))   # 不传 plan 时行为不变
        # 他在说难受时 plan 不判 short（短句规则让位给情绪），兜底照常工作
        self.assertFalse(decision.plan("我难受")["short"])

    def test_half_step_skipped_when_plan_says_short(self):
        with patch.object(ts, "llm_chat", side_effect=AssertionError("plan 说短就不该重生成")):
            out = ts._half_step([{"role": "user", "content": "嗯"}], "在呢，你说", "嗯",
                                "deepseek", decision.plan("嗯"))
        self.assertFalse(out["hit"])


class SingleSourceOfTruth(TempDbMixin, unittest.TestCase):
    def test_word_lists_are_not_duplicated(self):
        # 同一条规则两份词表，迁移时无法判断谁说了算
        self.assertIs(ts.PAINT_WORDS, decision.PAINT_WORDS)
        self.assertIs(ts.COMFORT_WORDS, decision.COMFORT_WORDS)

    def test_his_feeling_delegates_to_domain(self):
        self.assertEqual(ts._his_feeling("今天好累"), decision.his_feeling("今天好累"))
        self.assertEqual(ts._his_feeling("你烦不烦"), decision.his_feeling("你烦不烦"))


class FixCarriesTheDraft(TempDbMixin, unittest.TestCase):
    MSGS = [{"role": "system", "content": "SYS"}, {"role": "user", "content": "在吗"}]

    def _capture(self, fn, *a, **k):
        seen = {}

        def spy(msgs, **kw):
            seen["msgs"] = msgs
            return "改好的那句"

        with patch.object(ts, "llm_chat", side_effect=spy):
            out = fn(*a, **k)
        return out, seen.get("msgs")

    def test_rewrite_puts_draft_in_context(self):
        out, msgs = self._capture(ts._rewrite, self.MSGS, "刚下课，累死了", "（改一下）", "deepseek")
        self.assertEqual(out, "改好的那句")
        last = msgs[-1]["content"]
        self.assertIn("刚下课，累死了", last)   # 草稿必须进上下文
        self.assertIn("（改一下）", last)

    def test_topic_fix_sends_her_draft_not_just_the_nudge(self):
        out, msgs = self._capture(ts._topic_fix, self.MSGS, "在吗", "刚在画室改稿子", "deepseek")
        self.assertEqual(out, "改好的那句")
        self.assertIn("刚在画室改稿子", msgs[-1]["content"])

    def test_comfort_fix_sends_draft(self):
        out, msgs = self._capture(ts._comfort_fix, self.MSGS, "我难受", "怎么了", "deepseek")
        self.assertIn("怎么了", msgs[-1]["content"])

    def test_half_step_sends_draft(self):
        # "知道了"：≤8 字、不含"我/咱/咋/啥"、不以吗呢吧么结尾 → 判死胡同
        with patch.object(ts, "llm_chat", return_value="知道了，我刚洗完澡") as m:
            r = ts._half_step(self.MSGS, "知道了", "嗯", "deepseek")
        self.assertTrue(r["regenerated"])
        self.assertIn("知道了", m.call_args.args[0][-1]["content"])

    def test_rewrite_swallows_model_failure(self):
        with patch.object(ts, "llm_chat", side_effect=RuntimeError("down")):
            self.assertEqual(ts._rewrite(self.MSGS, "原句", "（改）", "deepseek"), "")


if __name__ == "__main__":
    unittest.main()
