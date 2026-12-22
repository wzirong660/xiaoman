"""天气工具：按城市查实况；不猜。"""
from __future__ import annotations
import json, threading, time, urllib.parse, urllib.request
from datetime import datetime
from .base import ToolResult

WMO={0:"晴",1:"晴间多云",2:"多云",3:"阴",45:"雾",48:"雾凇",51:"小雨",53:"小雨",55:"中雨",61:"小雨",63:"中雨",65:"大雨",71:"小雪",73:"中雪",75:"大雪",80:"阵雨",81:"阵雨",82:"强阵雨",95:"雷阵雨",96:"雷阵雨",99:"雷阵雨"}
CITIES=("武汉","宜昌","北京","上海","广州","深圳","成都","杭州","南京","长沙","重庆","西安","郑州","南昌","合肥")
_locks=threading.Lock(); _geo={}; _wx={}

def _get(url, timeout=6):
    req=urllib.request.Request(url,headers={"User-Agent":"xiaoman-v2/0.3"})
    with urllib.request.urlopen(req,timeout=timeout) as r: return json.loads(r.read().decode("utf-8"))

def _geocode(city):
    key=city.strip()
    with _locks:
        now=time.time()
        if key in _geo and now-_geo[key][0]<3600: return _geo[key][1]
    try:
        q=urllib.parse.quote(key)
        d=_get(f"https://geocoding-api.open-meteo.com/v1/search?name={q}&count=1&language=zh&format=json")
        x=(d.get("results") or [None])[0]
        if not x: return None
        out={"name":x.get("name") or key,"lat":x["latitude"],"lon":x["longitude"],"country":x.get("country",""),"admin":x.get("admin1","")}
        with _locks: _geo[key]=(time.time(),out)
        return out
    except Exception:
        return None

def fetch(city):
    g=_geocode(city)
    if not g: return None
    key=(g["lat"],g["lon"])
    with _locks:
        now=time.time()
        if key in _wx and now-_wx[key][0]<600: return _wx[key][1]
    try:
        d=_get(f"https://api.open-meteo.com/v1/forecast?latitude={g['lat']}&longitude={g['lon']}&current=temperature_2m,apparent_temperature,weather_code&timezone=Asia%2FShanghai")
        c=d["current"]; t=float(c["temperature_2m"]); f=float(c["apparent_temperature"])
        desc=WMO.get(int(c.get("weather_code",0)),"天气一般")
        stamp=datetime.fromisoformat(c["time"]).strftime("%m-%d %H:%M")
        text=f"{g['name']} {stamp}：{t:.0f}°C，体感 {f:.0f}°C，{desc}"
        with _locks: _wx[key]=(time.time(),text)
        return text
    except Exception:
        return None

class WeatherTool:
    name="weather"
    description="查城市实时天气；查不到不猜"
    stages=(0,3)
    def match(self, text, ctx=None):
        t=text or ""
        keys=("天气","几度","多少度","温度","下雨","下雪","冷不冷","热不热")
        city=any(c in t for c in CITIES)
        return any(k in t for k in keys) or (city and ("冷" in t or "热" in t or "气温" in t))
    def run(self, text, ctx=None):
        ctx=ctx or {}
        city=ctx.get("city") or "武汉"
        for c in CITIES:
            if c in text: city=c; break
        txt=fetch(city)
        if not txt: return ToolResult(self.name,False,"天气暂时查不到，不要猜具体度数。","open-meteo")
        return ToolResult(self.name,True,txt,"open-meteo")
