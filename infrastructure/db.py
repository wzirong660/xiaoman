"""SQLite 访问层：连接参数、模式迁移、WAL、索引统一放这里。"""
import os
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[1] / "lore.db"
SCHEMA_VERSION = 1       # 每次加迁移 +1；库的 user_version 必须等于它

SCHEMA = """
CREATE TABLE IF NOT EXISTS entities(
  id TEXT PRIMARY KEY, kind TEXT, name TEXT, summary TEXT, detail TEXT,
  stage INT, priority INT, source TEXT DEFAULT 'seed', confidence REAL DEFAULT 1.0, updated REAL,
  session_id TEXT NOT NULL DEFAULT 'default',
  attr TEXT NOT NULL DEFAULT '', fact_status TEXT NOT NULL DEFAULT 'current',
  superseded_by TEXT NOT NULL DEFAULT '', valid_from REAL NOT NULL DEFAULT 0,
  owner_id TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS triggers(entity_id TEXT, keyword TEXT);
CREATE TABLE IF NOT EXISTS stages(start TEXT, "end" TEXT, grade TEXT, focus TEXT, mood TEXT);
CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS session_state(session_id TEXT, key TEXT, value TEXT, updated REAL, PRIMARY KEY(session_id,key));
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL DEFAULT 'default',
  role TEXT NOT NULL, content TEXT NOT NULL, at REAL NOT NULL,
  meta TEXT NOT NULL DEFAULT '', request_id TEXT NOT NULL DEFAULT '',
  delivery TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS message_archive(
  id INTEGER PRIMARY KEY, session_id TEXT NOT NULL DEFAULT 'default',
  role TEXT NOT NULL, content TEXT NOT NULL, at REAL NOT NULL,
  meta TEXT NOT NULL DEFAULT '', request_id TEXT NOT NULL DEFAULT '', archived_at REAL NOT NULL,
  delivery TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS tasks(
  id TEXT PRIMARY KEY, session_id TEXT NOT NULL DEFAULT 'default', kind TEXT NOT NULL,
  due_at REAL NOT NULL, status TEXT NOT NULL DEFAULT 'pending', payload TEXT NOT NULL DEFAULT '{}',
  created_at REAL NOT NULL, done_at REAL, attempts INTEGER NOT NULL DEFAULT 0,
  claimed_at REAL NOT NULL DEFAULT 0, lease_until REAL NOT NULL DEFAULT 0,
  last_error TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS turns(
  session_id TEXT NOT NULL, request_id TEXT NOT NULL, his TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'running', rec TEXT NOT NULL DEFAULT '',
  error TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, updated_at REAL NOT NULL,
  PRIMARY KEY(session_id, request_id));
CREATE TABLE IF NOT EXISTS turn_effects(
  session_id TEXT NOT NULL, request_id TEXT NOT NULL, effect TEXT NOT NULL,
  created_at REAL NOT NULL, PRIMARY KEY(session_id, request_id, effect));
CREATE TABLE IF NOT EXISTS incidents(
  id TEXT PRIMARY KEY, session_id TEXT NOT NULL DEFAULT 'default', kind TEXT NOT NULL,
  severity INTEGER NOT NULL DEFAULT 1, summary TEXT NOT NULL DEFAULT '',
  at REAL NOT NULL, request_id TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS threads(
  id TEXT PRIMARY KEY, session_id TEXT NOT NULL DEFAULT 'default',
  kind TEXT NOT NULL DEFAULT 'topic', text TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open', created_at REAL NOT NULL,
  updated_at REAL NOT NULL, due_at REAL NOT NULL DEFAULT 0,
  refs INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_threads_session ON threads(session_id,status);
CREATE TABLE IF NOT EXISTS events(
  id TEXT PRIMARY KEY, at REAL, kind TEXT, static INT DEFAULT 0,
  people TEXT, summary TEXT, choice TEXT, outcome TEXT, impact TEXT,
  appraisal TEXT, need TEXT, stance TEXT, disclosure INT DEFAULT 0,
  source TEXT, confidence REAL DEFAULT 1.0, expires REAL,
  session_id TEXT NOT NULL DEFAULT 'default');
"""

MIGRATIONS = {
    "entities": (("session_id", "TEXT NOT NULL DEFAULT 'default'"), ("attr", "TEXT NOT NULL DEFAULT ''"),
                 ("fact_status", "TEXT NOT NULL DEFAULT 'current'"), ("superseded_by", "TEXT NOT NULL DEFAULT ''"),
                 ("valid_from", "REAL NOT NULL DEFAULT 0"), ("owner_id", "TEXT NOT NULL DEFAULT ''")),
    "events": (("session_id", "TEXT NOT NULL DEFAULT 'default'"), ("appraisal", "TEXT"), ("need", "TEXT"),
               ("stance", "TEXT"), ("disclosure", "INT DEFAULT 0"),
               ("refs", "INT NOT NULL DEFAULT 0")),
    "messages": (("request_id", "TEXT NOT NULL DEFAULT ''"), ("delivery", "TEXT NOT NULL DEFAULT ''")),
    "message_archive": (("delivery", "TEXT NOT NULL DEFAULT ''"),),
    "tasks": (("attempts", "INTEGER NOT NULL DEFAULT 0"), ("claimed_at", "REAL NOT NULL DEFAULT 0"),
              ("lease_until", "REAL NOT NULL DEFAULT 0"), ("last_error", "TEXT NOT NULL DEFAULT ''")),
    "threads": (("last_injected_at", "REAL NOT NULL DEFAULT 0"),),
}

# 他的事实从“按会话隔离”改成“跨会话一份”：老库补 owner_id，并把同一属性的多份副本收敛成最新一条。
ADOPT_OWNER = "him"
_ADOPT_SET_OWNER = "UPDATE entities SET owner_id=? WHERE kind='his_fact' AND owner_id=''"
_ADOPT_DEDUPE = """
UPDATE entities SET fact_status='superseded', superseded_by=(
    SELECT k.id FROM entities k WHERE k.kind='his_fact' AND k.owner_id=entities.owner_id
      AND COALESCE(NULLIF(k.attr,''),'sum:'||k.summary)=COALESCE(NULLIF(entities.attr,''),'sum:'||entities.summary)
      AND k.fact_status='current' AND k.id<>entities.id
    ORDER BY k.updated DESC LIMIT 1)
  WHERE kind='his_fact' AND owner_id<>'' AND fact_status='current'
    AND id NOT IN (SELECT id FROM (
        SELECT id, ROW_NUMBER() OVER (
            PARTITION BY owner_id, COALESCE(NULLIF(attr,''),'sum:'||summary) ORDER BY updated DESC) AS rn
        FROM entities WHERE kind='his_fact' AND owner_id<>'' AND fact_status='current') WHERE rn=1)
"""

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_entities_stage_kind ON entities(stage, kind);
CREATE INDEX IF NOT EXISTS idx_entities_his_current ON entities(session_id, kind, fact_status, attr);
CREATE INDEX IF NOT EXISTS idx_entities_owner ON entities(owner_id, kind, fact_status);
CREATE INDEX IF NOT EXISTS idx_triggers_keyword ON triggers(keyword);
CREATE INDEX IF NOT EXISTS idx_triggers_entity ON triggers(entity_id);
CREATE INDEX IF NOT EXISTS idx_events_at ON events(at);
CREATE INDEX IF NOT EXISTS idx_events_static_expires ON events(static, expires);
CREATE INDEX IF NOT EXISTS idx_state_key ON state(key);
CREATE INDEX IF NOT EXISTS idx_session_state_session ON session_state(session_id);
CREATE INDEX IF NOT EXISTS idx_messages_session_id ON messages(session_id, id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_messages_request_role ON messages(session_id, request_id, role) WHERE request_id <> '';
CREATE INDEX IF NOT EXISTS idx_message_archive_session ON message_archive(session_id, archived_at);
CREATE INDEX IF NOT EXISTS idx_tasks_due ON tasks(session_id, status, due_at, lease_until);
CREATE INDEX IF NOT EXISTS idx_tasks_care_day ON tasks(session_id, kind, created_at);
CREATE INDEX IF NOT EXISTS idx_incidents_session_at ON incidents(session_id, at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_incidents_request_kind ON incidents(session_id, request_id, kind) WHERE request_id <> '';
"""


def connect(path=None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path or DB_PATH), timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        _sync = (os.environ.get("XIAOMAN_SQLITE_SYNC") or "FULL").upper()
        if _sync not in ("OFF", "NORMAL", "FULL", "EXTRA"):
            _sync = "FULL"
        conn.execute(f"PRAGMA synchronous={_sync}")
    except Exception:
        conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def adopt_owner_profile(conn: sqlite3.Connection, owner: str = ADOPT_OWNER) -> int:
    """把他的事实收成跨会话一份：补 owner_id，同一属性只留最新，旧值标 superseded（不删数据）。幂等。"""
    cur = conn.execute(_ADOPT_SET_OWNER, (owner,))
    adopted = cur.rowcount
    conn.execute(_ADOPT_DEDUPE)
    conn.commit()
    return adopted


def _db_path(conn: sqlite3.Connection) -> Path | None:
    for row in conn.execute("PRAGMA database_list"):
        if row[1] == "main" and row[2]:
            return Path(row[2])
    return None


def _backup_before_migrate(conn: sqlite3.Connection):
    """迁移前先复制一份库，失败不阻塞（只记日志）。"""
    src = _db_path(conn)
    if not src or not src.exists():
        return
    try:
        import time
        dst = src.parent / "logs" / "backup" / f"migrate-{time.strftime('%Y%m%d-%H%M%S')}.db"
        dst.parent.mkdir(parents=True, exist_ok=True)
        out = sqlite3.connect(str(dst))
        try:
            with out:
                conn.backup(out)
        finally:
            out.close()
    except Exception:
        pass


def schema_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def migrate(conn: sqlite3.Connection):
    v = schema_version(conn)
    if v > SCHEMA_VERSION:
        raise RuntimeError(f"数据库版本 {v} 高于代码版本 {SCHEMA_VERSION}，拒绝启动；"
                           "要么升级代码，要么换一个匹配的库")
    if v < SCHEMA_VERSION:
        _backup_before_migrate(conn)
    conn.executescript(SCHEMA)
    for table, columns in MIGRATIONS.items():
        existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for column, typ in columns:
            if column not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {typ}")
                if (table, column) == ("entities", "owner_id"):
                    adopt_owner_profile(conn)
    if schema_version(conn) < SCHEMA_VERSION:
        conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    conn.commit()


def ensure_indexes(conn: sqlite3.Connection):
    conn.executescript(INDEXES)
    conn.commit()


def ensure_schema(conn: sqlite3.Connection):
    migrate(conn)
    ensure_indexes(conn)
