"""她的长期打算：大三下的考研/保研/实习/工作/教资；还没定，但开始打听和准备。

研究依据（题名/卷期已核；见 docs/experiments/papers-simulation-2026-12-16.md、docs/experiments/papers-motivation-2026-12-15.md）：
- 可能自我（Markus & Nurius, 1986, *Possible selves*, American Psychologist 41(9)）：
  人用“我可能会成为谁/可能不会成为谁”来组织现在的行动；可能自我是并行、可探索、可改的，
  不是一次定终身。这里用 possible_selves 存几个并列的可能（考研/工作室接单/回家考编/没想好等），
  允许同时存在、允许“没想好”；explored 记录为哪个可能做过什么小探索。
- 执行意图（Gollwitzer, 1999, *Implementation intentions*, American Psychologist 54(7)）：
  next 是下一步能做的具体小事；explore_self 把“先问一句/先查一下”绑到某个可能上。
- 自我决定理论（Deci & Ryan, 2000）：不替她定死；choice 可以一直是“还没定”，
  探索/倾向都只是“看看”，不是承诺；不因为探索了就被推着选。

不是逼她选：choice 可以一直是“还没定”；explored 记录问过谁/查过什么/听过什么；
next 是下一步能做的具体小事。存 state.her_future（旧数据缺 possible_selves 时自动回填，不覆盖已有）。
"""
from __future__ import annotations
import json

OPTIONS = ("考研", "保研", "实习/工作", "教资")
NEXT = ("问学长/学姐考研或实习的事", "查目标院校/招聘要求", "整理作品集：静物/头像/速写", "和陈老师聊一次以后干嘛")
CHOICES = ("还没定", "倾向考研", "倾向保研", "倾向实习/工作", "倾向教资", "先工作再考")

# 可能自我（可并行、可改；不是给她的结论）
POSSIBLE_SELVES = (
    {"id": "kaoyan", "name": "考研", "detail": "再读两年，把画弄扎实一点，也晚一点面对找工作", "status": "在打听"},
    {"id": "studio", "name": "工作室接单", "detail": "先接头像单、小稿，攒作品和钱，试试能不能靠画养活自己", "status": "在试"},
    {"id": "kaobian", "name": "回家考编", "detail": "稳定、离家近，爸妈安心；但一眼看到头，有点不甘心", "status": "想想"},
    {"id": "shixi", "name": "实习/工作", "detail": "先找份工作试试，不急着定一辈子，边做边看", "status": "想想"},
    {"id": "baoyan", "name": "保研", "detail": "成绩够的话试试保研，不用初试，但名额少、也卷", "status": "想想"},
    {"id": "not_sure", "name": "没想好", "detail": "先把眼前这张画好，允许先不定", "status": "还没定"},
)
POSSIBLE_ORDER = {s["id"]: i for i, s in enumerate(POSSIBLE_SELVES)}
# 探索记录自动归到哪个可能自我（顺序敏感：先“工作室”再“工作”）
_SELF_KEYWORDS = (
    ("kaoyan", ("考研", "院校", "初试", "学长", "学姐", "研究生")),
    ("baoyan", ("保研", "推免", "绩点")),
    ("studio", ("工作室", "接单", "约稿", "作品集", "自由画师", "头像单")),
    ("kaobian", ("考编", "编制", "教资", "教师", "宜昌")),
    ("shixi", ("实习", "招聘", "简历", "面试", "工作")),
)
# 只有她明确 set_choice 时才标“倾向”；探索本身不替她定
_CHOICE_TO_SELF = {"倾向考研": "kaoyan", "倾向保研": "baoyan", "倾向实习/工作": "shixi",
                   "倾向教资": "kaobian", "先工作再考": "shixi"}


def _state(session: str) -> dict:
    from domain.memory import get_state
    return get_state(session)


def _guess_self(what: str) -> str:
    text = str(what or "")
    for sid, keys in _SELF_KEYWORDS:
        if any(k in text for k in keys):
            return sid
    return ""


def _self_status(sid: str, count: int, leaning: bool) -> str:
    if leaning:
        return "倾向"
    if sid == "not_sure":
        return "还没定"
    if count > 0:
        return "在试" if sid == "studio" else "在打听"
    return "在打听" if sid == "kaoyan" else "在试" if sid == "studio" else "想想"


def _refresh(f: dict) -> bool:
    """旧 her_future 兼容：补 possible_selves/next/explored，刷新探索计数与状态；不覆盖已有 choice/explored。"""
    changed = False
    if not isinstance(f.get("explored"), list):
        f["explored"] = []; changed = True
    if not f.get("next"):
        f["next"] = list(NEXT); changed = True
    rows = f.get("possible_selves")
    if not isinstance(rows, list) or not rows:
        f["possible_selves"] = [dict(s, explore_count=0, last_explored="", leaning=False) for s in POSSIBLE_SELVES]
        changed = True
        rows = f["possible_selves"]
    have = {str(s.get("id")) for s in rows if isinstance(s, dict)}
    for tpl in POSSIBLE_SELVES:
        if tpl["id"] not in have:
            rows.append(dict(tpl, explore_count=0, last_explored="", leaning=False))
            changed = True
    counts: dict[str, int] = {}
    lasts: dict[str, str] = {}
    for e in f.get("explored") or []:
        if not isinstance(e, dict):
            continue
        if not e.get("possible_self") and e.get("what"):
            sid = _guess_self(str(e.get("what") or ""))
            if sid:
                e["possible_self"] = sid; changed = True
        sid = str(e.get("possible_self") or "")
        if sid:
            counts[sid] = counts.get(sid, 0) + 1
            d = str(e.get("day") or "")
            if d >= lasts.get(sid, ""):
                lasts[sid] = d
    for s in rows:
        if not isinstance(s, dict):
            continue
        tpl = next((x for x in POSSIBLE_SELVES if x["id"] == s.get("id")), None)
        if tpl:
            for k in ("name", "detail"):
                if not s.get(k):
                    s[k] = tpl[k]; changed = True
        sid = str(s.get("id") or "")
        count = counts.get(sid, 0)
        last = lasts.get(sid, "")
        leaning = bool(s.get("leaning"))
        status = _self_status(sid, count, leaning)
        if s.get("explore_count") != count:
            s["explore_count"] = count; changed = True
        if s.get("last_explored") != last:
            s["last_explored"] = last; changed = True
        if s.get("status") != status:
            s["status"] = status; changed = True
        if "leaning" not in s:
            s["leaning"] = leaning; changed = True
    if f.get("choice") not in CHOICES:
        f["choice"] = "还没定"; changed = True
    return changed


def _add_explored(f: dict, day: str, what: str, possible_self: str = "") -> bool:
    """加一条探索记录；同 what 不重复；自动归到某个可能自我。"""
    what = (what or "").strip()[:80]
    if not what:
        return False
    exp = f.get("explored")
    if not isinstance(exp, list):
        exp = []; f["explored"] = exp
    sid = possible_self or _guess_self(what)
    hit = next((x for x in exp if isinstance(x, dict) and x.get("what") == what), None)
    if hit is not None:
        if sid and not hit.get("possible_self"):
            hit["possible_self"] = sid
            return True
        return False
    row = {"day": day, "what": what}
    if sid:
        row["possible_self"] = sid
    exp.append(row)
    f["explored"] = exp[-12:]
    return True


def ensure_future(session: str, day: str = "") -> dict:
    """没有就种一份（含 possible_selves）；旧数据自动回填缺的字段，不覆盖已有 choice/explored/next。"""
    from domain.memory import set_state
    st = _state(session)
    try:
        f = json.loads(st.get("her_future") or "{}")
    except Exception:
        f = {}
    if isinstance(f, dict) and f.get("choice"):
        changed = _refresh(f)
        if changed:
            f["updated"] = f.get("updated") or day or ""
            set_state("her_future", json.dumps(f, ensure_ascii=False), session_id=session)
        return f
    f = {"choice": "还没定", "options": list(OPTIONS), "explored": [],
         "next": list(NEXT),
         "possible_selves": [dict(s, explore_count=0, last_explored="", leaning=False) for s in POSSIBLE_SELVES],
         "updated": day or ""}
    set_state("her_future", json.dumps(f, ensure_ascii=False), session_id=session)
    return f


def record_step(session: str, day: str, what: str, possible_self: str = "") -> dict:
    """记一件为以后做的小事（问学长/查院校/看招聘/听讲座/整理作品集）；顺手归到某个可能自我。"""
    from domain.memory import set_state
    what = (what or "").strip()[:80]
    f = ensure_future(session, day)
    _add_explored(f, day, what, possible_self)
    f["updated"] = day
    _refresh(f)
    set_state("her_future", json.dumps(f, ensure_ascii=False), session_id=session)
    return f


def explore_self(session: str, day: str, self_id: str, what: str = "") -> dict:
    """为某个“可能自我”做一次小探索（先问一句/查一下/试一下），不改变 choice、不替她定死。"""
    from domain.memory import set_state
    f = ensure_future(session, day)
    row = next((s for s in f.get("possible_selves") or [] if isinstance(s, dict) and s.get("id") == self_id), None)
    if row is None:
        return f
    step = (what or f"先打听「{row.get('name', '')}」是怎么一回事").strip()[:80]
    _add_explored(f, day, step, self_id)
    f["updated"] = day
    _refresh(f)
    set_state("her_future", json.dumps(f, ensure_ascii=False), session_id=session)
    return f


def suggest(f: dict | None) -> dict | None:
    """给 agency 一个下一步可探索的可能自我：优先探索得少的，排除“没想好”。"""
    if not isinstance(f, dict):
        return None
    rows = [s for s in (f.get("possible_selves") or []) if isinstance(s, dict) and s.get("id") != "not_sure"]
    if not rows:
        return None
    return sorted(rows, key=lambda s: (int(s.get("explore_count") or 0), POSSIBLE_ORDER.get(str(s.get("id")), 99)))[0]


def set_choice(session: str, choice: str, day: str = "") -> dict:
    """她自己说倾向哪条（或还没定）；只记倾向，不改可能的清单、不替她定死。"""
    from domain.memory import set_state
    f = ensure_future(session, day)
    if choice in CHOICES:
        f["choice"] = choice
        for s in f.get("possible_selves") or []:
            if isinstance(s, dict):
                s["leaning"] = bool(choice != "还没定" and _CHOICE_TO_SELF.get(choice) == s.get("id"))
        f["updated"] = day
        _refresh(f)
        set_state("her_future", json.dumps(f, ensure_ascii=False), session_id=session)
    return f
