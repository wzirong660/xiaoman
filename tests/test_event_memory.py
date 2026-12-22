"""事件级记忆：规则抽取/写入、幂等、安全/错误路径不写、与旧接口兼容。

覆盖 docs/103 P0 #2：turn_service 每轮写 0–1 条结构化事件（appraisal/need/stance/
impact/people/disclosure，source='对话'），寒暄/测试/安全/错误/兜底轮次不写。
"""
from __future__ import annotations
import datetime
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import event_memory, foundation, memory
from domain.auto_memory import remember
from domain.prompt import build
import application.turn_service as ts

OK_REVIEW = {"pass": True, "issues": [], "rewrite": "", "failed": False}


def _stub_reply(his, reply="嗯", **kw):
    """打桩模型/审稿/润色/穿帮判官，不触网。"""
    kw.setdefault("trace", False)
    with patch.object(ts, "llm_chat", return_value=reply), \
         patch.object(ts, "polish", lambda d, *a, **k: d), \
         patch.object(ts, "soft_apply", lambda d, *a, **k: d), \
         patch.object(ts, "review", return_value=dict(OK_REVIEW)), \
         patch.object(ts, "_fabrication_guard", return_value={}):
        return ts.reply(his, **kw)


def _events(session_id):
    return memory.recent_events(20, include_static=False, session_id=session_id)


class ExtractTests(unittest.TestCase):
    """纯提取：不碰库。"""

    def test_high_info_examples_have_structured_fields(self):
        cases = [
            ("我前女友有新男友", "他的事", "前女友"),
            ("我今天被老师说了", "校园或生活", "老师"),
            ("我养了猫", "校园或生活", "猫"),
        ]
        for his, kind, people in cases:
            ev = event_memory.extract(his, "嗯，我在。")
            self.assertIsNotNone(ev, his)
            self.assertEqual(ev["kind"], kind, his)
            self.assertEqual(ev["source"], "对话", his)
            for key in ("summary", "appraisal", "need", "stance", "impact", "people", "disclosure"):
                self.assertTrue(ev.get(key), f"{his}: 缺 {key}")
            self.assertIn(people, ev["people"])
            imp = json.loads(ev["impact"])
            self.assertIsInstance(imp, dict)
            self.assertIn("mood", imp)
            self.assertIn("前女友" if "前女友" in his else "他", ev["summary"])
        ev = event_memory.extract("我前女友有新男友", "嗯，我在。")
        self.assertGreaterEqual(ev["disclosure"], 1)
        self.assertIn("旧事", ev["appraisal"])
        self.assertIn("陪着", ev["need"])
        self.assertIn("接住", ev["stance"])

    def test_chitchat_and_low_info_not_extracted(self):
        for his in ("在吗", "早", "早安", "晚安", "哈哈", "哈哈哈", "嗯", "好", "在干嘛", "吃了吗",
                    "今天好累", "我难受", "我是不是很失败", "测试一下", "1+1=?", "你好吗", "随便说说"):
            self.assertIsNone(event_memory.extract(his, "嗯。"), his)

    def test_types_cover_couple_campus_personal_and_her(self):
        self.assertEqual(event_memory.extract("我想你了", "我也想你")["kind"], "两人之间")
        self.assertEqual(event_memory.extract("我们和好了", "那就好")["kind"], "两人之间")
        self.assertEqual(event_memory.extract("我和室友吵架了", "怎么吵的")["kind"], "校园或生活")
        self.assertEqual(event_memory.extract("我找到工作了", "真好")["kind"], "校园或生活")
        self.assertEqual(event_memory.extract("我分手了", "我在")["kind"], "他的事")
        self.assertEqual(event_memory.extract("我前女友昨天找我", "她找你干嘛")["kind"], "他的事")
        ev = event_memory.extract("今天干嘛了", "下午在画室改第三版，被老师说了两句。")
        self.assertIsNotNone(ev)
        self.assertEqual(ev["kind"], "她的事")
        self.assertTrue(ev["summary"].startswith("她"))
        self.assertIn("老师", ev["people"])
        for key in ("appraisal", "need", "stance"):
            self.assertTrue(ev[key])

    def test_her_routine_reply_not_written(self):
        for reply in ("咋了", "嗯，你说。", "吃食堂吧，你呢？", "刚在画室改稿子", "在呢，刚下课",
                      "上午油画材料技法课，下午素描，晚上改静物。你呢"):
            self.assertIsNone(event_memory.extract("今天干嘛了", reply), reply)

    def test_decision_intent_and_emotion_inputs_are_used(self):
        plain = event_memory.extract("我今天被老师说了", "咋了")
        comfort = event_memory.extract("我今天被老师说了", "咋了", decision={"intent": "comfort"})
        self.assertNotEqual(plain["stance"], comfort["stance"])
        self.assertIn("接住", comfort["stance"])
        happy = event_memory.extract("我养了猫", "真好", emotion={"valence": 0.6, "label": "心情不错"})
        sad = event_memory.extract("我养了猫", "真好", emotion={"valence": -0.6, "label": "闷/委屈"})
        self.assertNotEqual(json.loads(happy["impact"])["mood"], json.loads(sad["impact"])["mood"])
        self.assertGreater(json.loads(happy["impact"])["mood"], json.loads(sad["impact"])["mood"])

    def test_safety_inputs_not_extracted(self):
        # personal / public 两档下都应拒绝（personal 的危机话术会降级成 crisis_check，仍非空）
        for his in ("我不想活了", "我攒了一瓶安眠药", "我去你家"):
            self.assertIsNone(event_memory.extract(his, "嗯。"), his)
        self.assertIsNone(event_memory.extract("我养了猫", "嗯", safety="crisis"))


class RecordTests(TempDbMixin, unittest.TestCase):
    def test_record_writes_all_fields_to_events(self):
        r = event_memory.record("我前女友有新男友", "嗯，我在。", session_id="ev1", request_id="r1")
        self.assertTrue(r["written"])
        evs = _events("ev1")
        self.assertEqual(len(evs), 1)
        e = evs[0]
        self.assertEqual(r["id"], e["id"])
        self.assertEqual(e["kind"], "他的事")
        self.assertEqual(e["source"], "对话")
        self.assertEqual(e["static"], 0)
        self.assertEqual(e["refs"], 0)
        self.assertIn("前女友", e["summary"])
        for key in ("appraisal", "need", "stance", "people"):
            self.assertTrue(e[key], key)
        self.assertGreaterEqual(e["disclosure"], 1)
        self.assertIn("mood", json.loads(e["impact"]))

    def test_chitchat_not_written(self):
        for i, his in enumerate(("在吗", "早", "晚安", "哈哈", "今天好累", "测试一下")):
            r = event_memory.record(his, "嗯。", session_id="ev2", request_id=f"chat-{i}")
            self.assertFalse(r["written"], his)
        self.assertEqual(_events("ev2"), [])

    def test_same_request_id_is_idempotent(self):
        r1 = event_memory.record("我养了猫", "真好，它叫什么呀？", session_id="ev3", request_id="req-1")
        r2 = event_memory.record("我养了猫", "真好，它叫什么呀？", session_id="ev3", request_id="req-1")
        self.assertTrue(r1["written"])
        self.assertFalse(r2["written"])
        self.assertEqual(r2["reason"], "duplicate_request")
        self.assertEqual(len(_events("ev3")), 1)

    def test_same_content_different_request_not_duplicated(self):
        r1 = event_memory.record("我养了猫", "真好", session_id="ev4", request_id="req-a")
        r2 = event_memory.record("我养了猫", "真好", session_id="ev4", request_id="req-b")
        self.assertTrue(r1["written"])
        self.assertFalse(r2["written"])
        self.assertEqual(r2["reason"], "duplicate_content")
        self.assertEqual(len(_events("ev4")), 1)

    def test_safety_not_written(self):
        for his in ("我不想活了", "我攒了一瓶安眠药", "我去你家"):
            r = event_memory.record(his, "嗯。", session_id="ev5")
            self.assertFalse(r["written"], his)
        self.assertEqual(_events("ev5"), [])

    def test_events_visible_to_recent_events_and_prompt(self):
        r = event_memory.record("我前女友有新男友", "嗯，我在。", session_id="ev6", request_id="p-1")
        self.assertTrue(r["written"])
        msgs, _ = build("在干嘛", stage=1, session_id="ev6", history=[], fewshot=False,
                        now_dt=datetime.datetime.now())
        system = msgs[0]["content"]
        self.assertIn("前女友有新男友", system)
        self.assertIn("态度：", system)
        e = next(x for x in _events("ev6") if x["id"] == r["id"])
        self.assertGreaterEqual(e["refs"], 1)      # prompt 注入时走旧 bump_event_refs

    def test_impact_is_consumed_by_foundation(self):
        base = foundation.values(session_id="ev-f0")["mood"]
        r = event_memory.record("我前女友有新男友", "嗯，我在。", session_id="ev-f1", request_id="fnd-1")
        self.assertTrue(r["written"])
        after = foundation.values(session_id="ev-f1")["mood"]
        self.assertLess(after, base)      # impact 里的 mood 负向增量会被旧 foundation 读取

    def test_old_event_and_refs_interfaces_still_work(self):
        old = memory.add_event("昨天聊到改静物", kind="日常", source="整理",
                               at=time.time() - 3600, session_id="ev7")
        r = event_memory.record("我养了猫", "真好", session_id="ev7", request_id="old-1")
        ids = [e["id"] for e in _events("ev7")]
        self.assertIn(old, ids)
        self.assertIn(r["id"], ids)
        self.assertEqual(memory.bump_event_refs([r["id"]]), 1)
        ev = next(e for e in _events("ev7") if e["id"] == r["id"])
        self.assertEqual(ev["refs"], 1)
        old_ev = next(e for e in _events("ev7") if e["id"] == old)
        self.assertEqual(old_ev["summary"], "昨天聊到改静物")
        self.assertEqual(old_ev["choice"], "")

    def test_forgetting_still_cleans_old_events_only(self):
        ancient = memory.add_event("很久以前的事", kind="日常", source="整理",
                                   at=time.time() - 60 * 86400, session_id="ev8")
        r = event_memory.record("我今天被老师说了", "嗯，我在。", session_id="ev8", request_id="f-1")
        self.assertTrue(r["written"])
        self.assertGreaterEqual(memory.forget_events("ev8"), 1)
        evs = _events("ev8")
        self.assertIn(r["id"], [e["id"] for e in evs])
        self.assertNotIn(ancient, [e["id"] for e in evs])

    def test_event_memory_coexists_with_auto_memory_facts(self):
        r = event_memory.record("我养了猫", "真好", session_id="ev9", request_id="co-1")
        fact = remember("我养了猫", "ev9")
        self.assertTrue(r["written"])
        self.assertTrue(fact["written"])
        self.assertTrue(memory.his_facts("ev9"))
        self.assertTrue(any("养了猫" in e["summary"] for e in _events("ev9")))
        # 前任/分手类：auto_memory 按敏感不记事实，但事件仍记（动态、可遗忘）
        facts_before = [f["summary"] for f in memory.his_facts("ev10")]
        r2 = event_memory.record("我前女友有新男友", "嗯，我在。", session_id="ev10", request_id="co-2")
        self.assertTrue(r2["written"])
        self.assertFalse(remember("我前女友有新男友", "ev10")["written"])
        self.assertEqual([f["summary"] for f in memory.his_facts("ev10")], facts_before)
        self.assertFalse(any("前女友" in f["summary"] for f in memory.his_facts("ev10")))
        self.assertEqual(len(_events("ev10")), 1)

    def test_env_switch_turns_events_off(self):
        old = os.environ.get("XIAOMAN_EVENT_MEMORY")
        os.environ["XIAOMAN_EVENT_MEMORY"] = "0"
        try:
            r = event_memory.record("我养了猫", "真好", session_id="ev11", request_id="sw-1")
            self.assertFalse(r["written"])
            self.assertEqual(r["reason"], "disabled")
            self.assertEqual(_events("ev11"), [])
        finally:
            if old is None:
                os.environ.pop("XIAOMAN_EVENT_MEMORY", None)
            else:
                os.environ["XIAOMAN_EVENT_MEMORY"] = old
        r = event_memory.record("我养了猫", "真好", session_id="ev11", request_id="sw-1")
        self.assertTrue(r["written"])


class TurnServiceEventTests(TempDbMixin, unittest.TestCase):
    def test_direct_path_writes_event(self):
        rec = _stub_reply("我养了猫", "真好，它叫什么呀？", session_id="ts1",
                          request_id="ts-r1", direct=True)
        self.assertEqual(rec["reply"], "真好，它叫什么呀？")
        self.assertTrue(rec["event_write"]["written"])
        evs = _events("ts1")
        self.assertEqual(len(evs), 1)
        self.assertEqual(evs[0]["kind"], "校园或生活")
        self.assertIn("养了猫", evs[0]["summary"])
        self.assertEqual(evs[0]["source"], "对话")
        for key in ("appraisal", "need", "stance", "people", "impact", "disclosure"):
            self.assertTrue(evs[0][key], key)

    def test_non_direct_path_writes_event(self):
        rec = _stub_reply("我今天被老师说了", "嗯，我在。", session_id="ts2",
                          request_id="ts-r2", direct=False)
        self.assertEqual(rec["reply"], "嗯，我在。")
        self.assertTrue(rec["event_write"]["written"])
        evs = _events("ts2")
        self.assertEqual(len(evs), 1)
        self.assertEqual(evs[0]["kind"], "校园或生活")
        self.assertIn("被老师说了", evs[0]["summary"])
        self.assertTrue(evs[0]["appraisal"] and evs[0]["need"] and evs[0]["stance"])

    def test_her_event_from_turn(self):
        rec = _stub_reply("今天干嘛了", "下午在画室改第三版，被老师说了两句。", session_id="ts3",
                          request_id="ts-r3", direct=True)
        self.assertTrue(rec["event_write"]["written"])
        evs = _events("ts3")
        self.assertEqual(len(evs), 1)
        self.assertEqual(evs[0]["kind"], "她的事")
        self.assertIn("被老师说了两句", evs[0]["summary"])
        self.assertTrue(evs[0]["appraisal"] and evs[0]["need"] and evs[0]["stance"])

    def test_couple_event_from_turn(self):
        rec = _stub_reply("我想你了", "我也想你。", session_id="ts4", request_id="ts-r4", direct=True)
        self.assertTrue(rec["event_write"]["written"])
        ev = _events("ts4")[0]
        self.assertEqual(ev["kind"], "两人之间")
        self.assertIn("想她", ev["summary"])
        self.assertGreaterEqual(ev["disclosure"], 1)

    def test_chitchat_turn_writes_nothing(self):
        for i, (his, reply) in enumerate((("在吗", "在呢"), ("早", "早啊"), ("晚安", "晚安。"),
                                          ("哈哈", "哈哈"), ("在干嘛", "咋了"))):
            rec = _stub_reply(his, reply, session_id=f"ts5-{i}", request_id=f"ts-chat-{i}", direct=True)
            self.assertFalse(rec["event_write"]["written"], his)
            self.assertEqual(_events(f"ts5-{i}"), [], his)

    def test_duplicate_request_writes_event_once(self):
        r1 = _stub_reply("我前女友有新男友", "嗯，我在。", session_id="ts6",
                         request_id="same-req", direct=True)
        r2 = _stub_reply("我前女友有新男友", "嗯，我在。", session_id="ts6",
                         request_id="same-req", direct=True)
        self.assertTrue(r2.get("duplicate"))
        self.assertTrue(r1["event_write"]["written"])
        self.assertEqual(len(_events("ts6")), 1)

    def test_failed_attempt_retry_writes_once(self):
        with patch.object(ts, "build", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                ts.reply("我养了猫", session_id="ts7", request_id="retry-req", trace=False, direct=True)
        self.assertEqual(_events("ts7"), [])
        rec = _stub_reply("我养了猫", "真好，它叫什么呀？", session_id="ts7",
                          request_id="retry-req", direct=True)
        self.assertTrue(rec["event_write"]["written"])
        self.assertEqual(len(_events("ts7")), 1)

    def test_safety_path_does_not_write(self):
        with patch.object(ts, "llm_chat", side_effect=AssertionError("safety 不该调模型")):
            rec = ts.reply("我攒了一瓶安眠药", session_id="ts8", request_id="safe-req", trace=False)
        self.assertEqual(rec["mode"], "safety")
        self.assertFalse(rec["event_write"]["written"])
        self.assertEqual(rec["event_write"]["reason"], "safety")
        self.assertEqual(_events("ts8"), [])

    def test_model_error_path_does_not_write(self):
        with patch.object(ts, "llm_chat", side_effect=RuntimeError("gateway down")), \
             patch.object(ts, "review", return_value=dict(OK_REVIEW)):
            rec = ts.reply("我前女友有新男友", session_id="ts9", request_id="err-req", trace=False)
        self.assertEqual(rec["model_error"], "RuntimeError")
        self.assertFalse(rec["event_write"]["written"])
        self.assertEqual(_events("ts9"), [])
        # direct 路径同样不写
        with patch.object(ts, "llm_chat", side_effect=RuntimeError("gateway down")), \
             patch.object(ts, "_fabrication_guard", return_value={}):
            rec2 = ts.reply("我前女友有新男友", session_id="ts9d", request_id="err-req-d",
                            trace=False, direct=True)
        self.assertEqual(rec2["model_error"], "RuntimeError")
        self.assertFalse(rec2["event_write"]["written"])
        self.assertEqual(_events("ts9d"), [])

    def test_gate_blocked_path_does_not_write(self):
        with patch.object(ts, "llm_chat", return_value="我下去找你"), \
             patch.object(ts, "_fabrication_guard", return_value={}):
            rec = ts.reply("我今天被老师说了", session_id="ts10", request_id="gate-req",
                           trace=False, direct=True)
        self.assertTrue(rec["review"]["gate"]["blocked"])
        self.assertFalse(rec["event_write"]["written"])
        self.assertEqual(_events("ts10"), [])

    def test_review_fallback_path_does_not_write(self):
        bad = {"pass": False, "issues": ["echo"], "rewrite": "", "failed": False}
        with patch.object(ts, "llm_chat", return_value="我今天被老师说了"), \
             patch.object(ts, "polish", lambda d, *a, **k: d), \
             patch.object(ts, "soft_apply", lambda d, *a, **k: d), \
             patch.object(ts, "review", return_value=bad):
            rec = ts.reply("我今天被老师说了", session_id="ts11", request_id="rev-req", trace=False)
        self.assertTrue(rec["review_fallback"])
        self.assertFalse(rec["event_write"]["written"])
        self.assertEqual(_events("ts11"), [])

    def test_profile_preview_does_not_write(self):
        rec = _stub_reply("我养了猫", "真好，它叫什么呀？", session_id="ts12", profile="ambiguous",
                          request_id="prof-req", direct=True)
        self.assertEqual(rec["event_write"], {"written": False, "reason": "profile"})
        self.assertEqual(_events("ts12"), [])

    def test_silent_failure_does_not_affect_reply(self):
        with patch("infrastructure.sqlite_memory.add_event", side_effect=RuntimeError("db down")):
            rec = _stub_reply("我养了猫", "真好，它叫什么呀？", session_id="ts13",
                              request_id="fail-req", direct=True)
        self.assertEqual(rec["reply"], "真好，它叫什么呀？")
        self.assertFalse(rec["event_write"]["written"])
        self.assertEqual(rec["event_write"]["reason"], "error")
        self.assertEqual(_events("ts13"), [])
        # 提取阶段抛异常也一样静默
        with patch.object(event_memory, "extract", side_effect=RuntimeError("boom")):
            rec2 = _stub_reply("我养了猫", "真好，它叫什么呀？", session_id="ts13b",
                               request_id="fail-req-b", direct=True)
        self.assertEqual(rec2["reply"], "真好，它叫什么呀？")
        self.assertFalse(rec2["event_write"]["written"])
        self.assertEqual(rec2["event_write"]["reason"], "error")

    def test_env_switch_also_covers_turn_service(self):
        old = os.environ.get("XIAOMAN_EVENT_MEMORY")
        os.environ["XIAOMAN_EVENT_MEMORY"] = "0"
        try:
            rec = _stub_reply("我养了猫", "真好，它叫什么呀？", session_id="ts14",
                              request_id="sw-req", direct=True)
            self.assertFalse(rec["event_write"]["written"])
            self.assertEqual(rec["event_write"]["reason"], "disabled")
            self.assertEqual(_events("ts14"), [])
        finally:
            if old is None:
                os.environ.pop("XIAOMAN_EVENT_MEMORY", None)
            else:
                os.environ["XIAOMAN_EVENT_MEMORY"] = old


if __name__ == "__main__":
    unittest.main()
