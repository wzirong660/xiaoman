#!/usr/bin/env python3
"""判官门禁：探针/真实对话 → 生产路径回复 → LLM 判官打分 → 和基线比较。

用法：
    python scripts/judge_gate.py                       # 20 探针，和基线比
    python scripts/judge_gate.py --source real         # 生产库真实对话
    python scripts/judge_gate.py --update-baseline     # 把这次结果设为新基线
    python scripts/judge_gate.py --repeat 3            # 同批探针跑 3 次，量判官自身方差
    python scripts/judge_gate.py --with-fabrication    # 加穿帮判官（只判形式测不到编造）

三条硬规则（都是踩过坑之后加的）：
1. 判官调用失败不再算 3 分：failed>0 直接 exit 1，快照的 mean 写 null。
   曾经 20 次调用全失败，快照记下"均分 3.0"，被当成真实测量写进文档。
2. 基线缺失时不自建基线：缺基线就报"没有基线，无法判定"，除非显式 --update-baseline。
   曾经 logs/eval/ 不入库，换台机器第一次跑必过并把当场分数设成基线。
3. 每个探针独立 session：曾经 20 题共用一个 session，后面的题带着前面 19 轮的上下文，
   打分顺序依赖、样本不独立，均值没有统计意义。
"""
from __future__ import annotations
import argparse
import importlib.util
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
TMP = Path(tempfile.mkdtemp(prefix="xiaoman-judge-"))
os.environ.setdefault("XIAOMAN_DB", str(TMP / "judge.db"))
os.environ.setdefault("XIAOMAN_CASES_DIR", str(TMP / "cases"))
os.environ.setdefault("XIAOMAN_COST_DIR", str(TMP / "cost"))

EVAL = R / "logs/eval"
BASELINE = EVAL / "judge-baseline.json"
REFERENCE = [R / "data/human-chat/human_profile.md"]


def _probes() -> list[str]:
    spec = importlib.util.spec_from_file_location("humanity_eval", R / "scripts/humanity_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return list(mod.PROBES)


def _git() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=R,
                              capture_output=True, text=True).stdout.strip() or "nogit"
    except Exception:
        return "nogit"


def _dirty() -> bool:
    """工作区脏不脏。基线曾经记在一个和实际代码对不上的 commit 上，就是因为没记这个。"""
    try:
        out = subprocess.run(["git", "status", "--porcelain"], cwd=R,
                             capture_output=True, text=True).stdout.strip()
        return bool(out)
    except Exception:
        return True


def _missing_reference() -> list[str]:
    out = []
    for p in REFERENCE:
        if not p.exists():
            try:
                out.append(str(p.relative_to(R)))
            except ValueError:
                out.append(str(p))
    return out


def _judge_family_warn(gen: str, judge: str) -> None:
    if gen.split("-")[0] == judge.split("-")[0]:
        print(f"⚠️  判官({judge})和被评模型({gen})同族——同族自评会系统性抬高分数。"
              f"要跨族请设 XIAOMAN_JUDGE_PROVIDER=doubao")


def _summary(rows: list[dict]) -> dict:
    failed = [r for r in rows if r.get("failed")]
    scored = [r["score"] for r in rows if not r.get("failed") and r.get("score") is not None]
    return {
        "n": len(rows),
        "failed": len(failed),
        "mean": round(sum(scored) / len(scored), 2) if scored else None,
        "stdev": round(statistics.pstdev(scored), 2) if len(scored) > 1 else 0.0,
        "ones": sum(1 for s in scored if s <= 1),
    }


def _prompt_chars(reply_rec: dict) -> int:
    return int(reply_rec.get("prompt_chars") or 0)


def _pair_by_request(rows) -> list[dict]:
    """按 request_id 配对一问一答。

    主动消息和 care 回访罐头只存 assistant 一条（没有 user 那一半），在这里自动被排除。
    旧实现按 user→assistant 顺序配对、prev 只在遇到 user 时更新，于是
    "昨天你说「我有点撑不住」，今天好点没"会被配到前一天的无关消息上送进判官。
    """
    by_req: dict[str, dict] = {}
    for role, content, rid, sid, at in rows:
        if not rid:
            continue
        slot = by_req.setdefault(rid, {"session_id": sid, "at": at})
        if role == "user":
            slot["his"] = content or ""
        elif role == "assistant" and (content or "").strip():
            slot.setdefault("reply", content.strip())
    return [v for v in sorted(by_req.values(), key=lambda x: x["at"])
            if v.get("his") and v.get("reply")]


def run_real(limit: int, days: int, model: str, judge_provider: str, with_fab: bool) -> int:
    """真实对话抽样：按 request_id 配对，只读生产库。"""
    import sqlite3
    from infrastructure.bootstrap import configure
    configure()                     # 判官也要用已注入的 LLM 端口，否则每次都会"调用失败"
    from domain import humanity

    db = Path(os.environ.get("XIAOMAN_REAL_DB") or (R / "lore.db"))
    if not db.exists():
        print("没有生产库：", db)
        return 1
    miss = _missing_reference()
    if miss:
        print("❌ 判官参考数据缺失，不打分：", ", ".join(miss))
        return 1

    cutoff = time.time() - days * 86400
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows = conn.execute(
        "SELECT role,content,request_id,session_id,at FROM messages WHERE at>=? ORDER BY at",
        (cutoff,)).fetchall()
    stage = "2"
    try:
        r = conn.execute("SELECT value FROM session_state WHERE key='relationship_stage' LIMIT 1").fetchone()
        if r:
            stage = str(r[0])
    except Exception:
        pass
    conn.close()

    # 按 request_id 配对：主动消息/回访罐头没有 user 那一半，自动被排除。
    all_pairs = _pair_by_request(rows)
    # 给每条配对补"最近对话"上下文（只取同 session、同一时刻之前的最近 6 条）
    by_sid = {}
    for role, content, rid, sid, at in rows:
        by_sid.setdefault(sid, []).append((at, role, content or ""))
    for p in all_pairs:
        hist = [x for x in by_sid.get(p.get("session_id"), []) if x[0] <= p.get("at", 0)][-6:]
        p["context"] = "\n".join(("他" if r == "user" else "她") + "：" + c[:40] for _, r, c in hist)
    pairs = all_pairs[-limit:]
    if not pairs:
        print(f"最近 {days} 天没有可判的真实对话（需要有 request_id 的完整一问一答）")
        return 1

    _judge_family_warn("deepseek-pro", judge_provider)
    scored = []
    for p in pairs:
        j = humanity.review(p["reply"], p["his"], mode="daily", provider=judge_provider, stage=int(stage))
        row = {"his": p["his"], "reply": p["reply"], "score": j.get("score"),
               "issues": j.get("issues") or [], "note": j.get("note", ""), "failed": bool(j.get("failed"))}
        if with_fab and not row["failed"]:
            ctx = ("对话时间：" + time.strftime("%Y-%m-%d %H:%M", time.localtime(p.get("at") or 0))
                   + "\n最近对话：\n" + (p.get("context") or "（无）"))
            f = humanity.fabrication(p["reply"], p["his"], provider=judge_provider, context=ctx)
            row["fabrication"] = f
        scored.append(row)
        flag = "失败" if row["failed"] else row["score"]
        print(f"  {flag}  他：{p['his'][:24]}  →  她：{p['reply'][:40]!r}")

    s = _summary(scored)
    snap = {"when": time.strftime("%Y-%m-%d %H:%M"), "version": _git(), "dirty": _dirty(),
            "days": days, "stage": stage, "judge": judge_provider, "rows": scored, **s}
    EVAL.mkdir(parents=True, exist_ok=True)
    out = EVAL / f"judge-real-{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps(snap, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n真实对话判官：n={s['n']} 失败={s['failed']} 均分={s['mean']} 标准差={s['stdev']} 1分={s['ones']}")
    print(f"→ {out.relative_to(R)}")
    if s["failed"]:
        print(f"❌ 判官有 {s['failed']}/{s['n']} 次调用失败，这份分数不可用")
        return 1
    if with_fab:
        dirty = [r for r in scored if r.get("fabrication", {}).get("clean") is False]
        fab_failed = [r for r in scored if r.get("fabrication", {}).get("failed")]
        print(f"穿帮判官：可疑 {len(dirty)} 条，失败 {len(fab_failed)} 条")
        for r in dirty[:5]:
            print("  ⚠️ ", r["his"][:20], "→", r["reply"][:36], r["fabrication"].get("suspect"))
        if fab_failed:
            return 1
    return 1 if s["ones"] else 0


def run(limit: int, model: str, judge_provider: str, update: bool, repeat: int, with_fab: bool) -> int:
    from infrastructure.bootstrap import configure
    configure()
    from application.turn_service import reply as turn_reply
    from domain import humanity

    miss = _missing_reference()
    if miss:
        print("❌ 判官参考数据缺失，不打分：", ", ".join(miss))
        print("   缺了它判官会静默返回中间分，看起来像'评过了'。")
        return 1

    probes = _probes()[:limit]
    _judge_family_warn(model, judge_provider)
    all_rows, means = [], []
    for rep in range(repeat):
        rows = []
        for i, q in enumerate(probes, 1):
            # 每题独立 session：共用 session 会让第 N 题带着前面 N-1 轮的上下文，打分顺序依赖
            sid = f"judge-{int(time.time())}-{rep}-{i}"
            r = turn_reply(q, session_id=sid, provider=model, trace=False,
                           direct=True, request_id=f"{sid}-r")
            text = (r.get("reply") or "").strip()
            j = humanity.review(text, q, mode=r.get("mode") or "daily",
                                provider=judge_provider, stage=2)
            row = {"q": q, "reply": text, "score": j.get("score"),
                   "issues": j.get("issues") or [], "note": j.get("note", ""),
                   "failed": bool(j.get("failed")), "prompt_chars": _prompt_chars(r)}
            if with_fab and not row["failed"]:
                row["fabrication"] = humanity.fabrication(text, q, provider=judge_provider)
            rows.append(row)
            flag = "失败" if row["failed"] else row["score"]
            print(f"{rep+1}/{repeat} {i:2d}/{len(probes)}  {flag}  {q}  →  {text!r}")
        s = _summary(rows)
        all_rows.extend(rows)
        if s["mean"] is not None:
            means.append(s["mean"])

    s = _summary(all_rows)
    spread = round(max(means) - min(means), 2) if len(means) > 1 else 0.0
    n = max(1, len(all_rows))
    snap = {"version": _git(), "dirty": _dirty(), "when": time.strftime("%Y-%m-%d %H:%M"),
            "model": model, "judge": judge_provider, "repeat": repeat,
            "run_means": means, "run_spread": spread,
            "prompt_chars": round(sum(int(r.get("prompt_chars") or 0) for r in all_rows) / n),
            "reply_chars": round(sum(len(r.get("reply") or "") for r in all_rows) / n, 1),
            "rows": all_rows, **s}
    EVAL.mkdir(parents=True, exist_ok=True)
    out = EVAL / f"judge-{snap['version']}-{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps(snap, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n均分 {s['mean']}  标准差 {s['stdev']}  1分 {s['ones']}  失败 {s['failed']}/{s['n']}"
          + (f"  重复运行极差 {spread}" if repeat > 1 else ""))
    print(f"→ {out.relative_to(R)}")
    if snap["dirty"]:
        print("⚠️  工作区不干净：这个分数对应不上任何 commit，别拿它当基线")

    if s["failed"]:
        print(f"❌ 判官有 {s['failed']}/{s['n']} 次调用失败，分数不可用，不写基线")
        return 1

    if update or not BASELINE.exists():
        if not update:
            print("ℹ️  没有基线。本次只报告、不判定；确认要建基线请加 --update-baseline")
            return 0
        BASELINE.write_text(json.dumps(snap, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"基线已{'更新' if BASELINE.exists() else '建立'}：{BASELINE.relative_to(R)}")
        return 0

    base = json.loads(BASELINE.read_text(encoding="utf-8"))
    b_mean, b_ones = float(base.get("mean") or 0), int(base.get("ones") or 0)
    b_spread = float(base.get("run_spread") or 0)
    # 阈值不能小于判官自身的重复运行极差，否则门禁测的是噪声
    tol = max(0.3, b_spread)
    print(f"基线：均分 {b_mean}（{base.get('version')}，{base.get('when')}，容差 {tol}）")
    bad = []
    if s["mean"] < b_mean - tol:
        bad.append(f"均分下降 {b_mean - s['mean']:.2f}（{b_mean} → {s['mean']}，容差 {tol}）")
    if s["ones"] > b_ones:
        bad.append(f"1 分从 {b_ones} 增到 {s['ones']}")
    if bad:
        print("❌ " + "；".join(bad))
        return 1
    print("✅ 判官门禁通过")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--source", choices=("probes", "real"), default="probes")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--model", default="")
    ap.add_argument("--judge-provider", default="")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--with-fabrication", action="store_true")
    ap.add_argument("--update-baseline", action="store_true")
    ap.add_argument("--no-fail", action="store_true")
    a = ap.parse_args()
    model = a.model or os.environ.get("XIAOMAN_JUDGE_MODEL") or "deepseek-pro"
    judge = a.judge_provider or os.environ.get("XIAOMAN_JUDGE_PROVIDER") or "deepseek"
    if a.source == "real":
        code = run_real(a.limit, a.days, model, judge, a.with_fabrication)
    else:
        code = run(a.limit, model, judge, a.update_baseline, a.repeat, a.with_fabrication)
    return 0 if a.no_fail else code


if __name__ == "__main__":
    raise SystemExit(main())
