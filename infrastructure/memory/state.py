"""状态与会话：state / session_state 读写、owner 归属、会话列表和清理。

从 infrastructure/sqlite_memory.py 拆出的第一刀（docs/77）。
连接与建库仍归 facade：这里不在顶层 import sqlite_memory；调用时通过 `_facade()._db()`
取当前连接。这样既避免循环 import，也保证 tests/_tmpdb 改 `sqlite_memory.DB` 切库继续生效。
"""
from __future__ import annotations
import datetime, os, threading, time
from collections import defaultdict
from infrastructure.db import adopt_owner_profile

STATE_DEFAULTS = {"relationship_stage": "0", "mood": "平常", "location": "武昌昙华林", "activity": "普通的一天", "presence": "线上，不同城",
                  "message_count": "0", "deep_talks": "0", "stage_mode": "auto", "relationship_bg": "",
                  "disclosure": "0", "responsiveness": "0", "repair": "0", "investment": "0", "boundary": "1",
                  "familiarity": "0.18", "trust": "0.20", "boundary_cap": "", "incident_cap": "", "incident_penalty": "0",
                  "messages_archived": "0", "message_archive_summary": "", "last_archive_at": "0",
                  "delivery_note": "", "birthday": "2005-09-12"}
_locks = defaultdict(threading.Lock)


def _facade():
    """延迟取 facade 模块：sqlite_memory 要在顶层 import 本模块做 re-export，顶层反向 import 会成环。"""
    import infrastructure.sqlite_memory as memory
    return memory


def owner_of(session_id: str = "default") -> str:
    """他是跨会话的一个人：资料归 owner，不归某个通道会话。"""
    return os.environ.get("XIAOMAN_OWNER_ID", "him").strip() or "him"


def session_lock(session_id: str):
    return _locks[session_id]


def _ts(now=None) -> float:
    if isinstance(now, datetime.datetime): return now.timestamp()
    return float(now or time.time())


def _ensure_session(db, session_id: str):
    if session_id == "default":
        return
    n = db.execute("SELECT COUNT(*) FROM session_state WHERE session_id=?", (session_id,)).fetchone()[0]
    if n == 0:
        now = time.time()
        for k, v in STATE_DEFAULTS.items():
            db.execute("INSERT OR IGNORE INTO session_state(session_id,key,value,updated) VALUES(?,?,?,?)",
                       (session_id, k, v, now))
        db.execute("INSERT OR IGNORE INTO session_state(session_id,key,value,updated) VALUES(?,?,?,?)",
                   (session_id, "first_seen", str(now), now))
        db.commit()


def get_state(session_id: str = "default") -> dict:
    db = _facade()._db()
    try:
        _ensure_session(db, session_id)
        if session_id == "default":
            rows = db.execute("SELECT key,value FROM state").fetchall()
        else:
            rows = db.execute("SELECT key,value FROM session_state WHERE session_id=?", (session_id,)).fetchall()
        return {k: v for k, v in rows}
    finally:
        db.close()


def set_state(key: str, value: str, session_id: str = "default"):
    update_state({key: value}, session_id)


def _update_state(db, items: dict, session_id: str = "default"):
    _ensure_session(db, session_id)
    now = time.time()
    for key, value in items.items():
        if session_id == "default":
            db.execute("INSERT INTO state VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated",
                       (key, str(value), now))
        else:
            db.execute("INSERT INTO session_state(session_id,key,value,updated) VALUES(?,?,?,?) ON CONFLICT(session_id,key) DO UPDATE SET value=excluded.value, updated=excluded.updated",
                       (session_id, key, str(value), now))


def update_state(items: dict, session_id: str = "default"):
    """多个 key 在同一个事务里写入；default 用 state，其他会话用 session_state。"""
    db = _facade()._db()
    try:
        _update_state(db, items, session_id)
        db.commit()
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def sessions() -> list[dict]:
    """列出所有非 default 会话：条数、最后活动时间。"""
    db = _facade()._db()
    try:
        rows = db.execute("""SELECT session_id, COUNT(*), MAX(updated),
                MAX(CASE WHEN key='message_count' THEN CAST(value AS INT) ELSE 0 END),
                MAX(CASE WHEN key='relationship_stage' THEN CAST(value AS INT) ELSE 0 END)
                FROM session_state GROUP BY session_id ORDER BY MAX(updated) DESC""").fetchall()
        return [{"session_id": r[0], "keys": r[1], "updated": r[2], "messages": r[3], "stage": r[4]} for r in rows]
    finally:
        db.close()


def drop_session(session_id: str):
    """删掉一个会话的全部数据；default 不能删。他的资料是跨会话的，不在这里删。"""
    if session_id == "default":
        raise ValueError("default 会话不能删")
    db = _facade()._db()
    try:
        for table in ("session_state", "events", "messages", "message_archive", "tasks",
                      "turns", "turn_effects", "incidents"):
            db.execute(f"DELETE FROM {table} WHERE session_id=?", (session_id,))
        db.execute("DELETE FROM triggers WHERE entity_id NOT IN (SELECT id FROM entities)")
        db.commit()
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def drop_owner_profile(owner_id: str = "") -> int:
    """显式删掉他的全部资料（跨会话）。只在真的要清人时用。"""
    owner = owner_id or owner_of()
    db = _facade()._db()
    try:
        cur = db.execute("DELETE FROM entities WHERE kind='his_fact' AND owner_id=?", (owner,))
        db.execute("DELETE FROM triggers WHERE entity_id NOT IN (SELECT id FROM entities)")
        db.commit()
        return cur.rowcount
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def merge_owner_profile(owner_id: str = "") -> int:
    """把遗留的按会话存的他的资料收进 canonical owner（幂等，不删数据）。"""
    db = _facade()._db()
    try:
        return adopt_owner_profile(db, owner_id or owner_of())
    finally:
        db.close()
