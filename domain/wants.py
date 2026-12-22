"""她自己想做的事：不是课/作业/接单，也不是等他安排。

研究依据（论文题名/卷期已核；见 docs/experiments/papers-motivation-2026-12-15.md、docs/experiments/papers-simulation-2026-12-16.md）：
- 自我决定理论 SDT（Deci & Ryan, 2000, *The "what" and "why" of goal pursuits*,
  Psychological Inquiry 11(4)）：自主/胜任/归属三种基本需要；self_pick 必须是**她自己选**，
  不积分、不连续天数、不变成 KPI；过度理由效应（Lepper, Greene & Nisbett, 1973；
  Deci, Koestner & Ryan, 1999）——预期的外部奖励会挤出内在动机。
- 自我一致目标（Sheldon & Elliot, 1999, *Goal striving, need satisfaction, and longitudinal
  well-being: The self-concordance model*, JPSP 76(3)）：为自己想/价值认同而做的目标更持久，
  为了“应该做/怕落后”而做的容易半途而废。每个 want 有 why（为什么做）、need（喂到哪种需要）、
  self_concordance（0-100：自己想/价值认同高，应该做低）。
- 执行意图（Gollwitzer, 1999, *Implementation intentions: Strong effects of simple plans*,
  American Psychologist 54(7)）：把行动绑到具体线索上——“如果 X 出现，就先做 Y”。
  cue 是线索，if_then 是“如果……就先……”的一步（小到能启动）。
- 兴趣四阶段（Hidi & Renninger, 2006）：被触发→想做→在试→有点喜欢（用 stage 表示，可停在任意阶段）；
  允许“今天想歇着”，做完/搁置都不奖惩，只记录。
"""
from __future__ import annotations
import json, time

# 三种基本心理需要（与 agency.needs 对齐）
NEED_KEYS = ("autonomy", "competence", "relatedness")
# 自我一致：自己想（内在兴趣）> 价值认同（identified）> 应该做（introjected/external）
CONCORDANCE = ("自己想", "价值认同", "应该做")
CONCORDANCE_SCORE = {"自己想": 82, "价值认同": 72, "应该做": 48}

# (text, kind, why, cue, need, concordance, if_then)
SEED_WANTS = [
    ("追完一部一直没看完的老剧", "生活", "想知道结局，又懒得每天追", "晚上回宿舍、泡面泡上时看一集",
     "autonomy", "自己想", "如果晚上回宿舍、泡面泡上，就先看一集（不用一次追完）"),
    ("学会做一道菜，或者自己煮一锅奶茶", "生活", "想吃点自己做的，也想省点外卖钱", "周末下午没课，在宿舍小锅试",
     "competence", "自己想", "如果周末下午没课，就先在小锅煮一锅奶茶"),
    ("给年糕挑个新猫抓板/猫条", "家人", "想它了，它都十六岁了", "晚上刷手机时蹲一下优惠，寄回家",
     "relatedness", "价值认同", "如果晚上刷手机，就先蹲十分钟猫抓板/猫条优惠"),
    ("和室友约一顿火锅", "朋友", "小唐作息烦人，但人还行，想缓和一下", "周五晚上没课/接单结款后",
     "relatedness", "价值认同", "如果周五晚上没课/接单结了款，就先发消息问小唐和阿禾要不要拼火锅"),
    ("去江滩看一次日落", "出门", "想在冬天看一次江面", "天气晴的下午没课/傍晚",
     "autonomy", "自己想", "如果天气晴、下午没课，就傍晚去江滩看日落"),
    ("把高中画册/旧照片翻出来整理", "旧事", "最近老想起以前", "周末在宿舍/回家翻箱子",
     "autonomy", "自己想", "如果周末在宿舍/回家，就先翻出旧箱子看十分钟"),
    ("给外婆打个视频，问问她腰还疼不疼", "家人", "她腰不好，想问问", "晚上吃完饭、她还没睡的时候",
     "relatedness", "价值认同", "如果晚上吃完饭、她还没睡，就先给外婆打视频问问腰"),
    ("给自己拍一组冬天的照片", "拍照", "想看看自己 21 岁什么样", "出门那天穿厚外套、光线好的时候",
     "autonomy", "自己想", "如果出门那天光线好，就先拍三张，不用凑齐一组"),
    ("试着自己做一顿饭", "生活", "不想天天食堂/外卖", "周末中午，宿舍小锅/家里",
     "competence", "价值认同", "如果周末中午没课，就先炒一个菜配饭"),
    ("把宿舍桌子/画架位置收拾出来", "生活", "乱得下不去手，想换个心情", "没课的上午/收工后",
     "autonomy", "自己想", "如果没课的上午/收工后，就先清十分钟桌面，不要求一次收完"),
    ("看完那本《油画材料》，或者一本闲书", "看书", "老师提过底料，想弄明白", "睡前/图书馆",
     "competence", "价值认同", "如果睡前/在图书馆，就先翻两页《油画材料》"),
    ("和高中同学约一次", "朋友", "好久没见，怕以后更没机会", "周末/放假回家",
     "relatedness", "应该做", "如果周末/放假回家，就先发消息问高中同学哪天有空"),
    ("写一篇随笔，不给人看", "写东西", "有些话不想发出来，想写给自己", "晚上回宿舍、泡面泡上时先写五行",
     "autonomy", "自己想", "如果晚上回宿舍、泡面泡上，就先写五行，不给任何人看"),
    ("把速写本画满一本", "画画", "想看看一年下来能画多少", "每天出门前/课间十分钟",
     "competence", "自己想", "如果出门前/课间十分钟，就先画两笔速写，不要求画满"),
    ("蹲一个便宜画架/二手", "钱", "宿舍那个太小，想换", "睡前/二手群",
     "autonomy", "自己想", "如果睡前/刷二手群，就先收藏一个便宜的，别急着下单"),
    ("去省博看一次免费展", "出门", "听说有新展，想去看看", "周中没课/周末",
     "autonomy", "自己想", "如果周中没课/周末，就先查一下省博的展到几号"),
    ("学一首新歌，洗澡的时候唱", "听歌", "洗澡老唱同一首，烦了", "洗澡/走路时听",
     "autonomy", "自己想", "如果洗澡/走路时听歌，就先学副歌那两句"),
    ("把旧画翻出来重画一张", "画画", "想看看现在画同一张会怎样", "画室没人/周末",
     "competence", "自己想", "如果画室没人/周末，就先翻出旧画看一遍"),
]

REST_TEXTS = ("今天想歇着", "今天想歇着/随便", "想歇着", "随便", "今天不想做事", "歇着")


def _state(session: str) -> dict:
    from domain.memory import get_state
    return get_state(session)


def _seed_map() -> dict:
    return {t: {"why": w, "cue": c, "need": n, "concordance": cc,
                "self_concordance": CONCORDANCE_SCORE.get(cc, 70), "if_then": it}
            for t, _k, w, c, n, cc, it in SEED_WANTS}


def _infer_concordance(why: str) -> str:
    """没有标注时，从“为什么”里粗判：是自己想要，还是觉得应该做。"""
    w = str(why or "")
    if any(k in w for k in ("应该", "必须", "不得不", "怕以后", "怕来不及", "被催", "催", "别人都",
                            "老师要求", "答应", "不好意思", "不能落后")):
        return "应该做"
    if any(k in w for k in ("想", "喜欢", "好奇", "想看看", "想弄明白", "想吃", "想看", "想换")):
        return "自己想"
    return "价值认同"


def _infer_need(text: str, kind: str = "") -> str:
    """哪个基本需要：关系（人/猫/约）> 胜任（画/学/做）> 自主（默认）。"""
    t = f"{kind} {text}"
    if any(k in t for k in ("家人", "朋友", "室友", "外婆", "年糕", "猫", "同学", "阿禾", "小唐",
                            "火锅", "视频", "约", "家里", "陪")):
        return "relatedness"
    if any(k in t for k in ("画", "速写", "看完", "学", "做", "收", "整", "练", "读", "材料", "煮", "饭")):
        return "competence"
    return "autonomy"


def _if_then_from_cue(cue: str, text: str) -> str:
    """旧数据没有 if_then 时，用 cue 现推一句“如果……就先……”（执行意图）。"""
    c = str(cue or "").strip()
    t = str(text or "").strip()
    if c:
        if "先" in c:
            when, step = c.split("先", 1)
            when = when.strip(" ，,、;；")
            step = step.strip(" ，,、;；")
            if when and step:
                return f"如果{when}，就先{step}"
        if "时" in c:
            when, step = c.rsplit("时", 1)
            when = when.strip(" ，,、;；")
            step = step.strip(" ，,、;；")
            if when and step:
                return f"如果{when}，就先{step}"
        if t:
            return f"如果{c}，就先开个头（{t[:14]}），不用一次做完"
        return f"如果{c}，就先动一下"
    if t:
        return f"如果今天有空，就先做五分钟「{t[:14]}」"
    return ""


def if_then_for(w: dict) -> str:
    """取一个 want 的执行意图；旧数据缺 if_then 时用 cue/text 现推。"""
    if not isinstance(w, dict):
        return ""
    it = str(w.get("if_then") or "").strip()
    if it:
        return it
    return _if_then_from_cue(str(w.get("cue") or ""), str(w.get("text") or ""))


def concordance_of(w: dict) -> int:
    """自我一致分数 0-100（缺字段时按 why 粗判，不崩）。"""
    if not isinstance(w, dict):
        return 70
    try:
        return int(round(float(w.get("self_concordance"))))
    except (TypeError, ValueError):
        pass
    cc = str(w.get("concordance") or "").strip()
    if cc in CONCORDANCE_SCORE:
        return CONCORDANCE_SCORE[cc]
    return CONCORDANCE_SCORE.get(_infer_concordance(str(w.get("why") or "")), 70)


def ensure_wants(session: str, day: str = "") -> list[dict]:
    """没有清单就种一批；旧清单缺 why/cue/stage/need/self_concordance/if_then 的按文字补上（不覆盖已填）。"""
    from domain.memory import set_state
    st = _state(session)
    try:
        ws = json.loads(st.get("her_wants") or "[]")
    except Exception:
        ws = []
    if not isinstance(ws, list) or not ws:
        ws = [{"id": f"want-{i+1}", "text": t, "kind": k, "why": w, "cue": c,
               "need": n, "concordance": cc, "self_concordance": CONCORDANCE_SCORE.get(cc, 70),
               "if_then": it, "status": "想做", "stage": "想做",
               "created": day or "", "updated": day or ""}
              for i, (t, k, w, c, n, cc, it) in enumerate(SEED_WANTS)]
        set_state("her_wants", json.dumps(ws, ensure_ascii=False), session_id=session)
        return ws
    sm = _seed_map()
    changed = False
    for w in ws:
        if not isinstance(w, dict):
            continue
        text = str(w.get("text") or "")
        kind = str(w.get("kind") or "")
        seed = sm.get(text, {})
        orig_why = str(w.get("why") or "")
        orig_cue = str(w.get("cue") or "")
        if not orig_why and seed.get("why"):
            w["why"] = seed["why"]; changed = True
        if not orig_cue and seed.get("cue"):
            w["cue"] = seed["cue"]; changed = True
        if not w.get("stage"):
            w["stage"] = w.get("status") or "想做"; changed = True
        # 自我决定：喂到哪种需要（seed 优先；旧清单按文字/类型推）
        if w.get("need") not in NEED_KEYS:
            w["need"] = seed.get("need") or _infer_need(text, kind); changed = True
        # 自我一致：为什么做（自己想/价值认同/应该做）+ 0-100 分；她自己的 why 优先于 seed
        if w.get("concordance") not in CONCORDANCE:
            if seed.get("concordance") and not orig_why:
                w["concordance"] = seed["concordance"]
            else:
                w["concordance"] = _infer_concordance(str(w.get("why") or ""))
            changed = True
        if w.get("self_concordance") is None:
            w["self_concordance"] = CONCORDANCE_SCORE.get(w["concordance"], 70)
            changed = True
        else:
            try:
                v = int(round(float(w["self_concordance"])))
            except (TypeError, ValueError):
                v = CONCORDANCE_SCORE.get(w["concordance"], 70)
            v = max(0, min(100, v))
            if w.get("self_concordance") != v:
                w["self_concordance"] = v; changed = True
        # 执行意图：如果……就先……；cue 是 seed 的用 seed 写好的，自定义 cue 就现推
        if not w.get("if_then"):
            if seed.get("if_then") and (not w.get("cue") or str(w.get("cue")) == seed.get("cue")):
                w["if_then"] = seed["if_then"]
            else:
                w["if_then"] = _if_then_from_cue(str(w.get("cue") or ""), text)
            changed = True
    if changed:
        set_state("her_wants", json.dumps(ws, ensure_ascii=False), session_id=session)
    return [w for w in ws if isinstance(w, dict)]


def active(ws: list[dict], limit: int = 8) -> list[dict]:
    rows = [w for w in ws if isinstance(w, dict) and w.get("status") != "完成"]
    rows.sort(key=lambda w: (w.get("status") != "在做", str(w.get("updated") or "")))
    return rows[-limit:]


def is_rest(text: str) -> bool:
    return (text or "").strip() in REST_TEXTS or "歇着" in (text or "")


def record_pick(session: str, day: str, text: str, pick_id: str = "") -> dict:
    """记下今天自己找的事：继续清单里的标“在做/在试”；新想的加进清单；允许“今天想歇着”。

    不做 KPI：不积分、不连续天数、不加码；新想的事默认是自己想做的（self_concordance 高）。
    """
    from domain.memory import set_state
    text = (text or "").strip()[:80]
    if is_rest(text):
        set_state("last_rest_day", day, session_id=session)
        return {"id": "", "text": text or "今天想歇着", "status": "歇着"}
    ws = ensure_wants(session, day)
    now = time.time()
    hit = next((w for w in ws if pick_id and w.get("id") == pick_id), None)
    if hit is None:
        hit = next((w for w in ws if text and w.get("text") == text), None)
    if hit is None:
        hit = {"id": f"want-{int(now*1000)}", "text": text or "今天想歇着", "kind": "自己想的",
               "why": "", "cue": "", "need": "autonomy", "concordance": "自己想",
               "self_concordance": CONCORDANCE_SCORE["自己想"],
               "if_then": _if_then_from_cue("", text), "status": "在做", "stage": "在试",
               "created": day, "updated": day}
        ws.append(hit)
    else:
        hit["status"] = "在做"
        hit["stage"] = "在试" if hit.get("stage") in ("想做", "被触发", "", None) else hit.get("stage")
        hit["updated"] = day
        hit["last_pick"] = day
    for w in ws:
        if isinstance(w, dict) and w.get("id") == hit["id"]:
            w.update(hit)
    ws = ws[-30:]
    set_state("her_wants", json.dumps(ws, ensure_ascii=False), session_id=session)
    return hit
