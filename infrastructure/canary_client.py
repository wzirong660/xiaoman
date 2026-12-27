"""canary worker 的本机调用：只允许 127.0.0.1/localhost 的固定 /candidate，不走公网。"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request


def _post_local(url: str, payload: dict, path: str, timeout: float = 45.0) -> dict:
    p = urllib.parse.urlparse(str(url or ""))
    if p.scheme != "http" or p.hostname not in ("127.0.0.1", "localhost") or p.path != path:
        raise ValueError(f"worker url must be local {path}")
    data = json.dumps(payload, ensure_ascii=False).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def call_candidate(url: str, his: str, state: dict, context: list | None = None,
                   original_reply: str = "", timeout: float = 45.0) -> dict:
    payload = {"his": his, "state": state}
    if context:
        payload["context"] = context
    if original_reply:
        payload["original_reply"] = original_reply
    return _post_local(url, payload, "/candidate", timeout=timeout)


def call_control(url: str, payload: dict, timeout: float = 45.0) -> dict:
    return _post_local(url, payload, "/control", timeout=timeout)
