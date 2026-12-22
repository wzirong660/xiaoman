#!/usr/bin/env python3
"""她自己的日终生活记录：把这一天收成第一人称日记，存进 life_days，供后面几天聊天/日计划用。

论文依据（工程近似；目标是“像晚上随手记的”，不是写作文）：
- 表达性写作：Pennebaker (1997), "Writing about emotional experiences as a therapeutic process",
  Psychological Science 8(3)。关键不是把事件列一遍，而是把“发生了什么”和当时的具体感受、一点点解释连起来；
  所以日记在事件之外要有 `feel`（具体感觉）和 `meaning`（一点自己的意味）。
- 品味/积极回忆：Bryant (2003), "Savoring Beliefs Inventory (SBI): A scale for measuring beliefs about
  savouring", Journal of Mental Health 12(2)。品味不是硬灌鸡汤，而是注意并留住当下的一下；
  `keep` 写“今天值得记住的一下”（一个画面/一句话/一口吃的），今天真没有就留空，不硬凑。
- 叙事身份：McAdams (2001), "The psychology of life stories", Review of General Psychology 5(2)。
  叙事身份来自把零散经历连成“我这个人怎么走过来”的小故事；`meaning` 只写一点自己的看法，
  不上升成作文/总结；日记仍 2-4 句、40-90 字，口语。

兼容：`life_days[day]` 仍是日记字符串（prompt/dayplan/agency/emotion 都按字符串读，不改）；
新增的 feel/meaning/keep 另存 state.life_notes[day]（缺字段/缺整条/坏 JSON 都按空处理），
旧数据没有 life_notes 也能照常 skip / 读前一天 / 重跑。

用法：
    python scripts/daily_life.py                  # 今天（一般在 nightly 里对昨天跑）
    python scripts/daily_life.py --day 2026-12-14
    python scripts/daily_life.py --day 2026-12-14 --dry
输出：logs/daily-life/<day>.md；state life_days（保留 14 天）+ life_notes（保留 14 天）
"""
from __future__ import annotations
import argparse, datetime, json, os, re, sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
from infrastructure.bootstrap import configure
configure()
from infrastructure.llm import chat
D = Path.home() / "dafeiyu"

SYSTEM = (
    "你是余小满，21 岁，武汉读大三，油画系，宜昌人，手头不宽裕。\n"
    "写你这一天的日记：第一人称，2-4 句，40-90 字，像晚上随手记的，口语，不用文艺腔，不是作文/总结，别升华。\n"
    "只写你自己的日子：上了什么课、做了什么、碰到什么、心里怎么想；不要写他，不要总结聊天，不要客服腔。\n"
    "依据：今天的计划、你自己说过的话、今天的小事；有课按课表；没发生的不编；可以写没做完/明天还要。\n"
    "除了事件，日记里自然带出：一个具体的感觉（别只写“开心/难过”，写手冻僵了、心里堵了一下、松了点这种）；"
    "一点你自己的意味（这事对你意味着什么，一句就够，别讲大道理）；今天值得记住的一下（一个画面/一句话/一口吃的；"
    "真没有就不硬凑）。\n"
    "再单独用三个短字段记下来：feel 具体感觉（6-24 字）、meaning 一点意味（6-30 字）、keep 值得记住的一下"
    "（6-24 字，没有就留空）。短、具体、口语，不写作文。\n"
    '只输出 JSON：{"diary": "今天……", "feel": "", "meaning": "", "keep": ""}'
)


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


def _day_bounds(day: str):
    d = datetime.date.fromisoformat(day)
    start = datetime.datetime.combine(d, datetime.time.min).timestamp()
    return start, start + 86400


def _clean(s, n: int) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def _json_state(state: dict, key: str) -> dict:
    """读 state 里的 JSON 对象；缺 key / 坏 JSON / 不是对象都返回 {}（旧数据不崩）。"""
    try:
        raw = state.get(key) or "{}"
        val = json.loads(raw) if isinstance(raw, str) else raw
        return val if isinstance(val, dict) else {}
    except Exception:
        return {}


def _notes_from(state: dict) -> dict:
    """life_notes: {day: {"feel","meaning","keep"}}；只保留正常 dict 条目，坏条目忽略。"""
    raw = _json_state(state, "life_notes")
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)}


def _plan_for(day: str, state: dict) -> dict:
    """优先 state 里的当天计划；回填旧日期时读 dayplan.log。"""
    try:
        if str(state.get("day_plan_day") or "") == day:
            p = json.loads(state.get("day_plan") or "{}")
            if isinstance(p, dict) and p:
                return p
    except Exception:
        pass
    log = D / "run" / "dayplan.log"
    try:
        for line in reversed(log.read_text(encoding="utf-8", errors="ignore").splitlines()):
            m = re.search(r"\{.*\}", line)
            if not m:
                continue
            d = json.loads(m.group(0))
            if d.get("day") == day and isinstance(d.get("plan"), dict):
                return d["plan"]
    except Exception:
        pass
    return {}


def _her_lines(day: str, session: str, limit: int = 12) -> list[str]:
    from domain.memory import _db
    start, end = _day_bounds(day)
    db = _db()
    try:
        rows = db.execute(
            "SELECT content FROM messages WHERE session_id=? AND role='assistant' AND at>=? AND at<? ORDER BY at,id",
            (session, start, end)).fetchall()
        return [(r[0] or "").strip() for r in rows if (r[0] or "").strip()][-limit:]
    finally:
        db.close()


def build_prompt(day: str, session: str, state: dict | None = None) -> tuple[str, dict]:
    from domain.memory import get_state
    state = state if state is not None else get_state(session)
    plan = _plan_for(day, state)
    try:
        days = json.loads(state.get("ownlife_days") or "{}")
    except Exception:
        days = {}
    own = days.get(day, "") if isinstance(days, dict) else ""
    lines = _her_lines(day, session)
    try:
        life = json.loads(state.get("life_days") or "{}")
    except Exception:
        life = {}
    notes = _notes_from(state)
    prev = ""
    if isinstance(life, dict):
        keys = sorted(k for k in life if k < day)
        if keys:
            prev = f"{keys[-1]}：{life[keys[-1]]}"[:160]
            prev_note = notes.get(str(keys[-1])) or {}
            keep = _clean(prev_note.get("keep"), 40)
            if keep:
                prev += f"（那天值得记住的一下：{keep}）"
    bits = [f"日期：{day}"]
    if plan:
        bits.append("今天的计划：" + json.dumps(plan, ensure_ascii=False))
    if own:
        bits.append("今天的小事：" + own)
    if lines:
        bits.append("她今天自己说过的话：\n- " + "\n- ".join(lines))
    if prev:
        bits.append("前一天： " + prev)
    bits.append("写这一天她自己的日记：第一人称、口语、不是作文；除了事件，带一点具体感觉/一点自己的意味/值得记住的一下；"
                "feel/meaning/keep 三个短字段分开填，没有就留空，别硬凑。")
    return "\n".join(bits), {"plan": plan, "own": own, "lines": lines, "notes": notes}


def _parse(text: str) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return {}
    try:
        d = json.loads(m.group(0))
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


def _life_dir() -> Path:
    return Path(os.environ.get("XIAOMAN_LIFE_DIR") or (R / "logs/daily-life"))


def run(day: str, session: str, dry: bool = False, force: bool = False) -> dict:
    from domain.memory import get_state, set_state
    state = get_state(session)
    try:
        life = json.loads(state.get("life_days") or "{}")
    except Exception:
        life = {}
    if not isinstance(life, dict):
        life = {}
    if day in life and not force and not dry:
        return {"day": day, "skipped": "already", "diary": life[day]}
    prompt, meta = build_prompt(day, session, state)
    if not meta["plan"] and not meta["lines"] and not meta["own"]:
        return {"day": day, "error": "no_material"}
    try:
        raw = chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
                   provider=os.environ.get("XIAOMAN_LIFE_PROVIDER", "deepseek-flash"),
                   max_tokens=360, temperature=0.9)
    except Exception as exc:
        return {"day": day, "error": type(exc).__name__}
    data = _parse(raw)
    diary = str(data.get("diary") or "").strip()
    if not diary:
        return {"day": day, "error": "empty", "raw": (raw or "")[:120]}
    diary = diary[:220]
    feel = _clean(data.get("feel"), 60)
    meaning = _clean(data.get("meaning"), 80)
    keep = _clean(data.get("keep"), 60)
    if not dry:
        life[day] = diary
        for k in sorted(life)[:-14]:
            life.pop(k, None)
        set_state("life_days", json.dumps(life, ensure_ascii=False), session_id=session)
        notes = _notes_from(state)
        if feel or meaning or keep:
            notes[day] = {"feel": feel, "meaning": meaning, "keep": keep}
        else:
            notes.pop(day, None)
        for k in sorted(notes)[:-14]:
            notes.pop(k, None)
        set_state("life_notes", json.dumps(notes, ensure_ascii=False), session_id=session)
        out = _life_dir(); out.mkdir(parents=True, exist_ok=True)
        md = [f"# 她的一天 · {day}", "", diary, ""]
        if feel or meaning or keep:
            md += ["## 具体感觉 / 一点意味 / 值得记住的一下", "",
                   f"- 感觉：{feel or '—'}", f"- 意味：{meaning or '—'}", f"- 记住：{keep or '—'}", ""]
        md += ["## 依据", "",
               f"- 计划：{json.dumps(meta['plan'], ensure_ascii=False)}",
               f"- 小事：{meta['own'] or '（无）'}",
               "- 她今天说过的话："]
        md += [f"  - {x}" for x in meta["lines"]] or ["  - （无）"]
        (out / f"{day}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return {"day": day, "diary": diary, "feel": feel, "meaning": meaning, "keep": keep, "dry": dry}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default="")
    ap.add_argument("--session", default="")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    day = a.day or datetime.date.today().isoformat()
    print(json.dumps(run(day, a.session or _owner_session(), a.dry, a.force), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
