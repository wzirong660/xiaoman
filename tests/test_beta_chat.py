"""内测入口：复用 http_api 的鉴权/校验/限流，会话固定。"""
import io, json, re, sys, threading, unittest, urllib.request, urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import interfaces.http_api as api
import beta_chat

def _fake_reply(his, **kw):
    # review 现在是 dict，并且带 reviewed / gate；否则 http_api 取值时会 500
    return {"reply": "在的", "stage": {"age": 21}, "mode": "daily", "model": kw.get("provider"),
            "requested_model": kw.get("provider"), "session_id": kw.get("session_id"),
            "request_id": kw.get("request_id") or None, "facts": [],
            "review": {"pass": True, "issues": [], "rewrite": "", "failed": False,
                       "reviewed": True, "gate": {"blocked": False, "safety": "", "guard": []}},
            "review_fallback": False, "truncated": False, "model_error": "",
            "guard": [], "relation": {"stage": 1}}

def _req(port, path, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(r, timeout=5) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()

class T(TempDbMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), beta_chat.BetaHandler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls._old = api.TOKEN
    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close(); api.TOKEN = cls._old
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        api.TOKEN = "betatok"; api.ALLOW_ORIGIN = ""; api.RATE.clear()
        self.p = patch.object(api, "turn_reply", _fake_reply); self.p.start()
    def tearDown(self):
        self.p.stop(); super().tearDown()

    def test_page_served_and_carries_token(self):
        code, body = _req(self.port, "/")
        self.assertEqual(code, 200)
        self.assertIn("betatok", body.decode()); self.assertIn(beta_chat.SESSION, body.decode())
        self.assertNotIn("__TOKEN__", body.decode())

    def test_chat_needs_token(self):
        code, body = _req(self.port, "/api/chat", {"message": "在吗"})
        self.assertEqual((code, json.loads(body)), (401, {"error": "unauthorized"}))

    def test_session_is_forced(self):
        """页面传别的 session_id 也没用：BetaHandler 一律压回内测会话。"""
        seen = {}
        def spy(his, **kw): seen.update(kw); return _fake_reply(his, **kw)
        with patch.object(api, "turn_reply", spy), \
             patch.object(self.srv, "handle_error", lambda *a: None):   # 别把服务端 traceback 喷到测试输出里
            code, _ = _req(self.port, "/api/chat", {"message": "在吗", "session_id": "someone-else"},
                           {"Authorization": "Bearer betatok"})
        self.assertEqual(code, 200)
        self.assertEqual(seen["session_id"], beta_chat.SESSION)

    def test_beta_handler_parse_follows_dict_contract(self):
        """_parse 的契约是 dict：会话被压回内测会话，直出仍受通道白名单管。"""
        body = json.dumps({"message": "在吗", "session_id": "someone-else"}).encode()
        stub = beta_chat.BetaHandler.__new__(beta_chat.BetaHandler)
        stub.headers = {"Content-Length": str(len(body))}
        stub.rfile = io.BytesIO(body)
        parsed = stub._parse()
        self.assertIsInstance(parsed, dict)
        self.assertEqual(parsed["session_id"], beta_chat.SESSION)
        self.assertIn("direct_denied", parsed)
        # 内测会话不在默认白名单里 → 直出被关掉，走正常审稿
        self.assertTrue(parsed["direct_denied"])
        self.assertFalse(parsed["direct"])
        # main() 会把内测会话加进白名单，那时才允许直出
        with patch.object(api, "DIRECT_SESSIONS_RE", re.compile(re.escape(beta_chat.SESSION))):
            stub.rfile = io.BytesIO(body)
            allowed = stub._parse()
        self.assertFalse(allowed["direct_denied"])
        self.assertTrue(allowed["direct"])

    def test_state_is_beta_session(self):
        code, body = _req(self.port, "/api/state", None, {"Authorization": "Bearer betatok"})
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["session_id"], beta_chat.SESSION)

    def test_health_and_unknown_paths_keep_normal_routing(self):
        H = {"Authorization": "Bearer betatok"}
        code, body = _req(self.port, "/api/health", None, H)
        self.assertEqual((code, json.loads(body)), (200, {"ok": True}))
        code, body = _req(self.port, "/unknown", None, H)
        self.assertEqual((code, json.loads(body)), (404, {"error": "not_found"}))

    def test_body_and_history_validated(self):
        H = {"Authorization": "Bearer betatok"}
        code, _ = _req(self.port, "/api/chat", {"message": "x", "history": [{"role": "bot", "content": "a"}]}, H)
        self.assertEqual(code, 400)

    def test_oversize_body_rejected(self):
        stub = api.Handler.__new__(api.Handler)
        stub.headers = {"Content-Length": str(api.MAX_BODY + 1)}
        stub.rfile = io.BytesIO(b"")
        with self.assertRaises(api.BadInput):
            stub._parse()

if __name__ == "__main__": unittest.main()
