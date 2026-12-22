#!/usr/bin/env python3
"""每日备份：lore.db 快照 + 代码 git bundle，各留 7 / 10 份。

为什么整份用 Python：launchd 里 bash 的 mv / 重定向会被 TCC 拦（Operation not permitted），
而 python 对 Desktop 的访问是通的；所以文件操作不要交给 bash。
"""
from __future__ import annotations
import datetime
import sqlite3
import subprocess
from pathlib import Path

H = Path.home()
R = H / "Desktop/小满"
DB = R / "项目/lore.db"
OUT = R / "04-备份/auto"
ICLOUD = H / "Library/Mobile Documents/com~apple~CloudDocs/小满-代码备份"
REPO = R / "项目"
KEEP_DB = 7
KEEP_BUNDLE = 10


def log(msg: str):
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "backup.log").open("a", encoding="utf-8") as f:
        f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")


def backup_db() -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    dst = OUT / f"lore-{stamp}.db"
    src = sqlite3.connect(str(DB))
    try:
        out = sqlite3.connect(str(dst))
        try:
            with out:
                src.backup(out)
        finally:
            out.close()
    finally:
        src.close()
    old = sorted(OUT.glob("lore-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in old[KEEP_DB:]:
        p.unlink(missing_ok=True)
    log(f"lore.db → {dst.name}（保留 {len(old[:KEEP_DB])} 份）")
    return dst


def backup_git() -> str:
    ICLOUD.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d")
    dst = ICLOUD / f"小满-repo-{stamp}.bundle"
    r = subprocess.run(["git", "-C", str(REPO), "bundle", "create", str(dst), "--all"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return f"bundle 失败：{(r.stderr or '').strip()[:160]}"
    v = subprocess.run(["git", "-C", str(REPO), "bundle", "verify", str(dst)],
                       capture_output=True, text=True)
    if v.returncode != 0:
        return f"bundle 校验失败：{(v.stderr or '').strip()[:160]}"
    old = sorted(ICLOUD.glob("小满-repo-*.bundle"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in old[KEEP_BUNDLE:]:
        p.unlink(missing_ok=True)
    mb = dst.stat().st_size / 1e6
    return f"代码 → {dst.name}（{mb:.1f}MB，保留 {len(old[:KEEP_BUNDLE])} 份）"


def main() -> int:
    if not DB.exists():
        print("没有 lore.db")
        return 1
    # 清掉历史失败留下的残片
    for p in OUT.glob("*.part"):
        p.unlink(missing_ok=True)
    try:
        backup_db()
    except Exception as e:
        log(f"lore.db 备份失败：{type(e).__name__}: {e}")
        print(f"lore.db 备份失败：{e}")
        return 1
    msg = backup_git()
    log(msg)
    print(msg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
