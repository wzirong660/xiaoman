#!/usr/bin/env python3
"""V4 canary worker：独立进程，给真实消息离线生成 2.2g 候选（不写 DB、不发 QQ）。

API 在选中消息时 POST /candidate {his, state}；返回 {ok, reply, decision, memories}。
旧轨仍是唯一正式回复/记忆来源；worker 只负责“V4 会怎么回”。
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brain import life_memory as lm  # noqa: E402
from brain import loop_controller as lc  # noqa: E402
from brain import run_brain_v2 as rb  # noqa: E402
from brain.weights import load_profile  # noqa: E402

LOCK = threading.Lock()
MODEL = TOK = PROFILE = None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if self.path == "/health":
            return self._send(200, {"ok": True, "model": "2.2d", "worker": "canary", "control": True})
        self._send(404, {"error": "not_found"})

    def do_POST(self):
        if self.path == "/control":
            try:
                n = int(self.headers.get("Content-Length", "0")); body = json.loads(self.rfile.read(n) or b"{}")
            except Exception as e:
                return self._send(400, {"ok": False, "error": f"bad_json: {e}"})
            if not isinstance(body, dict) or not str(body.get("his") or "").strip():
                return self._send(400, {"ok": False, "error": "missing_his"})
            try:
                with LOCK:
                    r = lc.generate_control(MODEL, TOK, body)
                return self._send(200, {"ok": bool(r.get("ok")), "control": r.get("control"),
                                        "error": r.get("error", ""), "raw": (r.get("raw") or "")[:400]})
            except Exception as e:  # noqa: BLE001
                return self._send(500, {"ok": False, "error": f"{type(e).__name__}: {e}"})
        if self.path != "/candidate":
            return self._send(404, {"error": "not_found"})
        try:
            n = int(self.headers.get("Content-Length", "0")); body = json.loads(self.rfile.read(n) or b"{}")
        except Exception as e:
            return self._send(400, {"ok": False, "error": f"bad_json: {e}"})
        his = str(body.get("his") or "")
        state = body.get("state") or {}
        ctx = body.get("context") or []
        original_reply = str(body.get("original_reply") or "")[:300]
        if not his.strip() or not isinstance(state, dict):
            return self._send(400, {"ok": False, "error": "missing_his_or_state"})
        if not isinstance(ctx, list):
            ctx = []
        ctx = [{"role": str(x.get("role")), "content": str(x.get("content"))[:300]} for x in ctx
               if isinstance(x, dict) and x.get("role") in ("user", "assistant") and x.get("content")][-6:]
        try:
            with LOCK:
                mems = lm.recall(his, k=2)
                r = rb.final_reply(MODEL, TOK, {"his": his, "context": ctx, "original_reply": original_reply}, state, PROFILE, memories=mems)
            return self._send(200, {"ok": bool(r.get("ok")), "reply": r.get("reply", ""), "decision": r.get("decision"),
                                    "memories": [{"id": m.get("id"), "title": m.get("title")} for m in mems]})
        except Exception as e:  # noqa: BLE001
            return self._send(500, {"ok": False, "error": f"{type(e).__name__}: {e}"})


def main() -> int:
    global MODEL, TOK, PROFILE
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=8890); a = ap.parse_args()
    MODEL, TOK = rb.load_brain(None, str(ROOT / "data/brain/fullft_runs/qlora-2.2d-brain-80")); PROFILE = load_profile()
    print(f"canary worker on 127.0.0.1:{a.port} (2.2d brain; no DB/QQ writes)", flush=True)
    HTTPServer(("127.0.0.1", a.port), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
