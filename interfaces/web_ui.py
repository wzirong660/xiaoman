"""本地 Web 前端：静态页面 + 同源 API 代理，浏览器拿不到 token。"""
from __future__ import annotations
import argparse, json, os, sys, urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]; WEB=ROOT/"frontend"
API=os.environ.get("XIAOMAN_API_URL","http://127.0.0.1:8787").rstrip("/")
TOKEN=os.environ.get("XIAOMAN_API_TOKEN","").strip()

class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body: bytes, ctype="application/json; charset=utf-8"):
        self.send_response(code); self.send_header("Content-Type",ctype)
        self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
    def _json(self, code, obj): self._send(code,json.dumps(obj,ensure_ascii=False).encode())
    def _proxy(self, method):
        u=urllib.parse.urlparse(self.path)
        if not u.path.startswith("/api/"):
            return self._json(404,{"error":"not_found"})
        n=int(self.headers.get("Content-Length","0") or 0)
        body=self.rfile.read(n) if n else None
        req=urllib.request.Request(API+self.path,data=body,method=method,
            headers={"Content-Type":"application/json","Authorization":"Bearer "+TOKEN})
        try:
            with urllib.request.urlopen(req,timeout=180) as r:
                data=r.read(); self._send(r.status,data,r.headers.get("Content-Type","application/json"))
        except urllib.error.HTTPError as e:
            self._send(e.code,e.read(),e.headers.get("Content-Type","application/json"))
        except Exception:
            self._json(502,{"error":"api_unavailable"})
    def do_GET(self):
        if urllib.parse.urlparse(self.path).path.startswith("/api/"): return self._proxy("GET")
        path=urllib.parse.urlparse(self.path).path
        if path=="/": path="/index.html"
        p=(WEB/path.lstrip("/")).resolve()
        if WEB not in p.parents and p!=WEB: return self._json(404,{"error":"not_found"})
        if not p.exists() or not p.is_file(): return self._json(404,{"error":"not_found"})
        ctype={"html":"text/html; charset=utf-8","css":"text/css; charset=utf-8","js":"text/javascript; charset=utf-8"}.get(p.suffix.lstrip("."),"application/octet-stream")
        self._send(200,p.read_bytes(),ctype)
    def do_POST(self): self._proxy("POST")
    def log_message(self,*args): pass

def main():
    global API, TOKEN
    ap=argparse.ArgumentParser(); ap.add_argument("--port",type=int,default=8899)
    ap.add_argument("--api",default=API); ap.add_argument("--token",default=TOKEN)
    a=ap.parse_args(); TOKEN=(a.token or "").strip(); API=a.api.rstrip("/")
    if not TOKEN:
        print("缺少 XIAOMAN_API_TOKEN；Web 需要同源代理 token",file=sys.stderr); sys.exit(2)
    srv=ThreadingHTTPServer(("127.0.0.1",a.port),Handler)
    print(f"http://127.0.0.1:{a.port}")
    srv.serve_forever()

if __name__=="__main__": main()
