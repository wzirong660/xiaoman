#!/usr/bin/env python3
"""全链路监管：服务/数据分类/测试污染/仓库与 GitHub/定时/备份 一页体检。

只读（除写一份 logs/supervise/ 报告）；不发 QQ、不改生产数据、不调模型。
用法：python scripts/supervise.py [--json] [--no-github]
退出码：0=无严重问题（可有警告）；1=有严重项（服务/DB/污染/公开仓库泄漏/未同步）。
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = Path.home()
OUT = ROOT / "logs/supervise"
OPEN = ROOT.parent / "开源版"
TEST_MARKERS = (
    "qq_1234567890", "pending-live", "http-task", "qq_comfort", "qq_half", "qq_img", "qq_dec",
    "qq_cool_2", "qq_as", "qq_plan", "qq_regate", "s-night", "qq_creative_test", "test-session",
)
MARKER_RE = re.compile("|".join(re.escape(x) for x in TEST_MARKERS))
SKIP_DIRS = {"logs/supervise", "logs/quarantine", "data/brain", "data/human-chat", "data/voice", "data/v4_corpus", "data/eval", "data/legacy-sandbox"}


def _run(cmd: list[str], timeout: int = 20) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except Exception as e:  # noqa: BLE001
        return 1, "", f"{type(e).__name__}: {e}"


def _iter_text_files():
    for base in ("logs", "data", "traces"):
        b = ROOT / base
        if not b.exists():
            continue
        for r, ds, fs in os.walk(b):
            rel = Path(r).relative_to(ROOT).as_posix()
            if any(rel == s or rel.startswith(s + "/") for s in SKIP_DIRS):
                ds[:] = []
                continue
            for f in fs:
                p = Path(r) / f
                if p.suffix.lower() in (".db", ".png", ".jpg", ".jpeg", ".zip", ".bin", ".pdf", ".pt", ".safetensors"):
                    continue
                try:
                    if p.stat().st_size > 2_500_000:
                        continue
                    yield p
                except OSError:
                    pass


def scan_test_markers() -> list[str]:
    """生产 logs/data/traces 里出现测试 session/标记 = 污染（返回样例）。"""
    hits = []
    for p in _iter_text_files():
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        m = MARKER_RE.search(txt)
        if m:
            hits.append(f"{p.relative_to(ROOT)}:{m.group(0)}")
    return hits


def db_sessions() -> dict:
    db = ROOT / "lore.db"
    if not db.exists():
        return {"ok": False, "error": "lore.db 不存在"}
    try:
        import sqlite3
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        sessions = {}
        for table in ("messages", "events", "tasks"):
            try:
                rows = c.execute(f"SELECT session_id, COUNT(*) FROM {table} GROUP BY session_id").fetchall()
                sessions[table] = {str(k): int(v) for k, v in rows}
            except Exception:
                pass
        pending = 0
        try:
            pending = int(c.execute("SELECT COUNT(*) FROM tasks WHERE status='pending'").fetchone()[0])
        except Exception:
            pass
        c.close()
        bad = [f"{t}:{s}" for t, d in sessions.items() for s in d if MARKER_RE.search(str(s))]
        return {"ok": not bad, "bad": bad, "pending": pending, "sessions": sessions}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": type(e).__name__ + ": " + str(e)[:80]}


def public_leaks() -> list[str]:
    """公开仓库里不允许出现的运行产物/真实数据文件。"""
    if not OPEN.exists():
        return ["开源版目录不存在"]
    rc, out, _ = _run(["git", "-C", str(OPEN), "ls-files"])
    bad = []
    for f in out.splitlines():
        if f in ("data/rsi/outbound-audit.md", "logs/eval/judge-baseline.json"):
            if f == "data/rsi/outbound-audit.md":
                bad.append(f)
            continue
        if f.startswith("logs/") or f.endswith((".db", ".sqlite", ".db-wal", ".db-shm")) or f.startswith("data/private/") or f.startswith("data/human-chat/"):
            bad.append(f)
    return bad


def github_sync_state(no_github: bool) -> dict:
    if no_github:
        return {"skipped": True}
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import github_sync as gs
    except Exception as e:  # noqa: BLE001
        return {"error": "import:" + type(e).__name__}
    out = {}
    for repo, root in (("xiaoman", OPEN), ("xiaoman-private", ROOT)):
        try:
            out[repo] = gs.compare(repo, root)
        except Exception as e:  # noqa: BLE001
            out[repo] = {"error": type(e).__name__ + ": " + str(e)[:120]}
    return out


def schedules() -> dict:
    p = HOME / ".dsh/storages/schedule.json"
    if not p.exists():
        return {"ok": False, "titles": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {"ok": False, "titles": []}
    titles = []

    def walk(o):
        if isinstance(o, dict):
            if "id" in o and "prompt" in o and str(o.get("id", "")).startswith("schedule-"):
                titles.append(str(o.get("title") or ""))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(data)
    # 项目槽位：开发期是“小满减债日课”，搁置期是“小满搁置期稳定性巡检”（2026-12-24 起）
    project_ok = any(("小满减债日课" in t) or ("搁置期稳定性巡检" in t) for t in titles)
    need = ("整理当天的记录", "发当天的英文精读", "Bcity 每周清理")
    missing = [n for n in need if not any(n in t for t in titles)]
    if not project_ok:
        missing.insert(0, "小满开发/稳定性巡检")
    return {"ok": not missing, "missing": missing, "titles": sorted(set(titles))}


def backup_state() -> dict:
    bdir = ROOT.parent / "04-备份/auto"
    snaps = sorted(bdir.glob("lore-*.db"), key=lambda p: p.stat().st_mtime, reverse=True) if bdir.exists() else []
    age_h = (time.time() - snaps[0].stat().st_mtime) / 3600 if snaps else 999
    return {"latest": snaps[0].name if snaps else "none", "age_h": round(age_h, 1), "ok": age_h < 48}


def sizes() -> dict:
    out = {}
    for name, p in (("logs", ROOT / "logs"), ("data", ROOT / "data"), ("traces", ROOT / "traces"),
                    ("lore.db", ROOT / "lore.db"), ("dafeiyu", HOME / "dafeiyu"),
                    ("quarantine", HOME / "dafeiyu/quarantine"), ("backup", ROOT.parent / "04-备份")):
        try:
            out[name] = subprocess.run(["du", "-sh", str(p)], capture_output=True, text=True, timeout=15).stdout.split()[0]
        except Exception:
            out[name] = "?"
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-github", action="store_true")
    a = ap.parse_args(argv)
    checks = []

    def add(name, ok, detail, severe=True):
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail), "severe": bool(severe)})

    # 1 轨道体检（复用 rail_doctor）
    rc, out, err = _run([sys.executable, str(ROOT / "scripts/rail_doctor.py"), "--json"], timeout=40)
    try:
        rail = json.loads(out)
        rail_fail = [c["name"] for c in rail.get("checks", []) if not c.get("ok")]
        add("轨道体检(rail_doctor)", rail.get("ok", False), "失败: " + ", ".join(rail_fail) if rail_fail else "服务/DB/队列/备份正常")
    except Exception:
        add("轨道体检(rail_doctor)", False, (err or out or "无法解析")[:160])
    # worker 8890
    rc2, out2, _ = _run(["curl", "-s", "-m", "5", "http://127.0.0.1:8890/health"])
    try:
        w = json.loads(out2)
        add("V4 worker 8890", bool(w.get("ok")), f"model={w.get('model')} control={w.get('control')}")
    except Exception:
        add("V4 worker 8890", False, "health 不可用", severe=False)
    # 2 canary / 边界
    try:
        cfg = json.loads((ROOT / "data/canary/config.json").read_text(encoding="utf-8"))
        add("canary 暂停", cfg.get("enabled") is False, f"enabled={cfg.get('enabled')} rate={cfg.get('rate')} max/day={cfg.get('max_per_day')}")
    except Exception as e:  # noqa: BLE001
        add("canary 暂停", False, "配置读取失败:" + type(e).__name__, severe=False)
    # 3 测试污染
    hits = scan_test_markers()
    add("生产日志无测试污染", not hits, "0 命中" if not hits else f"{len(hits)} 命中: " + ", ".join(hits[:6]))
    dbs = db_sessions()
    add("DB 无测试 session", dbs.get("ok", False), dbs.get("bad") or dbs.get("error") or f"pending={dbs.get('pending')}")
    # 4 公开仓库泄漏
    leaks = public_leaks()
    add("公开仓库无运行产物/真实数据", not leaks, "干净" if not leaks else "泄漏: " + ", ".join(leaks[:8]))
    rc3, out3, _ = _run([sys.executable, str(ROOT / "scripts/check_pii.py")], timeout=60)
    add("PII/密钥扫描", rc3 == 0, (out3.strip().splitlines()[-1] if out3.strip() else "失败")[:120])
    # 5 本地仓库干净
    dirty = []
    for name, root in (("private", ROOT), ("open", OPEN)):
        rc4, o4, _ = _run(["git", "-C", str(root), "status", "--porcelain"], timeout=20)
        if o4.strip():
            dirty.append(f"{name}:{len(o4.splitlines())}")
    add("本地仓库干净", not dirty, "clean" if not dirty else "未提交: " + ", ".join(dirty), severe=False)
    # 6 GitHub 内容同步
    g = github_sync_state(a.no_github)
    if g.get("skipped"):
        add("GitHub 内容同步", True, "跳过（--no-github）", severe=False)
    else:
        bad_repos = []
        for repo, state in g.items():
            if state.get("error"):
                bad_repos.append(f"{repo}:{state['error'][:60]}")
            elif not state.get("content_synced"):
                bad_repos.append(f"{repo}:改{len(state.get('changed', []))}/增{len(state.get('added', []))}/删{len(state.get('removed', []))}")
        add("GitHub 内容同步", not bad_repos, "内容一致（历史分叉仅提示）" if not bad_repos else "未同步: " + "; ".join(bad_repos), severe=False)
        hist = [r for r, s in g.items() if not s.get("error") and not s.get("history_synced")]
        if hist:
            add("GitHub git 历史一致", False, "分叉: " + ", ".join(hist) + "（内容已同步；待网络恢复后 fetch/rebase）", severe=False)
    # 7 定时/备份
    sch = schedules()
    add("关键定时任务", sch.get("ok", False), "缺: " + ", ".join(sch.get("missing", [])) if sch.get("missing") else f"{len(sch.get('titles', []))} 个")
    bk = backup_state()
    add("DB 备份新鲜度", bk.get("ok", False), f"latest={bk.get('latest')} age={bk.get('age_h')}h")
    # 8 隔离/分类
    sz = sizes()
    add("数据体量", True, ", ".join(f"{k}={v}" for k, v in sz.items()), severe=False)
    iso = ROOT / "tests/test_output_isolation.py"
    add("测试输出隔离用例", iso.exists(), "存在" if iso.exists() else "缺失")
    # 输出
    severe_fail = [c for c in checks if not c["ok"] and c.get("severe")]
    ok = not severe_fail
    OUT.mkdir(parents=True, exist_ok=True)
    now = datetime.datetime.now().isoformat(timespec="seconds")
    rec = {"at": now, "ok": ok, "checks": checks, "sizes": sz, "github": g if not a.no_github else {"skipped": True}}
    (OUT / f"supervise-{datetime.date.today().isoformat()}.json").write_text(
        json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    md = [f"# 全链路监管 {now}", "", f"结论：{'✅ 通过' if ok else '❌ 有严重项'}", ""]
    for c in checks:
        md.append(f"- {'✅' if c['ok'] else '❌'} **{c['name']}**：{c['detail']}")
    (OUT / f"supervise-{datetime.date.today().isoformat()}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    if a.json:
        print(json.dumps(rec, ensure_ascii=False, indent=1))
    else:
        for c in checks:
            print(("✅" if c["ok"] else "❌"), c["name"], "·", c["detail"])
        print(f"\n监管结论：{'通过' if ok else '有严重项'}；报告 {OUT}/supervise-{datetime.date.today().isoformat()}.md")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
