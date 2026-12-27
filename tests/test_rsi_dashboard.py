"""RSI 检测台：只读采集、文档白名单、只读端点。"""
from __future__ import annotations
import json, sys, threading, unittest, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard import rsi_collect as c
from dashboard import rsi_server as s

class T(unittest.TestCase):
    def test_collect_shape(self):
        d = c.collect()
        self.assertTrue(d["readonly"])
        self.assertEqual(len(d["stages"]), 8)
        self.assertIn("voice", d); self.assertIn("judgment", d); self.assertIn("pilot", d)
        self.assertIn("boundaries", d); self.assertIn("next", d)
        self.assertIn("approvals", d); self.assertIn("pending", d["approvals"])
        self.assertIn("values_order", d["judgment"]["stable"])
        if d["judgment"]["n_runs"]:
            self.assertEqual(len(d["judgment"]["dist"]), 3)
            self.assertEqual(sum(x["n"] for x in d["judgment"]["dist"]), d["judgment"]["n_runs"])
        else:
            self.assertEqual(d["judgment"]["dist"], [])   # 开源版没有本地判断日志时也能启动
        self.assertFalse(d["pilot"]["data"].get("adapter_usable", True))
        self.assertNotIn("owner-profile", json.dumps(d, ensure_ascii=False))

    def test_doc_whitelist(self):
        self.assertIsNone(c.doc_text("../AGENTS.md"))
        self.assertIsNone(c.doc_text("05-决策记录.md"))
        txt = c.doc_text("180-减债与演进路线-2026-12-21.md")
        self.assertIsNotNone(txt); self.assertIn("减债", txt)

    def test_server_readonly(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), s.Handler)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True); th.start()
        try:
            base = f"http://127.0.0.1:{port}"
            with urllib.request.urlopen(base + "/healthz", timeout=3) as r:
                self.assertEqual(json.loads(r.read())["ok"], True)
            with urllib.request.urlopen(base + "/api/status", timeout=5) as r:
                d = json.loads(r.read()); self.assertTrue(d["readonly"]); self.assertIn("stages", d)
            with urllib.request.urlopen(base + "/doc/180-%E5%87%8F%E5%80%BA%E4%B8%8E%E6%BC%94%E8%BF%9B%E8%B7%AF%E7%BA%BF-2026-12-21.md", timeout=5) as r:
                self.assertIn("减债", r.read().decode("utf-8"))
            req = urllib.request.Request(base + "/api/status", method="POST", data=b"{}")
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req, timeout=3)
            self.assertEqual(ctx.exception.code, 405)
        finally:
            srv.shutdown(); srv.server_close()

if __name__ == "__main__":
    unittest.main()
