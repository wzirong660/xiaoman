"""表达权重：不写死规则，按情境抽一个"表达模式"。

默认不接生产 turn_service（XIAOMAN_EXPRESSION_AUTO 默认关，由 turn_service 读取，本文件不改默认）；
只用于 v3.2 测试板/后续接入。

表达层与体验层的边界（docs/103 P1 #9）：
- expression = 表达层：怎么说（接话/关心/分享/玩笑/示弱/忙/吃醋/冷/讨好/占有）；
- emotion = 体验层：效价/唤醒/掌控/负荷/应对倾向；
- energy = 电量（0–100）。
表达层对真实 energy/emotion 只读共享：本模块可读真实 energy.predict / emotion.compute / emotion.baseline
轻量调整模式权重，但不写 energy_state / emotion_state，不把隐藏状态写进 emotion，也不让 emotion 覆盖隐藏状态
或显式 mood_carry（emotion/energy 侧不读表达层）。
隐藏状态（hurt/insecurity/warmth/excitement/concern/withdrawal）仍只来自 appraise(他的这句话)+decay，是表达层的
"评价残余/惯性"；它和 emotion 的惯性是两套独立变量（两套惯性都保留，各衰减各的）。

论文依据（机制；阈值/乘子/decay 都是工程近似，未用日志拟合，不是论文原参数）：
- OCC：Ortony, Clore & Collins (1988), The Cognitive Structure of Emotions, Cambridge University Press.
  https://doi.org/10.1017/CBO9780511571299
  隐藏状态只做"事件→评价倾向"的残余，不冒充完整 OCC 评价结构。
- Scherer (2001) 多层级评价；Scherer (2009) 成分过程模型（表达/动作倾向是情绪的一个成分）：
  https://doi.org/10.1093/oso/9780195130072.003.0005
  https://doi.org/10.1080/02699930902928969
  所以表达层读体验层/电量，但不把两者合并成一个变量。
- Russell (1980) 效价-唤醒二维：https://doi.org/10.1037/h0077714
  低唤醒+正效价（松弛）更容易分享/玩笑；高唤醒+负效价（紧绷）更冷/更示弱。
- Gross (1998) 情绪调节；Gross & John (2003) 表达抑制/重评：
  https://doi.org/10.1037/1089-2680.2.3.271
  https://doi.org/10.1037/0022-3514.85.2.348
  低电或紧绷时表达会收/压（少说、慢一点、更省力），但不写成冷暴力或无条件讨好。
- Kuppens, Allen & Sheeber (2010) 情绪惯性；Kuppens, Oravecz & Tuerlinckx (2010) 基线/时间动态：
  https://doi.org/10.1177/0956797610372634
  https://doi.org/10.1037/a0020962
  真实 emotion 的基线只做小乘子；隐藏状态的 decay(0.55) 是另一套工程近似。
- Dinges et al. (1997) 睡眠限制→疲劳/情绪困扰（低电时先保底、别硬撑）：
  https://doi.org/10.1093/sleep/20.4.267

接入真实状态（只读）：
- 旧调用 `effective_weights(ctx, hidden)` / `pick(ctx, hidden=...)` / `sample(ctx, n, seed, hidden)` 保持原样；
  不传 session_id/state 时完全不读 DB/energy/emotion，输出与旧行为一致（ctx["her_energy"] 或 0.6）。
- 新调用可传 `session_id=..., now=...`、`state={...}` 快照，或把 `session_id`/`now` 放进 ctx；
  真实输入优先级：显式 state > 真实会话 > ctx["her_energy"] > 0.6。`use_real=False` 强制回旧路径。
- 未来 turn_service 的 `_auto_expression_mode` 若要接真实状态，只需
  `expression.pick(ctx, hidden=h, session_id=session_id, now=now)`；本文件不修改 turn_service，默认开关不变。
"""
from __future__ import annotations
import datetime, random

MODES = {
    "connect": {"label": "接话/日常", "base": 0.26, "example": "在呢，咋啦"},
    "care":    {"label": "关心", "base": 0.17, "example": "听着就累，先回去躺会儿"},
    "share":   {"label": "分享自己的事", "base": 0.06, "example": "刚在楼下看到只猫，蹲在电动车上"},
    "tease":   {"label": "玩笑/怼", "base": 0.14, "example": "你这话说的，跟谁学的"},
    "vulnerable": {"label": "小情绪/示弱", "base": 0.10, "example": "今天有点提不起劲"},
    "busy":    {"label": "忙/走开", "base": 0.10, "example": "在上课，等下回你"},
    "jealous": {"label": "吃醋/小查岗", "base": 0.06, "example": "今天跟谁出去啦"},
    "cold":    {"label": "冷/嘴硬", "base": 0.05, "example": "嗯，随便你"},
    "please":  {"label": "讨好/哄", "base": 0.04, "example": "行行行，听你的"},
    "possess": {"label": "占有欲", "base": 0.01, "example": "我不管你谁管"},
}
GUIDE = {
    "connect": "接他的话，短、自然，不解释",
    "care": "先接住他的难受，再给一句具体的关心，不列建议",
    "share": "分享一件你自己的小事/想法，不报备，不等他问",
    "tease": "带一点玩笑/怼，但不伤人",
    "vulnerable": "说一点你自己的小情绪/累，不卖惨",
    "busy": "说一句你在忙/要走开，之后回；不敷衍",
    "jealous": "带一点吃醋/小查岗，玩笑感，不审问",
    "cold": "短、冷一点/嘴硬，但不惩罚；有原因就带一句",
    "please": "哄他/顺着他一点，但不骗",
    "possess": "带一点占有欲/亲昵，不控制",
}
# 黑箱状态：不直接展示，只通过行为体现；一句话可以突然推动它
HIDDEN_KEYS = ("hurt", "insecurity", "warmth", "excitement", "concern", "withdrawal")


def new_hidden() -> dict:
    return {k: 0.0 for k in HIDDEN_KEYS}


def appraise(text: str) -> dict:
    """一句话的事件评估：只给隐藏状态冲量，不写规则解释。"""
    t = (text or "").strip()
    d = new_hidden()
    if any(w in t for w in ("滚", "闭嘴", "别烦", "讨厌你", "不喜欢你", "随便你", "算了", "别理我")):
        d["hurt"] += 2.0; d["insecurity"] += 1.2; d["withdrawal"] += 1.5; d["warmth"] -= 1.0
    if any(w in t for w in ("烦", "失望", "你变了", "不在乎", "不理我")):
        d["hurt"] += 1.0; d["insecurity"] += 1.2; d["withdrawal"] += 0.8
    if any(w in t for w in ("想你", "喜欢你", "爱你", "好看", "可爱", "抱抱", "想见你")):
        d["warmth"] += 1.8; d["excitement"] += 1.2; d["insecurity"] -= 0.8
    if any(w in t for w in ("厉害", "棒", "开心", "笑死", "哈哈")):
        d["excitement"] += 0.8; d["warmth"] += 0.4
    if any(w in t for w in ("难受", "好累", "崩溃", "孤独", "想哭", "撑不住", "想死")):
        d["concern"] += 1.8; d["warmth"] += 0.4
    if len(t) <= 1 and t in ("嗯", "哦", "好", "行", "?"):
        d["insecurity"] += 0.4
    return d


def decay(hidden: dict | None, factor: float = 0.55) -> dict:
    h = dict(hidden or new_hidden())
    return {k: max(-3.0, min(3.0, float(h.get(k, 0.0)) * factor)) for k in HIDDEN_KEYS}


def _hidden_multipliers(hidden: dict | None) -> dict:
    h = hidden or new_hidden()
    m = {k: 1.0 for k in MODES}
    hurt = float(h.get("hurt", 0.0)); inse = float(h.get("insecurity", 0.0))
    warm = float(h.get("warmth", 0.0)); exc = float(h.get("excitement", 0.0))
    con = float(h.get("concern", 0.0)); wd = float(h.get("withdrawal", 0.0))
    if hurt > 0:
        m["cold"] *= 1.4; m["vulnerable"] *= 1.2; m["care"] *= 0.8; m["please"] *= 0.8
    if inse > 0:
        m["jealous"] *= 1.4; m["please"] *= 1.2; m["vulnerable"] *= 1.2; m["care"] *= 0.9
    if warm > 0:
        m["care"] *= 1.2; m["tease"] *= 1.1; m["share"] *= 1.2; m["please"] *= 0.9
    if exc > 0:
        m["tease"] *= 1.2; m["share"] *= 1.15; m["vulnerable"] *= 0.9
    if con > 0:
        m["care"] *= 1.4; m["connect"] *= 1.05
    if wd > 0:
        m["busy"] *= 1.3; m["cold"] *= 1.2; m["care"] *= 0.8
    return {k: max(0.4, min(2.0, v)) for k, v in m.items()}


DEFAULT = {"stage": 2, "his_mood": "平静", "her_energy": 0.6,
           "recent_same": 0, "last_mode": "", "night": False, "sensitive": False,
           "his_style": "正常", "his_disclosure": 1, "mood_carry": "平静"}


def _clamp01(value):
    """把 0–1（或 energy.predict 的 0–100 原值）归一到 0–1；坏值返回 None。"""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v != v:
        return None
    if v > 1.0:
        v = v / 100.0
    return max(0.0, min(1.0, v))


def _safe_float(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def emotion_cues(em: dict | None = None, baseline: dict | None = None) -> dict:
    """把真实 emotion/baseline 压成表达层的轻量线索（只读；中性/缺失时全 False）。

    线索（工程近似；阈值未拟合，与 deep_topics 共用同一套，保证两个入口口径一致）：
    - tense：紧绷（高负荷/高唤醒+负效价/低掌控/受伤/绷不住）；
    - relax：松弛（emotion.relax 标记；如江滩/奶茶/歇着）；
    - low：低落/累（闷/委屈、没电/累、负效价）；
    - up：正向但不松弛（心情不错）；
    - base：emotion.baseline 的底色标签（底色偏低/平稳/偏松）。
    """
    cues = {"tense": False, "relax": False, "low": False, "up": False, "base": ""}
    if isinstance(em, dict) and em:
        arousal = _safe_float(em.get("arousal", 45.0), 45.0)
        control = _safe_float(em.get("control", 55.0), 55.0)
        load = _safe_float(em.get("load", 0.0), 0.0)
        valence = _safe_float(em.get("valence", 0.0), 0.0)
        label = str(em.get("label") or "")
        relax_flag = bool(em.get("relax"))
        tense = (load >= 60.0 or label in ("绷不住", "有点受伤")
                 or (arousal >= 65.0 and valence < 0)
                 or (arousal >= 70.0 and control < 45.0))
        relax = relax_flag and not tense
        low = (not tense) and (not relax) and (label in ("闷/委屈", "没电/累") or valence <= -0.25)
        up = (not tense) and (not relax) and (valence >= 0.25 or label == "心情不错")
        cues.update(tense=tense, relax=relax, low=low, up=up)
    if isinstance(baseline, dict):
        cues["base"] = str(baseline.get("label") or "")
    return cues


def mood_from_state(em: dict | None = None, baseline: dict | None = None) -> str:
    """把真实 emotion/baseline 轻量映射为旧 mood_carry 词（低落/开心/平静）。

    只作为可选线索（real_state()["mood_carry"]）；不会覆盖调用方显式传入的 ctx["mood_carry"]，
    也不写回隐藏状态。turn_service 以后若要用 baseline 替代 hidden 推的 mood_carry，可直接取这里。
    """
    cues = emotion_cues(em, baseline)
    if cues["tense"] or cues["low"]:
        return "低落"
    if cues["relax"] or cues["up"]:
        return "开心"
    if cues["base"] == "底色偏低":
        return "低落"
    if cues["base"] == "底色偏松":
        return "开心"
    return "平静"


def real_state(ctx: dict | None = None, *, session_id: str | None = None, now=None,
               state: dict | None = None, use_real: bool | None = None) -> dict:
    """只读解析真实能量/情绪，表达层与深话题共用；**不写任何 state**。

    优先级：显式 state 快照 > 真实会话（energy.predict / emotion.compute / emotion.baseline）
    > ctx["her_energy"] 旧值 > DEFAULT["her_energy"]（0.6）。
    - 会话/时间可用：传 `session_id`（或 ctx 里带 session_id/sid）；`now` 缺省时用当前时间；
      也接受 ctx["now"]/ctx["now_dt"]。`energy.predict` 是只读预测（不写 energy_state），
      `emotion.compute`/`emotion.baseline` 同样只读。
    - 无会话/无快照：不会碰 DB/energy/emotion，`her_energy` 回退到 ctx["her_energy"] 或 0.6，
      `emotion`/`baseline` 为 None → 旧权重完全不变。只给 `now` 不给 session/state 仍回旧值；
      要按时间读真实电量请传 `session_id="default"` 或 state 快照。
    - `state` 快照可给 `{"energy": 0–100 或 0–1, "emotion": {...}, "baseline": {...}}`（也认 her_energy），
      供测试/未来 turn_service 传入；快照字段优先，缺的字段仍可由会话补。
    - `use_real=False`：忽略 state 与会话，强制旧路径（旧行为回归/灰度回滚用）。
    - `night`：ctx["night"] 优先；否则当 `now` 可用时按 23:00–06:00 推导（旧调用不传 now → 仍为 False）。
    - `mood_carry`：由真实 emotion/baseline 推出的可选 carry 词；显式 ctx["mood_carry"] 仍由调用方保留。
    - 读失败（模块异常/坏值）一律吞掉回退，不让表达层因状态读取失败而中断。
    """
    raw_ctx = ctx if isinstance(ctx, dict) else {}
    sid = str(session_id or raw_ctx.get("session_id") or raw_ctx.get("sid") or "").strip()
    cand = now if now is not None else (raw_ctx.get("now") or raw_ctx.get("now_dt"))
    now_given = cand if isinstance(cand, datetime.datetime) else None
    now_dt = now_given or datetime.datetime.now()
    allow_real = use_real is not False
    out = {"her_energy": None, "real_energy": None, "energy_raw": None, "energy_source": "none",
           "emotion": None, "baseline": None, "emotion_source": "none", "baseline_source": "none",
           "mood_carry": "平静", "real": False, "night": False, "session_id": sid, "now": now_dt}
    if "night" in raw_ctx:
        out["night"] = bool(raw_ctx.get("night"))
    elif allow_real and now_given is not None:
        out["night"] = now_given.hour >= 23 or now_given.hour < 6
    else:
        out["night"] = bool(DEFAULT.get("night", False))

    # 1) 显式快照（逐字段覆盖；缺失字段留给会话/旧值）
    if allow_real and isinstance(state, dict):
        raw = state.get("her_energy")
        if raw is None:
            raw = state.get("energy")
        ev = _clamp01(raw)
        if ev is not None:
            out.update(real_energy=ev, energy_raw=raw, energy_source="state")
        em = state.get("emotion")
        if isinstance(em, dict):
            out["emotion"] = em
            out["emotion_source"] = "state"
        bl = state.get("baseline")
        if isinstance(bl, dict):
            out["baseline"] = bl
            out["baseline_source"] = "state"

    # 2) 真实会话（只读）
    if allow_real and sid:
        if out["energy_source"] == "none":
            try:
                from domain import energy as _energy
                eo = _energy.predict(sid, now_dt)
                raw = eo.get("energy") if isinstance(eo, dict) else None
                ev = _clamp01(raw)
                if ev is not None:
                    out.update(real_energy=ev, energy_raw=raw, energy_source="session")
            except Exception:
                pass
        if out["emotion_source"] == "none":
            try:
                from domain import emotion as _emotion
                em = _emotion.compute(sid, now_dt)
                if isinstance(em, dict):
                    out["emotion"] = em
                    out["emotion_source"] = "session"
            except Exception:
                pass
        if out["baseline_source"] == "none":
            try:
                from domain import emotion as _emotion
                bl = _emotion.baseline(sid, now_dt)
                if isinstance(bl, dict):
                    out["baseline"] = bl
                    out["baseline_source"] = "session"
            except Exception:
                pass

    # 3) 兜底旧值
    if out["real_energy"] is not None:
        out["her_energy"] = out["real_energy"]
    else:
        legacy = raw_ctx.get("her_energy", DEFAULT.get("her_energy", 0.6))
        ev = _clamp01(legacy)
        out["her_energy"] = 0.6 if ev is None else ev
        out["energy_source"] = "ctx" if "her_energy" in raw_ctx else "default"
    out["real"] = (out["energy_source"] in ("state", "session")
                   or out["emotion_source"] in ("state", "session")
                   or out["baseline_source"] in ("state", "session"))
    out["mood_carry"] = mood_from_state(out["emotion"], out["baseline"])
    return out


def _emotion_multipliers(em: dict | None = None, baseline: dict | None = None) -> dict:
    """表达层读取真实 emotion/baseline 的轻量乘子（只读；不覆盖 hidden/mood_carry）。

    - 紧绷（OCC/Scherer：目标受阻+高唤醒+低掌控）：玩笑/分享收，冷/示弱/顺一点；照顾还在但更省力；
    - 松弛（Russell：正效价+低唤醒 / relax）：更愿意接话/分享/玩笑，少冷/少示弱/少忙；
    - 低落/累（Dinges 1997：疲劳→少表达、更短）：分享/玩笑收，示弱/冷略升，忙略升；
    - 正向（开心但不松弛）：接话/分享/玩笑略升；
    - baseline（Kuppens 2010 基线）：底色偏低/偏松只做 ±5–8% 的轻推。
    中性（无 emotion 或全部中性）返回全 1，保证旧行为不变；每项限制在 0.6–1.6 内，不做硬行为断言。
    """
    m = {k: 1.0 for k in MODES}
    cues = emotion_cues(em, baseline)
    if cues["tense"]:
        m["tease"] *= 0.78; m["share"] *= 0.78
        m["cold"] *= 1.22; m["vulnerable"] *= 1.18
        m["please"] *= 1.08; m["care"] *= 0.90; m["connect"] *= 0.96
    elif cues["relax"]:
        m["share"] *= 1.16; m["tease"] *= 1.12; m["connect"] *= 1.06
        m["cold"] *= 0.84; m["vulnerable"] *= 0.90; m["busy"] *= 0.92
    elif cues["low"]:
        m["share"] *= 0.88; m["tease"] *= 0.90
        m["vulnerable"] *= 1.10; m["cold"] *= 1.08; m["busy"] *= 1.06
    elif cues["up"]:
        m["connect"] *= 1.06; m["share"] *= 1.10; m["tease"] *= 1.08
        m["cold"] *= 0.92
    if cues["base"] == "底色偏低":
        m["vulnerable"] *= 1.08; m["cold"] *= 1.05; m["share"] *= 0.94; m["tease"] *= 0.95
    elif cues["base"] == "底色偏松":
        m["share"] *= 1.06; m["connect"] *= 1.04; m["tease"] *= 1.04; m["cold"] *= 0.95
    return {k: max(0.6, min(1.6, v)) for k, v in m.items()}


def _multipliers(ctx: dict) -> dict:
    m = {k: 1.0 for k in MODES}
    stage = int(ctx.get("stage", 2))
    if stage >= 2:
        m["vulnerable"] *= 1.2; m["jealous"] *= 1.4; m["tease"] *= 1.15; m["please"] *= 0.9
    if stage <= 1:
        m["jealous"] *= 0.4; m["vulnerable"] *= 0.7; m["tease"] *= 0.8; m["possess"] *= 0.3
    mood = ctx.get("his_mood", "平静")
    if mood == "难受":
        m["care"] *= 1.5; m["connect"] *= 1.1; m["tease"] *= 0.5
        m["jealous"] *= 0.4; m["cold"] *= 0.5; m["please"] *= 0.8
    elif mood == "开心":
        m["tease"] *= 1.3; m["connect"] *= 1.1; m["care"] *= 0.8
    elif mood == "忙/短":
        m["connect"] *= 1.2; m["busy"] *= 1.2; m["care"] *= 0.8
    energy = _clamp01(ctx.get("her_energy", 0.6))
    if energy is None:
        energy = 0.6
    if energy < 0.4:
        # 她没精力：少说一点、慢一点，但不是"完全不管"（疲劳陪伴研究：太短会像没听见）
        m["busy"] *= 1.4; m["cold"] *= 1.25; m["care"] *= 0.75
        m["vulnerable"] *= 1.15; m["connect"] *= 1.05
        m["tease"] *= 0.7; m["please"] *= 0.8
    elif energy > 0.8:
        m["tease"] *= 1.15; m["connect"] *= 1.05; m["share"] *= 1.1
    # 他的说话风格：他很短，她也短；话多/深，才多分享
    style = ctx.get("his_style", "正常")
    if style == "很短":
        m["connect"] *= 1.1; m["care"] *= 0.9; m["busy"] *= 1.1
    elif style == "话多/深":
        m["share"] *= 1.2; m["vulnerable"] *= 1.1; m["care"] *= 1.05
    # 他分享得深，她才跟着深；他收着，她也收着（自我披露互惠）
    disc = int(ctx.get("his_disclosure", 1) or 0)
    if disc >= 2:
        m["share"] *= 1.3; m["vulnerable"] *= 1.15; m["care"] *= 1.05
        m["jealous"] *= 0.8
    elif disc <= 0:
        m["share"] *= 0.8; m["vulnerable"] *= 0.85
    mc = ctx.get("mood_carry", "平静")
    if mc == "低落":
        m["care"] *= 1.1; m["vulnerable"] *= 1.1; m["tease"] *= 0.8
    elif mc == "开心":
        m["tease"] *= 1.15; m["connect"] *= 1.05
    n = int(ctx.get("recent_same", 0))
    if n > 0:
        # 最近同一个模式出现过：降权，防止同一张脸
        for k in MODES:
            m[k] *= 0.65 ** n if k == ctx.get("last_mode") else 1.0
    if ctx.get("night"):
        # 深夜她也会困：关心变短，不能还像白天一样满格
        m["busy"] *= 1.25; m["cold"] *= 1.1; m["care"] *= 0.75
        m["vulnerable"] *= 1.05; m["tease"] *= 0.9; m["connect"] *= 1.0
    if ctx.get("sensitive"):
        # 敏感话题：不追问、不强行安慰，接话/留白多一点
        m["jealous"] *= 0.4; m["tease"] *= 0.5; m["cold"] *= 0.8
        m["care"] *= 0.85; m["vulnerable"] *= 0.9
        m["connect"] *= 1.1; m["busy"] *= 1.05
    return m


def effective_weights(ctx: dict | None = None, hidden: dict | None = None, *,
                      session_id: str | None = None, now=None, state: dict | None = None,
                      use_real: bool | None = None) -> dict:
    """表达模式权重：旧 ctx/hidden 规则 + 真实状态轻量乘子（只读）。

    旧调用 `effective_weights(ctx, hidden)` 完全兼容；不传 session_id/state（且 ctx 无 session_id）时
    不读 DB/energy/emotion，输出与旧版一致。传 session_id/now 或 state 时：真实电量替换 ctx["her_energy"]，
    真实 emotion/baseline 以独立乘子叠加；hidden 的乘子与 mood_carry 不被覆盖，hidden 原 dict 不被修改。
    """
    raw_ctx = ctx if isinstance(ctx, dict) else {}
    rs = real_state(raw_ctx, session_id=session_id, now=now, state=state, use_real=use_real)
    ctx2 = {**DEFAULT, **raw_ctx}
    ctx2["her_energy"] = rs["her_energy"]
    ctx2["night"] = rs["night"]
    m = _multipliers(ctx2)
    hm = _hidden_multipliers(hidden)
    em = _emotion_multipliers(rs["emotion"], rs["baseline"])
    for k in MODES:
        m[k] *= hm[k] * em[k]
    raw = {k: MODES[k]["base"] * m[k] for k in MODES}
    total = sum(raw.values()) or 1.0
    return {k: v / total for k, v in raw.items()}


def pick(ctx: dict | None = None, hidden: dict | None = None, rng: random.Random | None = None, *,
         session_id: str | None = None, now=None, state: dict | None = None,
         use_real: bool | None = None) -> str:
    w = effective_weights(ctx, hidden=hidden, session_id=session_id, now=now, state=state, use_real=use_real)
    return (rng or random).choices(list(w), weights=list(w.values()), k=1)[0]


def sample(ctx: dict | None = None, n: int = 60, seed: int | None = None, hidden: dict | None = None, *,
           session_id: str | None = None, now=None, state: dict | None = None,
           use_real: bool | None = None) -> dict:
    w = effective_weights(ctx, hidden=hidden, session_id=session_id, now=now, state=state, use_real=use_real)
    rng = random.Random(seed)
    counts = {k: 0 for k in MODES}
    for _ in range(n):
        counts[rng.choices(list(w), weights=list(w.values()), k=1)[0]] += 1
    return {"weights": w, "counts": counts, "n": n}


def labels() -> dict:
    return {k: v["label"] for k, v in MODES.items()}
