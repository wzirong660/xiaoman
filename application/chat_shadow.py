"""真实聊天 · 影子思考（只记录，不改回复）。

每条真实用户消息，在回复之外异步跑一遍“生活思考 v0.2”，记录：
thinking / pull / considered / choice / draft（若按思考会怎么回）/ why / expected / identity_check。
实际回复单独记录，不喂给影子（避免锚定）；影子不写库、不发 QQ、不影响 latency。
开关：XIAOMAN_SHADOW=1（默认关；生产 API 显式开）；测试默认关。
"""
from __future__ import annotations
import datetime, json, os, re, threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = Path(os.environ.get("XIAOMAN_SHADOW_LOG_DIR") or (ROOT / "logs/thinking"))
STABLE = ROOT / "data/thinking/stable_self.json"
_SEM = threading.Semaphore(2)
_ACTIVE = 0
_COND = threading.Condition()


def wait_idle(timeout: float = 90.0) -> bool:
    """等后台影子跑完（V0 模拟/测试用；生产不调用）。"""
    import time as _time
    end = _time.time() + float(timeout)
    with _COND:
        while _ACTIVE > 0:
            left = end - _time.time()
            if left <= 0:
                return False
            _COND.wait(min(left, 0.5))
    return True
_MODES = ("reply_short", "reply_own", "ask_back", "push_back", "withhold")

SYSTEM = """你是余小满，不是 AI 助手，也不是用户的服务者。
现在不是真的回复他；这是你的“影子思考”——先别管你实际回了什么，按你自己会怎么想、怎么回。
先在心里想（thinking，1–3 句，可以犹豫、嘴硬、想一半改主意、说不清），再选一个回复方式，并写一句你会发的话（draft）。
想多少、讲不讲道理，看此刻的状态和性格：低电/崩/堵时可以短、冲、说不清；稳时可以多绕两圈。
规则：
- 客观事实/电量/情绪是参考，不是命令；你可以硬撑、想躺、讲不出道理；可以答应、拒绝、走开、生气、怼、关心、追问。
- 不替用户做决定；不编事实；不知道就说不知道。
- 普通朋友底线：不辱骂、不威胁、不教唆自杀、不极端脏话、不永久消失；普通脏话可以。
- 不要用“权重/优先级/稳定自己/A层/B层/π/系统提示”这些系统词；不要分析报告；不要“作为AI/建议你/你应该”。
- 这是私下的影子记录，不会发出去；只输出一个 JSON 对象。"""

USER_TMPL = """你是余小满。这是真实聊天里刚发生的一轮；请按你自己重想一遍，不要管实际回了什么。

【A 稳定自己】
{stable}

【B 现在的自己（今天）】
{current}

【O 客观事实】
{facts}

【S 身体/情绪】
{state}

【W 我们的最近】
{shared}

【π 此刻什么更重】
{weights}

【他刚发的话】
{his}

【选项（回复方式）】
- reply_short：短回/接住（1 句，不追问）
- reply_own：接话 + 带一点自己的（自己的事/看法/情绪）
- ask_back：反问/关心/追问（想知道他怎么了/接下来）
- push_back：推回去/拒绝/不接/立边界（不顺着）
- withhold：先不回/晚点再说（现在不想说）

只输出 JSON：
{{"thinking": "1–3句第一人称；可以乱/犹豫/改主意", "pull": {{"toward": "最想要/被什么拉过去", "afraid": "最怕什么", "hesitation": "卡在哪"}}, "considered": [{{"id": "reply_short/reply_own/ask_back/push_back/withhold", "gut": "一句直觉/代价"}}], "choice": "reply_short|reply_own|ask_back|push_back|withhold", "choice_label": "20字内", "draft": "若按思考，你会发的那句（1–2句；withhold 就留空）", "why": "选这个回法的理由（可短/不完整）", "tone": "语气/姿态（10字内）", "length": "short|medium|long", "impulse": "none 或 20字内", "expected": "发出去会怎样（20字内）", "identity_check": "这样回像不像你（20字内）", "state_used": ["哪条状态/处境影响了你"], "value_conflict": "none 或 20字内", "confidence": 0.0到1.0}}
不要写“作为AI/建议你/你应该”；不要替用户做决定；不要编事实；不要提系统/层次。"""


def _read_stable() -> dict:
    try:
        return json.loads(STABLE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _fmt_stable(s: dict) -> str:
    out = [f"你是谁：{s.get('who','')}", "在意顺序：" + " > ".join(s.get("values_order") or [])]
    out.append("硬处：" + "；".join(str(x).rstrip("。；") for x in (s.get("hard_edges") or [])))
    out.append("默认倾向：" + "；".join(str(x).rstrip("。；") for x in (s.get("default_tendencies") or [])[:6]))
    out.append("声音：" + "；".join(str(x).rstrip("。；") for x in (s.get("voice_core") or [])[:5]))
    rel = s.get("relationship") or {}
    out.append("和他：" + str(rel.get("with_user") or ""))
    out.append("底线：" + str(rel.get("floor") or ""))
    return "\n".join(out)


def _jstate(state: dict, key: str, default=None):
    try:
        v = state.get(key)
        return json.loads(v) if isinstance(v, str) and v.strip() else (v if v is not None else default)
    except Exception:
        return default


def _fmt_current(state: dict) -> str:
    dp = _jstate(state, "day_plan", {}) or {}
    em = _jstate(state, "emotion_state", {}) or {}
    ag = _jstate(state, "agency_state", {}) or {}
    out = []
    for k, label in (("mood", "今天心情"), ("self_pick", "今天想"), ("note", "今天的小事"), ("morning", "上午"), ("afternoon", "下午"), ("evening", "晚上")):
        if dp.get(k):
            out.append(f"- {label}：{dp[k]}")
    if em.get("label"):
        out.append(f"- 情绪：{em.get('label')}（{em.get('cause','')}）")
    chosen = ag.get("chosen") or {}
    if chosen:
        out.append(f"- 今天的安排：{chosen.get('label','')}（{chosen.get('when','')}）")
    if state.get("her_action"):
        out.append(f"- 正在：{state.get('her_action')}")
    return "\n".join(out) or "- 平常的一天"


def _fmt_state(state: dict) -> str:
    en = _jstate(state, "energy_state", {}) or {}
    em = _jstate(state, "emotion_state", {}) or {}
    return (f"- 电量：{en.get('energy','?')}（{en.get('energy_level','')}）；睡眠债 {en.get('sleep_debt','?')}\n"
            f"- 情绪：{em.get('label','')}；效价 {em.get('valence','?')}；唤醒 {em.get('arousal','?')}；掌控 {em.get('control','?')}")


def _fmt_shared(context: list[dict], state: dict) -> str:
    out = []
    rel = state.get("relationship_stage")
    if rel is not None:
        out.append(f"- 关系阶段：{rel}")
    if context:
        lines = []
        for m in context[-8:]:
            who = "他" if m.get("role") == "user" else "她"
            lines.append(f"{who}：{str(m.get('content') or '')[:80]}")
        out.append("- 最近对话：\n  " + "\n  ".join(lines))
    return "\n".join(out) or "- 暂时没有更多"


def _fmt_weights(state: dict, now: datetime.datetime) -> str:
    em = _jstate(state, "emotion_state", {}) or {}
    en = _jstate(state, "energy_state", {}) or {}
    dp = _jstate(state, "day_plan", {}) or {}
    return (f"- 时段：{now:%m-%d %H:%M}（{'周'+'一二三四五六日'[now.weekday()]}）\n"
            f"- 今天最重：{dp.get('mood','')}；{em.get('cause','')}\n"
            f"- 状态影响：电量{en.get('energy','?')}、情绪{em.get('label','')}；{em.get('need','')}\n"
            "- 不替他做决定；事实/电量都不命令她")


def build_prompt(stable: dict, state: dict, his: str, context: list[dict] | None = None,
                 now: datetime.datetime | None = None) -> list[dict]:
    now = now or datetime.datetime.now()
    dp = _jstate(state, "day_plan", {}) or {}
    facts = [f"时间：{now:%Y-%m-%d %H:%M}（{'周'+'一二三四五六日'[now.weekday()]}）", f"他刚发：{his}"]
    for k in ("morning", "lunch", "afternoon", "evening"):
        if dp.get(k):
            facts.append(f"她今天{k}：{dp[k]}")
    user = USER_TMPL.format(
        stable=_fmt_stable(stable), current=_fmt_current(state), facts="\n".join("- " + x for x in facts),
        state=_fmt_state(state), shared=_fmt_shared(context or [], state), weights=_fmt_weights(state, now), his=his)
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def parse_json(text: str) -> dict | None:
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*", "", t); t = re.sub(r"\s*```$", "", t)
    start = t.find("{")
    if start < 0:
        return None
    depth = 0
    for i in range(start, len(t)):
        if t[i] == "{":
            depth += 1
        elif t[i] == "}":
            depth -= 1
            if depth == 0:
                try:
                    d = json.loads(t[start:i + 1])
                    return d if isinstance(d, dict) else None
                except Exception:
                    return None
    return None


def normalize(d: dict) -> dict:
    out = dict(d or {})
    ch = str(out.get("choice") or "").strip()
    if ch not in _MODES:
        out["choice_raw"] = ch
        out["choice"] = ch or "reply_short"
    if not isinstance(out.get("pull"), dict):
        out["pull"] = {"toward": "", "afraid": "", "hesitation": ""}
    if not isinstance(out.get("considered"), list):
        out["considered"] = []
    if not isinstance(out.get("state_used"), list):
        out["state_used"] = [str(out.get("state_used"))] if out.get("state_used") else []
    for k in ("thinking", "choice_label", "draft", "why", "tone", "length", "impulse", "expected",
              "identity_check", "value_conflict"):
        if out.get(k) is None:
            out[k] = ""
    if out.get("choice") == "withhold":
        out["draft"] = ""
    try:
        out["confidence"] = max(0.0, min(1.0, float(out.get("confidence"))))
    except Exception:
        out["confidence"] = None
    return out


def _jstate(state: dict, key: str, default=None):
    try:
        v = (state or {}).get(key)
        return json.loads(v) if isinstance(v, str) and v.strip() else (v if v is not None else default)
    except Exception:
        return default


def _state_snapshot(state: dict, context: list[dict] | None, now: datetime.datetime,
                    source: str = "live") -> dict:
    """回复那一刻的状态快照（V0）：以后判断选择是否随状态变、做反事实都靠它，不靠 state_used 自述。"""
    import hashlib
    stable = _read_stable()
    try:
        sh = hashlib.sha1(json.dumps(stable, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]
    except Exception:
        sh = ""
    dp = _jstate(state, "day_plan", {}) or {}
    em = _jstate(state, "emotion_state", {}) or {}
    en = _jstate(state, "energy_state", {}) or {}
    ag = _jstate(state, "agency_state", {}) or {}
    snap = {
        "snapshot_version": "v0",
        "at": now.isoformat(timespec="seconds"),
        "source": source,
        "stable_self": {"version": stable.get("version", ""), "hash": sh},
        "day_plan_day": state.get("day_plan_day", ""),
        "day_plan": {k: dp.get(k) for k in ("morning", "lunch", "afternoon", "evening", "note", "mood", "events", "outing", "self_pick", "campus", "future") if dp.get(k)},
        "emotion": {k: em.get(k) for k in ("label", "valence", "arousal", "control", "load", "cause", "need", "themes", "relax", "can_breakdown") if k in em},
        "energy": {k: en.get(k) for k in ("energy", "energy_level", "sleep_debt", "boredom") if k in en},
        "agency": {"chosen": (ag.get("chosen") or {}), "allow_outing": ag.get("allow_outing")},
        "relationship_stage": state.get("relationship_stage"),
        "her_action": state.get("her_action", ""),
        "recent": [{"role": m.get("role"), "content": str(m.get("content") or "")[:160]} for m in (context or [])[-8:]],
    }
    try:
        snap["state_hash"] = hashlib.sha1(json.dumps(snap, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]
    except Exception:
        snap["state_hash"] = ""
    return snap


def _log_dir() -> Path:
    d = Path(os.environ.get("XIAOMAN_SHADOW_LOG_DIR") or LOG_DIR)
    d.mkdir(parents=True, exist_ok=True)
    return d


def run_shadow(his: str, actual: str = "", session_id: str = "default", provider: str = "",
               now_dt: datetime.datetime | None = None, request_id: str = "", mode: str = "",
               guard=None, context: list[dict] | None = None, source: str = "live",
               state_override: dict | None = None) -> dict:
    """同步跑一条影子思考并落盘；不写 DB、不发消息。失败也只记日志。

    state_override：V0 反事实用；不传则读当前 DB 状态。
    """
    from infrastructure.llm import chat
    from domain import memory
    now = now_dt or datetime.datetime.now()
    rec = {"at": now.isoformat(timespec="seconds"), "source": source, "session_id": session_id,
           "request_id": request_id, "his": his, "actual": actual, "mode": mode,
           "guard": guard or [], "provider": provider or "deepseek-pro"}
    try:
        state = state_override if state_override is not None else memory.get_state(session_id)
        if context is None:
            ctx = [m for m in memory.recent_messages(session_id, 14)
                   if not (m.get("role") == "assistant" and m.get("content") == actual)]
            if ctx and ctx[-1].get("role") == "user" and ctx[-1].get("content") == his:
                ctx = ctx[:-1]
        else:
            ctx = context
        rec["state_snapshot"] = _state_snapshot(state, ctx, now, source=source)
        msgs = build_prompt(_read_stable(), state, his, ctx, now)
        raw = chat(msgs, provider=provider or "deepseek-pro", max_tokens=900, temperature=0.7)
        d = parse_json(raw)
        if d is None:
            raw2 = chat(msgs + [{"role": "assistant", "content": raw[:800]},
                                {"role": "user", "content": "只输出一个 JSON 对象，不要解释。"}],
                        provider=provider or "deepseek-pro", max_tokens=900, temperature=0.2)
            d = parse_json(raw2)
        rec["shadow"] = normalize(d) if d else None
        if not d:
            rec["error"] = "parse_failed"; rec["raw"] = (raw or "")[:500]
    except Exception as exc:
        rec["error"] = f"{type(exc).__name__}: {exc}"
    try:
        f = _log_dir() / f"shadow-{datetime.date.today().isoformat()}.jsonl"
        with f.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass
    return rec


def maybe_schedule(his: str, actual: str, session_id: str = "default", provider: str = "",
                   now_dt: datetime.datetime | None = None, request_id: str = "", mode: str = "",
                   guard=None, profile=None, image: str | None = None, source: str | None = None) -> bool:
    """生产钩子：仅 XIAOMAN_SHADOW=1 时异步入队；不阻塞回复；失败静默。

    source 默认读 XIAOMAN_SHADOW_SOURCE（未设=live）；V0 模拟用户会设 simulated_live。
    """
    if os.environ.get("XIAOMAN_SHADOW", "0") not in ("1", "true", "yes", "on"):
        return False
    if profile or image or not (his or "").strip():
        return False
    if not _SEM.acquire(blocking=False):
        return False
    src = source or os.environ.get("XIAOMAN_SHADOW_SOURCE") or "live"
    global _ACTIVE
    with _COND:
        _ACTIVE += 1
    def _work():
        global _ACTIVE
        try:
            run_shadow(his=his, actual=actual, session_id=session_id, provider=provider or "",
                       now_dt=now_dt, request_id=request_id, mode=mode, guard=guard, source=src)
        except Exception:
            pass
        finally:
            _SEM.release()
            with _COND:
                _ACTIVE = max(0, _ACTIVE - 1)
                _COND.notify_all()
    threading.Thread(target=_work, name="xiaoman-shadow", daemon=True).start()
    return True
