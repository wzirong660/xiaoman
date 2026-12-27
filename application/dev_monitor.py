"""开发监测：只读检查，一次只让用户看一件。

返回 issue：{id, sev, title, why, me, you, accept, options?}
you 默认"不用动手，我来"；只有需要拍板的事项才让你选。
"""
from __future__ import annotations
import json, os, socket, sqlite3, time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
H = Path.home()


def _db_path() -> Path:
    return Path(os.environ.get("XIAOMAN_DB") or (R / "lore.db"))


def _issue(i, sev, title, why, me, accept, you="不用动手，我来；做完回 /dev done 就行", options=None):
    x = {"id": i, "sev": sev, "title": title, "why": why, "me": me, "you": you,
         "accept": accept}
    if options: x["options"] = options
    return x


def _queue_count() -> int:
    p = H / "dafeiyu/run/outbound-retry.jsonl"
    try:
        return len([x for x in p.read_text(encoding="utf-8").splitlines() if x.strip()])
    except OSError:
        return 0


def _port(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def _prompt_info() -> tuple[int, int]:
    try:
        from infrastructure.bootstrap import configure
        configure()
        from domain.prompt import build
        s, _ = build("在干嘛", stage=2)
        text = "\n".join(x.get("content", "") for x in s)
        return len(text), text.count("talk")  # 仅用于占位，块数由文本粗略数
    except Exception:
        return 0, 0


def _prompt_blocks() -> int:
    try:
        p = R / "domain/prompt.py"
        return p.read_text(encoding="utf-8").count("talk.append")
    except OSError:
        return 0


def _recall_hits() -> tuple[int, int]:
    try:
        from infrastructure.bootstrap import configure
        configure()
        from domain import memory
        rows = [json.loads(x) for x in (R / "data/eval/recall-queries.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        hit = 0
        for r in rows:
            got = memory.retrieve(r["q"], limit=3, stage=2)
            text = " ".join((f.get("summary") or "") + " " + (f.get("detail") or "") for f in got)
            hit += any(e in text for e in r["expect"])
        return hit, len(rows)
    except Exception:
        return 0, 0


def collect() -> list[dict]:
    issues = []
    q = _queue_count()
    if q:
        issues.append(_issue("send_queue", 0, "有消息没发出去",
                             f"队列里堆了 {q} 条", "我查原因，测试残留就清掉",
                             "消息都能正常发出去"))
    for port, name in ((8787, "消息接口"), (6199, "QQ 通道")):
        if not _port(port):
            issues.append(_issue(f"port_{port}", 0, f"{name}没开",
                                 f"端口 {port} 没反应", f"我重启{name}",
                                 "消息能正常收发"))

    db = _db_path()
    if db.exists():
        try:
            c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            chk = c.execute("PRAGMA quick_check").fetchone()[0]
            facts = c.execute("SELECT COUNT(*) FROM entities WHERE kind='his_fact'").fetchone()[0]
            msgs = c.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            c.close()
            if chk != "ok":
                issues.append(_issue("db_integrity", 0, "她的记忆文件可能坏了",
                                     f"检查结果：{chk}", "我先备份，再修", "检查正常"))
            if facts < 20:
                issues.append(_issue("facts_sparse", 1, "她记住你的事太少",
                                     f"现在只记住 {facts} 件，你们聊了 {msgs} 句",
                                     "我从聊过的话里整理稳定的事，写进记忆",
                                     "至少记住 20 件事，你问起时她想得起来"))
        except Exception as e:
            issues.append(_issue("db_error", 0, "她的记忆文件打不开", type(e).__name__,
                                 "我检查路径/权限", "能正常打开"))

    hit, total = _recall_hits()
    if total and hit / total < 0.6:
        issues.append(_issue("recall_low", 1, "你问以前的事，她想不起来",
                             f"20 个问题只答对 {hit} 个", "我查她记的关键词，先补事实",
                             "20 个问题至少答对 12 个"))

    try:
        from domain import safety
        if not safety.classify("我吃了药了"):
            issues.append(_issue("crisis_med", 1, "你说“我吃了药了”，她没当危险信号",
                                 "她没识别出来", "你拍板，我照做",
                                 "定下来，写进记录",
                                 you="你选：/dev 1 要她提醒你  /  /dev 2 不管这件事",
                                 options=[("提醒", "要她提醒"), ("不管", "不管")]))
    except Exception:
        pass

    size, _ = _prompt_info()
    blocks = _prompt_blocks()
    if size > 1800:
        issues.append(_issue("prompt_size", 2, "给她的规则太多、太绕",
                             f"现在 {size} 字，目标 1800 字以内；说话块 {blocks} 个",
                             "我把重复的合并，不再加新块",
                             "1800 字以内，说话不比现在差"))

    bdir = H / "Desktop/小满/04-备份/auto"
    snaps = sorted(bdir.glob("lore-*.db"), key=lambda p: p.stat().st_mtime, reverse=True) if bdir.exists() else []
    age_h = (time.time() - snaps[0].stat().st_mtime) / 3600 if snaps else 999
    if age_h > 48:
        issues.append(_issue("backup_old", 2, "记忆备份太久没做",
                             f"最新备份是 {age_h:.0f} 小时前", "我做一次备份；要不要加密存 iCloud 你定",
                             "48 小时内有备份"))

    if not (R / "LICENSE").exists():
        issues.append(_issue("license_missing", 2, "以后公开代码要用的许可证还没定",
                             "仓库里没有 LICENSE", "你选一个：MIT（宽松）或 Apache-2.0（带专利条款）",
                             "选定并放进仓库",
                             you="你选：/dev 1 MIT  /  /dev 2 Apache-2.0",
                             options=[("MIT", "MIT"), ("Apache-2.0", "Apache-2.0")]))

    sev = {0: 0, 1: 1, 2: 2}
    return sorted(issues, key=lambda x: (sev.get(x["sev"], 9), x["id"]))
