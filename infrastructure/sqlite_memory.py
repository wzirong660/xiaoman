"""动态库：事实 + 时间线 + 当前状态 + 他的事实 + 会话消息/任务账本。

state/session 读写已拆到 infrastructure.memory.state（docs/77）；这里保留同名 re-export，
旧调用方 `from infrastructure.sqlite_memory import get_state` 等不变。
"""
from __future__ import annotations
import datetime, json, os, re, sqlite3, time, uuid
from infrastructure.db import connect, ensure_schema
from infrastructure.memory.state import (
    STATE_DEFAULTS,
    _ts,
    _update_state,
    drop_owner_profile as drop_owner_profile,
    drop_session as drop_session,
    get_state as get_state,
    merge_owner_profile as merge_owner_profile,
    owner_of as owner_of,
    session_lock as session_lock,
    sessions as sessions,
    set_state as set_state,
    update_state as update_state,
)
from pathlib import Path

D = Path(__file__).resolve().parents[1]
DB = Path(os.environ.get("XIAOMAN_DB") or (D / "lore.db")); SEED = D / "lore_seed.jsonl"
ENTITY_COLS = ("id,kind,name,summary,detail,stage,priority,source,confidence,updated,session_id,"
               "attr,fact_status,superseded_by,valid_from,owner_id")


def build():
    """从种子重建事实/触发词/时间线。state、events、消息、任务、他的事实（kind='his_fact'）保留。"""
    db = connect(DB)
    try:
        ensure_schema(db)
        kept = db.execute(f"SELECT {ENTITY_COLS} FROM entities WHERE kind='his_fact'").fetchall()
        kept_triggers = db.execute("SELECT t.entity_id,t.keyword FROM triggers t JOIN entities e ON e.id=t.entity_id WHERE e.kind='his_fact'").fetchall()
        db.executescript("""
    DROP TABLE IF EXISTS entities;
    DROP TABLE IF EXISTS triggers;
    DROP TABLE IF EXISTS stages;
    """)
        ensure_schema(db)
        for line in SEED.read_text(encoding="utf-8").splitlines():
            if not line.strip(): continue
            x = json.loads(line)
            db.execute(f"INSERT INTO entities({ENTITY_COLS}) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (x["id"], x["kind"], x["name"], x["summary"], x["detail"], x["stage"], x["priority"],
                        x.get("source", "seed"), x.get("confidence", 1.0), time.time(), "default",
                        "", "current", "", 0, ""))
            for k in x.get("triggers", []):
                db.execute("INSERT INTO triggers VALUES(?,?)", (x["id"], k))
        for row in kept:
            db.execute(f"INSERT OR REPLACE INTO entities({ENTITY_COLS}) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", tuple(row))
        for row in kept_triggers:
            db.execute("INSERT INTO triggers VALUES(?,?)", tuple(row))
        sp = D / "life_stages.jsonl"
        if sp.exists():
            for line in sp.read_text(encoding="utf-8").splitlines():
                if not line.strip(): continue
                x = json.loads(line)
                db.execute("INSERT INTO stages VALUES(?,?,?,?,?)", (x["start"], x["end"], x["grade"], x["focus"], x["mood"]))
        # 当前状态：只初始化，不覆盖已有（build 不再清状态）
        for k, v in STATE_DEFAULTS.items():
            db.execute("INSERT OR IGNORE INTO state VALUES(?,?,?)", (k, v, time.time()))
        db.execute("INSERT OR IGNORE INTO state VALUES(?,?,?)", ("first_seen", str(time.time()), time.time()))
        db.commit()
    finally:
        db.close()


def _db():
    if not DB.exists(): build()
    conn = connect(DB); ensure_schema(conn); return conn


def relation_label(stage: int) -> str:
    return {0: "网上刚认识，有分寸，愿意聊两句", 1: "朋友，聊得来了，但还没到黏的程度", 2: "亲近，会互相惦记", 3: "暧昧期，会试探、会撒娇，但还没确定"}.get(int(stage), "刚认识")


def _day(day=None):
    from datetime import date, datetime
    d = day or date.today()
    return d.date() if isinstance(d, datetime) else d


def age_on(day=None):
    from datetime import date
    d = _day(day)
    try:
        born = date.fromisoformat(get_state().get("birthday") or "2005-09-12")
    except Exception:
        born = date(2005, 9, 12)
    return d.year - born.year - ((d.month, d.day) < (born.month, born.day))


def stage_now(day=None):
    d = _day(day).isoformat()
    db = _db()
    r = db.execute('SELECT grade,focus,mood FROM stages WHERE start<=? AND "end">=? ORDER BY start DESC LIMIT 1', (d, d)).fetchone()
    db.close()
    if not r:
        return {"age": age_on(day), "grade": "学生", "focus": "", "mood": ""}
    return {"age": age_on(day), "grade": r[0], "focus": r[1], "mood": r[2]}


_LEAD_STOP = set("他她它的是了在和跟都很也就还就不没有我你吗呢吧啊这那些个")


def auto_triggers(text: str, limit: int = 12) -> list[str]:
    """从事实文本自动抽检索词（整段 + 去停用字的双字滑窗）。

    retrieve() 是 entities JOIN triggers，零 trigger 的事实永远查不到——
    夜间回写就是因为传了 triggers=[] 而变成只写不读的死数据。
    没有分词器，所以用双字滑窗保证"团子"这类词一定进索引。
    """
    segs = re.split(r"[，。；、,.;:!！?？\s\"'“”()（）\[\]]+", text or "")
    out: list[str] = []
    for s in segs:
        s = s.strip()
        while s and s[0] in _LEAD_STOP:
            s = s[1:]
        while s and s[-1] in _LEAD_STOP:
            s = s[:-1]
        if len(s) < 2:
            continue
        out.append(s[:8])
        for i in range(len(s) - 1):
            bg = s[i:i + 2]
            if bg[0] in _LEAD_STOP and bg[1] in _LEAD_STOP:
                continue
            out.append(bg)
    if not out:
        t = (text or "").strip()
        if t:
            out.append(t[:6])
    return list(dict.fromkeys(out))[:limit]


# 他明明说过、但口语说法和触发词对不上的，查之前先扩一下
_RECALL_HINTS = (
    (("专业", "学什么", "学啥", "读什么", "哪个学校", "什么学校", "读书", "大学", "学院"),
     ("专业", "学校", "油画", "示例艺术学院", "示例市")),
    (("住", "老家", "哪儿", "哪里", "住处"),
     ("住的地方", "住处", "示例市", "单独居住", "一个人住")),
    (("爱好", "平时玩", "玩什么", "喜欢干嘛", "喜欢什么", "打发"),
     ("爱好", "游戏", "拍照", "写诗", "玩")),
    (("熬夜", "晚睡", "睡", "困", "缺觉", "失眠", "睡不着"),
     ("熬夜", "晚睡", "缺觉", "睡不着")),
    (("想她", "想我", "想不想"), ("想", "想她", "说想")),
)


def _expand_query(text: str) -> str:
    t = text or ""
    if not t.lstrip().startswith(("我", "咱")):
        return t
    extra = []
    for cues, words in _RECALL_HINTS:
        if any(c in t for c in cues):
            extra.extend(words)
    return t + (" " + " ".join(dict.fromkeys(extra)) if extra else "")


def retrieve(text: str, stage: int = 0, limit: int = 3, session_id: str = "default", owner_id: str = ""):
    """种子事实全局共享；他的事实按 owner 跨会话共享；被 supersede 的旧值不再进提示词。"""
    db = _db()
    match = _expand_query(text)
    rows = db.execute("""
        SELECT e.id,e.kind,e.name,e.summary,e.detail,e.priority,e.updated,COUNT(*) AS hits
        FROM entities e JOIN triggers t ON t.entity_id=e.id
        WHERE e.stage<=? AND (e.kind<>'his_fact' OR e.owner_id=?)
          AND COALESCE(e.fact_status,'current') <> 'superseded'
          AND ? LIKE '%'||t.keyword||'%'
        GROUP BY e.id ORDER BY hits DESC, e.priority DESC, COALESCE(e.updated,0) DESC LIMIT ?
    """, (stage, owner_id or owner_of(session_id), match, limit)).fetchall()
    db.close()
    out = [{"id":r[0],"kind":r[1],"name":r[2],"summary":r[3],"detail":r[4],"priority":r[5],"updated":r[6],"hits":r[7]} for r in rows]
    if (text or "").lstrip().startswith("我") and not (text or "").lstrip().startswith("我们"):
        # 用户在说“我…”时，只查他的事实；不要把她的资料当成他的
        out = [x for x in out if x["kind"] == "his_fact"]
    bios = [x for x in out if x["kind"] == "bio"]
    if bios:
        # 具体人生阶段只取一条；同时去掉总览卡，避免两套说法
        keep = bios[:1]
        out = keep + [x for x in out if x["kind"] != "bio" and x["id"] != "background"]
    return out


def add_his_fact(text: str, triggers: list[str] | None = None, source: str = "他说",
                 session_id: str = "default", attr: str = "", supersede: bool = True,
                 owner_id: str = ""):
    """他的事实：关系阶段 >=1 才可被检索；按 owner 跨会话共享；同一属性旧值标记为 superseded。"""
    db = _db()
    fid = f"his-{time.time_ns()}"
    now = time.time()
    owner = owner_id or owner_of(session_id)
    try:
        if attr and supersede:
            db.execute("""UPDATE entities SET fact_status='superseded', superseded_by=?
                          WHERE kind='his_fact' AND owner_id=? AND attr=? AND id<>? AND COALESCE(fact_status,'current')='current'""",
                       (fid, owner, attr, fid))
        db.execute(f"""INSERT INTO entities(id,kind,name,summary,detail,stage,priority,source,confidence,updated,session_id,attr,fact_status,superseded_by,valid_from,owner_id)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (fid, "his_fact", "他", text, "", 1, 6, source, 1.0, now, session_id, attr, "current", "", now, owner))
        for k in dict.fromkeys(triggers or auto_triggers(text)):
            db.execute("INSERT INTO triggers VALUES(?,?)", (fid, k))
        db.commit()
        return fid
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def dedupe_his_facts(session_id: str = "default") -> int:
    """同一个 owner 下文字完全相同的 his_fact 只留最新一条（历史合并重复过）。"""
    owner = owner_of(session_id)
    db = _db()
    removed = 0
    try:
        rows = db.execute(
            "SELECT id,summary,updated FROM entities WHERE kind='his_fact' AND owner_id=? "
            "ORDER BY updated DESC", (owner,)).fetchall()
        seen = set()
        for rid, summary, _ in rows:
            key = re.sub(r"\s+", "", summary or "")
            if not key:
                continue
            if key in seen:
                db.execute("DELETE FROM entities WHERE id=?", (rid,))
                removed += 1
            else:
                seen.add(key)
        db.commit()
    finally:
        db.close()
    return removed


def his_facts(session_id: str = "default", include_superseded: bool = False, owner_id: str = ""):
    db = _db()
    sql = """SELECT id,summary,source,updated,attr,fact_status,superseded_by,session_id FROM entities
             WHERE kind='his_fact' AND owner_id=?"""
    if not include_superseded:
        sql += " AND COALESCE(fact_status,'current')='current'"
    rows = db.execute(sql + " ORDER BY updated DESC", (owner_id or owner_of(session_id),)).fetchall()
    db.close()
    return [{"id":r[0],"summary":r[1],"source":r[2],"updated":r[3],"attr":r[4],"status":r[5],
             "superseded_by":r[6],"session_id":r[7]} for r in rows]


def his_fact_by_attr(session_id: str, attr: str, owner_id: str = ""):
    if not attr: return None
    db = _db()
    row = db.execute("""SELECT id,summary,updated FROM entities
                        WHERE kind='his_fact' AND owner_id=? AND attr=? AND COALESCE(fact_status,'current')='current'
                        ORDER BY updated DESC LIMIT 1""", (owner_id or owner_of(session_id), attr)).fetchone()
    db.close()
    return {"id":row[0],"summary":row[1],"updated":row[2]} if row else None


def delete_his_fact(fid: str, session_id: str = "default", owner_id: str = "") -> bool:
    owner = owner_id or owner_of(session_id)
    db = _db()
    try:
        row = db.execute("SELECT attr,fact_status FROM entities WHERE id=? AND kind='his_fact' AND owner_id=?", (fid, owner)).fetchone()
        if not row:
            return False
        db.execute("DELETE FROM entities WHERE id=?", (fid,))
        db.execute("DELETE FROM triggers WHERE entity_id=?", (fid,))
        db.execute("UPDATE entities SET superseded_by='' WHERE superseded_by=?", (fid,))
        if row["attr"] and row["fact_status"] == "current":
            prev = db.execute("""SELECT id FROM entities WHERE kind='his_fact' AND owner_id=? AND attr=?
                                 AND fact_status='superseded' ORDER BY updated DESC LIMIT 1""",
                              (owner, row["attr"])).fetchone()
            if prev:
                db.execute("UPDATE entities SET fact_status='current', superseded_by='' WHERE id=?", (prev["id"],))
        db.commit()
        return True
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def add_event(summary: str, kind: str = "日常", static: bool = False, people: str = "",
              choice: str = "", outcome: str = "", impact: str = "", appraisal: str = "",
              need: str = "", stance: str = "", disclosure: int = 0, source: str = "他说",
              confidence: float = 1.0, expires: float = 0, at: float | None = None, session_id: str = "default"):
    """事件：静态事件长期保留，动态事件按 expires 过期；按 session 隔离。"""
    db = _db(); eid = f"ev-{time.time_ns()}"
    db.execute("INSERT INTO events(id,at,kind,static,people,summary,choice,outcome,impact,appraisal,need,stance,disclosure,source,confidence,expires,session_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (eid, float(at or time.time()), kind, 1 if static else 0, people, summary, choice, outcome, impact, appraisal, need, stance, disclosure, source, confidence, expires, session_id))
    db.commit(); db.close(); return eid


def delete_event(eid: str):
    db = _db(); db.execute("DELETE FROM events WHERE id=?", (eid,)); db.commit(); db.close()


def forget_events(session_id: str = "default", now: float | None = None) -> int:
    """真正删除该忘的事件（should_forget）；静态事件不删；过期事件也清掉。"""
    from domain.forgetting import should_forget
    db = _db(); now = time.time() if now is None else float(now)
    rows = db.execute("SELECT id,at,refs,static,expires FROM events WHERE session_id=?", (session_id,)).fetchall()
    gone = 0
    for r in rows:
        if r[3]:
            continue
        age_days = max(0.0, (now - float(r[1] or now)) / 86400)
        if should_forget(age_days, int(r[2] or 0)) or (r[4] and float(r[4]) < now):
            db.execute("DELETE FROM events WHERE id=?", (r[0],)); gone += 1
    db.commit(); db.close()
    return gone


def forget_day(session_id: str, day: str) -> dict:
    """删除某一天的消息与事件（删除权；事实/作品/日记不自动删，另行处理）。"""
    d = datetime.date.fromisoformat(day)
    start = datetime.datetime.combine(d, datetime.time.min).timestamp(); end = start + 86400
    db = _db()
    try:
        m = db.execute("DELETE FROM messages WHERE session_id=? AND at>=? AND at<?", (session_id, start, end)).rowcount
        e = db.execute("DELETE FROM events WHERE session_id=? AND at>=? AND at<?", (session_id, start, end)).rowcount
        db.commit()
        return {"messages": m, "events": e, "day": day, "session_id": session_id}
    finally:
        db.close()


def recent_events(limit: int = 5, include_static: bool = True, session_id: str = "default",
                  now: float | None = None):
    """now 由调用方钉住：一轮里 prompt/foundation/review 会各查一次事件，
    各自取 time.time() 的话，一条 expires 到点的动态事件可能在同一轮的两次查询之间消失
    ——她刚说完昨晚的梦，下一句就否认。传同一个 now 就不会。"""
    from domain.forgetting import should_archive
    db = _db(); now = time.time() if now is None else float(now)
    rows = db.execute("""SELECT id,at,kind,static,summary,people,choice,outcome,impact,appraisal,need,stance,disclosure,source,refs
        FROM events WHERE session_id=? AND (expires=0 OR expires>?) AND (? OR static=0)
        ORDER BY at DESC LIMIT ?""", (session_id, now, 1 if include_static else 0, max(limit * 2, limit))).fetchall()
    db.close()
    out = []
    for r in rows:
        static = bool(r[3])
        age_days = max(0.0, (now - float(r[1] or now)) / 86400)
        reviews = int(r[14] or 0)
        if not static and os.environ.get("XIAOMAN_FORGET", "1") not in ("0", "false", "no") and should_archive(age_days, reviews):
            continue
        out.append({"id": r[0], "at": r[1], "kind": r[2], "static": r[3], "summary": r[4],
                    "people": r[5], "choice": r[6], "outcome": r[7], "impact": r[8],
                    "appraisal": r[9], "need": r[10], "stance": r[11], "disclosure": r[12],
                    "source": r[13], "refs": r[14]})
        if len(out) >= limit:
            break
    return out


def bump_event_refs(event_ids) -> int:
    ids = [x for x in (event_ids or []) if x]
    if not ids:
        return 0
    db = _db()
    try:
        cur = db.execute("UPDATE events SET refs=COALESCE(refs,0)+1 WHERE id IN (%s)" %
                         ",".join("?" * len(ids)), ids)
        db.commit()
        return cur.rowcount
    finally:
        db.close()


def maybe_close_threads(his: str, session_id: str = "default") -> int:
    """他说"弄完了/交了/去过了"时，把对得上的"没说完的事"关掉。"""
    t = his or ""
    if not any(w in t for w in ("弄完", "交完", "交了", "做完", "写完", "画完", "去过", "搞定", "结束了", "解决了")):
        return 0
    rows = open_threads(session_id, limit=10)
    closed = 0
    for r in rows:
        text = re.sub(r"\s+", "", r.get("text") or "")
        if text and any(ch in re.sub(r"\s+", "", t) for ch in (text[:2], text[-2:])) and len(set(text) & set(t)) >= 2:
            closed += 1 if close_thread(r["id"], session_id) else 0
    return closed


def record_incident(session_id: str, kind: str, severity: int = 1, summary: str = "",
                    request_id: str = "", at: float | None = None) -> str:
    """关系/安全事件；同一 request_id + kind 只记一次。"""
    now = _ts(at)
    iid = f"inc-{session_id}-{request_id}-{kind}" if request_id else f"inc-{uuid.uuid4().hex[:16]}"
    db = _db()
    try:
        db.execute("INSERT OR IGNORE INTO incidents(id,session_id,kind,severity,summary,at,request_id) VALUES(?,?,?,?,?,?,?)",
                   (iid, session_id, kind, int(severity), (summary or "")[:80], now, request_id or ""))
        db.commit()
        return iid
    finally:
        db.close()


def incident_stats(session_id: str = "default", days: float = 30, now=None) -> dict:
    now = _ts(now); start = now - days * 86400
    db = _db()
    rows = db.execute("SELECT severity,at FROM incidents WHERE session_id=? AND at>=?", (session_id, start)).fetchall()
    db.close()
    last = max((r["at"] for r in rows), default=0.0)
    decay = 0.0
    if rows:
        decay = max(0.0, min(1.0, 1.0 - (now - last) / (days * 86400)))
    return {"total": len(rows),
            "severe": sum(1 for r in rows if int(r["severity"]) >= 2),
            "boundary": sum(1 for r in rows if int(r["severity"]) < 2),
            "decay": round(decay, 3),
            "days_since_last": round((now - last) / 86400, 2) if rows else days,
            "window_days": days}


def open_thread(session_id: str = "default", text: str = "", kind: str = "topic",
                due_at: float = 0) -> str:
    """记一条"还没说完的事"：同一个会话里文字相同的 open 线程不重复建，只更新 refs。"""
    text = (text or "").strip()
    if not text:
        return ""
    db = _db(); now = time.time()
    try:
        key = re.sub(r"\s+", "", text)
        for rid, t in db.execute("SELECT id,text FROM threads WHERE session_id=? AND status='open'",
                                 (session_id,)).fetchall():
            if re.sub(r"\s+", "", t or "") == key:
                db.execute("UPDATE threads SET refs=refs+1, updated_at=? WHERE id=?", (now, rid))
                db.commit()
                return rid
        tid = f"th-{time.time_ns()}"
        db.execute("INSERT INTO threads(id,session_id,kind,text,status,created_at,updated_at,due_at,refs) "
                   "VALUES(?,?,?,?, 'open', ?,?,?,0)",
                   (tid, session_id, kind or "topic", text[:200], now, now, float(due_at or 0)))
        db.commit()
        return tid
    finally:
        db.close()


def open_threads(session_id: str = "default", limit: int = 5) -> list[dict]:
    db = _db()
    try:
        rows = db.execute("SELECT id,kind,text,created_at,updated_at,due_at,refs,last_injected_at "
                          "FROM threads WHERE session_id=? AND status='open' ORDER BY updated_at DESC LIMIT ?",
                          (session_id, limit)).fetchall()
        return [{"id": r[0], "kind": r[1], "text": r[2], "created_at": r[3],
                 "updated_at": r[4], "due_at": r[5], "refs": r[6], "last_injected_at": r[7]} for r in rows]
    finally:
        db.close()


def close_thread(tid: str, session_id: str = "default", status: str = "done") -> bool:
    db = _db()
    try:
        cur = db.execute("UPDATE threads SET status=?, updated_at=? WHERE id=? AND session_id=?",
                         (status, time.time(), tid, session_id))
        db.commit()
        return cur.rowcount > 0
    finally:
        db.close()


def prune_threads(session_id: str = "default", days: int = 14, hours: float | None = None) -> int:
    """太久没提的线程自动归档，避免"[没说完的事]"越堆越多；夜间按小时（默认 6h）清。"""
    db = _db(); cutoff = time.time() - (hours * 3600 if hours is not None else days * 86400)
    try:
        cur = db.execute("UPDATE threads SET status='stale', updated_at=? "
                         "WHERE session_id=? AND status='open' AND updated_at<?", (time.time(), session_id, cutoff))
        db.commit()
        return cur.rowcount
    finally:
        db.close()


def thread_context(text: str, session_id: str = "default", limit: int = 3, mark: bool = True,
                   cooldown_hours: float = 6) -> list[dict]:
    """按重叠 + 新鲜度挑几条；同一线程冷却内不重复注入（避免每轮念叨）。"""
    rows = open_threads(session_id, limit=12)
    if not rows:
        return []
    t = set((text or ""))
    scored = []
    now = time.time()
    try:
        max_age_h = float(__import__("os").environ.get("XIAOMAN_THREAD_MAX_AGE_H", "6"))
    except ValueError:
        max_age_h = 6.0
    for r in rows:
        # 6 小时冷却只是“别重复提”；超过最大年龄的旧话题直接不再注入
        if max_age_h > 0 and now - float(r.get("updated_at") or 0) > max_age_h * 3600:
            continue
        last = float(r.get("last_injected_at") or 0)
        if last and now - last < cooldown_hours * 3600:
            continue
        overlap = len(t & set(r["text"] or ""))
        due = float(r.get("due_at") or 0)
        fresh = 1.0 / (1.0 + max(0.0, (time.time() - float(r["updated_at"] or 0)) / 86400 / 7))
        due_soon = bool(due and 0 < due - time.time() < 86400)
        if overlap == 0 and not due_soon:
            continue                       # 没关系也不到期，不硬塞进上下文
        scored.append((overlap * 1.0 + fresh, r))
    scored.sort(key=lambda x: x[0], reverse=True)
    picked = [r for _, r in scored[:limit]]
    if mark and picked:
        try:
            db = _db()
            db.executemany("UPDATE threads SET last_injected_at=? WHERE id=? AND session_id=?",
                           [(now, r["id"], session_id) for r in picked])
            db.commit(); db.close()
        except Exception:
            pass
    return picked


def add_message(session_id: str, role: str, content: str, meta: str = "", request_id: str = "",
                delivery: str = "") -> bool:
    db = _db()
    try:
        cur = db.execute("INSERT OR IGNORE INTO messages(session_id,role,content,at,meta,request_id,delivery) VALUES(?,?,?,?,?,?,?)"
                         if request_id else "INSERT INTO messages(session_id,role,content,at,meta,request_id,delivery) VALUES(?,?,?,?,?,?,?)",
                         (session_id, role, content, time.time(), meta, request_id, delivery))
        db.commit()
        return cur.rowcount > 0
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def add_message_pair(session_id: str, user_text: str, assistant_text: str,
                     meta: str = "", request_id: str = "", delivery: str = "") -> bool:
    """一问一答在同一个事务里写入；request_id 相同不会重复追加。delivery 由通道层回填。"""
    db = _db(); now = time.time()
    try:
        if request_id:
            db.execute("INSERT OR IGNORE INTO messages(session_id,role,content,at,meta,request_id,delivery) VALUES(?,'user',?,?,?,?,?)",
                       (session_id, user_text, now, meta, request_id, ""))
            cur = db.execute("INSERT OR IGNORE INTO messages(session_id,role,content,at,meta,request_id,delivery) VALUES(?,'assistant',?,?,?,?,?)",
                             (session_id, assistant_text, now, meta, request_id, delivery))
        else:
            db.execute("INSERT INTO messages(session_id,role,content,at,meta,request_id,delivery) VALUES(?,?,?,?,?,'','')",
                       (session_id, "user", user_text, now, meta))
            cur = db.execute("INSERT INTO messages(session_id,role,content,at,meta,request_id,delivery) VALUES(?,?,?,?,?,'',?)",
                             (session_id, "assistant", assistant_text, now, meta, delivery))
        db.commit()
        return cur.rowcount > 0
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def set_delivery(session_id: str, request_id: str, ok: bool, note: str = "") -> dict:
    """通道层回报：这句话到底送没送到。没送到就写进状态，下一轮她知道自己没说出口。"""
    db = _db()
    try:
        cur = db.execute("UPDATE messages SET delivery=? WHERE session_id=? AND request_id=? AND role='assistant'",
                         ("sent" if ok else "unsent", session_id, request_id))
        text = ""
        if not ok and request_id:
            row = db.execute("SELECT content FROM messages WHERE session_id=? AND request_id=? AND role='assistant' ORDER BY id DESC LIMIT 1",
                             (session_id, request_id)).fetchone()
            text = (note or (row["content"] if row else "") or "")[:60]
        _update_state(db, {"delivery_note": "" if ok else f"上一句「{text}」他没收到，别当他看见了；可以自然地重说。"},
                      session_id)
        db.commit()
        return {"marked": cur.rowcount, "ok": ok, "note": "" if ok else text}
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def recent_messages(session_id: str = "default", limit: int = 20, with_meta: bool = False):
    db = _db()
    rows = db.execute("SELECT role,content,meta FROM messages WHERE session_id=? ORDER BY id DESC LIMIT ?",
                      (session_id, int(limit))).fetchall()
    db.close()
    if with_meta:
        return [{"role": r[0], "content": r[1], "meta": r[2] or ""} for r in reversed(rows)]
    return [{"role": r[0], "content": r[1]} for r in reversed(rows)]


def recent_proactive(session_id: str = "default", limit: int = 5):
    """最近她主动发出去的消息（request_id=task:*）；只读，用来避免主动消息主题重复。"""
    db = _db()
    try:
        rows = db.execute(
            "SELECT content,at FROM messages WHERE session_id=? AND role='assistant' AND request_id LIKE 'task:%' "
            "ORDER BY id DESC LIMIT ?", (session_id, int(limit))).fetchall()
        return [{"content": r[0], "at": r[1]} for r in reversed(rows)]
    finally:
        db.close()


def message_count(session_id: str = "default") -> int:
    db = _db()
    try:
        return db.execute("SELECT COUNT(*) FROM messages WHERE session_id=?", (session_id,)).fetchone()[0]
    finally:
        db.close()


def last_message_at(session_id: str = "default") -> float:
    """最后一条消息的时间戳；没有就 0。主动开口靠它判断"他是不是刚聊过"。"""
    db = _db()
    try:
        row = db.execute("SELECT at FROM messages WHERE session_id=? ORDER BY id DESC LIMIT 1",
                         (session_id,)).fetchone()
        return float(row[0]) if row else 0.0
    finally:
        db.close()


def archive_messages(session_id: str = "default", keep: int = 200) -> dict:
    """只保留最近 keep 条活跃消息，旧消息搬到归档表，并写状态摘要。"""
    keep = max(0, int(keep))
    db = _db()
    try:
        active = db.execute("SELECT COUNT(*) FROM messages WHERE session_id=?", (session_id,)).fetchone()[0]
        if active <= keep:
            return {"archived": 0, "active": active, "kept": active}
        move = active - keep
        now = time.time()
        db.execute("""INSERT INTO message_archive(id,session_id,role,content,at,meta,request_id,archived_at,delivery)
                      SELECT id,session_id,role,content,at,meta,request_id,?,delivery FROM messages
                      WHERE session_id=? ORDER BY id LIMIT ?""", (now, session_id, move))
        db.execute("""DELETE FROM messages WHERE session_id=? AND id IN
                      (SELECT id FROM messages WHERE session_id=? ORDER BY id LIMIT ?)""",
                   (session_id, session_id, move))
        moved = db.execute("SELECT role,content FROM message_archive WHERE session_id=? AND archived_at=? ORDER BY id", (session_id, now)).fetchall()
        brief = []
        for role, content in moved:
            text = (content or "").replace("\n", " ").strip()[:80]
            if text: brief.append(("他：" if role == "user" else "她：") + text)
        batch_summary = "\n".join(brief)[:600]
        prior = db.execute("SELECT value FROM state WHERE key='messages_archived'" if session_id == "default"
                           else "SELECT value FROM session_state WHERE key='messages_archived' AND session_id=?",
                           () if session_id == "default" else (session_id,)).fetchone()
        total = int((prior["value"] if prior else 0) or 0) + move
        old_summary = db.execute("SELECT value FROM state WHERE key='message_archive_summary'" if session_id == "default"
                                 else "SELECT value FROM session_state WHERE key='message_archive_summary' AND session_id=?",
                                 () if session_id == "default" else (session_id,)).fetchone()
        old = (old_summary[0] if old_summary else "") or ""
        summary = (old + ("\n" if old else "") + batch_summary)[-1200:]
        _update_state(db, {"messages_archived": str(total),
                           "message_archive_summary": summary,
                           "last_archive_at": str(now)}, session_id)
        db.commit()
        return {"archived": move, "active": keep, "kept": keep, "total_archived": total}
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def clear_messages(session_id: str = "default"):
    db = _db(); db.execute("DELETE FROM messages WHERE session_id=?", (session_id,)); db.commit(); db.close()


def acquire_turn(session_id: str, request_id: str, his: str, wait: float = 90,
                 stale: float = 180, poll: float = 0.05):
    """返回 ('start', None) / ('complete', rec) / ('running', None)。无 request_id 永远可开始。"""
    if not request_id:
        return "start", None
    end = time.time() + wait
    while True:
        outcome, rec = _try_acquire_turn(session_id, request_id, his, stale)
        if outcome != "running":
            return outcome, rec
        if time.time() >= end:
            return "running", None
        time.sleep(poll)


def _try_acquire_turn(session_id: str, request_id: str, his: str, stale: float):
    db = _db(); now = time.time()
    try:
        row = db.execute("SELECT status,rec,updated_at FROM turns WHERE session_id=? AND request_id=?",
                         (session_id, request_id)).fetchone()
        if row:
            if row["status"] == "complete":
                rec = row["rec"]
                return "complete", (json.loads(rec) if rec else None)
            if row["status"] == "running" and now - row["updated_at"] < stale:
                return "running", None
            cur = db.execute("""UPDATE turns SET status='running', his=?, rec='', error='', created_at=?, updated_at=?
                                WHERE session_id=? AND request_id=? AND (status!='running' OR updated_at<?)""",
                             (his, now, now, session_id, request_id, now - stale))
        else:
            cur = db.execute("INSERT INTO turns(session_id,request_id,his,status,rec,error,created_at,updated_at) VALUES(?,?,?,'running','','',?,?)",
                             (session_id, request_id, his, now, now))
        db.commit()
        return ("start", None) if cur.rowcount else ("running", None)
    except sqlite3.IntegrityError:
        # 并发重复 request_id：另一个线程刚插入，交给 acquire_turn 继续等它完成
        db.rollback()
        return "running", None
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def complete_turn(session_id: str, request_id: str, rec: dict) -> bool:
    if not request_id: return False
    db = _db()
    try:
        cur = db.execute("UPDATE turns SET status='complete', rec=?, error='', updated_at=? WHERE session_id=? AND request_id=?",
                         (json.dumps(rec, ensure_ascii=False), time.time(), session_id, request_id))
        db.commit()
        return cur.rowcount > 0
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def fail_turn(session_id: str, request_id: str, error: str) -> bool:
    if not request_id: return False
    db = _db()
    try:
        cur = db.execute("UPDATE turns SET status='failed', error=?, updated_at=? WHERE session_id=? AND request_id=?",
                         ((error or "")[:200], time.time(), session_id, request_id))
        db.commit()
        return cur.rowcount > 0
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def turn_result(session_id: str, request_id: str):
    if not request_id: return None
    db = _db()
    row = db.execute("SELECT status,rec,error FROM turns WHERE session_id=? AND request_id=?",
                     (session_id, request_id)).fetchone()
    db.close()
    if not row: return None
    rec = None
    if row["status"] == "complete" and row["rec"]:
        rec = json.loads(row["rec"])
    return {"status": row["status"], "rec": rec, "error": row["error"]}


def claim_effect(session_id: str, request_id: str, effect: str) -> bool:
    """副作用账本：关系/记忆/回访等每个 request_id 只执行一次；无 request_id 时不拦。"""
    if not request_id: return True
    db = _db()
    try:
        cur = db.execute("INSERT OR IGNORE INTO turn_effects(session_id,request_id,effect,created_at) VALUES(?,?,?,?)",
                         (session_id, request_id, effect, time.time()))
        db.commit()
        return cur.rowcount > 0
    finally:
        db.close()


if __name__ == "__main__":
    build()
    for q in ["年糕呢", "今天有课吗", "你住哪", "我们怎么认识的"]:
        print(q, "→", retrieve(q))
    print("state", get_state())

def replace_assistant_message(session_id: str, request_id: str, content: str, meta_add: dict | None = None) -> int:
    """把某轮 assistant 消息的正文替换成实际发出的那句（canary：用户看到 V4，历史也应是 V4）；meta 打标。"""
    import json as _json
    db = _db()
    try:
        row = db.execute("SELECT id,meta FROM messages WHERE session_id=? AND request_id=? AND role='assistant' ORDER BY id DESC LIMIT 1",
                         (session_id, request_id)).fetchone()
        if not row:
            return 0
        meta = {}
        try:
            meta = _json.loads(row["meta"] or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except Exception:
            meta = {}
        if meta_add:
            meta.update(meta_add)
        cur = db.execute("UPDATE messages SET content=?, meta=? WHERE id=?", (content, _json.dumps(meta, ensure_ascii=False), row["id"]))
        db.commit()
        return cur.rowcount
    except Exception:
        db.rollback(); raise
    finally:
        db.close()
