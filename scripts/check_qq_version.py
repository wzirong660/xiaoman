#!/usr/bin/env python3
"""检查 QQ 和 NapCat 的版本是不是配对的。

NapCat 的 PacketBackend 是按 QQ build 号写死偏移的：版本对不上时，
现象是"扫码登录成功 → 20 秒左右静默掉线 → 又弹二维码"，日志里只有一行
`PacketBackend 不支持当前QQ版本架构`。

用法：python scripts/check_qq_version.py   （配对退 0，不配对退 1）
"""
from __future__ import annotations
import json
import re
from pathlib import Path

H = Path.home()
APP = H / "dafeiyu/QQNapCat/QQ.app/Contents/Resources/app"
QQ_PKG = APP / "package.json"
NAPCAT = APP / "napcat/napcat.mjs"


def main() -> int:
    if not QQ_PKG.exists():
        print(f"❌ 找不到私有 QQ 副本：{QQ_PKG}")
        return 1
    if not NAPCAT.exists():
        print(f"❌ 找不到 NapCat：{NAPCAT}")
        return 1

    qq = json.loads(QQ_PKG.read_text(encoding="utf-8"))
    raw_version = str(qq.get("version", ""))          # 形如 6.9.99-51802
    build = str(qq.get("buildVersion", ""))
    m = re.match(r"^([0-9]+\.[0-9]+\.[0-9]+)-(\d+)$", raw_version)
    base = m.group(1) if m else raw_version
    build = m.group(2) if (m and not build) else build

    text = NAPCAT.read_text(encoding="utf-8", errors="ignore")
    nap_ver = re.search(r'"(4\.\d+\.\d+)"', text)
    nap_ver = nap_ver.group(1) if nap_ver else "?"

    keys = [f"{base}-{build}", f"{base}-{build}-arm64"]
    hit = next((k for k in keys if k in text), "")

    print(f"QQ       {base}（build {build}）")
    print(f"NapCat   {nap_ver}")
    if hit:
        print(f"配对     ✅ 支持表里有 {hit}")
        return 0
    print(f"配对     ❌ 支持表里没有 {base}-{build}")
    print("         换 QQ 或换 NapCat，别硬跑（会登录 20 秒后静默掉线）")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
