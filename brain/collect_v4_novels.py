#!/usr/bin/env python3
"""V4 小说语料收集：公版中文小说（Wikisource）→ 人物/心理/场景摘录。

- 只抓 Wikisource 标注公版的中文作品（鲁迅/郁达夫/朱自清/儒林外史/老残游记/红楼梦）；
- 只存 80–300 字摘录 + 来源/作者/作品/许可/技法标签，不存整本；仅作风格参考，不整段抄入训练/上线；
- 技法标签是关键词启发式（psych/scene/character），人工抽检；不是文学评论。
用法：python brain/collect_v4_novels.py [--out data/v4_corpus/novels]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UA = "XiaomanV4Corpus/1.0 (local research; non-commercial; contact owner)"
API = "https://zh.wikisource.org/w/api.php"

SOURCES = [
    ("狂人日記", "魯迅", 1918, "呐喊"), ("孔乙己", "魯迅", 1919, "呐喊"), ("藥", "魯迅", 1919, "呐喊"),
    ("故鄉", "魯迅", 1921, "呐喊"), ("阿Ｑ正傳", "魯迅", 1921, "呐喊"), ("祝福", "魯迅", 1924, "彷徨"),
    ("傷逝", "魯迅", 1925, "彷徨"), ("在酒樓上", "魯迅", 1924, "彷徨"), ("孤獨者", "魯迅", 1925, "彷徨"),
    ("從百草園到三味書屋", "魯迅", 1926, "朝花夕拾"), ("藤野先生", "魯迅", 1926, "朝花夕拾"),
    ("范愛農", "魯迅", 1926, "朝花夕拾"), ("父親的病", "魯迅", 1926, "朝花夕拾"),
    ("沉淪 (郁達夫)", "郁達夫", 1921, "沉淪"), ("春風沉醉的晚上", "郁達夫", 1924, "春風沉醉的晚上"),
    ("背影", "朱自清", 1925, "背影"), ("荷塘月色", "朱自清", 1927, "荷塘月色"),
    ("儒林外史/第02回", "吳敬梓", 1750, "儒林外史"), ("儒林外史/第03回", "吳敬梓", 1750, "儒林外史"),
    ("老殘遊記/第02回", "劉鶚", 1907, "老殘遊記"), ("老殘遊記/第03回", "劉鶚", 1907, "老殘遊記"),
    ("紅樓夢/第001回", "曹雪芹", 1791, "紅樓夢"), ("紅樓夢/第003回", "曹雪芹", 1791, "紅樓夢"),
    ("紅樓夢/第006回", "曹雪芹", 1791, "紅樓夢"), ("紅樓夢/第008回", "曹雪芹", 1791, "紅樓夢"),
    ("紅樓夢/第023回", "曹雪芹", 1791, "紅樓夢"), ("紅樓夢/第032回", "曹雪芹", 1791, "紅樓夢"),
    ("紅樓夢/第034回", "曹雪芹", 1791, "紅樓夢"), ("紅樓夢/第097回", "曹雪芹", 1791, "紅樓夢"),
]

PSYCH = ("想", "覺得", "心裏", "心里", "怕", "難過", "难过", "委屈", "恨", "愛", "爱", "歡喜", "欢喜", "悲",
         "寂寞", "孤獨", "孤独", "彷彿", "仿佛", "似乎", "好像", "希望", "後悔", "后悔", "不安", "焦躁", "煩", "烦",
         "羞愧", "惶恐", "疑心", "發抖", "心跳", "眼淚", "眼泪", "哭", "心裏", "心中", "暗想", "尋思", "尋思", "怨",
         "悽", "凄", "酸", "苦", "慌", "怕", "怒", "氣", "气", "悶", "闷", "疑", "妒", "憐", "怜", "捨不得", "舍不得")
SCENE = ("天", "風", "风", "雨", "雪", "夜", "月", "燈", "灯", "街", "路", "屋", "窗", "門", "门", "樹", "树", "花",
         "水", "江", "河", "山", "光", "影", "聲", "声", "香", "味", "冷", "暖", "熱", "热", "暗", "亮", "靜", "静",
         "雲", "云", "霧", "雾", "院子", "屋簷", "屋檐", "天色", "太陽", "太阳", "風裏", "风里", "空氣", "空气", "四周")
CHAR = ("臉", "脸", "眼", "眉", "嘴", "手", "頭髮", "头发", "身", "穿", "衣", "笑", "神情", "面色", "皮膚", "皮肤",
        "個子", "个子", "聲音", "声音", "走路", "坐", "站", "看", "望", "皺", "皱", "點頭", "点头", "搖頭", "摇头",
        "嘴角", "眼眶", "鼻", "額", "额", "肩", "背", "腰", "腳", "脚", "的神色", "模樣", "模样", "打扮")
BAD_MARK = ("本作品收錄於", "本作品收录于", "姊妹计划", "姊妹計劃", "作者：", "維基", "维基", "编辑", "編輯", "←", "→",
            "此版本取自", "數據項", "数据项", "公有领域", "公有領域", "本作品在全世界", "本作品在全世界都屬於公有領域")
SKIP_PAGES = ("百家姓", "千字文", "三字經")


class P(HTMLParser):
    def __init__(self):
        super().__init__(); self.ps = []; self.cur = []; self.inp = False
    def handle_starttag(self, t, a):
        if t == "p": self.inp = True; self.cur = []
    def handle_endtag(self, t):
        if t == "p" and self.inp:
            self.inp = False; self.ps.append("".join(self.cur))
    def handle_data(self, d):
        if self.inp: self.cur.append(d)


def _clean(t: str) -> str:
    t = re.sub(r"&#\d+;|&#x[0-9a-fA-F]+;|&[a-z]+;", "", t)
    t = re.sub(r"\[\[[^\]]*\|([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\[\[([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\{\{[^}]*\}\}", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def fetch_page(page: str, retries: int = 6) -> str:
    args = ["curl", "-s", "-m", "30", "--get", API, "-A", UA,
            "--data-urlencode", "action=parse", "--data-urlencode", f"page={page}",
            "--data-urlencode", "prop=text", "--data-urlencode", "format=json",
            "--data-urlencode", "disablelimitreport=1"]
    last = ""
    for i in range(retries):
        try:
            out = subprocess.run(args, capture_output=True, text=True, timeout=40).stdout
            d = json.loads(out or "{}")
            if "parse" in d:
                return d["parse"].get("text", {}).get("*", "")
            last = str(d.get("error", {}).get("info", "no_parse"))
        except Exception as e:  # noqa: BLE001
            last = f"{type(e).__name__}: {e}"
        time.sleep(2.0 + i * 1.5)
    raise RuntimeError(f"{page}: {last}")


def classify(text: str) -> tuple[str, dict, list[str]]:
    ps = sum(1 for w in PSYCH if w in text)
    sc = sum(1 for w in SCENE if w in text)
    ch = sum(1 for w in CHAR if w in text)
    scores = {"psychology": ps, "scene": sc, "character": ch}
    cat = max(scores, key=scores.get)
    tags = []
    if ps >= 1: tags.append("inner")
    if sc >= 1: tags.append("sensory")
    if ch >= 1: tags.append("body")
    return cat, scores, tags


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=str(ROOT / "data/v4_corpus/novels")); a = ap.parse_args(argv)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    rows = []; seen = set(); by_work = {}
    for page, author, year, work in SOURCES:
        try:
            html = fetch_page(page)
        except Exception as e:  # noqa: BLE001
            print(f"SKIP {page}: {e}", file=sys.stderr); continue
        p = P(); p.feed(html)
        paras = [_clean(x) for x in p.ps]
        kept = 0
        for t in paras:
            if not (85 <= len(t) <= 300): continue
            if any(w in t for w in BAD_MARK): continue
            if t.count("：") >= 3 or t.startswith(("注", "參考", "参考")): continue
            if re.search(r"[A-Za-z]{8,}", t): continue
            h = hashlib.sha1(t.encode()).hexdigest()[:10]
            if h in seen: continue
            cat, scores, tags = classify(t)
            key = (work, cat)
            if by_work.get(key, 0) >= 4: continue
            seen.add(h); by_work[key] = by_work.get(key, 0) + 1; kept += 1
            rows.append({"id": f"n-{len(rows)+1:03d}", "work": work, "author": author, "year": year,
                         "page": page, "category": cat, "tags": tags, "scores": scores,
                         "chars": len(t), "excerpt": t,
                         "license": "公版作品（作者逝世逾50年；Wikisource 中文公版）；摘录仅作 V4 风格参考，不照抄/不整段入训练/不上线",
                         "source": f"https://zh.wikisource.org/wiki/{page}", "source_org": "Wikisource 中文"})
        print(f"{page}: paras={len(paras)} kept={kept}", file=sys.stderr)
    (out / "excerpts.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows) + "\n", encoding="utf-8")
    from collections import Counter
    stats = {"n": len(rows), "by_category": dict(Counter(x["category"] for x in rows)),
             "by_work": dict(Counter(x["work"] for x in rows)), "by_author": dict(Counter(x["author"] for x in rows))}
    (out / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
