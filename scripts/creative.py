#!/usr/bin/env python3
"""她的创作档案：每天记录她真的做了什么作品、试了什么、卡在哪、收到什么反馈、下一步做什么、有什么心得。

不是日程表：依据 day_plan + 她当天自己说的话 + 日记 + 已有作品，推进/新建一件作品。
输出：state.her_works（作品+手记，保留 12 件）+ logs/studio/<day>.md

论文依据（工程近似，不追求复刻实验范式）：
- 刻意练习：Ericsson, Krampe & Tesch-Römer (1993), "The role of deliberate practice in the acquisition of
  expert performance", Psychological Review 100(3)。练习要落在具体、略高于当前水平的薄弱点，所以记
  `tried`（今天试了什么）与 `stuck`（具体卡在哪一步），不写“今天很努力”这种空话。
- 反馈：Hattie & Timperley (2007), "The power of feedback", Review of Educational Research 77(1)。
  有效反馈回答“要去哪 / 现在在哪 / 下一步怎么走”，所以记 `feedback`（老师/自己/同学具体说了哪句）
  与 `next_step`（下一次坐下就能开始的小步），而不是“老师夸我了”。
- 自我调节学习：Zimmerman (2002), "Becoming a self-regulated learner: An overview", Theory Into Practice 41(2)。
  循环是计划 → 执行监控 → 自我反思：`next_step` 是计划、`stuck` 是监控、`insight` 是反思；
  `build_prompt` 会把上次的下一步/卡点/反馈带回去，接成下一次的循环。
- 自我效能：Bandura (1977), "Self-efficacy: Toward a unifying theory of behavioral change",
  Psychological Review 84(2)。自我效能主要来自掌握体验（mastery experience）；`next_step` 要求小到
  明天真能开始，做成了才撑得起“我其实能画”的体验；`finish` 的完成/交作业/评图语义保持不变。
- 生产性失败：Kapur (2008), "Productive failure", Cognition and Instruction 26(3)。先自己试、失败/卡住，
  再得到反馈与点破，比直接看答案学得深；所以 `failed`（试过但没成）和 `stuck` 不是丢人的事，与 `feedback` 一起记。

兼容：旧 works/旧 JSON 可以没有 feedback / next_step / stuck，读取一律用 `.get`；新增字段只追加、不改旧字段含义。

用法：
    python scripts/creative.py --day 2026-12-15
    python scripts/creative.py --day 2026-12-15 --dry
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
    "你是余小满，21 岁，武汉读大三，油画系；手头不宽裕，接点头像单，画画会累会烦，不装热爱。\n"
    "现在写你今天的创作手记：只写你今天**真的做过**的创作，不是日程表，不是空话。\n"
    "如果今天没做创作，did_work 写 false，别硬编。\n"
    "做了的话，写清楚：作品名（像学生自己起的，别高大上）、媒介/尺寸、阶段；今天具体改了什么/试了什么/卡在哪；"
    "心得必须具体（比如哪块颜色发闷、哪一笔太实、背景压暗后瓶子才立住、下次想怎么试），"
    "不要写“画画让我快乐/坚持就是胜利”这种空话。\n"
    "不要编展览/获奖/买家/老师表扬；可以写没画完、想撕了、卡住、改主意。\n"
    "再记三样，都是具体、能落地的小事：\n"
    "- feedback：今天真的听到或自己看出来的反馈，写清谁说的+具体哪一句（老师/自己/同学，比如“陈老师：边缘太硬，别急着罩光”）；"
    "没有就留空，别编老师表扬。\n"
    "- stuck：具体卡在哪一步（形/手/配色/衬布/不敢下笔），不是“画不好”。\n"
    "- next_step：下一次坐下就能开始的一小步（比如“明天先只画瓶子口沿的暗部十分钟”），别写“多练/更努力”。\n"
    "已有作品里如果继续同一件，work_id 填它的 id；新作品 work_id 留空。\n"
    "只输出 JSON：{\"did_work\": true/false, \"work\": {\"work_id\": \"\", \"title\": \"\", \"medium\": \"油画/素描/速写/头像稿/其他\", "
    "\"size\": \"40×50cm\", \"stage\": \"进行中/完成/交作业/评图/搁置\", \"today\": \"\", \"tried\": \"\", \"failed\": \"\", "
    "\"insight\": \"\", \"feedback\": \"\", \"stuck\": \"\", \"next_step\": \"\"}}\n"
    "today/tried/failed/insight 每条 20-60 字；feedback 20-50 字；stuck 10-40 字；next_step 10-30 字；没有就留空。"
)


def _owner_session() -> str:
    qq = (os.environ.get("QQ_OWNER") or "").strip()
    if not qq:
        try:
            qq = (D / "private/owner-qq.txt").read_text(encoding="utf-8").strip()
        except OSError:
            qq = ""
    return f"qq_{qq}" if qq else "default"


def _her_lines(day: str, session: str, limit: int = 12) -> list[str]:
    from domain.memory import _db
    d = datetime.date.fromisoformat(day)
    start = datetime.datetime.combine(d, datetime.time.min).timestamp()
    end = start + 86400
    db = _db()
    try:
        rows = db.execute(
            "SELECT content FROM messages WHERE session_id=? AND role='assistant' AND at>=? AND at<? ORDER BY at,id",
            (session, start, end)).fetchall()
        return [(r[0] or "").strip() for r in rows if (r[0] or "").strip()][-limit:]
    finally:
        db.close()


def _state_json(state: dict, key: str):
    try:
        v = state.get(key) or "{}"
        return json.loads(v) if isinstance(v, str) else v
    except Exception:
        return {}


def build_prompt(day: str, session: str, state: dict, works: list[dict]) -> str:
    try:
        from scripts import daily_life as dl
    except Exception:
        import daily_life as dl
    plan = dl._plan_for(day, state)
    life = _state_json(state, "life_days")
    diary = str(life.get(day) or "") if isinstance(life, dict) else ""
    lines = _her_lines(day, session)
    bits = [f"日期：{day}"]
    if plan:
        bits.append("今天的计划：" + json.dumps(plan, ensure_ascii=False))
    if lines:
        bits.append("她今天自己说过的话：\n- " + "\n- ".join(lines))
    if diary:
        bits.append("今天的日记：" + diary[:220])
    if works:
        bits.append("已有作品（继续同一件就填它的 id；上次的下一步/卡点/反馈是给你接着做的，不是任务）：")
        for w in works[-6:]:
            if not isinstance(w, dict):
                continue
            line = (f"- id={w.get('id')} 《{w.get('title')}》 {w.get('medium','')} {w.get('size','')} "
                    f"{w.get('stage','')}（{w.get('updated','')}）：{str(w.get('today',''))[:60]}；心得：{str(w.get('insight',''))[:60]}")
            extra = []
            if w.get("stuck"):
                extra.append(f"上次卡点：{str(w.get('stuck'))[:40]}")
            if w.get("next_step"):
                extra.append(f"上次下一步：{str(w.get('next_step'))[:40]}")
            if w.get("feedback"):
                extra.append(f"上次反馈：{str(w.get('feedback'))[:40]}")
            bits.append(line + ("；" + "；".join(extra) if extra else ""))
    bits.append("写今天真的做过的创作手记。feedback 写具体哪句反馈（没有留空）；stuck 写具体卡在哪一步；"
                "next_step 只写一小步（下次坐下就能开始），不写“多练/更努力”。")
    return "\n".join(bits)


def _parse(text: str) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return {}
    try:
        d = json.loads(m.group(0))
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


FINISHED_STAGES = ("完成", "交作业", "评图", "搁置")


def finish(session: str, work_id: str, stage: str = "完成", day: str = "") -> dict:
    """把作品标成完成/交作业/评图/搁置；active 列表里不再推进它。"""
    from domain.memory import get_state, set_state
    st = get_state(session)
    try:
        works = _state_json(st, "her_works")
        if not isinstance(works, list):
            works = []
    except Exception:
        works = []
    w = next((x for x in works if isinstance(x, dict) and x.get("id") == work_id), None)
    if w is None:
        return {"error": "not_found", "work_id": work_id}
    w["stage"] = stage if stage in FINISHED_STAGES else "进行中"
    w["updated"] = day or datetime.date.today().isoformat()
    if w["stage"] in ("完成", "交作业", "评图"):
        w["finished"] = w["updated"]
    set_state("her_works", json.dumps(works, ensure_ascii=False), session_id=session)
    return {"work_id": work_id, "title": w.get("title"), "stage": w["stage"], "updated": w["updated"]}


def _studio_dir() -> Path:
    return Path(os.environ.get("XIAOMAN_STUDIO_DIR") or (R / "logs/studio"))


def _clean(s, n: int) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def _feedback(v, source: str = "") -> str:
    """反馈可能是字符串，也可能是 {"from": "老师", "text": "..."}；统一成“谁：哪句”。"""
    if isinstance(v, dict):
        who = _clean(v.get("from") or v.get("who") or v.get("source") or source, 12)
        txt = _clean(v.get("text") or v.get("content") or v.get("said") or "", 100)
        if who and txt:
            return _clean(f"{who}：{txt}", 120)
        return txt or who
    txt = _clean(v, 120)
    who = _clean(source, 12)
    if who and txt and not txt.startswith(who):
        return _clean(f"{who}：{txt}", 120)
    return txt


def run(day: str, session: str, dry: bool = False, force: bool = False) -> dict:
    from domain.memory import get_state, set_state
    state = get_state(session)
    try:
        works = _state_json(state, "her_works")
        if not isinstance(works, list):
            works = []
    except Exception:
        works = []
    done_days = _state_json(state, "studio_days")
    if not isinstance(done_days, dict):
        done_days = {}
    if day in done_days and not force and not dry:
        return {"day": day, "skipped": "already", "work": done_days[day]}
    prompt = build_prompt(day, session, state, works)
    if "今天的计划" not in prompt and "她今天自己说过的话" not in prompt and not works:
        return {"day": day, "error": "no_material"}
    try:
        raw = chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
                   provider=os.environ.get("XIAOMAN_STUDIO_PROVIDER", "deepseek-flash"),
                   max_tokens=560, temperature=0.9)
    except Exception as exc:
        return {"day": day, "error": type(exc).__name__}
    data = _parse(raw)
    if not data.get("did_work"):
        if not dry:
            done_days[day] = ""
            for k in sorted(done_days)[:-30]:
                done_days.pop(k, None)
            set_state("studio_days", json.dumps(done_days, ensure_ascii=False), session_id=session)
        return {"day": day, "did_work": False, "dry": dry}
    w = data.get("work") if isinstance(data.get("work"), dict) else {}
    title = _clean(w.get("title"), 40)
    today = _clean(w.get("today"), 120)
    insight = _clean(w.get("insight"), 120)
    if not title or not today or not insight:
        return {"day": day, "error": "incomplete", "raw": (raw or "")[:160]}
    feedback = _feedback(w.get("feedback"), w.get("feedback_from"))
    stuck = _clean(w.get("stuck"), 100)
    next_step = _clean(w.get("next_step"), 80)
    wid = _clean(w.get("work_id"), 60)
    old = next((x for x in works if isinstance(x, dict) and x.get("id") == wid), None)
    if old is None:
        wid = f"wk-{day.replace('-', '')}-{len(works) + 1}"
        old = {"id": wid, "title": title, "medium": _clean(w.get("medium"), 20) or "油画",
               "size": _clean(w.get("size"), 20), "started": day, "history": []}
        works.append(old)
    old.update({"title": title, "medium": _clean(w.get("medium"), 20) or old.get("medium", "油画"),
                "size": _clean(w.get("size"), 20) or old.get("size", ""),
                "stage": _clean(w.get("stage"), 10) or "进行中", "updated": day,
                "today": today, "tried": _clean(w.get("tried"), 100), "failed": _clean(w.get("failed"), 100),
                "insight": insight, "feedback": feedback, "stuck": stuck, "next_step": next_step})
    hist = old.get("history") if isinstance(old.get("history"), list) else []
    hist.append({"day": day, "today": today, "tried": old["tried"], "failed": old["failed"], "insight": insight,
                 "feedback": feedback, "stuck": stuck, "next_step": next_step})
    old["history"] = hist[-10:]
    if not dry:
        works = works[-12:]
        stored = [w for w in works if isinstance(w, dict)]
        set_state("her_works", json.dumps(stored, ensure_ascii=False), session_id=session)
        done_days[day] = wid
        for k in sorted(done_days)[:-30]:
            done_days.pop(k, None)
        set_state("studio_days", json.dumps(done_days, ensure_ascii=False), session_id=session)
        out = _studio_dir(); out.mkdir(parents=True, exist_ok=True)
        md = [f"# 创作手记 · {day}", "",
              f"## 作品：《{title}》", "",
              f"- 媒介/尺寸：{old.get('medium')} {old.get('size')}",
              f"- 阶段：{old.get('stage')}（开始 {old.get('started')}）", "",
              "## 今天做了什么", "", today, "",
              "## 试了什么 / 卡在哪", "", f"- 试：{old.get('tried') or '—'}", f"- 卡：{old.get('failed') or '—'}",
              f"- 卡点：{old.get('stuck') or '—'}", "",
              "## 反馈", "", feedback or "—", "",
              "## 下一步", "", next_step or "—", "",
              "## 心得", "", insight, ""]
        (out / f"{day}.md").write_text("\n".join(md), encoding="utf-8")
    return {"day": day, "work_id": wid, "title": title, "insight": insight, "feedback": feedback,
            "stuck": stuck, "next_step": next_step, "dry": dry}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default="")
    ap.add_argument("--session", default="")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--finish", default="", help="作品 id；配合 --stage 使用")
    ap.add_argument("--stage", default="完成")
    a = ap.parse_args()
    day = a.day or datetime.date.today().isoformat()
    sess = a.session or _owner_session()
    if a.finish:
        print(json.dumps(finish(sess, a.finish, a.stage, day), ensure_ascii=False))
    else:
        print(json.dumps(run(day, sess, a.dry, a.force), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
