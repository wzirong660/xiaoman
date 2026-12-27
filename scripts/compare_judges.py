#!/usr/bin/env python3
"""同一批回复，用两个不同族的判官打分，看差多少。

用法：
    python scripts/compare_judges.py --a deepseek --b openai --limit 20
    本地 MLX 判官：先起 ./scripts/local_mlx.sh serve，再
    XIAOMAN_OPENAI_BASE=http://127.0.0.1:8780/v1 XIAOMAN_OPENAI_MODEL=mlx-local \
      python scripts/compare_judges.py --a deepseek --b openai

输出：均值、差值、一致性、分歧样例；存 logs/eval/compare-judges-*.{json,md}
"""
from __future__ import annotations
import argparse
import importlib.util
import json
import os
import sys
import tempfile
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
TMP = Path(tempfile.mkdtemp(prefix="xiaoman-cj-"))
os.environ.setdefault("XIAOMAN_DB", str(TMP / "db.sqlite"))
os.environ.setdefault("XIAOMAN_CASES_DIR", str(TMP / "cases"))
os.environ.setdefault("XIAOMAN_COST_DIR", str(TMP / "cost"))


def _probes() -> list[str]:
    spec = importlib.util.spec_from_file_location("humanity_eval", R / "scripts/humanity_eval.py")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return list(mod.PROBES)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", default="deepseek")
    ap.add_argument("--b", default="openai")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--model", default="deepseek-pro")
    ap.add_argument("--save-replies", default="", help="把生成好的回复存成 JSON，供另一个判官复用")
    ap.add_argument("--replies", default="", help="只判分不生成：复用 save-replies 的同一批回复")
    a = ap.parse_args()
    from infrastructure.bootstrap import configure; configure()
    from application.turn_service import reply as turn_reply
    from domain import humanity

    if a.replies:
        sampled = json.loads(Path(a.replies).read_text(encoding="utf-8"))
        probes = [x["q"] for x in sampled][:a.limit]
        given = [x["reply"] for x in sampled][:a.limit]
    else:
        probes = _probes()[:a.limit]
        given = None
    rows = []
    for i, q in enumerate(probes):
        if given is not None:
            reply = given[i]
        else:
            r = turn_reply(q, session_id=f"cj-{i}", provider=a.model, trace=False, direct=True,
                           request_id=f"cj-{i}")
            reply = (r.get("reply") or "").strip()
        out = {"q": q, "reply": reply}
        for name, prov in (("a", a.a), ("b", a.b)):
            mode = "daily" if given is not None else (r.get("mode") or "daily")
            j = humanity.review(reply, q, mode=mode, provider=prov, stage=2)
            out[name] = {"score": j.get("score"), "failed": bool(j.get("failed")),
                         "issues": j.get("issues") or [], "note": j.get("note", "")}
        rows.append(out)
        print(f"{i+1:2d}/{len(probes)}  A={out['a']['score']} B={out['b']['score']}  {q} → {reply[:30]!r}",
              flush=True)
    if a.save_replies:
        Path(a.save_replies).write_text(json.dumps([{"q": x["q"], "reply": x["reply"]} for x in rows],
                                                   ensure_ascii=False, indent=1), encoding="utf-8")
        print("已保存回复：", a.save_replies)
    ok = [x for x in rows if not x["a"]["failed"] and not x["b"]["failed"]]
    def mean(k):
        vals = [x[k]["score"] for x in ok if isinstance(x[k]["score"], int)]
        return round(sum(vals) / len(vals), 2) if vals else None
    agree = sum(1 for x in ok if x["a"]["score"] == x["b"]["score"])
    big = [x for x in ok if abs((x["a"]["score"] or 0) - (x["b"]["score"] or 0)) >= 2]
    res = {"when": time.strftime("%Y-%m-%d %H:%M"), "a": a.a, "b": a.b,
           "model_a": os.environ.get("XIAOMAN_JUDGE_MODEL", "") or "default",
           "model_b": os.environ.get("XIAOMAN_OPENAI_MODEL", ""), "n": len(rows),
           "ok": len(ok), "failed_a": sum(1 for x in rows if x["a"]["failed"]),
           "failed_b": sum(1 for x in rows if x["b"]["failed"]),
           "mean_a": mean("a"), "mean_b": mean("b"), "agree": agree,
           "big_gap": len(big), "rows": rows}
    EVAL = R / "logs/eval"; EVAL.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (EVAL / f"compare-judges-{stamp}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    md = [f"# 判官对照：{a.a} vs {a.b}", "",
          f"- 时间：{res['when']}，回复模型：{a.model}，n={res['n']}（有效 {res['ok']}）",
          f"- **均分**：{a.a} = {res['mean_a']}，{a.b} = {res['mean_b']}（差 {round((res['mean_b'] or 0)-(res['mean_a'] or 0),2)}）",
          f"- 完全一致：{agree}/{len(ok)}；分歧 ≥2 分：{res['big_gap']} 条", "",
          "## 分歧样例", "", "| 他说 | 回复 | A | B |", "|---|---|---|---|"]
    for x in big[:10]:
        md.append(f"| {x['q']} | {x['reply'][:40]} | {x['a']['score']} | {x['b']['score']} |")
    (EVAL / f"compare-judges-{stamp}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\n{a.a}={res['mean_a']}  {a.b}={res['mean_b']}  一致 {agree}/{len(ok)}")
    print("报告：", (EVAL / f"compare-judges-{stamp}.md").relative_to(R))
    return 0 if res["failed_a"] == 0 and res["failed_b"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
