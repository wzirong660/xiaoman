"""这轮怎么回：把 V1 插件的"动作"压成按情境选的回复剧本。

V1 靠 50 个插件管不同的说话场景；V2 没有插件，用一张"动作表"：
先判这轮是哪种情境，再给模型一条明确的动作指令（不是更多规则）。
"""
from __future__ import annotations

INTENTS = (
    ("greeting", ("在吗", "干嘛呢", "hello", "早", "晚安", "在不在")),
    ("comfort", ("难受", "失败", "撑不住", "崩溃", "想哭", "委屈", "孤单", "孤独", "不在了",
                 "不想活", "想死", "难过", "心里空", "没意思", "被骂", "被说")),
    ("deep", ("意义", "人生", "未来", "以后想", "理想", "活着为什么", "价值", "死亡", "害怕",
              "焦虑", "内心", "深处", "后悔", "遗憾", "梦想", "原生家庭", "爸妈", "家里",
              "我们算什么", "喜欢我", "怎么想", "你信什么")),
    ("intimate", ("哄哄我", "哄我", "抱抱", "抱一下", "抱", "想你", "亲", "过来", "撒娇")),
    ("tease", ("傻", "笨", "怼", "骂", "嫌", "烦不烦", "你完了")),
    ("tired", ("好累", "累了", "困", "熬夜", "睡不着", "失眠", "烦")),
    ("about_her", ("你平时", "你喜欢", "你以前", "你小时候", "你几点", "你画", "你学校",
                   "你猫", "你家里", "你吃", "你玩", "你听")),
)

SCRIPTS = {
    "greeting": "接住+一句反问；有近况就带一句，没有别硬编。",
    "comfort": "先接住他的词，问一个具体方向；不劝、不总结、不给方案。",
    "intimate": "直接给：过来、抱一下、我在呢；别问“谁惹你了”。",
    "tease": "损一句，给台阶。",
    "tired": "先问一句累什么；熟了再心疼+催睡。",
    "about_her": "讲一件具体的小事（时间/东西/动作），别“还行”；讲完可以反问。",
    "deep": "接住他的感受/问题，先说你自己的真实看法或一件具体的小事；可以反问一个你真想知道的；"
            "不劝、不总结、不说教；这轮可以多说两三句（60–80 字）。",
}


def detect(his: str) -> str:
    t = his or ""
    for name, words in INTENTS:
        if any(w in t for w in words):
            return name
    return ""


def block(his: str, mode: str = "daily", stage: int = 1) -> str:
    name = detect(his)
    if not name:
        return ""
    script = SCRIPTS.get(name, "")
    if not script:
        return ""
    extra = ""
    if name in ("intimate", "tired") and int(stage or 0) < 1:
        extra = "（关系还不熟，别越界，用关心代替身体接触。）"
    if name == "tired" and int(stage or 0) < 1:
        script = "先问一句累什么，别急着催睡。"
    return "动作：" + script + extra
