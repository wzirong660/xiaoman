#!/usr/bin/env python3
"""把 docs/01 和 docs/07 里的版本块刷成当前真实值。

只改这两个固定位置，别的一律不动：
  docs/01-当前状态.md  "## 版本" 下面那个 ``` 块
  docs/07-上下文包.md  "## 当前关键事实" 里的 "Git：xxxx"

用法：
  python scripts/update_status.py          # 写入
  python scripts/update_status.py --check  # 只检查，不一致就退 1（CI/收口用）
"""
from __future__ import annotations
import datetime
import re
import subprocess
import sys
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))


def sh(*args) -> str:
    return subprocess.run(args, cwd=R, capture_output=True, text=True).stdout.strip()


def git_short() -> str:
    return sh("git", "rev-parse", "--short", "HEAD") or "unknown"


def git_subject() -> str:
    return sh("git", "log", "-1", "--pretty=%s") or ""


def test_count() -> int:
    """只发现不执行：数一遍要跑多少条。"""
    suite = unittest.defaultTestLoader.discover(str(R / "tests"))
    return suite.countTestCases()


def version_block() -> str:
    return (
        "```\n"
        f"Git：{git_short()}（{git_subject()}）\n"
        f"自检：{test_count()} 项（Python {sys.version_info.major}.{sys.version_info.minor}）\n"
        "```"
    )


def patch_01(text: str) -> str:
    """把「## 版本」之后第一个代码块换成当前版本块；排版变了也不会静默失效。"""
    i = text.find("## 版本")
    if i < 0:
        return text
    j = text.find("```", i)
    k = text.find("```", j + 3) if j >= 0 else -1
    if j < 0 or k < 0:
        return text
    text = text[:j] + version_block() + text[k + 3:]
    today = datetime.date.today().isoformat()
    return re.sub(r"\*\*更新时间：\d{4}-\d{2}-\d{2}\*\*", f"**更新时间：{today}**", text, count=1)


def patch_07(text: str) -> str:
    text = re.sub(r"(?m)^Git：\S+$", f"Git：{git_short()}", text, count=1)
    return re.sub(r"(?m)^自检：\d+ 项$", f"自检：{test_count()} 项", text, count=1)


def main() -> int:
    check = "--check" in sys.argv
    targets = [
        (R / "docs/01-当前状态.md", patch_01),
        (R / "docs/07-上下文包.md", patch_07),
    ]
    changed = []
    for path, fn in targets:
        old = path.read_text(encoding="utf-8")
        new = fn(old)
        if new != old:
            changed.append(path.relative_to(R))
            if not check:
                path.write_text(new, encoding="utf-8")
    if check and changed:
        print("版本块过期：" + ", ".join(str(p) for p in changed))
        print("跑 python scripts/update_status.py 刷新")
        return 1
    if changed:
        print("已刷新：" + ", ".join(str(p) for p in changed))
    else:
        print("版本块已是最新")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
