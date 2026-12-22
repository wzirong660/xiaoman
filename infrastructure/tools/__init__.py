"""工具箱：只读外部能力；统一返回 ToolResult。"""
from __future__ import annotations
import sys, time, traceback, threading, queue
from .base import ToolResult, clean
from .weather import WeatherTool
from .place import WhereTool
from .map import MapSearchTool, MapNearTool, MapRouteTool
from .selfwiki import SelfWikiTool
from .web import WebSearchTool, WebFetchTool

TOOLS = [SelfWikiTool(), WeatherTool(), WhereTool(), MapRouteTool(), MapNearTool(), MapSearchTool(), WebSearchTool(), WebFetchTool()]

def specs(stage: int | None = None):
    out=[]
    for t in TOOLS:
        lo,hi=getattr(t,"stages",(0,3))
        if stage is not None and not (lo<=int(stage)<=hi): continue
        out.append({"name":t.name,"description":getattr(t,"description",""),"stages":[lo,hi]})
    return out
BUDGET = 8.0  # 一轮里所有工具的外网总预算；超了就别再发请求，让他先收到回复
SLOW = "这轮查得太慢，先不查了；不要编结果。"


def _call(tool, text, ctx, result):
    try:
        result.put((tool.run(text, ctx), None))
    except Exception as exc:
        result.put((None, exc))


def run(text, ctx=None):
    out = []
    deadline = time.monotonic() + BUDGET
    for t in TOOLS:
        try:
            if not t.match(text, ctx):
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                out.append(ToolResult(t.name, False, SLOW, ""))
                continue
            result = queue.Queue(maxsize=1)
            worker = threading.Thread(target=_call, args=(t, text, ctx, result), daemon=True)
            worker.start()
            try:
                r, error = result.get(timeout=remaining)
            except queue.Empty:
                out.append(ToolResult(t.name, False, SLOW, ""))
                continue
            if error:
                raise error
            out.append(ToolResult(r.name, r.ok, clean(r.text), getattr(r, "source", "")))
        except Exception:
            traceback.print_exc(file=sys.stderr)
            out.append(ToolResult(t.name, False, f"{t.name} 没查到；不要编。", ""))
    return out
