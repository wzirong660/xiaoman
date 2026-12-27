"""开发协作服务：把监测结果和开发引导组合起来（应用层，可读基础设施）。"""
from __future__ import annotations
from application import dev_monitor
from domain import dev_guide


def handle(message: str) -> str:
    try:
        issues = dev_monitor.collect()
    except Exception:
        issues = []
    return dev_guide.handle(message, issues=issues)


def daily() -> str:
    try:
        issues = dev_monitor.collect()
    except Exception:
        issues = []
    return dev_guide.daily(issues=issues)
