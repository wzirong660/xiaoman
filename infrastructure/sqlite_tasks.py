"""后台任务：到点回访/提醒。只存任务，不自己发消息；调用方必须显式 ack。"""
from __future__ import annotations
import datetime, json, time, uuid
from infrastructure.db import connect, ensure_schema
from infrastructure import sqlite_memory as memory

MAX_ATTEMPTS = 5
DEFAULT_LEASE = 120.0
RETRY_DELAY = 300.0


def _db():
    if not memory.DB.exists(): memory.build()
    conn = connect(memory.DB); ensure_schema(conn); return conn


def _ts(now=None) -> float:
    return memory._ts(now)


def add_task(session_id: str, kind: str, due_at: float | datetime.datetime, payload: dict, created_at: float | None = None) -> str:
    db = _db()
    try:
        tid = f"task-{uuid.uuid4().hex[:12]}"
        due = _ts(due_at)
        db.execute("""INSERT INTO tasks(id,session_id,kind,due_at,status,payload,created_at,done_at,attempts,claimed_at,lease_until,last_error)
                      VALUES(?,?,?,?, 'pending', ?,?,NULL,0,0,0,'')""",
                   (tid, session_id, kind, due, json.dumps(payload or {}, ensure_ascii=False), created_at if created_at is not None else time.time()))
        db.commit(); return tid
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def _row_to_task(row, extra=None):
    out = {"id": row["id"], "kind": row["kind"], "due_at": row["due_at"],
           "payload": json.loads(row["payload"] or "{}"), "attempts": row["attempts"],
           "lease_until": row["lease_until"]}
    if extra: out.update(extra)
    return out


def pending_tasks(session_id: str, kind: str | None = None):
    db = _db()
    try:
        q = "SELECT * FROM tasks WHERE session_id=? AND status='pending'"
        args = [session_id]
        if kind:
            q += " AND kind=?"; args.append(kind)
        rows = db.execute(q, args).fetchall()
        return [_row_to_task(r) for r in rows]
    finally:
        db.close()


def get_task(tid: str, session_id: str):
    db = _db()
    row = db.execute("SELECT id,kind,due_at,payload,status,attempts,lease_until FROM tasks WHERE id=? AND session_id=?",
                     (tid, session_id)).fetchone()
    db.close()
    if not row: return None
    out = _row_to_task(row)
    out["status"] = row["status"]
    return out


def due_tasks(session_id: str, now: float | datetime.datetime | None = None):
    """兼容接口：只看待投递任务；真正投递请用 claim_due + ack_task。"""
    db = _db(); now = _ts(now)
    try:
        rows = db.execute("""SELECT id,kind,due_at,payload,attempts,lease_until FROM tasks
                             WHERE session_id=? AND status='pending' AND due_at<=? ORDER BY due_at LIMIT 5""",
                          (session_id, now)).fetchall()
        return [_row_to_task(r) for r in rows]
    finally:
        db.close()


def claim_due(session_id: str, now: float | datetime.datetime | None = None, limit: int = 5,
              lease: float = DEFAULT_LEASE):
    """原子领取到期任务；同一任务同时只能被一个调用方持有。"""
    db = _db(); now = _ts(now); lease_until = now + max(1.0, float(lease))
    claimed = []
    try:
        rows = db.execute("""SELECT id,kind,due_at,payload,attempts,lease_until FROM tasks
                             WHERE session_id=? AND status IN('pending','claimed') AND due_at<=?
                               AND (status='pending' OR lease_until<=?)
                             ORDER BY due_at LIMIT ?""",
                          (session_id, now, now, max(1, int(limit)) * 3)).fetchall()
        for row in rows:
            if len(claimed) >= max(1, int(limit)): break
            if int(row["attempts"]) >= MAX_ATTEMPTS:
                db.execute("UPDATE tasks SET status='failed', lease_until=0, last_error='too_many_attempts' WHERE id=? AND session_id=? AND status IN('pending','claimed')",
                           (row["id"], session_id))
                continue
            cur = db.execute("""UPDATE tasks SET status='claimed', attempts=attempts+1, claimed_at=?, lease_until=?
                                WHERE id=? AND session_id=? AND (status='pending' OR (status='claimed' AND lease_until<=?))""",
                             (now, lease_until, row["id"], session_id, now))
            if cur.rowcount:
                claimed.append(_row_to_task(row, {"lease_until": lease_until, "attempts": int(row["attempts"]) + 1}))
        db.commit()
        return claimed
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def complete_task(tid: str, session_id: str) -> bool:
    db = _db()
    try:
        cur = db.execute("UPDATE tasks SET status='done', done_at=?, lease_until=0 WHERE id=? AND session_id=? AND status IN('pending','claimed')",
                         (time.time(), tid, session_id))
        db.commit(); return cur.rowcount > 0
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def ack_task(tid: str, session_id: str, text: str | None = None, role: str = "assistant",
             ok: bool = True, error: str = "", retry_delay: float = RETRY_DELAY,
             now: float | datetime.datetime | None = None) -> bool:
    """确认投递结果。成功时可把回访文本幂等写入 messages；失败时重新排期。"""
    db = _db(); now = _ts(now)
    try:
        row = db.execute("SELECT attempts,due_at FROM tasks WHERE id=? AND session_id=? AND status IN('pending','claimed')",
                         (tid, session_id)).fetchone()
        if not row:
            return False
        if ok:
            db.execute("UPDATE tasks SET status='done', done_at=?, lease_until=0, last_error='' WHERE id=? AND session_id=?",
                       (now, tid, session_id))
            if text:
                db.execute("INSERT OR IGNORE INTO messages(session_id,role,content,at,meta,request_id) VALUES(?,?,?,?,?,?)",
                           (session_id, role, text, now, json.dumps({"task_id": tid}, ensure_ascii=False), f"task:{tid}"))
        elif int(row["attempts"]) >= MAX_ATTEMPTS:
            db.execute("UPDATE tasks SET status='failed', lease_until=0, last_error=? WHERE id=? AND session_id=?",
                       ((error or "ack_failed")[:200], tid, session_id))
        else:
            db.execute("UPDATE tasks SET status='pending', lease_until=0, last_error=?, due_at=? WHERE id=? AND session_id=?",
                       ((error or "ack_failed")[:200], max(float(row["due_at"]), now + max(0.0, float(retry_delay))), tid, session_id))
        db.commit()
        return True
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def count_today(session_id: str, kind: str, day: str) -> int:
    """今天这个类型建过几次（主动开口用它做"一天最多 N 次"）。"""
    import datetime
    db = _db()
    try:
        start = datetime.datetime.fromisoformat(day + "T00:00:00").timestamp()
        r = db.execute("SELECT COUNT(*) FROM tasks WHERE session_id=? AND kind=? AND status!='cancelled' "
                       "AND created_at>=? AND created_at<?", (session_id, kind, start, start + 86400)).fetchone()
        return int(r[0] or 0)
    finally:
        db.close()


def kind_today(session_id: str, kind: str, day: str) -> bool:
    """今天有没有过这个类型的任务（主动开口用它做"一天最多一次"）。"""
    import datetime
    db = _db()
    try:
        start=datetime.datetime.fromisoformat(day+"T00:00:00").timestamp(); end=start+86400
        return bool(db.execute("SELECT 1 FROM tasks WHERE session_id=? AND kind=? AND status!='cancelled' AND created_at>=? AND created_at<? LIMIT 1",(session_id,kind,start,end)).fetchone())
    finally: db.close()


def care_today(session_id: str, day: str) -> bool:
    return kind_today(session_id, "care", day)


def set_payload(tid: str, session_id: str, payload: dict) -> bool:
    """改任务 payload（主动开口生成好的文本存这儿，重投的时候不重新生成）。"""
    db = _db()
    try:
        cur = db.execute("UPDATE tasks SET payload=? WHERE id=? AND session_id=?",
                         (json.dumps(payload or {}, ensure_ascii=False), tid, session_id))
        db.commit(); return cur.rowcount > 0
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def cancel_task(tid: str, session_id: str) -> bool:
    db = _db()
    try:
        cur = db.execute("UPDATE tasks SET status='cancelled', done_at=?, lease_until=0 WHERE id=? AND session_id=? AND status IN('pending','claimed')",
                         (time.time(), tid, session_id))
        db.commit(); return cur.rowcount > 0
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def release_expired_tasks(session_id: str | None = None, now: float | datetime.datetime | None = None) -> int:
    db = _db(); now = _ts(now)
    try:
        if session_id:
            cur = db.execute("UPDATE tasks SET status='pending', lease_until=0 WHERE status='claimed' AND lease_until<=? AND session_id=?",
                             (now, session_id))
        else:
            cur = db.execute("UPDATE tasks SET status='pending', lease_until=0 WHERE status='claimed' AND lease_until<=?", (now,))
        db.commit(); return cur.rowcount
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def pending_count(session_id: str, now: float | datetime.datetime | None = None) -> int:
    db = _db(); now = _ts(now)
    try:
        return db.execute("SELECT COUNT(*) FROM tasks WHERE session_id=? AND status='pending' AND due_at<=?",
                          (session_id, now)).fetchone()[0]
    finally:
        db.close()
