"""私人特调档案：只在本机 QQ 实例加载，不进 git、不进测试固定数据。

后门/开关：
  XIAOMAN_OWNER_PROFILE=/path/to/owner-profile.md   加载
  未设置 / 空 / off / 0                              不加载（干净版/开源版）
默认：**不加载**。只有显式设置 XIAOMAN_OWNER_PROFILE 才加载；
QQ 正式实例的启动脚本会设置它，Web/测试/干净版不会。
"""
from __future__ import annotations
import os
from pathlib import Path

DEFAULT = Path.home() / "dafeiyu/private/owner/owner-profile.md"
_cache: dict = {"mtime": None, "text": ""}


def path() -> Path | None:
    raw = (os.environ.get("XIAOMAN_OWNER_PROFILE") or "").strip()
    if not raw or raw in ("off", "0", "false", "no"):
        return None
    p = Path(raw)
    return p if p.is_file() else None


def load(limit: int = 5000) -> str:
    p = path()
    if not p:
        return ""
    try:
        m = p.stat().st_mtime
        if _cache["mtime"] != m:
            _cache["text"] = p.read_text(encoding="utf-8", errors="ignore")
            _cache["mtime"] = m
        return _cache["text"][:limit].strip()
    except OSError:
        return ""
