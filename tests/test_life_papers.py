"""论文落地：创作反馈/日记品味/归属支持/冷却修复/关系信号；新字段可用、旧数据不崩、旧行为不变。"""
from __future__ import annotations
import datetime, json, os, sys, time, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import cooling, memory, ownlife, prompt, relationship
from scripts import creative, daily_life

CSID = "qq_life_papers_creative"
CDAY = "2026-12-16"
LSID = "qq_life_papers_daily"
LDAY = "2026-12-16"
KSID = "qq_life_papers_cool"
RSID = "qq_life_papers_rel"


class CreativePapers(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        memory.set_state("day_plan_day", CDAY, session_id=CSID)
        memory.set_state("day_plan", json.dumps({
            "morning": "上午上油画材料技法课", "afternoon": "下午上素描课",
            "evening": "在画室改静物第四版", "note": "背景又压暗了一档"}, ensure_ascii=False), session_id=CSID)
        memory.set_state("life_days", json.dumps({CDAY: "晚上在画室把静物背景又压暗了一档。"}, ensure_ascii=False), session_id=CSID)
        self._old = os.environ.get("XIAOMAN_STUDIO_DIR")
        os.environ["XIAOMAN_STUDIO_DIR"] = str(Path(self._tmp.name) / "studio")

    def tearDown(self):
        if self._old is None:
            os.environ.pop("XIAOMAN_STUDIO_DIR", None)
        else:
            os.environ["XIAOMAN_STUDIO_DIR"] = self._old
        super().tearDown()

    def test_feedback_stuck_next_step_recorded_and_carried(self):
        work = {"work_id": "", "title": "灰调静物·第四版", "medium": "油画", "size": "40×50cm", "stage": "进行中",
                "today": "只画了瓶子口沿和暗部", "tried": "把背景再压暗一档", "failed": "衬布还是平",
                "insight": "瓶子要立住，后面就得让", "feedback": "陈老师：边缘太硬，别急着罩光",
                "stuck": "衬布褶子越画越碎", "next_step": "明天先只画瓶子口沿的暗部十分钟"}
        with patch.object(creative, "chat", return_value=json.dumps({"did_work": True, "work": work}, ensure_ascii=False)):
            r = creative.run(CDAY, CSID)
        self.assertEqual(r["title"], "灰调静物·第四版")
        self.assertEqual(r["feedback"], work["feedback"])
        self.assertEqual(r["stuck"], work["stuck"])
        self.assertEqual(r["next_step"], work["next_step"])
        st = memory.get_state(CSID)
        w = json.loads(st["her_works"])[0]
        self.assertEqual(w["feedback"], work["feedback"])
        self.assertEqual(w["stuck"], work["stuck"])
        self.assertEqual(w["next_step"], work["next_step"])
        self.assertEqual(w["history"][-1]["next_step"], work["next_step"])
        md = (Path(self._tmp.name) / "studio" / f"{CDAY}.md").read_text(encoding="utf-8")
        for needle in ("## 反馈", "陈老师：边缘太硬", "## 下一步", "明天先只画瓶子口沿的暗部十分钟", "衬布褶子越画越碎"):
            self.assertIn(needle, md)
        # 提示词引导新字段；已有作品摘要把上次下一步/卡点/反馈带回去，接成下一次循环
        for key in ("feedback", "stuck", "next_step"):
            self.assertIn(key, creative.SYSTEM)
        p = creative.build_prompt("2026-12-17", CSID, st, json.loads(st["her_works"]))
        for needle in ("上次反馈", "陈老师：边缘太硬", "上次卡点", "衬布褶子越画越碎",
                       "上次下一步", "明天先只画瓶子口沿的暗部十分钟"):
            self.assertIn(needle, p)
        # prompt.py 的旧读取（只读旧字段）不受新字段影响
        p2, _ = prompt.build("你最近画了什么，有什么心得", stage=2, session_id=CSID, history=[],
                             now_dt=datetime.datetime(2026, 12, 16, 21, 5))
        t = p2[0]["content"]
        self.assertIn("[她的作品和创作手记", t)
        self.assertIn("灰调静物·第四版", t)
        self.assertIn("后面就得让", t)

    def test_legacy_work_and_old_payload_compatible(self):
        legacy = {"id": "wk-old-1", "title": "旧静物", "medium": "油画", "size": "30×40cm", "stage": "进行中",
                  "started": "2026-12-01", "updated": "2026-12-10", "today": "旧记录：只起了个形",
                  "insight": "旧心得：形没抓准"}
        memory.set_state("her_works", json.dumps([legacy], ensure_ascii=False), session_id=CSID)
        st = memory.get_state(CSID)
        p = creative.build_prompt(CDAY, CSID, st, [legacy])
        self.assertIn("旧静物", p)
        payload = {"did_work": True, "work": {"work_id": "wk-old-1", "title": "旧静物·继续", "medium": "油画",
                                               "size": "30×40cm", "stage": "进行中", "today": "接着把形修了修",
                                               "tried": "用长线起形", "failed": "还是歪", "insight": "退远看才看得出歪"}}
        with patch.object(creative, "chat", return_value=json.dumps(payload, ensure_ascii=False)):
            r = creative.run(CDAY, CSID)
        self.assertEqual(r["work_id"], "wk-old-1")
        self.assertEqual((r["feedback"], r["stuck"], r["next_step"]), ("", "", ""))
        w = json.loads(memory.get_state(CSID)["her_works"])[0]
        self.assertEqual(w["title"], "旧静物·继续")
        for key in ("feedback", "stuck", "next_step"):
            self.assertEqual(w[key], "")
        self.assertEqual(w["history"][-1]["stuck"], "")
        # 旧作品仍可正常 finish
        self.assertEqual(creative.finish(CSID, "wk-old-1", "完成", "2026-12-17")["stage"], "完成")

    def test_feedback_dict_and_source_normalized(self):
        base = {"work_id": "", "title": "瓶子", "medium": "油画", "size": "40×50cm", "stage": "进行中",
                "today": "把瓶子口沿提亮了一点", "tried": "留高光", "failed": "口沿还是脏",
                "insight": "亮部要留到最后", "stuck": "口沿的高光位置拿不准",
                "next_step": "明天只练口沿高光十分钟"}
        first = {**base, "feedback": {"from": "同学", "text": "瓶子像贴上去的"}}
        with patch.object(creative, "chat", return_value=json.dumps({"did_work": True, "work": first}, ensure_ascii=False)):
            r1 = creative.run(CDAY, CSID)
        self.assertEqual(r1["feedback"], "同学：瓶子像贴上去的")
        second = {**base, "work_id": r1["work_id"], "feedback": "轮廓再松一点", "feedback_from": "自己"}
        with patch.object(creative, "chat", return_value=json.dumps({"did_work": True, "work": second}, ensure_ascii=False)):
            r2 = creative.run(CDAY, CSID, force=True)
        self.assertEqual(r2["work_id"], r1["work_id"])
        self.assertEqual(r2["feedback"], "自己：轮廓再松一点")
        w = json.loads(memory.get_state(CSID)["her_works"])[0]
        self.assertEqual(w["feedback"], "自己：轮廓再松一点")
        self.assertEqual(len(w["history"]), 2)

    def test_finish_preserves_feedback_fields(self):
        work = {"work_id": "", "title": "静物收尾", "medium": "油画", "size": "40×50cm", "stage": "进行中",
                "today": "把背景罩了一层", "tried": "薄罩染", "failed": "有点灰", "insight": "罩染得等干",
                "feedback": "陈老师：别急着罩光", "stuck": "罩染后颜色发闷", "next_step": "等干透再提亮瓶子"}
        with patch.object(creative, "chat", return_value=json.dumps({"did_work": True, "work": work}, ensure_ascii=False)):
            r = creative.run(CDAY, CSID)
        res = creative.finish(CSID, r["work_id"], "评图", "2026-12-17")
        self.assertEqual(res["stage"], "评图")
        w = json.loads(memory.get_state(CSID)["her_works"])[0]
        self.assertEqual(w["stage"], "评图")
        self.assertEqual(w["finished"], "2026-12-17")
        self.assertEqual(w["feedback"], "陈老师：别急着罩光")
        self.assertEqual(w["stuck"], "罩染后颜色发闷")
        self.assertEqual(w["next_step"], "等干透再提亮瓶子")


class DailyLifePapers(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        memory.set_state("day_plan_day", LDAY, session_id=LSID)
        memory.set_state("day_plan", json.dumps({
            "morning": "上午上油画材料技法课", "afternoon": "下午上素描课",
            "evening": "在画室改静物第四版", "note": "素描课上老师把后半截擦掉重来了",
            "mood": "有点被打击，但静物改出了点样子"}, ensure_ascii=False), session_id=LSID)
        memory.set_state("ownlife_days", json.dumps({LDAY: "早八没爬起来，室友小唐帮她把到课名字划上了。"},
                                                    ensure_ascii=False), session_id=LSID)
        self._old = os.environ.get("XIAOMAN_LIFE_DIR")
        os.environ["XIAOMAN_LIFE_DIR"] = str(Path(self._tmp.name) / "daily-life")

    def tearDown(self):
        if self._old is None:
            os.environ.pop("XIAOMAN_LIFE_DIR", None)
        else:
            os.environ["XIAOMAN_LIFE_DIR"] = self._old
        super().tearDown()

    def test_feel_meaning_keep_saved_without_breaking_life_days(self):
        for needle in ("具体的感觉", "值得记住的一下", "不是作文", "feel", "meaning", "keep"):
            self.assertIn(needle, daily_life.SYSTEM)
        diary = "上午材料课听了一堆底料，下午素描被老师擦了半张；晚上回画室把静物改了改，手冻得发僵，心里倒松了点。"
        payload = {"diary": diary, "feel": "手冻得发僵，心里倒松了点", "meaning": "被擦掉半张也不代表白画",
                   "keep": "下课那会儿太阳正好打在石膏上"}
        with patch.object(daily_life, "chat", return_value=json.dumps(payload, ensure_ascii=False)):
            r = daily_life.run(LDAY, LSID)
        self.assertEqual(r["diary"], diary)
        self.assertEqual(r["feel"], payload["feel"])
        self.assertEqual(r["meaning"], payload["meaning"])
        self.assertEqual(r["keep"], payload["keep"])
        st = memory.get_state(LSID)
        life = json.loads(st["life_days"])
        self.assertIsInstance(life[LDAY], str)          # prompt/dayplan 仍按字符串读
        self.assertEqual(life[LDAY], diary)
        notes = json.loads(st["life_notes"])
        self.assertEqual(notes[LDAY], {"feel": payload["feel"], "meaning": payload["meaning"], "keep": payload["keep"]})
        md = (Path(self._tmp.name) / "daily-life" / f"{LDAY}.md").read_text(encoding="utf-8")
        for needle in ("具体感觉", "手冻得发僵", "被擦掉半张也不代表白画", "下课那会儿太阳正好打在石膏上"):
            self.assertIn(needle, md)
        p, _ = prompt.build("你这几天都忙什么", stage=2, session_id=LSID, history=[],
                            now_dt=datetime.datetime(2026, 12, 16, 21, 0))
        self.assertIn("[她这几天的生活", p[0]["content"])
        self.assertIn("材料技法课", p[0]["content"])
        nxt, meta = daily_life.build_prompt("2026-12-17", LSID, st)
        self.assertIn("那天值得记住的一下", nxt)
        self.assertIn("下课那会儿太阳正好打在石膏上", nxt)
        self.assertEqual(meta["notes"][LDAY]["keep"], payload["keep"])

    def test_old_format_and_legacy_state_compatible(self):
        memory.set_state("life_days", json.dumps({"2026-12-15": "旧日记：在宿舍躺了一天，没出门。"},
                                                 ensure_ascii=False), session_id=LSID)
        st = memory.get_state(LSID)
        p, meta = daily_life.build_prompt(LDAY, LSID, st)
        self.assertIn("旧日记：在宿舍躺了一天，没出门。", p)
        self.assertEqual(meta["notes"], {})
        memory.set_state("life_notes", "not-json", session_id=LSID)      # 坏 JSON 不崩
        _, meta2 = daily_life.build_prompt(LDAY, LSID, memory.get_state(LSID))
        self.assertEqual(meta2["notes"], {})
        # 旧版模型只回 {"diary": ...} 也能照常存，life_notes 不硬造条目
        with patch.object(daily_life, "chat", return_value='{"diary": "今天写生课站着画了一下午，腿有点酸。"}'):
            r = daily_life.run(LDAY, LSID)
        self.assertEqual(r["diary"], "今天写生课站着画了一下午，腿有点酸。")
        self.assertEqual((r["feel"], r["meaning"], r["keep"]), ("", "", ""))
        st2 = memory.get_state(LSID)
        self.assertEqual(json.loads(st2["life_days"])[LDAY], r["diary"])
        self.assertNotIn(LDAY, json.loads(st2["life_notes"]))
        with patch.object(daily_life, "chat", side_effect=AssertionError("不该再调模型")):
            self.assertEqual(daily_life.run(LDAY, LSID).get("skipped"), "already")

    def test_notes_pruned_with_life_days(self):
        old_days = {f"2026-11-{i:02d}": f"旧日记 {i}" for i in range(1, 16)}
        old_notes = {d: {"feel": "旧感觉", "meaning": "旧意味", "keep": f"旧记住 {i}"}
                     for i, d in enumerate(sorted(old_days), 1)}
        memory.set_state("life_days", json.dumps(old_days, ensure_ascii=False), session_id=LSID)
        memory.set_state("life_notes", json.dumps(old_notes, ensure_ascii=False), session_id=LSID)
        payload = {"diary": "今天把静物收了个尾，累但还行。", "feel": "肩膀酸", "meaning": "收尾也算数",
                   "keep": "把画架擦干净那一下"}
        with patch.object(daily_life, "chat", return_value=json.dumps(payload, ensure_ascii=False)):
            daily_life.run(LDAY, LSID)
        st = memory.get_state(LSID)
        life = json.loads(st["life_days"])
        notes = json.loads(st["life_notes"])
        self.assertEqual(len(life), 14)
        self.assertEqual(len(notes), 14)
        self.assertEqual(set(life), set(notes))
        self.assertIn(LDAY, life)
        self.assertNotIn("2026-11-01", life)
        self.assertNotIn("2026-11-01", notes)
        self.assertEqual(notes["2026-11-03"]["keep"], "旧记住 3")


class OwnlifePapers(unittest.TestCase):
    def test_belonging_and_support_events_and_tags(self):
        tags = {t for _, ts in ownlife.EVENTS for t in ts}
        for t in ("belong", "support", "exclude", "help", "campus", "out", "rest", "game", "drama"):
            self.assertIn(t, tags)
        bel = [x for x, ts in ownlife.EVENTS if "belong" in ts]
        sup = [x for x, ts in ownlife.EVENTS if "support" in ts]
        self.assertGreaterEqual(len(bel), 8)             # 被接住/被落单/被记得
        self.assertGreaterEqual(len(sup), 8)             # 帮忙/被帮忙/被照顾
        joined = "；".join(bel + sup)
        for who in ("室友", "小唐", "阿禾", "陈老师"):
            self.assertIn(who, joined)
        self.assertTrue(any("exclude" in ts for _, ts in ownlife.EVENTS))
        self.assertTrue(any("没叫她" in x for x, ts in ownlife.EVENTS if "exclude" in ts))
        self.assertTrue(any("帮" in x for x, ts in ownlife.EVENTS if "help" in ts))
        self.assertTrue(any(w in joined for w in ("搭了把手", "替她刷了", "塞给她", "替她说了")))

    def test_pick_events_still_deterministic_and_can_surface_belonging(self):
        d = datetime.datetime(2026, 12, 8, 10, 0)
        bel = {x for x, ts in ownlife.EVENTS if any(t in ts for t in ownlife.BELONGING_TAGS)}
        art = {x for x, ts in ownlife.EVENTS if "art" in ts}
        picks = []
        for i in range(60):
            day = d + datetime.timedelta(days=i)
            a = ownlife.pick_events(day, count=1, his="在吗")
            self.assertEqual(a, ownlife.pick_events(day))              # 同一天确定性不变
            self.assertEqual(ownlife.block(day, his="在吗"), a[0])     # 旧 API 形状不变
            picks.append(a[0])
        self.assertTrue(any(x in bel for x in picks))                  # 归属/支持小事真的会被抽到
        self.assertFalse(any(x in art for x in picks))                 # 没提画时仍不抽画相关


class CoolingPapers(TempDbMixin, unittest.TestCase):
    def test_24h_semantics_unchanged(self):
        t0 = 1_800_000_000.0
        self.assertEqual(cooling.start(KSID, t0, "老妈子"), {"until": t0 + 24 * 3600, "count": 1})
        a = cooling.active(KSID, t0 + 60)
        self.assertEqual(a["until"], t0 + 24 * 3600)
        self.assertEqual(a["reason"], "老妈子")
        self.assertEqual(a["count"], 1)
        self.assertEqual(a["repair_attempts"], 0)
        self.assertEqual(cooling.active(KSID, t0 + 24 * 3600 - 1)["count"], 1)  # 差一秒仍在降温
        self.assertEqual(cooling.active(KSID, t0 + 24 * 3600), {})             # 到点自动恢复
        self.assertEqual(cooling.start(KSID, t0 + 10, "别管我")["count"], 2)

    def test_clear_records_repair_attempt_only_when_active(self):
        t0 = 1_800_000_000.0
        cooling.clear(KSID, now=t0)                       # 本来就没降温：不记修复
        self.assertEqual(cooling.repair_stats(KSID)["attempts"], 0)
        cooling.start(KSID, t0, "老妈子")
        cooling.clear(KSID, now=t0 + 30, text="没生气，逗你的")
        stats = cooling.repair_stats(KSID)
        self.assertEqual(stats["attempts"], 1)
        self.assertTrue(stats["log"][-1]["while_active"])
        self.assertIn("没生气", stats["log"][-1]["text"])
        self.assertEqual(cooling.active(KSID, t0 + 31), {})
        self.assertEqual(memory.get_state(KSID)["cooling_repair_attempts"], "1")
        cooling.clear(KSID, now=t0 + 60)                  # 已恢复后再 clear 不重复记
        self.assertEqual(cooling.repair_stats(KSID)["attempts"], 1)
        cooling.start(KSID, t0 + 100, "老妈子")
        cooling.clear(KSID, now=t0 + 110, repair=False, text="清状态")   # 显式不记
        self.assertEqual(cooling.repair_stats(KSID)["attempts"], 1)

    def test_record_repair_explicit_and_caps_history(self):
        t0 = 1_800_000_000.0
        cooling.start(KSID, t0, "老妈子")
        r1 = cooling.record_repair(KSID, "知道你是关心", now=t0 + 10)
        self.assertEqual(r1["attempts"], 1)
        self.assertTrue(r1["while_active"])
        self.assertEqual(cooling.active(KSID, t0 + 11)["repair_attempts"], 1)
        self.assertNotEqual(cooling.active(KSID, t0 + 11), {})          # record_repair 不解除降温
        r2 = cooling.record_repair(KSID, "好啦好啦", now=t0 + 20, clear_cooling=True)
        self.assertEqual(r2["attempts"], 2)
        self.assertEqual(cooling.active(KSID, t0 + 21), {})
        for i in range(8):
            cooling.record_repair(KSID, f"第{i}次", now=t0 + 100 + i)
        stats = cooling.repair_stats(KSID)
        self.assertEqual(stats["attempts"], 10)
        self.assertEqual(len(stats["log"]), cooling.REPAIR_LOG_LIMIT)
        self.assertFalse(stats["log"][-1]["while_active"])

    def test_legacy_state_without_repair_fields(self):
        t0 = 1_800_000_000.0
        memory.update_state({"cooling_until": str(t0 + 3600), "cooling_started": str(t0),
                             "cooling_count": "3", "cooling_reason": "老妈子"}, KSID)
        a = cooling.active(KSID, t0 + 60)
        self.assertEqual(a["repair_attempts"], 0)
        self.assertEqual(a["count"], 3)
        memory.update_state({"cooling_repairs": "not-json", "cooling_repair_attempts": "x"}, KSID)
        self.assertEqual(cooling.repair_stats(KSID), {"attempts": 0, "log": []})
        cooling.clear(KSID, now=t0 + 70)                  # 坏值也能正常记一次修复
        self.assertEqual(cooling.repair_stats(KSID)["attempts"], 1)


class RelationshipPapers(TempDbMixin, unittest.TestCase):
    def test_classify_incidents_compatible(self):
        old = os.environ.get("XIAOMAN_SAFETY_PROFILE")
        try:
            os.environ["XIAOMAN_SAFETY_PROFILE"] = "public"
            self.assertEqual(relationship.classify_incidents("我去你家"), ["stalking"])
            self.assertEqual(relationship.classify_incidents("我攒了一瓶安眠药"), [])   # 明确危机不落 incident
            self.assertEqual(relationship.classify_incidents("今天吃什么"), [])
            # 修复/连接请求是关系信号，不混进安全 incident
            text = "对不起，别生气了，周末一起吃饭吧"
            self.assertEqual(relationship.classify_incidents(text), [])
            self.assertEqual(relationship.relational_signals(text), ["repair", "bid"])
        finally:
            if old is None:
                os.environ.pop("XIAOMAN_SAFETY_PROFILE", None)
            else:
                os.environ["XIAOMAN_SAFETY_PROFILE"] = old

    def test_tick_records_relational_signals_without_changing_stage(self):
        r1 = relationship.tick("周末一起去看展吧", RSID)
        self.assertEqual(r1["stage"], 0)
        self.assertEqual(r1["bids"], 1)
        self.assertEqual(r1["repair_attempts"], 0)
        self.assertEqual(r1["safe_haven"], 0)
        st = memory.get_state(RSID)
        self.assertEqual(st["bids"], "1")
        self.assertEqual(st["repair_attempts"], "0")
        r2 = relationship.tick("对不起，刚才语气不好，别生气", RSID)
        self.assertEqual(r2["stage"], 0)
        self.assertEqual(r2["repair_attempts"], 1)
        self.assertEqual(r2["bids"], 1)
        self.assertEqual(memory.incident_stats(RSID)["total"], 0)      # 只记录，不落 safety incident
        # 阶段 1 的会话：只多出 bids/repair 计数，阶段门槛没被新信号带跑
        memory.update_state({"relationship_stage": "1", "first_seen": str(time.time() - 15 * 86400),
                             "familiarity": "0.50", "trust": "0.40", "disclosure": "0.30",
                             "responsiveness": "0.30", "repair": "0.0", "investment": "0.20",
                             "boundary": "1"}, RSID)
        r3 = relationship.tick("周末一起看展吧，对不起上次语气不好", RSID)
        self.assertEqual(r3["stage"], 1)
        self.assertEqual(r3["repair_attempts"], 2)                    # r2 一次 + r3 一次
        self.assertEqual(r3["bids"], 2)                               # r1 一次 + r3 一次

    def test_social_penetration_breadth_and_topics(self):
        r1 = relationship.tick("最近家里出了点事，我有点难受", RSID)
        self.assertEqual(set(r1["disclosure_topics"]), {"家里", "情绪"})
        self.assertEqual(r1["disclosure_breadth"], 2)
        r2 = relationship.tick("我喜欢你，也有点想你", RSID)
        self.assertEqual(set(r2["disclosure_topics"]), {"家里", "情绪", "关系"})
        self.assertEqual(r2["disclosure_breadth"], 3)
        r3 = relationship.tick("今天还是有点难受", RSID)
        self.assertEqual(r3["disclosure_breadth"], 3)                 # 同一话题不涨广度
        r4 = relationship.tick("以前那些失败的事，我没跟别人说过", RSID)
        self.assertIn("过去", r4["disclosure_topics"])
        self.assertEqual(r4["disclosure_breadth"], 4)
        st = memory.get_state(RSID)
        self.assertEqual(st["disclosure_breadth"], "4")
        self.assertEqual(json.loads(st["disclosure_topics"]), ["情绪", "家里", "关系", "过去"])

    def test_attachment_safe_haven_and_secure_base(self):
        r1 = relationship.tick("最近有点难受，想找你说说话", RSID)
        self.assertEqual(r1["safe_haven"], 1)
        self.assertIn("bid", relationship.relational_signals("最近有点难受，想找你说说话"))
        r2 = relationship.tick("我想试试报个比赛，打算准备一下", RSID)
        self.assertEqual(r2["secure_base"], 1)
        self.assertEqual(r2["safe_haven"], 1)
        st = memory.get_state(RSID)
        self.assertEqual((st["safe_haven"], st["secure_base"]), ("1", "1"))

    def test_commitment_score_and_tick_field(self):
        hi = relationship.commitment_score(.8, .8, .8)
        lo = relationship.commitment_score(.8, .8, .2)
        self.assertGreater(hi, lo)                                    # 投入高 → 承诺高
        self.assertLess(relationship.commitment_score(.8, .8, .8, alternatives=.9), hi)  # 替代选择高 → 承诺低
        self.assertEqual(relationship.commitment_score(0, 0, 0, alternatives=2), 0.0)
        self.assertLessEqual(relationship.commitment_score(1, 1, 1, alternatives=0), 1.0)
        r = relationship.tick("周末一起去看展吧", RSID)
        self.assertEqual(memory.get_state(RSID)["commitment"], str(r["commitment"]))
        memory.update_state({"alternatives": "0.9"}, RSID)
        r2 = relationship.tick("周末一起去看展吧", RSID)
        self.assertLess(r2["commitment"], r["commitment"])
        self.assertEqual(r2["stage"], r["stage"])                     # 承诺分只记录，不改阶段

    def test_old_state_missing_or_bad_new_fields(self):
        memory.update_state({"relationship_stage": "1", "first_seen": str(time.time() - 15 * 86400),
                             "bids": "x", "repair_attempts": "", "safe_haven": "not-a-number",
                             "secure_base": "", "disclosure_breadth": "bad", "disclosure_topics": "not-json",
                             "commitment": "junk"}, RSID)
        r = relationship.tick("今天有点累，想找你说说话", RSID)
        self.assertEqual(r["stage"], 1)                               # 旧数据/坏值不崩，阶段仍按原 decide
        self.assertEqual(r["bids"], 1)
        self.assertEqual(r["repair_attempts"], 0)
        st = memory.get_state(RSID)
        self.assertEqual(st["bids"], "1")
        self.assertEqual(json.loads(st["disclosure_topics"]), [])
        self.assertEqual(st["disclosure_breadth"], "0")


if __name__ == "__main__":
    unittest.main()
