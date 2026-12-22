#!/usr/bin/env python3
"""每天给她排一天：上午/下午/晚上做什么 + 一件今天的小事。

V1 的 day-plan 复刻：世界要自己往前走，她才能在聊天里说出"今天发生了什么"。
每天 07:00 由 launchd 跑一次；同一天重复跑会跳过。

用法：
    python scripts/dayplan.py            # 今天
    python scripts/dayplan.py --day 2026-12-08 --force
"""
from __future__ import annotations
import argparse
import datetime
import json
import os
import re
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
from infrastructure.bootstrap import configure
configure()

WEEKDAY = "一二三四五六日"
SYSTEM = ("你在给一个女生排她今天的生活。她叫余小满，21 岁，武汉读大三，油画系，宜昌人，手头不宽裕。\n"
          "根据课表和手头的事，写她今天三段在做什么，再加一件今天发生的小事（跟她的日子有关：课/吃/猫/钱/朋友/家里/二手/剧/校园；不要每天都是画，不要每天画室/静物）。\n"
          "只输出 JSON：{\"morning\": \"上午在做什么\", \"afternoon\": \"下午在做什么\", "
          "\"evening\": \"晚上在做什么\", \"lunch\": \"中午在哪吃/吃了什么、几点吃完（简短；如“十二点多在食堂吃的，吃完回宿舍了”）\", "
          "\"note\": \"今天发生的一件小事，一句话\", "
          "\"mood\": \"今天的心情，一句话\", \"events\": [\"今天客观发生的事，1-3 条，要具体\"], "
          "\"outing\": \"今天出门去了哪（没出门就空）\", "
          "\"self_pick\": \"今天你自己给自己找的一件想做的事（不是课/作业/接单）\", \"pick_id\": \"清单里的 id；新想就空\", "
          "\"campus\": \"今天校园/班上发生的一件具体事（点名/食堂/小组/老师/同学/快递/四六级/社团/体测等）\", "
          "\"future\": \"今天为以后做的一件小事（问学长/查院校/看招聘/整理作品集/听讲座；没有就空）\"}\n"
          "午饭要说清楚（几点、在哪、吃完没）；如果下午有课，别写到两点还在食堂慢慢吃。"
          "每段不超过 20 字，像随口能说出来的；note/mood 各不超过 25 字；events 每条不超过 25 字。\n"
          "要求：有课的时段必须在课；没课就按她自己的安排；不要编课表，不要写天气以外不确定的东西；不要每天画画，至少一半日子安排非画画的生活。")


def _owner_session() -> str:
    qq = (os.environ.get("QQ_OWNER") or "").strip()
    if not qq:
        try:
            qq = (Path.home() / "dafeiyu/private/owner-qq.txt").read_text(encoding="utf-8").strip()
        except OSError:
            qq = ""
    return f"qq_{qq}" if qq else "default"


def _parse(text: str) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return {}
    try:
        d = json.loads(m.group(0))
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


OUT_KEYS = ("粮道街", "昙华林", "江边", "江滩", "轮渡", "江汉路", "黎黄陂路", "旧书店", "菜市场", "东湖",
            "免费展", "美术馆", "博物馆", "司门口", "得胜桥", "户部巷", "街道口", "光谷", "胭脂路",
            "公园", "出门", "逛", "走走", "烧饼", "热干面", "糊汤粉",
            "外婆", "夷陵", "滨江", "三峡", "红油小面", "年货", "春联", "串门", "走亲戚", "宜昌")


def _has_outing(text: str) -> bool:
    return any(k in (text or "") for k in OUT_KEYS)


def _outing_choice(day: datetime.date, session: str) -> tuple[str, bool]:
    """今天要不要安排离校/出门：最近两天没出门（且不是超市）就必须安排。"""
    from domain import world as _w
    from domain.memory import get_state
    import json as _json
    data = _w._load()
    on_break = _w.vacation(day).get("phase") == "break"
    outings = data.get("home_outings" if on_break else "outings") or []
    if not outings:
        return "", False
    chosen = outings[day.toordinal() % len(outings)]
    try:
        st = get_state(session) if session else {}
        last = str(st.get("last_outing_day") or "")
        if last:
            try:
                if (day - datetime.date.fromisoformat(last)).days < 2:
                    return chosen, False
            except ValueError:
                pass
        life = _json.loads(st.get("life_days") or "{}") if isinstance(st.get("life_days"), str) else (st.get("life_days") or {})
        if isinstance(life, dict):
            recent = [life[k] for k in sorted(life) if k < day.isoformat()][-2:]
            if any(_has_outing(str(x)) for x in recent):
                return chosen, False
    except Exception:
        pass
    return chosen, True


def build_prompt(day: datetime.date, session: str = "") -> str:
    from domain import world
    table = world.classes(day=day)
    vac = world.vacation(day)
    on_break = vac.get("phase") == "break"
    if on_break:
        cls = f"寒假（没课，人在{vac.get('home_city') or '宜昌'}家里）"
    else:
        cls = "；".join(f"{t[1]} {t[0]}（{t[2]}-{t[3]}）" for t in table) or "没课"
    data = world._load()
    plans = "、".join((data.get("home_outings") if on_break else data.get("own_plans")) or [])
    ongoing = [j for j in (data.get("ongoing") or []) if isinstance(j, dict)]
    jobs = "；".join(f"{j['what']}（{j['until']}）" for j in ongoing)
    if on_break:
        jobs = (jobs + "；" if jobs else "") + "寒假在家：陪家里人、和高中同学见、打游戏/追剧、画点自己的"
    prev = ""
    life = {}
    try:
        from domain.memory import get_state
        import json as _json
        life = _json.loads(get_state(session).get("life_days") or "{}") if session else {}
        keys = sorted(k for k in life if k < day.isoformat()) if isinstance(life, dict) else []
        if keys:
            prev = f"昨天的日记：{life[keys[-1]]}"
            try:
                _notes = _json.loads(get_state(session).get("life_notes") or "{}")
                _k = ((_notes.get(keys[-1]) or {}) if isinstance(_notes, dict) else {}).get("keep") or ""
                if _k:
                    prev += f"（值得记住的一下：{str(_k)[:50]}）"
            except Exception:
                pass
    except Exception:
        pass
    try:
        from domain import topics as _topics
        cool = _topics.paint_cooldown(life if isinstance(life, dict) else {}, day.isoformat())
    except Exception:
        _topics = None
        cool = False
    if cool:
        plain_jobs = [j for j in ongoing if not _topics.is_studio_paint(str(j.get("what", "")))]
        jobs = "；".join(f"{j['what']}（{j['until']}）" for j in plain_jobs) if plain_jobs else "今天先搁着（最近画得多，今天不排画室/作品；可以提一句不想画/卡着）"
    work = ""
    try:
        from domain.memory import get_state
        import json as _json
        ws = _json.loads(get_state(session).get("her_works") or "[]") if session else []
        if isinstance(ws, list) and ws:
            active = [w for w in ws if isinstance(w, dict) and w.get("stage") not in ("完成", "交作业", "评图", "搁置")]
            pick = (active or ws)[-1]
            work = f"最近作品：《{pick.get('title')}》（{pick.get('stage','')}，{pick.get('updated','')}）：{str(pick.get('today',''))[:70]}"
            for _lab, _key in (("卡点", "stuck"), ("下一步", "next_step"), ("反馈", "feedback")):
                _v = str(pick.get(_key) or "").strip()
                if _v:
                    work += f"；{_lab}：{_v[:50]}"
    except Exception:
        pass
    if cool:
        work = "作品进度：今天先搁着（最近画得够多，今天不排画室/静物/改画；可以提一句不想画/卡着，但别把画画当今天主事）"
    try:
        from domain import wants as _wants
        import json as _json
        ws = _wants.ensure_wants(session, day.isoformat()) if session else []
        wtxt = "\n她自己想做的事（不是课/作业/接单；可以继续清单，也可以新想一件；允许懒/搁置/失败；不是KPI，不积分）：\n" + "\n".join(
            f"- id={w.get('id')} [{w.get('status','')}/{w.get('stage','')}] {w.get('text','')}"
            f"（why：{w.get('why','')}；cue：{w.get('cue','')}"
            + (f"；if-then：{w.get('if_then')}" if w.get('if_then') and w.get('if_then') != w.get('cue') else "")
            + "）" for w in _wants.active(ws))
    except Exception:
        wtxt = ""
    campus_plans = data.get("campus_plans") or []
    campus_near = "；".join(campus_plans) if campus_plans else ""
    cts = data.get("campus_tasks") or []
    task_near = "；".join(f"{x.get('what')}（{x.get('due')}，{x.get('status')}）" for x in cts if isinstance(x, dict))
    people = data.get("campus_people") or {}
    people_txt = "；".join(f"{k}：{v}" for k, v in people.items())
    arc_txt = ""
    try:
        if not on_break:
            from domain import campus_arc as _arc_mod
            arc_txt = _arc_mod.text(day)
    except Exception:
        arc_txt = ""
    poss_txt = ""
    try:
        from domain import future as _fut_mod
        _f_now = _fut_mod.ensure_future(session, day.isoformat()) if session else {}
        _poss = [str(x.get("name")) for x in (_f_now.get("possible_selves") or []) if isinstance(x, dict) and x.get("name")]
        if _poss:
            poss_txt = "可能的方向：" + "、".join(_poss[:4]) + "（都只是可能，还没定）"
    except Exception:
        poss_txt = ""
    try:
        from domain import future as _future
        import json as _json
        fut = _future.ensure_future(session, day.isoformat()) if session else {}
    except Exception:
        fut = {}
    outings = data.get("home_outings" if on_break else "outings") or []
    nearby = "；".join(outings) if outings else ""
    chosen, need_out = _outing_choice(day, session)
    dec = {}
    try:
        from domain import agency as _agency
        dec = _agency.decide(session, day) if session else {}
        if dec:
            cid = (dec.get("chosen") or {}).get("id")
            if cid == "outing":
                chosen = (dec.get("chosen") or {}).get("label") or chosen
                need_out = True
            elif not dec.get("allow_outing"):
                need_out = False
    except Exception:
        dec = {}
    if on_break:
        out_rule = ("\n寒假规则：不用上课；别每天都是画画；可睡懒觉、陪外婆/我妈买菜、和高中同学见、打游戏/追剧；"
                    "每 2 天至少出门/串门一次（超市不算）；春节 " + str(vac.get("spring_festival") or "2/6") +
                    "；" + str(vac.get("go_home") or "") + " 回宜昌，" + str(vac.get("return") or "") + " 返校。"
                    + ("今天必须安排一次出门/串门：" + chosen + "；outing 字段必须写。" if need_out else
                       "最近出过门；今天可以宅家打游戏/追剧。"))
    elif vac.get("phase") in ("pre", "exam"):
        out_rule = ("\n放假前：还有几天放寒假（" + str(vac.get("break_start") or "") + " 开始，" +
                    str(vac.get("go_home") or "") + " 回宜昌，" + str(vac.get("return") or "") + " 返校）；"
                    + ("近期期末考；" if vac.get("phase") == "exam" else "期末快到了；") +
                    "可以安排买票/收拾行李/给年糕带东西/和室友聚，别写成普通周。"
                    + ("今天必须安排一次出门（别用超市代替）：" + chosen + "；outing 字段必须写。" if need_out else ""))
    else:
        out_rule = ("\n出门：今天必须安排一次离开学校/画室的外出（别用超市代替）：" + chosen +
                    "。有课先上课，出门放没课/课后；就近、学生消费；outing 字段必须写。" if need_out else
                    ("\n最近画得够多：今天可以不出门，但**不安排画室/静物/改画/画架/画布**；安排宿舍/校园/附近/追剧/朋友/家里/二手等非画画的生活。" if cool else "\n最近出过门；今天可以不出，但别天天画室。"))
    if cool and dec and (dec.get("chosen") or {}).get("id") == "studio":
        dec = dict(dec)
        ch = dict(dec.get("chosen") or {})
        ch.update({"id": "rest", "label": "今天先歇着，不排画室/作品", "kind": "休息",
                   "why": "最近画得够多，今天不硬画"})
        dec["chosen"] = ch
    agency_block = ""
    if dec:
        try:
            from domain import agency as _agency
            agency_block = ("\n【她自己决定的今天】" + _agency.brief(dec) +
                            "\n按她自己的决定写今天；不要另起一套；她决定休息就少排/排轻，决定出门就把 outing 写成那个地方，"
                            "决定不做的事别写；self_pick 优先用她决定的；future 可以按她的下一步。")
        except Exception:
            agency_block = ""
    if dec and not dec.get("allow_outing"):
        out_rule = ("\n她自己决定今天不出门/不硬撑：不排出门，outing 留空；把“" +
                    ((dec.get("chosen") or {}).get("label") or "歇着") + "”放进 evening/note。")
    cool_rule = ("\n最近画室/静物画得多（近 3 天≥2 天或近 7 天≥3 天）：**今天不安排画室/静物/改画/画架/画布/作品进度**；排成非画画日（追剧/出门/朋友/室友/食堂/二手/家里/校园/兼职/发呆/逛）；note/events/self_pick/campus/future 也别把画画/作品集当主事；future 可写打听考研/实习/讲座/查院校。" if cool else "")
    extra = ("\n要求：今天不要照抄昨天；手头的事不必每天推进，可以停/搁置/换别的；"
             + (work + ("；今天可以推进/收尾/换新，别每天同一句；" if not cool else "") if work else "")
             + ("寒假在宜昌家里：不用上课；生活有打游戏/追剧/陪家人/朋友/出门，不只有画画；" if on_break else
                "一周至少 2 天不安排画室/改画/接单；至少 2-3 天离开学校/画室出门；作品不用每天推进；"
                + "选一件今天发生的小事；有课必须上课；晚上可以收尾/换一件事，别每天都是同一句。")
             + "\n再自己给自己找一件今天想做的事（self_pick）：不是课/作业/接单，不用大，也不用完成；可以继续清单里的（填 pick_id），也可以新想（pick_id 留空）；不要等他安排或问他。"
             + "\nself_pick 不是 KPI：不积分、不连续天数；精力低（energy=低）时可以写“今天想歇着/随便”，允许只打游戏/追剧/发呆；不要硬找有意义的事。"
             + out_rule + cool_rule
             + ("\n寒假没课：campus 可以留空或写家里/高中同学/办年货。" if on_break else
                "\n她首先是大三学生：每天至少一件校园/学生生活（campus：点名/早八/食堂/快递/小组作业/老师/同学/室友/社团/体测/选课/四六级/期末/考研讲座等），不能只有画室/接单/恋爱；campus 必填；六级 12/12 已考完等成绩，12/19-20 是考研初试（她大三不考，图书馆/学长学姐在考），12/28-1/8 期末；大三身边人开始聊考研/保研/实习，她还没定；会赖床/逃课/摆烂/吐槽；作业/结课/期末/小组要进计划；不要写成社会人/艺术家/全职女友。"
                "\n校园关系线：室友小唐（作息相反/借吹风机）、阿禾、陈老师、学长/学姐、社团、班长/综测/奖学金/比赛；campus 可以写小摩擦/缓和/组队/填表，不要每天只有上课。"
                "\n连续剧情：如果上面给了“这两天的校园连续剧情”，campus 尽量接上这条（起头→推进→收尾），不要另起一套；也可以只在心里知道/不写进 campus。"
                "\n长期打算：还没定；每周至少一次打听/准备（问学长、查院校、看招聘、整理作品集、听讲座），写进 future 字段；不要每天焦虑、不要替她定死。"
                "\n时段一致性：outing 写了“傍晚/晚上去江滩”，evening 就不能写“在画室改静物”；self_pick 的地点和时间要能放进当天安排（江滩的 self_pick 就放在出门那段）；同一时段不能同时在画室和江滩/超市/食堂。有冲突就改成先后两件事，例如“傍晚江滩，回来去画室收尾”。"))
    return (f"日期：{day.isoformat()} 周{WEEKDAY[day.weekday()]}\n"
            f"课表：{cls}\n"
            f"没课时的安排参考：{plans}\n"
            f"手头的事：{jobs}\n"
            + (f"校园日常参考：{campus_near}\n" if campus_near else "")
            + (f"最近的作业/考试：{task_near}\n" if task_near else "")
            + (f"校园关系：{people_txt}\n" if people_txt else "")
            + (f"这两天的校园连续剧情：{arc_txt}\n" if arc_txt else "")
            + ("午饭：按真实课表/时间写；别和下午课冲突；写成“几点在哪吃的、吃完没”，聊天里被问‘几点到食堂/吃了多久’要对得上。\n")
            + (f"长期打算：{fut.get('choice','还没定')}；已打听：{'; '.join(x.get('what','') for x in fut.get('explored',[])[-3:]) or '还没真正问过'}；下一步：{'；'.join(fut.get('next',[]))}" + (f"；{poss_txt}" if poss_txt else "") + "\n" if fut else "")
            + (f"附近可去：{nearby}\n" if nearby else "")
            + (agency_block + "\n" if agency_block else "")
            + (wtxt + "\n" if wtxt else "")
            + (prev + "\n" if prev else "") + extra)


def _finalize_prev_outcome(session: str, d: datetime.date) -> None:
    """新一天开始时，给昨天的 agency 决定记一个结果（工程近似：按日计划回看）；不追责、不积分。"""
    try:
        from domain.memory import get_state
        from domain import agency
        prev = (d - datetime.timedelta(days=1)).isoformat()
        st = get_state(session)
        if str(st.get("day_plan_day") or "") != prev:
            return
        dec = agency.load(session, prev)
        if not dec:
            return
        log = json.loads(st.get("agency_log") or "[]")
        if any(isinstance(x, dict) and x.get("date") == prev and x.get("outcome") for x in log):
            return
        plan = json.loads(st.get("day_plan") or "{}")
        cid = (dec.get("chosen") or {}).get("id")
        text = json.dumps(plan, ensure_ascii=False)
        if cid in ("rest", "leisure", "family"):
            outcome = "休息"
        elif cid == "outing":
            outcome = "做到" if plan.get("outing") else "改主意"
        elif cid == "studio":
            outcome = "做到" if any(k in text for k in ("画", "静物", "头像", "速写", "改")) else "卡住"
        elif cid == "study":
            outcome = "做到" if any(k in text for k in ("PPT", "综测", "复习", "小组", "作业")) else "卡住"
        else:
            outcome = "做到"
        agency.record_outcome(session, prev, outcome, note="按昨天的日计划回看")
    except Exception:
        pass


def _cool_for(day: str, session: str) -> bool:
    try:
        from domain.memory import get_state
        import json as _json
        from domain import topics as _t
        life = _json.loads(get_state(session).get("life_days") or "{}") if session else {}
        return _t.paint_cooldown(life if isinstance(life, dict) else {}, day)
    except Exception:
        return False



def _classes_of(day: str) -> dict:
    """当天课表按上午/下午/晚上归组：{key: [课名,...]}；失败返回 {}。"""
    try:
        from domain import world
        d = datetime.date.fromisoformat(day)
        out = {}
        for key, per, hour in (("morning", "上午", 9), ("afternoon", "下午", 14), ("evening", "晚上", 19)):
            try:
                table = world.classes(datetime.datetime.combine(d, datetime.time(hour, 0)))
            except Exception:
                table = []
            names = [str(x[0]) for x in table if len(x) > 1 and str(x[1]) == per]
            if names:
                out[key] = names
        return out
    except Exception:
        return {}


def _ensure_classes(plan: dict, day: str) -> dict:
    """有课的日子，上午/下午/晚上必须提到课；防冷却/模型把上课日写成“睡到自然醒/在宿舍”。"""
    d = dict(plan or {})
    classes = _classes_of(day)
    if not classes:
        return d
    ev = [str(x) for x in (d.get("events") or []) if str(x).strip()]
    add = []
    for key, per in (("morning", "上午"), ("afternoon", "下午"), ("evening", "晚上")):
        names = classes.get(key) or []
        if not names:
            continue
        name = names[0]
        v = str(d.get(key) or "")
        if name not in v and "课" not in v:
            d[key] = f"{per}{name}课"
        if not any(name in x for x in ev) and not any(name in x for x in add):
            add.append(f"{per}{name}课")
    d["events"] = list(dict.fromkeys(add + ev))[:5]
    return d


def _cool_fix(plan: dict, day: str, session: str) -> dict:
    """冷却日硬校验：main/note/events/self_pick/campus/future/outing 里不许把画当主事；
    模型不听话时用非画画兜底，保证用户明天看不到“又画一天”。"""
    if not _cool_for(day, session):
        return plan
    try:
        from domain import topics as _t
    except Exception:
        return plan
    d = dict(plan)
    _cls = _classes_of(day)
    _cls_names = [n for names in _cls.values() for n in names]
    def _is_class_text(x: str) -> bool:
        t = str(x or "")
        return any(n in t for n in _cls_names) or any(w in t for w in ("上课", "点名", "教室", "课"))
    fallbacks = {
        "morning": "睡到自然醒，在宿舍慢慢收拾",
        "afternoon": "在宿舍整理自己的东西，或者追会儿剧",
        "evening": "回宿舍给家里打个电话，追剧/打游戏到睡前",
        "note": "今天没去画室，躺床上刷了会儿剧，顺手把桌面清了清",
        "self_pick": "今天想歇着，随便追剧/打游戏",
        "campus": "小组群里催了分工，有人回了个收到",
        "future": "翻了翻学长学姐的经验帖，想自己以后走哪条路",
        "lunch": "十二点多在食堂吃的，吃完回宿舍了",
    }
    for k, fb in fallbacks.items():
        v = d.get(k)
        if isinstance(v, str) and v.strip() and _t.is_paint(v) and not _is_class_text(v):
            d[k] = fb
        elif isinstance(v, str) and not v.strip() and k in ("morning", "afternoon", "evening"):
            d[k] = fb
    ev = d.get("events")
    if isinstance(ev, list):
        keep = [str(x) for x in ev if x and not _t.is_paint(str(x))]
        d["events"] = keep[:5] if keep else ["今天在宿舍歇着，刷了会儿剧，没去画室"]
    if isinstance(d.get("outing"), str) and _t.is_paint(d["outing"]):
        d["outing"] = ""
    return d


def run(day: str, session: str, force: bool = False) -> dict:
    from domain.memory import get_state, set_state
    from infrastructure.llm import chat
    d = datetime.date.fromisoformat(day)
    _finalize_prev_outcome(session, d)
    if not force and str(get_state(session).get("day_plan_day") or "") == day:
        return {"day": day, "skipped": "already"}
    try:
        raw = chat([{"role": "system", "content": SYSTEM},
                    {"role": "user", "content": build_prompt(d, session)}],
                   provider="deepseek-flash", max_tokens=400, temperature=0.9)
        data = _parse(raw)
    except Exception as exc:
        return {"day": day, "error": type(exc).__name__}
    if not data.get("morning") and not data.get("afternoon"):
        return {"day": day, "error": "empty", "raw": (raw or "")[:120]}
    data = _cool_fix(data, day, session)
    data = _ensure_classes(data, day)
    chosen, need_out = _outing_choice(d, session)
    dec = {}
    try:
        from domain import agency as _agency
        dec = _agency.decide(session, d) if session else {}
        if dec:
            cid = (dec.get("chosen") or {}).get("id")
            if cid == "outing":
                chosen = (dec.get("chosen") or {}).get("label") or chosen
                need_out = True
            elif not dec.get("allow_outing"):
                need_out = False
    except Exception:
        dec = {}
    plan_text = json.dumps(data, ensure_ascii=False)
    if not data.get("outing") and _has_outing(plan_text):
        for k in ("note", "evening", "afternoon", "morning", "events"):
            v = data.get(k)
            if isinstance(v, list):
                v = "；".join(str(x) for x in v)
            if _has_outing(str(v or "")):
                data["outing"] = str(v)[:60]
                break
    if need_out and not _has_outing(plan_text):
        data["outing"] = chosen
        ev = data.get("events") if isinstance(data.get("events"), list) else []
        ev = list(ev) + [chosen]
        data["events"] = ev[:5]
    if dec and not dec.get("allow_outing"):
        data["outing"] = ""
    elif dec and (dec.get("chosen") or {}).get("id") == "outing" and not data.get("outing"):
        data["outing"] = str((dec.get("chosen") or {}).get("label") or "")
        ev = data.get("events") if isinstance(data.get("events"), list) else []
        data["events"] = (list(ev) + [data["outing"]])[:5]
    try:
        from domain import wants as _wants
        try:
            from domain import energy as _energy_mod
            energy = _energy_mod.day_level(session, datetime.date.fromisoformat(day))
        except Exception:
            energy = str(data.get("energy") or "").strip()
            if energy not in ("低", "正常", "高"):
                energy = "正常"
        data["energy"] = energy
        pick = str(data.get("self_pick") or "").strip()[:80]
        pid = str(data.get("pick_id") or "").strip()
        if not pick:
            if dec and (dec.get("self_pick") or {}).get("text"):
                pick = str((dec.get("self_pick") or {}).get("text") or ""); pid = str((dec.get("self_pick") or {}).get("pick_id") or "")
            elif energy == "低":
                pick = "今天想歇着/随便"; pid = ""
            else:
                ws = _wants.ensure_wants(session, day)
                act = _wants.active(ws, limit=3)
                if act:
                    pick = str(act[-1].get("text") or ""); pid = str(act[-1].get("id") or "")
        if pick:
            w = _wants.record_pick(session, day, pick, pid)
            data["self_pick"] = pick
            if w.get("id"):
                data["pick_id"] = w["id"]
    except Exception:
        pass
    try:
        from domain import future as _future
        fut_step = str(data.get("future") or "").strip()[:80]
        if fut_step:
            _future.record_step(session, day, fut_step)
    except Exception:
        pass
    try:
        from domain import world as _world
        _d = datetime.date.fromisoformat(day)
        if _world.vacation(_d).get("phase") != "break" and not str(data.get("campus") or "").strip():
            arc_fb = ""
            try:
                from domain import campus_arc as _arc_mod
                arc_fb = str((_arc_mod.for_day(_d) or {}).get("stage_text") or "")
            except Exception:
                arc_fb = ""
            cps = _world._load().get("campus_plans") or []
            if arc_fb:
                data["campus"] = arc_fb[:80]
            elif cps:
                data["campus"] = cps[_d.toordinal() % len(cps)]
            ev = data.get("events") if isinstance(data.get("events"), list) else []
            data["events"] = (list(ev) + [data["campus"]])[:5]
    except Exception:
        pass
    if dec:
        try:
            from domain import agency as _agency
            _agency.save(session, dec)
            data["agency"] = {"chosen": (dec.get("chosen") or {}).get("id"), "label": (dec.get("chosen") or {}).get("label"),
                              "why": (dec.get("chosen") or {}).get("why"), "self_pick": (dec.get("self_pick") or {}).get("text"),
                              "not_today": dec.get("not_today"), "mood": (dec.get("mood") or {}).get("label"),
                              "energy": dec.get("energy"), "rationale": dec.get("rationale"),
                              "if_then": dec.get("if_then") or (dec.get("chosen") or {}).get("if_then") or "",
                              "needs": dec.get("needs") or {}, "self_efficacy": dec.get("self_efficacy"),
                              "buffer_min": dec.get("buffer_min"), "possible_self": dec.get("possible_self") or {}}
        except Exception:
            pass
    set_state("day_plan_day", day, session_id=session)
    set_state("day_plan", json.dumps(data, ensure_ascii=False), session_id=session)
    if data.get("outing"):
        set_state("last_outing_day", day, session_id=session)
    return {"day": day, "plan": data, "outing": data.get("outing", ""), "session": session}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default="")
    ap.add_argument("--session", default="")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    day = a.day or datetime.date.today().isoformat()
    print(json.dumps(run(day, a.session or _owner_session(), a.force), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
