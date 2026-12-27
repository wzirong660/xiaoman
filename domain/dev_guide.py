"""QQ 开发引导：一次只说一件事，做完再说下一件。

不是小满，是开发协助。命令：
  /dev              现在这件事（没有就显示五步计划）
  /dev done         这件事做完了，报下一件
  /dev skip         先跳过这件，看下一件
  /dev steps        看五步计划和进度
  /dev accept       看 v3.1.1 验收
  /dev daily        今日这件事（睡后自动发这条）
  /dev 1 / 2        遇到要拍板的事：选项 1 / 选项 2
"""
from __future__ import annotations
import json, os, time
from pathlib import Path

STEPS = [
    {"id": 1, "title": "消息收发稳定，连续看 7 天",
     "todo": "每天看一眼：有没有消息没发出去、有没有漏回"},
    {"id": 2, "title": "把你说过的事记进她的记忆",
     "todo": "从聊过的话里整理稳定的事，写进记忆"},
    {"id": 3, "title": "把给她的规则精简",
     "todo": "规则太多会让她说话变怪，合并重复的"},
    {"id": 4, "title": "检查她有没有瞎编",
     "todo": "回你之前查：有没有编你没说过的事、替你说话"},
    {"id": 5, "title": "你拍板两件事",
     "todo": "吃了药算不算危险信号；记忆要不要加密存 iCloud"},
]
ACCEPT = {
    "记住你的事": "20 个问题全对；乱问 5 个也不乱猜",
    "测试": "全部通过",
    "收发稳定": "0/7 天（要连续看）",
    "说话自然": "还没精简（规则 2489 字）",
    "备份": "还没加密备份（等你拍板）",
}
TAG = "[开发] "
SEV = {0: "重要", 1: "要处理", 2: "可以缓"}


def _dir() -> Path:
    return Path(os.environ.get("XIAOMAN_DEV_DIR") or (Path.home() / "dafeiyu/dev"))


def _state_path() -> Path:
    return _dir() / "state.json"


def _load() -> dict:
    p = _state_path()
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    d.setdefault("backlog", [])
    d.setdefault("done_issues", [])
    d.setdefault("skipped_issues", [])
    d.setdefault("decisions", {})
    d.setdefault("done_steps", [])
    d.setdefault("current_step", 1)
    d.setdefault("rail_days", [])
    d.setdefault("last_dev_day", "")
    return d


def _save(d: dict):
    p = _state_path(); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _log(message: str, reply: str):
    try:
        d = _dir() / "golden"; d.mkdir(parents=True, exist_ok=True)
        with (d / (time.strftime("%Y-%m-%d") + ".jsonl")).open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.time(), "command": message, "reply": reply,
                                "role": "dev"}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _sync(d: dict, issues: list[dict]) -> list[dict]:
    """把最新监测结果并进待办：老顺序不乱，新问题排后面；已处理/已跳过不再回来。"""
    skipped = set(d.get("skipped_issues") or [])
    done = set(d.get("done_issues") or [])
    fresh = {x["id"]: x for x in issues if x["id"] not in skipped and x["id"] not in done}
    old = [x for x in d.get("backlog") or [] if x["id"] in fresh]
    seen = {x["id"] for x in old}
    d["backlog"] = [fresh[x["id"]] for x in old] + [x for x in issues if x["id"] in fresh and x["id"] not in seen]
    _save(d)
    return d["backlog"]


def _current(d: dict) -> dict | None:
    return (d.get("backlog") or [None])[0]


def _progress(d: dict) -> str:
    n = len(d.get("done_steps") or [])
    left = len(d.get("backlog") or [])
    s = f"第一阶段 收尾 · 五步里完成 {n}/5"
    if left:
        s += f" · 还有 {left} 件要处理"
    return s


def _card(issue: dict, idx: int, total: int, when: str = "现在这件事") -> str:
    lines = [f"{TAG}{when}（第 {idx}/{total} 件 · {SEV.get(issue['sev'], '要处理')}）",
             f"【{issue['title']}】",
             f"为什么：{issue['why']}",
             f"我做什么：{issue['me']}",
             f"你要做什么：{issue['you']}",
             f"验收：{issue['accept']}"]
    if issue.get("options"):
        opts = " / ".join(f"/dev {i+1} {x[1]}" for i, x in enumerate(issue["options"]))
        lines.append(f"回：{opts}")
    else:
        lines.append("回 /dev done 完成；不想做这条回 /dev skip。")
    return "\n".join(lines)


def _steps_text(d: dict) -> str:
    lines = [f"{TAG}五步计划（{_progress(d)}）"]
    for s in STEPS:
        mark = "✅" if s["id"] in d["done_steps"] else ("▶" if s["id"] == d["current_step"] else "·")
        lines.append(f"{mark} {s['id']}. {s['title']}")
    lines += ["", "回 /dev 看当前这件事；/dev accept 看验收。"]
    return "\n".join(lines)


def _no_issue_text(d: dict) -> str:
    return (f"{TAG}现在没有要修的问题。\n{_progress(d)}\n\n"
            + "\n".join(f"{s['id']}. {s['title']}" for s in STEPS)
            + "\n\n回 /dev steps 看进度；/dev 1 切到第 1 步。")


def daily(issues: list[dict] | None = None) -> str:
    """每天一条的开发引导卡（dev_after_sleep 用）；不写状态、不发消息，交给 task 链。"""
    d = _load()
    _sync(d, issues or [])
    cur = _current(d)
    total = len(d.get("backlog") or [])
    return _card(cur, 1, total, when="今天这件事") if cur else _no_issue_text(d)


def handle(message: str, issues: list[dict] | None = None) -> str:
    text = (message or "").strip()
    cmd = text[4:].strip() if text.startswith("/dev") else text.strip()
    d = _load()
    _sync(d, issues or [])
    cur = _current(d)
    total = len(d.get("backlog") or [])

    if cmd in ("", "status"):
        reply = _card(cur, 1, total) if cur else _no_issue_text(d)
    elif cmd == "daily":
        reply = _card(cur, 1, total, when="今天这件事") if cur else _no_issue_text(d)
    elif cmd == "steps":
        reply = _steps_text(d)
    elif cmd == "accept":
        lines = [f"{TAG}v3.1.1 验收", f"{_progress(d)}", ""]
        for k, v in ACCEPT.items(): lines.append(f"- {k}：{v}")
        lines += ["", "都达标后，打 v3.1.1 标签，进第二阶段（复测）。"]
        reply = "\n".join(lines)
    elif cmd == "done":
        if cur:
            d["done_issues"] = list(set(d.get("done_issues") or []) | {cur["id"]})
            d["backlog"] = [x for x in d["backlog"] if x["id"] != cur["id"]]
            _save(d)
            nxt = _current(d)
            if nxt:
                reply = f"{TAG}这件过了。\n\n" + _card(nxt, 1, len(d["backlog"]))
            else:
                reply = f"{TAG}这几件都过了。\n" + _no_issue_text(d)
        else:
            reply = _complete_step(d)
    elif cmd == "skip":
        if cur:
            d["skipped_issues"] = list(set(d.get("skipped_issues") or []) | {cur["id"]})
            d["backlog"] = [x for x in d["backlog"] if x["id"] != cur["id"]]
            _save(d)
            nxt = _current(d)
            reply = (_card(nxt, 1, len(d["backlog"])) if nxt else _no_issue_text(d))
        else:
            reply = TAG + "现在没有可跳过的事项。"
    elif cmd.isdigit() and cur and cur.get("options"):
        n = int(cmd)
        if 1 <= n <= len(cur["options"]):
            val = cur["options"][n - 1][0]
            d["decisions"][cur["id"]] = val
            d["done_issues"] = list(set(d.get("done_issues") or []) | {cur["id"]})
            d["backlog"] = [x for x in d["backlog"] if x["id"] != cur["id"]]
            _save(d)
            nxt = _current(d)
            reply = (f"{TAG}记下了：{cur['options'][n-1][1]}。\n\n"
                     + (_card(nxt, 1, len(d["backlog"])) if nxt else _no_issue_text(d)))
        else:
            reply = TAG + "这个选项没有，按上面提示回。"
    elif cmd.isdigit() and 1 <= int(cmd) <= 5:
        d["current_step"] = int(cmd); _save(d)
        s = next(x for x in STEPS if x["id"] == int(cmd))
        reply = f"{TAG}第 {s['id']} 步：{s['title']}\n你要做：{s['todo']}"
    else:
        reply = f"{TAG}这个命令没看懂。发 /dev 看现在这件事。"
    _log(text, reply)
    return reply


def _complete_step(d: dict) -> str:
    sid = d["current_step"]
    if sid == 1:
        day = time.strftime("%Y-%m-%d")
        days = d.setdefault("rail_days", [])
        if day not in days:
            days.append(day); _save(d)
        if len(days) < 7:
            return f"{TAG}第 {len(days)}/7 天记下了，还差 {7-len(days)} 天；明天再回 /dev done。"
    if sid in d["done_steps"]:
        return TAG + "这一步已经完成了。"
    d["done_steps"].append(sid)
    left = [x for x in STEPS if x["id"] not in d["done_steps"]]
    if left:
        d["current_step"] = left[0]["id"]; _save(d)
        return f"{TAG}完成第 {sid} 步。\n下一步：{left[0]['id']}. {left[0]['title']}\n回 /dev 看。"
    _save(d)
    return f"{TAG}五步都完成了，发 /dev accept 看验收。"
