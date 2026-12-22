#!/usr/bin/env python3
"""每周判官趋势：把 compare_judges 的结果追加成一列，看是否在漂。

用法：
    python scripts/weekly_trend.py --append --dir logs/eval   # 由 ops/weekly-judge.sh 调
    python scripts/weekly_trend.py --show                     # 看趋势 + 漂移预警
数据：data/drift/weekly-trend.jsonl（进仓库，随 bundle 备份）
"""
from __future__ import annotations
import argparse
import json
import os
import subprocess
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
TREND = R / "data/drift/weekly-trend.jsonl"


def latest_report(d: Path) -> Path | None:
    files = sorted(d.glob("compare-judges-*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None


def git_rev() -> str:
    try:
        return subprocess.run(["git", "-C", str(R), "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
    except OSError:
        return ""


def append(report: Path) -> dict:
    d = json.loads(report.read_text(encoding="utf-8"))
    row = {"when": time.strftime("%Y-%m-%d %H:%M:%S"),
           "commit": git_rev(),
           "model": os.path.basename((d.get("model_b") or os.environ.get("XIAOMAN_OPENAI_MODEL", ""))
                                     .rstrip("/")) or "unknown",
           "mean_deepseek": d.get("mean_a"), "mean_local": d.get("mean_b"),
           "agree": d.get("agree"), "n": d.get("ok"),
           "report": report.name}
    TREND.parent.mkdir(parents=True, exist_ok=True)
    with TREND.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def load() -> list[dict]:
    if not TREND.exists():
        return []
    return [json.loads(x) for x in TREND.read_text(encoding="utf-8").splitlines() if x.strip()]


def summarize(rows: list[dict]) -> list[str]:
    out = ["| 时间 | 提交 | 本地模型 | DeepSeek | 本地 | 一致 | n |",
           "|---|---|---|---|---|---|---|"]
    for r in rows[-12:]:
        out.append(f"| {r['when']} | {r.get('commit','')} | {r.get('model','?')} | "
                   f"{r.get('mean_deepseek')} | {r.get('mean_local')} | {r.get('agree')}/{r.get('n')} | {r.get('n')} |")
    warn = []
    model = rows[-1].get("model") if rows else ""
    same = [r for r in rows if r.get("model") == model] if model else []
    if len(same) >= 2:
        last, first = same[-1], same[0]
        for k in ("mean_deepseek", "mean_local"):
            if isinstance(last.get(k), (int, float)) and isinstance(first.get(k), (int, float)):
                if abs(last[k] - first[k]) > 0.3:
                    warn.append(f"⚠️ {k} 从 {first[k]} 漂到 {last[k]}（>0.3）")
        if last.get("agree") is not None and last["agree"] < 10:
            warn.append(f"⚠️ 两判官一致度偏低：{last['agree']}/{last['n']}/20")
    if len(rows) >= 2 and rows[-1].get("model") != rows[0].get("model"):
        warn.append("ℹ️ 前后本地模型不同，跨模型不比较漂移（换模型是升级，不是漂移）")
    return out + ([""] + warn if warn else ["", "✅ 目前没有明显漂移"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--append", action="store_true")
    ap.add_argument("--dir", default="logs/eval")
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args()
    if a.append:
        d = (R / a.dir) if not Path(a.dir).is_absolute() else Path(a.dir)
        rep = latest_report(d)
        if not rep:
            print("❌ 没找到 compare-judges-*.json")
            return 1
        row = append(rep)
        print("✅ 已记录趋势：", row["when"], f"DeepSeek={row['mean_deepseek']} 本地={row['mean_local']}")
        return 0
    rows = load()
    if not rows:
        print("还没有趋势记录（等第一次周检）")
        return 0
    print("\n".join(summarize(rows)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
