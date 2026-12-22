#!/usr/bin/env python3
"""QQ 链路看门狗（launchd 每分钟）：
1) NapCat/QQ 离线 → 通知、重启 NapCat、必要时提示扫码（qq-guard.json 防抖）；
2) NapCat 在线但 6199 没有 adapter↔QQ 的 ESTABLISHED → 观察 45s → 重启 adapter（60s 冷却，最多 2 次）→ 仍不行重启 NapCat（qq-link.json）。

只读 + 重启 adapter/NapCat，不动聊天数据/DB。
"""
from __future__ import annotations
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

H = Path.home()
D = H / "dafeiyu"
STATE = D / "run/qq-guard.json"
LINK_STATE = D / "run/qq-link.json"
LOG = D / "run/qq-guard.log"
RETRY_WINDOW = 1800          # 30 分钟内重启过就不再重启
LABEL = "gui/%d/com.xiaoman.napcat" % os.getuid()
ROOT = Path(__file__).resolve().parents[1]
ADAPTER_PORT = 6199
LINK_DOWN_SEC = 45           # WS 断了多久才动（60s 巡检，通常下一轮就够）
LINK_RESTART_COOLDOWN = 180  # 两次自动修复间隔
LINK_NAPCAT_AFTER = 2        # adapter 重启 2 次仍无 WS → 再重启 NapCat


def log(msg: str):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + " " + msg + "\n")
    except OSError:
        pass


def _token() -> str:
    return (D / "private/napcat-ws-token.txt").read_text(encoding="utf-8").strip()


def api(path: str) -> dict:
    req = urllib.request.Request("http://127.0.0.1:3001" + path,
                                 headers={"Authorization": "Bearer " + _token()})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode())


def online() -> bool | None:
    try:
        return bool((api("/get_status").get("data") or {}).get("online"))
    except Exception as exc:
        log("status failed " + type(exc).__name__)
        return None


def notify(msg: str, sound: str = "Ping"):
    subprocess.run(["/usr/bin/osascript", "-e",
                    f'display notification "{msg}" with title "小满 · QQ" sound name "{sound}"'],
                   check=False)


def _recent_kick(window: int = 180) -> bool:
    """NapCat 日志里最近有没有"被踢/离线"。get_status 有时还没更新，日志先说话。"""
    p = D / "run/napcat.log"
    try:
        lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()[-300:]
    except OSError:
        return False
    now = time.time()
    for ln in reversed(lines):
        if "KickedOffLine" not in ln and "账号状态变更为离线" not in ln:
            continue
        try:
            ts = time.mktime(time.strptime(time.strftime("%Y-") + ln[:14].lstrip(), "%Y-%m-%d %H:%M:%S"))
        except Exception:
            return True
        return now - ts <= window
    return False


def _load() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d: dict):
    try:
        STATE.write_text(json.dumps(d), encoding="utf-8")
    except OSError:
        pass


def kickstart():
    subprocess.run(["/bin/launchctl", "kickstart", "-k", LABEL], check=False)


def link_up() -> bool | None:
    """6199 上是否有 adapter↔QQ 的 ESTABLISHED 连接；查不了返回 None（不据此动服务）。"""
    try:
        r = subprocess.run(["/usr/sbin/lsof", "-nP", f"-iTCP:{ADAPTER_PORT}", "-sTCP:ESTABLISHED"],
                           capture_output=True, text=True, timeout=5)
    except Exception:
        return None
    if r.returncode not in (0, 1):      # lsof 1 = 没匹配；其他多为异常
        return None
    return bool(r.stdout.strip())


def _load_link() -> dict:
    try:
        return json.loads(LINK_STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_link(d: dict):
    try:
        LINK_STATE.parent.mkdir(parents=True, exist_ok=True)
        LINK_STATE.write_text(json.dumps(d or {}), encoding="utf-8")
    except OSError:
        pass


def link_decision(now: float, link_ok: bool | None, up: bool | None, state: dict,
                  down_sec: float = LINK_DOWN_SEC, cooldown: float = LINK_RESTART_COOLDOWN,
                  napcat_after: int = LINK_NAPCAT_AFTER):
    """纯决策：NapCat 在线但 6199 无 ESTABLISHED → 先观察→重启 adapter→仍不行重启 NapCat。

    返回 (action, new_state)；action ∈ clear/wait/observe/restart_adapter/restart_napcat。
    """
    st = dict(state or {})
    if up is not True or link_ok is True:
        return "clear", {}
    if link_ok is None:
        return "wait", st
    # 此刻：NapCat 在线，但 6199 没有已建立的 WS
    if not st.get("down_since"):
        st.update({"down_since": now, "last_restart": 0.0, "restarts": 0})
        return "observe", st
    if now - float(st.get("down_since") or now) < down_sec:
        return "wait", st
    if now - float(st.get("last_restart") or 0) < cooldown:
        return "wait", st
    if int(st.get("restarts") or 0) < int(napcat_after):
        st["last_restart"] = now
        st["restarts"] = int(st.get("restarts") or 0) + 1
        return "restart_adapter", st
    st["last_restart"] = now
    st["restarts"] = 0
    st["napcat_restarts"] = int(st.get("napcat_restarts") or 0) + 1
    return "restart_napcat", st


def restart_adapter() -> bool:
    """重启 adapter（6199）：qq_watch 只在端口掉时重拉；本函数处理“端口在、WS 死”的情况。"""
    r = subprocess.run(["/usr/sbin/lsof", "-tiTCP:6199", "-sTCP:LISTEN"], capture_output=True, text=True)
    for pid in (r.stdout or "").split():
        try:
            os.kill(int(pid), signal.SIGTERM)
        except Exception:
            pass
    time.sleep(1.5)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT)
    tok_file = D / "private/xiaoman-api-token.txt"
    try:
        env["XIAOMAN_API_TOKEN"] = tok_file.read_text(encoding="utf-8").strip()
    except OSError:
        pass
    logf = (D / "run/qq-adapter.log").open("a", encoding="utf-8")
    try:
        subprocess.Popen([sys.executable, "interfaces/qq_adapter.py", "--port", str(ADAPTER_PORT)],
                         cwd=str(ROOT), env=env, stdout=logf, stderr=subprocess.STDOUT,
                         start_new_session=True, close_fds=True)
    finally:
        logf.close()
    time.sleep(2.5)
    r2 = subprocess.run(["/usr/sbin/lsof", "-tiTCP:6199", "-sTCP:LISTEN"], capture_output=True, text=True)
    return bool((r2.stdout or "").strip())


def wait_online(seconds: int) -> bool:
    for _ in range(max(1, seconds // 5)):
        time.sleep(5)
        try:
            if online():
                return True
        except Exception:
            continue
    return False


def main() -> int:
    st = _load()
    now = time.time()
    up = online()
    kicked = _recent_kick()
    if up:
        if st.get("last_restart"):
            _save({})          # 恢复后清零，下次掉线还能自动重启
        action, lstate = link_decision(now, link_up(), True, _load_link())
        if action == "clear":
            if _load_link():
                log("WS link recovered")
                _save_link({})
            log("online" + (" (recently kicked, now back)" if kicked else ""))
            return 0
        _save_link(lstate)
        if action == "observe":
            log("online but WS 6199 has no established link -> observe")
            return 0
        if action == "wait":
            log("online but WS 6199 still no link (waiting/cooldown)")
            return 0
        if action == "restart_adapter":
            log("WS link down -> restart adapter (restarts=%s)" % lstate.get("restarts"))
            ok = restart_adapter()
            log("adapter restarted ok=%s" % ok)
            if not ok:
                notify("小满 QQ 链路断了，adapter 重启失败")
            return 0 if ok else 1
        if action == "restart_napcat":
            log("WS link still down after adapter restarts -> restart napcat")
            notify("小满 QQ 链路断了，正在重启 NapCat")
            kickstart()
            return 0
        log("online" + (" (recently kicked, now back)" if kicked else ""))
        return 0
    if kicked:
        log("kick detected in log")
    recent = now - float(st.get("last_restart") or 0) < RETRY_WINDOW
    if recent:
        log("offline, recently restarted; wait for qr")
        if now - float(st.get("last_notice") or 0) > RETRY_WINDOW:
            st["last_notice"] = now
            _save(st)
            notify("小满还是离线，需要扫码")
        return 1
    log("offline -> restart napcat")
    notify("小满掉线了，正在自动恢复")
    # 两次尝试：第一次等 150 秒（冷启动+快速登录 90–120 秒），失败再重启一次等 90 秒
    for attempt in (1, 2):
        kickstart()
        st["last_restart"] = time.time()
        _save(st)
        if wait_online(150 if attempt == 1 else 90):
            log(f"recovered (attempt {attempt})")
            notify("小满恢复了", "Glass")
            return 0
        log(f"attempt {attempt} failed")
    log("still offline -> need qr")
    notify("小满还是离线，需要扫码")
    st["last_notice"] = time.time()
    _save(st)
    subprocess.run(["/usr/bin/open", str(H / "Library/Application Support/QQ/NapCat/cache/qrcode.png")],
                   check=False)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
