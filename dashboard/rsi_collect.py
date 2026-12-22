"""RSI 检测台数据：只读本地文件；不写库、不训练、不调 LLM、不发 QQ。"""
from __future__ import annotations
import json, re, subprocess, time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"; LOGS = ROOT / "logs"; DOCS = ROOT / "docs"
HOME = Path.home()
MODEL_DIR = HOME / "dafeiyu/models/Qwen3.5-9B-MLX-4bit"

# 文档白名单（只允许看这些；防路径穿越）
DOC_NAMES = [
    "153-项目现状与方向目标-2026-12-20.md", "164-V4盲盒canary上线-2026-12-21.md",
    "165-RSI-L1第一轮-canary观测与夜间闭环-2026-12-21.md", "166-RSI下一版配方与缺口-2026-12-21.md",
    "167-2.2h边界候选准备-2026-12-21.md", "168-RSI-L1交付报告-2026-12-21.md",
    "169-V3重复事件与状态错乱修复-2026-12-21.md", "170-V4语料库-小说与论文-2026-12-21.md",
    "172-会议纪要-2026-12-21-链路闭环.md", "173-链路闭环L0对账与L1影子-2026-12-21.md",
    "175-午饭晚上事故-V4上下文与V3反问修复-2026-12-21.md", "178-全链路输出审计-重复bug根因-2026-12-21.md",
    "179-统一输出链与事故回放-2026-12-21.md", "180-减债与演进路线-2026-12-21.md",
    "181-问题并表与日课-2026-12-22.md", "README.md",
]
DOC_LABELS = {
    "153-项目现状与方向目标-2026-12-20.md": "153 项目现状与方向",
    "164-V4盲盒canary上线-2026-12-21.md": "164 canary 上线",
    "165-RSI-L1第一轮-canary观测与夜间闭环-2026-12-21.md": "165 RSI 观测",
    "166-RSI下一版配方与缺口-2026-12-21.md": "166 RSI 下一版配方",
    "167-2.2h边界候选准备-2026-12-21.md": "167 2.2h 边界准备",
    "168-RSI-L1交付报告-2026-12-21.md": "168 RSI L1 交付",
    "169-V3重复事件与状态错乱修复-2026-12-21.md": "169 V3 修复",
    "170-V4语料库-小说与论文-2026-12-21.md": "170 V4 语料库",
    "172-会议纪要-2026-12-21-链路闭环.md": "172 闭环纪要",
    "173-链路闭环L0对账与L1影子-2026-12-21.md": "173 L0/L1 实现",
    "175-午饭晚上事故-V4上下文与V3反问修复-2026-12-21.md": "175 午饭/晚上事故",
    "178-全链路输出审计-重复bug根因-2026-12-21.md": "178 全链路审计",
    "179-统一输出链与事故回放-2026-12-21.md": "179 统一输出链",
    "180-减债与演进路线-2026-12-21.md": "180 减债与演进",
    "181-问题并表与日课-2026-12-22.md": "181 问题并表与日课",
    "README.md": "docs README",
}


def _run(*args, timeout=5):
    try:
        return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception:
        return ""


def _read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _read_text(path: Path, limit: int = 200_000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except Exception:
        return ""


def _git():
    branch = _run("git", "branch", "--show-current") or "?"
    last = _run("git", "log", "-1", "--format=%h %s") or "无提交"
    dirty = len([x for x in _run("git", "status", "--porcelain").splitlines() if x.strip()])
    commits = []
    raw = _run("git", "log", "-7", "--format=%h|%ad|%s", "--date=format:%m-%d %H:%M")
    for line in raw.splitlines():
        p = line.split("|", 2)
        if len(p) == 3:
            commits.append({"hash": p[0], "when": p[1], "subject": p[2]})
    return {"branch": branch, "last": last, "dirty": dirty, "commits": commits}


def _services():
    out = []
    for name, port in (("QQ API", 8787), ("QQ adapter", 6199), ("项目看板", 8799), ("Web 页面", 8899)):
        pid = _run("lsof", "-tiTCP:%d" % port, "-sTCP:LISTEN") or ""
        out.append({"name": name, "port": port, "pid": pid.splitlines()[0] if pid else "", "up": bool(pid)})
    return out


def _voice():
    m = _read_json(DATA / "voice/manifest.json", {}) or {}
    counts = m.get("counts") or {}
    stats = m.get("stats") or []
    drops = m.get("drops") or {}
    pub = next((s for s in stats if str(s.get("label", "")).startswith("public")), {})
    recent = next((s for s in stats if "recent" in str(s.get("label", ""))), {})
    return {
        "exists": bool(m),
        "created": m.get("created", ""),
        "counts": {
            "public": counts.get("public", 0), "her": counts.get("her", 0),
            "private_train": counts.get("private_train", 0),
            "private_recent_holdout": counts.get("private_recent_holdout", 0),
            "holdout": counts.get("holdout", 0),
        },
        "stats": stats,
        "drops": drops,
        "key_finding": {
            "public_period_pct": pub.get("period_end_pct"),
            "private_recent_period_pct": recent.get("period_end_pct"),
            "text": "公开人类句号结尾 %s%%，最近真实聊天 %s%%——不能等权直训；公开只做节奏低权重。" % (
                pub.get("period_end_pct", "?"), recent.get("period_end_pct", "?")),
        },
        "privacy": "公开人类只本机；真实聊天本机；private 永不进开源/审阅包",
    }


def _judgment():
    """生活思考：读 data/thinking + logs/thinking；旧 sim-* 日志保留作 v0.1 对照。"""
    stable = _read_json(DATA / "thinking/stable_self.json", {}) or {}
    scenarios = []
    try:
        for line in (DATA / "thinking/scenarios.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                scenarios.append(json.loads(line))
    except Exception:
        pass
    files = sorted(list((LOGS / "thinking").glob("thinking-*.json")) + list((LOGS / "thinking").glob("sim-*.json")))
    runs = []
    for f in files:
        d = _read_json(f, {}) or {}
        for r in d.get("runs") or []:
            j = r.get("judgment") or {}
            runs.append({
                "file": f.name, "created": d.get("created", ""), "id": r.get("id", ""),
                "title": r.get("title", ""), "when": r.get("when", ""), "temp": r.get("temp"),
                "seconds": r.get("seconds"), "choice": j.get("choice", ""),
                "choice_label": j.get("choice_label", ""), "why": j.get("why", ""),
                "gave_up": j.get("gave_up", ""), "confidence": j.get("confidence"),
                "impulse": j.get("impulse", ""), "if_then": j.get("if_then", ""),
                "fallback": j.get("fallback", ""), "identity_note": j.get("identity_note", ""),
                "state_used": j.get("state_used") or [],
                "thinking": j.get("thinking", ""), "pull": j.get("pull") or {},
                "considered": j.get("considered") or [], "expected": j.get("expected", ""),
                "identity_check": j.get("identity_check", ""), "value_conflict": j.get("value_conflict", ""),
            })
    # 每个场景的选择分布
    per = {}
    for r in runs:
        key = r["id"]
        per.setdefault(key, {"title": r["title"], "when": r["when"], "choices": Counter(),
                             "labels": {}, "n": 0})
        ch = r["choice"] or "?"
        per[key]["choices"][ch] += 1
        per[key]["labels"].setdefault(ch, r["choice_label"] or ch)
        per[key]["n"] += 1
    dist = [{"id": k, "title": v["title"], "when": v["when"], "n": v["n"],
             "choices": [{"id": ch, "label": v["labels"].get(ch, ch), "n": n}
                         for ch, n in v["choices"].most_common()]}
            for k, v in per.items()]
    # 真实聊天 · 影子思考（logs/thinking/shadow-*.jsonl；只记录）
    shadow_all = []
    try:
        for f in sorted((LOGS / "thinking").glob("shadow-*.jsonl")):
            for line in f.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    try:
                        shadow_all.append(json.loads(line))
                    except Exception:
                        pass
    except Exception:
        pass
    shadow_all.sort(key=lambda x: str(x.get("at") or ""))
    shadow_items = []
    for r in shadow_all[-14:]:
        sh = r.get("shadow") or {}
        shadow_items.append({
            "at": r.get("at", ""), "source": r.get("source", "live"), "his": r.get("his", ""),
            "actual": r.get("actual", ""), "choice": sh.get("choice", ""), "choice_label": sh.get("choice_label", ""),
            "draft": sh.get("draft", ""), "thinking": sh.get("thinking", ""),
            "pull": sh.get("pull") or {}, "why": sh.get("why", ""), "expected": sh.get("expected", ""),
            "identity_check": sh.get("identity_check", ""), "value_conflict": sh.get("value_conflict", ""),
            "guard": r.get("guard") or [], "error": r.get("error", ""),
        })
    return {
        "exists": bool(stable),
        "stable": {
            "version": stable.get("version", ""), "status": stable.get("status", ""),
            "who": stable.get("who", ""), "values_order": stable.get("values_order") or [],
            "hard_edges": stable.get("hard_edges") or [],
            "default_tendencies": stable.get("default_tendencies") or [],
            "voice_core": stable.get("voice_core") or [],
            "floor": (stable.get("relationship") or {}).get("floor", ""),
        },
        "scenarios": [{"id": s.get("id"), "title": s.get("title"), "when": s.get("when"),
                       "options": [o.get("label") for o in (s.get("options") or [])]} for s in scenarios],
        "run_files": [f.name for f in files], "runs": runs, "dist": dist,
        "n_runs": len(runs),
        "shadow": {"n": len(shadow_all), "items": shadow_items},
    }


def _pilot():
    p = _read_json(DATA / "rsi/pilot.json", {}) or {}
    model = MODEL_DIR.exists()
    adapter = ROOT / "data/finetune/pilot_adapter/adapters.safetensors"
    adapter_mb = round(adapter.stat().st_size / 1e6, 1) if adapter.exists() else 0
    return {
        "exists": bool(p), "data": p, "model_local": model, "adapter_local": adapter.exists(),
        "adapter_mb": adapter_mb,
        "train_log": (LOGS / "pilot/train.log").exists(),
        "test_log": (LOGS / "pilot/test.log").exists(),
    }


def _curation():
    d = DATA / "curation"
    files = sorted(d.glob("*.jsonl")) if d.exists() else []
    n = 0
    for f in files:
        n += len([x for x in _read_text(f).splitlines() if x.strip()])
    man = _read_json(d / "manifest.json", {}) or {}
    counts = man.get("counts") or {}
    return {"exists": bool(files), "files": [f.name for f in files], "rows": n,
            "candidate": counts.get("candidate", 0), "holdout": counts.get("holdout", 0),
            "rejected": counts.get("rejected", 0), "holdout_days": man.get("holdout_days") or [],
            "note": "② dry-run 完成；只写不训；未接 04:20 定时" if files else "未开始"}


def _docs():
    out = []
    for name in DOC_NAMES:
        p = DOCS / name
        out.append({"name": name, "label": DOC_LABELS.get(name, name), "exists": p.exists(),
                    "size": p.stat().st_size if p.exists() else 0})
    return out


def doc_text(name: str) -> str | None:
    """只允许白名单文档；不接受路径。"""
    name = str(name or "")
    if name not in DOC_NAMES:
        return None
    p = DOCS / name
    return _read_text(p) if p.exists() else None


def _approvals():
    d = _read_json(DATA / "rsi/approvals.json", {}) or {}
    items = [x for x in (d.get("items") or []) if x.get("status") == "pending"]
    resolved = d.get("resolved") or []
    return {"updated_at": d.get("updated_at", ""), "note": d.get("note", ""),
            "items": items, "pending": len(items), "resolved": resolved}


def _tests():
    t = _read_text(ROOT / "README.md")
    m = re.search(r"`tests/`\s*(\d+)\s*项", t) or re.search(r"(\d+)\s*tests", t)
    if m:
        n = int(m.group(1))
        return {"private": n, "open": n, "source": "README.md"}
    return {"private": None, "open": None, "source": ""}


def collect() -> dict:
    voice = _voice(); judge = _judgment(); pilot = _pilot(); curation = _curation()
    services = _services(); git = _git(); docs = _docs(); tests = _tests()
    approvals = _approvals()
    stages = [
        {"key": "data", "name": "语气数据清洗", "state": "done" if voice["exists"] else "pending",
         "note": "公开 %s / 风格卡 %s / 私聊可训 %s + 留出 %s / 黄金 %s" % (
             voice["counts"]["public"], voice["counts"]["her"], voice["counts"]["private_train"],
             voice["counts"]["private_recent_holdout"], voice["counts"]["holdout"]), "doc": "153-项目现状与方向目标-2026-12-20.md"},
        {"key": "judge", "name": "生活思考 ①", "state": "done" if judge["n_runs"] else "pending",
         "note": "思考 v0.2：A/B/O/S/W/π + 3 场景；API；%d 次输出（含 v0.1 对照）" % judge["n_runs"], "doc": "164-V4盲盒canary上线-2026-12-21.md"},
        {"key": "curation", "name": "夜间 curation", "state": "done" if curation["exists"] else "pending",
         "note": "已接 04:20 nightly（XIAOMAN_CURATION=1）；candidate %d / holdout %d / reject %d；只写不训" % (
             curation.get("candidate", 0), curation.get("holdout", 0), curation.get("rejected", 0)),
         "doc": "168-RSI-L1交付报告-2026-12-21.md"},
        {"key": "guard", "name": "出向安全 guard", "state": "done",
         "note": "已上线：personal 新边界+玩笑放行；普通脏话放行；public 更严", "doc": "169-V3重复事件与状态错乱修复-2026-12-21.md"},
        {"key": "sft", "name": "声音 SFT", "state": "pilot" if pilot["exists"] else "pending",
         "note": "pilot 60 iters/36s；正式 500–1,500 未开始", "doc": "170-V4语料库-小说与论文-2026-12-21.md"},
        {"key": "dpo", "name": "倾向 DPO", "state": "blocked",
         "note": "MLX-LM 无 DPO；需租 24GB GPU 或另装", "doc": "180-减债与演进路线-2026-12-21.md"},
        {"key": "ab", "name": "短提示词 A/B/C/D", "state": "pending",
         "note": "等正式 SFT 后跑；D≈A 为目标", "doc": "180-减债与演进路线-2026-12-21.md"},
        {"key": "loop", "name": "RSI 周循环", "state": "pending",
         "note": "curation → batch → 训练 → 盲评 → 回滚 / meta", "doc": "168-RSI-L1交付报告-2026-12-21.md"},
    ]
    nsh = judge.get("shadow", {}).get("n", 0)
    phase = f"① A 已确认；生活思考 v0.2 已跑；⑤ 影子已接（{nsh} 条，只记录）；② curation 已接 04:20；③ guard 已上线；④ 等数据够"
    return {
        "version": "4.0.0",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "readonly": True, "phase": phase,
        "stages": stages, "voice": voice, "thinking": judge, "judgment": judge, "pilot": pilot,
        "curation": curation, "tests": tests, "services": services, "git": git,
        "docs": docs,
        "approvals": approvals,
        "boundaries": [
            "只读：不写 lore.db、不训练、不调 LLM、不发 QQ、不改生产",
            "权限/底线/人设/发 adapter：人工闸口",
            "普通脏话/吐槽/崩溃可以；不教唆自杀、不攻击用户、不极端脏话",
            "private 只本机；公开语料不二次分发；日常聊天不展示内部判断日志",
            "允许不讲道理/冲动：记录 impulse；硬约束不权重化",
        ],
        "next": [
            {"n": "①", "title": "生活思考 v0.2（A/B/O/S/W/π + 3 场景）", "state": "已确认/已跑",
             "detail": "从“判断”改名“思考”；新增 thinking/pull/considered/expected/identity_check；18 次输出（含 v0.1 对照）"},
            {"n": "②", "title": "nightly curation", "state": "已接入 04:20",
             "detail": "candidate 67 / holdout 44 / reject 6；只写不训；XIAOMAN_CURATION=1"},
            {"n": "③", "title": "出向安全 guard", "state": "已上线",
             "detail": "personal 拦教唆自杀/攻击/极端脏话；玩笑语境放行；普通脏话放行；生产 23:20 重启"},
            {"n": "④", "title": "正式声音 SFT", "state": "等数据",
             "detail": "候选 67；补到 500–1,500 + non-thinking 模板后再训；A/B/C/D 盲评"},
            {"n": "⑤", "title": "真实聊天 · 影子思考 + 补数据", "state": "影子已接（只记录）",
             "detail": f"{nsh} 条；XIAOMAN_SHADOW=1 异步跑，不改回复；App 思考页/日志可看；今天 3 条为回放（backfill）"},
        ],
    }


if __name__ == "__main__":
    print(json.dumps(collect(), ensure_ascii=False, indent=1))
