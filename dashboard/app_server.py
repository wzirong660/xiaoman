"""小满 App 的统一控制台：/、/api/overview、/healthz；只读，不写库。

一个窗口里的四个页：总览 / 聊天 / 思考 / 数据。
- 聊天：iframe http://127.0.0.1:8899/
- 思考：iframe http://127.0.0.1:8798/?embed=1
- 数据：iframe http://127.0.0.1:8799/?embed=1
总览聚合 RSI collect + 项目看板 HTTP（8799）+ 服务端口；不训练、不发 QQ。
"""
from __future__ import annotations
import argparse, json, sys, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dashboard.rsi_collect import collect as rsi_collect  # noqa: E402

HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>小满</title>
<style>
:root{--ink:#25221e;--muted:#837a6c;--paper:#f5efe3;--card:#fffdf8;--line:#e0d5c4;--green:#3f7d5a;--amber:#b67c16;--red:#a83f32;--blue:#4f6d80}
*{box-sizing:border-box}html,body{margin:0;height:100%;background:var(--paper);color:var(--ink);font:14px/1.65 -apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB",sans-serif;overflow:hidden}
.app{height:100vh;display:flex;flex-direction:column}
header{flex:0 0 auto;display:flex;align-items:center;justify-content:space-between;gap:18px;padding:11px 20px;background:rgba(255,253,248,.94);border-bottom:1px solid var(--line);backdrop-filter:blur(10px)}
.brand{display:flex;align-items:baseline;gap:10px;min-width:0}.brand .logo{font:600 25px/1 "Songti SC","STSong",serif;letter-spacing:.02em}.brand .tag{font-size:10.5px;color:var(--muted);letter-spacing:.08em;white-space:nowrap}
nav{display:flex;gap:4px;background:#f0e8d9;border:1px solid var(--line);padding:3px;border-radius:99px}
nav button{border:0;background:transparent;border-radius:99px;padding:5px 14px;font:inherit;font-size:12.5px;color:#5d5548;cursor:pointer;white-space:nowrap}
nav button.on{background:#fff;color:var(--ink);box-shadow:0 1px 4px rgba(80,60,30,.12);font-weight:600}
.right{display:flex;align-items:center;gap:8px;font-size:11px;color:var(--muted);white-space:nowrap}
.badge{display:inline-flex;align-items:center;gap:5px;border:1px solid var(--line);background:#fff;border-radius:99px;padding:2px 8px;font-size:10.5px}
.badge i{width:6px;height:6px;border-radius:50%;background:#b9ae9c}.badge.ok i{background:var(--green)}.badge.bad i{background:var(--red)}
button.ghost{border:1px solid var(--line);background:#fff;border-radius:99px;padding:5px 11px;font:inherit;font-size:11.5px;cursor:pointer}button.ghost:hover{border-color:#b9a88f}
main{flex:1;min-height:0;position:relative}
.view{position:absolute;inset:0;display:none}.view.on{display:block}
#overview{overflow:auto;padding:18px 22px 40px}
.hero{display:flex;justify-content:space-between;align-items:flex-end;gap:18px;margin-bottom:14px}
.hero h1{font:600 25px/1.2 "Songti SC","STSong",serif;margin:0 0 4px}.hero p{margin:0;color:var(--muted);font-size:12px}
.hero .btns{display:flex;gap:7px;flex-wrap:wrap}.hero .btns button{border:1px solid var(--line);background:#fff;border-radius:99px;padding:7px 14px;font:inherit;font-size:12px;cursor:pointer}.hero .btns button.pri{background:var(--ink);color:#fff;border-color:var(--ink)}
.grid{display:grid;grid-template-columns:1.15fr .85fr;gap:13px;margin-bottom:13px}
.card{background:var(--card);border:1px solid var(--line);border-radius:15px;padding:14px 16px;min-width:0}
.card h2{font:600 17px/1.3 "Songti SC",serif;margin:0 0 2px}.card .hint{color:var(--muted);font-size:11.5px;margin-bottom:9px}
.chips{display:flex;flex-wrap:wrap;gap:6px}.tag{font-size:11px;border:1px solid var(--line);border-radius:99px;padding:2px 8px;background:#fff;color:#5d5548;white-space:nowrap}
.tag.ok{color:var(--green);border-color:#c9dccd}.tag.warn{color:var(--amber);border-color:#ead6a8}.tag.bad{color:var(--red);border-color:#e5c3bc}.tag.pri{background:#f3ead8;border-color:#e4d3b3}
.stages{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.st{font-size:10.5px;border:1px solid var(--line);border-radius:8px;padding:4px 7px;background:#fff;color:#5d5548}.st.done{border-color:#c9dccd;color:#3f7d5a}.st.pilot{border-color:#ead6a8;color:#8a6116}.st.blocked{border-color:#e5c3bc;color:#a83f32}
.kv{display:grid;grid-template-columns:86px 1fr;gap:5px 9px;font-size:12.5px;margin:6px 0}.kv .k{color:var(--muted)}
.metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:8px}.metric{border:1px solid var(--line);border-radius:11px;padding:8px 10px;background:#fff}.metric .k{font-size:10.5px;color:var(--muted)}.metric .v{font:600 18px/1.2 "Songti SC",serif;margin-top:2px}.metric .s{font-size:10px;color:var(--muted)}
.next{margin:6px 0 0;padding-left:17px;font-size:12px}.next li{margin:3px 0}
.pending{border:1px solid #ead6a8;background:#fffaf0;border-radius:12px;padding:10px 12px;margin-bottom:10px;font-size:12px}.pending b{color:var(--amber)}
iframe{border:0;width:100%;height:100%;background:#fff}
footer{flex:0 0 auto;display:flex;justify-content:space-between;gap:10px;padding:5px 20px;background:#fffdf8;border-top:1px solid var(--line);font-size:10.5px;color:var(--muted)}
@media(max-width:1000px){.grid{grid-template-columns:1fr}.metrics{grid-template-columns:repeat(2,1fr)}header{gap:8px}.brand .tag{display:none}}
</style></head><body><div class="app">
<header>
 <div class="brand"><span class="logo">余小满</span><span class="tag">一个窗口里的小满 · 4.0</span></div>
 <nav id="tabs"><button data-tab="overview" class="on">总览</button><button data-tab="chat">聊天</button><button data-tab="thinking">思考</button><button data-tab="data">数据</button></nav>
 <div class="right"><span id="badge-pending"></span><span class="badge" id="b-api"><i></i>API</span><span class="badge" id="b-qq"><i></i>QQ</span><span class="badge" id="b-web"><i></i>聊天</span><span class="badge" id="b-rsi"><i></i>RSI</span><span class="badge" id="b-data"><i></i>数据</span><button class="ghost" onclick="refresh()">刷新</button></div>
</header>
<main>
 <section class="view on" id="tab-overview">
  <div id="overview">
   <div class="hero"><div><h1>小满在这里</h1><p id="phase">正在读取…</p></div>
    <div class="btns"><button class="pri" onclick="go('chat')">继续聊天</button><button onclick="go('thinking')">看思考 / RSI</button><button onclick="go('data')">看数据台</button></div></div>
   <div id="pending-box"></div>
   <div class="grid">
    <section class="card"><h2>小满 · 聊天</h2><div class="hint" id="chat-hint"></div><div id="chat-kv" class="kv"></div></section>
    <section class="card"><h2>RSI · 思考 / 数据 / 训练</h2><div class="hint" id="rsi-hint"></div><div id="rsi-stages" class="stages"></div><div class="metrics" id="rsi-metrics"></div></section>
   </div>
   <div class="grid">
    <section class="card"><h2>数据台</h2><div class="hint" id="data-hint"></div><div id="data-metrics" class="metrics"></div><div id="data-issues" style="margin-top:8px"></div></section>
    <section class="card"><h2>服务 & 下一步</h2><div id="services" class="chips"></div><div class="hint" style="margin-top:9px">接下来</div><ul class="next" id="next-list"></ul></section>
   </div>
  </div>
 </section>
 <section class="view" id="tab-chat"><iframe id="frame-chat" data-src="http://127.0.0.1:8899/" title="小满聊天"></iframe></section>
 <section class="view" id="tab-thinking"><iframe id="frame-thinking" data-src="http://127.0.0.1:8798/?embed=1" title="生活思考与RSI"></iframe></section>
 <section class="view" id="tab-data"><iframe id="frame-data" data-src="http://127.0.0.1:8799/?embed=1" title="数据台"></iframe></section>
</main>
<footer><span>小满 App v4.0 · 只读控制台 · 不写库/不训练/不发 QQ</span><span id="foot-right"></span></footer>
</div>
<script>
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let cur='overview', timer=null;
function go(tab){cur=tab;document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('on',b.dataset.tab===tab));document.querySelectorAll('.view').forEach(v=>v.classList.toggle('on',v.id==='tab-'+tab));const f=document.querySelector('#tab-'+tab+' iframe');if(f&&!f.src)f.src=f.dataset.src;if(tab==='overview')refresh();}
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>go(b.dataset.tab));
function setBadge(id,ok,label){const el=document.getElementById(id);if(!el)return;el.className='badge '+(ok?'ok':'bad');el.innerHTML='<i></i>'+esc(label||el.textContent);}
async function refresh(){
 try{
  const r=await fetch('/api/overview?ts='+Date.now());const d=await r.json();
  const svc={}; (d.services||[]).forEach(s=>svc[s.name]=s);
  const chat=d.chat||{}, rsi=d.rsi||{}, pj=d.project||null;
  document.getElementById('phase').textContent=rsi.phase||'';
  setBadge('b-api', svc['QQ API']?.up, 'API'); setBadge('b-qq', svc['QQ adapter']?.up, 'QQ'); setBadge('b-web', chat.online, '聊天'); setBadge('b-rsi', svc['RSI 检测台']?.up, 'RSI'); setBadge('b-data', svc['项目看板']?.up, '数据');
  const ap=rsi.approvals||{}; document.getElementById('badge-pending').innerHTML=ap.pending?`<span class="tag warn">待你点头 ${ap.pending}</span>`:'';
  document.getElementById('pending-box').innerHTML=ap.pending?`<div class="pending"><b>待你点头 ${ap.pending} 件</b>：在聊天里回我“都按建议”或指定编号。${(ap.items||[]).map((x,i)=>`<div>${i+1}. ${esc(x.title)} — ${esc(x.recommend||'')}</div>`).join('')}</div>`:'';
  document.getElementById('chat-hint').textContent='QQ 正式 + Web 测试；小满在窗口里，聊天记录仍在本地。';
  document.getElementById('chat-kv').innerHTML=`<span class="k">状态</span><span>${chat.online?'在线':'离线（点“继续聊天”，App 会拉起）'}</span><span class="k">API</span><span>${svc['QQ API']?.up?'PID '+esc(svc['QQ API'].pid):'离线'}</span><span class="k">adapter</span><span>${svc['QQ adapter']?.up?'PID '+esc(svc['QQ adapter'].pid):'离线'}</span><span class="k">Web</span><span>${svc['Web 页面']?.up?'PID '+esc(svc['Web 页面'].pid):'离线'}</span>`;
  document.getElementById('rsi-hint').textContent=`生活思考 v0.2 + 夜间 curation + 出向 guard；影子 ${rsi.thinking?.shadow?.n??0} 条（只记录）；只读旁路。`;
  document.getElementById('rsi-stages').innerHTML=(rsi.stages||[]).map(s=>`<span class="st ${esc(s.state)}">${esc(s.name)}</span>`).join('');
  const tc=rsi.curation||{}, th=rsi.thinking||{};
  document.getElementById('rsi-metrics').innerHTML=[['思考输出',th.n_runs??'—','v0.1 + v0.2'],['curation',`${tc.candidate??0}/${tc.holdout??0}/${tc.rejected??0}`,'候选/留出/拒'],['训练','pilot','9B LoRA；adapter 待正式']].map(([k,v,s])=>`<div class="metric"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div><div class="s">${esc(s)}</div></div>`).join('');
  if(pj){
   const q=pj.qq?.counts||{}, t=pj.tests||{};
   document.getElementById('data-hint').textContent='项目看板数据（缓存自 8799）；实时看请点“看数据台”。';
   document.getElementById('data-metrics').innerHTML=[['消息',q.messages??'—','QQ 正式'],['事实',q.his_facts??'—','owner 共享'],['测试',t.private?t.private+'/'+t.open:'—','私有/开源'],['待回访',q.tasks_pending??'—','tasks pending'],['关系 stage',pj.qq?.stage??'—','—'],['未提交',pj.git?.dirty??'—','git']].map(([k,v,s])=>`<div class="metric"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div><div class="s">${esc(s)}</div></div>`).join('');
   document.getElementById('data-issues').innerHTML=(pj.issues||[]).slice(0,3).map(i=>`<div class="hint" style="margin:2px 0">· <b>${esc(i.title||'')}</b>：${esc(i.why||i.fix||'')}</div>`).join('')||'<div class="hint">暂无问题条目</div>';
  }else{
   document.getElementById('data-hint').textContent='数据台未连上（8799 未起或还在读）；App 会尝试拉起。';
   document.getElementById('data-metrics').innerHTML=''; document.getElementById('data-issues').innerHTML='';
  }
  document.getElementById('services').innerHTML=(d.services||[]).map(s=>`<span class="tag ${s.up?'ok':'bad'}">${esc(s.name)} ${esc(s.port)}${s.up?' · '+esc(s.pid):' · 离线'}</span>`).join('')+`<span class="tag ${chat.online?'ok':'bad'}">聊天页 8899${chat.online?' · 在线':' · 离线'}</span>`;
  document.getElementById('next-list').innerHTML=(rsi.next||[]).slice(0,4).map(n=>`<li><b>${esc(n.n)} ${esc(n.title)}</b> <span class="tag">${esc(n.state)}</span></li>`).join('');
  document.getElementById('foot-right').textContent='更新 '+d.generated_at+' · 自动 15s';
  clearInterval(timer); timer=setInterval(()=>{if(cur==='overview')refresh();},15000);
 }catch(e){document.getElementById('phase').textContent='读取失败：'+e.message;}
}
refresh();
</script></body></html>'''


def _project_status():
    try:
        with urllib.request.urlopen("http://127.0.0.1:8799/api/status", timeout=4.0) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def _chat_online():
    try:
        with urllib.request.urlopen("http://127.0.0.1:8899/", timeout=1.5) as r:
            return 200 <= r.status < 400
    except Exception:
        return False


def collect_overview() -> dict:
    rsi = rsi_collect()
    return {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "readonly": True,
        "rsi": {k: rsi.get(k) for k in ("phase", "stages", "approvals", "thinking", "curation", "pilot", "next", "tests")},
        "services": rsi.get("services") or [],
        "chat": {"online": _chat_online(), "url": "http://127.0.0.1:8899/", "thinking_url": "http://127.0.0.1:8798/?embed=1", "data_url": "http://127.0.0.1:8799/?embed=1"},
        "project": _project_status(),
    }


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        b = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/api/overview"):
            try:
                self._send(200, json.dumps(collect_overview(), ensure_ascii=False))
            except Exception:
                self._send(500, '{"error":"internal_error"}')
        elif self.path in ("/", "/index.html"):
            self._send(200, HTML, "text/html; charset=utf-8")
        elif self.path == "/healthz":
            self._send(200, '{"ok":true}')
        else:
            self._send(404, '{"error":"not_found"}')

    def do_POST(self):
        self._send(405, '{"error":"read_only"}')

    def log_message(self, *a):
        pass


def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=8797)
    a = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"http://127.0.0.1:{a.port}", flush=True)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
