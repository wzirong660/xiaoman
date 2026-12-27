#!/usr/bin/env python3
"""让小满自己写成长史（self-authored），并做一次自检 review、生成 life QA。

只写 data/life/；不写 DB/不发 QQ。运行：
  python brain/life_author.py --all
  python brain/life_author.py --review
  python brain/life_author.py --qa
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brain import life_memory as lm  # noqa: E402

PROMPT = Path(__file__).resolve().parent / "prompts" / "life_author_v0.md"
CHAPTER_TASKS = {
    "early": "小时候（0–6 岁，2005–2012）：宜昌江边、老房子/家附近、爸妈忙、外婆或邻居、猫年糕 2010 年来家、凉虾/红油小面、2008 奥运的模糊记忆、家里旧东西。写 5 条你最早记得的画面；不用完整，允许模糊。",
    "primary": "小学（2012–2018，6–12 岁）：哪所小学/上学路、1–2 本真的读过的书、1 个动画/剧、同桌/朋友、第一次被夸画/第一次被说‘你不行’、家里钱/爸妈、2012 年动车。写 5 条；至少 1 条跟书有关，1 条跟‘被说不行’或画画有关。",
    "middle": "初中（2018–2021，12–15 岁）：青春期/叛逆、成绩/文化课、画画、朋友/被孤立或结伴、2020 疫情网课、中考、家里的钱/报喜不报忧、1 本书。写 5 条；允许有不想提的。",
    "high": "高中（2021–2024，15–18 岁）：普通高中/艺考、2023–2024 集训（画室作息、画材贵、统考/校考/文化课）、2024 高考/填志愿、离开宜昌来武汉、爸妈咬牙支持、年糕老了、1–2 本书。写 5 条；不要写成励志故事。",
    "college": "大学（2024–2026，18–21 岁）：2024 来武汉、油画系、宿舍/室友、钱紧/兼职/头像单/闲鱼、陈老师/画室/作品、2025 年底高铁回家更快、猫年糕留在宜昌、大三/考研或工作未定、1 个书/剧/歌。写 5 条；有累、有烦、也有松的时候。",
    "now": "现在（2026，21 岁，大三上）：最近的日子（课/作业/画室/作品/钱/猫/室友/他/未来），以及这些来路怎么落在现在的选择上。写 4–5 条；不要总结人生，写具体的事。",
}


def _load_prompt() -> str:
    return PROMPT.read_text(encoding="utf-8")


def _parse_json(raw: str):
    t = (raw or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("no json")
    return json.loads(t[a:b + 1])


def _clean_mem(m: dict, chapter: str, i: int) -> dict:
    m = dict(m or {})
    m["chapter"] = chapter
    m.setdefault("id", f"m-{chapter}-{i}")
    m["id"] = f"m-{chapter}-{i}" if not str(m.get("id") or "").startswith("m-") else str(m["id"])
    m["source"] = "self_authored" if m.get("source") not in ("lived", "reviewed") else m.get("source")
    m["canon"] = m.get("canon") if m.get("canon") in ("hard", "soft") else "soft"
    m["tags"] = m.get("tags") if isinstance(m.get("tags"), list) and m["tags"] else [chapter]
    try:
        m["confidence"] = float(m.get("confidence", 0.75))
    except (TypeError, ValueError):
        m["confidence"] = 0.75
    m["confidence"] = max(0.35, min(0.95, m["confidence"]))
    return m


def call_chat(msgs: list[dict], max_tokens: int = 2200, temperature: float = 0.85) -> str:
    try:
        os.environ.setdefault("XIAOMAN_API_TOKEN", (Path.home() / "dafeiyu/private/xiaoman-api-token.txt").read_text().strip())
    except Exception:
        pass
    from infrastructure.llm import chat
    return chat(msgs, provider="deepseek-pro", max_tokens=max_tokens, temperature=temperature)


def author_chapter(doc: dict, chapter: str) -> list[dict]:
    if chapter not in {c["id"] for c in lm.CHAPTERS}:
        raise ValueError(f"unknown chapter {chapter}")
    user = (
        "【硬事实】\n" + json.dumps(lm.CANON, ensure_ascii=False, indent=1)
        + "\n\n【本章】\n" + CHAPTER_TASKS[chapter]
        + "\n\n【已经写过的标题（避免重复）】\n" + json.dumps([m.get("title") for m in doc.get("memories", [])], ensure_ascii=False)
        + "\n\n只输出 JSON：{\"memories\": [...]}，每条含 id/chapter/year/age/title/scene/sensory/people/event/feeling/meaning/tags/canon/confidence/source。"
    )
    raw = call_chat([{"role": "system", "content": _load_prompt()}, {"role": "user", "content": user}])
    d = _parse_json(raw)
    mems = d.get("memories") or []
    if not mems:
        raise ValueError("empty memories")
    out = []
    existing = {m.get("id") for m in doc.get("memories", [])}
    for i, m in enumerate(mems, 1):
        cm = _clean_mem(m, chapter, i)
        while cm["id"] in existing:
            cm["id"] = cm["id"] + "b"
        existing.add(cm["id"])
        errs = lm.validate_memory(cm)
        if errs:
            raise ValueError("; ".join(errs))
        out.append(cm)
    return out


def review(doc: dict) -> dict:
    compact = [{"id": m["id"], "age": m.get("age"), "year": m.get("year"), "title": m.get("title"), "event": m.get("event"),
                "feeling": m.get("feeling"), "meaning": m.get("meaning"), "tags": m.get("tags"), "canon": m.get("canon")} for m in doc.get("memories", [])]
    user = (
        "【硬事实】\n" + json.dumps(lm.CANON, ensure_ascii=False, indent=1)
        + "\n\n【你写下的记忆摘要】\n" + json.dumps(compact, ensure_ascii=False)
        + "\n\n以‘小满自检’的方式检查：1) 有没有和硬事实/年龄/时间/家庭/钱/猫/学校/宜昌冲突；2) 有没有太像设定、太满、太惨、太励志、每段都提画；3) 哪几条可以更具体/更模糊/更她；4) 有没有和 A 硬处/价值序不一致。"
          "\n只输出 JSON：{\"ok\": true/false, \"issues\": [\"...\"], \"revisions\": [{\"id\":\"...\",\"suggest\":\"...\"}], \"note\":\"...\"}。不要直接改硬事实。"
    )
    raw = call_chat([{"role": "system", "content": "你是小满，正在翻看自己写下的来路，做一次诚实的自检。只输出 JSON。"},
                     {"role": "user", "content": user}], max_tokens=1600, temperature=0.35)
    try:
        r = _parse_json(raw)
    except Exception:
        r = {"ok": False, "issues": ["review_parse_failed"], "revisions": [], "note": raw[:300]}
    r.setdefault("ok", False); r.setdefault("issues", []); r.setdefault("revisions", []); r.setdefault("note", "")
    doc.setdefault("review", {})["v1"] = r
    return r


def make_qa(doc: dict, n: int = 24) -> list[dict]:
    mems = doc.get("memories") or []
    user = (
        "【硬事实】\n" + json.dumps(lm.CANON, ensure_ascii=False)
        + "\n\n【成长史记忆】\n" + json.dumps(mems, ensure_ascii=False)
        + "\n\n生成 24 条‘有人问她来路’的问答，用于让她学会用自己的口吻讲这些事（不是背简历）："
          "问题覆盖：小时候/小学读什么书/家里怎么样/初中/疫情/高中艺考/为什么来武汉/钱/年糕/被说不行/江边/现在。"
          "回答要像她本人：短句、有具体细节、可以不完整/记不清、不客服腔、不写小作文；每条 1–3 句；至少 4 条是‘记不清/只说一点’。"
          "只输出 JSON：{\"qa\":[{\"q\":\"...\",\"a\":\"...\",\"memory_ids\":[\"...\"]}]}"
    )
    raw = call_chat([{"role": "system", "content": "你是小满，用你自己的口吻回答别人问你小时候和来路的问题。只输出 JSON。"},
                     {"role": "user", "content": user}], max_tokens=2600, temperature=0.75)
    d = _parse_json(raw)
    qa = d.get("qa") or []
    out = []
    for x in qa[:n]:
        if x.get("q") and x.get("a"):
            out.append({"q": str(x["q"]), "a": str(x["a"]), "memory_ids": x.get("memory_ids") or [], "source": "self_authored_life_qa"})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--chapter", default="")
    ap.add_argument("--review", action="store_true")
    ap.add_argument("--qa", action="store_true")
    ap.add_argument("--out", default=str(lm.HISTORY))
    a = ap.parse_args()
    path = Path(a.out) if Path(a.out).is_absolute() else ROOT / a.out
    doc = lm.load(path)
    if a.all or a.chapter:
        chapters = [c["id"] for c in lm.CHAPTERS] if a.all else [a.chapter]
        for ch in chapters:
            if ch not in CHAPTER_TASKS:
                raise SystemExit(f"unknown chapter {ch}")
            print(f"author {ch} ...", flush=True)
            mems = author_chapter(doc, ch)
            # 替换该章旧 memories（保留其他章）
            doc["memories"] = [m for m in doc.get("memories", []) if m.get("chapter") != ch] + mems
            lm.save(doc, path)
            print(f"  {ch}: {len(mems)} memories; total {len(doc['memories'])}", flush=True)
    if a.review:
        r = review(doc); lm.save(doc, path)
        print("review:", json.dumps({k: r.get(k) for k in ("ok", "issues", "note")}, ensure_ascii=False))
    if a.qa:
        qa = make_qa(doc)
        f = path.parent / "life_qa_v1.jsonl"
        with f.open("w", encoding="utf-8") as fp:
            for x in qa:
                fp.write(json.dumps(x, ensure_ascii=False) + "\n")
        print("qa:", len(qa), f)
    errs = lm.validate_history(doc)
    print(json.dumps({"memories": len(doc.get("memories", [])), "version": doc.get("version"), "errors": errs[:10], "path": str(path)}, ensure_ascii=False))
    return 0 if not errs else 1


if __name__ == "__main__":
    raise SystemExit(main())
