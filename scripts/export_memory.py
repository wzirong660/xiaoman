#!/usr/bin/env python3
"""导出"她的记忆"最小可迁移集（封号/换机器用）。

用法：python scripts/export_memory.py --out ~/Desktop/小满/记忆导出/20261210
输出：每个表一个 jsonl + manifest.json（schema_version / 行数 / sha256 / 导出时间）
"""
from __future__ import annotations
import argparse
import hashlib
import json
import sqlite3
import sys
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
TABLES = ("entities", "triggers", "events", "threads", "messages", "message_archive",
          "session_state", "state", "stages", "incidents")


def export(out: Path, db: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    manifest = {"when": time.strftime("%Y-%m-%d %H:%M:%S"), "db": str(db), "tables": {}}
    try:
        from infrastructure.db import schema_version, SCHEMA_VERSION
        manifest["db_schema_version"] = schema_version(conn)
        manifest["code_schema_version"] = SCHEMA_VERSION
        for t in TABLES:
            try:
                rows = conn.execute(f"SELECT * FROM {t}").fetchall()
            except sqlite3.Error:
                continue
            p = out / f"{t}.jsonl"
            data = "\n".join(json.dumps(dict(r), ensure_ascii=False) for r in rows)
            p.write_text(data + ("\n" if data else ""), encoding="utf-8")
            manifest["tables"][t] = {"rows": len(rows),
                                     "sha256": hashlib.sha256(data.encode()).hexdigest()}
    finally:
        conn.close()
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n",
                                       encoding="utf-8")
    return manifest


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--db", default=str(R / "lore.db"))
    a = ap.parse_args()
    m = export(Path(a.out), Path(a.db))
    print(f"导出到 {a.out}（schema {m.get('schema_version')}）")
    for t, x in m["tables"].items():
        print(f"  {t:<14} {x['rows']:>5} 行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
