#!/usr/bin/env python3
"""每天 09:40 通过小满 QQ 给主人发「今日简报」：我今天要干的活 + 你今天要干的活 + 要不要拍板。

来源：data/daily/briefs.json（与 docs/181 日课表对应）。只发这一条运维简报，不进入聊天/记忆。
幂等：同一天只发一次（--force 可强制重发）；QQ 发送失败重试 3 次、不写已发状态。
用法：python scripts/daily_briefing.py [--date YYYY-MM-DD] [--dry] [--force]
"""
from __future__ import annotations
import argparse, datetime, json, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "data/daily/briefs.json"
D = Path.home() / "dafeiyu"
STATE = D / "run/daily-brief-last.txt"
LOG = D / "run/daily-brief.log"
LEDGER = D / "run/daily-brief.jsonl"


def _log(msg: str):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S") + " " + msg + "\n")
    except OSError:
        pass


def plans() -> list[dict]:
    try:
        d = json.loads(PLAN.read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except Exception:
        return []


def entry_for(date: str, rows: list[dict] | None = None) -> dict | None:
    for r in (rows if rows is not None else plans()):
        if str(r.get("date")) == date:
            return r
    return None


def render(e: dict, date: str) -> str:
    mmdd = date[5:]
    day = int(e.get("day") or 0)
    lines = [f"小满 · 今日简报 {mmdd}（修复第 {day} 天）",
             f"我今天的活：{e.get('agent') or '按日课修 bug / 梳理'}",
             f"对你的影响：{e.get('impact') or '修完会更稳；今天不装新东西。'}",
             f"你今天要做的：{e.get('user') or '不用主动找小满；她来找你时想回就回。'}"]
    dec = str(e.get("decision") or "").strip()
    lines.append(("需要你拍板：" + dec) if dec else "需要你拍板：今天没有，你什么都不用做。")
    lines.append("备注：偶尔替她说话的 V4 先关着；不装新功能；哪句怪/状态不对，直接说。")
    return "\n".join(lines)


def _call(action: str, payload: dict, timeout: int = 30):
    tok = (D / "private" / "napcat-ws-token.txt").read_text(encoding="utf-8").strip()
    req = urllib.request.Request(f"http://127.0.0.1:3001/{action}", data=json.dumps(payload).encode(),
                                 method="POST", headers={"Content-Type": "application/json",
                                                          "Authorization": "Bearer " + tok})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def owner() -> int:
    return int((D / "private" / "owner-qq.txt").read_text(encoding="utf-8").strip())


def send(text: str, owner_id: int) -> tuple[bool, str]:
    r = _call("send_private_msg", {"user_id": owner_id, "message": text})
    ok = isinstance(r, dict) and r.get("status") == "ok"
    return ok, str((r or {}).get("status") if isinstance(r, dict) else r)[:80]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    date = a.date
    e = entry_for(date)
    if not e:
        _log(f"no_brief date={date}")
        return 0
    text = render(e, date)
    if a.dry:
        print(text); return 0
    try:
        last = STATE.read_text(encoding="utf-8").strip() if STATE.exists() else ""
    except OSError:
        last = ""
    if last == date and not a.force:
        _log(f"skip already_sent date={date}")
        return 0
    oid = owner()
    for attempt in range(1, 4):
        try:
            ok, st = send(text, oid)
        except Exception as exc:  # noqa: BLE001
            ok, st = False, f"{type(exc).__name__}: {exc}"
        if ok:
            try:
                STATE.parent.mkdir(parents=True, exist_ok=True)
                STATE.write_text(date + "\n", encoding="utf-8")
                with LEDGER.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"at": datetime.datetime.now().isoformat(timespec="seconds"), "date": date,
                                        "day": e.get("day"), "ok": True, "status": st}, ensure_ascii=False) + "\n")
            except OSError:
                pass
            _log(f"sent date={date} attempt={attempt}")
            return 0
        _log(f"send_failed date={date} attempt={attempt} status={st}")
        time.sleep(10)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
