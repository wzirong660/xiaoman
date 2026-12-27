"""本地 HTTP 接口，给未来前端调用；不直接暴露数据库。"""
import argparse, hmac, json, os, re, sys, threading, time, traceback
from collections import defaultdict, deque
from urllib.parse import urlparse, parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
D=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(D))
from application.turn_service import reply as turn_reply, DuplicateTurn
from application import dev_service, callbacks
from domain.profiles import PROFILES
from domain.memory import get_state, stage_now, recent_messages, set_delivery
from domain.tasks import ack_task, get_task
from domain import flags
from infrastructure.tools import specs as tool_specs
from infrastructure.bootstrap import configure; configure()

MAX_BODY=8_000_000
MAX_IMAGE=7_000_000
from infrastructure.llm import default_provider as _default_provider
DEFAULT_MODEL=_default_provider()
MODELS=("deepseek","deepseek-pro","deepseek-flash","doubao","doubao-pro")
TOKEN=os.environ.get("XIAOMAN_API_TOKEN","").strip()
ALLOW_ORIGIN=""
RATE=defaultdict(deque)
RATE_LOCK=threading.Lock()
try: RATE_LIMIT=int(os.environ.get("XIAOMAN_RATE_LIMIT","120"))
except ValueError: RATE_LIMIT=120
RATE_WINDOW=60
SESSION_RE=re.compile(r"[A-Za-z0-9_-]{1,80}")
REQUEST_RE=re.compile(r"[A-Za-z0-9._:-]{1,120}")
DEFAULT_LEASE=120
IMAGE_HINTS=("sticker","photo")
# 终稿直出是通道策略，不是客户端开关：默认只有 QQ 通道能用（整串匹配）
DIRECT_SESSIONS_RE=re.compile(os.environ.get("XIAOMAN_DIRECT_SESSIONS", r"^qq_[A-Za-z0-9_-]{1,60}$"))

class BadInput(Exception): pass

class Handler(BaseHTTPRequestHandler):
    def _allowed(self):
        with RATE_LOCK:
            ip=self.client_address[0]
            now=time.time(); q=RATE[ip]
            while q and now-q[0]>RATE_WINDOW: q.popleft()
            if len(q)>=RATE_LIMIT: return False
            q.append(now); return True
    def _auth_ok(self):
        if not TOKEN: return True
        got=self.headers.get("Authorization","")
        return hmac.compare_digest(got, "Bearer "+TOKEN)
    def _send_raw(self, code, data, ctype="application/json; charset=utf-8"):
        self.send_response(code)
        if code != 204:
            self.send_header("Content-Type",ctype)
            self.send_header("Content-Length",str(len(data)))
        if ALLOW_ORIGIN:
            self.send_header("Access-Control-Allow-Origin",ALLOW_ORIGIN)
            self.send_header("Access-Control-Allow-Headers","Content-Type, Authorization")
            self.send_header("Access-Control-Allow-Methods","GET,POST,OPTIONS")
        self.end_headers()
        if code != 204:
            self.wfile.write(data)
    def _send(self, code, obj):
        self._send_raw(code, json.dumps(obj,ensure_ascii=False).encode("utf-8"))
    def do_OPTIONS(self):
        self._send(204,{})
    def do_GET(self):
        if not self._auth_ok(): return self._send(401,{"error":"unauthorized"})
        if not self._allowed(): return self._send(429,{"error":"rate_limited"})
        u=urlparse(self.path)
        if u.path=="/api/health":
            return self._send(200,{"ok":True})
        if u.path=="/api/tools":
            stage=(parse_qs(u.query).get("stage") or [None])[0]
            if stage is not None and not re.fullmatch(r"[0-3]", stage): return self._send(400,{"error":"bad stage"})
            return self._send(200,{"tools":tool_specs(int(stage) if stage is not None else None)})
        if u.path=="/api/history":
            sid=(parse_qs(u.query).get("session_id") or ["default"])[0]
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", sid): return self._send(400,{"error":"bad session_id"})
            try: limit=int((parse_qs(u.query).get("limit") or ["30"])[0])
            except ValueError: return self._send(400,{"error":"bad limit"})
            limit=max(1,min(100,limit))
            return self._send(200,{"session_id":sid,"messages":recent_messages(sid,limit)})
        if u.path in ("/api/state","/api/pending"):
            qs=parse_qs(u.query)
            sid=(qs.get("session_id") or ["default"])[0]
            if not SESSION_RE.fullmatch(sid): return self._send(400,{"error":"bad session_id"})
            if u.path=="/api/state":
                return self._send(200,{"session_id":sid,"state":get_state(sid),"stage":stage_now()})
            try:
                lease=int((qs.get("lease") or [DEFAULT_LEASE])[0])
            except ValueError:
                return self._send(400,{"error":"bad lease"})
            lease=max(30,min(600,lease))
            out=callbacks.collect_due_tasks(sid, lease=lease)
            return self._send(200,{"session_id":sid,"tasks":out,"lease_seconds":lease,"ack_required":True})
        return self._send(404,{"error":"not_found"})
    def _json_body(self):
        try: n=int(self.headers.get("Content-Length","0"))
        except ValueError: raise BadInput("bad content-length")
        if n<=0 or n>MAX_BODY: raise BadInput("bad body")
        try: body=json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception: raise BadInput("bad json")
        if not isinstance(body,dict): raise BadInput("body must be object")
        return body
    def _session_id(self, body):
        session_id=body.get("session_id", "default")
        if session_id is None or session_id == "": session_id="default"
        if not isinstance(session_id,str) or not SESSION_RE.fullmatch(session_id): raise BadInput("bad session_id")
        return session_id
    def _parse(self):
        body=self._json_body()
        his=body.get("message")
        if not isinstance(his,str) or not his.strip(): raise BadInput("message must be a non-empty string")
        his=his.strip()
        history=body.get("history",[])
        if history is None: history=[]
        if not isinstance(history,list): raise BadInput("history must be a list")
        for h in history:
            if not isinstance(h,dict) or h.get("role") not in ("user","assistant") or not isinstance(h.get("content"),str):
                raise BadInput("history items need role(user|assistant) and content")
        session_id=self._session_id(body)
        model=body.get("model") or DEFAULT_MODEL
        if not isinstance(model,str) or model not in MODELS: model=DEFAULT_MODEL
        profile=body.get("profile")
        if profile is not None and (not isinstance(profile,str) or profile not in PROFILES): raise BadInput("unknown profile")
        plain=body.get("plain",False); subtle=body.get("subtle",False); direct=body.get("direct",False)
        if not isinstance(plain,bool) or not isinstance(subtle,bool) or not isinstance(direct,bool): raise BadInput("plain/subtle/direct must be bool")
        # 直出跳过审稿，只给受信通道用；其他会话强制走审稿
        direct_denied=bool(direct) and not DIRECT_SESSIONS_RE.fullmatch(session_id)
        if direct_denied: direct=False
        image=body.get("image")
        if image is not None:
            if not isinstance(image,str) or not image.startswith("data:image/") or len(image)>MAX_IMAGE:
                raise BadInput("bad image")
        image_hint=body.get("image_hint")
        if image_hint in ("", None): image_hint=None
        elif image_hint == "表情包": image_hint="sticker"   # 兼容旧通道写法
        elif not isinstance(image_hint,str) or image_hint not in IMAGE_HINTS or len(image_hint)>20:
            raise BadInput("image_hint must be sticker|photo")
        request_id=body.get("request_id") or ""
        if request_id is None: request_id=""
        if not isinstance(request_id,str) or (request_id and not REQUEST_RE.fullmatch(request_id)): raise BadInput("bad request_id")
        expression_mode=body.get("expression_mode","")
        if not isinstance(expression_mode,str): expression_mode=""
        expression_mode=expression_mode.strip()[:20]
        return {"his":his,"history":history,"model":model,"profile":profile,"plain":plain,"subtle":subtle,
                "session_id":session_id,"request_id":request_id,"direct":direct,"direct_denied":direct_denied,
                "image":image,"image_hint":image_hint,"expression_mode":expression_mode}
    def _parse_ack(self):
        body=self._json_body()
        tid=body.get("id") or body.get("task_id")
        if not isinstance(tid,str) or not SESSION_RE.fullmatch(tid): raise BadInput("bad task id")
        ok=body.get("ok",True)
        if not isinstance(ok,bool): raise BadInput("ok must be bool")
        error=body.get("error","")
        if not isinstance(error,str): raise BadInput("error must be string")
        return tid,ok,self._session_id(body),error[:200]
    def _parse_delivery(self):
        body=self._json_body()
        rid=body.get("request_id") or ""
        if not isinstance(rid,str) or not rid or not REQUEST_RE.fullmatch(rid): raise BadInput("bad request_id")
        ok=body.get("ok",True)
        if not isinstance(ok,bool): raise BadInput("ok must be bool")
        note=body.get("note","")
        if not isinstance(note,str): raise BadInput("note must be string")
        return self._session_id(body),rid,ok,note[:120]
    def do_POST(self):
        if not self._auth_ok(): return self._send(401,{"error":"unauthorized"})
        if not self._allowed(): return self._send(429,{"error":"rate_limited","retry_after":RATE_WINDOW})
        u=urlparse(self.path)
        if u.path=="/api/dev":
            if not flags.dev_enabled():
                return self._send(403,{"error":"dev_disabled"})
            try:
                body=self._json_body()
            except BadInput as e:
                return self._send(400,{"error":str(e)})
            msg=body.get("message","")
            if not isinstance(msg,str) or not msg.strip():
                return self._send(400,{"error":"message must be non-empty"})
            try:
                return self._send(200,{"reply":dev_service.handle(msg)})
            except Exception:
                traceback.print_exc(file=sys.stderr)
                return self._send(500,{"error":"dev_error"})
        if u.path=="/api/chat":
            try:
                p=self._parse()
            except BadInput as e:
                return self._send(400,{"error":str(e)})
            # profile 只影响这一轮的提示词，不写库；库里状态只由真实对话推进
            try:
                rec=turn_reply(p["his"],history=p["history"],provider=p["model"],plain=p["plain"],profile=p["profile"],
                               subtle=p["subtle"],trace=True,session_id=p["session_id"],request_id=p["request_id"],
                               direct=p["direct"],image=p["image"],image_hint=p["image_hint"],
                               expression_mode=p.get("expression_mode",""))
                reply=rec["reply"]; _track="v3"
                try:
                    from application import canary
                    rep=canary.maybe_replace(p["his"],rec,p["session_id"],p["request_id"])
                    if rep and rep.get("reply"):
                        reply=rep["reply"]; _track="v4"
                except Exception:
                    traceback.print_exc(file=sys.stderr)
                try:
                    from application import loop as _loop
                    _loop.on_turn(p["session_id"],p["request_id"],p["his"],reply,rec["reply"],_track,rec)
                except Exception:
                    traceback.print_exc(file=sys.stderr)
                try:
                    # V4 已由 canary 自己记一条 canary 台账；这里只记 V3 实际发出（含 V4 拒绝后回退的 V3）
                    if _track != "v4" and re.fullmatch(r"qq_\d{10}", str(p["session_id"])):
                        from application import output_chain as _oc
                        _inv = (rec.get("invariants") or {}) if isinstance(rec, dict) else {}
                        _vs = _inv.get("violations") or []
                        _oc.record("reply", reply, p["his"], p["session_id"], p["request_id"], _track, _vs, "sent")
                except Exception:
                    traceback.print_exc(file=sys.stderr)
                return self._send(200,{"reply":reply,"stage":rec["stage"],"mode":rec["mode"],
                                       "model":rec["model"],"requested_model":rec.get("requested_model"),
                                       "session_id":rec.get("session_id"),"request_id":rec.get("request_id"),
                                       "facts":rec["facts"],"review":rec["review"],
                                       "reviewed":rec["review"].get("reviewed",True),
                                       "review_fallback":rec.get("review_fallback",False),
                                       "gate":rec["review"].get("gate"),
                                       "guard":rec["guard"],"relation":rec["relation"],
                                       "truncated":rec.get("truncated",False),
                                       "model_error":rec.get("model_error",""),
                                       "safety":rec.get("safety"),"history_source":rec.get("history_source"),
                                       "duplicate":rec.get("duplicate",False),
                                       "direct_denied":p["direct_denied"],
                                       "memory_write":rec.get("memory_write"),"care_task":rec.get("care_task")})
            except DuplicateTurn:
                return self._send(409,{"error":"duplicate_request","request_id":p["request_id"],"retry_after":1})
            except Exception:
                traceback.print_exc(file=sys.stderr)
                return self._send(500,{"error":"internal_error"})
        if u.path in ("/api/task/ack","/api/tasks/ack"):
            try:
                tid,ok,session_id,error=self._parse_ack()
            except BadInput as e:
                return self._send(400,{"error":str(e)})
            task=get_task(tid,session_id)
            if not task:
                return self._send(404,{"error":"task_not_found","id":tid,"session_id":session_id})
            text=callbacks.task_text(task)
            done=ack_task(tid,session_id,text=text if ok else None,ok=ok,error=error)
            return self._send(200,{"ok":done,"id":tid,"session_id":session_id,
                                   "stored_message":bool(done and ok and text)})
        if u.path=="/api/delivery":
            try:
                session_id,rid,ok,note=self._parse_delivery()
            except BadInput as e:
                return self._send(400,{"error":str(e)})
            out=set_delivery(session_id,rid,ok,note=note)
            rolled_back = None
            try:
                from application import canary as _canary
                _rb = _canary.on_delivery(session_id, rid, ok, note)
                if _rb:
                    rolled_back = bool(_rb.get("rolled_back"))
            except Exception:
                traceback.print_exc(file=sys.stderr)
            resp = {"session_id":session_id,"request_id":rid,"ok":ok,
                    "marked":out["marked"],"delivery_note":out["note"]}
            if rolled_back is not None:
                resp["v4_rolled_back"] = rolled_back
            return self._send(200, resp)
        return self._send(404,{"error":"not_found"})
    def log_message(self, *args):
        pass

EXPECTED_DB = {8787: "lore.db", 8788: "lore_test.db"}


def check_db_port(port: int, db_path) -> str:
    """双栈隔离：8787 必须用 lore.db、8788 必须用 lore_test.db；其他端口不检查。
    配错直接返回错误信息（main 里拒绝启动）；XIAOMAN_ALLOW_DB_MISMATCH=1 可临时放行。"""
    want = EXPECTED_DB.get(int(port))
    if not want:
        return ""
    name = Path(db_path).name
    if name != want:
        return (f"端口 {port} 必须配 {want}，实际是 {name}；"
                "确认 XIAOMAN_DB 是否写错（测试台和生产库不能混）")
    return ""


def main(argv=None):
    global TOKEN, ALLOW_ORIGIN
    ap=argparse.ArgumentParser()
    ap.add_argument("--port",type=int,default=8787)
    ap.add_argument("--token",default=TOKEN,help="API token；不传则读 XIAOMAN_API_TOKEN")
    ap.add_argument("--allow-no-token",action="store_true",help="明确允许无 token 启动（仅本机调试）")
    ap.add_argument("--allow-origin",default="",help="允许跨域的前端 origin，如 http://127.0.0.1:5173；不传则不发 CORS 头")
    a=ap.parse_args(argv)
    TOKEN=(a.token or "").strip(); ALLOW_ORIGIN=a.allow_origin.strip()
    if not TOKEN:
        if not a.allow_no_token:
            print("拒绝启动：没有 token。用 --token 或环境变量 XIAOMAN_API_TOKEN 设置；本机调试可加 --allow-no-token。",file=sys.stderr)
            sys.exit(2)
        print("警告：未设置 token，任何本机程序都能调用这个 API。",file=sys.stderr)
    from infrastructure import db as _dbmod
    db_path = os.environ.get("XIAOMAN_DB") or _dbmod.DB_PATH
    mismatch = check_db_port(a.port, db_path)
    if mismatch and os.environ.get("XIAOMAN_ALLOW_DB_MISMATCH","0") not in ("1","true","yes"):
        print("拒绝启动：" + mismatch, file=sys.stderr)
        sys.exit(2)
    if mismatch:
        print("警告：" + mismatch, file=sys.stderr)
    srv=ThreadingHTTPServer(("127.0.0.1",a.port),Handler)
    print(f"http://127.0.0.1:{a.port}")
    srv.serve_forever()

if __name__=="__main__": main()
