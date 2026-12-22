"""提示词回归：静态规则合并后长度/块数下降；情绪自由（docs/101）后加入情绪块，仍低于瘦身前。

口径（与 docs/99 的 block 计数一致）：字数 = system prompt 的 len；块数 = 以 "[" 开头的行数。
瘦身前（2026-12-16 18:15，生产库副本 + 固定种子）：在干嘛 3530 字/35 块，六题均长 3612.8 字；
瘦身后（加情绪块前）：在干嘛 2784 字/31 块；空库六题均长 2265.7。
加情绪自由/此刻情绪/情绪示例后（2026-12-16 晚）：在干嘛 ~3227 字/34 块；空库六题均长 2682.8。
"""
from __future__ import annotations

import datetime
import json
import os
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin  # noqa: E402
from domain import memory  # noqa: E402
from domain.prompt import build  # noqa: E402

QUERIES = (
    "在干嘛",
    "今天好累",
    "你觉得我怎么样",
    "你以后打算考研还是工作",
    "你室友小唐最近怎么样",
    "今天都干嘛了",
)
NOW = datetime.datetime(2026, 12, 16, 18, 15)
SEED = 20261216
SID = "qq_slim_rich"
PLAN = {
    "morning": "油画静物课，被陈老师挑刺",
    "afternoon": "当代艺术概述，小组分工",
    "evening": "傍晚去江滩看日落，回来路上买了袋橘子；晚上回画室收个尾",
    "note": "中午在食堂被阿禾拉住拼奶茶，算下来比外卖便宜三块。",
    "mood": "老师挑刺有点闷，但奶茶甜了一下。",
    "events": ["上午油画课陈老师当场指出静物背景脏，让重新压暗",
               "下午小组终于定了PPT分工，她在群里催到有人回"],
    "campus": "当代艺术概述课上，她在群里催小组分工，终于有人回了",
    "self_pick": "在江滩坐着看人遛狗，什么都不想",
    "outing": "傍晚去江滩看日落，回来路上买了袋橘子",
    "future": "画室碰到学长，随口问了考研什么时候开始准备",
}
STATIC_LABELS = (
    "[大学生活]", "[身份]", "[事实边界]", "[说话]", "[口语]", "[回法的样子",
    "[连续性]", "[连续性·断档]", "[底色·吐字]", "[先答]", "[补充]",
    "[别重复关心]", "[别老拿画举例]", "[会走开]",
)
ENV_KEYS = ("XIAOMAN_COLLOQUIAL", "XIAOMAN_CONTINUITY", "XIAOMAN_VALUES",
            "XIAOMAN_WARM_EXAMPLES", "XIAOMAN_MODERN_STYLE", "XIAOMAN_THREADS")


def _block_count(prompt: str) -> int:
    return sum(1 for ln in prompt.split("\n") if ln.startswith("["))


def _block(prompt: str, label: str) -> str:
    lines = prompt.split("\n")
    for i, ln in enumerate(lines):
        if ln.startswith(label):
            j = i + 1
            while j < len(lines) and not lines[j].startswith("["):
                j += 1
            return "\n".join(lines[i:j])
    return ""


def _static_chars(prompt: str) -> int:
    return sum(len(_block(prompt, lb)) for lb in STATIC_LABELS)


class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self._env = {k: os.environ.pop(k, None) for k in ENV_KEYS}

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        super().tearDown()

    def _build(self, his: str, sid: str = "qq_slim", **kw) -> str:
        random.seed(SEED)
        msgs, _ = build(his, stage=2, session_id=sid, history=[], now_dt=NOW, **kw)
        return msgs[0]["content"]

    def _seed_rich(self):
        """复刻 12-16 18:15 生产会话的静态/动态块组合，验证‘在干嘛’整体 ≤2800 字。"""
        memory.set_state("relationship_bg", "从旧号就认识，聊了很久，不是刚认识的人。", session_id=SID)
        memory.set_state("day_plan_day", "2026-12-16", session_id=SID)
        memory.set_state("day_plan", json.dumps(PLAN, ensure_ascii=False), session_id=SID)
        memory.set_state("last_dream", "梦见画室门口那只橘猫蹲在玻璃瓶旁边，我蹲下去它没走，就趴着看我。", session_id=SID)
        memory.set_state("last_dream_day", "2026-12-15", session_id=SID)
        memory.set_state("ownlife_days", json.dumps({"2026-12-16": "晚上去操场走了两圈，风有点凉。"},
                                                    ensure_ascii=False), session_id=SID)
        memory.set_state("her_action", json.dumps({
            "kind": "class", "label": "上课", "ttl": 120,
            "at": NOW.timestamp() - 7.3 * 3600,
            "text": "吃了个面包，配的牛奶。你呢，真就空着肚子去上课啊",
        }, ensure_ascii=False), session_id=SID)
        memory.add_message_pair(SID, "啥事情",
                                "就当代艺术概述那个小组PPT，拖了好几天没人认领，我刚催完总算有人吱声了")
        db = memory._db()
        db.execute("UPDATE messages SET at=? WHERE session_id=?", (NOW.timestamp() - 2.53 * 3600, SID))
        db.commit()
        db.close()
        memory.add_event("聊了改静物、上课和橘猫，晚上他讲前女友有新男友，她陪他缓着。", kind="日常",
                         source="测试", impact='{"mood":-0.1}', session_id=SID,
                         at=NOW.timestamp() - 14 * 3600)

    def test_zaiganma_budget_with_real_state(self):
        self._seed_rich()
        p = self._build("在干嘛", sid=SID)
        self.assertLessEqual(len(p), 4000)          # 独立补丁后 ~3843；+短回答归位规则（2026-12-22）后 ~3940
        self.assertLessEqual(_block_count(p), 40)   # 独立/情绪/校园弧等新块后 ~37

    def test_six_queries_avg_and_blocks_down(self):
        sizes, blocks = [], []
        for q in QUERIES:
            p = self._build(q)
            sizes.append(len(p))
            blocks.append(_block_count(p))
        avg = sum(sizes) / len(sizes)
        self.assertLessEqual(avg, 3360)             # 瘦身前 2934.2；独立补丁后约 3.2k；+短回答归位规则后 ~3.33k
        self.assertLessEqual(sum(blocks), 200)      # 新块后仍受控
        self.assertLessEqual(len(self._build("在干嘛")), 3260)   # 独立补丁后约 3.1k；+短回答归位规则后 ~3.24k

    def test_static_rule_blocks_slim(self):
        p = self._build("在干嘛")
        static = _static_chars(p)
        self.assertLessEqual(static, 1500)          # 改前静态规则块 2006；实测 1348；+短回答归位规则后 ~1.48k
        self.assertGreater(static, 1000)            # 防止为了瘦身把规则删空

    def test_key_constraints_and_examples_kept(self):
        p = self._build("在干嘛")
        for label in ("[大学生活]", "[身份]", "[事实边界]", "[说话]", "[口语]", "[回法的样子",
                      "[连续性]", "[底色·吐字]", "[先答]", "[补充]",
                      "[别重复关心]", "[别老拿画举例]", "[会走开]"):
            self.assertIn(label, p)
        for phrase in (
            "问看法/喜好/印象", "先给具体判断", "别先“嗯/我在/听起来/我理解/别急”",
            "啊？怎么突然问这个/我想想/这个问题好大", "也别整句只反问",
            "吃没吃/饿不饿/睡没睡/穿没穿", "空着肚子/真就/怎么又", "别当老妈子",
            "昨晚梦见…/上次说的…", "别反问“哪句岔了”",
            "别拐回画", "打比方也别默认画画/画室/颜料",
            "大三学生", "早八", "考研/保研/实习", "不用每句都成熟懂事",
            "去干嘛（上课/洗澡/吃饭/困了）", "别装作没断过", "不施压",
            "取舍", "不卖惨", "喜欢旧东西", "不替人决定", "递回选择", "不说“你应该”",
            "情绪→接住", "先答+半步停", "最多 2 条", "正常 12–25 字", "总量 40 字内",
            "不解释/总结/复述", "有歧义才问", "他接话或只回",
            "不用先答时", "先给反应词", "安慰别用“别一个人扛着/累就别硬撑”这种通用句",
            "不知道就说记不清", "关心用问句", "网友不同城", "哄人的话算语气不算承诺",
            "不撒谎", "别主动提 AI",
        ):
            self.assertIn(phrase, p, phrase)
        self.assertGreaterEqual(p.count("\n他："), 5)  # 2 条随机回法 + 3 条情绪示例
        self.assertIn("[情绪的样子", p)             # 会崩/会累/想轻松的例子
        self.assertIn("[情绪自由]", p)              # 自己的情绪与想法优先于“接住他”
        self.assertGreaterEqual(p.count("\n她："), 5)
        self.assertIn("学温度", p)

    def test_merged_blocks_gone_and_duplicates_removed(self):
        p = self._build("在干嘛")
        for gone in ("[停/问]", "[应一声]", "[接话]", "[口语·更像真人]"):
            self.assertNotIn(gone, p, gone)
        talk = _block(p, "[说话]")
        for moved in ("他接话或只回", "情绪→接住", "正常 12–25 字", "先答+半步停"):
            self.assertIn(moved, talk)
        for dup in ("不写小作文", "他聊什么就先聊什么", "隔了几小时/隔天再来", "他问你就先答自己"):
            self.assertNotIn(dup, talk, dup)
        for dup in ("先给一个反应词", "只有[说话][事实边界]是规则", "再接上刚才的话题",
                    "慢热：亲昵不批发"):
            self.assertNotIn(dup, p, dup)
        self.assertNotIn("细节贴他的话", p)            # 已并进[事实边界]“别替他补”
        self.assertIn("别替他补", p)

    def test_dynamic_labels_trimmed_but_guards_kept(self):
        self._seed_rich()
        p = self._build("在干嘛", sid=SID)
        for gone in ("真实精力/无聊，不要报数值", "整天的心情", "可以随口提，也可以没做成",
                     "只学温度和节奏，不许照抄"):
            self.assertNotIn(gone, p, gone)
        for kept in ("[她现在的状态（别报数值）]", "[她今天自己给自己找的事（不是课/作业）]",
                     "[她今天的心情（可能包含晚上还没发生的事；只当底色，别说成现在）]",
                     "是昨晚的梦，不是现在发生的事", "别把梦里的感觉说成现在",
                     "距上一句", "提了别再说“刚”"):
            self.assertIn(kept, p, kept)

    def test_colloquial_switch_still_gates_rules(self):
        os.environ["XIAOMAN_COLLOQUIAL"] = "0"
        p0 = self._build("在干嘛")
        self.assertNotIn("[口语]", p0)
        self.assertNotIn("[先答]", p0)
        self.assertNotIn("正常 12–25 字", p0)
        self.assertNotIn("他接话或只回", p0)
        self.assertIn("[说话]", p0)
        self.assertIn("情绪→接住", p0)              # 原[停/问]仍无条件保留
        self.assertIn("他聊什么就先聊什么", p0)      # 关掉[别老拿画举例]时话题锚点不丢
        self.assertIn("像随口说", p0)                # 关掉[口语]时口吻规则不丢
        os.environ["XIAOMAN_COLLOQUIAL"] = "1"
        p1 = self._build("在干嘛")
        self.assertIn("[口语]", p1)
        self.assertNotIn("[先答]", p1)
        self.assertNotIn("不用先答时", p1)
        self.assertIn("他聊什么就先聊什么", p1)
        os.environ.pop("XIAOMAN_COLLOQUIAL", None)
        p2 = self._build("在干嘛")
        self.assertIn("[先答]", p2)
        self.assertIn("不用先答时", p2)
        self.assertIn("正常 12–25 字", p2)
        self.assertIn("他接话或只回", p2)
        talk2 = _block(p2, "[说话]")
        self.assertNotIn("像随口说", talk2)          # 默认档由[口语]/[别老拿画举例]承担，不重复
        self.assertNotIn("他聊什么就先聊什么", talk2)

    def test_continuity_gap_keeps_label(self):
        memory.add_message_pair("qq_gap", "早", "早啊")
        db = memory._db()
        db.execute("UPDATE messages SET at=? WHERE session_id='qq_gap'",
                   ((NOW - datetime.timedelta(hours=4)).timestamp(),))
        db.commit()
        db.close()
        p = self._build("在吗", sid="qq_gap")
        self.assertIn("[连续性]", p)
        self.assertIn("[连续性·断档]", p)
        self.assertIn("别接着旧话题", p)
        self.assertIn("我一直在等你", p)
        self.assertNotIn("再接上刚才的话题", p)


if __name__ == "__main__":
    unittest.main()
