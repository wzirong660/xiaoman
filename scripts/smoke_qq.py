#!/usr/bin/env python3
"""QQ 通道冒烟：不打扰真实聊天，只验证"路是通的"。

检查四件事：
  1. 小满 API（默认 8787，lore.db）还活着
  2. NapCat 登录着（OneBot HTTP 3001 /get_login_info）
  3. adapter 的 6199 上确实有一条从 QQ 连过来的 WS
  4. 对话链路能跑（打到 **测试栈 8788**，用 lore_test.db，不写正式库）

任一项失败退 1。需要 ~/dafeiyu/private 里的
xiaoman-api-token.txt / napcat-ws-token.txt。
"""
from __future__ import annotations
import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

H = Path.home()
PRIV = H / "dafeiyu/private"


def _tok(name: str) -> str:
    p = PRIV / name
    return p.read_text(encoding="utf-8").strip() if p.exists() else ""


def http(url: str, token: str = "", body: dict | None = None, timeout: float = 8.0):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def established_on(port: int) -> int:
    """数一下这个端口上 ESTABLISHED 的连接（macOS lsof）。"""
    try:
        out = subprocess.run(["/usr/sbin/lsof", "-nP", f"-iTCP:{port}"],
                             capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return 0
    return sum(1 for line in out.splitlines() if "ESTABLISHED" in line)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8787")
    ap.add_argument("--test-api", default="http://127.0.0.1:8788")
    ap.add_argument("--onebot", default="http://127.0.0.1:3001")
    ap.add_argument("--adapter-port", type=int, default=6199)
    a = ap.parse_args()

    api_tok = _tok("xiaoman-api-token.txt")
    ob_tok = _tok("napcat-ws-token.txt")
    fails: list[str] = []

    def ok(name: str, detail: str = ""):
        print(f"  ✅ {name}" + (f"  {detail}" if detail else ""))

    def bad(name: str, detail: str):
        print(f"  ❌ {name}  {detail}")
        fails.append(name)

    print("QQ 通道冒烟")
    # 0 版本配对（NapCat 按 QQ build 写死，对不上会静默掉线）
    try:
        v = subprocess.run([sys.executable, str(Path(__file__).resolve().with_name("check_qq_version.py"))],
                           capture_output=True, text=True, timeout=15)
        if v.returncode == 0:
            ok("版本配对", (v.stdout.strip().splitlines() or [""])[-1].strip())
        else:
            bad("版本配对", ((v.stdout or "") + (v.stderr or "")).strip()[:160])
    except Exception as e:
        bad("版本配对", f"{type(e).__name__}: {e}")

    # 1 API
    try:
        h = http(f"{a.api}/api/health", api_tok, timeout=4)
        (ok if h.get("ok") else bad)("API 8787", json.dumps(h))
    except Exception as e:
        bad("API 8787", f"{type(e).__name__}: {e}")

    # 2 NapCat 登录态
    try:
        info = http(f"{a.onebot}/get_login_info", ob_tok, timeout=4)
        d = info.get("data") or {}
        if info.get("status") == "ok" and d.get("user_id"):
            ok("NapCat 已登录", f"uin={d.get('user_id')} nick={d.get('nickname')}")
        else:
            bad("NapCat 已登录", json.dumps(info, ensure_ascii=False)[:160])
    except Exception as e:
        bad("NapCat 已登录", f"{type(e).__name__}: {e}")

    # 3 adapter <-> QQ 的 WS
    n = established_on(a.adapter_port)
    (ok if n >= 2 else bad)("adapter WS", f"{a.adapter_port} ESTABLISHED={n}")

    # 4 对话链路（测试栈，不写正式库）
    sid = f"smoke-{int(time.time())}"
    try:
        r = http(f"{a.test_api}/api/chat", api_tok,
                 {"message": "冒烟测试，回一个字就行", "session_id": sid,
                  "request_id": f"smoke-{sid}"}, timeout=60)
        if r.get("reply") and not r.get("model_error"):
            ok("对话链路", f"{r.get('model')} → {r.get('reply')!r}")
        else:
            bad("对话链路", json.dumps({k: r.get(k) for k in ("reply", "model_error")},
                                    ensure_ascii=False)[:160])
    except Exception as e:
        bad("对话链路", f"{type(e).__name__}: {e}")
    finally:
        # 冒烟会话不留在测试库里
        try:
            subprocess.run([sys.executable, "manage.py", "drop-session", sid],
                           cwd=Path(__file__).resolve().parents[1],
                           capture_output=True, timeout=15)
        except Exception:
            pass

    print()
    if fails:
        print("冒烟失败：" + "、".join(fails))
        return 1
    print("冒烟通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
