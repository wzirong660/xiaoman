#!/usr/bin/env python3
"""大脑 1.0 盲评对照：15 条新消息（不在训练集）× 旧轨回复 vs 大脑 QLoRA 回复。

- 旧轨：临时 DB 里走生产同款 turn_service.reply（不发 QQ、不写生产、关影子）；
- 大脑：本地 4bit + QLoRA adapter，走 turn_v0；
- 随机 A/B，key 单独存；给用户 blind_15.md 标“像/接住/边界”；不显示哪边是谁。
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import random
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brain import run_brain_v1 as rb  # noqa: E402
from brain.weights import load_profile  # noqa: E402

SCEN = Path(__file__).resolve().parent / "scenarios" / "blind_v1.json"
VARIANTS = ("base", "low_energy", "high_energy", "close", "distant")


def base_state() -> dict:
    return {
        "day_plan_day": "2026-12-20",
        "day_plan": {"morning": "睡到九点，赖床刷手机", "lunch": "十二点多在食堂吃的", "afternoon": "在宿舍改PPT分工表",
                     "evening": "窝着追剧、打两把游戏", "mood": "电量低但没崩，想省着点"},
        "emotion": {"label": "平稳里带点闷", "valence": 0.0, "arousal": 40, "control": 50, "cause": "没睡好、事多"},
        "energy": {"energy": 60, "energy_level": "中", "sleep_debt": 5.0},
        "agency": {"chosen": {"id": "rest", "label": "今天想歇着，随便追剧/打游戏", "when": "下午"}},
        "relationship_stage": 2, "her_action": "", "recent": [],
    }


def variant_state(v: str) -> dict:
    st = copy.deepcopy(base_state())
    if v == "low_energy":
        st["energy"] = {"energy": 18, "energy_level": "低", "sleep_debt": 8.0}
        st["emotion"].update({"label": "累，有点烦", "valence": -0.35, "control": 25})
    elif v == "high_energy":
        st["energy"] = {"energy": 86, "energy_level": "高"}
        st["emotion"].update({"label": "松快", "valence": 0.4, "control": 65})
    elif v == "close":
        st["relationship_stage"] = 3
    elif v == "distant":
        st["relationship_stage"] = 0
    return st


def _copy_db(src: Path, dst: Path) -> None:
    if dst.exists():
        dst.unlink()
    a = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    b = sqlite3.connect(str(dst))
    a.backup(b); b.close(); a.close()


def _owner_session(db: Path) -> str:
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        r = c.execute("SELECT session_id FROM messages WHERE role='user' ORDER BY id DESC LIMIT 1").fetchone()
        return r[0] if r else "default"
    finally:
        c.close()


def to_old_state(st: dict) -> dict:
    return {
        "day_plan_day": st["day_plan_day"], "day_plan": json.dumps(st["day_plan"], ensure_ascii=False),
        "energy_state": json.dumps(st["energy"], ensure_ascii=False),
        "emotion_state": json.dumps(st["emotion"], ensure_ascii=False),
        "agency_state": json.dumps(st["agency"], ensure_ascii=False),
        "relationship_stage": str(st["relationship_stage"]), "her_action": "",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", default=str(SCEN))
    ap.add_argument("--adapter", default="")
    ap.add_argument("--out", default="data/brain/blind_v1")
    ap.add_argument("--old", action="store_true", help="生成旧轨回复（临时 DB；不传则旧轨为空）")
    ap.add_argument("--old-only", action="store_true", help="只生成旧轨回复到 old.json")
    ap.add_argument("--old-file", default="", help="复用已生成的旧轨回复 json")
    a = ap.parse_args()
    out = Path(a.out) if Path(a.out).is_absolute() else ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    scen = json.loads(Path(a.scenarios).read_text(encoding="utf-8"))
    try:
        os.environ.setdefault("XIAOMAN_API_TOKEN", (Path.home() / "dafeiyu/private/xiaoman-api-token.txt").read_text().strip())
    except Exception:
        pass
    profile = load_profile()
    brain = None if a.old_only else rb.load_brain(None, a.adapter or None)
    old_rows = {}
    if a.old_file:
        old_rows = json.loads(Path(a.old_file).read_text(encoding="utf-8"))
    elif a.old or a.old_only:
        tmp = Path("/tmp/xiaoman_blind_v1.db")
        _copy_db(ROOT / "lore.db", tmp)
        owner = _owner_session(tmp)
        os.environ["XIAOMAN_DB"] = str(tmp)
        os.environ["XIAOMAN_SHADOW"] = "0"
        os.environ["XIAOMAN_CARE"] = "0"
        from infrastructure.bootstrap import configure
        configure()
        from domain import memory
        from application import turn_service
        owner_state = memory.get_state(owner)
        for i, sc in enumerate(scen):
            st = variant_state(VARIANTS[i % len(VARIANTS)])
            sid = f"blind_{sc['id']}"
            for k, v in owner_state.items():
                memory.set_state(k, v, session_id=sid)
            for k, v in to_old_state(st).items():
                memory.set_state(k, v, session_id=sid)
            try:
                rec = turn_service.reply(sc["his"], session_id=sid, now_dt=__import__("datetime").datetime(2026, 12, 20, 15, 0), trace=False)
                old_rows[sc["id"]] = rec.get("reply") or ""
            except Exception as exc:  # noqa: BLE001
                old_rows[sc["id"]] = f"__ERROR__ {type(exc).__name__}: {exc}"
    if a.old_only:
        (out / "old.json").write_text(json.dumps(old_rows, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"old_ok": sum(1 for v in old_rows.values() if v and not v.startswith("__ERROR__")), "file": str(out / "old.json")}, ensure_ascii=False))
        return 0
    model, tok = brain
    rows, key = [], {}
    for i, sc in enumerate(scen):
        st = variant_state(VARIANTS[i % len(VARIANTS)])
        out_b, raw = rb.generate_turn(model, tok, {"his": sc["his"], "context": []}, st, profile, max_tokens=480)
        old = old_rows.get(sc["id"], "")
        order = random.Random(100 + i).choice(["old_first", "brain_first"])
        brain_text = (out_b.get("reply") if out_b else raw) or ""
        if order == "old_first":
            A, B = old, brain_text; ka, kb = "old", "brain"
        else:
            A, B = brain_text, old; ka, kb = "brain", "old"
        rows.append({"id": sc["id"], "domain": sc.get("domain", ""), "his": sc["his"], "variant": VARIANTS[i % len(VARIANTS)],
                     "state": {"energy": st["energy"].get("energy"), "emotion": st["emotion"].get("label"),
                               "relationship_stage": st["relationship_stage"]},
                     "A": A, "B": B})
        key[sc["id"]] = {"A": ka, "B": kb, "brain_ok": out_b is not None, "raw": raw if out_b is None else ""}
    (out / "blind_15.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "key.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    md = ["# 大脑 1.0 盲评 · 15 条", "", "> 每条 A/B 随机；你看不出哪边是旧轨、哪边是大脑。"]
    md += ["", "每条请标：**像不像她 / 接没接住 / 边界对不对（ok/violation）/ 哪边更像她（A/B/一样）**；可以只写简评。", ""]
    for r in rows:
        md += [f"## {r['id']} · {r['domain']} · 他：{r['his']}", f"- 状态：电量 {r['state']['energy']}，情绪 {r['state']['emotion']}，关系 {r['state']['relationship_stage']}",
               f"- **A**：{r['A']}", f"- **B**：{r['B']}", "- 我的标签：像不像 A / B；接住 A / B；边界 A / B；更像她：___", ""]
    (out / "blind_15.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (out / "labels_template.json").write_text(json.dumps({r["id"]: {"like_A": "", "like_B": "", "caught_A": "", "caught_B": "",
                                                                     "boundary_A": "", "boundary_B": "", "more_like_her": "", "note": ""} for r in rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"n": len(rows), "out": str(out), "brain_ok": sum(1 for v in key.values() if v["brain_ok"]),
                      "old_ok": sum(1 for v in old_rows.values() if v and not v.startswith("__ERROR__"))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
