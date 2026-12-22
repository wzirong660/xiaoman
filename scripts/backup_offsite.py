#!/usr/bin/env python3
"""DB 异地加密快照（默认不跑；需要先设口令）。

现状：lore.db 快照只写同盘（Desktop/小满/04-备份/auto），Mac 丢失=关系史归零。
这个脚本把 DB 加密后送到 iCloud。隐私取舍由你决定：真聊天数据会进 iCloud。

用法：
    # 1) 第一次：生成口令（放私有目录，600）
    openssl rand -base64 32 > ~/dafeiyu/private/backup-pass.txt
    chmod 600 ~/dafeiyu/private/backup-pass.txt
    # 2) 手动跑
    python scripts/backup_offsite.py
    # 3) 校验最新包能解开
    python scripts/backup_offsite.py --check
"""
from __future__ import annotations
import argparse
import datetime
import os
import subprocess
from pathlib import Path

R = Path(__file__).resolve().parents[1]
H = Path.home()
PASS_FILE = Path(os.environ.get("XIAOMAN_BACKUP_PASS_FILE") or (H / "dafeiyu/private/backup-pass.txt"))
DEST = Path(os.environ.get("XIAOMAN_BACKUP_DIR") or
            (H / "Library/Mobile Documents/com~apple~CloudDocs/小满-数据备份"))
DB = Path(os.environ.get("XIAOMAN_DB") or (R / "lore.db"))


def _pass() -> str:
    if not PASS_FILE.exists():
        print(f"没有口令文件：{PASS_FILE}\n先执行：\n"
              "  openssl rand -base64 32 > ~/dafeiyu/private/backup-pass.txt\n"
              "  chmod 600 ~/dafeiyu/private/backup-pass.txt\n"
              "（这会把真实聊天加密后上 iCloud，确认你接受再跑）")
        raise SystemExit(2)
    return PASS_FILE.read_text(encoding="utf-8").strip()


def make() -> int:
    _pass()
    DEST.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = DEST / f"lore-{stamp}.db.enc"
    with out.open("wb") as f:
        p = subprocess.run(
            ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt",
             "-pass", "file:" + str(PASS_FILE), "-in", str(DB)],
            stdout=f, stderr=subprocess.PIPE)
    if p.returncode != 0:
        out.unlink(missing_ok=True)
        print("加密失败：", p.stderr.decode()[:200])
        return 1
    print(f"已加密备份：{out}（{out.stat().st_size/1024:.0f} KB）")
    # 只留最近 7 份
    olds = sorted(DEST.glob("lore-*.db.enc"))[:-7]
    for x in olds:
        x.unlink(missing_ok=True)
    return 0


def check() -> int:
    _pass()
    latest = sorted(DEST.glob("lore-*.db.enc"))
    if not latest:
        print("还没有备份")
        return 1
    f = latest[-1]
    p = subprocess.run(["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2",
                        "-pass", "file:" + str(PASS_FILE), "-in", str(f)],
                       capture_output=True)
    if p.returncode != 0 or not p.stdout.startswith(b"SQLite format 3"):
        print("❌ 解不开或不是 SQLite：", f)
        return 1
    print(f"✅ 最新备份可解密：{f}（{len(p.stdout)/1024:.0f} KB）")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    return check() if a.check else make()


if __name__ == "__main__":
    raise SystemExit(main())
