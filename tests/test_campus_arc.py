"""校园连续剧情弧：3 天一条弧、5 条循环、按日期确定性推进；坏数据/旧数据不崩。"""
from __future__ import annotations
import datetime
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain import campus_arc, world

R = Path(__file__).resolve().parents[1]
D0 = datetime.date(2026, 12, 16)   # 第 0 天：第一条弧（小唐的吹风机）stage 0
ARC_KEYS = {"id", "title", "person", "stage", "stage_text", "day_index", "days_left", "arc_len"}


def _d(n: int) -> datetime.date:
    return D0 + datetime.timedelta(days=n)


class T(unittest.TestCase):
    def test_data_file_keeps_existing_content(self):
        # world.json 里原有内容不能丢；campus_arcs 要能直接 json 读出来
        raw = json.loads((R / "data/world.json").read_text(encoding="utf-8"))
        self.assertIn("campus_arcs", raw)
        for k in ("people", "campus_people", "campus_plans", "campus_tasks", "campus_calendar", "week"):
            self.assertIn(k, raw)
        self.assertEqual(len(raw["campus_arcs"]), 5)

    def test_data_shape_and_storylines(self):
        arcs = campus_arc.arcs()
        self.assertEqual(len(arcs), 5)
        ids = [a["id"] for a in arcs]
        self.assertEqual(len(set(ids)), 5)
        for a in arcs:
            for k in ("id", "title", "person"):
                self.assertTrue(isinstance(a[k], str) and a[k], (a["id"], k))
            self.assertEqual(a["days"], 3)
            self.assertEqual(len(a["stages"]), 3)
            self.assertTrue(all(isinstance(x, str) and len(x) >= 12 for x in a["stages"]))
            self.assertEqual(len(a["mood"]), 3)
            self.assertTrue(a["tags"])
        # 5 条剧情弧都对：吹风机 / 小组PPT / 综测表 / 江汉路 / 陈老师评图
        blob = "".join(st for a in arcs for st in a["stages"])
        for kw in ("吹风机", "PPT", "综测", "江汉路", "陈老师"):
            self.assertIn(kw, blob)
        # 是日常剧情，不是任务/KPI
        for bad in ("KPI", "积分", "打卡", "绩效", "完成率"):
            self.assertNotIn(bad, blob)

    def test_for_day_contract(self):
        info = campus_arc.for_day(D0)
        self.assertEqual(set(info), ARC_KEYS)
        self.assertEqual(info["stage"], 0)
        self.assertEqual(info["day_index"], 0)
        self.assertEqual(info["days_left"], 2)
        self.assertEqual(info["arc_len"], 3)
        for k in ("id", "title", "person", "stage_text"):
            self.assertTrue(isinstance(info[k], str) and info[k], k)
        self.assertEqual(campus_arc.current(D0), info)
        # date / datetime / ISO 字符串（带时间也行）都认
        self.assertEqual(campus_arc.for_day(datetime.datetime(2026, 12, 16, 22, 30)), info)
        self.assertEqual(campus_arc.for_day("2026-12-16"), info)
        self.assertEqual(campus_arc.for_day("2026-12-16T21:05:00"), info)

    def test_three_days_same_arc_progress(self):
        arcs = campus_arc.arcs()
        infos = [campus_arc.for_day(_d(i)) for i in range(3)]
        self.assertEqual({x["id"] for x in infos}, {arcs[0]["id"]})
        self.assertEqual([x["title"] for x in infos], [arcs[0]["title"]] * 3)
        self.assertEqual([x["person"] for x in infos], [arcs[0]["person"]] * 3)
        self.assertEqual([x["stage"] for x in infos], [0, 1, 2])
        self.assertEqual([x["day_index"] for x in infos], [0, 1, 2])
        self.assertEqual([x["days_left"] for x in infos], [2, 1, 0])
        self.assertEqual([x["arc_len"] for x in infos], [3, 3, 3])
        self.assertEqual([x["stage_text"] for x in infos], arcs[0]["stages"])

    def test_fourth_day_switches_arc(self):
        arcs = campus_arc.arcs()
        d4 = _d(3)
        info = campus_arc.for_day(d4)
        self.assertEqual(info["id"], arcs[1]["id"])
        self.assertNotEqual(info["id"], arcs[0]["id"])
        self.assertEqual(info["stage"], 0)
        self.assertEqual(info["days_left"], 2)
        # 第 4-6 天是第二条弧完整的 3 天
        infos = [campus_arc.for_day(_d(3 + i)) for i in range(3)]
        self.assertEqual({x["id"] for x in infos}, {arcs[1]["id"]})
        self.assertEqual([x["stage"] for x in infos], [0, 1, 2])
        self.assertEqual([x["stage_text"] for x in infos], arcs[1]["stages"])

    def test_five_arcs_cycle(self):
        arcs = campus_arc.arcs()
        infos = [campus_arc.for_day(_d(i)) for i in range(15)]
        self.assertEqual([x["id"] for x in infos], [a["id"] for a in arcs for _ in range(3)])
        self.assertEqual([x["stage"] for x in infos], [0, 1, 2] * 5)
        # 每条弧的三个阶段文本都真的轮到过
        for a in arcs:
            seen = {x["stage_text"] for x in infos if x["id"] == a["id"]}
            self.assertEqual(seen, set(a["stages"]))
        # 第 16 天回到第一条弧
        back = campus_arc.for_day(_d(15))
        self.assertEqual(back["id"], arcs[0]["id"])
        self.assertEqual(back["stage"], 0)

    def test_deterministic_and_stateless(self):
        days = [_d(i) for i in range(45)]
        first = [(campus_arc.for_day(d), campus_arc.text(d), campus_arc.stages(d),
                  campus_arc.next_arc(d), campus_arc.mood(d), campus_arc.tags(d)) for d in days]
        # 倒序再算一遍，结果必须逐项一致
        for d, want in zip(reversed(days), reversed(first)):
            got = (campus_arc.for_day(d), campus_arc.text(d), campus_arc.stages(d),
                   campus_arc.next_arc(d), campus_arc.mood(d), campus_arc.tags(d))
            self.assertEqual(got, want)
        # 同一天反复调一样
        self.assertEqual(campus_arc.for_day(D0), campus_arc.for_day(D0))
        self.assertEqual(campus_arc.text(D0), campus_arc.text(D0))
        # arcs() 返回新对象，调用方改了不影响下一次
        got = campus_arc.arcs()
        got[0]["title"] = "被改了"
        self.assertNotEqual(campus_arc.arcs()[0]["title"], "被改了")

    def test_pure_no_state_no_random(self):
        src = Path(campus_arc.__file__).read_text(encoding="utf-8")
        for banned in ("import random", "domain.memory", "sqlite", "get_state", "set_state"):
            self.assertNotIn(banned, src)

    def test_text_has_continuity_person_and_plot(self):
        arcs = campus_arc.arcs()
        for i, a in enumerate(arcs):
            texts = [campus_arc.text(_d(i * 3 + j)) for j in range(3)]
            self.assertIn("这两天", texts[0])
            self.assertIn("昨天", texts[1])
            self.assertIn("今天", texts[2])
            self.assertIn("前两天", texts[2])
            for j, t in enumerate(texts):
                self.assertIn(a["person"], t)
                self.assertIn(a["title"], t)
                self.assertIn(a["stages"][j], t)
                self.assertNotIn("\n", t)
                self.assertLessEqual(len(t), 200)

    def test_stages_mood_tags(self):
        arcs = campus_arc.arcs()
        for i, a in enumerate(arcs):
            base = i * 3
            self.assertEqual(campus_arc.stages(_d(base)), a["stages"])
            self.assertEqual([campus_arc.mood(_d(base + j)) for j in range(3)], a["mood"])
            self.assertEqual(campus_arc.tags(_d(base)), a["tags"])
            self.assertTrue(campus_arc.mood(_d(base)))
            self.assertTrue(campus_arc.tags(_d(base)))

    def test_next_arc(self):
        arcs = campus_arc.arcs()
        nxt = campus_arc.next_arc(D0)
        self.assertEqual(nxt["id"], arcs[1]["id"])
        self.assertEqual(nxt["title"], arcs[1]["title"])
        self.assertEqual(nxt["person"], arcs[1]["person"])
        self.assertEqual(nxt["starts_in"], 3)
        self.assertEqual(nxt["starts_on"], _d(3).isoformat())
        # 弧内第 2、3 天：距换弧 2 天、1 天，日期都是同一个
        for j, left in ((1, 2), (2, 1)):
            n = campus_arc.next_arc(_d(j))
            self.assertEqual(n["id"], arcs[1]["id"])
            self.assertEqual(n["starts_in"], left)
            self.assertEqual(n["starts_on"], _d(3).isoformat())
        # 最后一条弧之后回到第一条
        last = campus_arc.next_arc(_d(12))
        self.assertEqual(last["id"], arcs[0]["id"])
        self.assertEqual(last["starts_in"], 3)
        self.assertEqual(last["starts_on"], _d(15).isoformat())

    def test_cross_month_and_year(self):
        # 日期边界只按真实天数推进：相邻两天 stage+1，满 3 天换下一条弧
        for start, end in ((datetime.date(2025, 12, 29), datetime.date(2026, 1, 4)),
                           (datetime.date(2026, 12, 29), datetime.date(2027, 1, 4)),
                           (datetime.date(2027, 2, 26), datetime.date(2027, 3, 4)),
                           (datetime.date(2027, 12, 29), datetime.date(2028, 1, 4))):
            d = start
            while d < end:
                x, y = campus_arc.for_day(d), campus_arc.for_day(d + datetime.timedelta(days=1))
                self.assertTrue(x and y)
                self.assertEqual(y["stage"], (x["stage"] + 1) % x["arc_len"])
                if x["stage"] + 1 == x["arc_len"]:
                    self.assertNotEqual(y["id"], x["id"])
                    self.assertEqual(y["stage"], 0)
                else:
                    self.assertEqual(y["id"], x["id"])
                d += datetime.timedelta(days=1)
        # 跨年：12/31 → 1/1 → 1/2 仍是同一条弧 stage 0→1→2
        infos = [campus_arc.for_day(datetime.date(2026, 12, 31) + datetime.timedelta(days=i)) for i in range(3)]
        self.assertEqual({x["id"] for x in infos}, {campus_arc.arcs()[0]["id"]})
        self.assertEqual([x["stage"] for x in infos], [0, 1, 2])
        # 跨月 2/28 → 3/1：正好换弧，3/1 是下一条弧第 1 天
        feb, mar = datetime.date(2027, 2, 28), datetime.date(2027, 3, 1)
        self.assertEqual(campus_arc.for_day(mar)["id"], campus_arc.next_arc(feb)["id"])
        self.assertEqual(campus_arc.next_arc(feb)["starts_in"], 1)
        self.assertEqual(campus_arc.next_arc(feb)["starts_on"], mar.isoformat())
        self.assertEqual(campus_arc.for_day(mar)["stage"], 0)

    def test_old_world_without_campus_arcs_returns_empty(self):
        old = {k: v for k, v in world._load().items() if k != "campus_arcs"}
        self.assertNotIn("campus_arcs", old)
        with patch.object(world, "_load", return_value=old):
            self.assertEqual(campus_arc.for_day(D0), {})
            self.assertEqual(campus_arc.current(D0), {})
            self.assertEqual(campus_arc.text(D0), "")
            self.assertEqual(campus_arc.stages(D0), [])
            self.assertEqual(campus_arc.next_arc(D0), {})
            self.assertEqual(campus_arc.mood(D0), "")
            self.assertEqual(campus_arc.tags(D0), [])
            self.assertEqual(campus_arc.arcs(), [])

    def test_bad_campus_arcs_returns_empty(self):
        bad_values = (None, {}, "oops", 42, [], [None, 42, "x", True],
                      [{"stages": []}, {"stages": "abc"}, {"id": "no-stages", "title": "没阶段"}])
        for bad in bad_values:
            with patch.object(world, "_load", return_value={"campus_arcs": bad}):
                self.assertEqual(campus_arc.for_day(D0), {}, bad)
                self.assertEqual(campus_arc.text(D0), "", bad)
                self.assertEqual(campus_arc.stages(D0), [], bad)
                self.assertEqual(campus_arc.next_arc(D0), {}, bad)
                self.assertEqual(campus_arc.mood(D0), "", bad)
                self.assertEqual(campus_arc.tags(D0), [], bad)
                self.assertEqual(campus_arc.arcs(), [], bad)

    def test_malformed_arcs_kept_safely(self):
        raw = [
            None,
            {"stages": ["只有阶段，没有 id/title/person", "第二天", "第三天"]},
            {"id": "bad-days", "title": "坏 days", "person": "某人", "days": "x",
             "stages": ["一", "二", "三"], "mood": "单条 mood", "tags": "单个标签"},
            {"id": "zero-days", "title": "零天", "days": 0, "stages": ["甲", "乙", "丙"]},
            {"id": "long-days", "title": "超长", "days": 5, "stages": ["只有一阶段", 123, None]},
            {"id": "no-stages", "title": "没阶段"},
        ]
        with patch.object(world, "_load", return_value={"campus_arcs": raw}):
            arcs = campus_arc.arcs()
            self.assertEqual([a["id"] for a in arcs], ["arc_1", "bad-days", "zero-days", "long-days"])
            # 缺 id/title/person：补默认值，不崩
            info = campus_arc.for_day(D0)
            self.assertEqual(info["id"], "arc_1")
            self.assertEqual(info["title"], "校园里的事")
            self.assertEqual(info["person"], "")
            self.assertEqual(info["arc_len"], 3)
            self.assertEqual(info["stage_text"], "只有阶段，没有 id/title/person")
            self.assertIn("这两天", campus_arc.text(D0))
            # 坏 days 回落到 3 天；单条 mood/tags 也能用
            d3 = campus_arc.for_day(_d(3))
            self.assertEqual(d3["id"], "bad-days")
            self.assertEqual(d3["arc_len"], 3)
            self.assertEqual(campus_arc.mood(_d(3)), "单条 mood")
            self.assertEqual(campus_arc.tags(_d(3)), ["单个标签"])
            # days=5 但只有 1 条有效阶段：不越界，阶段文本用最后一条兜底
            d5 = _d(9)
            for j in range(5):
                x = campus_arc.for_day(d5 + datetime.timedelta(days=j))
                self.assertEqual(x["id"], "long-days")
                self.assertEqual(x["stage"], j)
                self.assertEqual(x["stage_text"], "只有一阶段")
                self.assertEqual(x["days_left"], 4 - j)
                self.assertEqual(x["arc_len"], 5)
            self.assertEqual(campus_arc.stages(d5), ["只有一阶段"] * 5)

    def test_bad_day_arg_and_loader_error(self):
        self.assertEqual(campus_arc.for_day("不是日期"), {})
        self.assertEqual(campus_arc.text("2026-13-99"), "")
        self.assertEqual(campus_arc.next_arc(object()), {})
        with patch.object(world, "_load", side_effect=RuntimeError("boom")):
            self.assertEqual(campus_arc.for_day(D0), {})
            self.assertEqual(campus_arc.text(D0), "")
            self.assertEqual(campus_arc.arcs(), [])
        with patch.object(world, "_load", return_value=None):
            self.assertEqual(campus_arc.for_day(D0), {})
            self.assertEqual(campus_arc.arcs(), [])


if __name__ == "__main__":
    unittest.main()
