"""睡眠闭环：sleep_log 事实来源 → energy 睡眠债 → nightly 梦的日间残留 + 到期复习旧事。

覆盖：
- sleep_log 记录/读取/跨天/合并/14 天保留/未知返回 None/坏数据兼容；旧窗口/模式行为不变；
- energy._sleep_model 优先读 same 昨夜 sleep_log（sleep_source="log"），没有/过期/坏数据才走代理；
- nightly 的 dream prompt 含今天日间残留、情绪、昨晚睡眠、到期旧事；只读选 2 条到期非静态事件
  （不 bump refs、不改阈值、不给 practice 加成）；能从当天消息时间推断 bed/wake 时写 sleep_log，
  推不全或 dry 就不写假数据；旧数据/坏数据不崩。
"""
from __future__ import annotations
import datetime
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import emotion, energy, memory, sleep
import scripts.nightly as nightly

DT = datetime.datetime
D = datetime.date


class SleepLogTest(TempDbMixin, unittest.TestCase):
    def test_record_read_and_hours(self):
        e = sleep.record_sleep("s-log", day="2026-12-16", bed="23:40", wake="07:20",
                               quality="睡得还行", source="bedtime")
        self.assertEqual(e["day"], "2026-12-16")
        self.assertEqual(e["bed"], "23:40")
        self.assertEqual(e["wake"], "07:20")
        self.assertEqual(e["quality"], "睡得还行")
        self.assertEqual(e["source"], "bedtime")
        self.assertEqual(e["hours"], 7.7)
        self.assertEqual(sleep.sleep_hours("23:40", "07:20"), 7.7)
        self.assertEqual(sleep.sleep_hours("00:30", "07:20"), 6.8)      # 跨午夜
        self.assertEqual(sleep.sleep_hours(e), 7.7)                    # 传整条记录
        self.assertIsNone(sleep.sleep_hours("bad", "07:20"))
        self.assertIsNone(sleep.sleep_hours("23:40", "23:40"))
        got = sleep.last_sleep("s-log", DT(2026, 12, 16, 9, 0))
        self.assertEqual(got["day"], "2026-12-16")
        self.assertEqual(got["hours"], 7.7)
        self.assertEqual(sleep.last_sleep("s-log", DT(2026, 12, 16, 23, 30))["bed"], "23:40")
        self.assertEqual(sleep.sleep_hours(session="s-log", now=DT(2026, 12, 16, 9, 0)), 7.7)
        raw = json.loads(memory.get_state("s-log")["sleep_log"])
        self.assertEqual(len(raw), 1)
        self.assertIn("sleep_log", memory.get_state("s-log"))

    def test_cross_day_and_same_last_night(self):
        sleep.record_sleep("s-cross", day="2026-12-15", bed="23:40", wake="07:20",
                           quality="睡得还行", source="manual")
        self.assertIsNotNone(sleep.last_sleep("s-cross", DT(2026, 12, 15, 9, 0)))
        # 12-16 没有当天记录：不能拿 12-15 的旧记录冒充“昨夜”
        self.assertIsNone(sleep.last_sleep("s-cross", DT(2026, 12, 16, 9, 0)))
        sleep.record_sleep("s-cross", day="2026-12-16", bed="03:00", wake="07:30",
                           quality="没睡好", source="manual")
        self.assertIsNone(sleep.last_sleep("s-cross", DT(2026, 12, 16, 3, 0)))    # 还没醒
        self.assertIsNone(sleep.last_sleep("s-cross", DT(2026, 12, 16, 7, 0)))    # 没到 wake
        self.assertEqual(sleep.last_sleep("s-cross", DT(2026, 12, 16, 9, 0))["bed"], "03:00")
        self.assertEqual(sleep.last_sleep("s-cross", DT(2026, 12, 16, 23, 30))["bed"], "03:00")
        self.assertIsNone(sleep.last_sleep("s-cross", DT(2026, 12, 17, 9, 0)))    # 12-17 不拿旧记录

    def test_update_merges_and_partial_record(self):
        first = sleep.record_sleep("s-upd", day="2026-12-16", bed="23:40", source="bedtime")
        self.assertIsNone(first["wake"])
        self.assertIsNone(first["hours"])
        self.assertIsNone(sleep.last_sleep("s-upd", DT(2026, 12, 16, 3, 0)))      # 还在夜里、wake 未知
        self.assertEqual(sleep.last_sleep("s-upd", DT(2026, 12, 16, 9, 0))["bed"], "23:40")
        second = sleep.record_sleep("s-upd", day="2026-12-16", wake="07:20",
                                    quality="睡得还行", source="nightly")
        self.assertEqual(second["bed"], "23:40")        # 已有字段保留
        self.assertEqual(second["wake"], "07:20")
        self.assertEqual(second["quality"], "睡得还行")
        self.assertEqual(second["source"], "nightly")
        self.assertEqual(second["hours"], 7.7)
        raw = json.loads(memory.get_state("s-upd")["sleep_log"])
        self.assertEqual(len(raw), 1)
        self.assertEqual(raw[0]["day"], "2026-12-16")

    def test_unknown_and_bad_data_compat(self):
        self.assertIsNone(sleep.last_sleep("s-none", DT(2026, 12, 16, 9, 0)))
        self.assertIsNone(sleep.record_sleep("s-none", day="2026-12-16"))          # 没数据不写
        self.assertIsNone(sleep.record_sleep("s-none", day="not-a-day", bed="23:40", wake="07:20"))
        self.assertIsNone(sleep.record_sleep("s-none", bed="bad", wake="worse"))
        self.assertNotIn("sleep_log", memory.get_state("s-none"))
        # 缺 key / 坏 JSON / 坏条目：按没有记录处理
        memory.set_state("sleep_log", "{bad json", session_id="s-bad")
        self.assertIsNone(sleep.last_sleep("s-bad", DT(2026, 12, 16, 9, 0)))
        memory.set_state("sleep_log", json.dumps(
            [42, {"day": "bad"}, {"day": "2026-12-16", "bed": "25:99", "wake": "07:20",
                                  "quality": "没睡好"}], ensure_ascii=False), session_id="s-bad")
        got = sleep.last_sleep("s-bad", DT(2026, 12, 16, 9, 0))
        self.assertEqual(got["quality"], "没睡好")
        self.assertIsNone(got["bed"])                   # 坏时间当未知
        self.assertIsNone(got["hours"])                 # bed 未知就不编时长
        # 旧/手写形状 {day: {...}} 也认
        memory.set_state("sleep_log", json.dumps(
            {"2026-12-16": {"bed": "23:40", "wake": "07:20", "quality": "睡得还行"}},
            ensure_ascii=False), session_id="s-dict")
        self.assertEqual(sleep.last_sleep("s-dict", DT(2026, 12, 16, 9, 0))["hours"], 7.7)
        # 坏数据之后还能正常写
        saved = sleep.record_sleep("s-bad", day="2026-12-16", bed="23:40", wake="07:20",
                                   quality="睡得还行", source="manual")
        self.assertEqual(saved["hours"], 7.7)
        self.assertEqual(len(json.loads(memory.get_state("s-bad")["sleep_log"])), 1)

    def test_keep_recent_14_days(self):
        start = D(2026, 11, 27)
        for i in range(20):
            d = start + datetime.timedelta(days=i)
            sleep.record_sleep("s-keep", day=d.isoformat(), bed="23:40", wake="07:20",
                               quality="睡得还行", source="manual")
        raw = json.loads(memory.get_state("s-keep")["sleep_log"])
        self.assertEqual(len(raw), 14)
        self.assertEqual(raw[0]["day"], "2026-12-03")
        self.assertEqual(raw[-1]["day"], "2026-12-16")
        self.assertTrue(all(raw[i]["day"] < raw[i + 1]["day"] for i in range(len(raw) - 1)))

    def test_positional_without_session(self):
        e = sleep.record_sleep("2026-12-16", "23:40", "07:20", "睡得还行", "bedtime")
        self.assertEqual(e["day"], "2026-12-16")
        self.assertEqual(e["source"], "bedtime")
        self.assertEqual(e["hours"], 7.7)
        self.assertEqual(sleep.last_sleep("default", DT(2026, 12, 16, 9, 0))["hours"], 7.7)
        # last_sleep 省略 session 的写法也认
        self.assertEqual(sleep.last_sleep(DT(2026, 12, 16, 9, 0))["hours"], 7.7)

    def test_window_mode_behavior_unchanged(self):
        sleep.record_sleep("s-win", day="2026-12-16", bed="23:40", wake="07:20",
                           quality="睡得还行", source="manual")
        old_mode = os.environ.pop("XIAOMAN_SLEEP_MODE", None)
        try:
            self.assertTrue(sleep.is_asleep(DT(2026, 12, 16, 3, 0)))
            self.assertFalse(sleep.is_asleep(DT(2026, 12, 16, 15, 0)))
            self.assertEqual(sleep.wake_at(DT(2026, 12, 16, 23, 45)), DT(2026, 12, 17, 7, 30))
            self.assertEqual(sleep.window(), (sleep.DEFAULT_START, sleep.DEFAULT_END))
            self.assertIn("半夜", sleep.short_prompt())
        finally:
            if old_mode is not None:
                os.environ["XIAOMAN_SLEEP_MODE"] = old_mode


class EnergySleepLogTest(TempDbMixin, unittest.TestCase):
    def test_real_log_drives_sleep_debt_and_energy(self):
        sleep.record_sleep("s-bad", day="2026-12-16", bed="03:00", wake="07:30",
                           quality="熬夜了，没睡够", source="bedtime")
        bad = energy.predict("s-bad", DT(2026, 12, 16, 9, 43))
        ctrl = energy.predict("s-ctrl", DT(2026, 12, 16, 9, 43))
        self.assertEqual(bad["sleep_source"], "log")
        self.assertEqual(bad["sleep_source_kind"], "log")
        self.assertEqual(bad["sleep_hours"], 4.5)
        self.assertEqual(bad["sleep_bed"], "03:00")
        self.assertEqual(bad["sleep_wake"], "07:30")
        self.assertEqual(bad["sleep_log_day"], "2026-12-16")
        self.assertEqual(bad["sleep_quality"], "熬夜了，没睡够")
        self.assertGreaterEqual(bad["sleep_debt"], 40)
        self.assertGreater(bad["sleep_debt"], ctrl["sleep_debt"] + 30)
        self.assertLess(bad["energy"], ctrl["energy"] - 8)
        self.assertEqual(ctrl["sleep_source_kind"], "proxy")
        self.assertNotEqual(ctrl["sleep_source"], "log")
        # current 也把新字段落进 energy_state（旧字段保持）
        energy.current("s-bad", DT(2026, 12, 16, 9, 43))
        saved = json.loads(memory.get_state("s-bad")["energy_state"])
        self.assertEqual(saved["sleep_source"], "log")
        self.assertEqual(saved["sleep_source_kind"], "log")
        self.assertEqual(saved["sleep_bed"], "03:00")
        for k in ("energy", "boredom", "sleep_debt", "sleep_quality", "sleep_hours", "components"):
            self.assertIn(k, saved)

    def test_good_night_with_real_log_reduces_residual_debt(self):
        energy.current("s-resid", DT(2026, 12, 16, 1, 40))     # 12-16 凌晨熬夜，留下残债
        plain = energy.predict("s-resid", DT(2026, 12, 17, 10, 0))
        self.assertGreater(plain["sleep_debt"], 20)
        sleep.record_sleep("s-resid", day="2026-12-17", bed="23:00", wake="07:30",
                           quality="睡得不错", source="bedtime")
        good = energy.predict("s-resid", DT(2026, 12, 17, 10, 0))
        self.assertEqual(good["sleep_source"], "log")
        self.assertEqual(good["sleep_hours"], 8.5)
        self.assertEqual(good["sleep_quality"], "睡得不错")
        self.assertLess(good["sleep_debt"], plain["sleep_debt"] - 5)
        self.assertGreater(good["energy"], plain["energy"])

    def test_no_log_or_stale_log_falls_back_to_proxy(self):
        ctrl = energy.predict("s-proxy", DT(2026, 12, 16, 9, 43))
        self.assertEqual(ctrl["sleep_source_kind"], "proxy")
        self.assertNotEqual(ctrl["sleep_source"], "log")
        self.assertIsNotNone(ctrl["sleep_hours"])
        self.assertIsNone(ctrl["sleep_bed"])
        # 12-14 的旧记录不能当 12-16 的昨夜
        sleep.record_sleep("s-stale", day="2026-12-14", bed="03:00", wake="07:30",
                           quality="熬夜了，没睡够", source="bedtime")
        stale = energy.predict("s-stale", DT(2026, 12, 16, 9, 43))
        self.assertEqual(stale["sleep_source_kind"], "proxy")
        self.assertEqual(stale["sleep_source"], "normal")
        self.assertLess(stale["sleep_debt"], 20)
        # 12-16 的记录在 12-17 也不再用（same 昨夜）
        sleep.record_sleep("s-stale", day="2026-12-16", bed="03:00", wake="07:30",
                           quality="熬夜了，没睡够", source="bedtime")
        self.assertEqual(energy.predict("s-stale", DT(2026, 12, 16, 9, 43))["sleep_source"], "log")
        nxt = energy.predict("s-stale", DT(2026, 12, 17, 9, 43))
        self.assertEqual(nxt["sleep_source_kind"], "proxy")
        self.assertNotEqual(nxt["sleep_source"], "log")
        # 没有 log 时原代理（计划文字）照旧
        memory.set_state("day_plan_day", "2026-12-16", session_id="s-plan")
        memory.set_state("day_plan", json.dumps({"morning": "昨晚熬夜赶作业"}, ensure_ascii=False),
                         session_id="s-plan")
        plan = energy.predict("s-plan", DT(2026, 12, 16, 9, 43))
        self.assertEqual(plan["sleep_source"], "plan")
        self.assertEqual(plan["sleep_source_kind"], "proxy")
        self.assertGreaterEqual(plan["sleep_debt"], 15)

    def test_quality_only_log_uses_quality_without_faking_hours(self):
        sleep.record_sleep("s-q", day="2026-12-16", quality="没睡好", source="bedtime")
        em = energy.predict("s-q", DT(2026, 12, 16, 9, 43))
        ctrl = energy.predict("s-q-ctrl", DT(2026, 12, 16, 9, 43))
        self.assertEqual(em["sleep_source"], "log")
        self.assertEqual(em["sleep_source_kind"], "log")
        self.assertEqual(em["sleep_quality"], "没睡好")
        self.assertIsNone(em["sleep_hours"])           # 没有 bed/wake，不编时长
        self.assertIsNone(em["sleep_bed"])
        self.assertGreaterEqual(em["sleep_debt"], 20)
        self.assertGreater(em["sleep_debt"], ctrl["sleep_debt"] + 15)
        self.assertLess(em["energy"], ctrl["energy"])

    def test_late_evening_log_keeps_real_hours(self):
        sleep.record_sleep("s-eve", day="2026-12-16", bed="23:00", wake="07:30",
                           quality="睡得不错", source="bedtime")
        night = energy.predict("s-eve", DT(2026, 12, 16, 23, 30))
        self.assertEqual(night["sleep_source"], "log")
        self.assertEqual(night["sleep_hours"], 8.5)    # 真实 log 不被“还在熬夜”代理覆盖
        self.assertEqual(night["sleep_quality"], "睡得不错")
        self.assertGreater(night["sleep_debt"], 0)     # 23:30 还在熬：今晚的压力仍计入

    def test_bad_sleep_log_falls_back(self):
        memory.set_state("sleep_log", "{bad", session_id="s-badlog")
        em = energy.predict("s-badlog", DT(2026, 12, 16, 9, 43))
        self.assertEqual(em["sleep_source_kind"], "proxy")
        self.assertNotEqual(em["sleep_source"], "log")
        memory.set_state("sleep_log", json.dumps(
            [{"day": "2026-12-16", "bed": 123, "wake": "xx", "quality": ""}], ensure_ascii=False),
            session_id="s-badlog2")
        em2 = energy.predict("s-badlog2", DT(2026, 12, 16, 9, 43))
        self.assertEqual(em2["sleep_source_kind"], "proxy")
        self.assertIsNotNone(em2["sleep_hours"])       # 退回代理的时长


class NightlySleepLoopTest(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self._loop_tmp = tempfile.TemporaryDirectory()
        self._env = {}
        envs = {
            "XIAOMAN_DB": str(memory.DB),
            "XIAOMAN_NIGHTLY_DIR": str(Path(self._loop_tmp.name) / "nightly"),
            "XIAOMAN_DAILY_CHAT_DIR": str(Path(self._loop_tmp.name) / "daily-chat"),
            "XIAOMAN_CHAT_BANK_DIR": str(Path(self._loop_tmp.name) / "chat-bank"),
            "XIAOMAN_LIFE_DIR": str(Path(self._loop_tmp.name) / "daily-life"),
            "XIAOMAN_STUDIO_DIR": str(Path(self._loop_tmp.name) / "studio"),
        }
        for k, v in envs.items():
            self._env[k] = os.environ.get(k)
            os.environ[k] = v
        self.today = datetime.date.today()
        self.day = self.today.isoformat()

    def tearDown(self):
        for k, old in self._env.items():
            if old is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = old
        self._loop_tmp.cleanup()
        super().tearDown()

    def _chat(self, payload):
        calls = []

        def fake(messages, **kw):
            calls.append(messages)
            return json.dumps(payload, ensure_ascii=False)

        return calls, fake

    def _nightly_call(self, calls):
        for msgs in calls:
            if isinstance(msgs, list) and msgs and "整理她这一天" in str((msgs[0] or {}).get("content") or ""):
                return msgs
        self.fail("nightly 没调用 LLM")

    def _at(self, h, m):
        return DT.combine(self.today, datetime.time(h, m)).timestamp()

    def test_dream_prompt_contains_residue_emotion_sleep_and_due_events(self):
        sid = "s-loop"
        memory.add_message_pair(sid, "今天被老师挑刺了", "别往心里去，先歇会儿", request_id="loop-1")
        plan = {
            "morning": "油画静物课，被陈老师当众挑刺", "afternoon": "当代艺术概述，小组分工",
            "evening": "傍晚去江滩看日落", "note": "中午随便吃了点，有点累", "mood": "老师挑刺有点闷",
            "events": ["上午被陈老师当众说背景脏", "下午小组没人回消息"],
            "self_pick": "在江滩坐着吹风", "outing": "傍晚去江滩看日落",
        }
        memory.set_state("day_plan_day", self.day, session_id=sid)
        memory.set_state("day_plan", json.dumps(plan, ensure_ascii=False), session_id=sid)
        sleep.record_sleep(sid, day=self.day, bed="23:40", wake="07:20",
                           quality="睡得还行", source="bedtime")
        em = emotion.current(sid, DT.combine(self.today, datetime.time(19, 0)))
        now = time.time()
        memory.add_event("今天被陈老师当众挑刺", kind="校园", source="对话", session_id=sid, at=now)
        old_id = memory.add_event("上周小组作业没人回消息", kind="校园", source="对话",
                                  session_id=sid, at=now - 5 * 86400)
        recent_id = memory.add_event("今天刚发生的小事", kind="日常", source="对话",
                                     session_id=sid, at=now - 0.3 * 86400)
        static_id = memory.add_event("他叫阿泽", kind="身份", static=True, source="他说",
                                     session_id=sid, at=now - 30 * 86400)
        payload = {"summary": "今天被老师挑刺，聊了会儿", "facts": [],
                   "dream": "梦见画室漏水，我拿画布去接", "threads": []}
        calls, fake = self._chat(payload)
        with patch("infrastructure.llm.chat", side_effect=fake):
            out = nightly.run(self.day, sid, until=now + 5)
        msgs = self._nightly_call(calls)
        sys_text, user_text = msgs[0]["content"], msgs[1]["content"]
        self.assertIn("日间残留", sys_text)
        # 今天的日间残留：day_plan + 当天事件
        for needle in ("油画静物课", "被陈老师当众说背景脏", "今天被陈老师当众挑刺", "傍晚去江滩看日落"):
            self.assertIn(needle, user_text)
        # 今天的情绪（来自当天 emotion_state）
        self.assertIn(em["label"], user_text)
        self.assertIn("来由", user_text)
        self.assertIn("被老师挑刺", user_text)
        # 昨晚睡眠（sleep_log 事实）
        self.assertIn("昨晚睡眠", user_text)
        self.assertIn("23:40", user_text)
        self.assertIn("睡得还行", user_text)
        # 到期旧事：只有那条 5 天前的非静态事件；静态/当天/未到期都不进
        self.assertIn("到期旧事", user_text)
        self.assertIn("上周小组作业没人回消息", user_text)
        self.assertNotIn("他叫阿泽", user_text)
        due = json.loads(memory.get_state(sid)["review_due"])
        self.assertEqual([x["id"] for x in due], [old_id])
        self.assertEqual([x["id"] for x in out["review_due"]], [old_id])
        self.assertGreater(due[0]["priority"], 0)
        self.assertEqual(out["sleep"]["source"], "log")
        self.assertEqual(out["sleep"]["hours"], 7.7)
        # 原有行为兼容：last_dream/last_dream_day、梦/日常事件
        st = memory.get_state(sid)
        self.assertEqual(st["last_dream"], payload["dream"])
        self.assertEqual(st["last_dream_day"], self.day)
        evs = {e["id"]: e for e in memory.recent_events(30, include_static=True, session_id=sid,
                                                        now=time.time())}
        self.assertEqual(evs[old_id]["refs"], 0)       # 只读：不 bump refs
        self.assertEqual(evs[recent_id]["refs"], 0)
        self.assertEqual(evs[static_id]["refs"], 0)
        kinds = [e["kind"] for e in evs.values()]
        self.assertIn("梦", kinds)
        self.assertIn("日常", kinds)
        md = Path(out["log"]).read_text(encoding="utf-8")
        self.assertIn("昨晚睡眠", md)
        self.assertIn("上周小组作业没人回消息", md)

    def test_review_due_selects_two_and_never_bumps_refs(self):
        sid = "s-due"
        now = time.time()
        rows = [{"role": "user", "content": "在吗", "at": now}]
        ids = {}
        for days, text in ((7, "七天前的老事"), (6, "六天前的老事"), (4, "四天前的老事")):
            ids[text] = memory.add_event(text, kind="日常", source="对话", session_id=sid,
                                         at=now - days * 86400)
        fresh_id = memory.add_event("刚刚的小事", kind="日常", source="对话", session_id=sid,
                                    at=now - 0.05 * 86400)
        static_id = memory.add_event("他叫阿泽", kind="身份", static=True, session_id=sid,
                                     at=now - 20 * 86400)
        payload = {"summary": "只是随便聊聊", "facts": [], "dream": "梦到地铁坐过站", "threads": []}
        calls, fake = self._chat(payload)
        with patch.object(nightly, "collect", return_value=rows), \
             patch("infrastructure.llm.chat", side_effect=fake):
            out = nightly.run(self.day, sid, force=True)
        due = json.loads(memory.get_state(sid)["review_due"])
        self.assertEqual(len(due), 2)                   # 最多选 2 条
        self.assertEqual([x["summary"] for x in due], ["七天前的老事", "六天前的老事"])
        self.assertEqual([x["id"] for x in due], [ids["七天前的老事"], ids["六天前的老事"]])
        self.assertEqual([x["id"] for x in out["review_due"]], [x["id"] for x in due])
        self.assertTrue(all(x["refs"] == 0 for x in due))
        self.assertGreaterEqual(due[0]["priority"], due[1]["priority"])
        self.assertNotIn(fresh_id, [x["id"] for x in due])
        self.assertNotIn(static_id, [x["id"] for x in due])
        evs = {e["id"]: e for e in memory.recent_events(30, include_static=True, session_id=sid,
                                                        now=time.time())}
        for eid in list(ids.values()) + [fresh_id, static_id]:
            self.assertEqual(evs[eid]["refs"], 0)       # 只读：不 bump refs
        user_text = self._nightly_call(calls)[1]["content"]
        self.assertIn("七天前的老事", user_text)
        self.assertIn("六天前的老事", user_text)
        self.assertNotIn("四天前的老事", user_text)
        self.assertNotIn("他叫阿泽", user_text)

    def test_infers_sleep_log_from_message_times(self):
        sid = "s-infer"
        rows = [
            {"role": "user", "content": "还没睡", "at": self._at(1, 40)},
            {"role": "assistant", "content": "快睡吧", "at": self._at(1, 42)},
            {"role": "assistant", "content": "早，刚醒", "at": self._at(8, 10)},
        ]
        payload = {"summary": "昨晚聊到很晚", "facts": [], "dream": "梦见手机一直响", "threads": []}
        calls, fake = self._chat(payload)
        with patch.object(nightly, "collect", return_value=rows), \
             patch("infrastructure.llm.chat", side_effect=fake):
            out = nightly.run(self.day, sid, force=True)
        raw = json.loads(memory.get_state(sid)["sleep_log"])
        self.assertEqual(len(raw), 1)
        self.assertEqual(raw[0]["day"], self.day)
        self.assertEqual(raw[0]["bed"], "02:12")        # 01:42 最后一条 + 30 分钟收尾
        self.assertEqual(raw[0]["wake"], "08:10")
        self.assertEqual(raw[0]["hours"], 6.0)
        self.assertEqual(raw[0]["source"], "nightly")
        self.assertTrue(out["sleep"]["inferred"])
        self.assertEqual(out["sleep"]["bed"], "02:12")
        self.assertEqual(out["sleep"]["quality"], "熬夜了，没睡够")   # energy 用真实 log 推的质量
        user_text = self._nightly_call(calls)[1]["content"]
        self.assertIn("昨晚睡眠", user_text)
        self.assertIn("02:12", user_text)
        self.assertIn("由当天消息时间推断", user_text)

    def test_no_inference_without_both_bed_and_wake(self):
        payload = {"summary": "没聊多少", "facts": [], "dream": "梦到下雨", "threads": []}
        cases = {
            "s-only-late": [{"role": "assistant", "content": "睡不着", "at": self._at(1, 40)}],
            "s-only-morning": [{"role": "assistant", "content": "早", "at": self._at(8, 10)}],
        }
        for sid, rows in cases.items():
            calls, fake = self._chat(payload)
            with patch.object(nightly, "collect", return_value=rows), \
                 patch("infrastructure.llm.chat", side_effect=fake):
                out = nightly.run(self.day, sid, force=True)
            self.assertNotIn("sleep_log", memory.get_state(sid))     # 推不全不写假数据
            self.assertEqual(out["sleep"]["source"], "proxy")
            self.assertIn("昨晚睡眠", self._nightly_call(calls)[1]["content"])
            self.assertIn("没有睡眠记录", self._nightly_call(calls)[1]["content"])

    def test_existing_sleep_log_not_overwritten_by_inference(self):
        sid = "s-keep"
        sleep.record_sleep(sid, day=self.day, bed="23:40", wake="07:20",
                           quality="睡得不错", source="bedtime")
        rows = [
            {"role": "assistant", "content": "还在", "at": self._at(1, 30)},
            {"role": "assistant", "content": "早", "at": self._at(8, 0)},
        ]
        payload = {"summary": "随便聊了两句", "facts": [], "dream": "梦到食堂", "threads": []}
        calls, fake = self._chat(payload)
        with patch.object(nightly, "collect", return_value=rows), \
             patch("infrastructure.llm.chat", side_effect=fake):
            out = nightly.run(self.day, sid, force=True)
        raw = json.loads(memory.get_state(sid)["sleep_log"])
        self.assertEqual(len(raw), 1)
        self.assertEqual(raw[0]["bed"], "23:40")        # 真实记录优先，不被推断覆盖
        self.assertEqual(raw[0]["wake"], "07:20")
        self.assertEqual(raw[0]["quality"], "睡得不错")
        self.assertEqual(raw[0]["source"], "bedtime")
        self.assertEqual(out["sleep"]["source"], "log")
        self.assertFalse(out["sleep"]["inferred"])
        user_text = self._nightly_call(calls)[1]["content"]
        self.assertIn("23:40", user_text)
        self.assertNotIn("由当天消息时间推断", user_text)

    def test_dry_run_does_not_write_sleep_or_review_due(self):
        sid = "s-dry"
        rows = [
            {"role": "assistant", "content": "还没睡", "at": self._at(1, 40)},
            {"role": "assistant", "content": "早", "at": self._at(8, 10)},
        ]
        payload = {"summary": "dry 也要能整理", "facts": [], "dream": "梦见下雨", "threads": []}
        calls, fake = self._chat(payload)
        with patch.object(nightly, "collect", return_value=rows), \
             patch("infrastructure.llm.chat", side_effect=fake):
            out = nightly.run(self.day, sid, dry=True)
        st = memory.get_state(sid)
        self.assertNotIn("sleep_log", st)
        self.assertNotIn("review_due", st)
        self.assertNotIn("last_nightly_day", st)
        self.assertEqual(out["sleep"]["source"], "inferred")
        self.assertEqual(out["sleep"]["bed"], "02:10")
        self.assertIn("由当天消息时间推断", self._nightly_call(calls)[1]["content"])
        self.assertTrue((Path(os.environ["XIAOMAN_NIGHTLY_DIR"]) / f"{self.day}.md").exists())

    def test_bad_state_does_not_break_nightly(self):
        sid = "s-badnight"
        memory.set_state("sleep_log", "{not json", session_id=sid)
        memory.set_state("day_plan_day", self.day, session_id=sid)
        memory.set_state("day_plan", "not json", session_id=sid)
        memory.set_state("emotion_state", "not json", session_id=sid)
        rows = [{"role": "user", "content": "在吗", "at": self._at(20, 0)}]
        payload = {"summary": "坏数据也能整理", "facts": [], "dream": "梦到手机一直响", "threads": []}
        calls, fake = self._chat(payload)
        with patch.object(nightly, "collect", return_value=rows), \
             patch("infrastructure.llm.chat", side_effect=fake):
            out = nightly.run(self.day, sid, force=True)
        self.assertEqual(out["summary"], "坏数据也能整理")
        self.assertEqual(out["sleep"]["source"], "proxy")
        self.assertIn("昨晚睡眠", self._nightly_call(calls)[1]["content"])
        self.assertIn("昨晚睡眠", Path(out["log"]).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
