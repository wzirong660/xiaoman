#!/usr/bin/env python3
"""架构边界自检：把 ARCHITECTURE.md 第 8 节的七条变成可执行的检查。

这些规则以前只写在文档里，靠人记；加个脚本，收口时自动跑。
误报的话改 RULES，不要关掉检查。
"""
from __future__ import annotations
import ast
from pathlib import Path

R = Path(__file__).resolve().parents[1]
LAYERS = ("domain", "application", "infrastructure", "interfaces")

# 根目录允许的模块（其余都算旧模块回潮）
ROOT_ALLOWED = {"beta_chat.py", "manage.py", "check_isolation.py"}

# 允许直接 urlopen 的文件：
#   netguard.py —— 它自己就是出口
#   llm.py      —— 模型调用的唯一出口
#   interfaces/* —— 只连本机 API（8787/8788），不是出网
#   tools/weather.py、tools/map.py —— 固定域名的公开 API，URL 不来自用户输入
# 规则真正要拦的是"用户可控 URL 自己 urlopen"（SSRF / 绕过防护）
URLOPEN_ALLOWED = {
    "infrastructure/netguard.py",
    "infrastructure/llm.py",
    "infrastructure/tools/weather.py",
    "infrastructure/tools/map.py",
    "infrastructure/canary_client.py",  # 只连本机 127.0.0.1:8890/candidate
}


def imports_of(path: Path) -> list[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError as e:
        return [f"__syntax_error__:{e}"]
    mods = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                mods.append(node.module)
    return mods


def top(mod: str) -> str:
    return mod.split(".")[0]


def check() -> list[str]:
    bad: list[str] = []

    # 0 根目录不再长旧模块
    for p in sorted(R.glob("*.py")):
        if p.name not in ROOT_ALLOWED:
            bad.append(f"{p.name}: 根目录不允许放模块（旧框架回潮）")

    for layer in LAYERS:
        for p in sorted((R / layer).rglob("*.py")):
            rel = p.relative_to(R).as_posix()
            mods = imports_of(p)
            for m in mods:
                if m.startswith("__syntax_error__"):
                    bad.append(f"{rel}: {m}")
                    continue
                t = top(m)
                # 1 领域层不 import 上层
                if layer == "domain" and t in ("infrastructure", "application", "interfaces"):
                    bad.append(f"{rel}: domain 不能 import {t}")
                # 2 应用层不 import 接口层
                if layer == "application" and t == "interfaces":
                    bad.append(f"{rel}: application 不能 import interfaces")
                # 3 QQ adapter 只调 HTTP API
                if rel == "interfaces/qq_adapter.py" and t in ("domain", "application", "infrastructure"):
                    if not m.startswith("infrastructure.netguard"):
                        bad.append(f"{rel}: QQ adapter 不能 import {t}（只调 HTTP API，netguard 例外）")
                # 4 接口层不许直接连库
                if layer == "interfaces" and t == "sqlite3":
                    bad.append(f"{rel}: 接口层不能直接 import sqlite3（走 db.py）")
                # 5 领域层不许自己发 HTTP
                if layer == "domain" and t in ("urllib", "http", "socket", "requests"):
                    bad.append(f"{rel}: 领域层不能自己发 HTTP")

            # 6 出网只走 netguard
            allowed = rel in URLOPEN_ALLOWED or rel.startswith("interfaces/")
            if rel.endswith(".py") and not allowed:
                src = p.read_text(encoding="utf-8", errors="ignore")
                if "urlopen(" in src or "urlretrieve(" in src:
                    bad.append(f"{rel}: 直接 urlopen（出网要走 infrastructure/netguard）")
    return bad


def main() -> int:
    bad = check()
    if bad:
        print("FAIL\n" + "\n".join(bad))
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
