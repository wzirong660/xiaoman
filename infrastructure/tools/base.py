"""工具结果：外部数据进提示词前先过一遍 clean()。"""
import re
from dataclasses import dataclass

MAX_TEXT = 200


@dataclass
class ToolResult:
    name: str
    ok: bool
    text: str
    source: str = ""


def clean(text: str, limit: int = MAX_TEXT) -> str:
    """第三方返回的字符串会直接进她的系统提示词：去掉括号类符号、压空白、限长。"""
    t = str(text or "")
    t = re.sub(r"[\[\]{}<>]+", " ", t)
    t = re.sub(r"(?im)^\s*(?:system|assistant|user|开发者|系统|用户|助手)\s*[:：].*$", "", t)
    t = re.sub(r"(?is)(?:ignore|disregard|forget)\b[^.\n。]*(?:instructions?|prompt)[^.\n。]*[.。]?", "", t)
    t = re.sub(r"(?:忽略|无视|忘记)[^。\n]*(?:指令|提示词|设定)[^。\n]*[。]?", "", t)
    t = re.sub(r"[ \t\r]+", " ", t)
    t = re.sub(r"\n{2,}", "\n", t).strip()
    return t[:limit]
