"""小满 App 统一控制台：总览聚合 + 只读端点。"""
import threading, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard import app_server as app


class T(unittest.TestCase):
    def test_overview_shape(self):
        fake_rsi = {"phase": "p", "stages": [{"name": "x", "state": "done"}], "approvals": {"pending": 0, "items": []},
                    "thinking": {"n_runs": 18}, "curation": {"candidate": 1, "holdout": 2, "rejected": 3},
                    "pilot": {}, "next": [], "tests": {"private": 828, "open": 829}, "services": [{"name": "QQ API", "up": True}]}
        with patch.object(app, "rsi_collect", return_value=fake_rsi), \
             patch.object(app, "_project_status", return_value={"tests": {"ok": True}}), \
             patch.object(app, "_chat_online", return_value=True):
            d = app.collect_overview()
        self.assertTrue(d["readonly"]); self.assertTrue(d["chat"]["online"])
        self.assertEqual(d["rsi"]["thinking"]["n_runs"], 18)
        self.assertEqual(d["project"]["tests"]["ok"], True)
        self.assertIn("services", d)
        self.assertIn("http://127.0.0.1:8798/?embed=1", d["chat"]["thinking_url"])

    def test_http_read_only(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        t = threading.Thread(target=srv.serve_forever, daemon=True); t.start()
        base = f"http://127.0.0.1:{srv.server_port}"
        try:
            with urllib.request.urlopen(base + "/healthz", timeout=3) as r:
                self.assertEqual(r.status, 200); self.assertIn("ok", r.read().decode())
            with urllib.request.urlopen(base + "/", timeout=3) as r:
                html = r.read().decode()
            for x in ("总览", "聊天", "思考", "数据", "frame-thinking", "8798/?embed=1"):
                self.assertIn(x, html)
            req = urllib.request.Request(base + "/api/overview", data=b"{}", method="POST",
                                         headers={"Content-Type": "application/json"})
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(req, timeout=3)
            self.assertEqual(cm.exception.code, 405)
        finally:
            srv.shutdown(); srv.server_close()


if __name__ == "__main__":
    unittest.main()
