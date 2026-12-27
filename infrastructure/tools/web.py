"""联网搜索/读网页：结果清洗、限长、拒绝本机/内网地址（含 DNS 解析后判断与重定向）。"""
from __future__ import annotations
import html, re, urllib.parse
from .base import ToolResult
from infrastructure.netguard import fetch as guarded_fetch, safe_url

UA={"User-Agent":"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Safari/605.1.15","Accept-Language":"zh-CN,zh;q=0.9"}
SOURCES=(("bing","https://www.bing.com/search?q={q}&mkt=zh-CN&setlang=zh-CN"),
         ("duckduckgo","https://html.duckduckgo.com/html/?q={q}"))

def _query(t):
    t=t or ""
    t=re.sub(r"^(?:帮我)?(?:搜一下|搜索一下|搜索|搜搜|查一下|查查|网上搜)\s*", "", t)
    t=re.sub(r"^(?:一下|下)\s*", "", t)
    t=re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9 .:_-]"," ",t)
    return " ".join(t.split())[:80].strip()

def _safe_url(u: str):
    """保留旧名字；实现统一走 netguard（解析后再判内网，不放行重定向）。"""
    return safe_url(u)

def _get(url):
    status, ctype, raw = guarded_fetch(url, timeout=8, limit=400_000, headers=UA)
    if status != 200 or not raw:
        return None
    return raw.decode("utf-8", "ignore")

def _parse_bing(t, limit):
    out=[]
    for block in re.findall(r'<li class="b_algo".*?</li>',t,re.S):
        m=re.search(r'<h2[^>]*>.*?<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>',block,re.S)
        s=re.search(r'<p[^>]*>(.*?)</p>',block,re.S)
        if not m: continue
        u=html.unescape(m.group(1)).strip(); title=re.sub(r"<[^>]+>","",m.group(2)).strip()
        snip=re.sub(r"<[^>]+>"," ",s.group(1) if s else ""); snip=html.unescape(snip)
        if not u.startswith("http") or not title: continue
        out.append({"title":title[:100],"url":u[:300],"snippet":" ".join(snip.split())[:180]})
        if len(out)>=limit: break
    return out

def _parse_ddg(t, limit):
    out=[]
    for block in re.findall(r'<div class="result results_links.*?</div>\s*</div>',t,re.S):
        m=re.search(r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',block,re.S)
        s=re.search(r'class="result__snippet"[^>]*>(.*?)</a>',block,re.S)
        if not m: continue
        u=html.unescape(m.group(1)).strip()
        if u.startswith("//duckduckgo.com/l/?"):
            q=urllib.parse.parse_qs(urllib.parse.urlparse(u).query).get("uddg",[""])
            u=q[0]
        title=re.sub(r"<[^>]+>","",m.group(2)).strip()
        snip=html.unescape(re.sub(r"<[^>]+>"," ",s.group(1) if s else ""))
        if not u.startswith("http") or not title: continue
        out.append({"title":title[:100],"url":u[:300],"snippet":" ".join(snip.split())[:180]})
        if len(out)>=limit: break
    return out

_PARSERS={"bing":_parse_bing,"duckduckgo":_parse_ddg}

def search(query: str, limit: int = 4):
    """返回 (results, sources_tried)。第一个源被风控/改版时自动换一个源。"""
    q=_query(query)
    if not q: return [], []
    tried=[]
    for name,tpl in SOURCES:
        t=_get(tpl.format(q=urllib.parse.quote(q)))
        tried.append(name if t else name+":unreachable")
        if not t: continue
        out=_PARSERS[name](t, limit)
        if out: return out, tried
    return [], tried

def fetch_text(url: str):
    status, ctype, raw = guarded_fetch(url, timeout=8, limit=200_000, headers=UA)
    if status != 200 or not raw:
        return None
    if "text" not in ctype and "html" not in ctype: return None
    txt=raw.decode("utf-8","ignore")
    txt=re.sub(r"(?is)<(script|style).*?</\1>"," ",txt)
    txt=re.sub(r"<[^>]+>"," ",txt); txt=html.unescape(txt)
    return " ".join(txt.split())[:1200]

class WebSearchTool:
    name="web_search"; description="联网搜索；返回标题、链接、摘要"; stages=(0,3)
    def match(self,text,ctx=None):
        t=text or ""
        if any(x in t for x in ("天气","地图","在哪","附近","路线","年糕","陈老师","学校","食堂")): return False
        return any(x in t for x in ("搜一下","搜索","查一下","网上","新闻","最新","资料"))
    def run(self,text,ctx=None):
        rs,tried=search(text)
        if not rs:
            return ToolResult(self.name,False,"搜索源读不到结果（可能被挡）；不要编新闻。","/".join(tried) or "none")
        return ToolResult(self.name,True,"\n".join(f"{i+1}. {r['title']}｜{r['url']}｜{r['snippet']}" for i,r in enumerate(rs)),tried[0] if tried else "web")

class WebFetchTool:
    name="web_fetch"; description="读一个公开网页；拒绝本机/内网地址与重定向"; stages=(0,3)
    def match(self,text,ctx=None): return bool(re.search(r"https?://\S+",text or ""))
    def run(self,text,ctx=None):
        m=re.search(r"https?://\S+",text or "")
        if not m: return ToolResult(self.name,False,"没看到链接。","web")
        url=m.group(0).rstrip("，。！？）)")
        if not _safe_url(url): return ToolResult(self.name,False,"这个地址不让读（本机/内网）；不要编内容。","web")
        txt=fetch_text(url)
        if not txt: return ToolResult(self.name,False,"这个网页读不到；不要编内容。","web")
        return ToolResult(self.name,True,txt,"web")
