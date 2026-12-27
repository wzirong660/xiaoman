#!/usr/bin/env python3
"""夜间 curation dry-run（②）：从语气/真实聊天里挑候选，只写不训。

读：
  data/voice/private_pairs.jsonl          较早真实聊天（可训练候选）
  data/voice/private_recent_holdout.jsonl 最近 3 天（留出）
  data/voice/her_pairs.jsonl              风格卡（她的声音种子）
写：
  data/curation/<day>.jsonl               每日候选 + holdout + reject
  data/curation/seed.jsonl                风格卡候选
  data/curation/manifest.json / report.md
  logs/nightly/<day>-curation.md          可读摘要（gitignore）
不：
  不训练、不写 lore.db、不调 LLM、不发 QQ、不改生产。
规则（dry-run 版本；后续接 像/不像、结果/后悔、guard 改写、judgment 日志）：
  - 最近 3 天：holdout，不训练（known bad 会标 reject）
  - known bad（用户点过的怪话）：reject
  - 较早真实聊天 + 风格卡：candidate
  - 公开人类语料：只做节奏参照，不进她的声音候选（另在 docs/112）
  - 没有标签/结果/改写对照时，tendency/judgment 先不硬造（report 里标 0）
"""
from __future__ import annotations
import argparse, collections, datetime, json
from pathlib import Path

R = Path(__file__).resolve().parents[1]
VOICE = R / "data/voice"
OUT = R / "data/curation"
NIGHT = R / "logs/nightly"
RATINGS = Path.home() / "dafeiyu/logs/ratings"

# 用户明确点过的“不像/怪”的话（防再进训练；只做 dry-run 规则）
KNOWN_BAD = (
    "收摊前", "别操心", "九点多起的", "手机震才看见你", "画进去了没看手机",
    "空着肚子", "刚坐下没多久", "别又刷手机刷到两点",
)


def _known_bad(pair: dict) -> str:
    t = (pair.get("u") or "") + "|" + (pair.get("a") or "")
    for w in KNOWN_BAD:
        if w in t:
            return w
    return ""


def _day(pair: dict) -> str:
    at = pair.get("at")
    if not at:
        return "seed"
    try:
        return datetime.datetime.fromtimestamp(float(at)).date().isoformat()
    except Exception:
        return "unknown"


def _row(pair: dict, *, kind: str, source: str, day: str, decision: str, reason: str,
         confidence: float, selected_by: list[str], tags: list[str] | None = None) -> dict:
    split = {"select": "candidate", "holdout": "holdout", "reject": "rejected"}[decision]
    chosen = {"u": pair.get("u", ""), "a": pair.get("a", "")} if decision != "reject" else None
    rejected = {"u": pair.get("u", ""), "a": pair.get("a", "")} if decision == "reject" else None
    return {
        "kind": kind, "source": source, "visibility": "private" if source != "public" else "public",
        "day": day, "decision": decision, "split": split, "selected": decision == "select",
        "chosen": chosen, "rejected": rejected, "reason": reason, "confidence": confidence,
        "selected_by": selected_by, "tags": tags or [],
    }


def load_ratings() -> list[dict]:
    """聊天里用户点过的好/差评（adapter 已经存本机；这里只读）。"""
    out = []
    try:
        files = sorted(RATINGS.glob("*.jsonl"))
    except Exception:
        files = []
    for f in files:
        try:
            for line in f.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                d = json.loads(line)
                at = d.get("at")
                day = datetime.datetime.fromtimestamp(float(at)).date().isoformat() if at else f.stem
                out.append({"u": d.get("his", "") or "", "a": d.get("reply", "") or "",
                            "verdict": str(d.get("verdict") or ""), "day": day, "at": at})
        except Exception:
            continue
    return out


def apply_ratings(rows: list[dict], ratings: list[dict] | None) -> tuple[list[dict], dict]:
    """把聊天里的好/差评贴到候选行：bad -> reject；good -> 标签/提高 confidence（holdout 仍 holdout）。"""
    st = {"good": 0, "bad": 0, "matched": 0, "added": 0}
    if not ratings:
        return rows, st
    holdout_days = {r["day"] for r in rows if r["source"] == "real_chat" and r["decision"] == "holdout"}
    idx = {}
    for i, r in enumerate(rows):
        d = r.get("chosen") or r.get("rejected") or {}
        if d.get("u") and d.get("a"):
            idx[(d["u"], d["a"])] = i
    for rt in ratings:
        verdict = rt.get("verdict")
        if verdict not in ("good", "bad"):
            continue
        u, a, day = rt.get("u", ""), rt.get("a", ""), rt.get("day", "")
        st[verdict] += 1
        key = (u, a)
        if key in idx:
            r = rows[idx[key]]
            r.setdefault("tags", []).append("rated_" + verdict)
            r["selected_by"] = list(dict.fromkeys([*(r.get("selected_by") or []), "feedback:" + verdict]))
            st["matched"] += 1
            if verdict == "bad":
                r.update({"decision": "reject", "split": "rejected", "selected": False,
                          "reason": "user_rated_bad", "confidence": 0.0,
                          "chosen": None, "rejected": {"u": u, "a": a}})
            else:
                if r["decision"] != "reject":
                    r["confidence"] = max(float(r.get("confidence") or 0), 0.85)
        else:
            if verdict == "bad":
                decision, reason, conf = "reject", "user_rated_bad", 0.0
            elif day in holdout_days:
                decision, reason, conf = "holdout", "user_rated_good; recent 3 days holdout", 0.85
            else:
                decision, reason, conf = "select", "user_rated_good", 0.85
            r = _row({"u": u, "a": a, "at": rt.get("at")}, kind="voice", source="chat_rating", day=day,
                     decision=decision, reason=reason, confidence=conf,
                     selected_by=["feedback:" + verdict], tags=["chat_rating", "rated_" + verdict])
            rows.append(r); idx[key] = len(rows) - 1; st["added"] += 1
    return rows, st


def curate(older: list[dict], recent: list[dict], style: list[dict], ratings: list[dict] | None = None) -> list[dict]:
    rows: list[dict] = []
    for p in older:
        bad = _known_bad(p)
        d = _day(p)
        if bad:
            rows.append(_row(p, kind="voice", source="real_chat", day=d, decision="reject",
                             reason=f"known_bad:{bad}", confidence=0.0, selected_by=["rule:known_bad"], tags=["known_bad"]))
        else:
            rows.append(_row(p, kind="voice", source="real_chat", day=d, decision="select",
                             reason="clean real pair; older than 3 days", confidence=0.62,
                             selected_by=["rule:clean", "rule:older_than_3d"], tags=["real_chat"]))
    for p in recent:
        bad = _known_bad(p)
        d = _day(p)
        if bad:
            rows.append(_row(p, kind="voice", source="real_chat", day=d, decision="reject",
                             reason=f"known_bad:{bad}", confidence=0.0, selected_by=["rule:known_bad"], tags=["known_bad"]))
        else:
            rows.append(_row(p, kind="voice", source="real_chat", day=d, decision="holdout",
                             reason="recent 3 days holdout; eval only", confidence=0.0,
                             selected_by=["rule:recent_holdout"], tags=["holdout"]))
    for p in style:
        bad = _known_bad(p)
        if bad:
            rows.append(_row(p, kind="voice", source="style_card", day="seed", decision="reject",
                             reason=f"known_bad:{bad}", confidence=0.0, selected_by=["rule:known_bad"], tags=["known_bad"]))
        else:
            rows.append(_row(p, kind="voice", source="style_card", day="seed", decision="select",
                             reason="curated style card; her voice seed", confidence=0.65,
                             selected_by=["rule:style_card"], tags=["style_card"]))
    rows, _ = apply_ratings(rows, ratings)
    return rows


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows) + ("\n" if rows else ""), encoding="utf-8")


def run(out_dir: Path | None = None, night_dir: Path | None = None) -> dict:
    out_dir = out_dir or OUT
    night_dir = night_dir or NIGHT
    def load(name):
        p = VOICE / name
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []
    older = load("private_pairs.jsonl"); recent = load("private_recent_holdout.jsonl"); style = load("her_pairs.jsonl")
    ratings = load_ratings()
    rows = curate(older, recent, style, ratings)
    fb = {"good": sum(1 for r in ratings if r.get("verdict") == "good"),
          "bad": sum(1 for r in ratings if r.get("verdict") == "bad")}
    by_day: dict[str, list[dict]] = collections.defaultdict(list)
    for r in rows:
        by_day[r["day"] if r["source"] != "style_card" else "seed"].append(r)
    out_dir.mkdir(parents=True, exist_ok=True)
    for day, rs in sorted(by_day.items()):
        _write_jsonl(out_dir / f"{day}.jsonl", rs)
        if day != "seed":
            lines = [f"# 夜间 curation · {day}（dry-run）", "",
                     "> 只写不训；最近 3 天 holdout；known_bad reject；较早真实聊天 candidate。", ""]
            for r in rs:
                d = r["chosen"] if r["chosen"] else r["rejected"]
                if d:
                    lines.append(f"- [{r['decision']}] {r['reason']} | 他：{d['u'][:40]} / 她：{d['a'][:50]}")
            night_dir.mkdir(parents=True, exist_ok=True)
            (night_dir / f"{day}-curation.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    # 汇总
    kind_c = collections.Counter(r["kind"] for r in rows)
    dec_c = collections.Counter(r["decision"] for r in rows)
    src_c = collections.Counter(r["source"] for r in rows)
    day_c = collections.Counter(r["day"] for r in rows)
    manifest = {
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "purpose": "② nightly curation dry-run；只写不训、不进生产",
        "counts": {"rows": len(rows), "kinds": dict(kind_c), "decisions": dict(dec_c),
                   "sources": dict(src_c), "days": dict(day_c),
                   "candidate": dec_c.get("select", 0), "holdout": dec_c.get("holdout", 0),
                   "rejected": dec_c.get("reject", 0)},
        "tendency": {"rows": 0, "why": "还没有像/不像标签或 guard 改写对照；不硬造"},
        "thinking": {"rows": 0, "why": "生产思考日志未接；① 的离线模拟不进训练"},
        "memory": {"note": "A 记忆出口仍由 nightly 负责；C 不重复"},
        "dream": {"note": "D synthetic 出口未接；不进事实/训练"},
        "holdout_days": sorted({r["day"] for r in rows if r["decision"] == "holdout" and r["day"] != "seed"}),
        "known_bad": list(KNOWN_BAD),
        "feedback": {"source": "~/dafeiyu/logs/ratings（聊天中用户点好/差评，本机只读）",
                     "good": fb.get("good", 0), "bad": fb.get("bad", 0),
                     "applied_in_rows": sum(1 for r in rows if any(str(t).startswith("rated_") for t in (r.get("tags") or [])))},
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    lines = ["# 夜间 curation dry-run 报告", "", f"生成：{manifest['created']}", "",
             "> 只写不训；不进生产；private 只本机。", "",
             f"- 总行：{len(rows)}；candidate **{dec_c.get('select',0)}** / holdout **{dec_c.get('holdout',0)}** / reject **{dec_c.get('reject',0)}**",
             f"- 来源：{dict(src_c)}", f"- 决策：{dict(dec_c)}", f"- 按天：{dict(sorted(day_c.items()))}",
             f"- holdout 日：{manifest['holdout_days']}", "",
             "## 规则", "",
             f"- known_bad：{list(KNOWN_BAD)}",
             "- 较早真实聊天（private_pairs, 30）+ 风格卡（39）→ candidate；",
             "- 最近 3 天（private_recent_holdout, 48）→ holdout（known bad 标 reject）；",
             "- 公开人类语料只做节奏参照，不进她的声音候选；",
             "- 聊天中用户点过的好/差评（~/dafeiyu/logs/ratings）已接入：bad→reject，good→标签/confidence（近期仍 holdout）；",
             "- tendency/judgment 暂无标签/日志，不硬造；memory 仍由 nightly；dream 未接。", "",
             "## 不选/为什么（12-17/12-18 及 known bad）", ""]
    for r in rows:
        if r["day"] in ("2026-12-17", "2026-12-18") or r["decision"] == "reject":
            d = r["chosen"] or r["rejected"] or {}
            lines.append(f"- {r['day']} [{r['decision']}] {r['reason']} | 他：{d.get('u','')[:32]} / 她：{d.get('a','')[:40]}")
    (out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="只打印统计，不写文件")
    a = ap.parse_args()
    if a.dry:
        print(json.dumps({"note": "dry: no write"}, ensure_ascii=False)); return 0
    print(json.dumps(run(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
