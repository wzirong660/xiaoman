"""HTTP 接口：本机起一个临时端口，模型调用打桩。"""
import json, os, re, subprocess, sys, tempfile, threading, unittest, urllib.request, urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from _tmpdb import TempDbMixin
import domain.memory as memory
import interfaces.http_api as api

OK_GATE = {"blocked": False, "safety": "", "guard": []}
ENV_KNOBS = ("XIAOMAN_RATE_LIMIT", "XIAOMAN_DIRECT_SESSIONS")


def _fake_reply(his, history=None, provider="deepseek-pro", plain=False, profile=None, subtle=False,
                trace=True, session_id="default", request_id="", direct=False, image=None, image_hint=None,
                expression_mode=""):
    # review 现在是 dict，并且带 reviewed / gate 两个新键
    return {"reply": "咋了", "stage": {"age": 21}, "mode": "daily", "model": provider,
            "requested_model": provider, "session_id": session_id, "request_id": request_id or None,
            "facts": [], "review": {"pass": True, "issues": [], "rewrite": "", "failed": False,
                                    "reviewed": True, "gate": OK_GATE},
            "review_fallback": False, "guard": [], "truncated": False, "model_error": "",
            "relation": {"stage": 0, "messages": 1}}


def _post(port, body, headers=None, path="/api/chat"):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, dict(r.headers), json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), json.loads(e.read())


def _get(port, path, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, dict(r.headers), json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), json.loads(e.read())


def _imported_value(expr, overrides):
    """RATE_LIMIT / DIRECT_SESSIONS_RE 都是 import 时读环境变量的，只能在干净子进程里验。"""
    env = {k: v for k, v in os.environ.items() if k not in ENV_KNOBS}
    env.update(overrides)
    code = ("import sys; sys.path.insert(0, %r);"
            " import interfaces.http_api as a; print(%s)") % (str(ROOT), expr)
    out = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True,
                         text=True, timeout=120, env=env, cwd=str(ROOT))
    if out.returncode != 0:
        raise AssertionError(out.stderr[-800:])
    return out.stdout.strip().splitlines()[-1]


class T(TempDbMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), api.Handler)
        cls.port = cls.srv.server_address[1]
        cls.t = threading.Thread(target=cls.srv.serve_forever, daemon=True); cls.t.start()
        cls._old_token, cls._old_origin = api.TOKEN, api.ALLOW_ORIGIN
    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()
        api.TOKEN, api.ALLOW_ORIGIN = cls._old_token, cls._old_origin
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        api.TOKEN = "t0k"; api.ALLOW_ORIGIN = ""; api.RATE.clear()
        self.p = patch.object(api, "turn_reply", _fake_reply); self.p.start()
    def tearDown(self):
        self.p.stop(); api.RATE.clear(); super().tearDown()

    def test_requires_token(self):
        code, h, b = _post(self.port, {"message": "在干嘛"})
        self.assertEqual((code, b), (401, {"error": "unauthorized"}))
        # 常量时间比较：差一个字符也不行
        code, h, b = _post(self.port, {"message": "在干嘛"}, {"Authorization": "Bearer t0k2"})
        self.assertEqual((code, b), (401, {"error": "unauthorized"}))
        code, h, b = _post(self.port, {"message": "在干嘛"}, {"Authorization": "Bearer t0k"})
        self.assertEqual(code, 200); self.assertEqual(b["reply"], "咋了")
        # /api/chat 响应新增的几个键
        self.assertTrue(b["reviewed"])
        self.assertEqual(b["gate"], OK_GATE)
        self.assertEqual(b["review"]["reviewed"], True)
        self.assertFalse(b["truncated"])
        self.assertEqual(b["model_error"], "")
        self.assertFalse(b["direct_denied"])
        api.TOKEN = ""
        code, h, b = _get(self.port, "/api/state")
        self.assertEqual(code, 200)

    def test_session_id_reaches_turn_service(self):
        seen = {}
        def spy(his, **kw): seen.update(kw); return _fake_reply(his, **kw)
        with patch.object(api, "turn_reply", spy):
            _post(self.port, {"message": "在干嘛", "session_id": "room-1"}, {"Authorization": "Bearer t0k"})
        self.assertEqual(seen.get("session_id"), "room-1")
        self.assertTrue(seen.get("trace"))

    def test_bad_requests(self):
        H = {"Authorization": "Bearer t0k"}
        for body in ({}, {"message": "  "}, {"message": None}, {"message": 1}, {"message": []},
                     {"message": "x", "history": {}}, {"message": "x", "history": False},
                     {"message": "x", "profile": []}, {"message": "x", "profile": {}},
                     {"message": "x", "session_id": []}, {"message": "x", "history": "a"}, {"message": "x", "history": [{"role": "bot", "content": "a"}]},
                     {"message": "x", "session_id": "bad id!"}, {"message": "x", "session_id": "x" * 81},
                     {"message": "x", "request_id": "bad id!"}, {"message": "x", "request_id": 1},
                     {"message": "x", "profile": "nope"}, {"message": "x", "plain": "yes"},
                     {"message": "x", "direct": "yes"}, {"message": "x", "subtle": 1},
                     {"message": "x", "image_hint": "gif"}, {"message": "x", "image_hint": 1},
                     {"message": "x", "image_hint": ["sticker"]}, {"message": "x", "image": "http://a/b.jpg"},
                     {"message": "x", "image": "data:text/plain;base64,AA"}, {"message": "x", "image": 1}, [1]):
            code, h, b = _post(self.port, body, H)
            self.assertEqual(code, 400, body); self.assertIn("error", b)
        code, h, b = _get(self.port, "/api/state?session_id=bad%20id", H)
        self.assertEqual(code, 400)
        code, h, b = _post(self.port, {"message": "x"}, H | {"Content-Type": "text/plain"})
        self.assertEqual(code, 200)  # 不看 Content-Type，只看 JSON 体

    def test_oversize_image_rejected(self):
        H = {"Authorization": "Bearer t0k"}
        with patch.object(api, "MAX_IMAGE", 16):
            code, h, b = _post(self.port, {"message": "x", "image": "data:image/png;base64," + "A" * 32}, H)
        self.assertEqual(code, 400)

    def test_legacy_image_hint_maps_to_sticker(self):
        H = {"Authorization": "Bearer t0k"}
        seen = {}
        def spy(his, **kw): seen.update(kw); return _fake_reply(his, **kw)
        with patch.object(api, "turn_reply", spy):
            code, h, b = _post(self.port, {"message": "x", "image_hint": "表情包"}, H)
        self.assertEqual(code, 200)
        self.assertEqual(seen["image_hint"], "sticker")   # 旧通道写法映射成枚举
        with patch.object(api, "turn_reply", spy):
            _post(self.port, {"message": "x", "image_hint": ""}, H)
        self.assertIsNone(seen["image_hint"])             # 空串等于没给

    def test_direct_only_for_trusted_sessions(self):
        H = {"Authorization": "Bearer t0k"}
        seen = {}
        def spy(his, **kw): seen.update(kw); return _fake_reply(his, **kw)
        with patch.object(api, "turn_reply", spy):
            code, h, b = _post(self.port, {"message": "x", "session_id": "qq_10001", "direct": True}, H)
        self.assertEqual(code, 200)
        self.assertTrue(seen["direct"]); self.assertFalse(b["direct_denied"])
        # 普通前端会话不能自己开直出：强制关掉，并明确告诉客户端被拒了
        with patch.object(api, "turn_reply", spy):
            code, h, b = _post(self.port, {"message": "x", "session_id": "web-1", "direct": True}, H)
        self.assertEqual(code, 200)
        self.assertFalse(seen["direct"])
        self.assertTrue(b["direct_denied"])

    def test_direct_sessions_pattern_is_env_driven(self):
        H = {"Authorization": "Bearer t0k"}
        seen = {}
        def spy(his, **kw): seen.update(kw); return _fake_reply(his, **kw)
        with patch.object(api, "DIRECT_SESSIONS_RE", re.compile(r"^beta-[a-z0-9-]+$")), \
             patch.object(api, "turn_reply", spy):
            code, h, b = _post(self.port, {"message": "x", "session_id": "beta-2026", "direct": True}, H)
        self.assertTrue(seen["direct"]); self.assertFalse(b["direct_denied"])
        # 换掉白名单后，QQ 会话也不再是受信通道
        with patch.object(api, "DIRECT_SESSIONS_RE", re.compile(r"^beta-[a-z0-9-]+$")), \
             patch.object(api, "turn_reply", spy):
            code, h, b = _post(self.port, {"message": "x", "session_id": "qq_10001", "direct": True}, H)
        self.assertFalse(seen["direct"]); self.assertTrue(b["direct_denied"])

    def test_rate_limit(self):
        H = {"Authorization": "Bearer t0k"}
        # 不假设默认数字：显式钉一个小限额，验证到点就 429、并且带 retry_after
        with patch.object(api, "RATE_LIMIT", 5):
            results = [_post(self.port, {"message": "在干嘛"}, H) for _ in range(8)]
        codes = [r[0] for r in results]
        self.assertEqual(codes, [200] * 5 + [429] * 3)
        self.assertEqual(results[-1][2], {"error": "rate_limited", "retry_after": api.RATE_WINDOW})
        # GET 也吃同一个限额
        api.RATE.clear()
        with patch.object(api, "RATE_LIMIT", 1):
            self.assertEqual(_get(self.port, "/api/health", H)[0], 200)
            self.assertEqual(_get(self.port, "/api/health", H)[0], 429)

    def test_env_knobs_are_read_at_import(self):
        # XIAOMAN_RATE_LIMIT 决定限额，默认从 60 提到了 120
        self.assertEqual(_imported_value("a.RATE_LIMIT", {"XIAOMAN_RATE_LIMIT": "7"}), "7")
        self.assertEqual(_imported_value("a.RATE_LIMIT", {}), "120")
        self.assertEqual(_imported_value("a.RATE_LIMIT", {"XIAOMAN_RATE_LIMIT": "abc"}), "120")  # 坏值退回默认
        # 直出白名单同样可用环境变量收紧/放宽
        self.assertEqual(_imported_value("a.DIRECT_SESSIONS_RE.pattern", {}), r"^qq_[A-Za-z0-9_-]{1,60}$")
        self.assertEqual(_imported_value("a.DIRECT_SESSIONS_RE.pattern",
                                         {"XIAOMAN_DIRECT_SESSIONS": r"beta-[a-z0-9-]+"}), r"beta-[a-z0-9-]+")

    def test_delivery_rolls_back_canary(self):
        from application import canary
        H = {"Authorization": "Bearer t0k"}
        with tempfile.TemporaryDirectory() as td:
            old = canary.LOG_DIR
            canary.LOG_DIR = Path(td)
            try:
                from domain import memory
                memory.add_message_pair("qq_1234567890", "在吗", "V4假句", request_id="r1",
                                        meta='{"v4_canary": true}')
                canary._append({"at": "2026-12-22T10:00:00", "request_id": "r1", "sent": True,
                                "v3_reply": "V3原句", "session_id": "qq_1234567890"})
                code, h, b = _post(self.port, {"session_id": "qq_1234567890", "request_id": "r1",
                                               "ok": False, "note": "ws_down"}, H, path="/api/delivery")
                self.assertEqual(code, 200); self.assertTrue(b.get("v4_rolled_back"))
                rows = memory.recent_messages("qq_1234567890", 4)
                self.assertTrue(any(r["content"] == "V3原句" for r in rows), rows)
                self.assertFalse(any(r["content"] == "V4假句" for r in rows))
            finally:
                canary.LOG_DIR = old

    def test_delivery_endpoint_marks_unsent(self):
        H = {"Authorization": "Bearer t0k"}
        memory.add_message_pair("qq_1", "在吗", "我刚才那句", request_id="d1")
        code, h, b = _post(self.port, {"session_id": "qq_1", "request_id": "d1", "ok": False,
                                       "note": "网络断了"}, H, path="/api/delivery")
        self.assertEqual(code, 200)
        self.assertEqual((b["session_id"], b["request_id"], b["ok"], b["marked"]), ("qq_1", "d1", False, 1))
        self.assertEqual(b["delivery_note"], "网络断了")
        self.assertEqual(memory.get_state("qq_1")["delivery_note"],
                         "上一句「网络断了」他没收到，别当他看见了；可以自然地重说。")
        # 通道补报成功 → 备注清掉，别再让她重说
        code, h, b = _post(self.port, {"session_id": "qq_1", "request_id": "d1", "ok": True}, H, path="/api/delivery")
        self.assertEqual((code, b["marked"], b["delivery_note"]), (200, 1, ""))
        self.assertEqual(memory.get_state("qq_1")["delivery_note"], "")

    def test_delivery_endpoint_validation(self):
        H = {"Authorization": "Bearer t0k"}
        for body in ({}, {"session_id": "qq_1"}, {"session_id": "qq_1", "request_id": "bad id!"},
                     {"session_id": "qq_1", "request_id": "d1", "ok": "yes"},
                     {"session_id": "qq_1", "request_id": "d1", "note": 1},
                     {"session_id": "bad id!", "request_id": "d1"}):
            code, h, b = _post(self.port, body, H, path="/api/delivery")
            self.assertEqual(code, 400, body)

    def test_cors_only_when_configured(self):
        H = {"Authorization": "Bearer t0k"}
        _, h, _ = _post(self.port, {"message": "在干嘛"}, H)
        self.assertNotIn("Access-Control-Allow-Origin", h)
        api.ALLOW_ORIGIN = "http://127.0.0.1:5173"
        _, h, _ = _post(self.port, {"message": "在干嘛"}, H)
        self.assertEqual(h["Access-Control-Allow-Origin"], "http://127.0.0.1:5173")

    def test_internal_error_not_leaked(self):
        with patch.object(api, "turn_reply", side_effect=RuntimeError("sk-secret-detail")), patch.object(api.traceback, "print_exc"):
            code, h, b = _post(self.port, {"message": "在干嘛"}, {"Authorization": "Bearer t0k"})
        self.assertEqual((code, b), (500, {"error": "internal_error"}))

    def test_history_endpoint(self):
        code,h,b = _get(self.port, "/api/history?session_id=hist-ui&limit=10", {"Authorization":"Bearer t0k"})
        self.assertEqual(code,200)
        self.assertEqual(b.get("session_id"),"hist-ui")
        self.assertIn("messages",b)

    def test_state_endpoint_isolates_sessions(self):
        H = {"Authorization": "Bearer t0k"}
        code, h, b = _get(self.port, "/api/state?session_id=s9", H)
        self.assertEqual(code, 200); self.assertEqual(b["session_id"], "s9"); self.assertEqual(b["state"]["message_count"], "0")

    def test_options_has_no_body(self):
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("OPTIONS", "/api/chat")
        resp = conn.getresponse()
        self.assertEqual(resp.status, 204)
        self.assertEqual(resp.read(), b"")
        self.assertIsNone(resp.getheader("Content-Length"))
        conn.close()

    def test_main_refuses_without_token(self):
        with patch.dict(api.__dict__, {"TOKEN": ""}), self.assertRaises(SystemExit) as cm:
            api.main(["--port", "0"])
        self.assertEqual(cm.exception.code, 2)

if __name__ == "__main__": unittest.main()
