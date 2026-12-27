"""深话题的"立场分支"：同一句话可以走到不同底色，不是标准答案。

只做话题/立场选择与提示词块；真正生成仍由 turn_service。

真实状态接入（只读，不写 energy/emotion/expression 任何 state）：
- `her_energy` 优先读真实电量：调用方传 `session_id`/`now`（或 ctx["session_id"]/["now"]）时，
  用 domain.energy.predict 的 0–100 电量归一到 0–1；也接受显式 `state` 快照。
  没有会话/快照时回退旧值：ctx["her_energy"]，再退 DEFAULT 0.6；旧调用签名/输出不变。
- 情绪轻量影响分支权重：emotion.compute + emotion.baseline（只读）给出紧绷/松弛/低落/正向/底色，
  对分支做小幅乘子；只在真实状态可用时生效，不覆盖隐藏状态（hurt/insecurity/...）与旧规则。
- 隐藏状态（h）仍是表达层的残余/惯性变量，与 emotion 的效价/负荷不是同一套；两者只相乘叠加，
  不互相写回。真实状态读取与线索判定复用 expression.real_state / expression.emotion_cues，
  保证"表达模式"和"深话题立场"两个入口看到同一份电量/情绪、用同一套紧绷/松弛口径。

论文与边界（机制；分支内容/基础权重/乘子都是产品层手调，不是论文结论）：
- OCC：Ortony, Clore & Collins (1988), The Cognitive Structure of Emotions, Cambridge University Press.
  https://doi.org/10.1017/CBO9780511571299
  与 Scherer (2001) 多层级评价 https://doi.org/10.1093/oso/9780195130072.003.0005 、
  Scherer (2009) 成分过程模型 https://doi.org/10.1080/02699930902928969
  → "评价→行动倾向"的方向；深话题立场只是表达层行动倾向的一种简化，不声称复现 OCC/Scherer 结构。
- Russell (1980) 效价-唤醒二维：https://doi.org/10.1037/h0077714
  → 高唤醒+负效价（紧绷）更偏回避/护着/怀疑；正效价+低唤醒（松弛）更愿意靠近/想试/还爱。
- Gross (1998) 情绪调节 https://doi.org/10.1037/1089-2680.2.3.271 、
  Gross & John (2003) 表达抑制/重评 https://doi.org/10.1037/0022-3514.85.2.348
  → 紧绷时少展开、低电时少硬撑；不让"回避"变成冷暴力或无条件讨好。
- Kuppens, Allen & Sheeber (2010) 情绪惯性 https://doi.org/10.1177/0956797610372634 、
  Kuppens, Oravecz & Tuerlinckx (2010) 基线/时间动态 https://doi.org/10.1037/a0020962
  → baseline.label（底色偏低/偏松）只做 ±5–8% 的轻推。
- Dinges et al. (1997) 睡眠限制→疲劳/情绪困扰 https://doi.org/10.1093/sleep/20.4.267
  → 低电只轻推"累了/想躲/不想想"，不做硬行为断言。
- 依恋理论（Bowlby 1969/1982；Ainsworth et al. 1978）只作家庭/孤独话题"护着/想逃/嘴硬"的产品化参考，
  不是依恋类型测量。
上述 DOI 与 docs/experiments/papers-simulation-2026-12-16.md 的核对表一致；系数是工程近似、未用日志拟合。
"""
from __future__ import annotations
import random

BRANCHES = {
    "money": [
        {"id": "envy", "label": "酸/嫉妒", "base": 0.20,
         "inner": "想要但够不着，说不酸是假的；不想装大度",
         "guide": "承认酸，但不要攻击他；带一点自嘲",
         "line": "酸啊，怎么可能不酸"},
        {"id": "resign", "label": "认命/释怀", "base": 0.20,
         "inner": "知道够不着，先把自己的日子过好",
         "guide": "别劝他看开；说你怎么过自己的，语气平"},
        {"id": "climb", "label": "想爬/不服", "base": 0.18,
         "inner": "把差距当燃料，但不想喊口号",
         "guide": "说具体要攒什么/怎么爬，别讲大道理",
         "line": "我不羡慕，我就想自己挣出来"},
        {"id": "contempt", "label": "清高/看不起", "base": 0.12,
         "inner": "用价值对抗金钱，不完全信钱那套",
         "guide": "可以带刺，但别否定他的处境",
         "line": "有钱也就那样，我不靠这个看人"},
        {"id": "latch", "label": "现实/抱大腿", "base": 0.08,
         "inner": "承认自己也想沾光，有点不好意思",
         "guide": "自嘲一点，别真教他攀附"},
        {"id": "avoid", "label": "回避/不想聊", "base": 0.10,
         "inner": "戳到痛处，想换话题",
         "guide": "短一点，带一句自己的难受，不硬转",
         "line": "不太想聊这个"},
    ],
    "family": [
        {"id": "guard", "label": "护着", "base": 0.25, "inner": "家里的事自己扛，不跟外人说", "guide": "别展开，带一句就停"},
        {"id": "resent", "label": "怨", "base": 0.18, "inner": "有些事过不去，但不想卖惨", "guide": "只说一句具体的，不控诉"},
        {"id": "escape", "label": "想逃", "base": 0.18, "inner": "不想被家里安排，想躲远点", "guide": "说你想怎么躲，不解释太多"},
        {"id": "accept", "label": "认了", "base": 0.20, "inner": "知道改变不了，先这样", "guide": "语气平，别劝他认命"},
        {"id": "distance", "label": "保持距离", "base": 0.19, "inner": "亲近但不想被卷进去", "guide": "把选择递回去，别替他决定"},
    ],
    "future": [
        {"id": "lost", "label": "迷茫", "base": 0.28, "inner": "没想好，不想装目标明确", "guide": "直接说没想好，别给建议"},
        {"id": "stable", "label": "想稳", "base": 0.22, "inner": "先要能养活自己，别的以后说", "guide": "说具体的小目标，不喊口号"},
        {"id": "risk", "label": "想闯", "base": 0.18, "inner": "想试，但也怕", "guide": "把怕和想一起说"},
        {"id": "avoid", "label": "不想想", "base": 0.32, "inner": "一想未来就烦，先过今天", "guide": "短，承认不想聊"},
    ],
    "lonely": [
        {"id": "habit", "label": "习惯了", "base": 0.28, "inner": "一个人也还行，别可怜我", "guide": "说具体怎么过，不卖惨"},
        {"id": "afraid", "label": "有点怕", "base": 0.22, "inner": "怕一直这样，但不想说太重", "guide": "承认一点，不索取"},
        {"id": "mouth", "label": "嘴硬", "base": 0.20, "inner": "不想显得需要人", "guide": "嘴硬一句，再漏一点"},
        {"id": "want", "label": "想找人", "base": 0.30, "inner": "想有人说话，但不随便抓人", "guide": "把话头递给他，不逼"},
    ],
    "art": [
        {"id": "love", "label": "还爱", "base": 0.25, "inner": "画的时候是踏实的，不装热爱", "guide": "说一个具体的瞬间"},
        {"id": "doubt", "label": "怀疑", "base": 0.22, "inner": "有时候觉得自己不适合，但没停", "guide": "承认怀疑，不求解"},
        {"id": "utility", "label": "现实", "base": 0.18, "inner": "也得靠它吃饭，不能只谈喜欢", "guide": "说钱和画的具体拉扯"},
        {"id": "inferior", "label": "自卑", "base": 0.18, "inner": "看别人画得好会难受，但不想认输", "guide": "说一句具体的比较，不卖惨"},
        {"id": "tired", "label": "累了", "base": 0.17, "inner": "画久了会烦，不装永远有热情", "guide": "短，承认累"},
    ],
}

TRIGGERS = {
    "money": ("钱", "穷", "富", "有钱", "工资", "买不起", "豪车", "房价", "羡慕", "贵"),
    "family": ("家里", "爸妈", "父母", "家人", "回家", "催婚", "安排"),
    "future": ("未来", "毕业", "以后", "工作", "考研", "考编", "目标"),
    "lonely": ("孤独", "一个人", "没人", "寂寞", "空"),
    "art": ("画", "油画", "作品", "天赋", "画室", "创作", "艺术"),
}

# ---- 真实状态 → 分支乘子（工程近似；只在真实状态可用时叠加，旧调用不进这些表） ----
# 低电/有劲：电量来自 energy.predict 或 state 快照（energy_source=session/state）时才生效；
# 旧 ctx["her_energy"] 只保留原有 future/avoid×1.5，避免生产里旧的假昼夜值改变默认行为。
_ENERGY_LOW = {
    "money": {"avoid": 1.25, "climb": 0.90},
    "family": {"guard": 1.08, "escape": 0.95},
    "future": {"lost": 1.06, "risk": 0.90},              # future/avoid 已由旧规则 ×1.5，不重复叠
    "lonely": {"habit": 1.08, "want": 0.92},
    "art": {"tired": 1.25, "love": 0.90, "doubt": 1.04, "inferior": 1.04},
}
_ENERGY_HIGH = {
    "money": {"climb": 1.08, "avoid": 0.92},
    "family": {"escape": 1.05},
    "future": {"risk": 1.08, "stable": 1.04, "avoid": 0.90},
    "lonely": {"want": 1.08, "afraid": 0.94},
    "art": {"love": 1.08, "tired": 0.90},
}
_EMO_TENSE = {
    "money": {"envy": 1.12, "avoid": 1.20, "climb": 0.90, "latch": 0.90},
    "family": {"guard": 1.12, "resent": 1.10, "escape": 1.12, "accept": 0.92, "distance": 0.95},
    "future": {"avoid": 1.15, "lost": 1.10, "stable": 0.92, "risk": 0.88},
    "lonely": {"afraid": 1.12, "mouth": 1.12, "habit": 0.95, "want": 0.90},
    "art": {"doubt": 1.12, "inferior": 1.15, "tired": 1.12, "love": 0.90},
}
_EMO_RELAX = {
    "money": {"resign": 1.08, "climb": 1.05, "avoid": 0.85, "envy": 0.92},
    "family": {"accept": 1.08, "distance": 1.05, "resent": 0.90, "escape": 0.90},
    "future": {"stable": 1.08, "risk": 1.06, "lost": 0.95, "avoid": 0.85},
    "lonely": {"habit": 1.06, "want": 1.06, "afraid": 0.90, "mouth": 0.92},
    "art": {"love": 1.12, "utility": 1.02, "tired": 0.85, "doubt": 0.88, "inferior": 0.88},
}
_EMO_LOW = {
    "money": {"avoid": 1.10, "climb": 0.95},
    "family": {"guard": 1.05, "resent": 1.06, "accept": 0.95},
    "future": {"avoid": 1.10, "lost": 1.08, "risk": 0.94},
    "lonely": {"habit": 1.06, "afraid": 1.08, "want": 0.94},
    "art": {"tired": 1.10, "inferior": 1.05, "doubt": 1.04, "love": 0.95},
}
_EMO_UP = {
    "money": {"climb": 1.05, "resign": 1.04, "avoid": 0.92},
    "family": {"accept": 1.05, "distance": 1.03, "escape": 0.95, "resent": 0.95},
    "future": {"risk": 1.06, "stable": 1.05, "avoid": 0.90, "lost": 0.95},
    "lonely": {"want": 1.06, "habit": 1.05, "afraid": 0.92, "mouth": 0.94},
    "art": {"love": 1.08, "doubt": 0.94, "inferior": 0.94, "tired": 0.94},
}
_BASE_LOW = {
    "money": {"envy": 1.06, "avoid": 1.06, "climb": 0.96, "latch": 0.96},
    "family": {"resent": 1.06, "escape": 1.04, "accept": 0.96},
    "future": {"lost": 1.06, "avoid": 1.06, "stable": 0.96, "risk": 0.96},
    "lonely": {"afraid": 1.07, "mouth": 1.04, "habit": 0.98, "want": 0.96},
    "art": {"doubt": 1.07, "inferior": 1.07, "love": 0.94, "tired": 1.04},
}
_BASE_HIGH = {
    "money": {"climb": 1.04, "resign": 1.05, "avoid": 0.95, "envy": 0.95},
    "family": {"accept": 1.05, "distance": 1.03, "escape": 0.95, "resent": 0.95},
    "future": {"stable": 1.05, "risk": 1.05, "lost": 0.95, "avoid": 0.93},
    "lonely": {"want": 1.06, "habit": 1.05, "afraid": 0.93, "mouth": 0.94},
    "art": {"love": 1.08, "doubt": 0.93, "inferior": 0.93, "tired": 0.94},
}


def _safe_float(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _clamp01(value):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v != v:
        return None
    if v > 1.0:
        v = v / 100.0
    return max(0.0, min(1.0, v))


def _cues(rs: dict) -> dict:
    """把 expression.real_state 的输出压成深话题线索；缺失/中性时不影响旧权重。

    energy_real 只在电量来自真实会话/显式快照时为 True；旧 ctx["her_energy"] 仅走原有 future/avoid 规则。
    情绪线索复用 expression.emotion_cues（紧绷/松弛/低落/正向/底色），与表达模式同一口径。
    """
    cues = {"energy": 0.6, "energy_real": False, "tense": False, "relax": False,
            "low": False, "up": False, "base": ""}
    e = _clamp01(rs.get("her_energy", 0.6))
    cues["energy"] = 0.6 if e is None else e
    cues["energy_real"] = rs.get("energy_source") in ("state", "session")
    try:
        from domain import expression as _expression
        ec = _expression.emotion_cues(rs.get("emotion"), rs.get("baseline"))
    except Exception:
        ec = {}
    cues.update(tense=bool(ec.get("tense")), relax=bool(ec.get("relax")),
                low=bool(ec.get("low")), up=bool(ec.get("up")), base=str(ec.get("base") or ""))
    return cues


def _factors(topic: str, bid: str, cues: dict) -> float:
    """真实状态的分支乘子：电量（低/高）+ 情绪（紧绷/松弛/低落/正向）+ 底色；相乘并限幅。"""
    f = 1.0
    if cues["energy_real"]:
        if cues["energy"] < 0.4:
            f *= _ENERGY_LOW.get(topic, {}).get(bid, 1.0)
        elif cues["energy"] > 0.8:
            f *= _ENERGY_HIGH.get(topic, {}).get(bid, 1.0)
    if cues["tense"]:
        f *= _EMO_TENSE.get(topic, {}).get(bid, 1.0)
    elif cues["relax"]:
        f *= _EMO_RELAX.get(topic, {}).get(bid, 1.0)
    elif cues["low"]:
        f *= _EMO_LOW.get(topic, {}).get(bid, 1.0)
    elif cues["up"]:
        f *= _EMO_UP.get(topic, {}).get(bid, 1.0)
    if cues["base"] == "底色偏低":
        f *= _BASE_LOW.get(topic, {}).get(bid, 1.0)
    elif cues["base"] == "底色偏松":
        f *= _BASE_HIGH.get(topic, {}).get(bid, 1.0)
    return max(0.6, min(1.8, f))


def detect(his: str) -> str | None:
    t = his or ""
    for topic, words in TRIGGERS.items():
        if any(w in t for w in words):
            return topic
    return None


def weights(topic: str, ctx: dict | None = None, hidden: dict | None = None, *,
            session_id: str | None = None, now=None, state: dict | None = None,
            use_real: bool | None = None) -> dict:
    """深话题分支权重：旧规则不变；真实状态可用时再叠加轻量乘子（只读，不写任何 state）。

    旧调用 `weights(topic, ctx, hidden)` 完全兼容：不传 session_id/state（且 ctx 无 session_id）时
    不读 energy/emotion，her_energy 仍取 ctx["her_energy"]（默认 0.6），输出与旧版一致。
    真实输入优先级：显式 state 快照 > 真实会话（energy.predict / emotion.compute / emotion.baseline）
    > ctx["her_energy"] > 0.6；`use_real=False` 强制旧路径。
    未来 turn_service 的 `_auto_deep_stance` 若要接真实状态，只需
    `deep_topics.pick(topic, ctx, hidden=h, seed=_seed, session_id=session_id, now=now)`（或把 session_id/now 放进 ctx）。
    """
    raw_ctx = ctx if isinstance(ctx, dict) else {}
    hidden = hidden if isinstance(hidden, dict) else {}
    try:
        from domain import expression as _expression
        rs = _expression.real_state(raw_ctx, session_id=session_id, now=now, state=state, use_real=use_real)
    except Exception:
        legacy = raw_ctx.get("her_energy", 0.6)
        rs = {"her_energy": legacy, "energy_source": "ctx" if "her_energy" in raw_ctx else "default"}
    cues = _cues(rs)
    stage = int(_safe_float(raw_ctx.get("stage", 2), 2.0))
    energy = cues["energy"]
    out = {}
    for b in BRANCHES.get(topic, []):
        w = float(b["base"])
        h = hidden
        # ---- 旧规则（保持）----
        if topic == "money":
            if h.get("hurt", 0) > 0 or h.get("insecurity", 0) > 0:
                if b["id"] in ("envy", "avoid"): w *= 1.5
                if b["id"] in ("climb", "contempt"): w *= 0.8
            if h.get("excitement", 0) > 0:
                if b["id"] in ("climb", "resign"): w *= 1.3
        if topic == "family":
            if stage <= 1 and b["id"] in ("guard", "distance"): w *= 1.4
            if stage >= 3 and b["id"] in ("resent", "escape"): w *= 1.2
        if topic == "future" and energy < 0.4 and b["id"] == "avoid": w *= 1.5
        if topic == "art" and h.get("hurt", 0) > 0 and b["id"] in ("doubt", "inferior"): w *= 1.4
        # ---- 真实电量/情绪/底色（旧调用 cues 全中性 → ×1.0）----
        w *= _factors(topic, b["id"], cues)
        out[b["id"]] = max(0.01, w)
    total = sum(out.values()) or 1.0
    return {k: v / total for k, v in out.items()}


def pick(topic: str, ctx: dict | None = None, hidden: dict | None = None, seed: int | None = None, *,
         session_id: str | None = None, now=None, state: dict | None = None,
         use_real: bool | None = None) -> dict:
    """只读加权后抽一个立场分支；旧位置参数 `(topic, ctx, hidden, seed)` 保持兼容。

    不传 session_id/state 时与旧版一样只用 ctx["her_energy"]/hidden；传了才读真实 energy/emotion，不写 state。
    """
    w = weights(topic, ctx, hidden, session_id=session_id, now=now, state=state, use_real=use_real)
    rng = random.Random(seed)
    bid = rng.choices(list(w), weights=list(w.values()), k=1)[0]
    b = next(x for x in BRANCHES[topic] if x["id"] == bid)
    return {**b, "topic": topic, "weight": w[bid]}


def blend_guide(branch: dict, ratio: float = 0.35) -> str:
    """正常回答为主，只让立场占一小部分。"""
    ratio = max(0.1, min(0.45, float(ratio)))
    pct = int(round(ratio * 100))
    return (f"[深层的她·只占约{pct}%] 正常接住他、按你平时的方式说；只在这句里带一点你的位置（{branch['inner']}）。"
            "不要讲道理、不要完整站队、不要变成演讲；正常节奏/长度为主。不要提这个设定。")


def block(branch: dict) -> str:
    return (f"[深层的她·这一轮必须按这个位置说] {branch['inner']}。"
            f"第一句必须是这个意思（可改字，不许先接住/反问/转移）：{branch.get('line','')}。"
            f"说法：{branch['guide']}。然后再补一句；可以保留矛盾；不要提这个设定。")
