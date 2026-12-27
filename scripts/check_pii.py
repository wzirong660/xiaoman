#!/usr/bin/env python3
"""PII/密钥扫描：提交前拦住 QQ 号、手机号、token、key。

用法：
    python scripts/check_pii.py            # 扫全部已跟踪文件
    python scripts/check_pii.py --staged   # 只扫暂存区（pre-commit 用）
"""
from __future__ import annotations
import argparse
import re
import subprocess
from pathlib import Path

R = Path(__file__).resolve().parents[1]
ALLOW_NUMBERS = {"1000000000", "1234567890", "13800138000"}   # 测试假号
PATTERNS = (
    (re.compile(r"qq_?(\d{8,12})"), "QQ号"),
    (re.compile(r"(?<![\d])(1[3-9]\d{9})(?![\d])"), "手机号"),
    (re.compile(r"sk-[A-Za-z0-9]{20,}"), "密钥"),
    (re.compile(r"Bearer\s+[A-Za-z0-9._\-]{20,}"), "Bearer token"),
    (re.compile(r"[\"']?(?:token|secret|password)[\"']?\s*[:=]\s*[\"'][A-Za-z0-9._\-]{16,}[\"']"),
     "token/secret"),
)


def files(staged: bool) -> list[str]:
    if staged:
        p = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"],
                           cwd=R, capture_output=True, text=True)
    else:
        p = subprocess.run(["git", "ls-files"], cwd=R, capture_output=True, text=True)
    return [x for x in p.stdout.splitlines() if x.strip()]


def scan(path: str) -> list[str]:
    try:
        text = (R / path).read_text(encoding="utf-8", errors="strict")
    except (OSError, UnicodeDecodeError):
        return []
    hits = []
    for i, line in enumerate(text.splitlines(), 1):
        for rx, name in PATTERNS:
            m = rx.search(line)
            if not m:
                continue
            captured = m.group(1) if m.groups() else ""
            if captured in ALLOW_NUMBERS:
                continue
            hits.append(f"{path}:{i}: {name} 命中，请脱敏")
    return hits


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--staged", action="store_true")
    a = ap.parse_args()
    fs = files(a.staged)
    if not fs:
        print("❌ 未取到任何文件（不在 git 工作树内？），拒绝出绿。")
        return 1
    hits = []
    for f in fs:
        hits += scan(f)
    if hits:
        print("\n".join("❌ " + h for h in hits[:30]))
        print(f"\n共 {len(hits)} 处 PII/密钥；用 <QQ号已脱敏> / 环境变量替代后再提交。")
        return 1
    print(f"✅ PII/密钥扫描通过（{len(fs)} 个文件）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
