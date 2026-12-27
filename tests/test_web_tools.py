"""联网工具：解析、降级、以及“内网地址只拒绝不请求”。全程不出网。"""
import sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin, fake_dns
from infrastructure.tools.selfwiki import SelfWikiTool
from infrastructure.tools import web
import infrastructure.netguard as netguard

BING_HTML = ('<li class="b_algo"><h2><a href="https://example.com/a">标题</a></h2>'
             '<p>摘要</p></li>')
BING_EMPTY = '<html><body>没有命中</body></html>'
DDG_HTML = ('<div class="result results_links"><a class="result__a" '
            'href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fb">备用</a>'
            '<a class="result__snippet">摘要二</a></div></div>')


class T(TempDbMixin, unittest.TestCase):
    def test_selfwiki_fact(self):
        r=SelfWikiTool().run("年糕", {"stage":1,"session_id":"default"})
        self.assertTrue(r.ok); self.assertIn("年糕", r.text)

    def test_safe_url(self):
        # 实现统一走 netguard：先解析再判内网；这里把 DNS 桩掉，测试不出网
        dns = fake_dns({"example.com": "93.184.216.34"})
        with patch.object(netguard.socket, "getaddrinfo", dns):
            self.assertFalse(web._safe_url("http://127.0.0.1/x"))
            self.assertFalse(web._safe_url("http://192.168.1.2/x"))
            self.assertTrue(web._safe_url("https://example.com/x"))

    def test_search_parse(self):
        # search() 现在返回 (results, tried)；桩掉 _get，模块已经不再直接用 urllib.request
        with patch.object(web, "_get", side_effect=lambda u: BING_HTML):
            out, tried = web.search("测试")
        self.assertEqual(out[0]["title"],"标题"); self.assertIn("example.com",out[0]["url"])
        self.assertEqual(out[0]["snippet"], "摘要")
        self.assertEqual(tried, ["bing"])

    def test_search_falls_back_to_duckduckgo(self):
        # bing 被风控/读不到时换源，tried 里要能看出第一个源没读到
        with patch.object(web, "_get", side_effect=lambda u: None if "bing.com" in u else DDG_HTML):
            out, tried = web.search("测试")
        self.assertEqual([r["title"] for r in out], ["备用"])
        self.assertEqual(out[0]["url"], "https://example.org/b")   # 跳转链接被还原成真实地址
        self.assertEqual(tried, ["bing:unreachable", "duckduckgo"])

    def test_search_reports_both_sources_when_nothing_parsed(self):
        with patch.object(web, "_get", return_value=BING_EMPTY):
            out, tried = web.search("测试")
        self.assertEqual((out, tried), ([], ["bing", "duckduckgo"]))

    def test_search_blank_query_never_fetches(self):
        with patch.object(web, "_get", side_effect=AssertionError("空查询不该联网")):
            self.assertEqual(web.search("   "), ([], []))
            self.assertEqual(web.search(""), ([], []))

    def test_web_search_tool_reports_sources(self):
        with patch.object(web, "_get", side_effect=lambda u: BING_HTML):
            ok = web.WebSearchTool().run("搜一下测试")
        self.assertTrue(ok.ok); self.assertIn("标题", ok.text); self.assertEqual(ok.source, "bing")
        with patch.object(web, "_get", return_value=None):
            bad = web.WebSearchTool().run("搜一下测试")
        self.assertFalse(bad.ok)
        self.assertEqual(bad.source, "bing:unreachable/duckduckgo:unreachable")

    def test_fetch_tool_refuses_internal_url_without_requesting(self):
        with patch.object(netguard.socket, "getaddrinfo", fake_dns({})), \
             patch.object(web, "guarded_fetch", side_effect=AssertionError("内网地址不该被请求")):
            r = web.WebFetchTool().run("看看 http://127.0.0.1:8787/api/state")
        self.assertFalse(r.ok); self.assertIn("不让读", r.text)

    def test_fetch_tool_reads_public_page(self):
        html = "<html><head><style>x{}</style></head><body><p>正文</p></body></html>".encode("utf-8")
        with patch.object(netguard.socket, "getaddrinfo", fake_dns({"example.com": "93.184.216.34"})), \
             patch.object(web, "guarded_fetch", return_value=(200, "text/html; charset=utf-8", html)):
            r = web.WebFetchTool().run("http://example.com/a")
        self.assertTrue(r.ok); self.assertEqual(r.text, "正文")


if __name__=="__main__": unittest.main()
