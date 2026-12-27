"""从旧聊天抽语料卡；只在本机生成 data/style-cards.jsonl，不进 Git。"""
import json, re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/"data/legacy-chat.jsonl"; OUT=ROOT/"data/style-cards.jsonl"
BAD=("想你","喜欢","宝宝","乖","抱","亲","爱","见面","过来","一起","今晚","睡","年糕","宜昌","武汉","昙华林","陈老师","阿禾","咕嘎","本地助手")
FACT=("食堂","图书馆","宿舍","画室","课","老师","猫","雨","太阳","外卖","水果","橘子","纸","洗澡","洗衣","面膜","伞","咖啡","画")
def scene(h):
    if any(k in h for k in ("hello","嗨","在吗","早","晚安")): return "greeting"
    if any(k in h for k in ("累","难受","烦","心情","撑","难过")): return "care"
    if any(k in h for k in ("傻","笨","冷淡","烦不烦","嫌")): return "tease"
    if any(k in h for k in ("照片","见面","出来","过去找你","来武汉")): return "boundary"
    if any(k in h for k in ("明天","周末","几点","课","计划")): return "plan"
    return "daily"
def safe(h,r):
    if not(4<=len(h)<=40 and 4<=len(r)<=42): return False
    if any(x in h+r for x in BAD): return False
    if any(x in r for x in ("http","微信","QQ","电话","地址")): return False
    if len(re.findall(r"\d",r))>2: return False
    return True
rows=[json.loads(x) for x in SRC.read_text(encoding="utf-8").splitlines() if x.strip()]
cards=[]; seen=set()
for a,b in zip(rows,rows[1:]):
    if a.get("role")!="user" or b.get("role")!="assistant": continue
    h=(a.get("text") or "").strip(); r=(b.get("text") or "").strip()
    if not safe(h,r): continue
    key=(h,r)
    if key in seen: continue
    seen.add(key)
    fact_risk=any(k in r for k in FACT)
    cards.append({"id":f"sc-{len(cards)+1:03d}","scene":scene(h),"stage":1,"his":h,"her":r,
                  "usage":"offline_only",
                  "use":["rhythm"]+(["receive"] if scene(h) in ("care","tease") else []),
                  "content_policy":"only_style_no_fact","source":"legacy-qq"})
    if len(cards)>=160: break
OUT.write_text("\n".join(json.dumps(x,ensure_ascii=False) for x in cards),encoding="utf-8")
print(len(cards),OUT)
