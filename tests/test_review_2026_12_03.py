"""2026-12-03 安全/可靠性复审这一轮新行为的回归。

覆盖：netguard 出网防护、送达回报进提示词、shape_info 截断可见。
全程不出网、不碰真实 lore.db。
"""
import sys, unittest, urllib.error
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin, fake_dns
import domain.memory as memory
import infrastructure.netguard as netguard
from domain.output import shape, shape_info
from domain.prompt import build

PUBLIC = {"example.com": "93.184.216.34"}
INTERNAL = {
    "loop.example": "127.0.0.1",
    "priv.example": "10.1.2.3",
    "priv2.example": "192.168.1.20",
    "cg.example": "172.16.5.5",
    "link.example": "169.254.169.254",
    "mc.example": "224.0.0.1",
    "reserved.example": "240.0.0.1",
    "unspec.example": "0.0.0.0",
    "v6loop.example": "::1",
}


def _delivery_of(session_id, request_id):
    from infrastructure.db import connect
    db = connect(memory.DB)
    try:
        row = db.execute("SELECT delivery FROM messages WHERE session_id=? AND request_id=? AND role='assistant'",
                         (session_id, request_id)).fetchone()
        return row["delivery"] if row else None
    finally:
        db.close()


class Netguard(unittest.TestCase):
    def test_rejects_non_http_schemes(self):
        for url in ("", None, "ftp://example.com/x", "file:///etc/passwd", "gopher://example.com/x",
                    "http://", "//example.com/x", "example.com/x", "javascript:alert(1)"):
            self.assertFalse(netguard.safe_url(url), url)

    def test_blocks_hostnames_that_are_obviously_local(self):
        # 这些在解析之前就该被拒：连 DNS 都不该查
        with patch.object(netguard.socket, "getaddrinfo", side_effect=AssertionError("不该做 DNS")):
            for url in ("http://localhost/x", "http://LOCALHOST/x",
                        "http://metadata.google.internal/latest/meta-data/",
                        "http://printer.local/x", "http://db.internal/x"):
                self.assertFalse(netguard.safe_url(url), url)

    def test_blocks_internal_addresses_after_resolution(self):
        table = dict(PUBLIC, **INTERNAL)
        with patch.object(netguard.socket, "getaddrinfo", fake_dns(table)):
            self.assertTrue(netguard.safe_url("https://example.com/x"))
            for host in INTERNAL:
                self.assertFalse(netguard.safe_url(f"http://{host}/x"), host)
            # 字面 IP 同样要拦（DNS rebinding 也绕不过：判的是解析结果，不是主机名）
            for ip in ("127.0.0.1", "10.0.0.1", "172.16.5.5", "192.168.0.1",
                       "169.254.1.1", "0.0.0.0", "[::1]"):
                self.assertFalse(netguard.safe_url(f"http://{ip}/x"), ip)

    def test_unresolvable_or_bogus_dns_is_refused(self):
        def boom(*a, **k): raise OSError("dns down")
        with patch.object(netguard.socket, "getaddrinfo", boom):
            self.assertFalse(netguard.safe_url("https://example.com/x"))
        with patch.object(netguard.socket, "getaddrinfo", fake_dns({"example.com": "不是IP"})):
            self.assertFalse(netguard.safe_url("https://example.com/x"))

    def test_loopback_only_for_explicitly_allowed_port(self):
        with patch.object(netguard.socket, "getaddrinfo", fake_dns({"napcat.example": "127.0.0.1"})):
            self.assertFalse(netguard.safe_url("http://127.0.0.1:3001/a.jpg"))
            # NapCat 自己的图片服务：点名允许的端口才放行
            self.assertTrue(netguard.safe_url("http://127.0.0.1:3001/a.jpg", allow_local_ports=(3001,)))
            self.assertTrue(netguard.safe_url("http://napcat.example:3001/a.jpg", allow_local_ports=(3001,)))
            # 只放行被点名的那个端口，别的本机端口仍然拒
            self.assertFalse(netguard.safe_url("http://127.0.0.1:8787/a.jpg", allow_local_ports=(3001,)))
            # 私网地址即使端口被点名也不放行
            self.assertFalse(netguard.safe_url("http://10.0.0.5:3001/a.jpg", allow_local_ports=(3001,)))
            # 默认端口推导：http→80，https→443
            self.assertFalse(netguard.safe_url("http://127.0.0.1/a.jpg", allow_local_ports=(3001,)))

    def test_require_ext(self):
        with patch.object(netguard.socket, "getaddrinfo", fake_dns(PUBLIC)):
            self.assertTrue(netguard.safe_url("https://example.com/a.JPG", require_ext=".jpg"))
            self.assertFalse(netguard.safe_url("https://example.com/a.png", require_ext=".jpg"))
            self.assertFalse(netguard.safe_url("https://example.com/a", require_ext=".jpg"))
            self.assertTrue(netguard.safe_url("https://example.com/a", require_ext=""))

    def test_redirects_are_never_followed(self):
        self.assertTrue(any(isinstance(h, netguard._NoRedirect) for h in netguard.OPENER.handlers))
        handler = netguard._NoRedirect()
        self.assertIsNone(handler.redirect_request(None, None, 302, "Found", {}, "http://10.0.0.1/x"))

    def test_fetch_returns_status_ctype_bytes(self):
        class Resp:
            status = 200
            headers = {"Content-Type": "image/jpeg; charset=binary"}
            def read(self, n=-1): return b"\xff\xd8jpeg"
            def __enter__(self): return self
            def __exit__(self, *a): return False
        with patch.object(netguard.socket, "getaddrinfo", fake_dns(PUBLIC)), \
             patch.object(netguard.OPENER, "open", return_value=Resp()) as opener:
            status, ctype, raw = netguard.fetch("https://example.com/a.jpg")
        self.assertEqual((status, raw), (200, b"\xff\xd8jpeg"))
        self.assertEqual(ctype, "image/jpeg; charset=binary")
        self.assertEqual(opener.call_args.kwargs["timeout"], netguard.DEFAULT_TIMEOUT)

    def test_fetch_refuses_internal_without_opening(self):
        with patch.object(netguard.socket, "getaddrinfo", fake_dns({})), \
             patch.object(netguard.OPENER, "open", side_effect=AssertionError("不该出网")):
            self.assertEqual(netguard.fetch("http://127.0.0.1/a.jpg"), (0, "", b""))
            self.assertEqual(netguard.fetch("http://169.254.169.254/latest/meta-data"), (0, "", b""))

    def test_fetch_maps_errors_to_status(self):
        cases = [(urllib.error.HTTPError("u", 404, "Not Found", {"Content-Type": "text/html"}, None),
                  (404, "text/html", b"")),
                 (urllib.error.HTTPError("u", 500, "ISE", None, None), (500, "", b"")),
                 (OSError("boom"), (0, "", b""))]
        for exc, expected in cases:
            with patch.object(netguard.socket, "getaddrinfo", fake_dns(PUBLIC)), \
                 patch.object(netguard.OPENER, "open", side_effect=exc):
                self.assertEqual(netguard.fetch("https://example.com/a"), expected, exc)


class DeliveryNote(TempDbMixin, unittest.TestCase):
    """通道回报“没送到”之后，下一轮她得知道自己那句话他没看见。"""

    def test_unsent_marks_message_and_note_reaches_prompt(self):
        memory.add_message_pair("qq_7", "在吗", "我刚才那句没说出去", request_id="d1")
        out = memory.set_delivery("qq_7", "d1", False, note="发送失败")
        self.assertEqual(out, {"marked": 1, "ok": False, "note": "发送失败"})
        self.assertEqual(_delivery_of("qq_7", "d1"), "unsent")
        note = memory.get_state("qq_7")["delivery_note"]
        self.assertIn("发送失败", note)
        system = build("在吗", session_id="qq_7")[0][0]["content"]
        self.assertIn("[送达]", system)
        self.assertIn("发送失败", system)

    def test_note_defaults_to_her_own_words(self):
        memory.add_message_pair("qq_8", "在吗", "那句话", request_id="d2")
        out = memory.set_delivery("qq_8", "d2", False)
        self.assertEqual(out["note"], "那句话")
        self.assertIn("那句话", memory.get_state("qq_8")["delivery_note"])

    def test_sent_clears_the_note(self):
        memory.add_message_pair("qq_9", "在吗", "这句送到了", request_id="d3")
        memory.set_delivery("qq_9", "d3", False, note="先失败了")
        self.assertIn("先失败了", memory.get_state("qq_9")["delivery_note"])
        out = memory.set_delivery("qq_9", "d3", True)
        self.assertEqual(out, {"marked": 1, "ok": True, "note": ""})
        self.assertEqual(_delivery_of("qq_9", "d3"), "sent")
        self.assertEqual(memory.get_state("qq_9")["delivery_note"], "")
        self.assertNotIn("[送达]", build("在吗", session_id="qq_9")[0][0]["content"])

    def test_unknown_request_id_marks_nothing(self):
        out = memory.set_delivery("qq_10", "nope", False, note="x")
        self.assertEqual(out["marked"], 0)
        # 备注仍然写进状态：通道说没送到，就得让她知道
        self.assertIn("x", memory.get_state("qq_10")["delivery_note"])

    def test_note_is_length_capped(self):
        memory.set_delivery("qq_11", "d5", False, note="长" * 500)
        self.assertLessEqual(len(memory.get_state("qq_11")["delivery_note"]), 120)

    def test_delivery_note_is_per_session(self):
        memory.add_message_pair("qq_12", "在吗", "甲", request_id="d6")
        memory.add_message_pair("qq_13", "在吗", "乙", request_id="d7")
        memory.set_delivery("qq_12", "d6", False, note="只有这边失败")
        self.assertIn("只有这边失败", memory.get_state("qq_12")["delivery_note"])
        self.assertEqual(memory.get_state("qq_13")["delivery_note"], "")
        self.assertNotIn("[送达]", build("在吗", session_id="qq_13")[0][0]["content"])

    def test_preview_prompt_does_not_leak_delivery_note(self):
        memory.add_message_pair("qq_14", "在吗", "丙", request_id="d8")
        memory.set_delivery("qq_14", "d8", False, note="__私下的备注__")
        system = build("在吗", relationship_bg="临时", session_id="qq_14")[0][0]["content"]
        self.assertNotIn("__私下的备注__", system)


class ShapeInfo(unittest.TestCase):
    """截断必须能被看见：shape_info 比 shape 多返回一个 truncated。"""

    def test_short_text_is_not_truncated(self):
        self.assertEqual(shape_info("嗯，我在"), ("嗯，我在", False))
        self.assertEqual(shape_info(""), ("", False))

    def test_reports_truncation_when_content_is_cut(self):
        text = "第一句话。第二句话。第三句话。第四句话。第五句话。" * 8
        out, truncated = shape_info(text)
        self.assertTrue(truncated)
        self.assertLessEqual(len(out), 180)
        self.assertLess(len(out), len(text))

    def test_merging_bubbles_is_not_truncation(self):
        # 只是把多句并进三条气泡，一个字没丢 → 不算截断
        text = "第一句。\n第二句。\n第三句。\n第四句。"
        out, truncated = shape_info(text)
        self.assertFalse(truncated)
        self.assertEqual(len(out.split("\n")), 3)

    def test_stripping_action_is_not_truncation(self):
        # 去掉动作描写是整形，不是丢内容
        out, truncated = shape_info("（她笑了笑）我在")
        self.assertEqual(out, "我在")
        self.assertFalse(truncated)

    def test_matches_shape_exactly(self):
        for text in ("嗯", "第一句。第二句。", "很长" * 200, "（动作）说话", "", "一行\n二行\n三行\n四行"):
            self.assertEqual(shape_info(text)[0], shape(text), text)


if __name__ == "__main__":
    unittest.main()
