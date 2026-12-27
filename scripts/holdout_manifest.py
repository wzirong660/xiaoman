#!/usr/bin/env python3
"""给留出集生成可复查的 manifest（文件名/行数/sha256），提交它而不是数据本身。"""
from __future__ import annotations
import hashlib
import json
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
FILES = ("humanlike-holdout-v1-naturalconv.jsonl", "humanlike-holdout-v1-dulemon.jsonl")


def main() -> int:
    out = {"when": time.strftime("%Y-%m-%d %H:%M:%S"),
           "note": "留出数据不入库；这里只记录行数与 sha256，用于复查 ID 交集/短语重叠",
           "files": {}}
    for name in FILES:
        p = R / "data/eval" / name
        if not p.exists():
            continue
        data = p.read_bytes()
        out["files"][name] = {"rows": len([x for x in data.splitlines() if x.strip()]),
                              "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    dst = R / "data/eval/holdout-manifest.json"
    dst.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("✅", dst.relative_to(R))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
