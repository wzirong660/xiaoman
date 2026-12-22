"""小满 RSI 检测台：只读本地文件；/ 页面、/api/status、/doc/<白名单>。
只绑 127.0.0.1；不写库、不训练、不调 LLM、不发 QQ。
"""
from __future__ import annotations
import argparse, json, sys, traceback, urllib.parse, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dashboard.rsi_collect import collect, doc_text  # noqa: E402

HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>小满 RSI 检测台</title>
<style>
:root{--ink:#25221e;--muted:#837a6c;--paper:#f5efe3;--card:#fffdf8;--line:#e0d5c4;--green:#3f7d5a;--amber:#b67c16;--red:#a83f32;--blue:#4f6d80;--violet:#6b5a8e}
*{box-sizing:border-box}html,body{margin:0;background:var(--paper);color:var(--ink);font:14px/1.65 -apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB",sans-serif}
.wrap{max-width:1280px;margin:0 auto;padding:26px 22px 56px}
header{display:flex;justify-content:space-between;align-items:flex-start;gap:20px;padding-bottom:16px;border-bottom:1px solid var(--line)}
.eyebrow{font-size:11px;letter-spacing:.16em;color:var(--muted);text-transform:uppercase}
h1{font:600 31px/1.15 "Songti SC","STSong",serif;margin:4px 0 7px}
.sub{color:var(--muted);font-size:12.5px}.right{display:flex;flex-direction:column;align-items:flex-end;gap:7px;font-size:11.5px;color:var(--muted);white-space:nowrap}
button,a.btn{border:1px solid var(--line);background:#fff;color:var(--ink);border-radius:99px;padding:6px 12px;font:inherit;font-size:12px;cursor:pointer;text-decoration:none}
button:hover,a.btn:hover{border-color:#b9a88f}
.note{margin:14px 0 18px;padding:11px 14px;border:1px solid var(--line);background:#fffdf8;border-radius:12px;font-size:12.5px;color:#5d5548}
.note b{color:var(--ink)} .note .ph{color:var(--blue)}
.badge{display:inline-block;font-size:11px;border-radius:99px;padding:2px 9px;background:#f3ead8;border:1px solid #e4d3b3;color:#7a5a1f;white-space:nowrap}
.approvals{margin:0 0 16px}
.approvals:empty{display:none}
.appr-head{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;font-size:13px;font-weight:600;margin-bottom:7px}
.appr-head b{color:var(--amber)} .appr-head span{font-weight:400;font-size:11.5px;color:var(--muted)}
.appr{border:1px solid #ead6a8;background:#fffaf0;border-radius:12px;padding:10px 12px;margin-bottom:7px}
.appr .t{font-weight:600;font-size:12.5px}.appr .why{font-size:11.5px;color:#5d5548;margin-top:4px}
.appr .rec{font-size:11.5px;color:#3f7d5a;margin-top:5px}
.appr .ch{display:flex;flex-wrap:wrap;gap:6px;margin-top:7px}.appr .ch span{font-size:11px;border:1px solid #e4d3b3;background:#fff;border-radius:99px;padding:2px 8px;color:#5d5548}
.stages{display:grid;grid-template-columns:repeat(8,1fr);gap:8px;margin-bottom:16px}
.stage{border:1px solid var(--line);background:#fffdf8;border-radius:12px;padding:9px 10px;min-height:74px}
.stage .nm{font-size:12px;font-weight:600;margin-bottom:4px}.stage .no{font-size:10.5px;color:var(--muted);line-height:1.45}
.dot{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:5px;background:var(--muted)}
.done .dot{background:var(--green)}.pilot .dot{background:var(--amber)}.blocked .dot{background:var(--red)}.pending .dot{background:#b9ae9c}
.done{border-color:#c9dccd}.pilot{border-color:#ead6a8}.blocked{border-color:#e5c3bc}.pending{opacity:.82}
.kpis{display:grid;grid-template-columns:repeat(7,1fr);gap:9px;margin-bottom:18px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:13px;padding:11px 12px}
.kpi .k{font-size:10.5px;color:var(--muted);letter-spacing:.03em}.kpi .v{font:600 22px/1.1 "Songti SC",serif;margin:5px 0 2px}.kpi .s{font-size:10.5px;color:var(--muted)}
.grid2{display:grid;grid-template-columns:1.08fr .92fr;gap:14px;margin-bottom:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:15px;padding:15px 16px;min-width:0}
.card h2{font:600 18px/1.3 "Songti SC",serif;margin:0 0 3px}.card .hint{color:var(--muted);font-size:11.5px;margin-bottom:10px}
.chips{display:flex;flex-wrap:wrap;gap:6px}.tag{font-size:11px;border:1px solid var(--line);border-radius:99px;padding:2px 8px;background:#fff;color:#5d5548}
.tag.pri{background:#f3ead8;border-color:#e4d3b3}.tag.bad{color:var(--red);border-color:#e5c3bc}.tag.ok{color:var(--green);border-color:#c9dccd}
.kv{display:grid;grid-template-columns:84px 1fr;gap:5px 9px;font-size:12.5px;margin:8px 0}.kv .k{color:var(--muted)}
.list{margin:6px 0 0;padding-left:17px;font-size:12.5px}.list li{margin:3px 0}
table{width:100%;border-collapse:collapse;font-size:11.8px}th{text-align:left;color:var(--muted);font-weight:500;padding:5px 6px;border-bottom:1px solid var(--line);white-space:nowrap}
td{padding:6px;border-bottom:1px solid #eee5d7;vertical-align:top}tr:last-child td{border-bottom:none}
td.why{min-width:140px;color:#4e473c}.num{font-variant-numeric:tabular-nums;white-space:nowrap}
.think{display:block;margin-top:4px;color:#6b6255;font-size:11px;line-height:1.55;white-space:pre-wrap}
.bars{display:flex;flex-direction:column;gap:6px;margin-top:7px}.bar{display:flex;align-items:center;gap:8px;font-size:11.5px}.bar .lb{width:140px;color:#4e473c}.bar .tr{flex:1;height:7px;background:#efe6d6;border-radius:99px;overflow:hidden}.bar .fl{height:100%;background:var(--blue);border-radius:99px}.bar .n{width:24px;text-align:right;color:var(--muted)}
.two{display:grid;grid-template-columns:1fr 1fr;gap:8px}.mini{border:1px solid var(--line);border-radius:11px;padding:8px 10px;background:#fff}
.mini .k{font-size:10.5px;color:var(--muted)}.mini .v{font:600 16px/1.3 "Songti SC",serif;margin-top:2px}.mini .s{font-size:10.5px;color:var(--muted)}
.gate{display:flex;gap:7px;align-items:flex-start;font-size:12px;margin:5px 0}.gate i{flex:0 0 auto;margin-top:6px}
pre.doc{display:none}.docbox{max-height:260px;overflow:auto;border:1px solid var(--line);border-radius:11px;padding:10px;background:#fff;font:12px/1.6 ui-monospace,SFMono-Regular,Menlo,monospace;white-space:pre-wrap}
.commit{display:flex;gap:8px;font-size:11.5px;padding:4px 0;border-bottom:1px dashed #eadfce}.commit:last-child{border:none}.commit code{color:var(--blue)}
.svc{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.svc .tag{font-size:10.5px}
details{margin-top:8px}summary{cursor:pointer;font-size:12px;color:var(--blue)}
footer{color:var(--muted);font-size:11px;margin-top:22px;border-top:1px solid var(--line);padding-top:11px;display:flex;justify-content:space-between;gap:10px}
body.embed header,body.embed footer{display:none!important}body.embed .wrap{padding-top:12px;padding-bottom:26px}body.embed .note{margin-top:4px}
@media(max-width:980px){.stages{grid-template-columns:repeat(4,1fr)}.kpis{grid-template-columns:repeat(3,1fr)}.grid2{grid-template-columns:1fr}.two{grid-template-columns:1fr 1fr}}
@media(max-width:600px){.stages{grid-template-columns:repeat(2,1fr)}.kpis{grid-template-columns:repeat(2,1fr)}header{flex-direction:column}.right{align-items:flex-start}}
</style></head><body><div class="wrap">
<header>
 <div><div class="eyebrow">余小满 · Recursive Self-Improvement · v4.0</div><h1>RSI 检测台</h1>
 <div class="sub">本机只读 · 开发端看全部 · 日常聊天不展示这些</div></div>
 <div class="right"><div id="stamp">读取中…</div><div id="approval-badge"></div><div><button onclick="load()">刷新</button> <a class="btn" href="http://127.0.0.1:8799" target="_blank" rel="noopener">项目看板</a></div><div id="countdown"></div></div>
</header>
<div class="note"><b>RSI 不是模型自己改代码</b>，是：白天的经验 → 夜里整理/挑选 → 训练 → 盲评 → 过闸 → 回滚/上线；人类闸口不交。当前：<span class="ph" id="phase"></span></div>
<section class="approvals" id="approvals"></section>
<div class="hint" id="approval-how" style="display:none"></div>
<div class="stages" id="stages"></div>
<div class="kpis" id="kpis"></div>
<div class="grid2">
 <section class="card"><h2>① 生活思考：A / B / O / S / W / π</h2><div class="hint" id="j-hint"></div>
  <div id="j-stable"></div><div class="bars" id="j-bars"></div>
  <details open><summary>最近一轮输出（API pro teacher）</summary><div id="j-table"></div></details>
  <details open><summary>真实聊天 · 影子思考（只记录，不改回复）</summary><div class="hint" id="shadow-hint"></div><div id="shadow-table"></div></details>
  <details><summary>更早一轮</summary><div id="j-old"></div></details>
  <div class="hint" style="margin-top:10px">输出只作开发端审阅；日常聊天她只说选了什么，不汇报内部权重。</div>
 </section>
 <section class="card"><h2>小模型 / 训练</h2><div class="hint" id="t-hint"></div>
  <div class="two" id="t-mini"></div>
  <div class="kv" id="t-kv"></div>
  <div class="hint" style="margin-top:8px" id="t-note"></div>
 </section>
</div>
<div class="grid2">
 <section class="card"><h2>语气 / 经验数据</h2><div class="hint">公开人类只学节奏；真实聊天是她的声音；private 只本机</div>
  <div class="two" id="d-mini"></div><div class="bars" id="d-bars"></div>
  <div class="hint" style="margin-top:9px" id="d-find"></div>
  <details><summary>丢弃原因 / 隐私</summary><div class="kv" id="d-kv"></div></details>
 </section>
 <section class="card"><h2>RSI 四出口 & 闸门</h2><div class="hint">夜间整理把经验分到记忆/判断/挑选/梦；梦不进事实</div>
  <div id="loop"></div><div class="gate" style="margin-top:8px"><i class="dot done"></i><span>人工闸口：权限/底线/人设/发 adapter 必须你点头</span></div>
  <div class="hint" style="margin-top:8px">下一步（未开始）</div><div id="next" class="list"></div>
 </section>
</div>
<div class="grid2">
 <section class="card"><h2>资料</h2><div class="hint">点开是原始 Markdown（只读）</div><div id="docs"></div>
  <div class="hint" style="margin-top:10px">当前阶段</div><div class="list" id="phase-list"></div>
 </section>
 <section class="card"><h2>版本 / 运行</h2><div class="hint" id="g-hint"></div><div id="commits"></div><div class="svc" id="svc"></div>
  <div class="hint" style="margin-top:9px">边界</div><div class="list" id="bound"></div>
 </section>
</div>
<footer><span>只读 · 127.0.0.1 · 不写库/不训练/不调 LLM/不发 QQ</span><span id="foot"></span></footer>
</div>
<script>
if(location.search.includes('embed=1'))document.body.classList.add('embed');
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pct=v=>v==null?'—':Math.round(v)+'%';
const num=v=>v==null?'—':v;
let timer=null;
function dots(state){return state==='done'?'done':state==='pilot'?'pilot':state==='blocked'?'blocked':'pending';}
function fmtChoices(rows){ if(!rows||!rows.length) return '<div class="hint">暂无</div>'; return rows.map(x=>`<div class="bar"><span class="lb">${esc(x.label)}</span><span class="tr"><span class="fl" style="width:${Math.round(100*x.n/Math.max(...rows.map(y=>y.n)))}%"></span></span><span class="n">${x.n}</span></div>`).join('');}
function fmtShadowTable(rows){ if(!rows||!rows.length) return '<div class="hint">还没有影子记录；下一条真实消息起会出现（XIAOMAN_SHADOW=1）</div>'; return `<table><thead><tr><th>时间 / 来源</th><th>他发</th><th>实际回了</th><th>若按思考 → 选 / 会怎么说</th><th>她在想</th><th>why / 像不像</th></tr></thead><tbody>`+rows.slice().reverse().map(r=>`<tr><td class="num">${esc((r.at||'').slice(5,16))}<br><span class="tag ${r.source==='live'?'ok':'warn'}">${r.source==='live'?'实时':'回放'}</span></td><td>${esc(r.his)}</td><td>${esc(r.actual)}</td><td><b>${esc(r.choice_label||r.choice)}</b><br><span class="tag">${esc(r.choice)}</span>${r.draft?`<span class="think">会发：${esc(r.draft)}</span>`:''}${r.error?`<span class="think" style="color:#a83f32">error: ${esc(r.error)}</span>`:''}</td><td class="why">${esc(r.thinking)}${r.pull?.toward?`<span class="think">想：${esc(r.pull.toward)}；怕：${esc(r.pull.afraid||'')}；卡：${esc(r.pull.hesitation||'')}</span>`:''}</td><td class="why">${esc(r.why)}${r.identity_check?`<span class="think">像不像：${esc(r.identity_check)}</span>`:''}</td></tr>`).join('')+`</tbody></table>`;}
function fmtRunTable(runs){ if(!runs||!runs.length) return '<div class="hint">暂无</div>'; return `<table><thead><tr><th>场景</th><th>temp</th><th>她在想 → 选</th><th>why</th><th>把握</th><th>冲动 / fallback</th></tr></thead><tbody>`+runs.map(r=>`<tr><td>${esc(r.when||r.title)}</td><td class="num">${esc(r.temp)}</td><td><b>${esc(r.choice_label||r.choice)}</b><span class="think">${esc(r.thinking||'（v0.1 没有 thinking）')}</span></td><td class="why">${esc(r.why)}</td><td class="num">${esc(r.confidence)}</td><td>${esc(r.impulse)}${r.fallback?'<br>↳ '+esc(r.fallback):''}</td></tr>`).join('')+`</tbody></table>`;}
async function load(){
 try{
  const r=await fetch('/api/status?ts='+Date.now()); const d=await r.json();
  document.getElementById('stamp').textContent='更新 '+d.generated_at;
  document.getElementById('phase').textContent=d.phase;
  const ap=d.approvals||{};
  const ab=document.getElementById('approval-badge');
  if(ab) ab.innerHTML=ap.pending?`<span class="badge">待你点头 ${ap.pending}</span>`:'';
  const how=document.getElementById('approval-how');
  if(how){how.style.display=ap.pending?'block':'none'; how.textContent=ap.note||'';}
  document.getElementById('approvals').innerHTML=ap.pending?`<div class="appr-head">待你点头 <b>${ap.pending}</b> 件 <span>不用懂技术：回我“都按建议”，或单独说哪条不开；检测台只读，不代你点</span></div>`+(ap.items||[]).map((x,i)=>`<div class="appr"><div class="t">${i+1}. ${esc(x.title)}</div><div class="why">${esc(x.why)}</div>${x.recommend?`<div class="rec">我的建议：${esc(x.recommend)}</div>`:''}<div class="ch">${(x.choices||[]).map(c=>`<span>${esc(c)}</span>`).join('')}</div></div>`).join(''):'';
  document.getElementById('stages').innerHTML=(d.stages||[]).map((s,i)=>`<div class="stage ${dots(s.state)}"><div class="nm"><span class="dot"></span>${esc(s.name)}</div><div class="no">${esc(s.note)}</div></div>`).join('');
  const p=d.pilot?.data||{}, v=d.voice?.counts||{}, j=d.thinking||d.judgment||{};
  const kpis=[['公开语气',v.public??'—','人的节奏；低权重'],['判断输出',j.n_runs??0,'3 场景 × 2 轮'],['pilot 训练',p.train_seconds?p.train_seconds+'s':'—','60 iters / 100 条'],['峰值内存',p.peak_footprint_gb?p.peak_footprint_gb+'GB':'—','48GB 机器'],['可训参数',p.trainable?p.trainable.split(' / ')[0]:'—','LoRA 0.06%'],['curation',d.curation?.rows??0,d.curation?.exists?'已开始':'未开始'],['测试',d.tests?.private?d.tests.private+'/'+d.tests.open:'—','私有/开源']];
  document.getElementById('kpis').innerHTML=kpis.map(([k,val,s])=>`<div class="kpi"><div class="k">${esc(k)}</div><div class="v">${esc(val)}</div><div class="s">${esc(s)}</div></div>`).join('');
  const st=j.stable||{};
  document.getElementById('j-hint').textContent=`思考 v0.2：先想再选；A ${st.version||''}；${j.run_files?.length||0} 轮日志、${j.n_runs||0} 次；影子 ${j.shadow?.n||0} 条（只记录）`;
  document.getElementById('shadow-hint').textContent=`真实聊天里异步跑；不改回复、不写库、不发 QQ；${j.shadow?.n||0} 条（实时 ${(j.shadow?.items||[]).filter(x=>x.source==='live').length} / 回放 ${(j.shadow?.items||[]).filter(x=>x.source==='backfill').length}）`;
  document.getElementById('shadow-table').innerHTML=fmtShadowTable(j.shadow?.items||[]);
  document.getElementById('j-stable').innerHTML=`<div class="kv"><span class="k">她是谁</span><span>${esc(st.who)}</span><span class="k">价值观</span><span class="chips">${(st.values_order||[]).map(x=>`<span class="tag pri">${esc(x)}</span>`).join('')}</span><span class="k">硬处</span><span>${(st.hard_edges||[]).map(x=>esc(x)).join('；')}</span><span class="k">声音</span><span>${(st.voice_core||[]).slice(0,3).map(x=>esc(x)).join('；')}</span></div>`;
  document.getElementById('j-bars').innerHTML=(j.dist||[]).map(x=>`<div><div class="hint" style="margin:6px 0 3px">${esc(x.title)}（n=${x.n}）</div>${fmtChoices(x.choices)}</div>`).join('');
  const groups={}; (j.runs||[]).forEach(x=>{(groups[x.file]=groups[x.file]||[]).push(x)});
  const files=Object.keys(groups).sort().reverse();
  if(files.length){document.getElementById('j-table').innerHTML=fmtRunTable(groups[files[0]]); if(files[1]) document.getElementById('j-old').innerHTML=fmtRunTable(groups[files[1]]);}
  const t=d.pilot||{};
  document.getElementById('t-hint').textContent=(t.data?.machine||'')+' · '+ (t.data?.model||'');
  document.getElementById('t-mini').innerHTML=[['推理',(t.data?.inference_tok_s||[]).join('–')+' tok/s','峰值 '+(t.data?.inference_peak_gb||'?')+'GB'],['训练',(t.data?.train_seconds||'?')+'s','60 iters / 100 条'],['adapter',(t.adapter_mb||0)+'MB','不可用于聊天'],['test loss',t.data?.test_loss??'—','小样本，不作质量结论']].map(([k,val,s])=>`<div class="mini"><div class="k">${esc(k)}</div><div class="v">${esc(val)}</div><div class="s">${esc(s)}</div></div>`).join('');
  document.getElementById('t-kv').innerHTML=[['模型',t.data?.model],['大小/量化',(t.data?.params||'')+' / '+(t.data?.quant||'')],['机器',t.data?.machine],['下载',(t.data?.download_s||'?')+'s（hf-mirror）'],['pilot',(t.data?.train_examples||'?')+' 条 / '+(t.data?.train_tokens_k||'?')+'k tokens'],['ETA',t.data?.eta],['DPO',t.data?.dpo]].map(([k,val])=>`<span class="k">${esc(k)}</span><span>${esc(val)}</span>`).join('');
  document.getElementById('t-note').innerHTML=`adapter：<span class="tag bad">pilot 不可用</span> ${esc(t.data?.adapter_note||'')}`;
  const vc=d.voice?.counts||{};
  document.getElementById('d-mini').innerHTML=[['公开人类',vc.public,'只学节奏'],['她的风格卡',vc.her,'声音种子'],['较早私聊',vc.private_train,'本机；本地训练候选'],['最近 3 天',vc.private_recent_holdout,'留出评测；不进训练']].map(([k,val,s])=>`<div class="mini"><div class="k">${esc(k)}</div><div class="v">${esc(val)}</div><div class="s">${esc(s)}</div></div>`).join('');
  const stats=d.voice?.stats||[];
  document.getElementById('d-bars').innerHTML=stats.map(s=>`<div class="bar"><span class="lb">${esc(s.label)}</span><span class="tr"><span class="fl" style="width:${Math.min(100,s.period_end_pct||0)}%;background:${String(s.label).includes('public')?'var(--red)':String(s.label).includes('recent')?'var(--green)':'var(--blue)'}"></span></span><span class="n">${pct(s.period_end_pct)}</span></div>`).join('');
  document.getElementById('d-find').textContent=d.voice?.key_finding?.text||'';
  document.getElementById('d-kv').innerHTML=`<span class="k">丢弃</span><span>${esc(JSON.stringify(d.voice?.drops||{}))}</span><span class="k">隐私</span><span>${esc(d.voice?.privacy||'')}</span><span class="k">黄金</span><span>${esc(vc.holdout??'—')} 条；humanlike/legal eval 不进训练</span>`;
  document.getElementById('loop').innerHTML=[['A 记忆','summary / facts / threads / review_due / sleep','已有'],['B 判断复盘','choice / gave_up / outcome / 后悔','等生活判断接生产'],['C 挑选 curation','voice / tendency / judgment 候选 + 不选理由','未开始'],['D 梦/重组','synthetic 场景/创意；不进事实','保留；未接 RSI']].map(([n,desc,st])=>`<div class="kv"><span class="k">${esc(n)}</span><span>${esc(desc)} <span class="tag">${esc(st)}</span></span></div>`).join('');
  document.getElementById('next').innerHTML=(d.next||[]).map(n=>`<li><b>${esc(n.n)} ${esc(n.title)}</b> <span class="tag">${esc(n.state)}</span><br><span style="color:var(--muted)">${esc(n.detail)}</span></li>`).join('');
  document.getElementById('docs').innerHTML=(d.docs||[]).filter(x=>x.exists).map(x=>`<div class="commit"><code>${esc(x.label.split(' ')[0])}</code><a href="/doc/${encodeURIComponent(x.name)}" target="_blank" rel="noopener" style="color:var(--blue)">${esc(x.label)}</a></div>`).join('');
  document.getElementById('phase-list').innerHTML=(d.stages||[]).filter(s=>s.state!=='done').map(s=>`<li>${esc(s.name)}：<span class="tag">${esc(s.state)}</span> ${esc(s.note)}</li>`).join('');
  const g=d.git||{}; document.getElementById('g-hint').textContent=`Git ${g.branch||'?'} · ${g.last||''}`+(g.dirty?` · ${g.dirty} 个未提交`:''); document.getElementById('commits').innerHTML=(g.commits||[]).map(c=>`<div class="commit"><code>${esc(c.hash)}</code><span>${esc(c.when)} · ${esc(c.subject)}</span></div>`).join('');
  document.getElementById('svc').innerHTML=(d.services||[]).map(s=>`<span class="tag ${s.up?'ok':'bad'}">${esc(s.name)} ${esc(s.port)} ${s.up?'PID '+esc(s.pid):'离线'}</span>`).join('');
  document.getElementById('bound').innerHTML=(d.boundaries||[]).map(x=>`<li>${esc(x)}</li>`).join('');
  document.getElementById('foot').textContent='RSI = '+d.stages?.filter(s=>s.state==='done').length+'/'+d.stages?.length+' 阶段完成；下一步：⑤ shadow + 补数据';
  let left=30; document.getElementById('countdown').textContent=left+'s 后自动刷新'; clearInterval(timer); timer=setInterval(()=>{left--; if(left<=0){load();left=30;} document.getElementById('countdown').textContent=left+'s 后自动刷新';},1000);
 }catch(e){document.getElementById('stamp').textContent='读取失败：'+e.message;}
}
load();
</script></body></html>'''


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/api/status":
            try:
                self._send(200, json.dumps(collect(), ensure_ascii=False).encode("utf-8"))
            except Exception:
                traceback.print_exc(file=sys.stderr)
                self._send(500, b'{"error":"internal_error"}')
            return
        if u.path in ("/", "/index.html"):
            self._send(200, HTML.encode("utf-8"), "text/html; charset=utf-8")
            return
        if u.path == "/healthz":
            self._send(200, b'{"ok":true}')
            return
        if u.path.startswith("/doc/"):
            name = urllib.parse.unquote(u.path[len("/doc/"):])
            text = doc_text(name)
            if text is None:
                self._send(404, b'{"error":"not_found"}')
            else:
                self._send(200, text.encode("utf-8"), "text/plain; charset=utf-8")
            return
        self._send(404, b'{"error":"not_found"}')

    def do_POST(self):
        self._send(405, b'{"error":"read_only"}')

    def log_message(self, *a):
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8798)
    ap.add_argument("--open", action="store_true")
    a = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    url = f"http://127.0.0.1:{a.port}"
    print(url, flush=True)
    if a.open:
        webbrowser.open(url)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
