"""能量模型论文对照测试（Borbély 1982/2016 双过程模型 + 睡眠债 + 午后低谷）。

证明：
- 熬夜（energy_state 历史 / 消息时间 / 计划里的“熬夜”）→ 次日睡眠债高、能量低、day_level 低；
- 午后 13–15 点有独立的餐后/节律低谷；
- 睡眠债白天逐步恢复，睡得好会还掉一部分；
- 旧数据（只有 energy/boredom 的 energy_state）仍能反推睡眠债；day_level 考虑睡眠债；
- 旧 API/字段/范围不回归。

都是工程近似：论文给的是机制（Process S 睡眠压力、Process C 昼夜节律、睡眠债），具体系数是本仓库标定。
"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import energy, memory

DT = datetime.datetime
D = datetime.date


def _no_digits(text: str) -> bool:
    return not any(ch.isdigit() for ch in text)


class T(TempDbMixin, unittest.TestCase):
    def test_late_night_raises_next_morning_sleep_debt_and_lowers_energy(self):
        # 12-15 夜里熬到 12-16 凌晨 01:40：current 落 energy_history / energy_state
        energy.current("qq_energy_late", DT(2026, 12, 16, 1, 40))
        morning = energy.predict("qq_energy_late", DT(2026, 12, 16, 9, 43))
        ctrl = energy.predict("qq_energy_ctrl", DT(2026, 12, 16, 9, 43))
        self.assertEqual(ctrl["sleep_debt"], 0)
        self.assertGreaterEqual(morning["sleep_debt"], 30)
        self.assertGreater(morning["sleep_debt"], ctrl["sleep_debt"] + 20)
        self.assertLess(morning["energy"], ctrl["energy"] - 8)
        self.assertLessEqual(morning["energy"], 50)             # 掉到“低”
        self.assertEqual(morning["energy_level"], "低")
        self.assertIn("熬夜", morning["sleep_quality"])
        self.assertLess(morning["sleep_hours"], 6.5)
        self.assertEqual(morning["sleep_source"], "history")
        self.assertIn("缺觉", morning["advice"])
        self.assertTrue(_no_digits(morning["advice"]))
        self.assertEqual(energy.day_level("qq_energy_late", D(2026, 12, 16)), "低")

    def test_late_message_time_also_counts_as_staying_up(self):
        memory.add_message_pair("qq_energy_msg", "在吗", "还没睡呢")
        db = memory._db()
        db.execute("UPDATE messages SET at=? WHERE session_id='qq_energy_msg'",
                   (DT(2026, 12, 16, 1, 50).timestamp(),))
        db.commit()
        db.close()
        em = energy.predict("qq_energy_msg", DT(2026, 12, 16, 9, 43))
        ctrl = energy.predict("qq_energy_ctrl", DT(2026, 12, 16, 9, 43))
        self.assertEqual(em["sleep_source"], "message")
        self.assertGreaterEqual(em["sleep_debt"], 30)
        self.assertIn("熬夜", em["sleep_quality"])
        self.assertLess(em["energy"], ctrl["energy"] - 8)

    def test_plan_cue_late_night_lowers_energy(self):
        memory.set_state("day_plan_day", "2026-12-16", session_id="qq_energy_cue")
        memory.set_state("day_plan", json.dumps({"morning": "昨晚熬夜赶作业"}, ensure_ascii=False),
                         session_id="qq_energy_cue")
        em = energy.predict("qq_energy_cue", DT(2026, 12, 16, 9, 43))
        ctrl = energy.predict("qq_energy_ctrl", DT(2026, 12, 16, 9, 43))
        self.assertEqual(em["sleep_source"], "plan")
        self.assertGreaterEqual(em["sleep_debt"], 15)
        self.assertIn("熬夜", em["sleep_quality"])
        self.assertLess(em["energy"], ctrl["energy"] - 3)

    def test_future_tonight_plan_does_not_count_as_last_night(self):
        # 今天计划“晚上熬夜赶作业”是还没发生的事，不该让今天上午的睡眠债/电量背锅
        memory.set_state("day_plan_day", "2026-12-16", session_id="qq_energy_future")
        memory.set_state("day_plan", json.dumps({"evening": "晚上熬夜赶作业"}, ensure_ascii=False),
                         session_id="qq_energy_future")
        em = energy.predict("qq_energy_future", DT(2026, 12, 16, 9, 43))
        self.assertEqual(em["sleep_debt"], 0)
        self.assertEqual(em["sleep_source"], "normal")

    def test_good_sleep_cue_marks_quality_and_keeps_debt_low(self):
        memory.set_state("day_plan_day", "2026-12-16", session_id="qq_energy_good")
        memory.set_state("day_plan", json.dumps({"morning": "没课睡到自然醒"}, ensure_ascii=False),
                         session_id="qq_energy_good")
        em = energy.predict("qq_energy_good", DT(2026, 12, 16, 10, 0))
        self.assertEqual(em["sleep_debt"], 0)
        self.assertEqual(em["sleep_quality"], "睡得不错")
        self.assertEqual(em["sleep_source"], "plan")

    def test_afternoon_dip_and_components(self):
        # 周六（2026-12-19）没课，排除上课/活动对午后低谷的干扰
        a = energy.predict("qq_energy_dip", DT(2026, 12, 19, 10, 0))
        c = energy.predict("qq_energy_dip", DT(2026, 12, 19, 14, 0))
        d = energy.predict("qq_energy_dip", DT(2026, 12, 19, 17, 0))
        self.assertGreater(c["post_lunch_dip"], 0)
        self.assertEqual(a["post_lunch_dip"], 0)
        self.assertEqual(d["post_lunch_dip"], 0)
        self.assertLess(c["energy"], a["energy"])
        self.assertLess(c["energy"], d["energy"])
        self.assertIn("午后低谷", c["rhythm"])
        comp = c["components"]
        for k in ("circadian", "post_lunch_dip", "sleep_debt", "activity", "in_class", "plan", "exam", "self_pick"):
            self.assertIn(k, comp)
        self.assertEqual(comp["circadian"], energy.HOUR_ENERGY[14])
        self.assertEqual(comp["post_lunch_dip"], -6.0)
        self.assertAlmostEqual(sum(comp.values()), c["energy"], delta=1.5)
        self.assertEqual(c["energy"], max(0, min(100, round(sum(comp.values())))))

    def test_sleep_debt_recovers_across_the_day(self):
        energy.current("qq_energy_recover", DT(2026, 12, 16, 1, 40))
        morning = energy.predict("qq_energy_recover", DT(2026, 12, 16, 9, 43))
        noon = energy.predict("qq_energy_recover", DT(2026, 12, 16, 14, 0))
        evening = energy.predict("qq_energy_recover", DT(2026, 12, 16, 19, 0))
        self.assertGreater(morning["sleep_debt"], noon["sleep_debt"])
        self.assertGreater(noon["sleep_debt"], evening["sleep_debt"])
        self.assertGreater(morning["sleep_debt"], evening["sleep_debt"] + 10)
        self.assertGreaterEqual(morning["sleep_penalty"], noon["sleep_penalty"])
        self.assertGreaterEqual(noon["sleep_penalty"], evening["sleep_penalty"])

    def test_good_night_reduces_residual_debt(self):
        energy.current("qq_energy_resid", DT(2026, 12, 16, 1, 40))
        plain = energy.predict("qq_energy_resid", DT(2026, 12, 17, 10, 0))
        self.assertGreater(plain["sleep_debt"], 20)
        memory.set_state("day_plan_day", "2026-12-17", session_id="qq_energy_resid")
        memory.set_state("day_plan", json.dumps({"morning": "没课睡到自然醒"}, ensure_ascii=False),
                         session_id="qq_energy_resid")
        good = energy.predict("qq_energy_resid", DT(2026, 12, 17, 10, 0))
        self.assertLess(good["sleep_debt"], plain["sleep_debt"] - 5)
        self.assertEqual(good["sleep_quality"], "睡得不错")
        self.assertGreater(good["energy"], plain["energy"])

    def test_legacy_low_energy_state_derives_sleep_debt(self):
        # 旧数据只有 date/energy/boredom（如 agency/emotion 测试里手写的 energy_state）
        memory.set_state("energy_state", json.dumps({"date": "2026-12-15", "energy": 30, "boredom": 30}),
                         session_id="qq_energy_legacy")
        em = energy.predict("qq_energy_legacy", DT(2026, 12, 16, 10, 0))
        self.assertGreaterEqual(em["sleep_debt"], 20)
        self.assertEqual(em["sleep_source"], "legacy")
        self.assertEqual(em["sleep_quality"], "没睡好")
        ctrl = energy.predict("qq_energy_ctrl", DT(2026, 12, 16, 10, 0))
        self.assertLess(em["energy"], ctrl["energy"])
        self.assertEqual(energy.day_level("qq_energy_legacy", D(2026, 12, 16)), "低")

    def test_day_level_considers_sleep_debt(self):
        memory.set_state("energy_state", json.dumps({"date": "2026-12-15", "energy": 70, "boredom": 30, "sleep_debt": 55}),
                         session_id="qq_energy_debt")
        self.assertEqual(energy.day_level("qq_energy_debt", D(2026, 12, 16)), "低")
        memory.set_state("energy_state", json.dumps({"date": "2026-12-15", "energy": 70, "boredom": 30, "sleep_debt": 5}),
                         session_id="qq_energy_ok")
        self.assertEqual(energy.day_level("qq_energy_ok", D(2026, 12, 16)), "正常")

    def test_current_persists_new_fields_and_old_contract(self):
        memory.set_state("day_plan_day", "2026-12-15", session_id="qq_energy_contract")
        memory.set_state("day_plan", json.dumps({
            "morning": "上午上油画材料技法课", "afternoon": "下午上素描课", "evening": "在画室改静物第三版",
        }, ensure_ascii=False), session_id="qq_energy_contract")
        em = energy.current("qq_energy_contract", DT(2026, 12, 15, 9, 43))
        st = memory.get_state("qq_energy_contract")
        self.assertIn("energy_state", st)
        self.assertIn("energy_history", st)
        saved = json.loads(st["energy_state"])
        for k in ("energy", "boredom", "energy_level", "energy_label", "boredom_label", "advice", "activity",
                  "in_class", "date", "at", "sleep_debt", "sleep_quality", "sleep_hours", "rhythm",
                  "sleep_source", "sleep_penalty", "post_lunch_dip", "circadian", "components"):
            self.assertIn(k, em, k)
            self.assertIn(k, saved, k)
        self.assertGreaterEqual(em["energy"], 0)
        self.assertLessEqual(em["energy"], 100)
        morning = energy.predict("qq_energy_contract", DT(2026, 12, 15, 9, 43))
        night = energy.predict("qq_energy_contract", DT(2026, 12, 15, 23, 40))
        self.assertGreater(morning["energy"], night["energy"])
        # 低电量日仍走老 advice / 旧 day_level 取值域
        memory.set_state("day_plan", json.dumps({"morning": "上课", "energy": "低"}, ensure_ascii=False),
                         session_id="qq_energy_contract")
        low = energy.predict("qq_energy_contract", DT(2026, 12, 15, 10, 0))
        self.assertLess(low["energy"], 55)
        self.assertIn("允许歇着", low["advice"])
        self.assertIn(energy.day_level("qq_energy_contract", D(2026, 12, 15)), ("低", "正常", "高"))


if __name__ == "__main__":
    unittest.main()
