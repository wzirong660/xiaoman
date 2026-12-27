#!/usr/bin/env python3
"""恢复演练：拿最新备份快照，在临时目录恢复并验证（不碰正式库）。

用法：
    python scripts/restore_drill.py           # 自动找 ~/Desktop/小满/04-备份/auto 最新快照
    python scripts/restore_drill.py --file x.db
    python scripts/restore_drill.py --json
验收：quick_check=ok、关键表在、消息/事实数可读、ensure_schema 能打开。
"""
from __future__ import annotations
import argparse
import json
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
BACKUP = Path.home() / "Desktop/小满/04-备份/auto"
TABLES = ("messages", "entities", "events", "threads", "tasks", "incidents")


def latest() -> Path | None:
    files = sorted(BACKUP.glob("lore-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None


def drill(src: Path, keep: bool = False) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="xiaoman-restore-"))
    dst = tmp / "restored.db"
    shutil.copy2(src, dst)
    out = {"file": str(src), "size_kb": round(src.stat().st_size / 1024), "tmp": str(tmp)}
    conn = sqlite3.connect(str(dst))
    try:
        out["quick_check"] = conn.execute("PRAGMA quick_check").fetchone()[0]
        out["tables"] = {}
        for t in TABLES:
            try:
                out["tables"][t] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            except sqlite3.Error:
                out["tables"][t] = None
        from infrastructure.db import ensure_schema, schema_version
        ensure_schema(conn)
        out["schema_version"] = schema_version(conn)
        out["ok"] = out["quick_check"] == "ok" and all(v is not None for v in out["tables"].values())
    finally:
        conn.close()
    if not keep:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    src = Path(a.file) if a.file else latest()
    if not src or not src.exists():
        print("❌ 没有可用的 DB 快照", file=sys.stderr)
        return 1
    r = drill(src, a.keep)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        print(f"快照  {r['file']}（{r['size_kb']} KB，{time.strftime('%m-%d %H:%M', time.localtime(src.stat().st_mtime))}）")
        print(f"检查  quick_check={r['quick_check']} · schema_version={r.get('schema_version')}")
        for t, n in r["tables"].items():
            print(f"      {t:<12} {n}")
        print("✅ 恢复演练通过" if r["ok"] else "❌ 恢复演练失败")
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
