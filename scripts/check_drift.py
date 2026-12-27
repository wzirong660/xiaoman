#!/usr/bin/env python3
"""防偏移：人设 / 提示词 / 黄金集 / 判官基线的指纹闸门。

改这四个东西 = 可能改变"她是谁"或"我们怎么量她"，必须显式留下决策记录：
  1) 在 docs/05-决策记录.md 写一条为什么改；
  2) 跑 `python scripts/check_drift.py --update "原因"` 更新锚点；
  3) 再提交。

用法：
  python scripts/check_drift.py            # 检查（check.sh 默认跑）
  python scripts/check_drift.py --init     # 首次建锚点
  python scripts/check_drift.py --update "把 XX 改成 YY"   # 确认变更并留历史
"""
from __future__ import annotations
import argparse
import hashlib
import json
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
ANCHOR = R / "data/drift/anchor.json"
WATCH = (
    "persona-v2.md",
    "domain/prompt.py",
    "data/legacy-sandbox/golden-baseline.json",
    "logs/eval/judge-baseline.json",
    "docs/00-项目章程.md",
)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def fingerprint() -> dict:
    out = {}
    for rel in WATCH:
        p = R / rel
        out[rel] = sha(p) if p.exists() else "MISSING"
    return out


def load_anchor() -> dict | None:
    if not ANCHOR.exists():
        return None
    return json.loads(ANCHOR.read_text(encoding="utf-8"))


def save_anchor(files: dict, version: str, history: list, note: str = ""):
    ANCHOR.parent.mkdir(parents=True, exist_ok=True)
    ANCHOR.write_text(json.dumps({
        "version": version,
        "updated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "note": note,
        "files": files,
        "history": history,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def check() -> int:
    anchor = load_anchor()
    cur = fingerprint()
    if anchor is None:
        print("⚠️  还没有锚点：先跑 python scripts/check_drift.py --init")
        return 1
    changed = [k for k in WATCH if anchor["files"].get(k) != cur[k]]
    missing = [k for k, v in cur.items() if v == "MISSING"]
    if missing:
        print("❌ 关键文件缺失：" + "，".join(missing))
        return 1
    if not changed:
        print(f"✅ 防偏移通过（锚点 {anchor['version']}，{len(WATCH)} 个文件指纹一致）")
        return 0
    print("❌ 检测到可能改变'她是谁/怎么量她'的改动：")
    for k in changed:
        print(f"   - {k}")
    print("\n如果是有意的：")
    print("  1) 在 docs/05-决策记录.md 写一条（为什么改、预期什么变化）")
    print('  2) python scripts/check_drift.py --update "一句话原因"')
    print("  3) 重跑 ./scripts/check.sh")
    print("\n如果是无意的：把上面文件改回去。")
    return 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--init", action="store_true")
    ap.add_argument("--update", default="")
    ap.add_argument("--decision", default="", help="docs/05 里的决策条目关键字（必须真实存在）")
    ap.add_argument("--version", default="v3.1")
    a = ap.parse_args()
    if a.init:
        if ANCHOR.exists():
            print("锚点已存在，用 --update 更新")
            return 0
        save_anchor(fingerprint(), a.version, [], "initial")
        print("✅ 已建立锚点：", ANCHOR.relative_to(R))
        return 0
    if a.update:
        if not a.decision.strip():
            print("❌ --update 必须同时给 --decision \"docs/05 里的标题/关键字\"")
            return 2
        d05 = R / "docs/05-决策记录.md"
        body = d05.read_text(encoding="utf-8") if d05.exists() else ""
        if a.decision.strip() not in body:
            print(f"❌ docs/05 里找不到决策：{a.decision!r}")
            print("   先在 docs/05 写一条（标题里含这个关键字），再跑 --update")
            return 2
        anchor = load_anchor()
        old = anchor["files"] if anchor else {}
        hist = (anchor or {}).get("history", [])
        files = fingerprint()
        hist.append({"when": time.strftime("%Y-%m-%d %H:%M:%S"), "reason": a.update,
                     "changed": [k for k in WATCH if old.get(k) != files[k]]})
        save_anchor(files, (anchor or {}).get("version", a.version), hist, a.update)
        print("✅ 锚点已更新（历史 +1）")
        return 0
    return check()


if __name__ == "__main__":
    raise SystemExit(main())
