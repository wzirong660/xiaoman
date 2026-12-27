"""链路闭环 L0 对账 + L1 shadow controller（只算不应用）。

- L0：每轮记实际发出的 sent_output（V3/V4）；canary 轮按实际 V4 对账 her_action/stance/event 等回复相关写入；
- L1：异步让 2.2d controller 读 his+state+刚发出的输出+上轮 control → 3–5 个白名单旋钮；
  只写 logs/loop/control-*.jsonl（shadow），**不应用**、不改状态/DB/源码、不影响发送；
- 开关：XIAOMAN_LOOP=0 关；只正式 owner 会话；不碰硬事实/安全。
"""
from __future__ import annotations

import datetime
import json
import os
import re
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OWNER_RE = re.compile(r"qq_\d{10}")


def enabled() -> bool:
    return os.environ.get("XIAOMAN_LOOP", "1") not in ("0", "false", "no")


def loop_dir() -> Path:
    d = Path(os.environ.get("XIAOMAN_LOOP_DIR") or (ROOT / "logs/loop"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _today() -> str:
    return datetime.date.today().isoformat()


def _append(path: Path, rec: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _read(path: Path) -> list[dict]:
    out = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    except Exception:
        pass
    return out


def events_path(day: str | None = None) -> Path:
    return loop_dir() / f"loop-{day or _today()}.jsonl"


def controls_path(day: str | None = None) -> Path:
    return loop_dir() / f"control-{day or _today()}.jsonl"


def read_events(day: str | None = None) -> list[dict]:
    return _read(events_path(day))


def read_controls(day: str | None = None) -> list[dict]:
    return _read(controls_path(day))


def last_event(session_id: str, day: str | None = None, days: int = 2) -> dict | None:
    """最近一条 turn event（跨天最多回看 2 天；只读）。"""
    for i in range(days):
        d = (datetime.date.fromisoformat(day) - datetime.timedelta(days=i)).isoformat() if day else (datetime.date.today() - datetime.timedelta(days=i)).isoformat()
        rows = [x for x in read_events(d) if x.get("session") == session_id]
        if rows:
            return rows[-1]
    return None


def last_control(session_id: str, day: str | None = None, days: int = 2) -> dict | None:
    for i in range(days):
        d = (datetime.date.fromisoformat(day) - datetime.timedelta(days=i)).isoformat() if day else (datetime.date.today() - datetime.timedelta(days=i)).isoformat()
        rows = [x for x in read_controls(d) if x.get("session") == session_id and (x.get("result") or {}).get("control")]
        if rows:
            return rows[-1]
    return None


def compact_state(session_id: str) -> dict:
    """给 controller 的状态摘要（不含长文本/隐私；不改状态）。"""
    try:
        from domain import memory
        st = memory.get_state(session_id) or {}
    except Exception:
        st = {}

    def _j(x):
        if isinstance(x, str) and x.strip():
            try: return json.loads(x)
            except Exception: return {}
        return x if isinstance(x, dict) else {}
    en = _j(st.get("energy_state")); em = _j(st.get("emotion_state")); dp = _j(st.get("day_plan")); ag = _j(st.get("agency_state"))
    out = {"relationship_stage": st.get("relationship_stage", 2),
           "energy": {"energy": en.get("energy"), "level": en.get("energy_level") or en.get("level"), "in_class": en.get("in_class")},
           "emotion": {"label": em.get("label"), "valence": em.get("valence")},
           "day_plan_day": st.get("day_plan_day", ""),
           "day_plan": {k: dp.get(k) for k in ("morning", "afternoon", "evening", "mood") if dp.get(k)},
           "agency": ag.get("label") or ag.get("chosen") or "",
           "her_action": st.get("her_action", "")[:80]}
    return out


def reconcile_canary(rec: dict | None, his: str, v3: str, v4: str, session_id: str, request_id: str) -> dict:
    """L0 对账：V4 实际发出 → 修 V3 按 V3 写的回复相关状态（her_action/stance/event/bedtime）。"""
    info = {"her_action": "unchanged", "stance": "unchanged", "event": "unchanged", "bedtime": "unchanged",
            "chat_shadow": "v3_unreconciled", "messages": "canary_replaced"}
    try:
        import application.turn_service as ts
        from domain import event_memory, memory, stance
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}
    # her_action：V3 触发过 action/done，或当前 her_action 的 text 就是 V3 → 清掉后按 V4 重记
    try:
        raw = memory.get_state(session_id).get("her_action") or ""
        act = json.loads(raw) if raw else {}
        v3_action = any(w in (v3 or "") for _, _, _, ws in ts._HER_ACTIONS for w in ws) or any(w in (v3 or "") for w in ts._HER_DONE)
        from_v3 = bool(act and (act.get("text") or "")[:60] == (v3 or "")[:60])
        if v3_action or from_v3:
            memory.set_state("her_action", "", session_id=session_id)
            ts._record_her_action(v4 or "", session_id)
            info["her_action"] = "cleared_v3+recorded_v4"
        else:
            before = raw
            ts._record_her_action(v4 or "", session_id)
            after = memory.get_state(session_id).get("her_action") or ""
            info["her_action"] = "recorded_v4" if after != before else "unchanged"
    except Exception as e:  # noqa: BLE001
        info["her_action"] = f"error:{type(e).__name__}"
    # stance：同一话题覆盖成 V4 原话
    try:
        stance.record(session_id, his, v4 or "")
        info["stance"] = "recorded_v4"
    except Exception as e:  # noqa: BLE001
        info["stance"] = f"error:{type(e).__name__}"
    # event：删掉 V3 写的 event，按 V4 重抽（新 request_id 后缀避免 claim_effect 重复）
    try:
        ew = (rec or {}).get("event_write") or {}
        old_id = ew.get("id") if ew.get("written") else None
        if old_id:
            memory.delete_event(old_id)
        nrid = (str(request_id) + ":v4") if request_id else ""
        new_ev = event_memory.record(his, v4 or "", session_id=session_id, request_id=nrid)
        info["event"] = {"removed_v3": old_id, "v4": new_ev}
    except Exception as e:  # noqa: BLE001
        info["event"] = f"error:{type(e).__name__}"
    # bedtime：V3 触发但 V4 没触发 → 撤掉今天的睡前抑制（V3 误触发）；V4 触发 → 设上
    try:
        v3_bed = any(w in (v3 or "") for w in ("晚安", "去睡", "先睡", "睡了"))
        v4_bed = any(w in (v4 or "") for w in ("晚安", "去睡", "先睡", "睡了"))
        if v3_bed and not v4_bed:
            memory.set_state("bedtime_suppressed_day", "", session_id=session_id)
            info["bedtime"] = "v3_only_cleared"
        elif v4_bed and not v3_bed:
            from domain import initiative
            memory.set_state("bedtime_suppressed_day", datetime.date.today().isoformat(), session_id=session_id)
            try: initiative.cancel_bedtime(session_id)
            except Exception: pass
            info["bedtime"] = "v4_set"
    except Exception as e:  # noqa: BLE001
        info["bedtime"] = f"error:{type(e).__name__}"
    return info


def build_event(session_id: str, request_id: str, his: str, sent_output: str, v3: str, track: str,
                rec: dict | None, prev: dict | None, last_ctrl: dict | None) -> dict:
    reconcile = reconcile_canary(rec, his, v3, sent_output, session_id, request_id) if track == "v4" else {"track": "v3", "note": "no_canary_replace"}
    return {"at": datetime.datetime.now().isoformat(timespec="seconds"), "session": session_id, "request_id": request_id,
            "track": track, "his": his[:400], "sent_output": sent_output, "v3_reply": v3, "v4_reply": sent_output if track == "v4" else "",
            "guard": (rec or {}).get("guard") or [], "reconciled": reconcile,
            "state_after": compact_state(session_id),
            "last_output": (prev or {}).get("sent_output", ""), "last_his": (prev or {}).get("his", ""),
            "last_track": (prev or {}).get("track", ""),
            "last_control": ((last_ctrl or {}).get("result") or {}).get("control") or None}


def record_turn(session_id: str, request_id: str, his: str, sent_output: str, v3_reply: str, track: str = "v3", rec: dict | None = None) -> dict | None:
    """L0：对账 + 落 turn event；返回 (event, payload) 供 shadow。非 owner/关闭返回 None。"""
    if not enabled() or not OWNER_RE.fullmatch(str(session_id or "")):
        return None
    prev = last_event(session_id); last_ctrl = last_control(session_id)
    ev = build_event(session_id, request_id, his, sent_output, v3_reply, track, rec, prev, last_ctrl)
    _append(events_path(), ev)
    payload = {"his": his, "sent_output": sent_output, "track": track,
               "state": compact_state(session_id), "last_output": (prev or {}).get("sent_output", ""),
               "last_his": (prev or {}).get("his", ""),
               "last_control": ((last_ctrl or {}).get("result") or {}).get("control") or {}}
    return {"event": ev, "payload": payload}


def _call_control(url: str, payload: dict, timeout: float = 45.0) -> dict:
    from infrastructure.canary_client import call_control
    return call_control(url, payload, timeout=timeout)


def control_url() -> str:
    return os.environ.get("XIAOMAN_LOOP_URL") or "http://127.0.0.1:8890/control"


def shadow_control(payload: dict, session_id: str = "", request_id: str = "", timeout: float = 45.0) -> dict:
    """L1 shadow：调 worker /control；只写 control log；**不应用**。"""
    rec = {"at": datetime.datetime.now().isoformat(timespec="seconds"), "session": session_id or payload.get("session", ""),
           "request_id": request_id or payload.get("request_id", ""), "mode": "shadow", "applied": False,
           "input": {k: payload.get(k) for k in ("his", "sent_output", "last_output", "last_his", "last_control", "track")},
           "state": payload.get("state", {}), "result": None, "error": ""}
    try:
        res = _call_control(control_url(), payload, timeout=timeout)
        rec["result"] = res if isinstance(res, dict) else {"ok": False, "error": "bad_result"}
    except Exception as e:  # noqa: BLE001
        rec["error"] = f"{type(e).__name__}: {e}"
    _append(controls_path(), rec)
    return rec


def on_turn(session_id: str, request_id: str, his: str, sent_output: str, v3_reply: str = "", track: str = "v3",
            rec: dict | None = None, async_shadow: bool = True) -> dict | None:
    """API 每轮结束调用：L0 落盘；L1 异步影子（不阻塞/不应用）。"""
    try:
        if not enabled() or not OWNER_RE.fullmatch(str(session_id or "")):
            return None
        r = record_turn(session_id, request_id, his, sent_output, v3_reply, track, rec)
        if not r:
            return None
        payload = r["payload"]
        if async_shadow:
            t = threading.Thread(target=_shadow_thread, args=(payload, session_id, request_id), daemon=True)
            t.start()
        else:
            shadow_control(payload, session_id, request_id)
        return r
    except Exception:
        return None


def _shadow_thread(payload: dict, session_id: str, request_id: str) -> None:
    try:
        shadow_control(payload, session_id, request_id)
    except Exception:
        pass


def summary(day: str | None = None) -> dict:
    ev = read_events(day); ct = read_controls(day)
    tracks = {}
    for e in ev:
        tracks[e.get("track")] = tracks.get(e.get("track"), 0) + 1
    ctrl = [((c.get("result") or {}).get("control") or {}) for c in ct if (c.get("result") or {}).get("control")]
    means = {}
    if ctrl:
        for k in ("warmth", "ask_budget", "share_level", "confidence"):
            vals = [float(x.get(k)) for x in ctrl if isinstance(x.get(k), (int, float))]
            if vals:
                means[k] = round(sum(vals) / len(vals), 2)
    return {"day": day or _today(), "turns": len(ev), "tracks": tracks,
            "v4_reconciled": sum(1 for e in ev if e.get("track") == "v4"),
            "shadow_controls": len(ct), "controls_ok": sum(1 for c in ct if (c.get("result") or {}).get("ok")),
            "control_means": means, "applied": 0, "note": "L1 shadow：只记录，未应用任何 control"}
