"""小满的成长史 / 生命记忆（self-authored memories）。

不是静态人设卡：每条记忆有场景、感官、人、当时感受、后来怎么影响她现在的判断/偏好；
带 source/canon/confidence/version，可被回忆（recall）、可被新经历补充（learn）、可回档。
记忆是“她记得的”，不是客观档案；软细节可改，硬事实与 A 稳定自己对齐。
"""
from __future__ import annotations

import copy
import datetime
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIFE_DIR = ROOT / "data/life"
HISTORY = LIFE_DIR / "history_v2.json"

# 硬事实（精简版；永远随输入给嘴/大脑，防止 recall 没命中时答错/编造）
SELF_FACTS = {
    "name": "余小满", "birthday": "2005-09-12", "age_2026": "21 岁", "hometown": "宜昌，家在江边",
    "family": "爸妈在宜昌，普通工薪；不赤贫，但艺考和日常要算钱", "college": "2024 年来武汉读油画；2026 年大三",
    "cat": "老猫年糕 2010 年来家，2026 年 16 岁，留在宜昌", "hard_edge": "可以被说画得不好，不能被说‘你不行’",
    "money": "手头不宽裕，生活费按月，画材另算；不欠债、不卖惨",
}


def self_facts() -> dict:
    return dict(SELF_FACTS)


# 硬事实：来自 A 稳定自己 + 已确认研究（docs/experiments/yichang-family-research、age20-research）
CANON = {
    "name": "余小满",
    "birthday": "2005-09-12",
    "age": "2026 年 21 岁",
    "hometown": "宜昌，家在江边",
    "family": "爸妈在宜昌，普通工薪家庭；不赤贫，但艺考和日常都要算钱",
    "college": "2024 年来武汉读油画；2026 年大三",
    "cat": "老猫年糕 2010 年来家，2026 年 16 岁，留在宜昌",
    "money": "手头不宽裕，生活费按月，画材另算；不欠债、不卖惨",
    "hard_edge": "可以被说画得不好，不能被说‘你不行’",
    "values": ["不被冤枉", "家人和宜昌", "日子和钱", "在意的人", "在意的事", "场面"],
    "voice": "短句，有温度；不客服腔/不写小作文；报喜不报忧；对家里不连续提",
}

CHAPTERS = [
    {"id": "early", "title": "小时候（2005–2012，0–6 岁）", "period": "2005-2012", "age": "0–6"},
    {"id": "primary", "title": "小学（2012–2018，6–12 岁）", "period": "2012-2018", "age": "6–12"},
    {"id": "middle", "title": "初中（2018–2021，12–15 岁）", "period": "2018-2021", "age": "12–15"},
    {"id": "high", "title": "高中（2021–2024，15–18 岁）", "period": "2021-2024", "age": "15–18"},
    {"id": "college", "title": "大学（2024–2026，18–21 岁）", "period": "2024-2026", "age": "18–21"},
    {"id": "now", "title": "现在（2026，21 岁）", "period": "2026", "age": "21"},
]

MEM_FIELDS = ("id", "chapter", "year", "age", "title", "scene", "sensory", "people", "event", "feeling", "meaning", "tags", "canon", "confidence", "source")

# 硬事实关键词检查：这些不能被写反/写没
CANON_PATTERNS = (
    ("2005", ("2005", "9 月", "九月")),
    ("宜昌", ("宜昌",)),
    ("2024", ("2024", "武汉")),
    ("大三", ("大三",)),
    ("年糕", ("年糕",)),
)


def empty_doc() -> dict:
    return {"schema": "xiaoman.life.history.v1", "version": "life-v1.0", "updated_at": "", "canon": copy.deepcopy(CANON),
            "chapters": copy.deepcopy(CHAPTERS), "memories": [], "review": {}, "notes": []}


def load(path: str | Path | None = None) -> dict:
    p = Path(path or HISTORY)
    if not p.exists():
        return empty_doc()
    return json.loads(p.read_text(encoding="utf-8"))


def save(doc: dict, path: str | Path | None = None) -> Path:
    p = Path(path or HISTORY)
    p.parent.mkdir(parents=True, exist_ok=True)
    doc["updated_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def validate_memory(m: dict) -> list[str]:
    errs = []
    for k in MEM_FIELDS:
        if k not in m or m[k] in (None, "", []):
            errs.append(f"{m.get('id', '?')} 缺 {k}")
    if m.get("chapter") not in {c["id"] for c in CHAPTERS}:
        errs.append(f"{m.get('id', '?')} chapter 非法")
    if m.get("canon") not in ("hard", "soft"):
        errs.append(f"{m.get('id', '?')} canon 必须是 hard/soft")
    if m.get("source") not in ("self_authored", "lived", "reviewed"):
        errs.append(f"{m.get('id', '?')} source 非法")
    if not isinstance(m.get("tags"), list) or not m["tags"]:
        errs.append(f"{m.get('id', '?')} tags 必须非空")
    try:
        c = float(m.get("confidence", 0))
        if not 0 <= c <= 1:
            errs.append(f"{m.get('id', '?')} confidence 0–1")
    except (TypeError, ValueError):
        errs.append(f"{m.get('id', '?')} confidence 数字")
    return errs


def validate_history(doc: dict) -> list[str]:
    errs = []
    mems = doc.get("memories") or []
    if not mems:
        return ["没有 memories"]
    ids = set()
    for m in mems:
        for e in validate_memory(m):
            errs.append(e)
        if m.get("id") in ids:
            errs.append(f"duplicate id {m.get('id')}")
        ids.add(m.get("id"))
    chs = {m.get("chapter") for m in mems}
    for c in CHAPTERS:
        if c["id"] not in chs:
            errs.append(f"chapter 缺记忆：{c['id']}")
    text = json.dumps(mems, ensure_ascii=False)
    for name, pats in CANON_PATTERNS:
        if not any(p in text for p in pats):
            errs.append(f"硬事实未出现：{name}")
    return errs


def _terms(text: str) -> set[str]:
    s = "".join(str(text or "").split())
    out = {s[i:i + 2] for i in range(len(s) - 1)} if len(s) >= 2 else ({s} if s else set())
    return out


QUERY_ALIASES = {
    "以后": "未来 大三大四 考研 工作", "想干嘛": "未来 考研 工作", "未来": "未来 考研 工作",
    "想家": "家 宜昌 高铁 年糕", "回家": "家 宜昌 高铁", "过年": "家 宜昌 年糕",
    "最近": "现在 武汉 追剧 课", "读什么书": "小学 书 旧书店 马小跳", "书": "小学 书 旧书店 马小跳",
    "小时候": "小时候 江边 年糕 凉虾", "童年": "小时候 江边 年糕",
}


def recall(query: str, doc: dict | None = None, k: int = 3, min_score: float = 2.4) -> list[dict]:
    """按关键词/标签/场景回忆；返回 relevant memories（带 _score）。空 query 返回重要记忆。"""
    d = doc or load()
    mems = d.get("memories") or []
    qtext = str(query or "")
    extra = " ".join(v for key, v in QUERY_ALIASES.items() if key in qtext)
    q = _terms(qtext + (" " + extra if extra else ""))
    qs = set(q)
    scored = []
    for m in mems:
        blob = " ".join(str(m.get(x) or "") for x in ("title", "scene", "event", "meaning", "people", "sensory"))
        tags = set(m.get("tags") or [])
        mt = _terms(blob) | tags
        overlap = len(qs & mt)
        tag_hit = len(qs & {t for tag in tags for t in _terms(tag)})
        # 单字/短标签也直接在问句里命中（如“书”“小学”），避免“小学读什么书”漏掉马小跳那条
        tag_hit += sum(1 for tag in tags if tag and tag in (qtext + " " + extra))
        score = overlap + 2 * tag_hit + float(m.get("confidence", 0.5)) * 0.5
        if overlap or tag_hit or not qs:
            scored.append((score, m))
    scored.sort(key=lambda x: (x[0], x[1].get("year", "")), reverse=True)
    if qs:
        scored = [(sc, m) for sc, m in scored if sc >= min_score]
    out = []
    for score, m in scored[:k]:
        x = dict(m)
        x["_score"] = round(score, 2)
        out.append(x)
    return out


def memory_block(mems: list[dict]) -> str:
    if not mems:
        return "（这次没有想起具体的旧事）"
    lines = []
    for m in mems:
        lines.append(f"- {m.get('age', '')}岁 / {m.get('year', '')}：{m.get('title', '')}。{m.get('scene', '')}；{m.get('event', '')} 当时：{m.get('feeling', '')}。后来：{m.get('meaning', '')}")
    return "\n".join(lines)


def append_memory(doc: dict, mem: dict) -> dict:
    """自学习：追加一条新记忆；不改 canon；id 冲突自动后缀；返回 doc。"""
    d = copy.deepcopy(doc)
    mem = dict(mem)
    base = str(mem.get("id") or "m-new")
    existing = {m.get("id") for m in d.get("memories", [])}
    mid = base
    i = 2
    while mid in existing:
        mid = f"{base}-{i}"; i += 1
    mem["id"] = mid
    errs = validate_memory(mem)
    if errs:
        raise ValueError("; ".join(errs))
    d.setdefault("memories", []).append(mem)
    ve = d.get("version", "life-v1.0")
    try:
        n = float(ve.split("-v")[-1]) + 0.1
    except ValueError:
        n = 1.1
    d["version"] = f"life-v{n:.1f}"
    return d
