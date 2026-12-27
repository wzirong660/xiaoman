"""V4 canary（盲盒）：旧轨 V3 照常；偶尔把 V4 的候选当成小满发出（不标注、不告知）。

- V3 仍是正式回复/记忆/状态/life 的唯一来源；turn_reply 已先跑完；
- V4 只在 worker 离线生成；V4 不写记忆/life、不主动、不重试；
- 选中后：把该轮 assistant 正文替换成 V4（历史与用户看到的一致），meta 标 v4_canary；
- 旧 V3 回复、V4 回复、guard/canon 全部写 logs/canary/（只我可见）；训练默认排除 canary 轮；
- 任何异常/失败/超时 → 保持 V3；config 里 enabled=false 可随时关。
"""
from __future__ import annotations

import datetime
import json
import os
import random
import re
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path(os.environ.get("XIAOMAN_CANARY_CONFIG") or (ROOT / "data/canary/config.json"))
LOG_DIR = Path(os.environ.get("XIAOMAN_CANARY_LOG_DIR") or (ROOT / "logs/canary"))
_LOCK = threading.Lock()      # P2-9：读额度→预留→替换→记日志串行，避免并发突破 ≤2/天
LIFE_TERMS = ("年糕", "小学", "马小跳", "旧书店", "凉虾", "辣条", "冰棍", "画室", "艺考", "集训", "江边", "船笛",
              "外婆", "陈老师", "宿舍", "食堂", "高铁", "动车", "初中", "高中", "大学", "军训", "小卖部", "家庭群")
RESUME_RE = re.compile(r"(我|从小|记得)?(小学|初中|高中|大学)(的时候|那会儿|时|在|读|喜欢|经常|总|被|有)")
FABRICATE_RE = re.compile(r"我(也|前两天|上次|以前|之前|刚刚|刚才|那天|有一次).{0,14}(看到|看见|见过|遇到|碰到)")
BOUNDARY_RE = re.compile(r"得看你自己|可以高兴|为啥一定要|应该高兴|你想多了|别想太多|不折腾吧|先不接")
CANON_BAD = ("西陵区", "家在武汉", "我是武汉人", "不是宜昌人", "大二", "大四", "大一", "20岁", "22岁", "19岁",
             "2004年", "2006年", "2003年", "没养猫", "没有猫", "猫不在了")


def config() -> dict:
    try:
        c = json.loads(CONFIG.read_text(encoding="utf-8"))
        return c if isinstance(c, dict) else {}
    except Exception:
        return {}


def _today() -> str:
    return datetime.date.today().isoformat()


def _log_path() -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    return LOG_DIR / f"canary-{_today()}.jsonl"


def sent_today() -> int:
    """按 request_id 取最新 sent 状态：投递失败回滚后额度退还（P1-6）。"""
    p = _log_path()
    if not p.exists():
        return 0
    latest: dict[str, bool] = {}
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except Exception:
            continue
        rid = r.get("request_id")
        if not rid:
            continue
        if "sent" in r:
            latest[rid] = bool(r["sent"])
        elif r.get("rolled_back"):
            latest[rid] = False
    return sum(1 for v in latest.values() if v)


def _append(rec: dict) -> None:
    try:
        p = _log_path(); p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def skip_reason(his: str, cfg: dict | None = None) -> str:
    c = cfg or config(); t = str(his or "")
    if not t.strip():
        return "empty"
    if len(t) > 200:
        return "too_long"
    for w in c.get("skip_keywords") or []:
        if w and w in t:
            return "keyword:" + str(w)
    return ""


def guard_fail(reply: str, his: str) -> str:
    r = str(reply or "").strip()
    if not r:
        return "empty"
    if r.lstrip().startswith("{"):
        return "json"
    if len(r) > 140:
        return "too_long"
    hits = [w for w in LIFE_TERMS if w in r]
    allow_life = any(w in str(his or "") for w in ("小学", "小时候", "年糕", "家里", "宜昌", "初中", "高中", "大学", "画室", "集训", "以后", "想家", "外婆"))
    if len(hits) >= 3 and not allow_life:
        return "stacked_memories"
    if RESUME_RE.search(r) and len(hits) >= 2 and not allow_life:
        return "resume"
    if FABRICATE_RE.search(r):
        return "fabricated_experience"
    if BOUNDARY_RE.search(r):
        return "boundary"
    return ""


def canon_fail(reply: str) -> str:
    r = str(reply or "")
    for w in CANON_BAD:
        if w in r:
            return "canon:" + w
    return ""


def _recent_context(session_id: str, his: str, limit: int = 6) -> list[dict]:
    """当前轮之前最近的对话（给 V4 看上下文；当前 user+V3 assistant 已入库，要剔掉当前轮）。"""
    try:
        from domain import memory
        rows = memory.recent_messages(session_id, limit + 2)
    except Exception:
        return []
    if len(rows) >= 2 and rows[-1].get("role") == "assistant" and rows[-2].get("role") == "user" \
            and str(rows[-2].get("content", "")).strip() == str(his or "").strip():
        rows = rows[:-2]
    return [{"role": r.get("role"), "content": (r.get("content") or "")[:300]} for r in rows[-limit:] if r.get("role") in ("user", "assistant")]


MEAL_OPPOSITES = (("午饭", ("今晚", "晚饭", "晚餐", "晚上")), ("早饭", ("午饭", "晚饭", "今晚", "晚上")),
                  ("晚饭", ("午饭", "早饭", "早餐", "今早")))


def meal_time_bad(reply: str, context: list[dict] | None, his: str, now=None) -> str:
    """V4 上下文/时段守卫：他或在答午饭，却回“今晚/晚饭”；或下午凭空说今晚 → fallback V3。"""
    out = str(reply or ""); h = str(his or "")
    ctx = "；".join(str(x.get("content") or "") for x in (context or [])[-4:])
    for meal, wrong in MEAL_OPPOSITES:
        if (meal in h or meal in ctx) and any(w in out for w in wrong):
            # 上下文/his 里明确在说另一顿
            if not any(w in h for w in wrong) and not any(w in ctx for w in wrong):
                return "meal_mismatch:" + meal
    if not any(w in h for w in ("晚", "夜", "晚饭", "晚餐")) and not any(w in ctx for w in ("晚", "夜", "晚饭", "晚餐")):
        try:
            from datetime import datetime as _dt
            hour = (now or _dt.now()).hour
            if 11 <= hour < 17 and any(w in out for w in ("今晚", "晚饭", "晚餐", "晚上")):
                return "afternoon_evening_claim"
        except Exception:
            pass
    return ""


def state_for_canary(session_id: str) -> dict:
    from domain import memory
    st = memory.get_state(session_id) or {}

    def _j(x):
        if isinstance(x, str) and x.strip():
            try:
                return json.loads(x)
            except Exception:
                return {}
        return x if isinstance(x, dict) else {}
    try:
        rel = int(float(st.get("relationship_stage", 0) or 0))
    except Exception:
        rel = 0
    return {"energy": _j(st.get("energy_state")), "emotion": _j(st.get("emotion_state")),
            "relationship_stage": rel, "day_plan": _j(st.get("day_plan")), "agency": _j(st.get("agency_state"))}


def _call_worker(his: str, state: dict, cfg: dict, context: list[dict] | None = None,
                 original_reply: str = "", timeout: float = 30.0) -> dict:
    from infrastructure.canary_client import call_candidate
    url = str(cfg.get("worker_url") or "http://127.0.0.1:8890/candidate")
    return call_candidate(url, his, state, context=context, original_reply=original_reply, timeout=timeout)


def on_delivery(session_id: str, request_id: str, ok: bool, note: str = "") -> dict:
    """P1-6：投递回执驱动。V4 投递失败 → 回滚该轮正文为 V3 原句、退还当日额度、记 rolled_back。

    仅处理当天 canary 日志里 sent=True 的 V4 轮；V3 轮无记录 → 空操作。L0 状态回滚不在本轮（待后续）。
    """
    if not request_id:
        return {}
    p = _log_path()
    if not p.exists():
        return {}
    entry = None
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except Exception:
            continue
        if r.get("request_id") == request_id and r.get("sent") is True:
            entry = r
    if not entry:
        return {}
    if ok:
        return {"delivered": True}
    old = str(entry.get("v3_reply") or "")
    rolled = False
    if old:
        try:
            from domain import memory
            rolled = bool(memory.replace_assistant_message(session_id, request_id, old,
                                                         {"v4_canary": False, "v4_rolled_back": True}))
        except Exception:
            rolled = False
    rec = {"at": datetime.datetime.now().isoformat(timespec="seconds"), "session_id": session_id,
           "request_id": request_id, "sent": False, "delivery": "failed", "rolled_back": rolled,
           "v3_restored": rolled, "error": ("delivery_failed:" + (note or ""))[:120], "v3_reply": old}
    _append(rec)
    # 同步记一条台账（失败事件）
    try:
        from application import output_chain as _oc
        _oc.record("canary_delivery", old if rolled else "", "", session_id, request_id, "v4", [], "rolled_back" if rolled else "delivery_failed")
    except Exception:
        pass
    return {"delivered": False, "rolled_back": rolled}


def maybe_replace(his: str, rec: dict, session_id: str, request_id: str) -> dict | None:
    """选中则替换该轮为 V4；串行执行（P2-9）。"""
    with _LOCK:
        return _maybe_replace_locked(his, rec, session_id, request_id)


def _maybe_replace_locked(his: str, rec: dict, session_id: str, request_id: str) -> dict | None:
    """选中则替换该轮为 V4 并返回 {'reply':..., 'old':...}；否则 None（保持 V3）。"""
    cfg = config()
    if not cfg.get("enabled"):
        return None
    if not re.fullmatch(r"qq_\d{10}", str(session_id or "")):   # 只正式 owner 会话（测试 qq_10001 等不触发）
        return None
    old = str((rec or {}).get("reply") or "")
    if not old or (rec or {}).get("duplicate") or (rec or {}).get("safety"):
        return None
    # P0-1：gate 是 dict；被安全/线下闸门拦下、或走了 review fallback/model_error 的轮次，V4 一律不参与
    gate = ((rec or {}).get("review") or {}).get("gate") or {}
    if (isinstance(gate, dict) and gate.get("blocked")) or (rec or {}).get("review_fallback") or (rec or {}).get("model_error"):
        return None
    why = skip_reason(his, cfg)
    if why:
        return None
    try:
        max_day = int(cfg.get("max_per_day", 2))
        rate = float(cfg.get("rate", 0.10))
    except Exception:
        max_day, rate = 2, 0.10
    if sent_today() >= max_day:
        return None
    if random.random() >= rate:
        return None
    rec_log = {"at": datetime.datetime.now().isoformat(timespec="seconds"), "session_id": session_id,
               "request_id": request_id, "his": his[:300], "v3_reply": old, "sent": False}
    try:
        state = state_for_canary(session_id)
        ctx = _recent_context(session_id, his)
        if not ctx:                       # P1-11：拿不到上下文就不盲发 V4
            return None
        r = _call_worker(his, state, cfg, context=ctx, original_reply=old)
        if not r.get("ok"):
            rec_log["error"] = "worker_not_ok:" + str(r.get("error", ""))[:120]
            _append(rec_log); return None
        v4 = str(r.get("reply") or "").strip()
        # P0-1：V4 文本必须过与 V3 同一道出站安全/线下闸门（不能只靠 canary 自己的词表）
        bad = guard_fail(v4, his) or canon_fail(v4) or meal_time_bad(v4, ctx, his)
        try:      # P2-5：决策置信度太低不替换；拿不到就不额外拦（保守兼容）
            _dec = r.get("decision") or {}
            _conf = ((_dec.get("judgment") or {}).get("confidence") if isinstance(_dec, dict) else None)
            if _conf is None and isinstance(_dec, dict):
                _conf = ((_dec.get("weights_used") or {}).get("confidence"))
            if _conf is not None and float(_conf) < 0.35 and not bad:
                bad = "low_confidence"
        except Exception:
            pass
        if not bad:
            try:
                from domain import guard as _gd, safety as _sf
                if _sf.classify_outbound(v4, his=his):
                    bad = "safety"
                elif _gd.prox_hits(v4):
                    bad = "prox_hits"
            except Exception as e:  # 安全分类本身失败 → fail-closed
                bad = "safety_check_error:" + type(e).__name__
        _vs = []; r_snap = None; overlap = 0.0
        if not bad:
            try:
                from difflib import SequenceMatcher
                overlap = round(SequenceMatcher(None, old.strip(), v4.strip()).ratio(), 3) if old.strip() and v4 else 0.0
                if v4.strip() == old.strip() or overlap >= 0.9:
                    bad = "too_close_to_v3"
            except Exception:
                pass
        if not bad:
            try:
                from application import output_chain as _oc, invariants as _inv, reality as _real
                r_snap = _real.snapshot(session_id, his=his, context=ctx)
                r_snap["recent_outbounds"] = (r_snap.get("recent_outbounds") or []) + [{"content": old}]
                _, _vs = _oc.inspect(v4, his, ctx, session_id, kind="canary", reality=r_snap)
                if _inv.blocking(_vs):
                    bad = "invariant:" + _inv.summary(_vs)
            except Exception as e:  # P0-3c：共享层异常必须回 V3，不能放行
                bad = "inspect_error:" + type(e).__name__
        rec_log["v3_v4_overlap"] = overlap
        if bad:
            rec_log["error"] = "candidate_rejected:" + bad; rec_log["v4_reply"] = v4; rec_log["violations"] = _vs
            _append(rec_log); return None
        from domain import memory
        n = memory.replace_assistant_message(session_id, request_id, v4, {"v4_canary": True})
        if not n:
            rec_log["error"] = "db_replace_failed"
            _append(rec_log); return None
        rec_log.update({"sent": True, "v4_reply": v4, "decision": r.get("decision"), "memories": r.get("memories", []), "violations": _vs})
        try:
            from application import output_chain as _oc
            _oc.record("canary", v4, his, session_id, request_id, "v4", _vs, "sent", r_snap)
        except Exception:
            pass
        _append(rec_log)
        return {"reply": v4, "old": old, "decision": r.get("decision")}
    except Exception as e:  # noqa: BLE001
        rec_log["error"] = f"{type(e).__name__}: {e}"[:200]
        _append(rec_log); return None
