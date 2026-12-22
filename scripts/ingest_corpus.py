#!/usr/bin/env python3
"""把开源对话语料采样成本地参考：多轮对话 + 短句 + 回忆引用 + 留出评测集。

来源（原始文件放在仓库外，见 docs/experiments/open-datasets-2026-12-10.md）：
  NaturalConv  ~/dafeiyu/corpus/naturalconv/dialog_release.json
  DuLeMon      ~/dafeiyu/corpus/dulemon/DuLeMon/{both,self}/*.json
输出（data/human-chat/ 已 gitignore，只本机用）：
  data/human-chat/naturalconv/{dialogues,quotes}.jsonl + manifest.json
  data/human-chat/dulemon/{dialogues,memory_refs}.jsonl + manifest.json
  data/eval/humanlike-holdout-v1-2026-12-10.jsonl（20% 留出，带 sha256）

用法：python scripts/ingest_corpus.py [--source all|naturalconv|dulemon]
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
H = Path.home()
NC_RAW = H / "dafeiyu/corpus/naturalconv/dialog_release.json"
DL_ROOT = H / "dafeiyu/corpus/dulemon/DuLeMon"
OUT_NC = R / "data/human-chat/naturalconv"
OUT_DL = R / "data/human-chat/dulemon"
OUT_EVAL_NC = R / "data/eval/humanlike-holdout-v1-naturalconv.jsonl"
OUT_EVAL_DL = R / "data/eval/humanlike-holdout-v1-dulemon.jsonl"
MANIFEST = R / "data/corpus-manifest.json"
CJK = re.compile(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])")
EXISTING_QUOTES = R / "data/human-chat/quotes_clean.jsonl"


def clean(t: str) -> str:
    t = (t or "").replace("\t", " ").replace("\n", " ")
    t = CJK.sub("", t)                                   # 中文之间不留空格
    t = re.sub(r"\s+(?=[，。！？、；：）】》”’])", "", t)      # 标点前
    t = re.sub(r"(?<=[，。！？、；：])\s+", "", t)           # 标点后
    t = re.sub(r"(?<=[（【《“‘])\s+", "", t)               # 标点后
    t = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[0-9A-Za-z])", "", t)
    t = re.sub(r"(?<=[0-9A-Za-z])\s+(?=[\u4e00-\u9fff])", "", t)
    return re.sub(r"\s+", " ", t).strip()


def hkey(s: str) -> str:
    return hashlib.sha1(str(s).encode("utf-8")).hexdigest()


def holdout(k: str, mod: int = 5) -> bool:
    return int(k[:8], 16) % mod == 0      # 20%


def _existing_quote_set() -> set[str]:
    out = set()
    if EXISTING_QUOTES.exists():
        for line in EXISTING_QUOTES.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                out.add(clean(json.loads(line).get("text", "")))
            except Exception:
                continue
    return out


def load_naturalconv(raw: Path = NC_RAW, limit: int = 1000, quote_limit: int = 500) -> dict:
    data = json.loads(raw.read_text(encoding="utf-8"))
    cand = [d for d in data if isinstance(d.get("content"), list) and 6 <= len(d["content"]) <= 24]
    cand.sort(key=lambda d: hkey(str(d.get("dialog_id"))))
    picked = cand[:limit]
    rows, hold, quotes, seen = [], [], [], set(_existing_quote_set())
    for d in picked:
        kid = str(d.get("dialog_id"))
        turns = []
        for i, t in enumerate(d["content"]):
            t = clean(t)
            if not t:
                continue
            turns.append({"role": "user" if i % 2 == 0 else "assistant", "text": t})
        if len(turns) < 4:
            continue
        item = {"id": f"nc-{kid}", "source": "naturalconv", "turns": turns}
        base = kid.split("_")[0]                       # 同一 document 的兄弟段一起切，避免同源泄漏
        if holdout(hkey(base)):
            hold.append(item)                      # 留出集：不产短句，防止污染
            continue
        rows.append(item)
        for t in (x["text"] for x in turns):
            if 2 <= len(t) <= 30 and t not in seen and len(quotes) < quote_limit:
                seen.add(t)
                quotes.append({"text": t, "source": "naturalconv"})
    return {"dialogues": rows, "holdout": hold, "quotes": quotes,
            "params": {"raw": str(raw), "candidates": len(cand), "limit": limit,
                       "split": "dialog_id sha1 20% holdout; quotes only from train"}}


def _parse_dl_conversation(conv: list) -> tuple[list, list]:
    turns, mem = [], []
    for item in conv or []:
        item = str(item).strip()
        m = re.match(r"^(Usr|Bot|P1|P2)\s*[:：]\s*(.*)$", item)
        if not m:
            continue
        speaker, text = m.group(1), m.group(2)
        text, _, ref = text.partition("\t")
        text = clean(text)
        if not text:
            continue
        role = "user" if speaker in ("Usr", "P1") else "assistant"
        turns.append({"role": role, "text": text})
        if ref.strip():
            mem.append({"text": text, "ref": ref.strip()})
    return turns, mem


def load_dulemon(limit_per_split: int = 800) -> dict:
    rows, hold, mems, seen_mem = [], [], [], set()
    for split in ("both/train.json", "self/train.json"):
        p = DL_ROOT / split
        if not p.exists():
            continue
        lines = [x for x in p.read_text(encoding="utf-8", errors="ignore").splitlines() if x.strip()]
        items = []
        for line in lines:
            try:
                items.append(json.loads(line))
            except Exception:
                continue
        items.sort(key=lambda x: hkey(json.dumps(x.get("conversation", [])[:2], ensure_ascii=False)))
        for rec in items[:limit_per_split]:
            turns, mem = _parse_dl_conversation(rec.get("conversation") or [])
            if len(turns) < 4:
                continue
            # 按 persona 切：同一个人设不会同时出现在训练和留出集
            persona = rec.get("bot_persona") or rec.get("p1_persona") or []
            pk = hkey(json.dumps(persona, ensure_ascii=False))
            kid = hkey(json.dumps(turns[:4], ensure_ascii=False))
            item = {"id": f"dl-{kid[:12]}", "source": "dulemon", "turns": turns}
            if holdout(pk):
                hold.append(item)
                continue
            rows.append(item)
            for m in mem[:3]:
                key = clean(m["text"])
                if key and key not in seen_mem:
                    seen_mem.add(key)
                    mems.append({"text": m["text"], "ref": m["ref"], "source": "dulemon"})
    return {"dialogues": rows, "holdout": hold, "memory_refs": mems}


def _sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _write(path: Path, rows: list, desc: str) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(json.dumps(x, ensure_ascii=False) for x in rows) + ("\n" if rows else "")
    path.write_text(text, encoding="utf-8")
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return {"file": str(path.relative_to(R)), "rows": len(rows), "sha256": sha, "desc": desc}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=("all", "naturalconv", "dulemon"), default="all")
    a = ap.parse_args()
    manifest = {"created": time.strftime("%Y-%m-%d %H:%M:%S"), "outputs": []}
    if a.source in ("all", "naturalconv"):
        d = load_naturalconv()
        manifest["outputs"].append(_write(OUT_NC / "dialogues.jsonl", d["dialogues"], "多轮真人对话"))
        manifest["outputs"].append(_write(OUT_NC / "quotes.jsonl", d["quotes"], "短句语感"))
        manifest["outputs"].append(_write(OUT_EVAL_NC, d["holdout"], "留出评测集：NaturalConv 20%"))
        manifest["naturalconv_params"] = d["params"]
    if a.source in ("all", "dulemon"):
        d = load_dulemon()
        manifest["outputs"].append(_write(OUT_DL / "dialogues.jsonl", d["dialogues"], "多轮人-人对话"))
        manifest["outputs"].append(_write(OUT_DL / "memory_refs.jsonl", d["memory_refs"], "自然回忆引用"))
        manifest["outputs"].append(_write(OUT_EVAL_DL, d["holdout"], "留出评测集：DuLeMon 按 persona 切"))
    # 可提交的清单：只有 hash/行数/许可证，不含原文
    sha_only = {"created": manifest["created"], "sources": {
        "naturalconv": {"license": "腾讯自定义：个人非商用，允许研究，限制再分发",
                        "raw_sha256": _sha_file(NC_RAW) if NC_RAW.exists() else ""},
        "dulemon": {"license": "仓库 Apache-2.0；数据本身许可待确认",
                    "raw_sha256": _sha_file(DL_ROOT / "both/train.json") if (DL_ROOT / "both/train.json").exists() else ""}},
        "files": [{k: o[k] for k in ("file", "rows", "sha256")} for o in manifest["outputs"]],
        "note": "原数据在本机 data/（gitignored）；本清单只记录 sha256，可提交"}
    MANIFEST.write_text(json.dumps(sha_only, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    manifest["sha_only"] = str(MANIFEST.relative_to(R))
    for o in manifest["outputs"]:
        print(f"{o['file']:<60} {o['rows']:>6} 行  {o['sha256'][:12]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
