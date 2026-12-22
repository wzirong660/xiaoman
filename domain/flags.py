"""运行开关：开发通道默认关（未审出口不开）；回访默认开；要开显式设环境变量。"""
from __future__ import annotations
import os


def on(name: str, default: str = "1") -> bool:
    return (os.environ.get(name) or default).strip().lower() not in ("0", "false", "no", "off")


def dev_enabled() -> bool:
    return on("XIAOMAN_DEV", "0")


def care_enabled() -> bool:
    return on("XIAOMAN_CARE", "1")
