"""表达/深话题接入真实能量情绪 + 论文边界回归测试（docs/103 P1 #9）。

覆盖：
- 旧调用（无 session/state）：完全不读 DB/energy/emotion，输出与旧版一致（her_energy 旧值/旧权重）；
- 真实低电/正常/有劲：expression 模式权重、deep_topics 分支权重随 energy.predict 变化；
- 真实紧绷（负面评价/高唤醒/低掌控）vs 松弛（江滩/奶茶）：表达模式与深话题分支轻量变化；
- 真实 baseline（底色偏低/偏松）只做小乘子（Kuppens 基线）；
- 显式 state 快照 / ctx.session_id / use_real=False / 读失败回退；
- 只读共享：不写 energy_state/emotion_state/expression_hidden，不改 hidden，不覆盖显式 mood_carry；
- 论文与边界 docstring：OCC/Scherer/Russell/Gross/Kuppens；所引 DOI 必须出现在核对表
  docs/experiments/papers-simulation-2026-12-16.md 里（防止编 DOI）。

场景里的能量/情绪都来自真实 energy.predict / emotion.compute / emotion.baseline（临时 DB），
只有明确标注 state-only 的用例才用显式快照做隔离/回归。
"""
from __future__ import annotations
import copy, datetime, json, os, re, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import deep_topics, emotion, energy, expression, memory

DT = datetime.datetime
DAY = "2026-12-16"
NOW = DT(2026, 12, 16, 19, 0)       # 正常电量 + 中性情绪
LOW = DT(2026, 12, 16, 23, 40)      # 真实低电（昼夜节律低）+ 没电/累

OVER = {
    "morning": "油画静物课，被陈老师当众挑刺，擦掉重来",
    "afternoon": "小组没人回，催到吵架",
    "evening": "画室改静物，还是不对，钱快没了",
    "note": "昨晚没睡好，今天又累又烦",
    "events": ["被老师当众批评", "小组拖了几天没人理", "画布又涨价", "昨晚熬夜"],
    "mood": "崩", "campus": "", "self_pick": "", "outing": "", "future": "",
}
RELAX = {
    "morning": "没课睡到自然醒", "afternoon": "和室友拼奶茶", "evening": "傍晚去江滩看日落",
    "note": "江滩看日落", "mood": "江边风很舒服", "events": [], "campus": "",
    "self_pick": "在江滩坐着看人遛狗，什么都不想", "outing": "傍晚去江滩看日落", "future": "",
}
HIGH_PLAN = {
    "morning": "睡到自然醒", "afternoon": "在宿舍歇着", "evening": "躺床上歇着",
    "self_pick": "今天想歇着，什么都不干", "energy": "高",
}
NEUTRAL_EM = {"label": "平常/还行", "valence": 0.0, "load": 0.0, "relax": False, "arousal": 46.0, "control": 62.0}


def _seed_plan(sid: str, plan: dict) -> None:
    memory.set_state("day_plan_day", DAY, session_id=sid)
    memory.set_state("day_plan", json.dumps(plan, ensure_ascii=False), session_id=sid)


def _seed_baseline(sid: str, rows: list[tuple[str, float]]) -> None:
    hist = [{"date": f"2026-12-{13 + i:02d}", "at": 0.0, "label": label, "valence": val}
            for i, (label, val) in enumerate(rows)]
    memory.set_state("emotion_history", json.dumps(hist, ensure_ascii=False), session_id=sid)


def _assert_sums_to_one(tc: unittest.TestCase, w: dict) -> None:
    tc.assertAlmostEqual(sum(w.values()), 1.0, places=6)
    tc.assertTrue(all(v > 0 for v in w.values()))


class T(TempDbMixin, unittest.TestCase):
    # ---------- 旧行为 / fallback ----------
    def test_legacy_calls_do_not_read_real_state_and_keep_old_output(self):
        env_before = os.environ.get("XIAOMAN_EXPRESSION_AUTO")
        h = expression.appraise("别烦我，随便你")
        with mock.patch("domain.energy.predict") as me, \
                mock.patch("domain.emotion.compute") as mc, \
                mock.patch("domain.emotion.baseline") as mb:
            w0 = expression.effective_weights()
            expression.pick({"her_energy": 0.2}, hidden=h)
            expression.sample({"her_energy": 0.2}, n=20, seed=1, hidden=h)
            expression.effective_weights({"her_energy": 0.7}, session_id="qq_legacy", now=NOW, use_real=False)
            deep_topics.weights("money")
            deep_topics.pick("future", {"her_energy": 0.2}, seed=1)
            deep_topics.weights("future", {"her_energy": 0.7}, session_id="qq_legacy", now=NOW, use_real=False)
            self.assertEqual((me.call_count, mc.call_count, mb.call_count), (0, 0, 0))
        # 旧权重没变：默认 0.6 时 connect≈0.2474；ctx her_energy=0.6 与缺省一致
        _assert_sums_to_one(self, w0)
        for k, v in expression.effective_weights({"her_energy": 0.6}).items():
            self.assertAlmostEqual(w0[k], v, places=9)
        self.assertAlmostEqual(w0["connect"], 0.2474, places=3)
        self.assertEqual(expression.DEFAULT["her_energy"], 0.6)
        # deep_topics 旧基础权重/旧规则保持：money 基础 envy=0.20/0.88；future 低电旧规则 avoid×1.5
        self.assertAlmostEqual(deep_topics.weights("money")["envy"], 0.20 / 0.88, places=9)
        self.assertAlmostEqual(deep_topics.weights("money", {"her_energy": 0.6})["envy"], 0.20 / 0.88, places=9)
        self.assertAlmostEqual(deep_topics.weights("future", {"her_energy": 0.2})["avoid"], 0.48 / 1.16, places=9)
        # 旧隐藏状态规则（hurt→envy/avoid）仍生效
        money_h = deep_topics.weights("money", hidden={"hurt": 1.0})
        self.assertAlmostEqual(money_h["envy"], 0.30 / 0.97, places=9)
        # 旧常量/接口兼容
        self.assertEqual(expression.labels()["connect"], expression.MODES["connect"]["label"])
        self.assertIn("hurt", expression.HIDDEN_KEYS)
        self.assertTrue(expression.decay(expression.appraise("喜欢你"))["warmth"] > 0)
        self.assertEqual(deep_topics.detect("有钱人真好啊"), "money")
        b = deep_topics.pick("money", seed=1)
        self.assertIn("[深层的她·", deep_topics.block(b))
        self.assertIn("只占约35%", deep_topics.blend_guide(b))
        # 模块不改默认开关
        self.assertEqual(os.environ.get("XIAOMAN_EXPRESSION_AUTO"), env_before)

    # ---------- real_state 优先级/归一化 ----------
    def test_real_state_priority_normalization_and_fallback(self):
        _seed_plan("qq_rs_high", HIGH_PLAN)
        high = expression.real_state(session_id="qq_rs_high", now=NOW)
        ep = energy.predict("qq_rs_high", NOW)
        em = emotion.compute("qq_rs_high", NOW)
        bl = emotion.baseline("qq_rs_high", NOW)
        self.assertEqual(high["energy_source"], "session")
        self.assertGreater(high["her_energy"], 0.8)
        self.assertEqual(high["energy_raw"], ep["energy"])
        self.assertAlmostEqual(high["her_energy"], ep["energy"] / 100.0, places=9)
        self.assertEqual(high["emotion"], em)
        self.assertEqual(high["baseline"], bl)
        self.assertEqual(high["emotion_source"], "session")
        self.assertEqual(high["baseline_source"], "session")
        self.assertEqual(high["mood_carry"], "开心")
        self.assertTrue(high["real"])

        low = expression.real_state(session_id="qq_rs_low", now=LOW)
        self.assertEqual(low["energy_source"], "session")
        self.assertLess(low["her_energy"], 0.4)
        self.assertTrue(low["night"])
        self.assertEqual(low["mood_carry"], "低落")

        # 显式 state 快照优先；0–100 原值自动归一；缺失字段仍可由会话补
        for snap in ({"energy": 20}, {"her_energy": 0.2}, {"energy": 0.2}):
            rs = expression.real_state(state=snap)
            self.assertAlmostEqual(rs["her_energy"], 0.2, places=9)
            self.assertEqual(rs["energy_source"], "state")
            self.assertTrue(rs["real"])
        mixed = expression.real_state(state={"energy": 0.8}, session_id="qq_rs_high", now=NOW)
        self.assertEqual(mixed["energy_source"], "state")
        self.assertAlmostEqual(mixed["her_energy"], 0.8, places=9)
        self.assertEqual(mixed["emotion_source"], "session")      # 快照缺 emotion → 会话补
        self.assertEqual(mixed["baseline_source"], "session")
        bad = expression.real_state(state={"energy": "bad"})
        self.assertEqual(bad["energy_source"], "default")
        self.assertAlmostEqual(bad["her_energy"], 0.6, places=9)
        self.assertFalse(bad["real"])

        # 无会话/无快照 → 旧值 fallback，不读真实状态
        ctx_legacy = expression.real_state({"her_energy": 0.4})
        self.assertEqual(ctx_legacy["energy_source"], "ctx")
        self.assertAlmostEqual(ctx_legacy["her_energy"], 0.4, places=9)
        self.assertIsNone(ctx_legacy["emotion"])
        self.assertFalse(ctx_legacy["real"])
        default = expression.real_state()
        self.assertEqual(default["energy_source"], "default")
        self.assertAlmostEqual(default["her_energy"], 0.6, places=9)
        self.assertFalse(default["night"])
        self.assertEqual(default["mood_carry"], "平静")

        # now 可推导 night；显式 ctx["night"] 优先；use_real=False 完全回旧路径
        now_only = expression.real_state({}, now=LOW)
        self.assertTrue(now_only["night"])
        self.assertEqual(now_only["energy_source"], "default")       # 无会话/快照 → 仍回旧值
        self.assertAlmostEqual(now_only["her_energy"], 0.6, places=9)
        self.assertFalse(now_only["real"])
        self.assertFalse(expression.real_state({"night": False}, now=LOW)["night"])
        off = expression.real_state({"her_energy": 0.7}, session_id="qq_rs_low", now=LOW,
                                    state={"energy": 0.1}, use_real=False)
        self.assertEqual(off["energy_source"], "ctx")
        self.assertAlmostEqual(off["her_energy"], 0.7, places=9)
        self.assertIsNone(off["emotion"])
        self.assertFalse(off["night"])
        self.assertFalse(off["real"])

        # ctx 里带 session_id/now 与 kwargs 等价；输入 dict 不被修改
        ctx_in = {"session_id": "qq_rs_high", "now": NOW}
        snap_ctx = copy.deepcopy(ctx_in)
        via_ctx = expression.real_state(ctx_in)
        self.assertEqual(via_ctx["energy_source"], "session")
        self.assertAlmostEqual(via_ctx["her_energy"], high["her_energy"], places=9)
        self.assertEqual(ctx_in, snap_ctx)
        state_in = {"energy": 0.5, "emotion": dict(NEUTRAL_EM)}
        snap_state = copy.deepcopy(state_in)
        expression.real_state(state=state_in)
        self.assertEqual(state_in, snap_state)

    # ---------- 只读 + 读失败回退 ----------
    def test_read_only_shared_state_and_failure_fallback(self):
        sid = "qq_ro"
        _seed_plan(sid, HIGH_PLAN)
        before = copy.deepcopy(memory.get_state(sid))
        h = expression.decay(expression.appraise("别烦我，随便你"))
        h_before = dict(h)
        expression.real_state(session_id=sid, now=NOW)
        expression.effective_weights({"stage": 2}, hidden=h, session_id=sid, now=NOW)
        expression.pick({"stage": 2}, hidden=h, session_id=sid, now=NOW)
        expression.sample({"stage": 2}, n=10, seed=1, hidden=h, session_id=sid, now=NOW)
        deep_topics.weights("future", hidden=h, session_id=sid, now=NOW)
        deep_topics.pick("future", hidden=h, session_id=sid, now=NOW, seed=1)
        after = memory.get_state(sid)
        self.assertEqual(set(after.keys()), set(before.keys()))
        self.assertEqual(after, before)                       # 没有写 energy_state/emotion_state/expression_hidden
        self.assertEqual(h, h_before)                         # hidden 原 dict 不被修改
        # 读失败（energy/emotion 异常）→ 回退旧路径，不抛错
        with mock.patch("domain.energy.predict", side_effect=RuntimeError("boom")), \
                mock.patch("domain.emotion.compute", side_effect=RuntimeError("boom")), \
                mock.patch("domain.emotion.baseline", side_effect=RuntimeError("boom")):
            w_fb = expression.effective_weights({"her_energy": 0.7}, session_id="qq_low_x", now=NOW)
            w_legacy = expression.effective_weights({"her_energy": 0.7}, use_real=False)
            self.assertEqual(w_fb, w_legacy)
            d_fb = deep_topics.weights("future", {"her_energy": 0.7}, session_id="qq_low_x", now=NOW)
            d_legacy = deep_topics.weights("future", {"her_energy": 0.7}, use_real=False)
            self.assertEqual(d_fb, d_legacy)
        # use_real=False 时即使给了 state 也回旧路径
        self.assertEqual(
            expression.effective_weights({"her_energy": 0.7}, session_id="qq_ro", now=NOW,
                                         state={"energy": 0.1}, use_real=False),
            expression.effective_weights({"her_energy": 0.7}))

    # ---------- 真实能量 → 表达模式 ----------
    def test_low_and_high_real_energy_change_expression_modes(self):
        _seed_plan("qq_e_high", HIGH_PLAN)
        rs_low = expression.real_state(session_id="qq_e_low", now=LOW)
        rs_norm = expression.real_state(session_id="qq_e_norm", now=NOW)
        rs_high = expression.real_state(session_id="qq_e_high", now=NOW)
        self.assertLess(rs_low["her_energy"], 0.4)
        self.assertTrue(0.4 <= rs_norm["her_energy"] <= 0.8)
        self.assertGreater(rs_high["her_energy"], 0.8)
        self.assertEqual(rs_low["energy_source"], "session")
        # 低电场景应带"没电/累"的真实情绪（precondition；不是硬编码假值）
        self.assertTrue(expression.emotion_cues(rs_low["emotion"], rs_low["baseline"])["low"])

        w_low = expression.effective_weights({"stage": 2}, session_id="qq_e_low", now=LOW)
        w_norm = expression.effective_weights({"stage": 2}, session_id="qq_e_norm", now=NOW)
        w_high = expression.effective_weights({"stage": 2}, session_id="qq_e_high", now=NOW)
        for w in (w_low, w_norm, w_high):
            _assert_sums_to_one(self, w)
        # 低电：忙/冷/示弱升，关心/玩笑/分享/讨好降；关心不能是首位
        for k in ("busy", "cold", "vulnerable"):
            self.assertGreater(w_low[k], w_norm[k], k)
        for k in ("care", "tease", "share", "please"):
            self.assertLess(w_low[k], w_norm[k], k)
        self.assertLess(w_low["care"], w_low["connect"])
        self.assertLess(w_low["care"], w_low["busy"])
        # 有劲+松弛：分享/玩笑/接话升，冷/忙/示弱降
        for k in ("share", "tease", "connect"):
            self.assertGreater(w_high[k], w_norm[k], k)
        for k in ("cold", "busy", "vulnerable"):
            self.assertLess(w_high[k], w_norm[k], k)
        # 真实电量压过 ctx 里的旧假值；旧 ctx 单独仍走旧路径
        w_fake = expression.effective_weights({"stage": 2, "her_energy": 0.9}, session_id="qq_e_low", now=LOW)
        for k in w_low:
            self.assertAlmostEqual(w_fake[k], w_low[k], places=9)
        w_legacy_high = expression.effective_weights({"stage": 2, "her_energy": 0.9})
        self.assertGreater(w_legacy_high["tease"], expression.effective_weights({"stage": 2})["tease"])
        self.assertGreater(w_fake["busy"], w_legacy_high["busy"])
        self.assertLess(w_fake["care"], w_legacy_high["care"])
        # ctx 带 session_id/now 等价于 kwargs
        w_ctx = expression.effective_weights({"stage": 2, "session_id": "qq_e_low", "now": LOW})
        for k in w_low:
            self.assertAlmostEqual(w_ctx[k], w_low[k], places=9)
        # state 快照隔离：中性情绪下只有电量变化；中性快照=旧行为
        w_neutral = expression.effective_weights({"stage": 2}, state={"energy": 0.6, "emotion": NEUTRAL_EM})
        w_fallback = expression.effective_weights({"stage": 2})
        for k in w_fallback:
            self.assertAlmostEqual(w_neutral[k], w_fallback[k], places=9)
        w_sl = expression.effective_weights({"stage": 2}, state={"energy": 0.2, "emotion": NEUTRAL_EM})
        w_sh = expression.effective_weights({"stage": 2}, state={"energy": 0.9, "emotion": NEUTRAL_EM})
        for k in ("busy", "cold"):
            self.assertGreater(w_sl[k], w_fallback[k], k)
        self.assertLess(w_sl["care"], w_fallback["care"])
        for k in ("share", "tease", "connect"):
            self.assertGreater(w_sh[k], w_fallback[k], k)
        self.assertLess(w_sh["cold"], w_fallback["cold"])

    # ---------- 真实情绪 → 表达模式（紧绷 vs 松弛） ----------
    def test_real_tense_vs_relaxed_emotion_changes_expression(self):
        _seed_plan("qq_x_over", OVER)
        _seed_plan("qq_x_relax", RELAX)
        rs_over = expression.real_state(session_id="qq_x_over", now=NOW)
        rs_relax = expression.real_state(session_id="qq_x_relax", now=NOW)
        # 两个场景电量都不在低/高阈值（否则是电量规则在起作用）；底色都平稳
        self.assertTrue(0.4 <= rs_over["her_energy"] <= 0.8)
        self.assertTrue(0.4 <= rs_relax["her_energy"] <= 0.8)
        self.assertEqual(rs_over["baseline"]["label"], "底色平稳")
        self.assertEqual(rs_relax["baseline"]["label"], "底色平稳")
        c_over = expression.emotion_cues(rs_over["emotion"], rs_over["baseline"])
        c_relax = expression.emotion_cues(rs_relax["emotion"], rs_relax["baseline"])
        self.assertTrue(c_over["tense"])
        self.assertFalse(c_over["relax"])
        self.assertTrue(c_relax["relax"])
        self.assertFalse(c_relax["tense"])
        self.assertEqual(rs_over["mood_carry"], "低落")
        self.assertEqual(rs_relax["mood_carry"], "开心")

        w_over = expression.effective_weights({"stage": 2}, session_id="qq_x_over", now=NOW)
        w_relax = expression.effective_weights({"stage": 2}, session_id="qq_x_relax", now=NOW)
        w_base = expression.effective_weights({"stage": 2})
        for k in ("cold", "vulnerable", "please"):
            self.assertGreater(w_over[k], w_relax[k], k)
        for k in ("share", "tease", "connect", "care"):
            self.assertLess(w_over[k], w_relax[k], k)
        self.assertGreater(w_over["cold"], w_base["cold"])
        self.assertLess(w_over["share"], w_base["share"])
        self.assertGreater(w_relax["tease"], w_base["tease"])
        self.assertGreater(w_relax["share"], w_base["share"])
        self.assertLess(w_relax["cold"], w_base["cold"])

        # 隐藏状态与真实情绪相乘叠加，不互相覆盖；自动入口的 ctx（旧假电量/carry）也保留
        h = expression.new_hidden()
        imp = expression.appraise("别烦我，随便你")
        for k in expression.HIDDEN_KEYS:
            h[k] = max(-3.0, min(3.0, h[k] + float(imp.get(k, 0))))
        h = expression.decay(h)
        h_before = dict(h)
        auto_ctx = {"stage": 2, "his_mood": "平静", "her_energy": 0.25, "night": True, "sensitive": False,
                    "his_style": "正常", "his_disclosure": 1, "mood_carry": "低落"}
        w_hidden = expression.effective_weights(auto_ctx, hidden=h)
        w_hidden_over = expression.effective_weights(auto_ctx, hidden=h, session_id="qq_x_over", now=NOW)
        w_hidden_relax = expression.effective_weights(auto_ctx, hidden=h, session_id="qq_x_relax", now=NOW)
        self.assertEqual(h, h_before)
        # 同一隐藏状态下，紧绷 vs 松弛：冷/示弱/讨好升，分享/玩笑/接话/关心降
        for k in ("cold", "vulnerable", "please"):
            self.assertGreater(w_hidden_over[k], w_hidden_relax[k], k)
        for k in ("share", "tease", "connect", "care"):
            self.assertLess(w_hidden_over[k], w_hidden_relax[k], k)
        # 松弛情绪能把隐藏 hurt 带来的冷/示弱压下去，并抬高分享/玩笑
        for k in ("cold", "vulnerable"):
            self.assertLess(w_hidden_relax[k], w_hidden[k], k)
        for k in ("share", "tease"):
            self.assertGreater(w_hidden_relax[k], w_hidden[k], k)
        # 紧绷情绪仍让分享收、示弱/冷升（与隐藏状态同向叠加）
        self.assertLess(w_hidden_over["share"], w_hidden["share"])
        self.assertGreater(w_hidden_over["vulnerable"], w_hidden["vulnerable"])
        self.assertGreater(w_hidden_over["cold"], w_hidden["cold"])
        # 显式 mood_carry 不被真实 emotion/baseline 覆盖（仍由调用方/hidden 决定）
        w_carry_happy = expression.effective_weights({"mood_carry": "开心"}, session_id="qq_x_over", now=NOW)
        w_carry_low = expression.effective_weights({"mood_carry": "低落"}, session_id="qq_x_over", now=NOW)
        self.assertGreater(w_carry_happy["tease"], w_carry_low["tease"])
        self.assertGreater(w_carry_low["vulnerable"], w_carry_happy["vulnerable"])

    # ---------- 真实 baseline → 表达模式（轻推） ----------
    def test_real_baseline_lightly_bends_expression(self):
        _seed_baseline("qq_bl_neg", [("闷/委屈", -0.6), ("闷/委屈", -0.5), ("有点受伤", -0.55)])
        _seed_baseline("qq_bl_pos", [("心情不错", 0.5), ("有点轻松", 0.5), ("心情不错", 0.55)])
        rs_neg = expression.real_state(session_id="qq_bl_neg", now=NOW)
        rs_pos = expression.real_state(session_id="qq_bl_pos", now=NOW)
        self.assertEqual(rs_neg["baseline"]["label"], "底色偏低")
        self.assertEqual(rs_pos["baseline"]["label"], "底色偏松")
        self.assertAlmostEqual(rs_neg["her_energy"], rs_pos["her_energy"], places=9)   # 电量相同，隔离底色
        c_neg = expression.emotion_cues(rs_neg["emotion"], rs_neg["baseline"])
        c_pos = expression.emotion_cues(rs_pos["emotion"], rs_pos["baseline"])
        self.assertFalse(any(c_neg[k] for k in ("tense", "relax", "low", "up")))
        self.assertFalse(any(c_pos[k] for k in ("tense", "relax", "low", "up")))
        self.assertEqual(rs_neg["mood_carry"], "低落")
        self.assertEqual(rs_pos["mood_carry"], "开心")

        w_neg = expression.effective_weights({"stage": 2}, session_id="qq_bl_neg", now=NOW)
        w_pos = expression.effective_weights({"stage": 2}, session_id="qq_bl_pos", now=NOW)
        for k in ("vulnerable", "cold"):
            self.assertGreater(w_neg[k], w_pos[k], k)
        for k in ("share", "tease"):
            self.assertLess(w_neg[k], w_pos[k], k)
        # "轻"推：只应有小幅变化（乘子 ±5–8%，归一后更小）
        for k in w_neg:
            ratio = w_neg[k] / w_pos[k]
            self.assertGreater(ratio, 0.85, k)
            self.assertLess(ratio, 1.20, k)
        # 可选 carry 映射：中性 emotion 时底色决定 carry；显式 carry 仍不被覆盖
        self.assertEqual(expression.mood_from_state(NEUTRAL_EM, {"label": "底色偏低"}), "低落")
        self.assertEqual(expression.mood_from_state(NEUTRAL_EM, {"label": "底色偏松"}), "开心")
        self.assertEqual(expression.mood_from_state(NEUTRAL_EM, {"label": "底色平稳"}), "平静")
        self.assertEqual(expression.mood_from_state({"label": "绷不住", "load": 70, "arousal": 85, "control": 20,
                                                    "valence": -0.8}), "低落")
        self.assertEqual(expression.mood_from_state({"label": "有点轻松", "relax": True, "valence": 0.5}), "开心")
        w_carry_low = expression.effective_weights({"mood_carry": "低落"}, session_id="qq_bl_pos", now=NOW)
        w_carry_happy = expression.effective_weights({"mood_carry": "开心"}, session_id="qq_bl_pos", now=NOW)
        self.assertGreater(w_carry_low["care"], w_carry_happy["care"])
        self.assertGreater(w_carry_happy["tease"], w_carry_low["tease"])

    # ---------- 真实能量 → 深话题分支 ----------
    def test_low_and_high_real_energy_change_deep_branches(self):
        _seed_plan("qq_d_high", HIGH_PLAN)
        rs_low = expression.real_state(session_id="qq_d_low", now=LOW)
        rs_norm = expression.real_state(session_id="qq_d_norm", now=NOW)
        rs_high = expression.real_state(session_id="qq_d_high", now=NOW)
        self.assertLess(rs_low["her_energy"], 0.4)
        self.assertTrue(0.4 <= rs_norm["her_energy"] <= 0.8)
        self.assertGreater(rs_high["her_energy"], 0.8)

        def w(topic, sid, t):
            out = deep_topics.weights(topic, {}, session_id=sid, now=t)
            _assert_sums_to_one(self, out)
            return out

        low = {t: w(t, "qq_d_low", LOW) for t in deep_topics.BRANCHES}
        norm = {t: w(t, "qq_d_norm", NOW) for t in deep_topics.BRANCHES}
        high = {t: w(t, "qq_d_high", NOW) for t in deep_topics.BRANCHES}
        base = {t: deep_topics.weights(t) for t in deep_topics.BRANCHES}
        for t in deep_topics.BRANCHES:
            for k in norm[t]:
                self.assertAlmostEqual(norm[t][k], base[t][k], places=9)   # 正常电量+中性情绪=旧权重
        # 低电：回避/护着/习惯/累了升；想爬/想闯/想找人/还爱降
        self.assertGreater(low["money"]["avoid"], norm["money"]["avoid"])
        self.assertLess(low["money"]["climb"], norm["money"]["climb"])
        self.assertGreater(low["family"]["guard"], norm["family"]["guard"])
        self.assertLess(low["family"]["accept"], norm["family"]["accept"])
        self.assertLess(low["family"]["escape"], norm["family"]["escape"])
        self.assertGreater(low["future"]["avoid"], norm["future"]["avoid"])
        self.assertLess(low["future"]["risk"], norm["future"]["risk"])
        self.assertLess(low["future"]["stable"], norm["future"]["stable"])
        self.assertGreater(low["lonely"]["habit"], norm["lonely"]["habit"])
        self.assertLess(low["lonely"]["want"], norm["lonely"]["want"])
        self.assertGreater(low["art"]["tired"], norm["art"]["tired"])
        self.assertLess(low["art"]["love"], norm["art"]["love"])
        self.assertGreater(low["art"]["doubt"], norm["art"]["doubt"])
        self.assertGreater(low["art"]["inferior"], norm["art"]["inferior"])
        # 有劲+松弛：想爬/想闯/想稳/想找人/还爱/认了升；回避/累了/怕降
        self.assertGreater(high["money"]["climb"], norm["money"]["climb"])
        self.assertLess(high["money"]["avoid"], norm["money"]["avoid"])
        self.assertGreater(high["family"]["accept"], norm["family"]["accept"])
        self.assertLess(high["family"]["resent"], norm["family"]["resent"])
        self.assertGreater(high["future"]["risk"], norm["future"]["risk"])
        self.assertGreater(high["future"]["stable"], norm["future"]["stable"])
        self.assertLess(high["future"]["avoid"], norm["future"]["avoid"])
        self.assertGreater(high["lonely"]["want"], norm["lonely"]["want"])
        self.assertLess(high["lonely"]["afraid"], norm["lonely"]["afraid"])
        self.assertGreater(high["art"]["love"], norm["art"]["love"])
        self.assertLess(high["art"]["tired"], norm["art"]["tired"])
        self.assertLess(high["art"]["doubt"], norm["art"]["doubt"])
        # 真实电量压过 ctx 旧假值；旧 ctx 单独仍是旧路径
        fake_x = deep_topics.weights("money", {"her_energy": 0.9}, session_id="qq_d_low", now=LOW)
        real_x = low["money"]
        for k in real_x:
            self.assertAlmostEqual(fake_x[k], real_x[k], places=9)
        legacy_x = deep_topics.weights("money", {"her_energy": 0.9})
        for k in legacy_x:
            self.assertAlmostEqual(legacy_x[k], base["money"][k], places=9)
        # ctx 带 session_id/now 等价
        via_ctx = deep_topics.weights("money", {"session_id": "qq_d_low", "now": LOW})
        for k in via_ctx:
            self.assertAlmostEqual(via_ctx[k], real_x[k], places=9)
        # state 快照隔离：中性情绪下只有电量起作用；中性快照=旧权重
        s_mid = deep_topics.weights("money", state={"energy": 0.6, "emotion": NEUTRAL_EM})
        for k in base["money"]:
            self.assertAlmostEqual(s_mid[k], base["money"][k], places=9)
        s_low = deep_topics.weights("money", state={"energy": 0.2, "emotion": NEUTRAL_EM})
        s_high = deep_topics.weights("money", state={"energy": 0.9, "emotion": NEUTRAL_EM})
        self.assertGreater(s_low["avoid"], base["money"]["avoid"])
        self.assertLess(s_low["climb"], base["money"]["climb"])
        self.assertGreater(s_high["climb"], base["money"]["climb"])
        self.assertLess(s_high["avoid"], base["money"]["avoid"])
        s_art_high = deep_topics.weights("art", state={"energy": 0.9, "emotion": NEUTRAL_EM})
        self.assertGreater(s_art_high["love"], base["art"]["love"])
        self.assertLess(s_art_high["tired"], base["art"]["tired"])
        s_future_high = deep_topics.weights("future", state={"energy": 0.9, "emotion": NEUTRAL_EM})
        self.assertGreater(s_future_high["risk"], base["future"]["risk"])
        self.assertLess(s_future_high["avoid"], base["future"]["avoid"])
        # pick：真实低电、固定种子可复现，weight 与 weights() 一致；ctx 路径等价
        b1 = deep_topics.pick("future", {}, session_id="qq_d_low", now=LOW, seed=7)
        b2 = deep_topics.pick("future", {"session_id": "qq_d_low", "now": LOW}, seed=7)
        self.assertEqual(b1["id"], b2["id"])
        self.assertIn(b1["id"], [x["id"] for x in deep_topics.BRANCHES["future"]])
        self.assertAlmostEqual(b1["weight"], low["future"][b1["id"]], places=9)
        self.assertAlmostEqual(b2["weight"], b1["weight"], places=9)
        # 模拟自动入口：旧假电量 ctx 下传 session_id/now 后，低电 vs 正常仍变；use_real=False 回旧行为
        auto_ctx = {"stage": 2, "his_mood": "平静", "her_energy": 0.25, "night": True, "sensitive": False}
        a_low = deep_topics.weights("money", auto_ctx, session_id="qq_d_low", now=LOW)
        a_norm = deep_topics.weights("money", auto_ctx, session_id="qq_d_norm", now=NOW)
        self.assertGreater(a_low["avoid"], a_norm["avoid"])
        self.assertLess(a_low["climb"], a_norm["climb"])
        a_off = deep_topics.weights("money", auto_ctx, session_id="qq_d_low", now=LOW, use_real=False)
        for k in a_off:
            self.assertAlmostEqual(a_off[k], deep_topics.weights("money", auto_ctx)[k], places=9)

    # ---------- 真实情绪 → 深话题分支（紧绷 vs 松弛） ----------
    def test_real_tense_vs_relaxed_emotion_changes_deep_branches(self):
        _seed_plan("qq_d_over", OVER)
        _seed_plan("qq_d_relax", RELAX)
        rs_over = expression.real_state(session_id="qq_d_over", now=NOW)
        rs_relax = expression.real_state(session_id="qq_d_relax", now=NOW)
        self.assertTrue(0.4 <= rs_over["her_energy"] <= 0.8)
        self.assertTrue(0.4 <= rs_relax["her_energy"] <= 0.8)
        self.assertEqual(rs_over["baseline"]["label"], "底色平稳")
        self.assertEqual(rs_relax["baseline"]["label"], "底色平稳")
        c_over = expression.emotion_cues(rs_over["emotion"], rs_over["baseline"])
        c_relax = expression.emotion_cues(rs_relax["emotion"], rs_relax["baseline"])
        self.assertTrue(c_over["tense"])
        self.assertTrue(c_relax["relax"])

        over = {t: deep_topics.weights(t, {}, session_id="qq_d_over", now=NOW) for t in deep_topics.BRANCHES}
        relax = {t: deep_topics.weights(t, {}, session_id="qq_d_relax", now=NOW) for t in deep_topics.BRANCHES}
        base = {t: deep_topics.weights(t) for t in deep_topics.BRANCHES}
        for t in deep_topics.BRANCHES:
            _assert_sums_to_one(self, over[t])
            _assert_sums_to_one(self, relax[t])
        # money：紧绷→酸/回避/想爬降；松弛→认命/想爬升、回避/酸降
        for k in ("envy", "avoid"):
            self.assertGreater(over["money"][k], relax["money"][k], k)
        for k in ("climb", "resign"):
            self.assertLess(over["money"][k], relax["money"][k], k)
        self.assertGreater(over["money"]["avoid"], base["money"]["avoid"])
        self.assertLess(relax["money"]["avoid"], base["money"]["avoid"])
        # family：紧绷→护着/怨/想逃升，认了/保持距离降
        for k in ("guard", "resent", "escape"):
            self.assertGreater(over["family"][k], relax["family"][k], k)
        for k in ("accept", "distance"):
            self.assertLess(over["family"][k], relax["family"][k], k)
        # future：紧绷→回避/迷茫升，想稳/想闯降
        for k in ("avoid", "lost"):
            self.assertGreater(over["future"][k], relax["future"][k], k)
        for k in ("stable", "risk"):
            self.assertLess(over["future"][k], relax["future"][k], k)
        # lonely：紧绷→有点怕/嘴硬升，习惯了/想找人降
        for k in ("afraid", "mouth"):
            self.assertGreater(over["lonely"][k], relax["lonely"][k], k)
        for k in ("habit", "want"):
            self.assertLess(over["lonely"][k], relax["lonely"][k], k)
        # art：紧绷→怀疑/自卑/累了升，还爱降
        for k in ("doubt", "inferior", "tired"):
            self.assertGreater(over["art"][k], relax["art"][k], k)
        self.assertLess(over["art"]["love"], relax["art"]["love"])

        # 隐藏状态仍与情绪相乘，不被覆盖
        h = expression.decay(expression.appraise("别烦我，随便你"))
        h_before = dict(h)
        h_only = deep_topics.weights("money", {"her_energy": 0.25}, hidden=h)
        h_over = deep_topics.weights("money", {"her_energy": 0.25}, hidden=h, session_id="qq_d_over", now=NOW)
        self.assertEqual(h, h_before)
        self.assertGreater(h_over["avoid"], h_only["avoid"])
        self.assertGreater(h_over["envy"], h_only["envy"])
        self.assertLess(h_over["climb"], h_only["climb"])

        # 真实 baseline 对分支只做轻推（Kuppens 基线）
        _seed_baseline("qq_d_bl_neg", [("闷/委屈", -0.6), ("闷/委屈", -0.5), ("有点受伤", -0.55)])
        _seed_baseline("qq_d_bl_pos", [("心情不错", 0.5), ("有点轻松", 0.5), ("心情不错", 0.55)])
        rs_neg = expression.real_state(session_id="qq_d_bl_neg", now=NOW)
        rs_pos = expression.real_state(session_id="qq_d_bl_pos", now=NOW)
        self.assertEqual(rs_neg["baseline"]["label"], "底色偏低")
        self.assertEqual(rs_pos["baseline"]["label"], "底色偏松")
        self.assertAlmostEqual(rs_neg["her_energy"], rs_pos["her_energy"], places=9)
        for t, pos_up in (("money", ("envy", "avoid")), ("future", ("avoid",)),
                          ("art", ("inferior", "doubt")), ("lonely", ("afraid",))):
            wn = deep_topics.weights(t, {}, session_id="qq_d_bl_neg", now=NOW)
            wp = deep_topics.weights(t, {}, session_id="qq_d_bl_pos", now=NOW)
            for k in pos_up:
                self.assertGreater(wn[k], wp[k], f"{t}.{k}")
            for k in wn:
                ratio = wn[k] / wp[k]
                self.assertGreater(ratio, 0.80, f"{t}.{k}")
                self.assertLess(ratio, 1.20, f"{t}.{k}")
        self.assertLess(deep_topics.weights("art", {}, session_id="qq_d_bl_neg", now=NOW)["love"],
                        deep_topics.weights("art", {}, session_id="qq_d_bl_pos", now=NOW)["love"])
        self.assertLess(deep_topics.weights("lonely", {}, session_id="qq_d_bl_neg", now=NOW)["want"],
                        deep_topics.weights("lonely", {}, session_id="qq_d_bl_pos", now=NOW)["want"])

    def test_factor_tables_only_reference_known_branches(self):
        """乘子表里不许有拼错/不存在的分支 id（否则因子静默失效，测试也看不出来）。"""
        tables = ("_ENERGY_LOW", "_ENERGY_HIGH", "_EMO_TENSE", "_EMO_RELAX", "_EMO_LOW", "_EMO_UP",
                  "_BASE_LOW", "_BASE_HIGH")
        for name in tables:
            table = getattr(deep_topics, name)
            self.assertTrue(table, name)
            for topic, factors in table.items():
                self.assertIn(topic, deep_topics.BRANCHES, f"{name}.{topic}")
                ids = {b["id"] for b in deep_topics.BRANCHES[topic]}
                for bid, factor in factors.items():
                    self.assertIn(bid, ids, f"{name}.{topic}.{bid}")
                    self.assertGreater(factor, 0.5, f"{name}.{topic}.{bid}")
                    self.assertLess(factor, 2.0, f"{name}.{topic}.{bid}")
        # 线索/映射对缺失/坏字段健壮：不抛错、中性返回 False/平静
        self.assertEqual(expression.emotion_cues(), {"tense": False, "relax": False, "low": False,
                                                     "up": False, "base": ""})
        self.assertEqual(expression.emotion_cues({"arousal": "bad", "label": None}),
                         {"tense": False, "relax": False, "low": False, "up": False, "base": ""})
        self.assertEqual(expression.mood_from_state(), "平静")
        self.assertEqual(expression.mood_from_state({"label": "绷不住", "load": 65}), "低落")

    # ---------- 文档：论文/边界/DOI ----------
    def test_docstrings_cover_papers_boundaries_and_verified_dois(self):
        ex_doc = expression.__doc__ or ""
        dp_doc = deep_topics.__doc__ or ""
        for name, doc in (("expression", ex_doc), ("deep_topics", dp_doc)):
            for who in ("Ortony", "Scherer", "Russell", "Gross", "Kuppens"):
                self.assertIn(who, doc, f"{name} docstring 应引用 {who}")
            for word in ("工程近似", "只读", "不写", "边界"):
                self.assertIn(word, doc, f"{name} docstring 应写清 {word}")
        # 对外函数 docstring 写清旧调用/只读/回退语义
        for fn in (expression.real_state, expression.effective_weights, deep_topics.weights, deep_topics.pick):
            self.assertIn("只读", fn.__doc__ or "", fn.__qualname__)
            self.assertIn("旧", fn.__doc__ or "", fn.__qualname__)
        # 所引 DOI 必须能在核对表里找到（不编 DOI）；若核对表缺失则跳过该子检查
        papers = Path(__file__).resolve().parents[1] / "docs" / "experiments" / "papers-simulation-2026-12-16.md"
        pat = re.compile(r"10\.\d{4,9}/[A-Za-z0-9._-]+")
        found = set()
        for doc in (ex_doc, dp_doc):
            for m in pat.findall(doc):
                found.add(m.rstrip("."))
        self.assertTrue(found, "docstring 应给真实 DOI 或明确不给")
        if papers.exists():
            verified = papers.read_text(encoding="utf-8")
            for doi in sorted(found):
                self.assertIn(doi, verified, f"DOI 未在核对表中出现（疑似编造）：{doi}")
