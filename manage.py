"""动态库小工具：看状态、改关系、加他的事实、管会话、主动开口。"""
import argparse, datetime, json, os, time
from pathlib import Path
from infrastructure.bootstrap import configure; configure()
from domain.memory import (build, get_state, set_state, add_his_fact, add_event,
                           recent_events, sessions, drop_session, his_facts, delete_his_fact, delete_event, forget_day,
                           archive_messages, owner_of, drop_owner_profile, merge_owner_profile,
                           dedupe_his_facts, open_threads, close_thread)

def _owner_session() -> str:
    """他的 QQ 会话：优先环境变量，其次 ~/dafeiyu/private/owner-qq.txt。"""
    qq = (os.environ.get("QQ_OWNER") or "").strip()
    if not qq:
        p = Path.home() / "dafeiyu/private/owner-qq.txt"
        try: qq = p.read_text(encoding="utf-8").strip()
        except OSError: qq = ""
    return f"qq_{qq}" if qq else "default"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", default="default")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show")
    p = sub.add_parser("stage"); p.add_argument("n")
    p = sub.add_parser("add-his"); p.add_argument("text"); p.add_argument("--trigger", action="append", default=[])
    sub.add_parser("his")
    p = sub.add_parser("del-his"); p.add_argument("id")
    p = sub.add_parser("set"); p.add_argument("key"); p.add_argument("value")
    p = sub.add_parser("event"); p.add_argument("summary"); p.add_argument("--kind", default="日常"); p.add_argument("--static", action="store_true"); p.add_argument("--source", default="他说"); p.add_argument("--impact", default="")
    sub.add_parser("events")
    p = sub.add_parser("del-event"); p.add_argument("id")
    p = sub.add_parser("forget-day"); p.add_argument("day")
    sub.add_parser("sessions")
    p = sub.add_parser("drop-session"); p.add_argument("id")
    p = sub.add_parser("drop-owner"); p.add_argument("--owner", default="")
    p = sub.add_parser("profile-merge"); p.add_argument("--owner", default="")
    p = sub.add_parser("archive"); p.add_argument("--keep", type=int, default=200)
    sub.add_parser("rebuild")
    sub.add_parser("dedupe-his")
    sub.add_parser("threads")
    p = sub.add_parser("close-thread"); p.add_argument("id")
    p = sub.add_parser("initiative-tick"); p.add_argument("--now", default="")
    p = sub.add_parser("initiative-text")
    a = ap.parse_args()
    s = a.session
    if a.cmd == "show": print(json.dumps(get_state(s), ensure_ascii=False, indent=1))
    elif a.cmd == "stage": set_state("relationship_stage", str(a.n), s); print("stage", a.n)
    elif a.cmd == "add-his": print("added", add_his_fact(a.text, a.trigger or [a.text.strip()], session_id=s))
    elif a.cmd == "his":
        print("owner", owner_of(s))
        for x in his_facts(s): print(x["id"], x["summary"], f"({x['source']})")
    elif a.cmd == "del-his": print("deleted" if delete_his_fact(a.id, s) else "not found")
    elif a.cmd == "set": set_state(a.key, a.value, s); print(a.key, "=", a.value)
    elif a.cmd == "dedupe-his": print("removed", dedupe_his_facts(s))
    elif a.cmd == "threads":
        for x in open_threads(s):
            print(f"{x['id']}  {x['kind']:<8} {x['text']}")
    elif a.cmd == "close-thread": print("closed" if close_thread(a.id, s) else "not found")
    elif a.cmd == "event":
        print("event", add_event(a.summary, a.kind, a.static, source=a.source, impact=a.impact, session_id=s))
    elif a.cmd == "events":
        for x in recent_events(20, session_id=s): print(x["at"], x["kind"], x["summary"])
    elif a.cmd == "del-event": delete_event(a.id); print("deleted", a.id)
    elif a.cmd == "forget-day": print(json.dumps(forget_day(s, a.day), ensure_ascii=False))
    elif a.cmd == "sessions":
        for x in sessions():
            print(f"{x['session_id']:<28} stage {x['stage']}  {x['messages']} 条  最后 {time.strftime('%Y-%m-%d %H:%M', time.localtime(x['updated']))}")
    elif a.cmd == "drop-session":
        # 只清这个会话的对话与状态；他的人物资料归 owner，跨会话共享，不会被带走
        drop_session(a.id); print("dropped", a.id, "（他的资料保留，要删用 drop-owner）")
    elif a.cmd == "drop-owner":
        n = drop_owner_profile(a.owner); print("dropped his facts:", n, "owner =", a.owner or owner_of(s))
    elif a.cmd == "profile-merge":
        n = merge_owner_profile(a.owner); print("adopted his facts:", n, "owner =", a.owner or owner_of(s))
    elif a.cmd == "archive":
        print(json.dumps(archive_messages(s, a.keep), ensure_ascii=False))
    elif a.cmd == "rebuild": build(); print("rebuild")
    elif a.cmd in ("initiative-tick", "initiative-text"):
        from domain.initiative import plan, plan_bedtime
        sid = a.session if a.session != "default" else _owner_session()
        if a.cmd == "initiative-tick":
            now = datetime.datetime.fromisoformat(a.now) if getattr(a, "now", "") else None
            r = plan(sid, now=now)
            if not r.get("id"):
                b = plan_bedtime(sid, now=now)
                if b.get("id"):
                    r = b
            print(json.dumps(r, ensure_ascii=False))
        else:
            from application.turn_service import initiative_text
            print(json.dumps({"session_id": sid, "text": initiative_text(sid)}, ensure_ascii=False))
