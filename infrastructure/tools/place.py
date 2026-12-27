"""位置工具：她在哪。按关系阶段给分寸，不熟不交底。"""
from __future__ import annotations
from .base import ToolResult


class WhereTool:
    name = "where"
    description = "她自己在哪；stage 0 只说线上不同城"
    stages = (0,3)

    def match(self, text, ctx=None):
        t = text or ""
        return any(k in t for k in ("你在哪", "你在哪里", "你住哪", "你住在哪", "你的位置"))

    def run(self, text, ctx=None):
        ctx = ctx or {}
        stage = int(ctx.get("stage", 0) or 0)
        if stage < 1:
            return ToolResult(self.name, True, "她只说在线上、不同城；具体住哪她没说，也不要替她补。", "state")
        loc = ctx.get("location") or "武昌"
        return ToolResult(self.name, True, f"她在{loc}；你们线上，不同城。", "state")
