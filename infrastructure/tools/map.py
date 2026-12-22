"""地图工具：地点、附近、距离；查不到不编。"""
from __future__ import annotations
import json, math, re, urllib.parse, urllib.request
from .base import ToolResult

HER=(30.553,114.313)  # 昙华林附近
LOCAL={
 "昙华林":(30.553,114.313,"武汉市武昌区昙华林（湖北）"),
 "武昌":(30.553,114.32,"武汉市武昌区（湖北）"),
 "武汉":(30.592,114.305,"武汉市（湖北）"),
 "宜昌":(30.691,111.286,"宜昌市（湖北）"),
 "武汉大学":(30.538,114.365,"武汉大学（武昌，湖北）"),
 "武商梦时代":(30.527,114.335,"武汉梦时代（武昌，湖北）"),
 "黄鹤楼":(30.544,114.300,"黄鹤楼（武昌，湖北）"),
 "武昌站":(30.528,114.317,"武昌站（湖北）"),
 "汉口站":(30.618,114.255,"汉口站（湖北）"),
 "粮道街":(30.553,114.318,"粮道街（武昌，湖北）"),
 "东湖":(30.560,114.380,"东湖（武汉，湖北）"),
}
def _dist(a,b):
    if not a or not b: return -1
    R=6371.0; lat1,lon1=map(math.radians,a); lat2,lon2=map(math.radians,b)
    dlat=lat2-lat1; dlon=lon2-lon1
    x=math.sin(dlat/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
    return int(2*R*math.asin(math.sqrt(x))*1000)

PHOTON_TAGS = {
    "咖啡": "amenity:cafe", "咖啡店": "amenity:cafe", "咖啡馆": "amenity:cafe",
    "奶茶": "amenity:cafe", "奶茶店": "amenity:cafe", "便利店": "shop:convenience",
    "超市": "shop:supermarket", "药店": "amenity:pharmacy", "饭店": "amenity:restaurant",
    "餐厅": "amenity:restaurant", "吃的": "amenity:restaurant", "公园": "leisure:park",
    "地铁": "railway:subway_entrance", "地铁站": "railway:subway_entrance",
}


def _photon(q, limit=5, lat=None, lon=None, tag=None):
    url="https://photon.komoot.io/api/?q="+urllib.parse.quote(q)+f"&limit={limit}"
    if lat is not None and lon is not None:
        url += f"&lat={lat}&lon={lon}"
    if tag:
        url += "&osm_tag=" + urllib.parse.quote(tag)
    req=urllib.request.Request(url,headers={"User-Agent":"xiaoman-v2/0.3"})
    with urllib.request.urlopen(req,timeout=8) as r: d=json.loads(r.read().decode())
    out=[]
    for f in d.get("features") or []:
        p=f.get("properties") or {}; g=f.get("geometry") or {}
        c=g.get("coordinates") or []
        if len(c)<2: continue
        out.append({"name":p.get("name") or q,"city":p.get("city") or p.get("state") or "",
                    "country":p.get("country") or "","lat":float(c[1]),"lon":float(c[0])})
    return out

def _q(name, limit=20):
    """发给第三方地理服务的查询：只留中英文数字，限长；不把他整句原话发出去。"""
    return re.sub(r"[^\w\u4e00-\u9fff]", "", str(name or ""))[:limit]


# “从X到Y”“X到Y多远”才算路线；两端要像地名，不能是“从早上累到现在”这种
ROUTE_RE = re.compile(r"(?:从)?([^\s，。？?！!、]{2,12}?)到([^\s，。？?！!、]{2,16}?)(?:怎么走|走多久|要多?久|要多长时间|多远|近不近|方便吗|$)")
NOT_PLACE = ("早", "晚", "现在", "今天", "明天", "昨天", "刚才", "开始", "一直", "从来", "到底",
             "累", "睡", "吃", "忙", "上班", "下班", "放学", "毕业", "想到", "说到", "做到")


def _route_pair(t):
    m = ROUTE_RE.search(t or "")
    if not m:
        return None
    a, b = m.group(1).strip(), m.group(2).strip()
    if any(w in a or w in b for w in NOT_PLACE):
        return None
    return a, b


def geocode(name):
    key=(name or "").strip()
    if key in LOCAL:
        lat,lon,txt=LOCAL[key]; return [{"name":key,"city":"","country":"","lat":lat,"lon":lon,"label":txt}]
    try: return _photon(_q(key))
    except Exception: return []

def _fmt(r, with_dist=True, origin=HER):
    if r.get("label"):
        line=r["label"]
        if with_dist:
            d=_dist((r["lat"],r["lon"]),origin)
            if d>=0: line+=f"，直线约 {d/1000:.1f} 公里" if d>=1000 else f"，直线约 {d} 米"
        return line
    bits=[r.get("name","")]
    if r.get("city"): bits.append(r["city"])
    if r.get("country"): bits.append(r["country"])
    line="（"+"，".join(x for x in bits[1:] if x)+"）" if any(bits[1:]) else ""
    if with_dist:
        d=_dist((r["lat"],r["lon"]),origin)
        if d>=0: line+=f"，直线约 {d/1000:.1f} 公里" if d>=1000 else f"，直线约 {d} 米"
    return bits[0]+line

def search(name):
    rs=geocode(name)
    if not rs: return None
    return rs

def route(start,end):
    a=geocode(start); b=geocode(end)
    if not a or not b: return None
    A=a[0]; B=b[0]
    try:
        url=f"https://router.project-osrm.org/route/v1/driving/{A['lon']},{A['lat']};{B['lon']},{B['lat']}?overview=false"
        req=urllib.request.Request(url,headers={"User-Agent":"xiaoman-v2/0.3"})
        with urllib.request.urlopen(req,timeout=8) as r: d=json.loads(r.read().decode())
        rt=d["routes"][0]; km=rt["distance"]/1000; drive=max(1,round(rt["duration"]/60))
        straight=_dist((A['lat'],A['lon']),(B['lat'],B['lon']))/1000
        # 绕路超过直线 2.5 倍（或明显小于直线）时，不用这条路线距离，改直线估算
        if straight > 0 and (km > max(straight*2.5, straight+3) or km < straight*0.7):
            km = straight
        walk=max(3,round(km*1000/75))
        drive=max(2,round(km*3))
        return f"{A['name']} → {B['name']}：约 {km:.1f} 公里；打车约 {drive} 分钟（估算），走路约 {walk} 分钟（估算）"
    except Exception:
        d=_dist((A['lat'],A['lon']),(B['lat'],B['lon']))
        if d<0: return None
        return f"{A['name']} → {B['name']}：直线约 {d/1000:.1f} 公里；走路约 {max(3,round(d/75))} 分钟（估算）"

class MapSearchTool:
    name="map"
    description="查地点/地址/离她多远"
    stages=(0,3)
    def match(self,text,ctx=None):
        t=text or ""
        if any(k in t for k in ("你在哪","你住哪","你的位置","怎么走")):
            return False
        if "离我多远" in t or "离你多远" in t:
            return True
        return "在哪" in t or "地址" in t or "位置" in t
    def run(self,text,ctx=None):
        far = "离我多远" in (text or "") or "离你多远" in (text or "")
        q=_q(re.sub(r"(在哪|地址|位置|怎么走|离我多远|离你多远|多远|请问|告诉我|？|\?)","",text or ""))[-20:].strip()
        rs=search(q)
        if not rs: return ToolResult(self.name,False,"地图源没查到这个地方；不编地址。","photon")
        if far:
            r=rs[0]; d=_dist((r["lat"],r["lon"]),HER)
            if d<0: return ToolResult(self.name,False,"查不到距离；不编。","photon")
            km=d/1000
            return ToolResult(self.name,True,f"{r['name']}离你（昙华林附近）直线约 {km:.1f} 公里，走路约 {max(3,round(d/75))} 分钟（估算）。","photon")
        return ToolResult(self.name,True,"；".join(_fmt(x) for x in rs[:3]),"photon")

class MapNearTool:
    name="near"
    description="查某地附近有没有某类店；公开源有限"
    stages=(0,3)
    def match(self,text,ctx=None):
        t=text or ""
        return ("附近" in t or "有没有" in t) and len(t)>=6
    def run(self,text,ctx=None):
        t=text or ""
        m=re.search(r"(.+?)(?:附近|里有没有|有没有)(.+)",t)
        if not m: return ToolResult(self.name,False,"要查附近哪里、找什么？","photon")
        place=_q(m.group(1))[-12:]
        kw=_q(re.sub(r"^(里|附近)?(有没有|有)","",m.group(2)))[-12:]
        base=search(place)
        if not base: return ToolResult(self.name,False,f"没找到「{place}」。","photon")
        origin=(base[0]["lat"],base[0]["lon"])
        tag=None
        for k,v in PHOTON_TAGS.items():
            if k in kw: tag=v; break
        rs=search(f"{kw} {place}") or []
        if tag:
            try:
                base_kw=kw.replace("店","").replace("馆","").replace("厅","")
                rs=list(_photon(base_kw or kw,limit=10,lat=origin[0],lon=origin[1],tag=tag) or [])+list(rs)
            except Exception:
                pass
        near=[x for x in rs if 0 <= _dist((x["lat"],x["lon"]),origin) <= 3000]
        if near:
            return ToolResult(self.name,True,f"{place}附近：\n"+"\n".join(_fmt(x,origin=origin) for x in near[:2]),"photon")
        far=[x for x in rs if 0 < _dist((x["lat"],x["lon"]),origin) <= 15000]
        far.sort(key=lambda x:_dist((x["lat"],x["lon"]),origin))
        if far:
            return ToolResult(self.name,True,f"「{place}」三公里内没查到「{kw}」；最近的：\n"+"\n".join(_fmt(x,origin=origin) for x in far[:2]),"photon")
        return ToolResult(self.name,False,f"「{place}」附近没查到「{kw}」；不编。","photon")

class MapRouteTool:
    name="route"
    description="从A到B多远/怎么走；打车/走路估算"
    stages=(0,3)
    def match(self,text,ctx=None):
        return _route_pair(text) is not None
    def run(self,text,ctx=None):
        pair=_route_pair(text)
        if not pair:
            return ToolResult(self.name,False,"告诉我是从哪到哪，我再算。","osrm")
        x=route(*pair)
        if not x: return ToolResult(self.name,False,"起点或终点没查到；不编距离。","osrm")
        return ToolResult(self.name,True,x,"osrm")
