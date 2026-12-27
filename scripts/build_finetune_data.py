#!/usr/bin/env python3
"""把收集到的语料/风格卡/真实对话整理成 LoRA 训练集（本地训练用，不入 git）。

输出：data/finetune/train.jsonl / valid.jsonl / manifest.json
格式：{"messages":[{"role":"system",...},{"role":"user",...},{"role":"assistant",...}]}

来源：
1 persona-v2.md（system）
2 data/style-cards.curated.jsonl（她的 50 条风格卡）
3 lore.db 真实对话（user→assistant 配对；私密，只在本机训练）
4 data/human-chat 的人类对话（NaturalConv/DuLeMon，抽样教节奏，不教事实）
"""
from __future__ import annotations
import argparse, hashlib, json, random, re, sqlite3, sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
PERSONA = (R / "persona-v2.md").read_text(encoding="utf-8")
SYSTEM = PERSONA + "\n\n（训练用：你是在跟一个人聊天，别客服腔、别写作文、别编没发生的事。）"
# 训练里不塞用户私人档案：默认只学语气，不学隐私


def clean(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").strip())


def sample(u: str, a: str) -> dict | None:
    u, a = clean(u), clean(a)
    if not u or not a or len(u) > 120 or len(a) > 160:
        return None
    return {"messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": u},
                         {"role": "assistant", "content": a}]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(R / "data/finetune"))
    ap.add_argument("--human-limit", type=int, default=2000)
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    rows, seen = [], set()

    def add(u, a):
        x = sample(u, a)
        if not x: return
        k = hashlib.sha1((x["messages"][1]["content"] + "|" + x["messages"][2]["content"]).encode()).hexdigest()
        if k in seen: return
        seen.add(k); rows.append(x)

    # 1) 风格卡
    for line in (R / "data/style-cards.curated.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip(): continue
        d = json.loads(line); add(d.get("his", ""), d.get("her", ""))
    n_style = len(rows)
    # 2) 真实对话
    db = R / "lore.db"
    if db.exists():
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        msgs = conn.execute("SELECT role,content FROM messages ORDER BY id").fetchall()
        conn.close()
        last = ""
        for role, content in msgs:
            if role == "user": last = content
            elif role == "assistant" and last: add(last, content); last = ""
    n_real = len(rows) - n_style
    # 3) 人类对话抽样
    human = []
    for rel in ("naturalconv/dialogues.jsonl", "dulemon/dialogues.jsonl"):
        p = R / "data/human-chat" / rel
        if not p.exists(): continue
        for line in p.read_text(encoding="utf-8").splitlines():
            try: d = json.loads(line)
            except Exception: continue
            turns = d.get("turns") or []
            for i in range(len(turns) - 1):
                x, y = turns[i], turns[i + 1]
                if x.get("role") in ("user", "human", "A") and y.get("role") in ("assistant", "bot", "B"):
                    human.append((x.get("text") or x.get("content"), y.get("text") or y.get("content")))
    random.seed(7); random.shuffle(human)
    before = len(rows)
    for u, a in human[:a.human_limit]:
        add(u, a)
    n_human = len(rows) - before
    random.seed(11); random.shuffle(rows)
    cut = max(1, int(len(rows) * 0.98))
    train, valid = rows[:cut], rows[cut:]
    for name, data in (("train", train), ("valid", valid)):
        (out / f"{name}.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in data) + "\n",
                                           encoding="utf-8")
    manifest = {"style_cards": n_style, "real": n_real, "human": n_human,
                "train": len(train), "valid": len(valid), "system_chars": len(SYSTEM)}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
