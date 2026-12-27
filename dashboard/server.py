"""本地动态看板：/ 页面 + /api/status；只读项目。"""
from __future__ import annotations
import argparse, json, sys, traceback, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard.collect import collect

HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>小满 v4.0 · 项目看板</title>
<style>
:root{--ink:#25221e;--muted:#837a6c;--paper:#f7f1e6;--card:#fffdf8;--line:#e0d5c4;--green:#3f7d5a;--amber:#b67c16;--red:#a83f32;--blue:#4f6d80}
*{box-sizing:border-box}html,body{margin:0;background:var(--paper);color:var(--ink);font:14px/1.65 -apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB",sans-serif}
.wrap{max-width:1240px;margin:0 auto;padding:28px 22px 54px}
header{display:flex;justify-content:space-between;align-items:flex-start;gap:20px;padding-bottom:20px;border-bottom:1px solid var(--line)}
h1{font:600 30px/1.15 "Songti SC","STSong",serif;margin:0 0 8px}
.phase{display:inline-flex;align-items:center;gap:7px;border:1px solid var(--line);background:#fff;border-radius:99px;padding:5px 11px;font-size:12px;color:var(--muted)}
.phase i{width:7px;height:7px;border-radius:50%;background:var(--green);box-shadow:0 0 0 4px rgba(63,125,90,.12)}
.sub{color:var(--muted);font-size:13px;margin-top:8px}
.actions{display:flex;flex-direction:column;align-items:flex-end;gap:7px;font-size:11px;color:var(--muted)}
button{border:1px solid var(--line);background:#fff;color:var(--ink);border-radius:99px;padding:7px 13px;font:inherit;font-size:12px;cursor:pointer}
button:hover{border-color:#b9a88f}
.chips{display:grid;grid-template-columns:repeat(6,1fr);gap:8px;margin:16px 0 22px}
.chip{display:flex;align-items:center;gap:7px;background:#fffdf8;border:1px solid var(--line);border-radius:11px;padding:9px 11px;font-size:11.5px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.chip i{width:7px;height:7px;border-radius:50%;flex:0 0 7px;background:var(--green)}.chip.bad i{background:var(--red)}.chip.warn i{background:var(--amber)}
.grid{display:grid;grid-template-columns:1.35fr .65fr;gap:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:17px 18px;box-shadow:0 1px 0 rgba(80,60,30,.02)}
.stackGrid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:16px}
.stack{border-top:3px solid var(--green);background:var(--card);border:1px solid var(--line);border-radius:14px;padding:15px 16px;position:relative}
.stack.web{border-top-color:var(--blue)}
.stack h3{margin:0 0 2px;font-size:16px}.stack .tag{font-size:10.5px;color:var(--muted);letter-spacing:.08em}
.stack .big{font:600 28px/1.2 "Songti SC",serif;margin:10px 0 2px}.stack .small{font-size:11.5px;color:var(--muted)}
.stack .rows{margin-top:10px;border-top:1px solid var(--line);padding-top:8px;display:grid;grid-template-columns:1fr 1fr;gap:4px 10px;font-size:11.5px;color:var(--muted)}
.stack .rows b{color:var(--ink);font-weight:600}
h2{font-size:13px;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);margin:22px 0 9px}
.kv{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.metric{background:#fbf6ec;border:1px solid #eadfce;border-radius:12px;padding:11px 12px}
.metric .k{font-size:10.5px;color:var(--muted);letter-spacing:.08em}.metric .v{font:600 22px/1.3 "Songti SC",serif;margin-top:2px}.metric .s{font-size:11px;color:var(--muted)}
.bar{margin:10px 0}.bar .top{display:flex;justify-content:space-between;font-size:11.5px;color:var(--muted);margin-bottom:4px}.bar .track{height:7px;background:#eee5d7;border-radius:99px;overflow:hidden}.bar .fill{height:100%;border-radius:99px;background:linear-gradient(90deg,#b38a65,#5d7b65);transition:width .8s cubic-bezier(.2,.8,.2,1)}
.issue{display:grid;grid-template-columns:9px 1fr;gap:10px;padding:11px 0;border-bottom:1px dashed #e4d8c7}.issue:last-child{border-bottom:0}
.issue .dot{width:8px;height:8px;border-radius:50%;margin-top:6px}.red{background:var(--red)}.yellow{background:var(--amber)}.green{background:var(--green)}
.issue h4{margin:0;font-size:13px}.issue p{margin:2px 0 0;font-size:11.5px;color:var(--muted)}.issue .fix{color:var(--ink);font-size:11.5px;margin-top:3px}
.commit{display:flex;gap:9px;padding:8px 0;border-bottom:1px dashed #e7ddce;font-size:11.5px}.commit:last-child{border:0}.commit code{color:var(--muted);font-size:10.5px;white-space:nowrap}.commit span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.next{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.next .card{padding:13px 14px}.next b{font-size:13px}.next p{font-size:11.5px;color:var(--muted);margin:5px 0 0}
footer{margin-top:24px;padding-top:12px;border-top:1px solid var(--line);color:var(--muted);font-size:10.5px;display:flex;justify-content:space-between;gap:10px}
.refresh{font-size:10.5px;color:var(--muted)}
@media(max-width:900px){.chips{grid-template-columns:repeat(3,1fr)}.grid{grid-template-columns:1fr}.stackGrid{grid-template-columns:1fr}.next{grid-template-columns:1fr}h1{font-size:24px}}
body.embed header,body.embed footer{display:none!important}body.embed .wrap{padding-top:12px;padding-bottom:26px}
</style></head><body><div class="wrap">
<header>
 <div><h1>小满 v4.0 · 项目看板</h1><div class="phase"><i></i><span id="phase">读取中</span></div><div class="sub" id="summary">正在读取项目数据…</div></div>
 <div class="actions"><span id="stamp">—</span><button onclick="load()">刷新</button><span class="refresh" id="countdown">15s 后自动刷新</span></div>
</header>
<div class="chips" id="chips"></div>
<div class="grid">
 <div>
  <div class="stackGrid" id="stacks"></div>
  <div class="card"><h2 style="margin-top:0">进度</h2><div id="bars"></div></div>
  <h2>问题与风险</h2><div class="card" id="issues"></div>
 </div>
 <div>
  <div class="kv" id="metrics"></div>
  <h2>最近提交</h2><div class="card" id="commits"></div>
  <h2>下一步</h2><div class="next" id="next"></div>
 </div>
</div>
<footer><span>只读看板 · 不修改代码/数据库 · 数据来自项目文件与端口探测</span><span id="source">—</span></footer>
</div>
<script>
if(location.search.includes('embed=1'))document.body.classList.add('embed');
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const dot=l=>l==='red'?'red':l==='yellow'?'yellow':'green';
let timer=null;
async function load(){
 try{
  const r=await fetch('/api/status?ts='+Date.now()); const d=await r.json();
  document.getElementById('phase').textContent=d.phase;
  document.getElementById('summary').textContent=d.summary;
  document.getElementById('stamp').textContent='更新 '+d.generated_at;
  document.getElementById('source').textContent='Git '+d.git.branch+' · '+d.git.last;
  const svc=d.services||{};
  const items=[['QQ API',svc.qq_api],['QQ adapter',svc.qq_adapter],['Web API',svc.web_api],['Web 页面',svc.web_ui],['NapCat 3001',svc.napcat_http],['NapCat 6099',svc.napcat_web]];
  document.getElementById('chips').innerHTML=items.map(([n,ok])=>`<div class="chip ${ok?'':'bad'}"><i></i>${esc(n)}</div>`).join('');
  document.getElementById('stacks').innerHTML=(d.stacks||[]).map((s,i)=>`<div class="stack ${i?'web':''}"><div class="tag">${esc(s.name)}</div><h3>${esc(s.db)}</h3><div class="big">stage ${esc(s.state)}</div><div class="small">${esc(s.mode)} · ${s.ok?'在线':'离线'}</div><div class="rows"><span>API <b>${esc(s.api)}</b></span><span>${esc(s.extra)}</span><span>消息 <b>${esc((i?d.web:d.qq)?.counts?.messages??'?')}</b></span><span>事实 <b>${esc((i?d.web:d.qq)?.counts?.entities??'?')}</b></span></div></div>`).join('');
  document.getElementById('bars').innerHTML=(d.dimensions||[]).map(x=>`<div class="bar"><div class="top"><span>${esc(x.name)}</span><span>${x.value}%</span></div><div class="track"><div class="fill" style="width:${Math.max(0,Math.min(100,x.value))}%"></div></div></div>`).join('');
  const q=d.qq||{}, w=d.web||{}, t=d.tests||{};
  document.getElementById('metrics').innerHTML=[
    ['自检',t.ok?t.count+' 项':'失败',t.ok?'全部通过':(t.tail||'')],
    ['未提交',d.git.dirty+' 个',d.git.dirty?'需要收口':'干净'],
    ['她的消息',q.counts?.messages??'?','QQ 正式'],
    ['他的事实',q.counts?.his_facts??'?','owner 共享'],
    ['待回访',q.counts?.tasks_pending??'?','tasks pending'],
    ['会话数',q.counts?.sessions??'?','session_state'],
  ].map(([k,v,s])=>`<div class="metric"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div><div class="s">${esc(s)}</div></div>`).join('');
  document.getElementById('issues').innerHTML=(d.issues||[]).map(i=>`<div class="issue"><div class="dot ${dot(i.level)}"></div><div><h4>${esc(i.title)}</h4><p>${esc(i.why)}</p><div class="fix">下一步：${esc(i.fix)}</div><p>证据：${esc(i.evidence)}</p></div></div>`).join('');
  document.getElementById('commits').innerHTML=(d.git.commits||[]).map(c=>`<div class="commit"><code>${esc(c.hash)}</code><span>${esc(c.when)} · ${esc(c.subject)}</span></div>`).join('');
  document.getElementById('next').innerHTML=(d.next||[]).map(n=>`<div class="card"><div class="k">${esc(n.id)} · ${esc(n.status)}</div><b>${esc(n.title)}</b><p>${esc(n.detail)}</p></div>`).join('');
  let left=15; document.getElementById('countdown').textContent=left+'s 后自动刷新';
  clearInterval(timer); timer=setInterval(()=>{left--; if(left<=0){load();left=15;} document.getElementById('countdown').textContent=left+'s 后自动刷新';},1000);
 }catch(e){document.getElementById('summary').textContent='看板读取失败：'+e.message;}
}
load();
</script></body></html>'''

class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        b=body.encode("utf-8")
        self.send_response(code); self.send_header("Content-Type",ctype); self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path.startswith("/api/status"):
            try: self._send(200,json.dumps(collect(),ensure_ascii=False))
            except Exception:
                traceback.print_exc(file=sys.stderr); self._send(500,'{"error":"internal_error"}')
        elif self.path=="/" or self.path.startswith("/index"):
            self._send(200,HTML,"text/html; charset=utf-8")
        else: self._send(404,'{"error":"not_found"}')
    def log_message(self,*a): pass

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--port",type=int,default=8799); ap.add_argument("--open",action="store_true")
    a=ap.parse_args(); srv=ThreadingHTTPServer(("127.0.0.1",a.port),H)
    url=f"http://127.0.0.1:{a.port}"
    if a.open: webbrowser.open(url)
    print(url); srv.serve_forever()
if __name__=="__main__": main()
