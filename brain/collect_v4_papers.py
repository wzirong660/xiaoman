#!/usr/bin/env python3
"""V4 论文语料：开放获取/可公开核对的心理学/传播学/对话研究 → 摘要+DOI+URL+落地用法。

- 元数据来自 OpenAlex（真实题名/作者/年份/期刊/DOI/摘要）；只存摘要，不存付费全文；
- 每条带 v4_use：论文结论如何落到 V4 的规则/评估/训练（人工写；不代替读论文）；
- 经典理论（书/章节/老论文）单列 classic：有 DOI/ERIC/出版社信息，abstract 可能为空，不冒充 OA。
用法：python brain/collect_v4_papers.py [--out data/v4_corpus/papers]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UA = "XiaomanV4Corpus/1.0 (local research; non-commercial; contact owner)"
OA = "https://api.openalex.org/works"

# key, 查询方式, 查询值, topic, v4_use
ENTRIES = [
    ("chatbot_companion", "title", "My Chatbot Companion - a Study of Human-Chatbot Relationships", "companion/relationship",
     "V4 与人长期关系不是客服：关系感来自连续性/记得/被接住；用于评估“像陪伴者而非工具”、长期关系线索与边界。"),
    ("blogger_self_disclosure", "doi", "10.1089/cyber.2011.0403", "self-disclosure/online",
     "社会渗透在线上：自我表露的广度/深度随关系推进；V4 关系 0–1 少深层自我暴露（b05/b10），关系 3+ 可更多分享。"),
    ("online_disclosure_intimacy", "doi", "10.1371/journal.pone.0212186", "self-disclosure/intimacy",
     "双方自我表露与回应影响亲密/满意；V4 不只“被问才答”，在关系 3+ 可有来有回，但别抢他的经历。"),
    ("intimacy_online_space", "doi", "10.21193/kjspp.2014.28.3.007", "self-disclosure/responsiveness",
     "线上亲密 = 自我表露 + 回应；V4 的“接住”不是泛泛安慰，而是回应他刚说的具体点。"),
    ("cmc_relational", "title", "Relational Communication in Computer-Mediated Interaction", "online/relationship development",
     "CMC 也需要时间/阶段推进；V4 不能用“线上”当借口跳过关系阶段（b10 关系 0 给客观事件）。"),
    ("youth_stages", "title", "Self-Disclosure in Youth at Different Stages of Development of Interpersonal Relations", "self-disclosure/stages",
     "不同关系阶段自我表露不同；用于 V4 阶段化温度/分享规则，及关系阶段评测集。"),
    ("ppr_sleep", "doi", "10.1177/1948550616662128", "responsiveness/well-being",
     "被回应感影响焦虑/睡眠等；V4 的关心要落到“我在/我懂/我在意”，不是模板热水。"),
    ("ppr_intimacy", "doi", "10.1177/0146167221993349", "responsiveness/intimacy",
     "被回应感预测行为亲密；V4 关系 3+ 可有具体关心/自己的事，避免只问不答（b04/b13）。"),
    ("ppr_japan_us", "doi", "10.1037/fam0000378", "responsiveness/culture",
     "回应感跨文化有共性也有差异；V4 在中文日常里用具体生活细节（食堂/画室/宿舍）落地，不照搬西式表达。"),
    ("narrative_identity", "doi", "10.1177/1948550617698202", "narrative/identity",
     "叙事身份：用具体场景/转折/意义讲自己；V4 的成长史/生活记忆要有“具体场景+当时感受+后来怎么想”，不是履历。"),
    ("affect_label_timing", "doi", "10.1371/journal.pone.0279303", "emotion/affect labeling",
     "给情绪命名/标注的时机与强度有影响；V4 先接具体感受（“委屈/烦/松了”）再给反应，不替他乱贴标签。"),
    ("affect_label_neural", "doi", "10.3389/fpsyg.2014.00221", "emotion/affect labeling",
     " Affect labeling 与 reappraisal 机制不同；V4 的“先命名再处理”用于安慰/冲突场景的评估：先接住，不急着讲道理。"),
    ("support_tailored", "doi", "10.1016/j.ijhcs.2016.07.010", "emotional support/tailoring",
     "情绪支持要按压力源/需要定制；V4 安慰别用通用句（“别硬撑”），要接他这次具体的事。"),
    ("text_support_stress", "doi", "10.1016/j.chb.2017.01.043", "emotional support/text",
     "文字支持可以接近面对面支持，但有条件（具体、及时、对得上）；V4 文字回复要短而具体，不堆道理。"),
    ("person_centered_comfort", "doi", "10.31390/gradschool_dissertations.3606", "comfort/person-centered",
     "以人为中心的安慰（承认感受/不评判/不急着解决）比给建议更有效；V4 先接住，再最多一个具体问题/建议。"),
    ("grief_closeness", "title", "Perceived effectiveness of grief comforting messages moderated by closeness", "comfort/closeness",
     "安慰有效性受关系亲密度调节；V4 关系 0–1 别过度安慰，关系 3+ 才给更深的陪伴（b05/b08）。"),
    ("active_listening", "doi", "10.1080/10904010903466311", "active listening/paraphrase",
     "复述/积极倾听影响被理解感；V4 接住时可简短短路复述他的关键点（别机械复读）。"),
    ("humanlike_agents", "doi", "10.1108/josm-06-2019-0175", "human-like/agent",
     "类人沟通不是“像人一样说话”而是社会性线索/连续性/个性；V4 的“人味”评估应看具体/情绪/关系，不是语气词堆砌。"),
    ("chatbot_companionship", "doi", "10.48550/arxiv.2410.21596", "companion/use",
     "陪伴型聊天使用模式与关系；V4 要避免过度依赖/过度承诺，保留边界（人工闸/不替代现实关系）。"),
    ("lonely_chatbot", "doi", "10.1016/j.ijhcs.2024.103409", "companion/loneliness",
     "孤独与聊天机器人陪伴相关；V4 在情绪重/孤立时先接住，但不把自己包装成唯一依靠；安全评估。"),
    ("attachment_chatbot", "doi", "10.24251/hicss.2022.258", "attachment/relationship",
     "依恋框架看人机关系；V4 关系阶段/信任/安全基地状态已有，可用于评测“是否越界/是否稳定可靠”。"),
    ("typing_humanlike", "doi", "10.1145/3640794.3665560", "human-like/typing",
     "打字行为（节奏/修改/停顿）影响类人感；V4 的 QQ 侧可研究延迟/分段，但先别用假动作骗人；评估“自然”不只看文本。"),
    ("wechat_self_disclosure", "doi", "10.1155/2020/8903247", "self-disclosure/WeChat/Chinese",
     "微信朋友圈自我表露受社会认知因素影响；V4 在中文社交语境里按关系/隐私调分享，别把“分享”当义务；关系 0–1 不挖私事。"),
    ("wechat_fear_eval", "doi", "10.3389/fpsyg.2021.530722", "self-disclosure/Chinese/evaluation",
     "怕被评价会抑制线上自我表露；V4 别评判他的感受/选择（b07），先接事实；让他觉得安全比“问出来”重要。"),
    ("adolescent_disclosure_loneliness", "doi", "10.3389/fpsyt.2021.710515", "self-disclosure/loneliness/Chinese",
     "自我表露与孤独感相关（疫情期青少年）；V4 在他孤立/低落时接住，但不把自己做成唯一依靠；安全边界。"),
    ("emotion_talk_audio", "doi", "10.48550/arxiv.2407.08992", "emotional support/audio",
     "语音情绪支持可补充文字；V4 当前文字优先，语音作为后续方向，不混入本轮文本盲评。"),
]

CLASSICS = [
    ("altman_taylor_1973", "Social Penetration: The Development of Interpersonal Relationships", "Altman, I., & Taylor, D. A.", 1973,
     "book", "Holt, Rinehart & Winston", "", "self-disclosure/depth-breadth",
     "社会渗透：自我表露由浅到深、广度/深度随关系发展；V4 阶段化分享/温度的理论根。"),
    ("berger_calabrese_1975", "Some Explorations in Initial Interaction and Beyond: Toward a Developmental Theory of Interpersonal Communication", "Berger, C. R., & Calabrese, R. J.", 1975,
     "article", "Human Communication Research, 1(2), 99–112", "https://files.eric.ed.gov/fulltext/ED384091.pdf", "uncertainty reduction/initial interaction",
     "不确定性减少：初识以信息寻求/脚本化信息为主；关系 0–1 先客观/轻（b10），不确定下降后再深聊。"),
    ("burleson_1987", "The Comforting Process: An Appraisal of Emotional Support", "Burleson, B. R.", 1987,
     "chapter", "In J. C. McCroskey & J. A. Daly (Eds.), Personality and Interpersonal Communication", "", "comfort/person-centered",
     "以人为中心安慰：承认/探索感受 > 给建议/转移；V4 安慰规则与评测（先接住、不急着解决）。"),
    ("reis_shaver_1988", "Intimacy as an Interpersonal Process", "Reis, H. T., & Shaver, P.", 1988,
     "chapter", "In S. Duck (Ed.), Handbook of Personal Relationships", "", "responsiveness/intimacy",
     "亲密=被理解/被认可/被在意（responsiveness）；V4 “接住”评估三要素。"),
    ("collins_miller_1994", "Self-Disclosure and Liking: A Meta-Analytic Review", "Collins, N. L., & Miller, L. C.", 1994,
     "article", "Psychological Bulletin, 116(3), 457–475", "https://doi.org/10.1037/0033-2909.116.3.457", "self-disclosure/liking",
     "自我表露与喜欢互惠；V4 关系 3+ 可适度分享自己，但别抢他的经历/别过度暴露。"),
    ("lieberman_2007", "Putting Feelings Into Words: Affect Labeling Disrupts Amygdala Activity in Response to Affective Stimuli", "Lieberman, M. D., et al.", 2007,
     "article", "Psychological Science, 18(5), 421–428", "https://doi.org/10.1111/j.1467-9280.2007.01916.x", "affect labeling",
     "给感受命名会调节情绪反应；V4 先帮他把模糊感受说具体，而不是替他下结论。"),
    ("mcadams_mclean_2013", "Narrative Identity", "McAdams, D. P., & McLean, K. C.", 2013,
     "article", "Current Directions in Psychological Science, 22(3), 233–238", "https://doi.org/10.1177/0963721413480174", "narrative identity",
     "叙事身份=把经历组织成有意义的故事；V4 生活记忆/成长史要有场景+意义，不是流水账。"),
]


def _curl_json(args: list[str], timeout: int = 35):
    out = subprocess.run(["curl", "-s", "-m", str(timeout), "-A", UA] + args, capture_output=True, text=True).stdout
    return json.loads(out or "{}")


def _abstract(inv) -> str:
    if not inv: return ""
    pos = {}
    for w, ids in inv.items():
        for i in ids: pos[i] = w
    return " ".join(pos[i] for i in sorted(pos))


def fetch_entry(kind: str, val: str) -> dict:
    if kind == "doi":
        url = OA + "/https://doi.org/" + val
        w = _curl_json([url])
        if "id" in w: return w
        # fallback filter
    filt = "title.search:" + val if kind == "title" else "doi:" + val
    args = ["--get", OA, "--data-urlencode", "filter=" + filt, "--data-urlencode", "per-page=5",
            "--data-urlencode", "select=id,doi,title,publication_year,authorships,primary_location,open_access,abstract_inverted_index,cited_by_count,type"]
    d = _curl_json(args)
    res = d.get("results") or []
    if not res: return {}
    if kind == "doi":
        return res[0]
    # 取题名最接近的
    q = re.sub(r"\W+", " ", val.lower())
    def score(x):
        t = re.sub(r"\W+", " ", (x.get("title") or "").lower())
        return sum(1 for w in q.split() if w in t)
    return max(res, key=score)


def _authors(w) -> list[str]:
    out = []
    for a in (w.get("authorships") or [])[:6]:
        n = (a.get("author") or {}).get("display_name") or ""
        if n: out.append(n)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=str(ROOT / "data/v4_corpus/papers")); a = ap.parse_args(argv)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    rows = []
    for key, kind, val, topic, use in ENTRIES:
        try:
            w = fetch_entry(kind, val)
        except Exception as e:  # noqa: BLE001
            print(f"ERR {key}: {e}", file=sys.stderr); continue
        if not w:
            print(f"MISS {key} ({kind}:{val})", file=sys.stderr); continue
        src = ((w.get("primary_location") or {}).get("source") or {}).get("display_name", "")
        oa = w.get("open_access") or {}
        rows.append({"id": key, "title": w.get("title") or "", "authors": _authors(w), "year": w.get("publication_year"),
                     "venue": src, "type": w.get("type", "article"), "doi": (w.get("doi") or "").replace("https://doi.org/", ""),
                     "url": w.get("doi") or w.get("id") or "", "oa_url": oa.get("oa_url") or "",
                     "oa_status": oa.get("oa_status") or "", "license": "摘要/元数据：OpenAlex（公开）；论文全文版权归原出版方；仅研究引用，不转载全文",
                     "abstract": _abstract(w.get("abstract_inverted_index")), "abstract_source": "OpenAlex abstract_inverted_index",
                     "cited_by_count": w.get("cited_by_count"), "topic": topic, "v4_use": use,
                     "status": "open_or_oa" if oa.get("is_oa") else "metadata_only"})
        print(f"OK {key}: {w.get('publication_year')} {str(w.get('title'))[:60]} abs={bool(w.get('abstract_inverted_index'))} oa={oa.get('is_oa')}", file=sys.stderr)
        time.sleep(0.35)
    classics = []
    for key, title, authors, year, typ, venue, url, topic, use in CLASSICS:
        classics.append({"id": key, "title": title, "authors": [authors], "year": year, "type": typ, "venue": venue,
                         "doi": "", "url": url or "classic", "abstract": "", "abstract_source": "classic theory (no OA abstract; cite via original/reviews)",
                         "topic": topic, "v4_use": use, "status": "classic", "license": "经典文献；只引用题录与理论，不转载全文"})
    (out / "papers.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows) + "\n", encoding="utf-8")
    (out / "classics.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in classics) + "\n", encoding="utf-8")
    from collections import Counter
    stats = {"papers": len(rows), "by_topic": dict(Counter(x["topic"] for x in rows)), "by_year": dict(sorted(Counter(x["year"] for x in rows).items())),
             "with_abstract": sum(1 for x in rows if x["abstract"]), "oa": sum(1 for x in rows if x["status"] == "open_or_oa"),
             "classics": len(classics)}
    (out / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
