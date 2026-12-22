#!/usr/bin/env python3
"""测试数字由脚本数：unittest 实际数量 + 每个文件的 def test_ 数量。
写测试说明/审核包时引用它，不要手抄。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
suite = unittest.defaultTestLoader.discover(str(R / "tests"))
print("unittest:", suite.countTestCases())
rows = []
for p in sorted((R / "tests").glob("test_*.py")):
    n = sum(1 for line in p.read_text(encoding="utf-8").splitlines() if line.lstrip().startswith("def test_"))
    if n: rows.append((p.name, n))
for name, n in rows:
    print(f"{n:3d}  {name}")
