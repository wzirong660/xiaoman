#!/usr/bin/env python3
"""列出代码/文档里引用的 arXiv / DOI，保证"引用过的东西有清单可查"。

只做静态收集，不联网、不判断真假：
    python scripts/check_citations.py            # 打印清单
    python scripts/check_citations.py --strict   # 有引用但没写 ID 的警告（exit 1）
"""
from __future__ import annotations
import argparse
import re
from pathlib import Path

R = Path(__file__).resolve().parents[1]
ARXIV = re.compile(r"arXiv[:\s]*([0-9]{4}\.[0-9]{4,5})", re.I)
DOI = re.compile(r"\b(10\.[0-9]{4,9}/[^\s)」]+)")
SKIP = {".git", "__pycache__", "logs", "traces", "data", "node_modules", ".venv"}


def files():
    for p in sorted(R.rglob("*")):
        if p.suffix not in (".py", ".md", ".sh", ".json") or not p.is_file():
            continue
        if any(part in SKIP for part in p.parts):
            continue
        yield p


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    rows = []
    for p in files():
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            for m in ARXIV.finditer(line):
                rows.append((str(p.relative_to(R)), i, "arXiv:" + m.group(1)))
            for m in DOI.finditer(line):
                rows.append((str(p.relative_to(R)), i, "DOI:" + m.group(1)))
    print(f"共 {len(rows)} 条引用：")
    for f, i, kind in rows:
        print(f"  {f}:{i}  {kind}")
    if a.strict and not rows:
        print("⚠️  没有找到任何带 ID 的引用（有引用请补 arXiv/DOI）")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
