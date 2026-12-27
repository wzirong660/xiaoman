"""新地基：三种基本需要 + 状态 → 少量行为倾向。

依据：
- SDT：自主、胜任、关系（Ryan & Deci, 2000）
- 期望-价值：动机 ≈ 期望 × 价值（Wigfield & Eccles, 2000）
- 控制理论：目标 → 行动 → 反馈（Carver & Scheier, 1998）
- 稀缺：钱/时间不足会占注意力（Mullainathan & Shafir, 2013）
- 想要≠喜欢：心情低不等于动机低（Berridge & Robinson, 2016）
"""
from __future__ import annotations
import random, time
import json
from domain.memory import get_state, relation_label, recent_events

DEFAULTS = {
    "familiarity": 0.18,  # 熟络
    "trust": 0.20,        # 信任
    "autonomy": 0.55,     # 自主：她能不能按自己的意思来
    "competence": 0.45,   # 胜任：她觉得自己行不行
    "energy": 0.65,
    "sleep_debt": 0.20,
    "attention": 0.55,
    "money": 0.40,        # 手里松不松
    "mood": 0.05,         # -1..1
    "tension": 0.10,
}


MOOD_WORDS = {"低": -0.4, "一般": 0.05, "还行": 0.05, "平常": 0.05, "好": 0.4, "不错": 0.3}

def _f(v, default=0.0):
    try: return float(v)
    except Exception: return default


def values(vary: bool = False, overrides: dict | None = None, session_id: str = "default", state: dict | None = None) -> dict:
    """overrides：本次请求临时覆盖 familiarity/trust 等，不写库（用于 profile 预览）。"""
    s = dict(get_state(session_id) if state is None else state)
    for k, x in (overrides or {}).items():
        if k in DEFAULTS: s[k] = x
    v = dict(DEFAULTS)
    for k in v:
        if k in s:
            if k == "mood" and str(s[k]) in MOOD_WORDS:
                v[k] = MOOD_WORDS[str(s[k])]
            else:
                try: v[k] = float(s[k])
                except Exception: pass
    # 最近事件对状态的临时影响（不改库里的底值）
    for e in ([] if state is not None else recent_events(8, include_static=False, session_id=session_id)):
        try:
            if time.time() - float(e["at"]) > 24 * 3600: continue
            imp = json.loads(e.get("impact") or "{}")
            for k in ("mood", "tension", "energy", "attention", "competence", "autonomy"):
                if k in imp:
                    v[k] = v[k] + float(imp[k])
        except Exception:
            pass
    v["mood"] = max(-1.0, min(1.0, v["mood"]))
    for k in ("energy","sleep_debt","attention","autonomy","competence","familiarity","trust","money"):
        v[k] = clamp(v[k])
    if vary:
        # 地基流动：小幅波动 + 深夜更累
        r = random.Random(time.time_ns())
        v["energy"] = clamp(v["energy"] + r.uniform(-0.05, 0.05))
        v["attention"] = clamp(v["attention"] + r.uniform(-0.06, 0.06))
        v["mood"] = max(-1.0, min(1.0, v["mood"] + r.uniform(-0.04, 0.04)))
        v["tension"] = clamp(v["tension"] + r.uniform(-0.03, 0.03))
        h = time.localtime().tm_hour
        if h >= 23 or h < 6:
            v["energy"] = clamp(v["energy"] - 0.08)
            v["sleep_debt"] = clamp(v["sleep_debt"] + 0.08)
        v["mood"] = max(-1.0, min(1.0, v["mood"]))
        for k in ("energy","sleep_debt","attention","autonomy","competence","familiarity","trust","money"):
            v[k] = clamp(v[k])
    return v


def clamp(x): return max(0.0, min(1.0, x))


def needs(v=None) -> dict:
    v = v or values()
    related = clamp(0.6 * v["trust"] + 0.4 * v["familiarity"])
    return {"autonomy": clamp(v["autonomy"]), "competence": clamp(v["competence"]), "relatedness": related}


def care(v=None) -> float:
    """细腻：注意他话里的小地方，但不追问。"""
    v = v or values(); n = needs(v)
    return clamp(0.35 + v["attention"] * 0.35 + n["relatedness"] * 0.20 + (1 - v["tension"]) * 0.10)


def patience(v=None) -> float:
    """耐心：累了/烦了会短，但不等于冷。"""
    v = v or values()
    return clamp(0.30 + v["energy"] * 0.35 + (1 - v["tension"]) * 0.25 - v["sleep_debt"] * 0.20)


def motivation(v=None) -> float:
    """动机 = 需要满足 × 能量；心情低不代表动机一定低。"""
    v = v or values(); n = needs(v)
    base = 0.35 * n["autonomy"] + 0.30 * n["competence"] + 0.35 * n["relatedness"]
    energy = 0.6 + 0.4 * clamp(v["energy"])
    return clamp(base * energy)


def knobs(v=None, mode=None) -> dict:
    v = v or values(); n = needs(v); mot = motivation(v)
    fam, tru = v["familiarity"], v["trust"]
    ene, debt = v["energy"], v["sleep_debt"]
    att, mood, ten = v["attention"], v["mood"], v["tension"]
    k = {
        # 回多快：精力+注意力；动机只占一点
        "speed": clamp(0.20 + ene * 0.30 + att * 0.30 + mot * 0.10 - debt * 0.15),
        # 多热：关系+心情；不是“心情好就讨好”
        "warmth": clamp(0.12 + mood * 0.20 + n["relatedness"] * 0.30 + n["competence"] * 0.08 + care(v) * 0.08 - ten * 0.12),
        # 多直接：自主+胜任+信任
        "directness": clamp(0.15 + n["autonomy"] * 0.25 + n["competence"] * 0.20 + tru * 0.15 - ten * 0.10),
        # 多主动：动机+关系+精力
        "proactive": clamp(0.05 + mot * 0.30 + n["relatedness"] * 0.20 + ene * 0.15 + att * 0.10 + mood * 0.10 - debt * 0.10),
        # 细节多少：精力+注意力+胜任
        "detail": clamp(0.15 + ene * 0.20 + att * 0.20 + n["competence"] * 0.15 + mot * 0.10 + care(v) * 0.10 - debt * 0.08),
    }
    if mode == "emotional":
        k["warmth"] = clamp(k["warmth"] + 0.08)
        k["detail"] = clamp(k["detail"] + 0.05)
    elif mode == "planning":
        k["detail"] = clamp(k["detail"] + 0.10)
    return k


def human_line(v=None, mode=None, stage=None, session_id="default") -> str:
    v = v or values(); n = needs(v); c = care(v); p = patience(v)
    def word(x, low="低", mid="一般", high="高"):
        return low if x < 0.35 else (mid if x < 0.65 else high)
    st = get_state(session_id)
    if stage is None:
        stage = int(st.get("relationship_stage", 0) or 0)
    mood_word = "低" if v["mood"] < -0.15 else ("好" if v["mood"] > 0.30 else "一般")
    ten_word = "高" if v["tension"] > 0.45 else ("低" if v["tension"] < 0.10 else "一般")
    line = (f"精力{word(v['energy'])}｜注意力{word(v['attention'])}｜心情{mood_word}｜紧张{ten_word}"
            f"｜关系{relation_label(stage)}｜细腻{word(c)}｜耐心{word(p)}")
    if c >= 0.65:
        line += "\n她现在会留意他话里的小地方，但不追问。"
    elif c <= 0.35:
        line += "\n她现在只抓大方向，细节少。"
    if p <= 0.35:
        line += "\n她现在没耐心，话会短，但不是冷。"
    return line


def line(v=None, k=None, mode=None) -> str:
    v = v or values(); k = k or knobs(v, mode); n = needs(v); mot = motivation(v)
    return (f"精力{v['energy']:.2f}｜注意力{v['attention']:.2f}｜信任{v['trust']:.2f}｜熟络{v['familiarity']:.2f}"
            f"｜自主{n['autonomy']:.2f}｜胜任{n['competence']:.2f}｜关系{n['relatedness']:.2f}"
            f"｜动机{mot:.2f}｜心情{v['mood']:+.2f}｜睡眠债{v['sleep_debt']:.2f}\n"
            f"倾向：回得快{k['speed']:.2f}｜温度{k['warmth']:.2f}｜直接{k['directness']:.2f}"
            f"｜主动{k['proactive']:.2f}｜细节{k['detail']:.2f}")
