#!/usr/bin/env python3
"""把私人档案提炼成给她的"特调档案"（只写私有目录，不进 git）。

用法：
    python scripts/build_owner_profile.py --src <私人档案.md> --out ~/dafeiyu/private/owner/owner-profile.md

原则：只收录"理解他/跟他聊天"需要的内容；不收录资产数字、家庭隐私细节、前任身份、评分/诊断标签；
不编造；输出 ≤ 4000 字。
"""
from __future__ import annotations
import argparse
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))

CHUNK = 26000

EXTRACT = """你在读一份关于一个男生的私人档案。请提炼成"给陪伴型 AI 读懂他、跟他相处"的要点。
只写档案里明确出现的内容，不推断、不编造、不美化。
必须覆盖：称呼/身份、性格与说话方式、沟通禁忌（他明确讨厌什么）、当前处境与情绪、
在意的人与事、兴趣与审美、能自然聊起的话题、需要避开或慢一点提的事。
不写：资产数字、家庭隐私细节、前任的个人信息、颜值评分/心理诊断标签。
每条尽量短（一行一句），总长不超过 1200 字。用中文。"""

MERGE = """把下面多段摘要合并成一份"特调档案"，给陪伴型 AI 用：
1) 先写"他是谁"（3–5 行）；2) "怎么跟他说话"（5–8 条可执行规则）；
3) "他现在在经历什么"（3–5 行）；4) "可以聊什么/要避开什么"（各 3–5 条）；
5) 最后写"不要做的事"（3–5 条）。
只根据摘要，不编造；总长不超过 3500 字；用第二人称"他"；不要出现资产数字/前任身份/评分。"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", default=str(Path.home() / "dafeiyu/private/owner/owner-profile.md"))
    a = ap.parse_args()
    text = Path(a.src).read_text(encoding="utf-8", errors="ignore")
    from infrastructure.bootstrap import configure; configure()
    from infrastructure.llm import chat
    chunks = [text[i:i + CHUNK] for i in range(0, len(text), CHUNK)]
    parts = []
    for i, c in enumerate(chunks, 1):
        raw = chat([{"role": "system", "content": EXTRACT + f"\n（这是第 {i}/{len(chunks)} 段）"},
                    {"role": "user", "content": c}],
                   provider="deepseek-flash", max_tokens=1600, temperature=0.3)
        parts.append(raw.strip())
        print(f"段 {i}/{len(chunks)} 完成", flush=True)
    merged = chat([{"role": "system", "content": MERGE},
                   {"role": "user", "content": "\n\n".join(parts)}],
                  provider="deepseek-pro", max_tokens=4000, temperature=0.3)
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(merged.strip() + "\n", encoding="utf-8")
    try:
        import os; os.chmod(out, 0o600)
    except OSError:
        pass
    print("✅ 特调档案：", out, len(merged), "字")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
