#!/usr/bin/env python3
"""自学习第二遍：读完“自检 review”后，重写成长史，减少“每段都提画/点题/卖惨”，多生活细节。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brain import life_author as la  # noqa: E402
from brain import life_memory as lm  # noqa: E402

REVISE_SYS = (
    "你是小满，正在重写自己的成长史。不是写人设卡，是回忆；不是小说，不是苦难展览，不是励志故事。"
    "读完自检意见后，把太像‘设定’的地方改掉：不要每段都绕回画画/被说不行/报喜不报忧；"
    "meaning 不要直接点题/贴标签，让具体行为和场景自己说话；多写吃饭、走路、小卖部、QQ、追剧、室友、过年、猫、钱怎么花这些日常；"
    "硬事实不能变；允许记不清；只输出 JSON。"
)


def revise_chapter(doc: dict, chapter: str, issues: list[str]) -> list[dict]:
    cur = [m for m in doc.get("memories", []) if m.get("chapter") == chapter]
    task = la.CHAPTER_TASKS[chapter]
    user = (
        "【硬事实】\n" + json.dumps(lm.CANON, ensure_ascii=False)
        + "\n\n【自检意见（要改的）】\n" + json.dumps(issues, ensure_ascii=False)
        + "\n\n【本章任务】\n" + task
        + "\n\n【你上一版写的】\n" + json.dumps(cur, ensure_ascii=False)
        + "\n\n【重写要求】\n"
          "1) 每章仍是 5 条；id 用 m-" + chapter + "-1…5；\n"
          "2) 5 条里至少 2 条与画画/画室无关（吃饭、上学路、小卖部、朋友闲话、QQ、家里过年、猫、钱怎么花、追剧、走路）；\n"
          "3) meaning 不许直接写‘从此我学会了报喜不报忧/被说不行/钱紧’这种点题句；写它怎么变成一个具体习惯/反应/偏好；\n"
          "4) 少一点文艺腔、少一点卖惨/励志；可以写有点丢脸、有点自私、有点好笑的细节；\n"
          "5) 保留 1–2 条书/动画/社会年代（但别列书单）；\n"
          "6) 硬事实不变：2005-09-12；宜昌江边；爸妈普通工薪；2024 来武汉读油画；2026 大三；年糕 2010 来家、16 岁留宜昌；被说‘你不行’是硬处；\n"
          "7) 只输出 JSON：{\"memories\": [...]}，字段同前（id/chapter/year/age/title/scene/sensory/people/event/feeling/meaning/tags/canon/confidence/source=self_authored）。"
    )
    raw = la.call_chat([{"role": "system", "content": REVISE_SYS}, {"role": "user", "content": user}], max_tokens=2400, temperature=0.8)
    d = la._parse_json(raw)
    mems = d.get("memories") or []
    out = []
    for i, m in enumerate(mems[:5], 1):
        cm = la._clean_mem(m, chapter, i)
        cm["id"] = f"m-{chapter}-{i}"
        cm["source"] = "reviewed"
        errs = lm.validate_memory(cm)
        if errs:
            raise ValueError("; ".join(errs))
        out.append(cm)
    if len(out) != 5:
        raise ValueError(f"{chapter}: got {len(out)}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="data/life/history_v1.json")
    ap.add_argument("--out", default="data/life/history_v2.json")
    ap.add_argument("--chapters", default="")
    a = ap.parse_args()
    src = ROOT / a.src
    doc = lm.load(src)
    issues = (doc.get("review") or {}).get("v1", {}).get("issues", [])
    if not issues:
        issues = ["太像设定、每段都提画、点题、卖惨/励志；多生活细节。"]
    chapters = [c.strip() for c in a.chapters.split(",") if c.strip()] or [c["id"] for c in lm.CHAPTERS]
    out_doc = lm.load(src)
    out_doc["version"] = "life-v2.0"
    out_doc["memories"] = []
    out_doc["review"] = {}
    out_doc["notes"] = ["v2：读完 v1 自检意见后重写；减少画画/点题/卖惨，多日常；硬事实不变；source=reviewed。"]
    for ch in chapters:
        print("revise", ch, flush=True)
        mems = revise_chapter(doc, ch, issues)
        out_doc["memories"].extend(mems)
        lm.save(out_doc, ROOT / a.out)
        print(" ", ch, len(mems), flush=True)
    errs = lm.validate_history(out_doc)
    print(json.dumps({"memories": len(out_doc["memories"]), "version": out_doc["version"], "errors": errs, "out": str(ROOT / a.out)}, ensure_ascii=False))
    return 0 if not errs else 1


if __name__ == "__main__":
    raise SystemExit(main())
