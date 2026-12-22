#!/usr/bin/env python3
"""在空库里重放导出的记忆，验证"她的记忆搬得走"。

用法：python scripts/replay_memory.py --src ~/Desktop/小满/记忆导出/20261210 --db /tmp/new.db
"""
from __future__ import annotations
import argparse
import json
import sqlite3
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))


def replay(src: Path, db: Path) -> dict:
    manifest = json.loads((src / "manifest.json").read_text(encoding="utf-8"))
    if db.exists():
        db.unlink()
    from infrastructure.db import ensure_schema
    conn = sqlite3.connect(str(db))
    try:
        ensure_schema(conn)
        for table, info in manifest.get("tables", {}).items():
            p = src / f"{table}.jsonl"
            if not p.exists():
                continue
            rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
            if not rows:
                continue
            cols = list(rows[0].keys())
            q = f"INSERT OR REPLACE INTO {table}(" + ",".join(cols) + ") VALUES(" + \
                ",".join("?" * len(cols)) + ")"
            conn.executemany(q, [tuple(r.get(c) for c in cols) for r in rows])
            conn.commit()
        out = {"quick_check": conn.execute("PRAGMA quick_check").fetchone()[0], "tables": {}}
        for table in manifest.get("tables", {}):
            try:
                out["tables"][table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except sqlite3.Error:
                out["tables"][table] = None
        return out
    finally:
        conn.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = replay(Path(a.src), Path(a.db))
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        print("quick_check:", r["quick_check"])
        for t, n in r["tables"].items():
            print(f"  {t:<14} {n}")
    ok = r["quick_check"] == "ok" and all(v is not None for v in r["tables"].values())
    print("✅ 记忆可重放" if ok else "❌ 重放失败")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
