#!/usr/bin/env python3
"""清洗公开中文对话语料（LCCC）成"像人说话"的参照数据（不入 git）。

来源：hysi-lab/lccc_large（LCCC base，MIT），只取 valid/test 小样本先验证清洗。
输入 JSONL：每行一个 JSON 数组，元素是同一段对话的连续话语（无角色标注）。
输出：data/human-chat/lccc/pairs.jsonl  {"u":..., "a":...} + manifest.json
"""
from __future__ import annotations
import argparse, hashlib, json, re, statistics, collections
from pathlib import Path

CJK = re.compile(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])")
PII = re.compile(r"(?:\b1[3-9]\d{9}\b)|(?:\b\d{5,12}\b)|(?:\b[\w.+-]+@[\w-]+\.[\w.]+\b)|(?:https?://\S+)")
CTRL = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff]")


def clean(s: str) -> str:
    s = CTRL.sub("", s or "")
    s = CJK.sub("", s)                      # LCCC 是分词后的字间空格，去掉
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s+([，。！？、；：…）】』”’])", r"\1", s)
    s = re.sub(r"([，。！？、；：…])\s+", r"\1", s)
    s = re.sub(r"([（【『“‘])\s+", r"\1", s)
    s = PII.sub("[X]", s)
    return s


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "data/human-chat/lccc"))
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    files = sorted(out.glob("*.jsonl"))
    files = [f for f in files if f.name != "pairs.jsonl"]
    pairs, seen = [], set()
    convs = 0
    for f in files:
        for line in f.read_text(encoding="utf-8").splitlines():
            try: turns = json.loads(line)
            except Exception: continue
            if not isinstance(turns, list) or len(turns) < 2: continue
            convs += 1
            turns = [clean(str(x)) for x in turns]
            for u, a in zip(turns[0::2], turns[1::2]):
                if not u or not a: continue
                if not (2 <= len(u) <= 80 and 2 <= len(a) <= 120): continue
                k = hashlib.sha1((u + "|" + a).encode()).hexdigest()
                if k in seen: continue
                seen.add(k); pairs.append({"u": u, "a": a})
    rnd = __import__("random"); rnd.seed(7); rnd.shuffle(pairs)
    (out / "pairs.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in pairs) + "\n", encoding="utf-8")
    lens = [len(x["a"]) for x in pairs]
    markers = ("啊", "呗", "嘛", "咋", "啥", "哈", "呀", "嗯", "哦", "就")
    cnt = collections.Counter()
    for x in pairs:
        for m in markers: cnt[m] += x["a"].count(m)
    manifest = {"source": "hysi-lab/lccc_large (LCCC base, MIT)", "conversations": convs,
                "pairs": len(pairs), "len_median": statistics.median(lens) if lens else 0,
                "len_mean": round(statistics.mean(lens), 1) if lens else 0,
                "question_pct": round(100 * sum(1 for x in pairs if "？" in x["a"]) / max(1, len(pairs))),
                "markers_per": round(sum(cnt.values()) / max(1, len(pairs)), 2),
                "note": "清洗后仅作'像人'参照/reward，不直接当训练答案；数据不入 git"}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
