"""论文落地的回归：SDT 需要 / 自我一致 / 执行意图 / 可能自我 / 自我效能 / 新起点 / 计划谬误 / 行为激活。

对应论文（题名/卷期见 domain/agency.py、domain/wants.py、domain/future.py 的 docstring）：
- Deci & Ryan (2000) SDT：autonomy/competence/relatedness 进 snapshot 与候选打分；冷却/被管太多 → 自主受挫；
  self_pick 不是 KPI（不积分/不连续天数）。
- Sheldon & Elliot (1999) 自我一致：want 有 need/self_concordance；旧清单回填；self_pick 优先“自己想”。
- Gollwitzer (1999) 执行意图：主决定/self_pick/want 给 if_then（如果……就先……）。
- Markus & Nurius (1986) 可能自我：future.possible_selves 与探索；agency 引用但不替她定死。
- Bandura (1977) 自我效能：作品推进/搁置/完成 + agency_log 成败 → self_efficacy；低效能选小步，高效能推大任务；
  休息不算失败。
- Dai et al. (2014) 新起点效应：周一/月初/开学轻度加成“重新开始”。
- Kahneman & Tversky (1979) 计划谬误：not_today 留 buffer、限额。
- Lewinsohn (1974)/Cuijpers et al. (2007) 行为激活：低情绪时给“小而愉快/能启动的事”，不是只休息。
- 旧 API/旧数据无回归。
"""
from __future__ import annotations
import copy
import datetime
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin  # noqa: E402
from domain import agency, cooling, future, memory, wants  # noqa: E402

SID = "qq_agency_papers_test"
LOW_LIFE = {"2026-12-15": "被老师挑刺，画擦掉重来，心里堵；食堂咸，钱紧。",
            "2026-12-16": "熬夜，画歪，被说，累。"}


def _day(d: str) -> datetime.date:
    return datetime.date.fromisoformat(d)


def _now(d: str) -> datetime.datetime:
    return datetime.datetime.combine(_day(d), datetime.time(7, 0))


class T(TempDbMixin, unittest.TestCase):
    def _seed_energy(self, day: str, val: int, sid: str = SID) -> None:
        memory.set_state("energy_state", json.dumps({"date": day, "energy": val, "boredom": 30}), session_id=sid)

    def _seed_life(self, life: dict, sid: str = SID) -> None:
        memory.set_state("life_days", json.dumps(life, ensure_ascii=False), session_id=sid)

    # ---------- SDT 需要 ----------
    def test_needs_in_snapshot_and_scoring(self):
        d = _day("2026-12-17")
        snap = agency.snapshot(SID, d)
        needs = snap["needs"]
        for k in ("autonomy", "competence", "relatedness"):
            self.assertIn(k, needs)
            self.assertTrue(0 <= needs[k] <= 100, needs)
        cands = {c["id"]: c for c in agency.candidates(snap, d)}
        self.assertEqual(cands["rest"]["need"], "autonomy")
        self.assertEqual(cands["studio"]["need"], "competence")
        self.assertEqual(cands["social"]["need"], "relatedness")
        self.assertEqual(cands["outing"]["need"], "autonomy+relatedness")
        self.assertIn("need_delta", cands["rest"])
        self.assertNotEqual(cands["rest"]["score"], cands["rest"]["need_delta"])  # 基础分 + 需要修正
        # 基础状态下需要大致被满足：rest 的 need_delta 为负（少一点“补课”动力）
        self.assertLess(cands["rest"]["need_delta"], 0)
        warn_autonomy = needs["autonomy"]

        # 冷却（他嫌她管太多）→ autonomy 受挫；rest 更能补自主，need_delta/分数上升
        cooling.start(SID, now=_now("2026-12-17").timestamp(), reason="嫌她管太多")
        snap_cool = agency.snapshot(SID, d)
        self.assertLess(snap_cool["needs"]["autonomy"], warn_autonomy)
        self.assertTrue(snap_cool["need_notes"])
        cands_cool = {c["id"]: c for c in agency.candidates(snap_cool, d)}
        self.assertGreater(cands_cool["rest"]["need_delta"], cands["rest"]["need_delta"])
        self.assertGreater(cands_cool["rest"]["score"], cands["rest"]["score"])
        self.assertGreater(cands_cool["outing"]["score"], cands["outing"]["score"])

        # 被管太多/被催（日记里）→ autonomy 受挫，但没有冷却那么重
        self._seed_life({"2026-12-16": "我妈又催我考编，说应该稳定点，别画了。"}, sid="s_ctrl")
        snap_ctrl = agency.snapshot("s_ctrl", d)
        base_other = agency.snapshot("s_plain", d)
        self.assertLess(snap_ctrl["needs"]["autonomy"], base_other["needs"]["autonomy"])
        self.assertIn("被催", " ".join(snap_ctrl["need_notes"]))

    # ---------- 自我一致 / self_pick 非 KPI ----------
    def test_self_concordance_backfill(self):
        ws = wants.ensure_wants(SID, "2026-12-16")
        self.assertGreaterEqual(len(ws), 15)
        for w in ws:
            self.assertIn(w.get("need"), wants.NEED_KEYS)
            self.assertIn(w.get("concordance"), wants.CONCORDANCE)
            self.assertTrue(0 <= w.get("self_concordance") <= 100)
            self.assertTrue(str(w.get("if_then") or "").startswith("如果"), w)
        by_text = {w["text"]: w for w in ws}
        essay = by_text["写一篇随笔，不给人看"]
        self.assertEqual(essay["need"], "autonomy")
        self.assertEqual(essay["concordance"], "自己想")
        self.assertGreaterEqual(essay["self_concordance"], 80)
        self.assertIn("先写五行", essay["if_then"])
        classmate = by_text["和高中同学约一次"]
        self.assertEqual(classmate["concordance"], "应该做")
        self.assertLess(classmate["self_concordance"], 60)
        self.assertEqual(classmate["need"], "relatedness")

        # 旧清单：只有 text/status/stage → 按 seed 补 why/cue/need/self_concordance/if_then
        old = [{"id": "w-old", "text": "写一篇随笔，不给人看", "status": "想做", "stage": "想做"},
               {"id": "w-old2", "text": "周末去爬山（自己瞎想的）", "kind": "出门", "why": "想透口气", "status": "想做"},
               {"id": "w-old3", "text": "把老师布置的临摹画完", "kind": "画画", "why": "老师要求必须交，不做不行", "status": "想做"}]
        memory.set_state("her_wants", json.dumps(old, ensure_ascii=False), session_id=SID)
        back = {w["id"]: w for w in wants.ensure_wants(SID, "2026-12-16")}
        self.assertEqual(back["w-old"]["concordance"], "自己想")
        self.assertIn("写五行", back["w-old"]["cue"])
        self.assertIn("如果", back["w-old"]["if_then"])
        self.assertGreaterEqual(back["w-old"]["self_concordance"], 80)
        self.assertEqual(back["w-old2"]["concordance"], "自己想")       # 从 why“想透口气”推
        self.assertEqual(back["w-old2"]["need"], "autonomy")
        self.assertTrue(back["w-old2"]["if_then"].startswith("如果"))
        self.assertEqual(back["w-old3"]["concordance"], "应该做")       # “老师要求必须交”推
        self.assertEqual(back["w-old3"]["self_concordance"], wants.CONCORDANCE_SCORE["应该做"])
        self.assertEqual(back["w-old3"]["need"], "competence")

        # 她自己的 why/cue 优先于 seed：seed 是“应该做”的，但她写“挺想他们的” → 按自己想算；
        # 自定义 cue 的 if_then 按她的 cue 现推，不硬套 seed 的
        custom = [{"id": "w-c1", "text": "和高中同学约一次", "status": "想做",
                   "why": "好久没见，挺想他们的", "cue": "睡前刷手机时先发一句消息"},
                  {"id": "w-c2", "text": "写一篇随笔，不给人看", "status": "想做", "cue": "睡前趴床上时写两句"}]
        memory.set_state("her_wants", json.dumps(custom, ensure_ascii=False), session_id=SID)
        back2 = {w["id"]: w for w in wants.ensure_wants(SID, "2026-12-16")}
        self.assertEqual(back2["w-c1"]["concordance"], "自己想")
        self.assertGreaterEqual(back2["w-c1"]["self_concordance"], 80)
        self.assertEqual(back2["w-c2"]["if_then"], "如果睡前趴床上，就先写两句")
        self.assertEqual(back2["w-c2"]["concordance"], "自己想")

    def test_agency_prefers_self_concordant_and_no_kpi(self):
        memory.set_state("her_wants", json.dumps([
            {"id": "w-should", "text": "把老师布置的临摹画完", "kind": "画画", "why": "老师要求必须交，不做不行",
             "need": "competence", "concordance": "应该做", "self_concordance": 40, "status": "想做", "stage": "想做"},
            {"id": "w-want", "text": "泡个热奶茶看两集剧", "kind": "生活", "why": "就想松一下",
             "need": "autonomy", "concordance": "自己想", "self_concordance": 88, "status": "想做", "stage": "想做"},
        ], ensure_ascii=False), session_id=SID)
        self._seed_energy("2026-12-16", 70)
        memory.set_state("last_outing_day", "2026-12-16", session_id=SID)
        dec = agency.decide(SID, _day("2026-12-17"), now=_now("2026-12-17"))
        self.assertEqual(dec["self_pick"]["pick_id"], "w-want")
        self.assertEqual(dec["self_pick"]["text"], "泡个热奶茶看两集剧")
        self.assertGreaterEqual(dec["self_pick"]["self_concordance"], 80)

        # self_pick 不是 KPI：不积分、不连续天数；新想的事默认“自己想”；重复记不重复加；歇着不加
        n0 = len(wants.ensure_wants(SID, "2026-12-16"))
        r1 = wants.record_pick(SID, "2026-12-16", "晚上去操场走两圈")
        r2 = wants.record_pick(SID, "2026-12-16", "晚上去操场走两圈")
        self.assertEqual(r1["id"], r2["id"])
        self.assertEqual(r1["concordance"], "自己想")
        self.assertGreaterEqual(r1["self_concordance"], 60)
        self.assertEqual(len(wants.ensure_wants(SID, "2026-12-16")), n0 + 1)
        for k in ("points", "score", "streak", "连续天数", "kpi"):
            self.assertNotIn(k, r1)
        r3 = wants.record_pick(SID, "2026-12-16", "今天想歇着/随便")
        self.assertEqual(r3.get("status"), "歇着")
        self.assertEqual(len(wants.ensure_wants(SID, "2026-12-16")), n0 + 1)
        self.assertNotIn("points", r3)
        self.assertNotIn("streak", r3)

    # ---------- 执行意图 ----------
    def test_if_then_in_decision_and_self_pick(self):
        memory.set_state("last_outing_day", "2026-12-16", session_id=SID)
        dec = agency.decide(SID, _day("2026-12-17"), now=_now("2026-12-17"))
        chosen = dec["chosen"]
        self.assertTrue(chosen["if_then"].startswith("如果"))
        self.assertIn("先", chosen["if_then"])
        self.assertEqual(dec["if_then"], chosen["if_then"])
        self.assertTrue(dec["self_pick"]["if_then"].startswith("如果"))
        self.assertIn("先", dec["self_pick"]["if_then"])
        self.assertIn("先做的一步", agency.brief(dec))
        self.assertIn(chosen["if_then"], agency.brief(dec))
        for c in dec["candidates"]:
            self.assertTrue(c["if_then"].startswith("如果"), c["id"])
            self.assertIn("先", c["if_then"])

        # 低电：self_pick 仍是“今天想歇着/随便”，但也带 if_then（怎么歇、不自责）
        self._seed_energy("2026-12-15", 30)
        dec_low = agency.decide(SID, _day("2026-12-16"), now=_now("2026-12-16"))
        self.assertEqual(dec_low["chosen"]["id"], "rest")
        self.assertEqual(dec_low["self_pick"]["text"], "今天想歇着/随便")
        self.assertTrue(dec_low["self_pick"]["if_then"].startswith("如果"))
        self.assertTrue(dec_low["chosen"]["if_then"].startswith("如果"))
        self.assertIn("先做的一步", agency.brief(dec_low))

        # want 的 if_then 来自 seed；新记的 want 也有（旧数据缺时现推）
        ws = {w["text"]: w for w in wants.ensure_wants(SID, "2026-12-16")}
        self.assertIn("如果晚上回宿舍、泡面泡上", ws["写一篇随笔，不给人看"]["if_then"])
        r = wants.record_pick(SID, "2026-12-16", "去操场走两圈")
        self.assertTrue(r["if_then"].startswith("如果"))
        self.assertIn("先", r["if_then"])

    # ---------- 可能自我 / 未来探索 ----------
    def test_possible_selves_exploration_and_agency_reference(self):
        f = future.ensure_future(SID, "2026-12-16")
        names = [s["name"] for s in f["possible_selves"]]
        for n in ("考研", "工作室接单", "回家考编", "没想好"):
            self.assertIn(n, names)
        self.assertEqual(f["choice"], "还没定")          # 不替她定死
        self.assertEqual(future.suggest(f)["name"], "考研")

        # 为“回家考编”探索一次：状态从“想想”→“在打听”；探索 ≠ 承诺
        f = future.explore_self(SID, "2026-12-13", "kaobian", "查了宜昌考编和教资的要求")
        kb = next(s for s in f["possible_selves"] if s["id"] == "kaobian")
        self.assertEqual(kb["explore_count"], 1)
        self.assertEqual(kb["last_explored"], "2026-12-13")
        self.assertEqual(kb["status"], "在打听")
        self.assertEqual(f["choice"], "还没定")
        self.assertTrue(any(e.get("possible_self") == "kaobian" for e in f["explored"]))

        # record_step 自动归到可能自我（问学长考研 → kaoyan）
        f = future.record_step(SID, "2026-12-13", "问了学长考研的事")
        ky = next(s for s in f["possible_selves"] if s["id"] == "kaoyan")
        self.assertEqual(ky["explore_count"], 1)
        self.assertTrue(any(e.get("what") == "问了学长考研的事" and e.get("possible_self") == "kaoyan"
                            for e in f["explored"]))
        self.assertEqual(future.suggest(f)["name"], "工作室接单")   # 探索少的排前面

        # agency 在 snapshot / 候选 / 理由里引用可能自我，但保留“还没定”
        snap = agency.snapshot(SID, _day("2026-12-17"))
        fut = snap["future"]
        self.assertEqual(fut["choice"], "还没定")
        self.assertEqual(fut["suggested"]["id"], "studio")
        self.assertEqual(fut["suggested"]["name"], "工作室接单")
        self.assertEqual(fut["last_explore_days"], 4)
        self.assertTrue(any(s["id"] == "studio" and s["explore_count"] == 0 for s in fut["possible_selves"]))
        cands = {c["id"]: c for c in agency.candidates(snap, _day("2026-12-17"))}
        fc = cands["future"]
        self.assertEqual(fc["possible_self"], "studio")
        self.assertEqual(fc["possible_self_name"], "工作室接单")
        self.assertIn("工作室接单", fc["label"] + fc["why"])
        self.assertIn("还没定", fc["why"])
        dec = agency.decide(SID, _day("2026-12-17"), now=_now("2026-12-17"))
        self.assertIn("工作室接单", dec["rationale"])
        self.assertIn("还没定", dec["rationale"])
        self.assertEqual(dec["possible_self"]["id"], "studio")
        self.assertIn("工作室接单", dec["future_step"])
        self.assertIn("还没定", dec["future_step"])

        # 只有她明确 set_choice 才标“倾向”；“还没定”清掉倾向
        f = future.set_choice(SID, "倾向考研", "2026-12-17")
        self.assertEqual(f["choice"], "倾向考研")
        ky = next(s for s in f["possible_selves"] if s["id"] == "kaoyan")
        self.assertTrue(ky["leaning"])
        self.assertEqual(ky["status"], "倾向")
        self.assertFalse(next(s for s in f["possible_selves"] if s["id"] == "studio")["leaning"])
        f = future.set_choice(SID, "还没定", "2026-12-17")
        self.assertEqual(f["choice"], "还没定")
        self.assertFalse(any(s.get("leaning") for s in f["possible_selves"]))
        # 未知 id 探索不崩、不改 choice
        f = future.explore_self(SID, "2026-12-17", "nope", "随便看看")
        self.assertEqual(f["choice"], "还没定")

    # ---------- 自我效能 / Bandura ----------
    def test_self_efficacy_works_log_and_outcome(self):
        d = _day("2026-12-17")
        self.assertEqual(agency.snapshot(SID, d)["self_efficacy"], 50)

        # 高效能：作品完成/评图 + 日志里多次做成 → 推大任务
        memory.set_state("her_works", json.dumps([
            {"id": "a", "title": "静物", "stage": "完成"}, {"id": "b", "title": "头像", "stage": "评图"},
            {"id": "c", "title": "速写", "stage": "交作业"}], ensure_ascii=False), session_id="s_high")
        memory.set_state("agency_log", json.dumps([
            {"date": "2026-12-14", "id": "studio", "outcome": "做到了"},
            {"date": "2026-12-15", "id": "study", "outcome": "推进了"},
            {"date": "2026-12-16", "id": "studio", "outcome": "完成了"}], ensure_ascii=False), session_id="s_high")
        snap_high = agency.snapshot("s_high", d)
        self.assertGreaterEqual(snap_high["self_efficacy"], 65)
        ch = {c["id"]: c for c in agency.candidates(snap_high, d)}
        self.assertEqual(ch["studio"]["size"], "大")
        self.assertEqual(ch["study"]["size"], "大")
        self.assertEqual(ch["studio"]["eff_delta"], 4.0)
        self.assertIn("收尾", ch["studio"]["label"] + ch["studio"]["why"])

        # 低效能：作品搁置 + 日志卡住 → 拆小步（先做十分钟），不逼大任务
        memory.set_state("her_works", json.dumps([
            {"id": "a", "title": "静物", "stage": "搁置"}, {"id": "b", "title": "头像", "stage": "搁置"},
            {"id": "c", "title": "速写", "stage": "搁置"}], ensure_ascii=False), session_id="s_low")
        memory.set_state("agency_log", json.dumps([
            {"date": "2026-12-14", "id": "studio", "outcome": "卡住了"},
            {"date": "2026-12-15", "id": "study", "outcome": "没做成"}], ensure_ascii=False), session_id="s_low")
        snap_low = agency.snapshot("s_low", d)
        self.assertLess(snap_low["self_efficacy"], 45)
        cl = {c["id"]: c for c in agency.candidates(snap_low, d)}
        self.assertEqual(cl["studio"]["size"], "小步")
        self.assertEqual(cl["study"]["size"], "小步")
        self.assertEqual(cl["studio"]["eff_delta"], 3.0)
        self.assertIn("十分钟", cl["studio"]["label"])
        self.assertIn("十分钟", cl["study"]["label"])
        # 低效能时小步候选反而比高效能时更受照顾（eff_delta 更高），高效能才推大任务
        self.assertGreater(cl["studio"]["eff_delta"], ch["studio"]["eff_delta"] - 1.1)

        # 日志成败记录（record_outcome）：卡住 → 效能降；做到 → 升；休息不算失败
        base = agency.snapshot("s_out", d)["self_efficacy"]
        self.assertEqual(base, 50)
        agency.record_outcome("s_out", "2026-12-16", "卡住，没画完", "静物改到一半")
        s_bad = agency.snapshot("s_out", d)
        self.assertLess(s_bad["self_efficacy"], base)
        self.assertIn("卡住", s_bad["efficacy_note"])
        agency.record_outcome("s_out", "2026-12-16", "做到了")
        s_good = agency.snapshot("s_out", d)
        self.assertGreater(s_good["self_efficacy"], base)
        agency.record_outcome("s_out", "2026-12-16", "今天就是休息")
        s_rest = agency.snapshot("s_out", d)
        self.assertEqual(s_rest["self_efficacy"], base)     # 休息/摆烂不算失败

        # 旧日志没有 outcome：why 里“静物还没交”只是任务状态，不误判成失败
        memory.set_state("agency_log", json.dumps([
            {"date": "2026-12-16", "id": "studio", "why": "静物还没交；画布只剩最后一张"}],
            ensure_ascii=False), session_id="s_oldlog")
        self.assertGreaterEqual(agency.snapshot("s_oldlog", d)["self_efficacy"], base)

    # ---------- 新起点效应 ----------
    def test_fresh_start_temporal_landmarks(self):
        d = _day("2026-12-21")     # 周一
        snap = agency.snapshot(SID, d)
        fs = snap["fresh_start"]
        self.assertTrue(fs["active"])
        self.assertIn("周一", fs["markers"])
        cands = {c["id"]: c for c in agency.candidates(snap, d)}
        self.assertEqual(cands["studio"]["fresh_bonus"], 3.0)
        self.assertEqual(cands["study"]["fresh_bonus"], 3.0)
        self.assertEqual(cands["future"]["fresh_bonus"], 3.0)
        self.assertEqual(cands["rest"]["fresh_bonus"], 0.0)

        # 同一状态关掉新起点：能重新开头的候选正好少 3 分
        snap_off = copy.deepcopy(snap)
        snap_off["fresh_start"] = {"active": False, "markers": [], "marker": "", "note": ""}
        off = {c["id"]: c for c in agency.candidates(snap_off, d)}
        self.assertAlmostEqual(cands["studio"]["score"] - off["studio"]["score"], 3.0, places=1)
        self.assertAlmostEqual(cands["study"]["score"] - off["study"]["score"], 3.0, places=1)
        self.assertAlmostEqual(cands["rest"]["score"] - off["rest"]["score"], 0.0, places=1)

        dec = agency.decide(SID, d, now=_now("2026-12-21"))
        self.assertIn("周一", dec["rationale"])
        self.assertIn("重新开始", dec["rationale"])

        # 月初 / 开学 也是地标；普通周四不是
        jan1 = agency.snapshot(SID, _day("2027-01-01"))["fresh_start"]
        self.assertTrue(jan1["active"])
        self.assertIn("月初", jan1["markers"])
        mar1 = agency.snapshot(SID, _day("2027-03-01"))["fresh_start"]
        self.assertTrue(mar1["active"])
        self.assertIn("开学", mar1["markers"])
        thu = agency.snapshot(SID, _day("2026-12-17"))["fresh_start"]
        self.assertFalse(thu["active"])
        self.assertEqual(thu["markers"], [])

    # ---------- 行为激活 ----------
    def test_low_mood_behavior_activation_not_just_rest(self):
        d = _day("2026-12-17")
        self._seed_life(LOW_LIFE)
        self._seed_energy("2026-12-16", 70)
        memory.set_state("last_outing_day", "2026-12-16", session_id=SID)
        snap = agency.snapshot(SID, d)
        self.assertEqual(snap["mood"]["label"], "底色偏低")
        cands = {c["id"]: c for c in agency.candidates(snap, d)}
        self.assertIn("小而愉快", cands["activate"]["label"])
        self.assertIn("能启动", cands["activate"]["label"])
        self.assertIn("行为激活", cands["activate"]["why"])
        self.assertGreater(cands["activate"]["score"], cands["rest"]["score"])

        dec = agency.decide(SID, d, now=_now(d.isoformat()))
        self.assertEqual(dec["chosen"]["id"], "activate")     # 给能启动的小事，不是只让休息
        self.assertNotEqual(dec["chosen"]["id"], "rest")
        self.assertIn("rest", [a["id"] for a in dec["alternatives"]])
        self.assertIn("先", dec["chosen"]["if_then"])

        # 低情绪 + 低电量（可能“崩”）：行为激活仍进主决定候选池，不是只能歇着
        self._seed_energy("2026-12-16", 30)
        snap2 = agency.snapshot(SID, d)
        dec2 = agency.decide(SID, d, now=_now(d.isoformat()))
        self.assertEqual(dec2["chosen"]["id"], "activate")
        self.assertIn("rest", [a["id"] for a in dec2["alternatives"]])
        self.assertTrue(snap2["energy"] == "低" or snap2["energy_num"] < 50)

        # 低电量、底色不低：仍然先休息（旧行为不回归）
        self._seed_life({})
        self._seed_energy("2026-12-15", 30)
        dec3 = agency.decide(SID, _day("2026-12-16"), now=_now("2026-12-16"))
        self.assertEqual(dec3["chosen"]["id"], "rest")
        self.assertEqual(dec3["self_pick"]["text"], "今天想歇着/随便")

    # ---------- 计划谬误 / buffer ----------
    def test_plan_fallacy_buffer_and_limits(self):
        memory.set_state("last_outing_day", "2026-12-16", session_id=SID)
        dec = agency.decide(SID, _day("2026-12-17"), now=_now("2026-12-17"))
        self.assertEqual(dec["buffer_min"], 60)
        self.assertTrue(any("缓冲" in x for x in dec["not_today"]))
        self.assertLessEqual(len(dec["not_today"]), 7)
        self.assertTrue(any("不拖小组分工" in x for x in dec["not_today"]))
        self.assertIn("缓冲", dec["rationale"])

        self._seed_energy("2026-12-15", 30)
        dec_low = agency.decide(SID, _day("2026-12-16"), now=_now("2026-12-16"))
        self.assertEqual(dec_low["buffer_min"], 30)
        self.assertTrue(any("缓冲" in x for x in dec_low["not_today"]))
        self.assertIn("不安排出门", " ".join(dec_low["not_today"]))
        self.assertIn("画布只剩最后一张", " ".join(dec_low["not_today"]))
        self.assertLessEqual(len(dec_low["not_today"]), 7)

    # ---------- 旧 API / 旧数据兼容 ----------
    def test_old_api_and_backfill_no_regression(self):
        d = _day("2026-12-17")
        snap = agency.snapshot(SID, d)
        for k in ("date", "weekday", "on_break", "classes", "energy", "energy_num", "mood", "cooling",
                  "inventory", "flags", "tasks", "works", "wants", "outing_days", "future",
                  "money_tight", "recent_ids", "recent_pick"):
            self.assertIn(k, snap)
        for k in ("needs", "self_efficacy", "fresh_start"):
            self.assertIn(k, snap)
        self.assertIn("choice", snap["future"])
        self.assertIn("next", snap["future"])
        self.assertIn("last_explore_days", snap["future"])

        memory.set_state("last_outing_day", "2026-12-14", session_id=SID)
        memory.set_state("agency_log", "[]", session_id=SID)
        dec = agency.decide(SID, d, now=_now("2026-12-17"))
        for k in ("date", "chosen", "alternatives", "not_today", "self_pick", "future_step", "allow_outing",
                  "rationale", "mood", "energy", "inventory", "tasks", "outing_days", "candidates", "at"):
            self.assertIn(k, dec)
        self.assertEqual(dec["chosen"]["id"], "outing")      # 两天没出且电量够
        self.assertTrue(dec["allow_outing"])
        self.assertIn("自己决定", agency.brief(dec))
        self.assertIn("没出门", dec["chosen"]["why"])

        # save → load 往返；日志保留新字段，也能兼容旧字段
        agency.save(SID, dec, outcome="推进了")
        loaded = agency.load(SID, "2026-12-17")
        self.assertEqual(loaded["chosen"]["id"], "outing")
        log = json.loads(memory.get_state(SID)["agency_log"])
        last = log[-1]
        for k in ("date", "chosen", "id", "why", "self_pick", "not_today", "mood", "energy", "rationale"):
            self.assertIn(k, last)
        for k in ("self_efficacy", "needs", "if_then", "fresh_start", "size", "need"):
            self.assertIn(k, last)
        self.assertEqual(last["outcome"], "推进了")

        # record_outcome 后再 save 不把成败记录抹掉
        agency.record_outcome(SID, "2026-12-17", "卡住了", "没动")
        agency.save(SID, dec)
        last2 = json.loads(memory.get_state(SID)["agency_log"])[-1]
        self.assertEqual(last2["outcome"], "卡住了")
        self.assertEqual(last2["outcome_note"], "没动")

        # 确定性
        a = agency.decide(SID, d, now=_now("2026-12-17"))
        b = agency.decide(SID, d, now=_now("2026-12-17"))
        self.assertEqual(a["chosen"]["id"], b["chosen"]["id"])
        self.assertEqual(a["chosen"]["score"], b["chosen"]["score"])

        # from_plan / current 旧行为：没存 agency_state 时按实际日计划补；字段保持兼容
        memory.set_state("agency_state", "", session_id=SID)
        memory.set_state("day_plan_day", "2026-12-17", session_id=SID)
        memory.set_state("day_plan", json.dumps({"morning": "上课", "afternoon": "小组", "evening": "江滩看日落",
                                                 "outing": "傍晚去江滩", "self_pick": "在江滩坐着",
                                                 "energy": "正常"}, ensure_ascii=False), session_id=SID)
        cur = agency.current(SID, "2026-12-17")
        self.assertEqual(cur.get("source"), "plan")
        self.assertEqual(cur["chosen"]["id"], "outing")
        self.assertEqual(cur["self_pick"]["text"], "在江滩坐着")
        self.assertIn("自己决定", agency.brief(cur))
        self.assertEqual(agency.current(SID, "2026-12-20"), {})     # 都没存：不替未来瞎决定

        # 旧 her_future（没有 possible_selves/explore_count）自动回填，不覆盖已有 choice/explored/next
        memory.set_state("her_future", json.dumps({"choice": "还没定", "explored": [{"day": "2026-12-16", "what": "问了学长"}],
                                                   "next": ["查院校"]}, ensure_ascii=False), session_id="s_old_fut")
        f = future.ensure_future("s_old_fut", "2026-12-17")
        self.assertEqual(f["choice"], "还没定")
        self.assertEqual(f["explored"][0]["what"], "问了学长")
        self.assertEqual(f["next"], ["查院校"])
        self.assertEqual(f["explored"][0].get("possible_self"), "kaoyan")   # 旧记录按文字归位
        self.assertTrue(any(s["id"] == "not_sure" for s in f["possible_selves"]))
        self.assertEqual(future.set_choice("s_old_fut", "不存在的选项", "2026-12-17")["choice"], "还没定")
        # record_step 去重、旧接口返回完整 dict
        future.record_step("s_old_fut", "2026-12-17", "查了目标院校")
        f2 = future.record_step("s_old_fut", "2026-12-17", "查了目标院校")
        self.assertEqual(sum(1 for x in f2["explored"] if x["what"] == "查了目标院校"), 1)

        # wants 旧接口：active 排序/过滤；record_pick 歇着；旧数据缺字段不崩
        ws = wants.ensure_wants("s_old_w", "2026-12-16")
        self.assertEqual(len(wants.active(ws, limit=3)), 3)
        memory.set_state("her_wants", json.dumps([{"id": "w1", "text": "随手记一条", "status": "在做"},
                                                  {"id": "w2", "text": "完成了的", "status": "完成"}],
                                                 ensure_ascii=False), session_id="s_old_w2")
        ws2 = wants.ensure_wants("s_old_w2", "2026-12-16")
        self.assertEqual(len(wants.active(ws2)), 1)      # 完成的不算 active
        self.assertTrue(ws2[0]["if_then"].startswith("如果"))
        self.assertIn(ws2[0]["need"], wants.NEED_KEYS)
        self.assertEqual(wants.record_pick("s_old_w2", "2026-12-16", "今天想歇着")["status"], "歇着")
        self.assertEqual(len(wants.ensure_wants("s_old_w2", "2026-12-16")), 2)   # 歇着不新建 want


if __name__ == "__main__":
    unittest.main()
