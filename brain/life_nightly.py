#!/usr/bin/env python3
"""夜间回忆：从最近真实对话里挑“值得记的” → life_learn → 追加软记忆；版本化 + 回档快照。

只读 lore.db（不写 DB）；只写 data/life（软记忆）；不接生产/不发 QQ。
默认 dry-run；--apply 才写；写入前先留旧版快照（不是写完再拷）；--rollback 恢复最近快照。
用法：python brain/life_nightly.py --limit 20 [--apply] | --rollback | --list-archives
"""
from __future__ import annotations

import argparse
import datetime
import json
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brain import life_learn as ll  # noqa: E402
from brain import life_memory as lm  # noqa: E402


def _scan_dialogue(db: str | Path, limit: int = 20, after_id: int = 0) -> tuple[list[dict], int]:
    """扫 id>after_id 的新消息；排除 V4 canary 轮；返回 (rows, max_seen_id)。"""
    c = sqlite3.connect(f"file:{Path(db)}?mode=ro", uri=True)
    try:
        try:
            rows = c.execute("SELECT id,session_id,role,content,at,meta,request_id FROM messages WHERE id>? ORDER BY id DESC LIMIT ?",
                             (int(after_id), max(limit * 2, 40))).fetchall()
        except sqlite3.OperationalError:   # 旧库/测试库没有 meta/request_id
            r0 = c.execute("SELECT id,session_id,role,content,at FROM messages WHERE id>? ORDER BY id DESC LIMIT ?",
                           (int(after_id), max(limit * 2, 40))).fetchall()
            rows = [(a, b, cc, d, e, "", "") for a, b, cc, d, e in r0]
    except Exception:
        rows = []
    finally:
        c.close()
    max_seen = max([int(r[0]) for r in rows], default=int(after_id))
    canary_rids = {r[6] for r in rows if r[6] and str(r[5] or "").find("v4_canary") >= 0}
    out = []
    for mid, sid, role, content, at, meta, rid in reversed(rows):
        if role not in ("user", "assistant") or not content:
            continue
        if rid and rid in canary_rids:
            continue
        if role == "assistant" and "v4_canary" in str(meta or ""):
            continue
        out.append({"id": int(mid), "session_id": sid, "role": role, "content": str(content), "at": str(at)})
    return out[-limit:], max_seen


def recent_dialogue(db: str | Path, limit: int = 20, after_id: int = 0) -> list[dict]:
    """最近真实对话；排除 V4 canary 轮；after_id 用于夜间增量水位。"""
    return _scan_dialogue(db, limit, after_id)[0]


def state_path(out: str | Path | None = None) -> Path:
    return (Path(out).parent if out else lm.HISTORY.parent) / "nightly_state.json"


def load_watermark(out: str | Path | None = None) -> int:
    try:
        return int(json.loads(state_path(out).read_text(encoding="utf-8")).get("last_id", 0))
    except Exception:
        return 0


def save_watermark(out: str | Path | None, last_id: int, version: str = "") -> None:
    p = state_path(out); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"last_id": int(last_id), "version": version,
                             "updated_at": datetime.datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False, indent=1),
                 encoding="utf-8")


def event_text(rows: list[dict]) -> str:
    lines = []
    for r in rows:
        who = "他" if r["role"] == "user" else "小满"
        lines.append(f"{who}：{r['content'][:160]}")
    return "最近真实对话（仅作回忆素材，不要全部复述）：\n" + "\n".join(lines)


def list_archives(out: str | Path | None = None) -> list[Path]:
    arch = (Path(out).parent if out else lm.HISTORY.parent) / "archive"
    return sorted(arch.glob("history_before_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)


def snapshot(out: str | Path, tag: str = "") -> Path | None:
    p = Path(out)
    if not p.exists():
        return None
    arch = p.parent / "archive"; arch.mkdir(parents=True, exist_ok=True)
    doc = lm.load(p)
    old_ver = str(doc.get("version", "life-v2.0"))
    f = arch / f"history_before_{old_ver}_{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}{('_' + tag) if tag else ''}.json"
    shutil.copyfile(p, f)
    return f


def rollback_latest(out: str | Path | None = None) -> dict:
    p = Path(out or lm.HISTORY)
    archs = list_archives(p)
    if not archs:
        return {"ok": False, "reason": "no_archive"}
    snap = snapshot(p, tag="rollback")
    target = archs[0]
    shutil.copyfile(target, p)
    return {"ok": True, "restored": target.name, "before_rollback": snap.name if snap else "", "version": lm.load(p).get("version", "")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "lore.db"))
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--apply", action="store_true", help="真正写入；默认 dry-run")
    ap.add_argument("--rollback", action="store_true", help="恢复最近一份 history_before_*.json")
    ap.add_argument("--list-archives", action="store_true")
    ap.add_argument("--out", default=str(lm.HISTORY))
    ap.add_argument("--after-id", type=int, default=None, help="只处理 id>after_id（默认读 data/life/nightly_state.json 水位）")
    a = ap.parse_args()
    out = Path(a.out) if Path(a.out).is_absolute() else ROOT / a.out
    if a.list_archives:
        print(json.dumps([p.name for p in list_archives(out)], ensure_ascii=False)); return 0
    if a.rollback:
        r = rollback_latest(out); print(json.dumps(r, ensure_ascii=False)); return 0 if r.get("ok") else 1
    after = a.after_id if a.after_id is not None else load_watermark(out)
    rows, max_seen = _scan_dialogue(a.db, a.limit, after)
    if not rows:
        if a.apply and max_seen > after:
            save_watermark(out, max_seen, lm.load(out).get("version", "") if out.exists() else "")
        print(json.dumps({"apply": a.apply, "skip": True, "why": "no_new_dialogue", "after_id": after, "max_seen": max_seen}, ensure_ascii=False)); return 0
    doc = lm.load(out)
    tmp = out.with_name(out.stem + ".pending.json") if a.apply else out
    r = ll.learn_event(event_text(rows), doc=doc, dry_run=not a.apply, out=str(tmp))
    rec = {"at": datetime.datetime.now().isoformat(timespec="seconds"), "n_dialogue": len(rows),
           "apply": a.apply, "skip": r["skip"], "why": r.get("why", ""),
           "memory": r.get("memory"), "version": r.get("version", doc.get("version"))}
    if a.apply:
        if r["skip"]:
            try: tmp.unlink()
            except FileNotFoundError: pass
        else:
            snap = snapshot(out)
            tmp.replace(out)
            rec["archive"] = snap.name if snap else ""
        save_watermark(out, max_seen, lm.load(out).get("version", ""))
        rec["after_id"] = max_seen
    log = ROOT / "logs/life"; log.mkdir(parents=True, exist_ok=True)
    (log / f"life-nightly-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: rec[k] for k in ("apply", "skip", "why", "version")} | {"memory_title": (rec["memory"] or {}).get("title", "")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
