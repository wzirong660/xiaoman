"""她自己的资料：从本地事实库查，不联网。"""
from __future__ import annotations
from .base import ToolResult
from infrastructure import sqlite_memory as memory

class SelfWikiTool:
    name="selfwiki"; description="查她自己的资料：年糕/陈老师/学校/宜昌/食堂/钱"; stages=(0,3)
    def match(self,text,ctx=None):
        t=text or ""
        if any(k in t for k in ("怎么走","多远","附近","到武汉","到武昌")): return False
        return any(k in t for k in ("你的资料","你的档案","你记得","年糕","陈老师","阿禾","学校","食堂","宜昌","昙华林","画材","多少钱","你的猫"))
    def run(self,text,ctx=None):
        ctx=ctx or {}
        rows=memory.retrieve(text, stage=int(ctx.get("stage",0) or 0), limit=2, session_id=ctx.get("session_id","default"))
        if not rows: return ToolResult(self.name,False,"她的资料里没有这条；不编。","sqlite")
        return ToolResult(self.name,True,"\n".join(f"{r['name']}：{r['summary']} {r['detail']}".strip() for r in rows),"sqlite")
