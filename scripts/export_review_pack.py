#!/usr/bin/env python3
"""导出给外部模型（千问）审查的代码包：全部代码、V3/V4 分开、公共层单列、脱敏、manifest。

不含：真实聊天/DB/日志/记忆/语料正文/密钥/备份；本机用户名与 owner QQ 替换为占位符。
用法：python scripts/export_review_pack.py --out "/Users/gugugaga/Desktop/小满/审查包-2026-12-21"
"""
from __future__ import annotations
import argparse, hashlib, json, re, shutil, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
V4_YEAR = "2026-12-21"
SHARED = {"application/reality.py", "application/invariants.py", "application/output_chain.py",
          "brain/audit_outbound.py", "data/incidents/incidents.jsonl",
          "tests/test_incident_replay.py", "tests/test_output_chain.py", "tests/test_v4_context.py"}
SHARED_TESTS = {"test_incident_replay.py", "test_output_chain.py", "test_v4_context.py"}
V4_APP = {"application/canary.py", "application/loop.py", "infrastructure/canary_client.py"}
V4_SCRIPT_RE = re.compile(r"blind|eval|exp_|compare|bench|judge|humanity|legacy|local_mlx|local_model|fetch_mlx|"
                          r"build_finetune|build_style_cards|holdout|curate|rsi|v4|corpus|style|voice|lccc|fuse|"
                          r"ingest_corpus|content_chat|creative|cases|context_pack|daily_sample|stage_compare|"
                          r"sim_decisions|thinking_sim|v0_|question_bank|test_realism|variety_test|weight_board|why\.py|"
                          r"memory_rerank_eval|recall_eval|recall_baseline|replay_memory|shadow_backfill|"
                          r"stability_test|ratings|weekly_trend|weekly_review|build_datasets|train_|speaker")
V4_TEST_RE = re.compile(r"v4|canary|loop|brain|blind|score_blind|compare_versions|speaker|corpus|curate_rsi|"
                        r"rsi_dashboard|canary_report|life_papers|rsi")
ROOT_DOCS = ["README.md", "ARCHITECTURE.md", "REVIEW.md", "AGENTS.md", "VERSION", "LICENSE", "persona-v2.md",
             "BACKLOG.md", "PERSONA-STABILITY.md", "PERSONA-DERIVATION.md"]
DOC_SELECT = ["README.md", "153", "164", "166", "167", "168", "169", "170", "172", "173", "175", "178", "179", "180"]
CONFIGS = {
    "v3": ["data/model.json", "data/prices.json", "data/world.json", "data/README.md"],
    "v4": ["data/canary/config.json", "data/rsi/boundary_scenarios.json", "data/v4_corpus/novels/stats.json",
           "data/v4_corpus/papers/stats.json", "data/eval/holdout-manifest.json", "data/corpus-manifest.json"],
    "shared": ["data/incidents/incidents.jsonl"],
}
CODE_EXT = {".py", ".sh", ".html", ".js", ".css", ".swift", ".plist", ".toml", ".yml", ".yaml", ".md", ".json",
            ".jsonl", ".example", ".txt"}
BIN_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".docx", ".db", ".sqlite", ".zip", ".tar", ".gz",
           ".whl", ".safetensors", ".bin", ".pt", ".pth", ".onnx"}


def sanitize(s: str) -> str:
    s = s.replace("/Users/gugugaga", "/Users/<user>").replace("gugugaga", "<user>")
    s = re.sub(r"(?<!\d)3179780700(?!\d)", "<owner-qq>", s)
    return s


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [x for x in out.splitlines() if x.strip()]


def classify(path: str) -> str:
    if path in SHARED:
        return "shared"
    if path.startswith("brain/"):
        return "v4"
    if path.startswith("tests/"):
        if Path(path).name in SHARED_TESTS:
            return "shared"
        try:
            txt = (ROOT / path).read_text(encoding="utf-8", errors="ignore")
        except Exception:
            txt = ""
        if re.search(r"\b(?:from|import)\s+brain\b|application\.(?:canary|loop)\b", txt) or V4_TEST_RE.search(Path(path).name):
            return "v4"
        return "v3"
    if path in V4_APP:
        return "v4"
    if path.startswith("scripts/"):
        return "v4" if V4_SCRIPT_RE.search(Path(path).name) else "v3"
    if path.startswith("dashboard/"):
        return "v4" if Path(path).name.startswith("rsi_") else "v3"
    return "v3"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=str(Path.home() / "Desktop/小满/审查包-2026-12-21")); a = ap.parse_args(argv)
    out = Path(a.out).resolve()
    # 安全检查：只允许删除目标目录自身（若已存在）
    if out.exists():
        if out.name != "审查包-2026-12-21" or "Desktop" not in out.parts:
            raise SystemExit(f"refuse to remove suspicious dir: {out}")
        shutil.rmtree(out)
    for d in ("01-V3主轨", "02-V4大脑与盲盒", "03-公共层与事故回放", "04-文档与总览"):
        (out / d).mkdir(parents=True, exist_ok=True)
    files = tracked()
    code = []
    for f in files:
        p = Path(f)
        if f.startswith("docs/") or f.startswith("data/") or p.name in ("uv.lock",):
            continue
        if f in ROOT_DOCS or f in ("life_stages.jsonl", "lore_seed.jsonl"):
            continue
        if p.suffix in BIN_EXT or p.suffix == ".docx":
            continue
        if p.suffix in CODE_EXT or f in (".env.example", ".gitignore", "requirements.txt", "requirements-dev.txt", "pyproject.toml"):
            code.append(f)
    records = []; seen = set()

    def copy_to(pkg: str, orig: str, dst_rel: str | None = None):
        src = ROOT / orig
        if not src.exists() or not src.is_file():
            return
        dst = out / pkg / (dst_rel or orig)
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.suffix in BIN_EXT:
            shutil.copy2(src, dst)
        else:
            txt = src.read_text(encoding="utf-8", errors="replace")
            dst.write_text(sanitize(txt), encoding="utf-8")
        rel = str(dst.relative_to(out)); h = hashlib.sha256(dst.read_bytes()).hexdigest()[:16]
        records.append((pkg, orig, rel, dst.stat().st_size, h)); seen.add((pkg, orig))

    for f in code:
        pkg = classify(f)
        if pkg == "shared":
            copy_to("03-公共层与事故回放", f)
            copy_to("01-V3主轨", f)   # 自包含（真实仓库里在 application/ 等）
            copy_to("02-V4大脑与盲盒", f)
        elif pkg == "v3":
            copy_to("01-V3主轨", f)
        else:
            copy_to("02-V4大脑与盲盒", f)
    # 配置/数据（安全子集）
    for pkg, lst in CONFIGS.items():
        target = {"v3": "01-V3主轨", "v4": "02-V4大脑与盲盒", "shared": "03-公共层与事故回放"}[pkg]
        for f in lst:
            copy_to(target, f)
            if pkg == "shared":
                copy_to("01-V3主轨", f); copy_to("02-V4大脑与盲盒", f)
    # 根文档 + 选定 docs
    for f in ROOT_DOCS:
        if (ROOT / f).exists(): copy_to("04-文档与总览/root", f)
    for n in DOC_SELECT:
        if n == "README.md":
            candidates = [ROOT / "docs/README.md"]
        else:
            candidates = sorted((ROOT / "docs").glob(f"{n}-*.md"))
        for c in candidates:
            copy_to("04-文档与总览", str(c.relative_to(ROOT)))
    # V3/V4 各自附一份公共层说明 + 本文档包
    manifest = out / "MANIFEST.tsv"
    with manifest.open("w", encoding="utf-8") as fh:
        fh.write("package\toriginal_path\tpackage_path\tbytes\tsha256_16\n")
        for r in records:
            fh.write("\t".join(map(str, r)) + "\n")
    # 覆盖统计
    covered = {r[1] for r in records if r[1] in set(code)}
    missing = [f for f in code if f not in covered and not any(r[1] == f for r in records)]
    print(json.dumps({"out": str(out), "code_files": len(code), "records": len(records),
                      "v3": sum(1 for r in records if r[0] == "01-V3主轨"),
                      "v4": sum(1 for r in records if r[0] == "02-V4大脑与盲盒"),
                      "shared_canonical": sum(1 for r in records if r[0] == "03-公共层与事故回放"),
                      "docs_pack": sum(1 for r in records if r[0] == "04-文档与总览"),
                      "missing_code": missing}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
