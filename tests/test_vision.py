"""识图：一次结构化调用 + 同族降级；压图失败必须抛错，不静默放行。"""
import base64, sys, unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import infrastructure.vision as vision
from _tmpdb import fake_dns
import infrastructure.netguard as netguard

try:
    import interfaces.qq_adapter as qq
    QQ_UNAVAILABLE = ""
except ImportError as exc:      # 系统 3.9 没装 websockets：QQ 通道相关用例跳过，不算失败
    qq = None
    QQ_UNAVAILABLE = f"interfaces.qq_adapter 不可用：{exc}"

PNG_1PX = "data:image/png;base64,AAAA"


def _png(width, height):
    from PIL import Image
    im = Image.new("RGB", (width, height), (200, 80, 60)); b = BytesIO(); im.save(b, format="PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


class T(unittest.TestCase):
    def test_describe_payload(self):
        seen={}
        def fake(msgs, **kw):
            seen["msgs"]=msgs; return "图里有一个红色方块。"
        with patch.object(vision,"chat",side_effect=fake):
            out=vision.describe("data:image/png;base64,AAAA")
        self.assertIn("红色方块",out)
        self.assertEqual(seen["msgs"][0]["content"][1]["type"],"image_url")

    def test_analyze_returns_structured_dict(self):
        payload = '{"subject":"猫","sticker":false,"text":"喵","description":"一只橘猫趴在桌上"}'
        with patch.object(vision, "chat", return_value=payload):
            out = vision.analyze(PNG_1PX)
        self.assertEqual(out["subject"], "猫")
        self.assertEqual(out["description"], "一只橘猫趴在桌上")
        self.assertEqual(out["text"], "喵")
        self.assertEqual(out["provider"], "deepseek-flash")
        self.assertFalse(out["sticker"])
        self.assertNotIn("fallback_of", out)

    def test_analyze_sticker_also_from_subject(self):
        # 模型没给 sticker 字段，但 subject 说是表情包 → 仍然按表情包处理
        with patch.object(vision, "chat", return_value='{"subject":"表情包","description":"一个梗图"}'):
            out = vision.analyze(PNG_1PX)
        self.assertTrue(out["sticker"])

    def test_fallback_provider(self):
        calls=[]
        def fake(msgs, **kw):
            calls.append(kw.get("provider"))
            if len(calls)==1: raise RuntimeError("bad")
            return "豆包兜底"
        with patch.object(vision,"chat",side_effect=fake):
            self.assertEqual(vision.describe("data:image/png;base64,AAAA"),"豆包兜底")
        # 现在只做一次结构化调用，失败就降级到 doubao-pro，不再在同一家里重试
        self.assertEqual(calls,["deepseek-flash","doubao-pro"])

    def test_fallback_records_provider_and_reason(self):
        def fake(msgs, **kw):
            if kw.get("provider") == "deepseek-flash": raise RuntimeError("bad")
            return "豆包兜底"
        with patch.object(vision, "chat", side_effect=fake):
            out = vision.analyze(PNG_1PX)
        self.assertEqual(out["provider"], "doubao-pro")
        self.assertEqual(out["fallback_of"], "RuntimeError")
        self.assertFalse(out["sticker"])

    def test_all_providers_fail_raises(self):
        calls=[]
        def fake(msgs, **kw):
            calls.append(kw.get("provider")); raise RuntimeError("down")
        with patch.object(vision,"chat",side_effect=fake), self.assertRaises(RuntimeError) as cm:
            vision.analyze(PNG_1PX)
        self.assertEqual(calls,["deepseek-flash","doubao-pro"])
        self.assertIn("RuntimeError", str(cm.exception))

    def test_prepare(self):
        out=vision.prepare(_png(3000, 2000))
        self.assertTrue(out.startswith("data:image/jpeg;base64,"))
        self.assertLess(len(out), vision.MAX_DATA)

    def test_prepare_raises_on_bad_input(self):
        # 旧行为是“压不动就原样返回”；现在必须抛错，避免把未知负载悄悄送出去
        with self.assertRaises(Exception): vision.prepare(PNG_1PX)
        with self.assertRaises(Exception): vision.prepare("data:image/png;base64,不是base64")

    def test_prepare_raises_without_pillow(self):
        with patch.object(vision, "Image", None):
            with self.assertRaises(RuntimeError): vision.prepare(_png(8, 8))

    def test_prepare_rejects_pixel_bomb(self):
        with patch.object(vision, "MAX_PIXELS", 100):
            with self.assertRaises(ValueError): vision.prepare(_png(64, 64))

    def test_size_guards(self):
        raw = _png(8, 8)
        with patch.object(vision, "MAX_RAW", 32):
            with self.assertRaises(ValueError): vision.analyze(raw)
        with patch.object(vision, "MAX_DATA", 8), patch.object(vision, "prepare", lambda u, **k: "x" * 16):
            with self.assertRaises(ValueError): vision.analyze(raw)

    def test_bad_image(self):
        with self.assertRaises(ValueError): vision.describe("http://x")
        with self.assertRaises(ValueError): vision.analyze("data:text/plain;base64,AAAA")
        with self.assertRaises(ValueError): vision.analyze(None)

    def test_image_meta(self):
        from application.turn_service import _is_image_meta
        self.assertTrue(_is_image_meta({"meta": '{"image":true}'}))
        self.assertFalse(_is_image_meta({"meta": ""}))


@unittest.skipIf(qq is None, QQ_UNAVAILABLE)
class AdapterImage(unittest.TestCase):
    def test_adapter_image_extract(self):
        ev={"message":[{"type":"text","data":{"text":"看图"}},{"type":"image","data":{"url":PNG_1PX}}]}
        self.assertEqual(qq._images(ev),[PNG_1PX])
        self.assertEqual(qq._image_data(PNG_1PX), PNG_1PX)

    def test_sticker_hint(self):
        # _image_hint 现在返回 HTTP API 的枚举值 "sticker"，不再是中文 "表情包"
        self.assertEqual(qq._image_hint({"message":[{"type":"image","data":{"sub_type":7}}]}),"sticker")
        self.assertEqual(qq._image_hint({"message":[{"type":"image","data":{"sub_type":"7"}}]}),"sticker")
        self.assertEqual(qq._image_hint({"message":[{"type":"image","data":{"summary":"[动画表情]"}}]}),"sticker")
        self.assertEqual(qq._image_hint({"message":[{"type":"image","data":{"sub_type":0}}]}),"")
        self.assertEqual(qq._image_hint({"message":[{"type":"text","data":{"text":"x"}}]}),"")

    def test_internal_image_url_is_refused_not_fetched(self):
        # QQ 给的图片地址也可能是内网：netguard 先拒，连 DNS/HTTP 都不该发生
        with patch.object(netguard.socket, "getaddrinfo", fake_dns({})), \
             patch.object(netguard.OPENER, "open", side_effect=AssertionError("不该出网")), \
             patch.object(qq, "_log", lambda *a: None):
            for url in ("http://127.0.0.1:3001/a.jpg", "http://192.168.1.5/a.jpg",
                        "http://169.254.169.254/latest/meta-data"):
                self.assertIsNone(qq._image_data(url), url)

    def test_oversize_data_url_dropped(self):
        self.assertIsNone(qq._image_data("data:image/png;base64," + "A" * 7_000_001))


if __name__=="__main__": unittest.main()
