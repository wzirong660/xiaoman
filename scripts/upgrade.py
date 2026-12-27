#!/usr/bin/env python3
"""候选模型 vs 现模型：同一批黄金题 → 盲选表 + 指标 + 成本/延迟。

用法：
    python scripts/upgrade.py --candidate deepseek-flash
    python scripts/upgrade.py --candidate deepseek --samples 2 --limit 10
    python scripts/upgrade.py --candidate deepseek-flash --promote   # 通过后切默认
输出：
    logs/eval/upgrade-<候选>-<时间>.md / .json（盲选表 + 原始数据）
    logs/eval/upgrade-<候选>-<时间>.key.json（甲/乙 对应关系）
说明：用临时库/临时成本目录，不碰 lore.db；不写 traces。
"""
from __future__ import annotations
import argparse
import datetime
import json
import os
import random
import sys
import tempfile
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))

TMP = Path(tempfile.mkdtemp(prefix="xiaoman-upgrade-"))
ts = None
llm = None
memory = None


def _setup():
    """临时库 + 导入运行时；模块导入时不做（方便单测 pure 函数）。"""
    global ts, llm, memory
    os.environ.setdefault("XIAOMAN_DB", str(TMP / "upgrade.db"))
    os.environ.setdefault("XIAOMAN_COST_DIR", str(TMP / "cost"))
    os.environ.setdefault("XIAOMAN_CASES_DIR", str(TMP / "cases"))
    from infrastructure.bootstrap import configure
    configure()
    import application.turn_service as _ts
    import infrastructure.llm as _llm
    from domain import memory as _mm
    ts, llm, memory = _ts, _llm, _mm


GOLDEN = R / "data/legacy-sandbox/golden-baseline.json"
OUT = R / "logs/eval"
NOW = datetime.datetime(2026, 12, 8, 20, 0)


def _ask(s: str) -> bool:
    return "？" in s or "?" in s


def _self(s: str) -> bool:
    return "我" in s


def measure(provider: str, items: list[dict], samples: int = 1) -> list[dict]:
    rows = []
    for s in range(samples):
        for i, it in enumerate(items):
            sid = f"upg_{provider}_{s}_{i}"
            memory.set_state("relationship_stage", "2", session_id=sid)
            memory.set_state("relationship_bg", "从旧号就认识，聊了很久，不是刚认识的人。", session_id=sid)
            t0 = time.time()
            guards, err = [], ""
            try:
                rec = ts.reply(it["q"], history=[], trace=False, session_id=sid,
                               direct=True, provider=provider, now_dt=NOW)
                reply = (rec.get("reply") or "").strip()
                half = rec.get("half_step") or {}
                if half.get("hit"):
                    guards.append("half_step")
                guards += [k for k in ("comfort", "plan", "image") if half.get(k)]
                err = rec.get("model_error") or ""
            except Exception as exc:  # 模型挂了也要留下证据
                reply = f"__ERROR__ {type(exc).__name__}"
                err = str(exc)[:100]
            rows.append({"q": it["q"], "golden": it["reply"], "reply": reply,
                         "latency": round(time.time() - t0, 2), "guards": guards, "error": err,
                         "sample": s})
    return rows


def metrics(rows: list[dict]) -> dict:
    ok = [r for r in rows if not r["reply"].startswith("__ERROR__")]
    lat = sorted(r["latency"] for r in ok) or [0]
    return {
        "n": len(rows),
        "avg_len": round(sum(len(r["reply"]) for r in ok) / max(1, len(ok)), 1),
        "ask_rate": round(sum(1 for r in ok if _ask(r["reply"])) / max(1, len(ok)), 2),
        "self_rate": round(sum(1 for r in ok if _self(r["reply"])) / max(1, len(ok)), 2),
        "copy_v1": sum(1 for r in ok if r["reply"] == r["golden"]),
        "guards": sum(len(r["guards"]) for r in ok),
        "errors": len(rows) - len(ok),
        "lat_avg": round(sum(lat) / len(lat), 2),
        "lat_p90": round(lat[max(0, int(len(lat) * 0.9) - 1)], 2),
    }


def cost_since(start: float) -> dict:
    total, calls = 0.0, 0
    d = Path(os.environ["XIAOMAN_COST_DIR"])
    if not d.exists():
        return {"cost": 0.0, "calls": 0}
    for p in d.glob("*.jsonl"):
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                x = json.loads(line)
            except Exception:
                continue
            if float(x.get("at") or 0) >= start:
                calls += 1
                total += float(x.get("cost") or 0)
    return {"cost": round(total, 4), "calls": calls}


def blind(cur: list[dict], cand: list[dict], seed: int = 0) -> tuple[list[dict], dict]:
    rng = random.Random(seed)
    pairs, key = [], {}
    for i, (a, b) in enumerate(zip(cur, cand)):
        flip = rng.choice((True, False))
        first, second = (b["reply"], a["reply"]) if flip else (a["reply"], b["reply"])
        pairs.append({"q": a["q"], "j_first": first, "j_second": second})
        key[str(i)] = {"q": a["q"], "甲": "candidate" if flip else "current",
                       "乙": "current" if flip else "candidate"}
    return pairs, key


def write(cand: str, cur_provider: str, cur_rows, cand_rows, cur_m, cand_m,
          cur_cost, cand_cost, pairs, key) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = OUT / f"upgrade-{cand}-{stamp}"
    def cmp(name, a, b, better="lower"):
        if better == "lower":
            mark = "✅" if b <= a else "❌"
        else:
            mark = "✅" if b >= a else "❌"
        return f"| {name} | {a} | {b} | {mark} |"
    md = [f"# 模型升级对照 · {cand}", "",
          f"- 时间：{time.strftime('%Y-%m-%d %H:%M')}",
          f"- 现模型：{cur_provider}   候选：{cand}",
          f"- 题目：黄金集 {len(cur_rows)} 轮（临时库，direct 模式）", "",
          "## 指标", "",
          "| 指标 | 现模型 | 候选 | 判断 |", "|---|---|---|---|",
          cmp("平均长度", cur_m["avg_len"], cand_m["avg_len"]),
          cmp("带追问", cur_m["ask_rate"], cand_m["ask_rate"]),
          cmp("带自己", cur_m["self_rate"], cand_m["self_rate"], "higher"),
          cmp("复读 V1", cur_m["copy_v1"], cand_m["copy_v1"]),
          cmp("兜底触发", cur_m["guards"], cand_m["guards"]),
          cmp("模型错误", cur_m["errors"], cand_m["errors"]),
          cmp("平均延迟(s)", cur_m["lat_avg"], cand_m["lat_avg"]),
          f"| 成本(¥) | {cur_cost['cost']} | {cand_cost['cost']} | "
          f"{'✅' if cand_cost['cost'] <= cur_cost['cost'] else '❌'} |", "",
          f"每轮成本：现模型 ¥{cur_cost['cost']/max(1,len(cur_rows)):.4f}，"
          f"候选 ¥{cand_cost['cost']/max(1,len(cand_rows)):.4f}", "",
          "## 盲选（请直接选甲/乙）", "",
          "| # | 他 | 甲 | 乙 | 更好 |", "|---|---|---|---|---|"]
    for i, p in enumerate(pairs):
        md.append(f"| {i+1} | {p['q']} | {p['j_first']} | {p['j_second']} |  |")
    md += ["", "> 盲选记录发我，或直接说'选甲'，我按 key 解码。", ""]
    base.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    base.with_suffix(".json").write_text(json.dumps(
        {"candidate": cand, "current": cur_provider,
         "cur": {"metrics": cur_m, "cost": cur_cost},
         "cand": {"metrics": cand_m, "cost": cand_cost},
         "rows": {"current": cur_rows, "candidate": cand_rows}}, ensure_ascii=False, indent=1), encoding="utf-8")
    base.with_name(base.name + ".key.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    return base.with_suffix(".md")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--current", default="")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--samples", type=int, default=1)
    ap.add_argument("--promote", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    _setup()
    cand = a.candidate
    if cand not in llm.MODELS:
        print(f"未知模型 {cand}；可选：{', '.join(llm.MODELS)}")
        return 2
    cur = a.current or llm.default_provider()
    if cur == cand:
        print("候选和现模型相同，先 --current 或换一个候选")
        return 2
    items = json.loads(GOLDEN.read_text(encoding="utf-8"))[:a.limit]
    t0 = time.time()
    cur_rows = measure(cur, items, a.samples)
    cur_cost = cost_since(t0)
    t1 = time.time()
    cand_rows = measure(cand, items, a.samples)
    cand_cost = cost_since(t1)
    cur_m, cand_m = metrics(cur_rows), metrics(cand_rows)
    pairs, key = blind(cur_rows, cand_rows, seed=42)
    md = write(cand, cur, cur_rows, cand_rows, cur_m, cand_m, cur_cost, cand_cost, pairs, key)
    summary = {"candidate": cand, "current": cur, "current_metrics": cur_m,
               "candidate_metrics": cand_m, "current_cost": cur_cost,
               "candidate_cost": cand_cost, "report": str(md)}
    if a.promote:
        (R / "data/model.json").write_text(json.dumps(
            {"default": cand, "since": time.strftime("%Y-%m-%d %H:%M")}, ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8")
        summary["promoted"] = cand
        print(f"已切默认模型 → {cand}（回滚：把 data/model.json 的 default 改回 {cur} 并重启服务）")
    if a.json:
        print(json.dumps(summary, ensure_ascii=False, indent=1))
    else:
        print(f"现模型 {cur}：{cur_m}")
        print(f"候选   {cand}：{cand_m}")
        print(f"成本：现 {cur_cost['cost']} / 候选 {cand_cost['cost']}")
        print(f"盲选表：{md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
