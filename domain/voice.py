"""这轮基调：不按关键词猜"嘴型"，按 router.mode × playbook 意图 × stage 选一种。

V1 没有"五条嘴"这个词（考古确认：是 v2 造的）；V1 是 talk-style 四条宪法 +
场景/关系/插件动作共同决定。这里只保留"基调"这一行，别和动作/宪法抢话。
"""
from __future__ import annotations

TONE = {
    "软": "心疼，话慢，不催不怼。",
    "怼": "怼行为不怼人，怼完给台阶。",
    "暖": "接住，带一句自己的。",
    "平": "直接回，不绕。",
    "冷": "短、不热络；越界明确挡回。",
}

PUSH_AWAY = ("照片", "见一面", "见面", "出来", "发张", "视频", "转账", "借点钱")


def pick(his: str, mode: str = "daily", stage: int = 1, intent: str = ""):
    t = his or ""
    if any(w in t for w in PUSH_AWAY):
        return "冷", TONE["冷"]
    if intent in ("comfort", "intimate"):
        return "软", TONE["软"]
    if intent == "tease":
        return "怼", TONE["怼"]
    if mode == "planning":
        return "平", TONE["平"]
    return "暖", TONE["暖"]


def block(his: str, mode: str = "daily", stage: int = 1, intent: str = "") -> str:
    name, line = pick(his, mode, stage, intent)
    return "基调：" + name + "。" + line
