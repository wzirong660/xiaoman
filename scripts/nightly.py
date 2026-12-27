#!/usr/bin/env python3
"""夜间整理 + 做梦：把当天对话收成摘要、值得记的事、一个梦。

用法：
    python scripts/nightly.py                  # 整理昨天
    python scripts/nightly.py --day 2026-12-07
    python scripts/nightly.py --dry            # 只打印，不写库

写什么：
  state.last_dream / last_dream_day   第二天提示词里的"昨晚的梦"
  events(kind=梦)                      梦本身（3 天后过期）
  events(kind=日常, source=整理)        当天摘要（2 天后过期）
  state.sleep_log                      昨晚 bed/wake/quality（能从当天消息时间推断时；不写假数据）
  state.review_due                     到期旧事（forgetting.review_priority 只读选 2 条非静态事件）
  logs/nightly/<day>.md                可读的整理结果

梦的输入（整理前只读，不改其它状态）：
- 昨晚睡眠：优先读 sleep_log（按 day 查“那晚”）；没有就保守地从当天消息时间推 bed/wake
  （她深夜最后一条回复 +30 分钟收尾；早上她第一条回复当醒来；只认她自己的回复），推不全就不写；
  再没有就用 energy 的代理并标明是推算（不写进 sleep_log，不假装有事实）。
- 今天的日间残留：day_plan（上午/下午/晚上/事件/心情…）+ 当天写入的事件。
- 今天的情绪：当天 emotion_state；没有就 emotion.compute(day 21:00) 只读推一遍。
- 到期旧事：forgetting.review_priority 按当前保留率选最多 2 条到期非静态事件；只读，不 bump
  events.refs、不改任何阈值、不自动给 practice 加成。梦仍自由，但可以带一点这些影子
  （梦的连续性/日间残留，见 docs/103 P0 #1），不解释、不写成复盘。

论文（真实文献；工程近似，不编 DOI）：
- 睡眠与日间残留：Borbély (1982) 双过程模型、Borbély et al. (2016) 重评估；
  Van Dongen et al. (2003) 睡眠限制是累积的；Pilcher et al. (1997) 质量与数量都要看
  （详见 domain/sleep.py / domain/energy.py）。
- 到期复习排序：Murre & Dros (2015), Replication and Analysis of Ebbinghaus' Forgetting Curve,
  PLOS ONE 10(7): e0120644, doi:10.1371/journal.pone.0120644（遗忘可用简洁曲线近似，不是定律）；
  Settles & Meeder (2016), A Trainable Spaced Repetition Model for Language Learning,
  ACL 2016, pp. 1848–1858, doi:10.18653/v1/P16-1174（HLR 的 p=2^(-Δ/h) 形式；这里没有训练权重，
  只借“按当前可提取性排到期”的工程分层）。
"""
from __future__ import annotations
import argparse
import datetime
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
from infrastructure.bootstrap import configure
configure()
D = Path.home() / "dafeiyu"


def _owner_session() -> str:
    qq = (os.environ.get("QQ_OWNER") or "").strip()
    if not qq:
        try:
            qq = (D / "private/owner-qq.txt").read_text(encoding="utf-8").strip()
        except OSError:
            qq = ""
    return f"qq_{qq}" if qq else "default"


def _db_path() -> Path:
    env = os.environ.get("XIAOMAN_DB")
    return Path(env) if env else (R / "lore.db")


def _day_bounds(day: str, until: float | None = None):
    d = datetime.date.fromisoformat(day)
    start = datetime.datetime.combine(d, datetime.time.min).timestamp()
    # 定时任务在凌晨跑：把"昨天 + 今天凌晨"一起收，3 点聊的天不会漏
    return start, (until if until else start + 86400)


def collect(day: str, session: str, until: float | None = None) -> list[dict]:
    start, end = _day_bounds(day, until)
    conn = sqlite3.connect(str(_db_path()))
    conn.row_factory = sqlite3.Row
    try:
        try:
            rows = conn.execute(
                "SELECT role,content,at,meta,request_id FROM messages WHERE session_id=? AND at>=? AND at<? ORDER BY at",
                (session, start, end)).fetchall()
        except sqlite3.OperationalError:   # 旧库/测试库没有 meta/request_id
            rows = [(a, b, c, "", "") for a, b, c in conn.execute(
                "SELECT role,content,at FROM messages WHERE session_id=? AND at>=? AND at<? ORDER BY at",
                (session, start, end)).fetchall()]
    finally:
        conn.close()
    # V4 盲盒轮不进入整理/梦/事实：整轮（user+assistant）排除；V4 不是她的正式记忆来源
    canary_rids = {r[4] for r in rows if r[4] and "v4_canary" in str(r[3] or "")}
    out = []
    for role, content, at, meta, rid in rows:
        if rid and rid in canary_rids:
            continue
        if role == "assistant" and "v4_canary" in str(meta or ""):
            continue
        out.append({"role": role, "content": content or "", "at": at})
    return out


def transcript(rows: list[dict], limit: int = 4000) -> str:
    lines = []
    for r in rows:
        who = "他" if r["role"] == "user" else "她"
        lines.append(f"{who}：{r['content'][:120]}")
    text = "\n".join(lines)
    return text[-limit:] if len(text) > limit else text


SYSTEM = ("你在帮一个女生整理她这一天的聊天记忆。她叫余小满，21 岁，武汉读大三，画画，慢热但熟了很暖。\n"
          "根据对话输出 JSON，只输出 JSON：\n"
          '{"summary": "今天聊了什么（40 字内）", '
          '"facts": [{"text": "值得记住的他说的事，最多 3 条", "evidence": "对话里能证明这句的原话，原样引用"}], '
          '"dream": "她晚上做的一个梦，1-2 句，口语；可以带一点今天的日间残留、情绪和昨晚睡眠的质感，'
          '梦是自由的，但不要解释、不要写成总结或复盘", '
          '"threads": [{"text": "还没聊完/还没兑现的一件事（20 字内）", "kind": "topic"}]}\n'
          "规矩：facts 只能写对话里能直接找到依据的；evidence 必须原样摘抄对话里的一句；"
          "找不到依据就 facts 空数组；threads 只写对话里确实没结束/没兑现的，最多 3 条，没有就空数组。不要编造。\n"
          "用户消息末尾会附上[今天的日间残留][她今天的情绪][昨晚睡眠][到期旧事]，只作做梦/整理的参考："
          "梦可以自然带一点这些影子，但不要硬提、不要解释、不要编细节；summary/facts/threads 仍只根据对话写。"
          "标了“推算”的睡眠不是她亲口说的，不要当成事实。")


ATTR_WORDS = (
    ("住所", ("住", "家在", "租房", "宿舍", "单独居住")),
    ("学校", ("学校", "大学", "学院", "专业", "大二", "大三", "大四", "读")),
    ("生日", ("生日", "出生")),
    ("工作", ("上班", "工作", "公司", "接单", "兼职")),
    ("喜好", ("喜欢", "爱", "写诗", "拍照", "画", "游戏", "音乐")),
)


def _attr(text: str) -> str:
    for name, words in ATTR_WORDS:
        if any(w in (text or "") for w in words):
            return name
    return ""


def _norm(t: str) -> str:
    return re.sub(r"\s+", "", t or "")


def validate_facts(raw_facts, transcript_text: str) -> list[dict]:
    """只留他本人说过、能原样找到依据、且确实关于他的事实。"""
    body = _norm(transcript_text)
    out = []
    for f in raw_facts or []:
        if isinstance(f, str):
            continue
        text = str(f.get("text") or "").strip()
        ev = str(f.get("evidence") or "").strip()
        if not text or not ev or "他" not in text:
            continue
        # 问句不是事实陈述
        if re.search(r"[？?]|(吗|呢)$", ev):
            continue
        if _norm(ev) and _norm(ev) not in body:
            continue
        out.append({"text": text[:80], "evidence": ev[:80]})
    return out


def _existing_facts(session: str) -> list[str]:
    try:
        from domain.memory import his_facts
        return [_norm(x.get("summary") or "") for x in his_facts(session)]
    except Exception:
        return []


def _similar(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    if len(a) < 4:
        return False
    return len(set(a) & set(b)) / len(set(a)) >= 0.8


def writeback_facts(facts: list[dict], session: str) -> list[str]:
    """把通过校验的事实写回他的资料；已有的（包含关系）就跳过。"""
    from domain.memory import add_his_fact
    existing = _existing_facts(session)
    added = []
    for f in facts:
        n = _norm(f["text"])
        if not n or any(_similar(n, e) for e in existing if e):
            continue
        add_his_fact(f["text"], source="夜间回写", session_id=session, attr=_attr(f["text"]))
        existing.append(n)
        added.append(f["text"])
    return added


def _parse(text: str) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return {}
    try:
        d = json.loads(m.group(0))
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


def render(day: str, rows: list[dict], data: dict) -> str:
    return "\n".join([
        f"# 夜间整理 · {day}",
        "",
        f"消息 {len(rows)} 条（他 {sum(1 for r in rows if r['role'] == 'user')} 句 / "
        f"她 {sum(1 for r in rows if r['role'] == 'assistant')} 句）",
        "",
        "## 今天聊了什么",
        "",
        (data.get("summary") or "（没整理出来）").strip(),
        "",
        "## 值得记住的",
        "",
        *([f"- {x.get('text')}（依据：{x.get('evidence')}）" for x in (data.get("facts") or []) if isinstance(x, dict)] or ["- （无）"]),
        "",
        "## 梦",
        "",
        (data.get("dream") or "（没做梦）").strip(),
        "",
        *(["## 昨晚睡眠", "", str(data.get("_sleep_text") or "").strip(), ""] if data.get("_sleep_text") else []),
        *(["## 到期旧事（只读，不自动复习加成）", "",
           *[f"- {x.get('summary')}（{x.get('kind') or '旧事'}，{x.get('days', 0)} 天前）"
             for x in (data.get("_review_due") or []) if isinstance(x, dict)], ""]
          if data.get("_review_due") else []),
        "## 原对话",
        "",
        "```",
        transcript(rows) or "（无）",
        "```",
        "",
    ])


PLAN_LABELS = (("morning", "上午"), ("afternoon", "下午"), ("evening", "晚上"), ("note", "备注"),
               ("mood", "心情"), ("campus", "校园"), ("self_pick", "自己想做的"), ("outing", "出门"),
               ("future", "以后"), ("energy", "今天电量"))

INFER_BED_END_MIN = 5 * 60 + 30     # 00:00–05:30 的最后一条消息算“还醒着”
INFER_WAKE_START_MIN = 6 * 60       # 06:00–12:00 她第一条回复算“醒了”
INFER_WAKE_END_MIN = 12 * 60
INFER_SETTLE_MIN = 30               # 收尾/洗漱 30 分钟再睡（与 energy 的代理一致）
INFER_MIN_HOURS = 1.0


def _plan_bits(state: dict, day: str) -> list[str]:
    """当天 day_plan 的可读要点（只读）；day_plan_day 对不上就返回空。"""
    try:
        if str((state or {}).get("day_plan_day") or "")[:10] != day:
            return []
        plan = json.loads((state or {}).get("day_plan") or "{}")
    except Exception:
        return []
    if not isinstance(plan, dict):
        return []
    out = []
    for k, label in PLAN_LABELS:
        v = str(plan.get(k) or "").strip()
        if v:
            out.append(f"{label}：{v[:100]}")
    for e in (plan.get("events") or []):
        if isinstance(e, str) and e.strip():
            out.append(f"今天的事：{e.strip()[:100]}")
    return out


def _today_events(session: str, day: str, limit: int = 5) -> list[dict]:
    """当天写入的非静态事件（只读）；时间钉在当天末尾，回看旧日期也能看到当天事件。"""
    try:
        from domain import memory
        d = datetime.date.fromisoformat(day)
        end = datetime.datetime.combine(d, datetime.time(23, 59, 59)).timestamp()
        rows = memory.recent_events(limit=24, include_static=False, session_id=session, now=end)
    except Exception:
        return []
    out = []
    for e in rows:
        try:
            if datetime.datetime.fromtimestamp(float(e.get("at") or 0)).date().isoformat() == day:
                out.append(e)
        except Exception:
            continue
    return out[:limit]


def _emotion_snapshot(session: str, day: str, state: dict) -> dict:
    """当天情绪（只读）：优先当天已落库的 emotion_state，没有就 emotion.compute(day 21:00)。"""
    em = None
    src = ""
    try:
        raw = (state or {}).get("emotion_state")
        saved = json.loads(raw) if isinstance(raw, str) else raw
        if isinstance(saved, dict) and str(saved.get("date") or "")[:10] == day and saved.get("label"):
            em, src = saved, "state"
    except Exception:
        em = None
    if em is None:
        try:
            from domain import emotion as _emotion
            d = datetime.date.fromisoformat(day)
            got = _emotion.compute(session, datetime.datetime.combine(d, datetime.time(21, 0)))
            if isinstance(got, dict) and got.get("label"):
                em, src = got, "compute"
        except Exception:
            em = None
    if not em:
        return {}
    label = str(em.get("label") or "").strip()
    cause = str(em.get("cause") or "").strip()
    need = str(em.get("need") or "").strip()
    coping = str(em.get("coping") or "").strip()
    bits = [f"情绪：{label}"]
    if cause:
        bits.append(f"来由：{cause[:80]}")
    if coping:
        bits.append(f"想怎么处理：{coping}")
    if need:
        bits.append(f"需要：{need}")
    if em.get("can_breakdown"):
        bits.append("今天堆得有点多")
    elif em.get("relax"):
        bits.append("今天偏松")
    return {"label": label, "cause": cause, "text": "；".join(bits), "source": src}


def _infer_sleep(rows: list[dict], day: str) -> dict | None:
    """从当天消息时间保守推“昨夜”（day 早上醒来的那一觉）。

    bed = 00:00–05:30 她（assistant）最后一条回复 + 30 分钟收尾；wake = 06:00–12:00 她第一条回复。
    只认她自己的回复（他发消息不代表她醒着）；两条都推得出来且时长合理（1–16 小时）才返回，
    否则 None——推不全就不写假数据。
    """
    try:
        d = datetime.date.fromisoformat(day)
    except Exception:
        return None
    bed_at = None
    wake_at = None
    for r in rows or []:
        if not isinstance(r, dict) or r.get("role") != "assistant":
            continue
        try:
            at = float(r.get("at"))
            dt = datetime.datetime.fromtimestamp(at)
        except Exception:
            continue
        if dt.date() != d:
            continue
        mins = dt.hour * 60 + dt.minute
        if 0 <= mins <= INFER_BED_END_MIN:
            if bed_at is None or dt > bed_at:
                bed_at = dt
        if INFER_WAKE_START_MIN <= mins < INFER_WAKE_END_MIN:
            if wake_at is None or dt < wake_at:
                wake_at = dt
    if bed_at is None or wake_at is None:
        return None
    bed_dt = bed_at + datetime.timedelta(minutes=INFER_SETTLE_MIN)
    if bed_dt >= wake_at:
        return None
    hours = round((wake_at - bed_dt).total_seconds() / 3600.0, 1)
    if hours < INFER_MIN_HOURS or hours > 16.0:
        return None
    return {"bed": bed_dt.strftime("%H:%M"), "wake": wake_at.strftime("%H:%M"), "hours": hours}


def _sleep_text(rec: dict, hours, quality: str, inferred: bool = False) -> str:
    parts = []
    if rec.get("bed") and rec.get("wake"):
        parts.append(f"{rec['bed']} 睡、{rec['wake']} 醒")
    if hours is not None:
        parts.append(f"约 {hours} 小时")
    if quality:
        parts.append(str(quality))
    if not parts:
        return "昨晚睡眠：没有记录（未知）"
    text = "昨晚睡眠：" + "，".join(parts)
    if inferred:
        text += "（由当天消息时间推断，不是她亲口说的）"
    return text


def _sleep_context(day: str, session: str, rows: list[dict], state: dict, dry: bool = False) -> dict:
    """昨晚睡眠输入：优先 sleep_log（读/推断/保存）；没有就用 energy 代理；不写假数据。"""
    from domain import sleep as _sleep
    try:
        day_d = datetime.date.fromisoformat(day)
    except Exception:
        return {"source": "none", "day": day, "bed": None, "wake": None, "hours": None, "quality": "",
                "inferred": False, "text": "昨晚睡眠：没有记录（未知）"}
    existing = None
    try:
        existing = _sleep.last_sleep(session, datetime.datetime.combine(day_d, datetime.time(23, 59)),
                                     state=state)
    except Exception:
        existing = None
    inf = _infer_sleep(rows, day)
    rec = dict(existing) if isinstance(existing, dict) else {}
    changed = False
    if inf:
        if not rec.get("bed") and inf.get("bed"):
            rec["bed"] = inf["bed"]
            changed = True
        if not rec.get("wake") and inf.get("wake"):
            rec["wake"] = inf["wake"]
            changed = True
    if changed and rec.get("bed") and rec.get("wake"):
        rec["hours"] = _sleep.sleep_hours(rec.get("bed"), rec.get("wake"))
    if changed and not dry:
        try:
            saved = _sleep.record_sleep(session, day=day, bed=rec.get("bed"), wake=rec.get("wake"),
                                        quality=rec.get("quality") or "", source="nightly")
            if saved:
                rec = dict(saved)
        except Exception:
            pass
    quality = str(rec.get("quality") or "").strip()
    hours = rec.get("hours")
    if rec and (hours is not None or quality):
        if not quality:
            try:
                from domain import energy as _energy
                probe = datetime.datetime.combine(day_d, datetime.time(9, 0))
                wdt = _sleep.entry_wake_dt(rec)
                if wdt is not None and probe < wdt < datetime.datetime.combine(day_d, datetime.time(21, 0)):
                    probe = wdt + datetime.timedelta(hours=1)   # 起得晚：等醒了再让 energy 读 log 推质量
                en = _energy.predict(session, probe)
                if en.get("sleep_source") == "log":
                    quality = str(en.get("sleep_quality") or "")
                    if hours is None:
                        hours = en.get("sleep_hours")
            except Exception:
                pass
        inferred = bool(str(rec.get("source") or "") == "nightly") or bool(changed and dry)
        src = "log" if (existing or not dry) else "inferred"
        return {"source": src, "day": day, "bed": rec.get("bed"), "wake": rec.get("wake"),
                "hours": hours, "quality": quality, "inferred": inferred,
                "text": _sleep_text(rec, hours, quality, inferred=inferred)}
    try:
        from domain import energy as _energy
        en = _energy.predict(session, datetime.datetime.combine(day_d, datetime.time(9, 0)))
        q = str(en.get("sleep_quality") or "")
        h = en.get("sleep_hours")
        proxy_src = str(en.get("sleep_source") or "proxy")
        text = f"昨晚睡眠：{q}（约 {h} 小时；没有睡眠记录，按 {proxy_src} 代理推算，别当成她亲口说的）"
        return {"source": "proxy", "day": day, "bed": None, "wake": None, "hours": h, "quality": q,
                "inferred": False, "proxy_source": proxy_src, "text": text}
    except Exception:
        return {"source": "none", "day": day, "bed": None, "wake": None, "hours": None, "quality": "",
                "inferred": False, "text": "昨晚睡眠：没有记录（未知）"}


def review_due(session: str, now: float | None = None, limit: int = 2) -> list[dict]:
    """用 forgetting.review_priority 选最多 limit 条到期非静态事件（只读）。

    只读：不 bump refs、不改 should_archive/should_forget 阈值、不写 practice 加成；
    优先级 = 低于目标保留率的缺口（importance 先按 1.0，工程近似，未拟合）。
    """
    try:
        from domain import forgetting as _forgetting
        from domain import memory
    except Exception:
        return []
    now = time.time() if now is None else float(now)
    try:
        events = memory.recent_events(limit=24, include_static=False, session_id=session, now=now)
    except Exception:
        return []
    due = []
    for e in events:
        try:
            age_days = max(0.0, (now - float(e.get("at") or now)) / 86400.0)
            refs = int(e.get("refs") or 0)
            prio = float(_forgetting.review_priority(age_days, refs, importance=1.0))
        except Exception:
            continue
        if prio <= 0:
            continue
        due.append({"id": str(e.get("id") or ""), "summary": str(e.get("summary") or "")[:120],
                    "kind": str(e.get("kind") or ""), "days": round(age_days, 2),
                    "refs": refs, "priority": round(prio, 3)})
    due.sort(key=lambda x: (-x["priority"], -x["days"], x["id"]))
    return due[:max(0, int(limit))]


def _dream_context(day: str, session: str, state: dict, sleep_info: dict, due: list[dict]) -> str:
    """给 nightly 的“日间残留 + 情绪 + 睡眠 + 到期旧事”上下文（只读）。"""
    lines: list[str] = []
    bits = _plan_bits(state, day)
    if bits:
        lines.append("[今天的日间残留]")
        lines.extend(f"- {b}" for b in bits)
    try:
        events = _today_events(session, day)
    except Exception:
        events = []
    seen = {b.split("：", 1)[-1] for b in bits}
    ev_lines = []
    for e in events:
        s = str(e.get("summary") or "").strip()
        if s and s not in seen:
            seen.add(s)
            ev_lines.append(f"- {str(e.get('kind') or '日常')}：{s[:100]}")
    if ev_lines:
        lines.append("[今天记下的事]")
        lines.extend(ev_lines)
    em = _emotion_snapshot(session, day, state)
    if em.get("text"):
        lines.append("[她今天的情绪]")
        lines.append("- " + em["text"])
    if sleep_info and sleep_info.get("text"):
        lines.append("[昨晚睡眠]")
        lines.append("- " + str(sleep_info["text"]))
    if due:
        lines.append("[到期旧事（只读复习队列；可以自然想起一点，不必硬提、别解释）]")
        for i, x in enumerate(due, 1):
            lines.append(f"{i}. {str(x.get('summary') or '')[:100]}（{x.get('kind') or '旧事'}，{x.get('days', 0)} 天前）")
    if not lines:
        return ""
    return "\n".join(lines)


def maybe_curate() -> dict:
    """04:20 之后：刷新 voice 清洗 + curation dry-run（只写不训）。
    环境变量 XIAOMAN_CURATION=1 开（launchd nightly 已设）；测试/手动默认不跑。"""
    if os.environ.get("XIAOMAN_CURATION", "0").strip().lower() in ("0", "false", "no", ""):
        return {"skipped": "disabled"}
    try:
        import subprocess
        subprocess.run([sys.executable, str(R / "scripts/clean_voice_data.py")], cwd=str(R),
                       timeout=300, check=False, capture_output=True, text=True)
    except Exception as exc:
        return {"error": "clean_voice:" + type(exc).__name__}
    try:
        try:
            from scripts import curate_rsi
        except Exception:
            import curate_rsi
        return curate_rsi.run()
    except Exception as exc:
        return {"error": "curate:" + type(exc).__name__}


def run(day: str, session: str, dry: bool = False, until: float | None = None, force: bool = False) -> dict:
    from infrastructure.llm import chat
    from domain.memory import get_state, set_state, add_event
    if not force and not dry:
        try:
            if str(get_state(session).get("last_nightly_day") or "") == day:
                return {"day": day, "skipped": "already", "log": str(
                    Path(os.environ.get("XIAOMAN_NIGHTLY_DIR") or (R / "logs/nightly")) / f"{day}.md")}
        except Exception:
            pass
    rows = collect(day, session, until)
    if not rows:
        life = {}
        try:
            import daily_life
            life = daily_life.run(day, session, dry=dry)
        except Exception as exc:
            life = {"error": type(exc).__name__}
        work = {}
        try:
            import creative
            work = creative.run(day, session, dry=dry)
        except Exception as exc:
            work = {"error": type(exc).__name__}
        return {"day": day, "skipped": "no_messages", "life": life, "work": work}
    # 每天保留完整聊天记录 + 用他的话重建题库（即使模型整理失败也保留）
    try:
        from daily_chat import export_day, build_bank
        export_day(day, session, rows=rows)
        build_bank(session)
    except Exception:
        pass
    try:
        state = get_state(session) or {}
    except Exception:
        state = {}
    now = time.time()
    # 整理前只读准备：昨晚睡眠（读/推断/可选保存 sleep_log）+ 到期旧事（只读复习队列）
    try:
        sleep_info = _sleep_context(day, session, rows, state, dry=dry)
    except Exception as exc:
        sleep_info = {"source": "none", "day": day, "bed": None, "wake": None, "hours": None, "quality": "",
                      "inferred": False, "text": "昨晚睡眠：没有记录（未知）", "error": type(exc).__name__}
    try:
        due = review_due(session, now=now)
    except Exception:
        due = []
    if not dry:
        try:
            set_state("review_due", json.dumps(due, ensure_ascii=False), session_id=session)
        except Exception:
            pass
    context = _dream_context(day, session, state, sleep_info, due)
    user_content = transcript(rows)
    if context:
        user_content = user_content + "\n\n" + context
    try:
        raw = chat([{"role": "system", "content": SYSTEM},
                    {"role": "user", "content": user_content}],
                   provider=os.environ.get("XIAOMAN_NIGHTLY_PROVIDER", "deepseek-flash"),
                   max_tokens=500, temperature=0.8)
        data = _parse(raw)
    except Exception as exc:
        data = {"summary": "", "facts": [], "dream": "", "error": type(exc).__name__}
    his_only = "\n".join(r["content"] for r in rows if r["role"] == "user")
    data["facts"] = validate_facts(data.get("facts"), his_only)
    data["_sleep_text"] = sleep_info.get("text", "")
    data["_review_due"] = due
    md = render(day, rows, data)
    out = Path(os.environ.get("XIAOMAN_NIGHTLY_DIR") or (R / "logs/nightly"))
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{day}.md").write_text(md, encoding="utf-8")

    if not dry and data.get("summary"):
        set_state("last_nightly_day", day, session_id=session)
        set_state("last_dream", (data.get("dream") or "").strip(), session_id=session)
        set_state("last_dream_day", day, session_id=session)
        if data.get("dream"):
            add_event(str(data["dream"]).strip(), kind="梦", source="做梦",
                      expires=now + 3 * 86400, session_id=session)
        add_event(str(data["summary"]).strip(), kind="日常", source="整理",
                  expires=now + 2 * 86400, session_id=session)
        added = writeback_facts(data.get("facts") or [], session)
        data["facts_written"] = added
        # 没说完的事：建线程 + 太久没提的归档
        from domain.memory import open_thread, prune_threads
        made = []
        for x in (data.get("threads") or [])[:3]:
            if isinstance(x, dict) and str(x.get("text") or "").strip():
                open_thread(session, str(x["text"]).strip()[:120], kind=str(x.get("kind") or "topic"))
                made.append(str(x["text"]).strip()[:120])
        prune_threads(session, hours=6)
        data["threads_opened"] = made
        try:
            from domain.memory import forget_events
            data["events_forgotten"] = forget_events(session)
        except Exception:
            pass
        try:
            import daily_life
            life = daily_life.run(day, session, dry=dry)
            data["life"] = life.get("diary", "")
        except Exception as exc:
            data["life_error"] = type(exc).__name__
        try:
            import creative
            data["work"] = creative.run(day, session, dry=dry)
        except Exception as exc:
            data["work_error"] = type(exc).__name__
        try:
            data["curation"] = maybe_curate()
        except Exception as exc:
            data["curation_error"] = type(exc).__name__
    return {"day": day, "messages": len(rows), "summary": data.get("summary", ""),
            "dream": data.get("dream", ""), "life": data.get("life", ""), "work": data.get("work", {}),
            "threads": data.get("threads_opened", []),
            "sleep": sleep_info, "review_due": due,
            "curation": data.get("curation"), "log": str(out / f"{day}.md")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default="", help="默认昨天；定时任务会把今天凌晨也算进来")
    ap.add_argument("--session", default="")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    day = a.day or (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    until = None if a.day else time.time()
    print(json.dumps(run(day, a.session or _owner_session(), a.dry, until, a.force), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
