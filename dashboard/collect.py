"""项目看板数据：只读当前项目；QQ 正式 / Web 测试双栈。"""
from __future__ import annotations
import json, os, re, socket, sqlite3, subprocess, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QQ_DB = ROOT / "lore.db"
TEST_DB = ROOT / "lore_test.db"

def _run(*a, cwd=ROOT, timeout=8):
    try: return subprocess.run(a, cwd=cwd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception: return ""

def _git():
    branch=_run("git","branch","--show-current") or "?"
    last=_run("git","log","-1","--format=%h %s") or "无提交"
    dirty=[x for x in _run("git","status","--porcelain").splitlines() if x.strip()]
    commits=[]
    raw=_run("git","log","-6","--format=%h|%ad|%s","--date=format:%m-%d %H:%M")
    for line in raw.splitlines():
        p=line.split("|",2)
        if len(p)==3: commits.append({"hash":p[0],"when":p[1],"subject":p[2]})
    return {"branch":branch,"last":last,"dirty":len(dirty),"dirty_files":dirty[:6],"commits":commits}

TEST_TTL=300
_test_cache={"at":0.0,"val":None}
_test_lock=threading.Lock()

def _tests():
    now=time.time()
    if _test_cache["val"] and now-_test_cache["at"]<TEST_TTL:
        return dict(_test_cache["val"],cached=True)
    with _test_lock:
        if _test_cache["val"] and time.time()-_test_cache["at"]<TEST_TTL:
            return dict(_test_cache["val"],cached=True)
        t0=time.time()
        try:
            env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1")
            p=subprocess.run([sys.executable,"-B","-m","unittest","discover","-s","tests","-q"],
                             cwd=ROOT,capture_output=True,text=True,timeout=180,env=env)
            out=(p.stdout or "")+(p.stderr or "")
            m=re.search(r"Ran (\d+) tests?",out)
            val={"ok":p.returncode==0,"count":int(m.group(1)) if m else 0,
                 "seconds":round(time.time()-t0,2),
                 "tail":out.strip().splitlines()[-1] if out.strip() else ""}
        except Exception as e:
            val={"ok":False,"count":0,"seconds":round(time.time()-t0,2),"tail":str(e)[:120]}
        _test_cache.update(at=time.time(),val=val)
        return dict(val)

def _db(path: Path):
    if not path.exists(): return {"ok":False,"path":str(path),"counts":{}}
    try:
        c=sqlite3.connect(f"file:{path}?mode=ro",uri=True)
        def one(sql): return c.execute(sql).fetchone()[0]
        counts={
            "entities":one("select count(*) from entities"),
            "triggers":one("select count(*) from triggers"),
            "events":one("select count(*) from events"),
            "messages":one("select count(*) from messages"),
            "his_facts":one("select count(*) from entities where kind='his_fact' and fact_status='current'"),
            "sessions":one("select count(distinct session_id) from session_state"),
            "tasks_pending":one("select count(*) from tasks where status='pending'"),
            "tasks_done":one("select count(*) from tasks where status='done'"),
        }
        # 选最近活跃的 QQ 会话，没有就用最近 session
        sid=None
        try:
            row=c.execute("select session_id from session_state where session_id like 'qq\\_%' escape '\\' group by session_id order by max(updated) desc limit 1").fetchone()
            if row: sid=row[0]
        except Exception: pass
        if not sid:
            row=c.execute("select session_id from session_state group by session_id order by max(updated) desc limit 1").fetchone()
            sid=row[0] if row else "default"
        st=dict(c.execute("select key,value from session_state where session_id=?",(sid,)).fetchall()) if sid else {}
        c.close()
        return {"ok":True,"path":str(path),"counts":counts,"session":sid,
                "stage":st.get("relationship_stage","?"),"mode":st.get("stage_mode","?"),
                "message_count":st.get("message_count","?"),
                "familiarity":st.get("familiarity","?"),"trust":st.get("trust","?"),
                "activity":st.get("activity","")}
    except Exception as e:
        return {"ok":False,"path":str(path),"error":str(e)[:120],"counts":{}}

def _port(port:int)->bool:
    try:
        with socket.create_connection(("127.0.0.1",port),timeout=.35): return True
    except Exception: return False

def _services():
    return {
        "qq_api":_port(8787),"qq_adapter":_port(6199),
        "web_api":_port(8788),"web_ui":_port(8899),
        "napcat_http":_port(3001),"napcat_web":_port(6099),
    }

def _domain_infra():
    bad=[]
    for p in (ROOT/"domain").glob("*.py"):
        for i,line in enumerate(p.read_text(encoding="utf-8",errors="ignore").splitlines(),1):
            if line.lstrip().startswith(("from infrastructure","import infrastructure")):
                bad.append(f"{p.name}:{i}")
    return bad

def _docs():
    names=["00-项目章程.md","01-当前状态.md","02-开发流程.md","03-运行手册.md","04-架构边界.md","05-决策记录.md","06-风险清单.md","07-上下文包.md","08-路线图.md","09-术语表.md"]
    return {n:(ROOT/"docs"/n).exists() for n in names}

def _issues(git,tests,qq,web,svc,infra):
    out=[]
    if not tests["ok"]: out.append({"level":"red","title":"自检没过","why":"当前代码有测试失败，不能当稳定版。","fix":"先修测试。","evidence":tests.get("tail","")})
    if git["dirty"]: out.append({"level":"yellow","title":f"{git['dirty']} 个文件未提交","why":"没有回滚点；坏了不好退。","fix":"确认后提交。","evidence":"、".join(git["dirty_files"][:3])})
    if infra: out.append({"level":"yellow","title":"domain 仍在 import infrastructure","why":"分层边界被穿透。","fix":"走 ports/repository。","evidence":"、".join(infra[:3])})
    if not qq.get("ok"): out.append({"level":"red","title":"QQ 正式库不可读","why":"正式通道没有数据源。","fix":"检查 lore.db 和启动脚本。","evidence":"lore.db"})
    if not svc["qq_api"]: out.append({"level":"red","title":"QQ API 不在线","why":"8787 没监听，QQ 不会回。","fix":"运行 scripts/start_test_qq.sh。","evidence":"port 8787"})
    if not svc["qq_adapter"]: out.append({"level":"red","title":"QQ adapter 不在线","why":"6199 没监听，收不到 QQ 消息。","fix":"运行 scripts/start_test_qq.sh。","evidence":"port 6199"})
    if not svc["napcat_http"]: out.append({"level":"yellow","title":"NapCat OneBot 3001 不在","why":"可能没登录或没启动。","fix":"重启 NapCat / 扫码。","evidence":"port 3001"})
    if not svc["web_api"]: out.append({"level":"yellow","title":"Web 测试 API 不在线","why":"8899 页面没有测试后端。","fix":"运行 scripts/start_web.sh。","evidence":"port 8788"})
    if not svc["web_ui"]: out.append({"level":"yellow","title":"Web 页面不在线","why":"测试前端没启动。","fix":"运行 scripts/start_web.sh。","evidence":"port 8899"})
    if not web.get("ok"): out.append({"level":"yellow","title":"Web 测试库还没建","why":"测试库缺失，Web 会退回/报错。","fix":"首次启动会自动 build。","evidence":"lore_test.db"})
    # 产品级缺口，不是 bug
    out.append({"level":"yellow","title":"QQ 掉登录不能自动扫码","why":"登录态失效只能本人扫。","fix":"watchdog 推送重登链接。","evidence":"NapCat"})
    out.append({"level":"yellow","title":"direct 没有语义二审","why":"出站只有确定性闸门；人设/语义仍可能飘。","fix":"正式版先靠提示词和真实样本。","evidence":"turn_service"})
    return out

def collect():
    git=_git(); tests=_tests(); qq=_db(QQ_DB); web=_db(TEST_DB); svc=_services(); infra=_domain_infra()
    online=sum([svc["qq_api"],svc["qq_adapter"],svc["web_api"],svc["web_ui"]])
    phase="P0 稳定期" if tests["ok"] else "修复期"
    summary=f"单人测试版 · 服务 {online}/4 在线 · {tests['count']} 项自检"
    dims=[
        {"name":"代码骨架","value":92 if tests["ok"] else 60},
        {"name":"人设","value":85},
        {"name":"记忆","value":50},
        {"name":"关系","value":55},
        {"name":"工具","value":80},
        {"name":"QQ 通道","value":86 if svc["qq_adapter"] else 55},
        {"name":"Web 前端","value":45 if svc["web_ui"] else 20},
        {"name":"产品化","value":30},
    ]
    return {
        "generated_at":time.strftime("%Y-%m-%d %H:%M:%S"),
        "project":"小满 v2","phase":phase,"summary":summary,
        "git":git,"tests":tests,"services":svc,"infra":infra,
        "qq":qq,"web":web,"docs":_docs(),"dimensions":dims,
        "issues":_issues(git,tests,qq,web,svc,infra),
        "next":[
            {"id":"P0","title":"真实陪聊 3–7 天","detail":"观察主动接话、流水账、回访、关系变化；不加功能。","status":"现在"},
            {"id":"P1","title":"语音","detail":"先 ASR 再 TTS；延迟和打断优先。","status":"下一阶段"},
            {"id":"P2","title":"正式前端","detail":"多用户/登录/会话列表；Web 只是测试台。","status":"之后"},
        ],
        "stacks":[
            {"name":"QQ 正式","api":"8787","db":"lore.db","extra":"adapter 6199","state":qq.get("stage","?"),"mode":qq.get("mode","?"),"ok":svc["qq_api"] and svc["qq_adapter"]},
            {"name":"Web 测试","api":"8788","db":"lore_test.db","extra":"页面 8899","state":web.get("stage","?"),"mode":web.get("mode","?"),"ok":svc["web_api"] and svc["web_ui"]},
        ],
    }

if __name__=="__main__":
    print(json.dumps(collect(),ensure_ascii=False,indent=1))
