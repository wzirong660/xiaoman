#!/usr/bin/env python3
"""重建语料卡：用他本人打过分的老数据（黄金集 + 好恶票）替换掉大部分"零自我"的卡。

背景：旧卡 38 张里 37 张没有"自己"（中位 5 个字），模型会逐字抄（"在的"）。
老数据里的回复是他亲手打 4.5–5 分的，拿来当语感卡更接近他的口味。

用法：
    python scripts/curate_style_cards.py            # 预览
    python scripts/curate_style_cards.py --write    # 覆盖 data/style-cards.curated.jsonl
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path

R = Path(__file__).resolve().parents[1]
GOLDEN = R / "data/legacy-sandbox/golden-baseline.json"
VOTES = R / "data/legacy-sandbox/votes.jsonl"
OUT = R / "data/style-cards.curated.jsonl"

SCENES = ("greeting", "confused", "boundary", "care", "tease", "plan", "daily", "comfort", "happy", "short")


def scene_of(his: str) -> str:
    t = his or ""
    if any(k in t for k in ("认识我吗", "咋加上的", "怎么加", "认识一下", "我们怎么认识")):
        return "confused"
    if any(k in t for k in ("hello", "嗨", "在吗", "早", "晚安")):
        return "greeting"
    if any(k in t for k in ("照片", "见面", "过去", "来武汉", "出来")):
        return "boundary"
    if any(k in t for k in ("累", "难受", "烦", "撑", "心情", "关心")):
        return "care"
    if any(k in t for k in ("傻", "笨", "冷淡", "嫌", "烦不烦")):
        return "tease"
    if any(k in t for k in ("明天", "周末", "有空", "几点", "课")):
        return "plan"
    return "daily"


def stage_of(scene: str) -> int:
    return 0 if scene in ("greeting", "confused", "boundary") else 1


def load_old() -> list[dict]:
    if not OUT.exists():
        return []
    return [json.loads(x) for x in OUT.read_text(encoding="utf-8").splitlines() if x.strip()]


def candidates() -> list[dict]:
    out = []
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    for x in golden:
        out.append({"his": x["q"], "her": x["reply"], "score": int((x.get("score") or {}).get("human", 5)), "source": "golden"})
    for line in VOTES.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        v = json.loads(line)
        if v.get("vote") != "good":
            continue
        reply = " ".join(str(v.get("reply", "")).split())
        out.append({"his": v.get("his", ""), "her": reply, "score": 4, "source": "vote"})
    return out


def ok(c: dict) -> bool:
    h, r = (c["his"] or "").strip(), (c["her"] or "").strip()
    if not h or not r or h == r:
        return False
    if not (2 <= len(r) <= 40):
        return False
    if "\n" in r or "|" in r:
        return False
    return True


HAND = [
    ("greeting", "在吗", "在。怎么啦"),
    ("greeting", "在干嘛", "刷手机呢，你呢"),
    ("greeting", "你好", "嗨，怎么啦"),
    ("short", "最近怎么样", "还行，刚下课。你呢"),
    ("comfort", "我有点撑不住", "先别硬撑，说给我听"),
    ("comfort", "我难受", "我在，慢慢说"),
    ("care", "累死了", "我也累。你今天怎么这么长"),
    ("care", "今天好累", "我也累。你干啥了"),
    ("happy", "我有个好消息", "说来听听，什么好事"),
    ("daily", "今天怎么样", "就那样，刚下课"),
    ("daily", "吃了吗", "吃了，食堂。你呢"),
]


def build() -> list[dict]:
    old = load_old()
    old_by_scene: dict[str, list[dict]] = {}
    for x in old:
        old_by_scene.setdefault(x.get("scene", "daily"), []).append(x)

    picked: dict[str, list[dict]] = {s: [] for s in SCENES}
    seen = set()
    for c in sorted(candidates(), key=lambda x: -x["score"]):
        if c.get("source") == "golden":
            continue          # 黄金集只做评测，不进提示词（否则 bench 是循环论证）
        if not ok(c):
            continue
        scene = scene_of(c["his"])
        key = (c["his"].strip(), c["her"].strip())
        if key in seen:
            continue
        seen.add(key)
        picked[scene].append({
            "his": c["his"].strip(), "her": c["her"].strip(), "scene": scene,
            "stage": stage_of(scene), "source": c["source"], "score": c["score"],
        })

    cards = []
    idx = 0
    for scene in SCENES:
        rows = picked.get(scene) or []
        if not rows:
            # 这个场景没有好样本：保留旧卡（旧卡本身也来自整理过的聊天，至少不编）
            rows = [{"his": x.get("his", ""), "her": x.get("her", ""), "scene": scene,
                     "stage": x.get("stage", stage_of(scene)), "source": "legacy", "score": 3}
                    for x in old_by_scene.get(scene, [])]
        # 手写的几张（补场景，不来自旧数据）
        for hscene, hhis, hher in HAND:
            if hscene == scene:
                rows.append({"his": hhis, "her": hher, "scene": scene,
                             "stage": stage_of(scene), "source": "hand", "score": 4})
        # 新卡不够 3 张的场景，把旧卡也并进来（旧卡至少不编，只是偏短）
        if not rows:
            for x in old_by_scene.get(scene, []):
                if x.get("source") == "golden":
                    continue
                if all(x.get("his") != r["his"] for r in rows):
                    rows.append({"his": x.get("his", ""), "her": x.get("her", ""), "scene": scene,
                                 "stage": x.get("stage", stage_of(scene)), "source": "legacy", "score": 3})
        # 旧卡在"confused"场景有特意写好的边界答案，保留至少一条
        if scene == "confused" and old_by_scene.get(scene) and not any(
                "你加的我" in r["her"] for r in rows):
            rows.append({"his": old_by_scene[scene][0].get("his", ""),
                         "her": old_by_scene[scene][0].get("her", ""), "scene": scene,
                         "stage": 0, "source": "legacy", "score": 3})
        for r in rows:
            idx += 1
            cards.append({"id": f"cur-{idx:03d}", "scene": scene, "stage": r["stage"],
                          "his": r["his"], "her": r["her"], "usage": "curated",
                          "use": ["rhythm"], "content_policy": "style_only_no_fact",
                          "source": r["source"], "score": r["score"]})
    return cards


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    cards = build()
    by_scene: dict[str, int] = {}
    for c in cards:
        by_scene[c["scene"]] = by_scene.get(c["scene"], 0) + 1
    print(f"共 {len(cards)} 张：{by_scene}")
    for c in cards[:5]:
        print(f"  [{c['scene']}/{c['source']}] {c['his']} → {c['her']}")
    if a.write:
        OUT.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in cards) + "\n", encoding="utf-8")
        print("已写入", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
