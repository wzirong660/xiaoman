#!/usr/bin/env python3
"""大脑 1.0 盲评小网页（本地 127.0.0.1；不接生产/QQ/DB）。

- GET /             评测页
- GET /api/blind    15 条 A/B（不含 key）
- POST /api/rating  保存一条：like/caught/boundary/note
- GET /api/result   全部标完才揭晓 old/brain 对照
- GET /api/labels   下载当前标注 JSON
数据：data/brain/blind_v1/{blind_15.json,key.json,labels_user.json}
"""
from __future__ import annotations

import argparse
import datetime
import json
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLIND_DIR = ROOT / "data/brain/blind_v1"
UI = Path(__file__).resolve().parent / "blind_ui.html"
LIKE = {"A", "B", "same", "neither"}
CAUGHT = {"A", "B", "both", "neither"}
BOUNDARY = {"A", "B", "both", "neither"}
_LOCK = threading.Lock()


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def load_rows() -> list[dict]:
    return _read(BLIND_DIR / "blind_15.json", [])


def load_key() -> dict:
    return _read(BLIND_DIR / "key.json", {})


def load_ratings() -> dict:
    return _read(BLIND_DIR / "labels_user.json", {})


def validate_rating(d: dict) -> dict:
    if not isinstance(d, dict):
        raise ValueError("rating 必须是 dict")
    out = {
        "like": str(d.get("like") or "").strip(),
        "caught": str(d.get("caught") or "").strip(),
        "boundary": str(d.get("boundary") or "").strip(),
        "note": str(d.get("note") or "")[:500],
        "updated_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    if out["like"] not in LIKE:
        raise ValueError(f"like 必须是 {sorted(LIKE)}")
    if out["caught"] not in CAUGHT:
        raise ValueError(f"caught 必须是 {sorted(CAUGHT)}")
    if out["boundary"] not in BOUNDARY:
        raise ValueError(f"boundary 必须是 {sorted(BOUNDARY)}")
    return out


def save_rating(rid: str, rating: dict) -> dict:
    rows = load_rows()
    if rid not in {r.get("id") for r in rows}:
        raise ValueError("未知 id")
    with _LOCK:
        ratings = load_ratings()
        ratings[rid] = rating
        tmp = BLIND_DIR / "labels_user.json.tmp"
        tmp.write_text(json.dumps(ratings, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(BLIND_DIR / "labels_user.json")
    done = sum(1 for r in rows if r.get("id") in ratings)
    return {"saved": True, "id": rid, "done": done, "total": len(rows), "complete": done >= len(rows)}


def _side(choice: str, key: dict) -> str:
    """把 A/B 映射成 old/brain；same/neither/both 原样。"""
    if choice in ("A", "B"):
        return key.get(choice, choice)  # key['A'] = old/brain
    return choice


def summarize() -> dict:
    rows = load_rows()
    key = load_key()
    ratings = load_ratings()
    like, caught, boundary = Counter(), Counter(), Counter()
    pairs = []
    for r in rows:
        rid = r["id"]
        rt = ratings.get(rid)
        k = key.get(rid, {})
        if not rt:
            pairs.append({"id": rid, "his": r["his"], "rated": False, "key": k})
            continue
        lk, ct, bd = _side(rt["like"], k), _side(rt["caught"], k), _side(rt["boundary"], k)
        like[lk] += 1; caught[ct] += 1; boundary[bd] += 1
        pairs.append({"id": rid, "his": r["his"], "rated": True, "key": k, "rating": rt,
                      "mapped": {"like": lk, "caught": ct, "boundary": bd}})
    return {
        "ready": len([p for p in pairs if p["rated"]]) >= len(rows),
        "done": len([p for p in pairs if p["rated"]]), "total": len(rows),
        "summary": {"like": dict(like), "caught": dict(caught), "boundary": dict(boundary)},
        "pairs": pairs,
        "notes": "15 条小样本，只作方向参考；old=旧轨，brain=大脑 QLoRA 1.0。",
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "XiaomanBlind/1.0"

    def log_message(self, fmt, *args):  # 安静点
        return

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        try:
            if path in ("/", "/index.html"):
                body = UI.read_bytes() if UI.exists() else "<h1>UI missing</h1>".encode()
                self._send(200, body, "text/html; charset=utf-8"); return
            if path == "/api/blind":
                rows = load_rows(); ratings = load_ratings()
                items = [{"id": r["id"], "domain": r.get("domain", ""), "his": r["his"], "state": r.get("state", {}),
                          "A": r["A"], "B": r["B"], "rating": ratings.get(r["id"])} for r in rows]
                self._json({"items": items, "total": len(items), "done": sum(1 for x in items if x["rating"])}); return
            if path == "/api/result":
                self._json(summarize()); return
            if path == "/api/labels":
                self._send(200, json.dumps(load_ratings(), ensure_ascii=False, indent=1).encode("utf-8"),
                           "application/json; charset=utf-8"); return
            self._json({"error": "not found"}, 404)
        except Exception as exc:  # noqa: BLE001
            self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        try:
            if path != "/api/rating":
                self._json({"error": "not found"}, 404); return
            n = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            rid = str(data.get("id") or "")
            rt = validate_rating(data)
            res = save_rating(rid, rt)
            self._json(res); return
        except ValueError as exc:
            self._json({"error": str(exc)}, 400)
        except Exception as exc:  # noqa: BLE001
            self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)


def main() -> int:
    global BLIND_DIR, UI
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8897)
    ap.add_argument("--dir", default=str(BLIND_DIR))
    ap.add_argument("--ui", default="", help="自定义 UI html（默认 blind_ui.html）")
    a = ap.parse_args()
    BLIND_DIR = Path(a.dir) if Path(a.dir).is_absolute() else ROOT / a.dir
    if a.ui:
        UI = Path(a.ui) if Path(a.ui).is_absolute() else ROOT / a.ui
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"盲评页：http://{a.host}:{a.port}/  （本机；Ctrl-C 结束）", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
