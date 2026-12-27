"""单人内测入口：本地网页。鉴权/校验/限流全部复用 interfaces.http_api，不再自己写一套。"""
from __future__ import annotations
import argparse, json, os, re, secrets, sys
from http.server import ThreadingHTTPServer
from pathlib import Path
D=Path(__file__).resolve().parent; sys.path.insert(0,str(D))
import interfaces.http_api as api
from domain.memory import get_state, update_state, drop_session

SESSION="beta-2026-11-30"
SEED={"relationship_stage":"1","familiarity":"0.35","trust":"0.30","stage_mode":"simulated",
      "relationship_bg":"认识三周，常聊日常；知道她在武汉读书、他在外地；没见过面。"}
HTML=r'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>小满 · 内测</title><style>
:root{--ink:#22201d;--muted:#6b6459;--paper:#fbf8f1;--line:#ded5c5;--her:#fffdf8;--me:#2f5d50}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB",sans-serif}
.wrap{max-width:760px;margin:0 auto;height:100vh;display:flex;flex-direction:column;padding:18px 16px 12px}
header{border-bottom:1px solid var(--line);padding-bottom:12px;display:flex;justify-content:space-between;align-items:flex-end}
h1{font-size:22px;margin:0 0 4px}.sub{font-size:12px;color:var(--muted)}.tag{font-size:11px;border:1px solid var(--line);border-radius:999px;padding:4px 9px;color:var(--muted);background:#fff}
#log{flex:1;overflow:auto;padding:18px 2px;scroll-behavior:smooth}
.msg{display:flex;margin:9px 0}.msg.me{justify-content:flex-end}.bubble{max-width:82%;padding:10px 13px;border-radius:14px;line-height:1.65;font-size:15px;white-space:pre-wrap;background:var(--her);border:1px solid var(--line)}
.me .bubble{background:var(--me);color:#fff;border-color:var(--me);border-bottom-right-radius:4px}.her .bubble{border-bottom-left-radius:4px}
.meta{font-size:10px;color:var(--muted);margin:5px 4px 0}.me .meta{text-align:right}
form{display:flex;gap:8px;border-top:1px solid var(--line);padding-top:12px}input{flex:1;border:1px solid var(--line);border-radius:12px;padding:12px;font-size:15px;background:#fff;outline:none}button{border:0;background:var(--me);color:#fff;border-radius:12px;padding:0 18px;font-size:14px;cursor:pointer}button:disabled{opacity:.5}
footer{font-size:10.5px;color:var(--muted);text-align:center;padding-top:8px}.hint{font-size:11.5px;color:var(--muted);margin:0 0 10px}
</style></head><body><div class="wrap">
<header><div><h1>小满 · 内测</h1><div class="sub">单人测试｜不是正式前端｜不会接 QQ</div></div><span class="tag" id="stage">读取中</span></header>
<p class="hint">随便聊。被问“记得吗/上次”时，重点看她会不会编。</p>
<div id="log"></div>
<form id="f"><input id="q" autocomplete="off" placeholder="跟她说句话…" maxlength="500"><button id="send">发</button></form>
<footer>测试会话：__SESSION__　｜　回复会写进本地 trace</footer>
</div><script>
const TOK='__TOKEN__';
const log=document.getElementById('log'), q=document.getElementById('q'), send=document.getElementById('send'), stage=document.getElementById('stage');
const auth={headers:{'Content-Type':'application/json','Authorization':'Bearer '+TOK}};
let seenTasks=new Set();
function add(role,text){const row=document.createElement('div');row.className='msg '+(role==='me'?'me':'her');const b=document.createElement('div');b.className='bubble';b.textContent=text;const m=document.createElement('div');m.className='meta';m.textContent=role==='me'?'你':'小满';const box=document.createElement('div');box.appendChild(b);box.appendChild(m);row.appendChild(box);log.appendChild(row);log.scrollTop=log.scrollHeight;}
function rid(){return 'beta-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,10);}
async function ackTask(id){try{const r=await fetch('/api/task/ack',{method:'POST',headers:auth.headers,body:JSON.stringify({id:id,ok:true})});return r.ok;}catch(e){return false;}}
async function pending(){try{const r=await fetch('/api/pending',auth);const d=await r.json();for(const t of (d.tasks||[])){if(seenTasks.has(t.id))continue;if(await ackTask(t.id)){seenTasks.add(t.id);add('her',t.text);}}}catch(e){}}
async function refresh(){try{const r=await fetch('/api/state',auth);const d=await r.json();stage.textContent='stage '+(d.state?.relationship_stage??'?')+' · '+(d.state?.stage_mode??'?')+' · '+(d.state?.message_count??0)+' 条';}catch(e){stage.textContent='离线';}}
async function submit(e){e.preventDefault();const text=q.value.trim();if(!text)return;q.value='';add('me',text);send.disabled=true;try{const r=await fetch('/api/chat',{method:'POST',headers:auth.headers,body:JSON.stringify({message:text,request_id:rid()})});const d=await r.json();if(!r.ok)throw new Error(d.error||'请求失败');add('her',d.reply);refresh();}catch(err){add('her','（连接断了：'+err.message+'）');}finally{send.disabled=false;q.focus();}}
document.getElementById('f').addEventListener('submit',submit);refresh();pending();setInterval(refresh,30000);setInterval(pending,30000);q.focus();
</script></body></html>'''

class BetaHandler(api.Handler):
    """固定用内测会话；页面本身不需要 token，token 只嵌在页面里给 JS 用。"""
    def _parse(self):
        # 内测页面固定用内测会话，并沿用原来的直出行为；
        # 直出仍要过服务端的通道白名单（main() 会把内测会话加进去），不自己开后门。
        req=dict(super()._parse(), session_id=SESSION, direct=True)
        req["direct_denied"]=not api.DIRECT_SESSIONS_RE.fullmatch(SESSION)
        if req["direct_denied"]: req["direct"]=False
        return req
    def _parse_ack(self):
        tid,ok,_sid,error=super()._parse_ack()
        return tid,ok,SESSION,error
    def do_GET(self):
        from urllib.parse import urlparse
        path=urlparse(self.path).path
        if path in ("/","/index.html"):
            token=json.dumps(api.TOKEN).replace("<","\\u003c").replace(">","\\u003e")
            page=HTML.replace("__TOKEN__",token).replace("__SESSION__",SESSION)
            return self._send_raw(200,page.encode("utf-8"),"text/html; charset=utf-8")
        if path=="/api/pending":
            self.path="/api/pending?session_id="+SESSION
        elif path=="/api/state":
            self.path="/api/state?session_id="+SESSION
        return super().do_GET()

def main(argv=None):
    ap=argparse.ArgumentParser()
    ap.add_argument("--port",type=int,default=8800)
    ap.add_argument("--token",default="",help="不给就每次启动随机生成一个（页面会自动带上）")
    ap.add_argument("--reset",action="store_true",help="清掉内测会话的状态/事件，从种子重来")
    a=ap.parse_args(argv)
    token=(a.token or os.environ.get("XIAOMAN_BETA_TOKEN","") or secrets.token_urlsafe(16)).strip()
    api.TOKEN=token; api.ALLOW_ORIGIN=""
    # direct 默认只给 QQ 通道；内测页面要 direct 就得在这里显式开口子，不去改服务端默认值
    api.DIRECT_SESSIONS_RE=re.compile(rf"(?:{re.escape(SESSION)}|qq_[A-Za-z0-9_-]{{1,60}})")
    if a.reset:
        drop_session(SESSION)
    s=get_state(SESSION)
    if s.get("message_count","0")=="0" and not s.get("relationship_bg"):
        update_state(SEED, SESSION)
    srv=ThreadingHTTPServer(("127.0.0.1",a.port),BetaHandler)
    print(f"http://127.0.0.1:{a.port}　会话 {SESSION}　token {token}", flush=True)
    srv.serve_forever()

if __name__=="__main__": main()
