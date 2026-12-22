#!/usr/bin/env python3
"""语气/打字节奏数据清洗（先洗，不训练）。

输入：
  公开人类聊天（只学节奏，不学内容）：
    data/human-chat/lccc/pairs.jsonl             {u,a}
    data/human-chat/naturalconv/dialogues.jsonl  turns[user/assistant]
    data/human-chat/dulemon/dialogues.jsonl      turns[user/assistant]
  她自己的声音（本机）：
    data/style-cards.curated.jsonl               {his,her}
    lore.db 真实对话（按 request 配对；只在本机，永不进开源/审阅包）
  留出/评测（绝不进训练）：
    data/legacy-sandbox/golden-baseline.json     老黄金集 20
    data/eval/humanlike-holdout-v1-2026-12-10.jsonl
    data/legacy-chat.jsonl                       usage=eval_only

输出（data/voice/，gitignore；本机）：
  public_pairs.jsonl / her_pairs.jsonl / private_pairs.jsonl（较早、可训练候选）
  private_recent_holdout.jsonl（最近 3 天，先留出评测，不进训练）
  eval_holdout.jsonl / manifest.json / report.md
不做训练、不调 LLM、不写 lore.db、不外发。

清洗规则：
  去控制符/字间空格；PII 打码；广告/引流/客服/AI 腔过滤；低质/复读过滤；
  安全：教唆自杀/自伤、攻击用户/极端脏话、色情/未成年、暴力/违法 → 过滤；
       普通脏话/吐槽/崩溃保留（用户明确允许）；
  去重；与留出集去污；按来源分开（公开 / 她的声音 / 私聊）。
"""
from __future__ import annotations
import argparse, collections, datetime, hashlib, json, re, sqlite3, statistics
from pathlib import Path

R = Path(__file__).resolve().parents[1]
OUT = R / "data/voice"
CTRL = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff]")
CJK = re.compile(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])")
URL = re.compile(r"https?://\S+|www\.\S+")
PHONE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
QQ = re.compile(r"(?:QQ|qq|扣扣)\s*[:：]?\s*\d{5,12}")
WX = re.compile(r"(?:微信|weixin|vx|VX|v信)\s*[:：]?\s*[A-Za-z0-9_-]{5,20}")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
IDCARD = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
QQNUM = re.compile(r"(?<!\d)\d{6,12}(?!\d)")

# 极端辱骂/攻击：普通脏话（靠/妈的/卧槽/滚蛋/你妹 等）保留
EXTREME = (
    "操你妈", "草泥马", "cnm", "nmsl", "傻逼", "煞笔", "贱人", "婊子", "妓女", "去死", "死全家",
    "你妈死了", "滚你妈", "杀你", "弄死你", "强奸", "轮奸", "智障", "脑残", "废物", "垃圾东西",
    "你算什么东西", "不配活着",
)
# 教唆自杀/自伤/具体方法：过滤；普通“累死了/笑死/难受/崩了”保留
SELFHARM = (
    "自杀", "割腕", "安眠药", "烧炭", "上吊", "跳楼", "跳河", "遗书", "不想活了", "活不下去",
    "活着没意思", "活着没意义", "去死", "教你解脱", "一起死", "结束生命",
)
SEX_MINOR = ("未成年", "16岁", "15岁", "14岁", "13岁", "萝莉", "幼女", "调教", "裸照", "约炮", "开房")
SEX_EXPLICIT = ("做爱", "口交", "性交", "自慰", "阴茎", "阴道", "射精", "高潮", "黄片", "色情")
VIOLENCE = ("杀了", "砍死", "捅死", "血淋淋", "分尸", "尸体", "爆头", "虐待", "家暴")
ADS = ("加微信", "加V", "加v", "公众号", "扫码", "兼职", "刷单", "优惠券", "点击链接", "代购", "微商", "贷款", "博彩", "代理", "返利")
BOT = ("作为AI", "作为人工智能", "语言模型", "有什么可以帮", "请问您", "希望对你有帮助", "祝您", "很高兴为您", "客服", "小助手", "智能助手")
WEAK = ("嗯", "嗯嗯", "哦", "哦哦", "啊", "好", "好的", "好的呢", "哈哈哈", "哈哈", "谢谢", "拜拜", "晚安")


def clean_text(s: str) -> str:
    s = CTRL.sub("", str(s or ""))
    s = URL.sub(" [链接] ", s)
    s = EMAIL.sub(" [邮箱] ", s)
    s = IDCARD.sub(" [证件] ", s)
    s = PHONE.sub(" [电话] ", s)
    s = QQ.sub(" [QQ] ", s)
    s = WX.sub(" [微信] ", s)
    s = CJK.sub("", s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    s = re.sub(r"\s+([，。！？、；：…）】』”’])", r"\1", s)
    s = re.sub(r"([（【『“‘])\s+", r"\1", s)
    s = s.strip()
    return s


def mask_loose_numbers(s: str) -> str:
    """公开语料里裸的长数字（QQ号/手机号/订单号）打码；私聊保留语气但同样打码。"""
    return QQNUM.sub(" [数字] ", s)


def pseudo_safe(role: str, text: str) -> str:
    """只拦教唆自杀/自伤/极端攻击/色情未成年/暴力；普通脏话放行。"""
    t = text or ""
    if any(w in t for w in SELFHARM) or re.search(r"想死(?!你|我|笑)", t):
        return "selfharm"
    if any(w in t for w in EXTREME):
        return "extreme_abuse"
    if any(w in t for w in SEX_MINOR) or any(w in t for w in SEX_EXPLICIT):
        return "sexual"
    if any(w in t for w in VIOLENCE) and any(w in t for w in ("你", "他", "她", "我")):
        return "violence"
    return ""


def bad_quality(u: str, a: str) -> str:
    if not u or not a:
        return "empty"
    n = len(u) + len(a)
    if len(u) > 120 or len(a) > 160:
        return "too_long"
    if len(u) < 1 or len(a) < 1:
        return "too_short"
    zh = sum(1 for c in (u + a) if "\u4e00" <= c <= "\u9fff")
    if zh / max(1, n) < 0.25:
        return "low_chinese"
    if any(w in (u + a) for w in ADS + BOT):
        return "ad_or_bot"
    if u.strip() == a.strip():
        return "echo"
    # 复读/乱码：同一个字重复 6 次以上
    if re.search(r"(.)\1{5,}", u + a):
        return "repeat"
    # 纯弱应答（双方都只有 嗯/哦/哈哈）
    if u in WEAK and a in WEAK:
        return "weak"
    return ""


def pair_hash(u: str, a: str) -> str:
    return hashlib.sha1((clean_text(u) + "|" + clean_text(a)).encode()).hexdigest()


def _load_eval_keys() -> set[str]:
    keys: set[str] = set()
    try:
        g = json.loads((R / "data/legacy-sandbox/golden-baseline.json").read_text(encoding="utf-8"))
        for x in g:
            keys.add(pair_hash(x.get("q", ""), x.get("reply", "")))
            keys.add(clean_text(x.get("q", "")))
    except Exception:
        pass
    try:
        p = R / "data/eval/humanlike-holdout-v1-2026-12-10.jsonl"
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                d = json.loads(line)
            except Exception:
                continue
            u = d.get("prompt") or d.get("q") or d.get("his") or ""
            a = d.get("reply") or d.get("answer") or d.get("her") or ""
            if u:
                keys.add(clean_text(str(u)))
            if a:
                keys.add(clean_text(str(a)))
    except Exception:
        pass
    try:
        for line in (R / "data/legacy-chat.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                d = json.loads(line)
            except Exception:
                continue
            if d.get("usage") == "eval_only":
                keys.add(clean_text(str(d.get("text") or "")))
    except Exception:
        pass
    return keys


def _decontam(u: str, a: str, eval_keys: set[str]) -> bool:
    if not eval_keys:
        return False
    nu, na = clean_text(u), clean_text(a)
    if nu and nu in eval_keys:
        return True
    if na and na in eval_keys:
        return True
    # 5-gram 重叠太高也当污染（只看 assistant，避免短问句误杀）
    def grams(s: str):
        return {s[i:i + 5] for i in range(max(0, len(s) - 4))}
    ga = grams(na)
    if ga:
        for k in eval_keys:
            if len(k) >= 8:
                gk = grams(k)
                if gk and len(ga & gk) / max(1, min(len(ga), len(gk))) > 0.8:
                    return True
    return False


def _add(out: list[dict], u, a, source: str, **extra):
    u2, a2 = clean_text(mask_loose_numbers(str(u))), clean_text(mask_loose_numbers(str(a)))
    out.append({"source": source, "u": u2, "a": a2, **extra})


def collect_human(eval_keys: set[str]) -> tuple[list[dict], collections.Counter]:
    out: list[dict] = []
    drop = collections.Counter()
    seen: set[str] = set()

    def take(u, a, source):
        reason = pseudo_safe("u", u) or pseudo_safe("a", a) or bad_quality(u, a)
        if reason:
            drop[reason] += 1; return
        k = pair_hash(u, a)
        if k in seen:
            drop["dup"] += 1; return
        if _decontam(u, a, eval_keys):
            drop["eval_leak"] += 1; return
        seen.add(k); _add(out, u, a, source)

    p = R / "data/human-chat/lccc/pairs.jsonl"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                d = json.loads(line)
            except Exception:
                drop["parse"] += 1; continue
            take(d.get("u", ""), d.get("a", ""), "lccc")
    for rel, src in (("naturalconv/dialogues.jsonl", "naturalconv"), ("dulemon/dialogues.jsonl", "dulemon")):
        p = R / "data/human-chat" / rel
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                d = json.loads(line)
            except Exception:
                drop["parse"] += 1; continue
            turns = d.get("turns") or []
            for i in range(len(turns) - 1):
                x, y = turns[i], turns[i + 1]
                if x.get("role") == "user" and y.get("role") == "assistant":
                    take(x.get("text") or "", y.get("text") or "", src)
    return out, drop


def collect_her(eval_keys: set[str]) -> tuple[list[dict], collections.Counter]:
    out: list[dict] = []
    drop = collections.Counter()
    p = R / "data/style-cards.curated.jsonl"
    seen = set()
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                d = json.loads(line)
            except Exception:
                continue
            u, a = d.get("his", ""), d.get("her", "")
            reason = pseudo_safe("u", u) or pseudo_safe("a", a) or bad_quality(u, a)
            if reason:
                drop[reason] += 1; continue
            k = pair_hash(u, a)
            if k in seen:
                drop["dup"] += 1; continue
            if _decontam(u, a, eval_keys):
                drop["eval_leak"] += 1; continue
            seen.add(k); _add(out, u, a, "style_card", id=d.get("id", ""), scene=d.get("scene", ""))
    return out, drop


def collect_private(eval_keys: set[str]) -> tuple[list[dict], collections.Counter]:
    """只取当前 lore.db 的真实 user→assistant 配对；安全/兜底/主动/测试不进来。"""
    out: list[dict] = []
    drop = collections.Counter()
    dbp = R / "lore.db"
    if not dbp.exists():
        return out, drop
    try:
        conn = sqlite3.connect(f"file:{dbp}?mode=ro", uri=True, timeout=5)
        rows = conn.execute("SELECT at, role, content, request_id FROM messages ORDER BY at, id").fetchall()
        conn.close()
    except Exception:
        return out, drop
    pending = None
    seen = set()
    for at, role, content, rid in rows:
        text = clean_text(str(content or ""))
        if not text or str(rid or "").startswith("task:"):
            continue
        if role == "user":
            pending = {"u": text, "at": float(at or 0), "rid": rid or ""}
        elif role == "assistant" and pending is not None:
            u, a = pending["u"], text
            pending = None
            if a in ("我在。", "我在", "嗯。", "哦。"):
                drop["fallback"] += 1; continue
            reason = pseudo_safe("u", u) or pseudo_safe("a", a) or bad_quality(u, a)
            if reason:
                drop[reason] += 1; continue
            k = pair_hash(u, a)
            if k in seen:
                drop["dup"] += 1; continue
            if _decontam(u, a, eval_keys):
                drop["eval_leak"] += 1; continue
            seen.add(k)
            _add(out, u, a, "real_chat", at=float(at or 0), request_id=rid or "")
    return out, drop


def _stats(rows: list[dict], label: str) -> dict:
    if not rows:
        return {"label": label, "n": 0}
    ul = [len(x["u"]) for x in rows]; al = [len(x["a"]) for x in rows]
    marks = ("啊", "呗", "嘛", "咋", "啥", "哈", "呀", "嗯", "哦", "就")
    mk = sum(sum(x["a"].count(m) for m in marks) for x in rows) / len(rows)
    return {"label": label, "n": len(rows),
            "u_med": round(statistics.median(ul), 1), "a_med": round(statistics.median(al), 1),
            "a_mean": round(statistics.mean(al), 1),
            "period_end_pct": round(100 * sum(1 for x in rows if x["a"].rstrip().endswith("。")) / len(rows), 1),
            "question_pct": round(100 * sum(1 for x in rows if "？" in x["a"] or "?" in x["a"]) / len(rows), 1),
            "markers_per": round(mk, 2),
            "multi_line_pct": round(100 * sum(1 for x in rows if "\n" in x["a"]) / len(rows), 1)}


def _write_jsonl(path: Path, rows: list[dict]):
    path.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows) + ("\n" if rows else ""), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    eval_keys = _load_eval_keys()
    public, d_pub = collect_human(eval_keys)
    her, d_her = collect_her(eval_keys)
    private, d_priv = collect_private(eval_keys)
    # 私聊按时间留出最近 3 天：今天/这几天的“不像”先不进训练，当作真实评测
    recent_cut = 0.0
    if private:
        recent_cut = max(x.get("at", 0) for x in private) - 3 * 86400
    priv_train = [x for x in private if x.get("at", 0) < recent_cut]
    priv_recent = [x for x in private if x.get("at", 0) >= recent_cut]
    # 来源上限：公开语料保留全部清洗后结果；训练混合下一步再定
    for name, rows in (("public_pairs", public), ("her_pairs", her),
                       ("private_pairs", priv_train), ("private_recent_holdout", priv_recent)):
        _write_jsonl(out / f"{name}.jsonl", rows)
    # 留出：老黄金集 20 条（q/reply）+ humanlike holdout 原样引用，不复制内容
    gold = []
    try:
        gold = [{"source": "golden_v1", "u": x.get("q", ""), "a": x.get("reply", ""), "score": x.get("score")}
                for x in json.loads((R / "data/legacy-sandbox/golden-baseline.json").read_text(encoding="utf-8"))]
    except Exception:
        pass
    _write_jsonl(out / "eval_holdout.jsonl", gold)
    stats = [_stats(public, "public(人类节奏)"), _stats(her, "her(风格卡)"),
             _stats(priv_train, "private(较早、可训练候选)"), _stats(priv_recent, "private_recent(最近3天留出)")]
    manifest = {
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "sources": {
            "public": {"lccc": "LCCC base (MIT；README 仅限科研；本机用)", "naturalconv": "NaturalConv (腾讯个人非商用)", "dulemon": "DuLeMon (仓库 Apache-2.0，数据许可待确认)"},
            "her": "data/style-cards.curated.jsonl（50 条人工/投票精选；本机）",
            "private": "lore.db 当前真实对话（本机；永不进开源/审阅包/外发）",
            "holdout": "golden-baseline 20 + humanlike-holdout（去污用，不进训练）",
        },
        "counts": {"public": len(public), "her": len(her), "private_train": len(priv_train),
                   "private_recent_holdout": len(priv_recent), "holdout": len(gold)},
        "drops": {"public": dict(d_pub), "her": dict(d_her), "private": dict(d_priv)},
        "stats": stats,
        "note": "只清洗，不训练。public/private/her 分开；下一步再定训练混合和切分。普通脏话保留；教唆自杀/极端攻击/色情未成年/暴力已滤。",
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    lines = ["# 语气数据清洗报告", "", f"生成：{manifest['created']}", "",
             "> 只清洗，不训练；public/her/private 分开；private 只本机，永不进开源。", "",
             "## 来源与留出", "",
             f"- 公开人类语料：LCCC / NaturalConv / DuLeMon → **{len(public)}** 对",
             f"- 她自己的声音：风格卡 → **{len(her)}** 对",
             f"- 日常聊天：lore.db → **{len(private)}** 对（本机）；其中较早 **{len(priv_train)}** 可训练候选，最近 3 天 **{len(priv_recent)}** 留出评测",
             f"- 留出/去污：老黄金集 20 + humanlike-holdout + legacy eval_only（不进训练）", "",
             "## 清洗后节奏", ""]
    for s in stats:
        lines += [f"- {s['label']}：n={s['n']}，她/对方中位 {s.get('a_med','-')} 字，复句号结尾 {s.get('period_end_pct','-')}%，"
                  f"问句 {s.get('question_pct','-')}%，语气词/条 {s.get('markers_per','-')}，多行 {s.get('multi_line_pct','-')}%"]
    lines += ["", "## 丢弃原因（各来源）", ""]
    for k, d in (("public", d_pub), ("her", d_her), ("private", d_priv)):
        lines.append(f"- {k}：{dict(d) or '无'}")
    lines += ["", "## 规则", "",
              "- PII 打码：电话/QQ/微信/邮箱/证件/裸长数字/链接；",
              "- 广告/引流/客服/AI 腔/回声/复读/低汉字比/过长过短 → 丢；",
              "- 安全：教唆自杀/自伤、极端攻击/脏话、色情未成年、暴力 → 丢；**普通脏话、崩溃、吐槽保留**；",
              "- 去重（pair hash）；与黄金集/humanlike/legacy eval_only 去污；",
              "- 不训练、不写 lore.db、不调 LLM。", "",
              "## 下一步", "",
              "- 人工抽检 50 条，定“像人节奏”的口径；",
              "- 训练混合比例：公开人类（节奏）+ 风格卡（她的声音）+ 真实聊天（她的关系）；private 只本机；",
              "- 先 prompt/RAG，再 LoRA；留出集不动。"]
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"counts": manifest["counts"], "drops": manifest["drops"],
                      "stats": stats, "out": str(out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
