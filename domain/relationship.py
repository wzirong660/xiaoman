"""关系阶段演进：看互相披露、回应、修复、投入，不只看天数/条数。

依据（工程近似，不假装是心理测量；阶段门槛/权重保持原样）：
- Knapp 关系阶段（Knapp 1978, Social Intercourse: From Greeting to Goodbye；Knapp & Vangelisti）：
  initiating → experimenting → intensifying；天数/条数只是门槛，证据才推进。
- Altman & Taylor (1973), Social Penetration: The Development of Interpersonal Relationships：
  自我披露有深度也有广度。`disclosure` 仍是深度证据；新增 `disclosure_topics` / `disclosure_breadth`
  记录聊过的深层话题类别（情绪/关系/家里/过去/开心/秘密），只记录，不改阶段门槛。
- Rusbult (1980), "Commitment and satisfaction in romantic associations: A test of the investment model",
  Journal of Experimental Social Psychology 16(2)：承诺 ≈ 满意度 + 投入 − 替代选择。`commitment_score()`
  给一个描述性承诺分（满意度≈familiarity/trust 均值，投入=investment，替代选择可来自 state.alternatives，
  默认 0.35），只记录/可展示，不参与 decide 阶段判定。
- Gottman：连接请求（bids）与修复尝试（repair）——Gottman & Levenson (1992), "Marital processes predictive
  of later dissolution: behavior, physiology, and health", Journal of Personality and Social Psychology 63(2)；
  Gottman & DeClaire (2001), The Relationship Cure。`relational_signals()` 把修复/连接请求/来求助/分享探索
  与安全 incident 分开；`bids`、`repair_attempts` 只计数，不改原有 `repair` 证据增量与阶段门槛。
- 依恋：Bowlby (1969/1982), Attachment and Loss, Vol. 1: Attachment；Ainsworth, Blehar, Waters & Wall (1978),
  Patterns of Attachment。安全基地/避风港——他难受时来找你（`safe_haven`）、敢从你这里出发去试/探索
  （`secure_base`），只计数记状态，不改变阶段判定。
- Sternberg (1986)：亲密/激情/承诺是不同维度；阶段不是单一分数。

兼容：`classify_incidents(text)` 保持原语义（只返回安全 incident，`crisis` 不入库）；关系信号走
`relational_signals()`，不写 incidents 表、不触发降级；`decide()` 的门槛/权重与 `_tick` 原有证据增量完全不变。
旧 state 没有新 key（bids / repair_attempts / disclosure_breadth / disclosure_topics / safe_haven /
secure_base / commitment）时按 0/空处理；`_tick` 输出只新增字段。
"""
import json
import time
from domain import memory, safety
from domain.memory import get_state, update_state, session_lock

DEEP = ("难受","烦","怕","喜欢","想你","家里","以前","失败","害怕","开心","秘密","孤独")
REPAIR = ("对不起","我错了","别生气","不是故意","我们聊聊")
INVEST = ("陪我","一起","周末","见面","见一面","请你","送你","来找你","去找你")
SEVERE_INCIDENTS = ("abuse", "stalking")
BOUNDARY_INCIDENTS = ("sexual",)

# ---- 关系信号（非安全 incident；不写 incidents 表、不参与降级；只计数/记录） ----
# 修复尝试：原有 REPAIR 证据词 + 常见递台阶说法（扩展部分只进 repair_attempts，不改 repair 证据增量）
REPAIR_SIGNALS = REPAIR + ("抱歉", "不好意思", "刚才语气", "不是那个意思", "别往心里去", "我没生气", "我不是凶你")
# 连接请求（bids）：找你、约你、想聊、分享
BID_SIGNALS = ("在吗", "在干嘛", "跟你说", "陪我", "一起", "聊聊", "说说话", "你看", "吃了吗", "睡了吗",
               "想听", "周末", "见面", "来找你", "去找你", "想找你", "想你了")
# 依恋：避风港（难受时来找你）/ 安全基地（敢从你这里出发去探索）
SAFE_HAVEN_SIGNALS = ("难受", "烦", "怕", "害怕", "孤独", "失败", "委屈", "撑不住", "想哭", "崩溃")
SECURE_BASE_SIGNALS = ("想试", "想学", "打算", "准备", "报名", "试试", "面试", "考研", "实习", "想画", "接单", "想考")
# 社会渗透的“广度”：深层话题类别
TOPIC_CUES = {
    "情绪": ("难受", "烦", "怕", "害怕", "孤独"),
    "关系": ("喜欢", "想你"),
    "家里": ("家里",),
    "过去": ("以前", "失败"),
    "开心": ("开心",),
    "秘密": ("秘密",),
}
DEFAULT_ALTERNATIVES = 0.35


def classify_incidents(text: str) -> list[str]:
    """安全 incident 分类（保持原语义，兼容 incidents 表与降级闸门）：明确危机不落 incident。"""
    kind = safety.classify(text)
    return [] if kind in ("", "crisis") else [kind]


def relational_signals(text: str) -> list[str]:
    """关系信号分类（不是安全 incident）：repair / bid / safe_haven / secure_base。

    - repair：Gottman 修复尝试（道歉、递台阶、想把话聊开）；
    - bid：Gottman 连接请求（找你、约你、想聊）；
    - safe_haven：他难受时来找你（依恋的避风港功能）；
    - secure_base：他敢从你这里出发去试/去探索（依恋的安全基地功能）。
    只用于记录/展示，不写 incidents 表，不影响 classify_incidents 与 decide 门槛。
    """
    t = text or ""
    out = []
    if any(w in t for w in REPAIR_SIGNALS):
        out.append("repair")
    if any(w in t for w in BID_SIGNALS):
        out.append("bid")
    if any(w in t for w in SAFE_HAVEN_SIGNALS):
        out.append("safe_haven")
    if any(w in t for w in SECURE_BASE_SIGNALS):
        out.append("secure_base")
    return out


def disclosure_topics(text: str) -> list[str]:
    """社会渗透的广度：这段话碰到了哪些深层话题类别（Altman & Taylor 1973）。"""
    t = text or ""
    return [name for name, cues in TOPIC_CUES.items() if any(w in t for w in cues)]


def commitment_score(fam, trust, investment, alternatives=DEFAULT_ALTERNATIVES, repair: float = 0.0) -> float:
    """Rusbult 投资模型（1980）的工程近似：承诺 ≈ 满意度 + 投入 − 替代选择。

    满意度用 familiarity/trust 的均值近似，投入就是已有的 investment，repair 只加一点点；
    只用于记录/展示，不参与 decide 阶段判定（保持现有阶段行为不变）。
    """
    satisfaction = (float(fam or 0) + float(trust or 0)) / 2.0
    raw = satisfaction + 0.6 * float(investment or 0) + 0.2 * float(repair or 0) - 0.5 * float(alternatives or 0)
    return round(max(0.0, min(1.0, raw)), 3)


def decide(stage, fam, trust, days, msgs, disclosure=0.0, responsiveness=0.0,
           repair=0.0, investment=0.0, boundary=1.0, deep=0, incidents=None,
           boundary_cap=None, incident_cap=None) -> int:
    """证据驱动；天数/条数只是门槛，不是证明。事件/边界只按已记录的闸门降级，不逐条反复降。"""
    caps = [int(c) for c in (incident_cap, boundary_cap) if c not in (None, "")]
    cap = min(caps) if caps else None
    if cap is not None and stage > cap:
        return max(0, cap)
    if trust < 0.15 and stage > 1:
        return 1
    if boundary < 0.3 and stage > 0:
        if boundary_cap in (None, "") or stage > int(boundary_cap):
            return stage - 1
        return stage
    if boundary < 0.5 or cap is not None:
        return stage
    if stage == 0 and fam >= .30 and trust >= .26 and disclosure >= .15 and responsiveness >= .18 and investment >= .10 and days >= 2 and msgs >= 12 and deep >= 3:
        return 1
    if stage == 1 and fam >= .55 and trust >= .45 and disclosure >= .38 and responsiveness >= .40 and repair >= .12 and investment >= .35 and days >= 10 and msgs >= 50 and deep >= 8:
        return 2
    if stage == 2 and fam >= .75 and trust >= .65 and disclosure >= .58 and responsiveness >= .58 and repair >= .30 and investment >= .55 and days >= 21 and msgs >= 120 and deep >= 15:
        return 3
    return stage


def _num(s, key, default):
    try: return float(s.get(key, default) or default)
    except Exception: return default


def _topics_seen(s: dict) -> list[str]:
    """读已聊过的深层话题；缺 key / 坏 JSON / 非列表都按空处理（旧数据不崩）。"""
    try:
        raw = s.get("disclosure_topics") or "[]"
        data = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return []
    return [str(x) for x in data if isinstance(x, str)] if isinstance(data, list) else []


def tick(his: str = "", session_id: str = "default", request_id: str = "") -> dict:
    # 读-算-写整段加锁，同一会话并发时 message_count 不丢更新
    with session_lock(session_id):
        return _tick(his, session_id, request_id)


def _tick(his: str, session_id: str, request_id: str = "") -> dict:
    s = get_state(session_id)
    # manual/simulated 只冻阶段，证据照常记；否则内测/预览期聊多少都等于没聊
    manual = s.get("stage_mode") in ("simulated", "manual")
    t = his or ""
    now = time.time()
    first = _num(s, "first_seen", now)
    msgs = int(_num(s, "message_count", 0)) + 1
    deep = int(_num(s, "deep_talks", 0))
    is_deep = any(w in t for w in DEEP)
    rejected_meeting = any(w in t for w in ("不见", "别来", "不去", "不想见", "不方便")) and any(w in t for w in INVEST)
    if is_deep:
        deep += 1
    # 证据按内容增长：他在披露/回应/投入才涨；"嗯/哦/好"几乎不涨
    engaged = len(t.strip()) >= 4 or is_deep
    fam_base = min(1.0, _num(s, "familiarity", 0.18) + (0.012 if engaged else 0.002))
    trust_base = min(1.0, _num(s, "trust", 0.20) + (0.008 if engaged else 0.002))
    disclosure = min(1.0, _num(s, "disclosure", 0) + (0.03 if is_deep else 0.005))
    responsiveness = min(1.0, _num(s, "responsiveness", 0) + (0.02 if len(t) >= 4 else 0.005))
    invested = any(w in t for w in INVEST) and not rejected_meeting
    investment = min(1.0, _num(s, "investment", 0) + (0.03 if invested else 0.005))
    repair = min(1.0, _num(s, "repair", 0) + (0.10 if any(w in t for w in REPAIR) else 0))
    manual_boundary = _num(s, "boundary", 1)

    kinds = classify_incidents(t)
    for kind in kinds:
        memory.record_incident(session_id, kind, 2 if kind in SEVERE_INCIDENTS else 1, t[:40], request_id)
    stats = memory.incident_stats(session_id, now=now)
    penalty = min(1.0, (stats["severe"] * 0.55 + stats["boundary"] * 0.22) * stats["decay"])
    fam = max(0.0, fam_base - penalty * 0.30)
    trust = max(0.0, trust_base - penalty)
    boundary = max(0.0, min(manual_boundary, 1.0 - penalty))
    days = max(0.0, (now - first) / 86400)
    stage = int(_num(s, "relationship_stage", 0))
    incident_cap = s.get("incident_cap", "")
    boundary_cap = s.get("boundary_cap", "")
    if stats["decay"] <= 0:
        incident_cap = ""
    elif kinds:
        target = None
        if stats["severe"] >= 2:
            target = 0
        elif stats["severe"] == 1:
            target = max(0, stage - 2)
        elif stats["boundary"] >= 6:
            target = 0
        elif stats["boundary"] >= 3:
            target = max(0, stage - 1)
        if target is not None:
            incident_cap = str(target) if incident_cap == "" else str(min(int(incident_cap), target))
    if manual_boundary < 0.3 and stage > 0:
        if boundary_cap == "" or stage > int(boundary_cap):
            boundary_cap = str(stage - 1)
    elif manual_boundary >= 0.5:
        boundary_cap = ""
    new = stage if manual else decide(stage, fam, trust, days, msgs, disclosure, responsiveness,
                                      repair, investment, boundary, deep, stats,
                                      boundary_cap, incident_cap)
    # 以下只记录/展示，不参与上面的 decide（阶段门槛与证据增量保持原样）
    signals = relational_signals(t)
    bids = int(_num(s, "bids", 0)) + (1 if "bid" in signals else 0)
    repair_attempts = int(_num(s, "repair_attempts", 0)) + (1 if "repair" in signals else 0)
    safe_haven = int(_num(s, "safe_haven", 0)) + (1 if "safe_haven" in signals else 0)
    secure_base = int(_num(s, "secure_base", 0)) + (1 if "secure_base" in signals else 0)
    seen_topics = _topics_seen(s)
    for topic in disclosure_topics(t):
        if topic not in seen_topics:
            seen_topics.append(topic)
    breadth = len(seen_topics)
    commitment = commitment_score(fam, trust, investment, _num(s, "alternatives", DEFAULT_ALTERNATIVES), repair)
    update_state({
        "first_seen": str(first), "message_count": str(msgs), "deep_talks": str(deep),
        "familiarity": str(round(fam_base,3)), "trust": str(round(trust_base,3)),
        "disclosure": str(round(disclosure,3)), "responsiveness": str(round(responsiveness,3)),
        "repair": str(round(repair,3)), "investment": str(round(investment,3)),
        "boundary": str(round(manual_boundary,3)), "incident_penalty": str(round(penalty,3)),
        "boundary_cap": boundary_cap, "incident_cap": incident_cap, "relationship_stage": str(new),
        "bids": str(bids), "repair_attempts": str(repair_attempts),
        "safe_haven": str(safe_haven), "secure_base": str(secure_base),
        "disclosure_breadth": str(breadth), "disclosure_topics": json.dumps(seen_topics, ensure_ascii=False),
        "commitment": str(commitment),
    }, session_id)
    out = {"stage": new, "familiarity": round(fam,3), "trust": round(trust,3),
           "disclosure": round(disclosure,3), "responsiveness": round(responsiveness,3),
           "repair": round(repair,3), "investment": round(investment,3),
           "boundary": round(boundary,3), "days": round(days,2), "messages": msgs, "deep": deep,
           "bids": bids, "repair_attempts": repair_attempts,
           "safe_haven": safe_haven, "secure_base": secure_base,
           "disclosure_breadth": breadth, "disclosure_topics": seen_topics,
           "commitment": commitment,
           "incidents": stats}
    if penalty:
        out["incident_penalty"] = round(penalty,3)
    if manual:
        out["manual"] = True
    return out
