"""情绪模型论文对照测试（评价维度 / 效价-唤醒 / 调节 / 惯性 / 负荷）。

证明：
- 评价维度：低掌控 + 高唤醒（overload + 低电量）与高掌控 + 低唤醒（江滩/奶茶松弛日）能区分；
- 应对倾向 coping 随评价变：想找人说 / 想自己待 / 想摆烂 / 想出去走走；
- 同一天多次调用有情绪惯性（Kuppens et al. 2010）：计划已经变好，情绪不会立刻变脸；
  隔一段时间逐步恢复；同一时刻重复调用稳定（不漂移）；
- text() 带上“现在的劲/掌控/想怎么处理”，不报数值；旧字段/label/load/can_breakdown/baseline 不回归。

论文：Ortony/Clore/Collins 1988、Scherer 2001、Lazarus 1991（评价）；Russell 1980（效价-唤醒）；
Gross 1998（调节）；Kuppens/Oravecz/Tuerlinckx 2010（惯性）；McEwen 1998（负荷）。系数是工程近似。
"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import emotion, memory

DT = datetime.datetime

OVER = {
    "morning": "油画静物课，被陈老师当众挑刺，擦掉重来",
    "afternoon": "小组没人回，催到吵架",
    "evening": "画室改静物，还是不对，钱快没了",
    "note": "昨晚没睡好，今天又累又烦",
    "events": ["被老师当众批评", "小组拖了几天没人理", "画布又涨价", "昨晚熬夜"],
    "mood": "崩", "campus": "", "self_pick": "", "outing": "", "future": "",
}
OVER_LOW = dict(OVER, energy="低")
RELAX = {
    "morning": "没课睡到自然醒", "afternoon": "和室友拼奶茶", "evening": "傍晚去江滩看日落",
    "note": "江滩看日落", "mood": "江边风很舒服", "events": [], "campus": "",
    "self_pick": "在江滩坐着看人遛狗，什么都不想", "outing": "傍晚去江滩看日落", "future": "",
}
COOL = {
    "morning": "油画静物课，被陈老师当众挑刺", "afternoon": "当代艺术概述，小组分工",
    "evening": "在画室改静物", "note": "", "mood": "烦", "events": ["被老师当众批评"],
    "campus": "", "self_pick": "", "outing": "", "future": "",
}
NOW = DT(2026, 12, 16, 19, 0)


def _no_digits(text: str) -> bool:
    return not any(ch.isdigit() for ch in text)


def _cooling(sid: str, now: datetime.datetime = NOW):
    memory.set_state("cooling_until", str(now.timestamp() + 3600), session_id=sid)
    memory.set_state("cooling_started", str(now.timestamp()), session_id=sid)
    memory.set_state("cooling_reason", "老妈子来了", session_id=sid)


class T(TempDbMixin, unittest.TestCase):
    def _seed(self, sid: str, plan: dict, day: str = "2026-12-16"):
        memory.set_state("day_plan_day", day, session_id=sid)
        memory.set_state("day_plan", json.dumps(plan, ensure_ascii=False), session_id=sid)

    def test_appraisal_dimensions_and_old_contract(self):
        self._seed("qq_emotion_over", OVER)
        em = emotion.current("qq_emotion_over", NOW)
        for k in ("label", "valence", "load", "can_breakdown", "relax", "cause", "need", "energy", "themes",
                  "date", "at", "neg", "pos", "arousal", "control", "intensity", "coping"):
            self.assertIn(k, em, k)
        self.assertEqual(em["label"], "绷不住")
        self.assertGreaterEqual(em["load"], 60)
        self.assertTrue(em["can_breakdown"])
        self.assertLess(em["valence"], 0)
        self.assertGreater(em["arousal"], em["control"])          # 高唤醒、低掌控
        for k in ("arousal", "control", "intensity", "load"):
            self.assertGreaterEqual(em[k], 0)
            self.assertLessEqual(em[k], 100)
        self.assertGreaterEqual(em["intensity"], 70)
        self.assertIn("找人说", em["coping"])                    # 高压时想找人接住
        # 落 state 与 emotion_history（旧键仍在，新键追加）
        st = memory.get_state("qq_emotion_over")
        saved = json.loads(st["emotion_state"])
        self.assertEqual(saved["label"], "绷不住")
        for k in ("arousal", "control", "intensity", "coping", "inertia"):
            self.assertIn(k, saved, k)
        hist = json.loads(st["emotion_history"])
        self.assertEqual(hist[-1]["date"], "2026-12-16")
        for k in ("arousal", "control", "intensity", "coping"):
            self.assertIn(k, hist[-1], k)

    def test_compute_matches_current_without_history(self):
        self._seed("qq_emotion_compute", OVER)
        pure = emotion.compute("qq_emotion_compute", NOW)
        st = memory.get_state("qq_emotion_compute")
        self.assertNotIn("emotion_state", st)                    # compute 不写库（旧契约）
        cur = emotion.current("qq_emotion_compute", NOW)
        for k in ("label", "valence", "load", "arousal", "control", "intensity", "coping", "can_breakdown"):
            self.assertEqual(pure[k], cur[k], k)

    def test_low_control_high_arousal_under_stack(self):
        self._seed("qq_emotion_lowctl", OVER_LOW)
        em = emotion.current("qq_emotion_lowctl", DT(2026, 12, 16, 10, 0))
        self.assertEqual(em["label"], "绷不住")
        self.assertLessEqual(em["control"], 20)                  # 事情堆着 + 没电 → 使不上劲
        self.assertGreaterEqual(em["arousal"], 60)               # 但人还绷着、唤醒高
        self.assertGreaterEqual(em["intensity"], 70)
        self.assertGreaterEqual(em["load"], 80)
        self.assertTrue(em["can_breakdown"])
        self.assertIn("摆烂", em["coping"])                      # 低掌控 + 低电量 → 想摆烂/先躲

    def test_relaxed_day_high_control_low_arousal(self):
        self._seed("qq_emotion_relax", RELAX)
        em = emotion.current("qq_emotion_relax", NOW)
        self.assertEqual(em["label"], "有点轻松")
        self.assertTrue(em["relax"])
        self.assertFalse(em["can_breakdown"])
        self.assertGreaterEqual(em["valence"], 0.4)
        self.assertGreaterEqual(em["control"], 70)
        self.assertLessEqual(em["arousal"], 50)
        self.assertLess(em["intensity"], 40)
        self.assertIn("出去走走", em["coping"])                 # 松弛时想出门/讲松下来的那一下

    def test_cooling_hurts_and_withdraws(self):
        self._seed("qq_emotion_cool", COOL)
        _cooling("qq_emotion_cool")
        em = emotion.current("qq_emotion_cool", NOW)
        self.assertIn("受伤", em["label"])
        self.assertLess(em["valence"], 0)
        self.assertFalse(em["can_breakdown"])
        self.assertLessEqual(em["control"], 35)
        self.assertGreaterEqual(em["arousal"], 60)
        self.assertIn("自己待", em["coping"])                   # 受伤时想自己待一会儿

    def test_low_energy_late_wants_to_slack(self):
        em = emotion.current("qq_emotion_tired", DT(2026, 12, 16, 23, 40))
        self.assertEqual(em["label"], "没电/累")
        self.assertLess(em["energy"], 35)
        self.assertLessEqual(em["arousal"], 30)
        self.assertFalse(em["can_breakdown"])
        self.assertIn("摆烂", em["coping"])

    def test_inertia_same_day_then_recovers(self):
        sid = "qq_emotion_inertia"
        self._seed(sid, OVER_LOW)
        a = emotion.current(sid, DT(2026, 12, 16, 10, 0))
        self.assertEqual(a["inertia"], 0.0)
        self.assertEqual(a["label"], "绷不住")
        self.assertLess(a["valence"], -0.5)
        # 10:20 计划已经换成江滩/奶茶：评价本身应变成“有点轻松”，但情绪还带着上午的残差
        self._seed(sid, RELAX)
        b = emotion.current(sid, DT(2026, 12, 16, 10, 20))
        self._seed("qq_emotion_fresh_relax", RELAX)
        fresh = emotion.current("qq_emotion_fresh_relax", DT(2026, 12, 16, 10, 20))
        self.assertEqual(fresh["label"], "有点轻松")
        self.assertEqual(fresh["load"], 0)
        self.assertGreaterEqual(b["inertia"], 0.8)
        self.assertEqual(b["label"], "绷不住")                   # 惯性：没有立刻变脸
        self.assertTrue(b["can_breakdown"])
        self.assertGreater(b["load"], fresh["load"] + 50)
        self.assertLess(b["valence"], fresh["valence"] - 0.5)
        self.assertLess(b["valence"], 0)
        self.assertIn("还没缓过来", b["cause"])
        self.assertIn("找人说", b["coping"])
        # 11:30：开始缓过来，但仍没完全松
        c = emotion.current(sid, DT(2026, 12, 16, 11, 30))
        self.assertGreater(c["inertia"], 0)
        self.assertLess(c["load"], b["load"])
        self.assertGreater(c["valence"], b["valence"])
        self.assertGreater(c["control"], b["control"])
        self.assertLess(c["arousal"], b["arousal"])
        self.assertIn(c["label"], ("闷/委屈", "闷，但松了点"))
        # 14:00：能崩的感觉退下去，标签回到“松”的那一侧
        d = emotion.current(sid, DT(2026, 12, 16, 14, 0))
        self.assertFalse(d["can_breakdown"])
        self.assertLess(d["load"], c["load"])
        self.assertGreater(d["valence"], c["valence"])
        self.assertIn("松", d["label"])
        # 17:00：基本恢复
        e = emotion.current(sid, DT(2026, 12, 16, 17, 0))
        self.assertEqual(e["label"], "有点轻松")
        self.assertGreater(e["valence"], 0.4)
        self.assertLess(e["load"], 10)
        self.assertFalse(e["can_breakdown"])
        self.assertGreater(e["inertia"], 0)
        # 单调恢复：负荷一路降、效价一路升（惯性不是随机抖动）
        self.assertTrue(a["load"] > b["load"] > c["load"] > d["load"] > e["load"])
        self.assertTrue(a["valence"] < b["valence"] < c["valence"] < d["valence"] < e["valence"])

    def test_same_timestamp_repeat_is_stable(self):
        self._seed("qq_emotion_stable", RELAX)
        a = emotion.current("qq_emotion_stable", NOW)
        b = emotion.current("qq_emotion_stable", NOW)
        self.assertEqual(a["inertia"], 0.0)
        self.assertGreater(b["inertia"], 0.8)
        for k in ("label", "valence", "load", "arousal", "control", "intensity", "coping", "can_breakdown", "cause"):
            self.assertEqual(a[k], b[k], k)

    def test_text_has_three_dimensions_and_no_numbers(self):
        self.assertEqual(emotion.text(None), "")
        self._seed("qq_emotion_t_over", OVER)
        over = emotion.current("qq_emotion_t_over", NOW)
        self._seed("qq_emotion_t_relax", RELAX)
        relax = emotion.current("qq_emotion_t_relax", NOW)
        self._seed("qq_emotion_t_cool", COOL)
        _cooling("qq_emotion_t_cool")
        cool = emotion.current("qq_emotion_t_cool", NOW)
        tired = emotion.current("qq_emotion_t_tired", DT(2026, 12, 16, 23, 40))
        plain = emotion.current("qq_emotion_t_plain", NOW)
        texts = {
            "over": over, "relax": relax, "cool": cool, "tired": tired, "plain": plain,
        }
        for tag, em in texts.items():
            t = emotion.text(em)
            self.assertIn("现在的劲", t, tag)
            self.assertIn("掌控", t, tag)
            self.assertIn("想怎么处理", t, tag)
            self.assertIn("情绪：", t, tag)
            self.assertTrue(_no_digits(t), tag)                  # 提示词文本不报数值
        self.assertIn("绷不住", emotion.text(over))
        self.assertIn("我今天不想撑了", emotion.text(over))
        self.assertIn("想出去走走", emotion.text(relax))
        self.assertIn("松", emotion.text(relax))
        self.assertIn("受伤", emotion.text(cool))
        self.assertIn("想自己待", emotion.text(cool))
        self.assertIn("摆烂", emotion.text(tired))
        self.assertIn("可以说，也可以不说", emotion.text(plain))

    def test_baseline_still_uses_previous_days_only(self):
        memory.set_state("life_days", json.dumps({
            "2026-12-14": "被老师挑刺，画擦掉重来，食堂咸，钱紧，堵。",
            "2026-12-15": "熬夜，画歪，被说，累。",
        }, ensure_ascii=False), session_id="qq_emotion_base_diary")
        b1 = emotion.baseline("qq_emotion_base_diary", DT(2026, 12, 16, 7, 0))
        self.assertEqual(b1["label"], "底色偏低")
        self.assertEqual(b1["n"], 0)
        self.assertEqual(b1["diary_n"], 2)
        # emotion_history 只算今天之前；今天的高效价不能把底色拉起来
        memory.set_state("emotion_history", json.dumps([
            {"date": "2026-12-14", "valence": -0.5},
            {"date": "2026-12-15", "valence": -0.4},
            {"date": "2026-12-16", "valence": 0.9},
        ], ensure_ascii=False), session_id="qq_emotion_base_hist")
        b2 = emotion.baseline("qq_emotion_base_hist", DT(2026, 12, 16, 7, 0))
        self.assertEqual(b2["label"], "底色偏低")
        self.assertEqual(b2["n"], 2)
        self.assertLess(b2["valence"], 0)
        memory.set_state("emotion_history", json.dumps([
            {"date": "2026-12-15", "valence": 0.4},
        ], ensure_ascii=False), session_id="qq_emotion_base_pos")
        b3 = emotion.baseline("qq_emotion_base_pos", DT(2026, 12, 16, 7, 0))
        self.assertEqual(b3["label"], "底色偏松")
        self.assertEqual(b3["n"], 1)


if __name__ == "__main__":
    unittest.main()
