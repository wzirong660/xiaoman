"""QQ adapter：OneBot v11 反向 WS 收消息，HTTP 发消息；只接私聊文本和图片。

边界：不碰数据库、不 import domain、不直接调模型；只和 HTTP API 说话。
唯一的项目内依赖是 infrastructure.netguard（纯标准库的出网防护）。
"""
from __future__ import annotations
import argparse, asyncio, base64, hmac, json, os, random, re, sys, threading, time, urllib.parse, urllib.request
from pathlib import Path
import websockets
from websockets.exceptions import ConnectionClosed

# 直接 `python interfaces/qq_adapter.py` 时，sys.path[0] 是 interfaces/，找不到项目根；
# 看护脚本就是这么拉起来的，少了这行会 ModuleNotFoundError（http_api.py 也有同样的写法）。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from infrastructure.netguard import safe_url, fetch as guarded_fetch

H=Path.home(); D=Path(__file__).resolve().parents[1]
API=os.environ.get("XIAOMAN_API_URL","http://127.0.0.1:8787").rstrip("/")
API_TOKEN=os.environ.get("XIAOMAN_API_TOKEN","").strip()
ONEBOT_HTTP=os.environ.get("ONEBOT_HTTP","http://127.0.0.1:3001").rstrip("/")


def _dev_enabled():
    return (os.environ.get("XIAOMAN_DEV") or "0").strip().lower() not in ("0", "false", "no", "off")

def _env_or_file(name: str, path: Path) -> str:
    """环境变量优先；文件只是兜底。文件不在也不能把环境变量吞掉。"""
    val=(os.environ.get(name) or "").strip()
    if val: return val
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""

ONEBOT_TOKEN=_env_or_file("ONEBOT_TOKEN", H/"dafeiyu/private/napcat-ws-token.txt")
OWNER=_env_or_file("QQ_OWNER", H/"dafeiyu/private/owner-qq.txt")
ALLOW_NO_ONEBOT_TOKEN=os.environ.get("ONEBOT_ALLOW_NO_TOKEN","") not in ("","0","false","no")

def _num(name, default):
    try: return float(os.environ.get(name, default))
    except (TypeError, ValueError): return float(default)

MERGE_SECONDS=_num("QQ_MERGE_SECONDS", 1.4)
MAX_WAIT=_num("QQ_MERGE_MAX_WAIT", 6.0)     # 他一直打字也不能让她一直不回
POLL_SECONDS=_num("QQ_POLL_SECONDS", 30)
API_TIMEOUT=_num("QQ_API_TIMEOUT", 180)     # 必须大于服务端最坏耗时，否则回复会丢在超时里
IMAGE_LIMIT=int(_num("QQ_IMAGE_LIMIT", 5_000_000))
LOCAL_IMAGE_PORTS=tuple(int(x) for x in re.split(r"[,\s]+", os.environ.get("QQ_IMAGE_LOCAL_PORTS","") or "") if x.isdigit())

def _log(*parts):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "[qq]", *parts, file=sys.stderr, flush=True)

def _api(method,path,body=None):
    data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None
    req=urllib.request.Request(API+path,data=data,method=method,
        headers={"Content-Type":"application/json","Authorization":"Bearer "+API_TOKEN})
    with urllib.request.urlopen(req,timeout=API_TIMEOUT) as r: return json.loads(r.read().decode())

def _onebot(action,payload):
    data=json.dumps(payload,ensure_ascii=False).encode()
    req=urllib.request.Request(ONEBOT_HTTP+"/"+action,data=data,method="POST",
        headers={"Content-Type":"application/json","Authorization":"Bearer "+ONEBOT_TOKEN})
    try:
        with urllib.request.urlopen(req,timeout=15) as r: return json.loads(r.read().decode())
    except Exception as e:
        # 统一带上 retcode，避免调用方把“没发出去”当成“发出去了”
        return {"status":"failed","retcode":-1,"error":str(e)[:120]}

def _ok(r) -> bool:
    """只有明确成功才算成功；缺字段一律当失败。"""
    return bool(isinstance(r,dict)) and (r.get("status")=="ok" or r.get("retcode")==0)

async def _aonebot(action,payload):
    return await asyncio.to_thread(_onebot,action,payload)

def _text(ev):
    m=ev.get("message")
    if isinstance(m,str): return m.strip()
    out=[]
    for x in (m or []):
        if isinstance(x,dict):
            if x.get("type")=="text": out.append(str(x.get("data",{}).get("text","")))
            elif x.get("type")=="at": out.append("@"+str(x.get("data",{}).get("qq","")))
    return "".join(out).strip()

def _tidy_bubble(x: str) -> str:
    """气泡首尾标点收拾干净：不留结尾逗号/句号，不以上标点开头（人味设定）。"""
    x = (x or "").strip()
    x = x.lstrip("，,、;；。！？!?… ")
    x = x.rstrip("，,、;；。 ")
    return x.strip()


def _bubbles(text, limit=3, max_chars=180):
    raw=(text or "").strip()
    if not raw: return []
    if "\n" in raw:
        parts=[p.strip() for p in raw.split("\n") if p.strip()]
        if len(parts)>limit:
            parts=parts[:limit-1]+["".join(parts[limit-1:])]
        out=[x[:max_chars] for x in parts if x]
    elif len(raw) <= 44:
        # 偶尔拆成两条发（连发更像人）；概率可调，测试里设 0/1
        prob=float(os.environ.get("QQ_BURST_PROB", "0.55"))
        lo=int(os.environ.get("QQ_BURST_MIN", "12"))
        if lo <= len(raw) and random.random() < prob:
            cut=max(raw.rfind("。"), raw.rfind("？"), raw.rfind("！"), raw.rfind("…"))
            if not (4 <= cut < len(raw)-3):
                cut=raw.rfind("，")
            if 4 <= cut < len(raw)-3:
                return [_tidy_bubble(raw[:cut+1]), _tidy_bubble(raw[cut+1:])]
        out=[raw]
    else:
        parts=[p.strip() for p in re.split(r"(?<=[。！？!?…])", raw) if p.strip()]
        if not parts: parts=[raw]
        # 合并太短的碎片，最多 limit 条
        out=[]
        for p in parts:
            if out and len(out[-1]) < 12 and len(out[-1])+len(p) <= 60:
                out[-1]+=p
            else:
                out.append(p)
        if len(out) > limit:
            out=out[:limit-1]+["".join(out[limit-1:])]
        out=[x[:max_chars] for x in out if x]
    out=[_tidy_bubble(x) for x in out]
    out=[x for x in out if x]
    total=sum(len(x) for x in out)
    if total < len(raw) - 3:      # 标点清理会少 1–3 字，不算截断
        _log("bubble truncated", f"{len(raw)}→{total}")
    return out

def _delay(text, first=False):
    scale=_num("QQ_DELAY_SCALE", 1)
    base=0.55+min(len(text or ""),60)/60*1.25
    if first: base+=0.35
    return max(0.0,(base+random.random()*0.45)*scale)

async def _typing(uid, on):
    return await _aonebot("set_input_status",{"user_id":int(uid),"event_type":1 if on else 0})

async def _mark_read(mid):
    return await _aonebot("mark_msg_as_read",{"message_id":mid})

def _dev_reply(text):
    try:
        r=_api("POST","/api/dev",{"message":text})
        return r.get("reply","")
    except Exception as e:
        _log("dev api error", type(e).__name__, str(e)[:120])
        return ""


def _reply(uid, text, request_id, image=None, image_hint=None):
    try:
        body={"message":text,"session_id":f"qq_{uid}","request_id":request_id,"model":"deepseek-pro","direct":True}
        if image: body["image"]=image
        if image_hint: body["image_hint"]=image_hint
        r=_api("POST","/api/chat",body)
        return r.get("reply","")
    except Exception as e:
        _log("api error", request_id, type(e).__name__, str(e)[:120])
        return ""

def _report_delivery(uid, request_id, ok, text):
    try:
        _api("POST","/api/delivery",{"session_id":f"qq_{uid}","request_id":request_id,"ok":bool(ok),
                                     "note":"" if ok else (text or "")[:60]})
    except Exception as e:
        _log("delivery report failed", request_id, type(e).__name__)

def _images(ev):
    m=ev.get("message"); out=[]
    if isinstance(m,list):
        for x in m:
            if isinstance(x,dict) and x.get("type")=="image":
                u=(x.get("data") or {}).get("url") or (x.get("data") or {}).get("file")
                if u: out.append(str(u))
    return out

def _image_hint(ev):
    m=ev.get("message")
    if isinstance(m,list):
        for x in m:
            if isinstance(x,dict) and x.get("type")=="image":
                d=x.get("data") or {}
                try:
                    if int(d.get("sub_type",0))==7: return "sticker"
                except Exception: pass
                if str(d.get("summary","")).startswith("["): return "sticker"
    return ""

def _image_data(url, limit=None):
    """QQ 给的地址也可能是内网：走 netguard，只放行公网或显式允许的本机端口，不跟随重定向。"""
    limit=int(limit or IMAGE_LIMIT)
    if url.startswith("data:image/"): return url if len(url)<=7_000_000 else None
    if not safe_url(url, allow_local_ports=LOCAL_IMAGE_PORTS):
        _log("image url blocked", url[:120])
        return None
    status, ctype, data = guarded_fetch(url, timeout=15, limit=limit,
                                        headers={"User-Agent":"xiaoman-v2/1.0"},
                                        allow_local_ports=LOCAL_IMAGE_PORTS)
    if status != 200 or not data:
        _log("image fetch failed", status, url[:120]); return None
    if len(data) > limit: return None
    ctype=(ctype or "image/jpeg").split(";")[0].strip()
    if not ctype.startswith("image/"): return None
    return "data:"+ctype+";base64,"+base64.b64encode(data).decode()

RATING_ASKS = (
    "（对了，刚才那句，你觉得像真人打的吗？回“好”或“差”就行）",
    "（我自己拿不准——刚才那句像人吗？好 / 差）",
    "（偷偷问一句：刚才那句话，如果是别人你会信吗？回好或差）",
    "（刚才那句，打几分？不用解释，好 / 差 就行）",
)
# 只认明确的“好/差”整句；不要把“行/好的/不错/一般/自然”这些日常回复当评分吞掉（P1-7）
RATING_GOOD = {"好", "好。", "好！", "好!", "好呀"}
RATING_BAD = {"差", "差。", "差！", "差!", "不好", "不像"}
_rating = {"count": 0, "pending": None}


def _ratings_dir() -> Path:
    return Path(os.environ.get("XIAOMAN_RATINGS_DIR") or (Path.home() / "dafeiyu/logs/ratings"))


def _retry_file() -> Path:
    return Path(os.environ.get("XIAOMAN_OUTBOUND_RETRY")
                or (Path.home() / "dafeiyu/run/outbound-retry.jsonl"))


def _retry_load() -> list[dict]:
    out = []
    try:
        for line in _retry_file().read_text(encoding="utf-8").splitlines():
            if line.strip(): out.append(json.loads(line))
    except OSError:
        pass
    return out


def _retry_save(rows: list[dict]):
    try:
        f = _retry_file(); f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + ("\n" if rows else ""),
                     encoding="utf-8")
    except OSError:
        pass


_RETRY_LOCK = threading.Lock()


def _retry_key(r: dict):
    return (str(r.get("rid") or ""), float(r.get("at") or 0))


def _retry_add(uid, text: str, rid: str, reason: str = "send_failed"):
    if OWNER and str(uid) != str(OWNER):
        _log("outbound rejected: not owner", str(uid))
        return
    with _RETRY_LOCK:
        rows = _retry_load()
        rows.append({"uid": str(uid), "text": text, "rid": rid, "at": time.time(),
                     "attempts": 0, "reason": reason})
        _retry_save(rows[-100:])
    _log("outbound queued", rid, reason)


async def _retry_worker():
    """发失败的消息进本机队列；指数退避（60→300s 上限），最多 5 次 / 2 小时；不覆盖发送期间新入队的行。"""
    base = float(os.environ.get("XIAOMAN_OUTBOUND_RETRY_SEC", "60"))
    delay = base
    while True:
        await asyncio.sleep(delay)
        rows = _retry_load()
        updates = {}
        for r in rows:
            k = _retry_key(r)
            if OWNER and str(r.get("uid")) != str(OWNER):
                _log("outbound dropped: not owner", str(r.get("uid")))
                updates[k] = None
                continue
            if r.get("attempts", 0) >= 5 or time.time() - float(r.get("at") or 0) > 7200:
                updates[k] = None
                continue
            try:
                ok, sent = await _send(str(r["uid"]), str(r["text"]))
            except Exception as e:
                ok = False
                r["last_error"] = type(e).__name__
            if ok:
                _log("outbound recovered", r.get("rid", ""))
                try:
                    await asyncio.to_thread(_report_delivery, r["uid"], r.get("rid", ""), True, r["text"])
                except Exception:
                    pass
                updates[k] = None
                continue
            r["attempts"] = int(r.get("attempts", 0)) + 1
            updates[k] = r
        with _RETRY_LOCK:
            cur = _retry_load()
            out = []
            for r in cur:
                k = _retry_key(r)
                if k in updates:
                    u = updates[k]
                    if u is not None:
                        out.append(u)
                else:
                    out.append(r)      # 发送期间新入队的，保留
            _retry_save(out)
        delay = min(delay * 2, 300) if any(v is not None for v in updates.values()) else base


def _pending_file() -> Path:
    return Path(os.environ.get("XIAOMAN_RATING_PENDING") or (Path.home() / "dafeiyu/run/rating-pending.json"))


def _rating_count_file() -> Path:
    return Path(os.environ.get("XIAOMAN_RATING_COUNT_FILE") or (Path.home() / "dafeiyu/run/rating-count.json"))


def _rating_count_load() -> int:
    try:
        return int(json.loads(_rating_count_file().read_text(encoding="utf-8")).get("count", 0))
    except Exception:
        return 0


def _rating_count_save(n: int):
    try:
        f = _rating_count_file(); f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"count": int(n)}), encoding="utf-8")
    except OSError:
        pass


def _rating_enabled() -> bool:
    """QQ 里的“好坏评价”默认关闭（用户 2026-12-22 要求）；要开时显式 QQ_RATING_ENABLED=1。"""
    return (os.environ.get("QQ_RATING_ENABLED") or "0").strip().lower() in ("1", "true", "yes", "on")


def _rating_verdict(text: str) -> str:
    t = (text or "").strip()
    if t in RATING_GOOD:
        return "good"
    if t in RATING_BAD:
        return "bad"
    return ""


def _pending_load() -> dict | None:
    if _rating.get("pending"):
        return _rating["pending"]
    try:
        p = json.loads(_pending_file().read_text(encoding="utf-8"))
    except Exception:
        return None
    _rating["pending"] = p
    return p


def _pending_save(p: dict):
    _rating["pending"] = p
    try:
        f = _pending_file(); f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _pending_clear():
    _rating["pending"] = None
    try:
        _pending_file().unlink(missing_ok=True)
    except OSError:
        pass


def _rating_consume(text: str, uid) -> tuple[str, dict | None]:
    """只在"她刚问过、5 分钟内、同一个人"时把 好/差 当评分；评分功能关闭时一律不拦截。"""
    if not _rating_enabled():
        if _pending_load():
            _pending_clear()
        return "", None
    verdict = _rating_verdict(text)
    if not verdict:
        return "", None
    p = _pending_load()
    if not p or str(p.get("uid") or "") != str(uid):
        return "", None
    if time.time() - float(p.get("at") or 0) > 300:
        _pending_clear()
        return "", None
    return verdict, p


def _rating_record(verdict: str, reply: str, request_id: str, his: str = "", uid="", source: str = "qq"):
    try:
        d = _ratings_dir(); d.mkdir(parents=True, exist_ok=True)
        item = {"at": time.time(), "verdict": verdict, "reply": reply[:300], "his": (his or "")[:200],
                "request_id": request_id, "uid": str(uid), "source": source}
        with (d / (time.strftime("%Y-%m-%d") + ".jsonl")).open("a", encoding="utf-8") as f:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _outbox(text: str):
    """发出的每句话留档（V1 的 outbox 插件）：只记本地，方便查"她到底说过什么"。"""
    try:
        d=Path(os.environ.get("XIAOMAN_OUTBOX_DIR") or (Path.home()/"dafeiyu/logs/outbox"))
        d.mkdir(parents=True,exist_ok=True)
        day=time.strftime("%Y-%m-%d")
        with (d/f"{day}.jsonl").open("a",encoding="utf-8") as f:
            f.write(json.dumps({"at":time.time(),"text":text},ensure_ascii=False)+"\n")
    except OSError:
        pass


async def _send(uid, text):
    """同一人的发送串行，避免主动任务和回复交错；失败且 0 条时重试一次。"""
    lk = _send_locks.get(uid)
    if lk is None:
        lk = _send_locks[uid] = asyncio.Lock()
    async with lk:
        ok,sent=await _send_once(uid,text)
        if not ok and sent==0:
            _log("send retry", str(uid))
            await asyncio.sleep(3)
            ok,sent=await _send_once(uid,text)
    if ok:
        _recent_sent[text] = time.time()
        while len(_recent_sent) > 64:
            _recent_sent.pop(min(_recent_sent, key=_recent_sent.get), None)
    return ok,sent


async def _send_once(uid, text):
    """返回 (全部成功, 已发条数)。任何一条没成功都算失败，交给上层回报送达。"""
    parts=_bubbles(text)
    if len(parts) > 1:
        _log("burst", f"{len(parts)} bubbles")
    sent=0
    for i,part in enumerate(parts):
        await _typing(uid, True)
        await asyncio.sleep(_delay(part, first=(i==0)))
        r=await _aonebot("send_private_msg",{"user_id":int(uid),"message":part})
        await _typing(uid, False)
        if not _ok(r):
            _log("send failed", f"part {i+1}/{len(parts)}", str(r)[:160])
            return False, sent
        sent+=1
        _outbox(part)
        if i < len(parts)-1:
            await asyncio.sleep(0.45+random.random()*0.35)
    return True, sent

_batches={}       # uid -> 等待合并中的批次
_turn_locks={}    # uid -> 串行锁：同一个人永远一问一答，不会乱序
_send_locks={}    # uid -> 发送锁：主动和回复不能交错
_recent_sent={}   # 文本 -> 时间：主动任务重复内容不再发

def _turn_lock(uid):
    lk=_turn_locks.get(uid)
    if lk is None:
        lk=_turn_locks[uid]=asyncio.Lock()
    return lk

def _merge_text(parts):
    out=[]
    for x in parts:
        x=(x or "").strip()
        if x and (not out or out[-1]!=x): out.append(x)
    return "\n".join(out)[:1200]

def _should_ask_rating(reply: str) -> bool:
    """QQ 好坏评价默认关闭；只有 QQ_RATING_ENABLED=1 时才按 QQ_RATING_EVERY 问。"""
    if not _rating_enabled():
        _pending_clear(); _rating_count_save(0)
        return False
    try:
        every = int(os.environ.get("QQ_RATING_EVERY", "4"))
    except ValueError:
        every = 4
    if every <= 0:
        _pending_clear()
        _rating_count_save(0)
        return False
    if len(reply or "") < 6:
        return False
    n = _rating_count_load() + 1
    if n < every:
        _rating_count_save(n)
        return False
    _rating_count_save(0)
    _log("rating ask", "准备发评价问句")
    return True


async def _deliver(uid, batch):
    ids=batch["ids"]
    for mid in ids: await _mark_read(mid)
    text=_merge_text(batch["texts"])
    # 评价回复（好/差）先拦下来，不进入对话
    verdict, pending = ("", None) if batch["images"] else _rating_consume(text, uid)
    if verdict and pending:
        _rating_record(verdict, pending.get("reply", ""), pending.get("request_id", ""),
                       pending.get("his", ""), uid)
        _pending_clear()
        _log("rating", verdict, pending.get("request_id", ""))
        await _send(uid, "嗯，记下了。")
        return
    image=None; hint=""
    if batch["images"]:
        # 合并窗口里可能来了多张：只用最后一张，前面的根本不下载
        hint=batch["hints"][-1]
        image=await asyncio.to_thread(_image_data, batch["images"][-1])
    if not text and not image: return
    if text.strip().startswith("/dev"):
        if not _dev_enabled():
            await _send(uid, "开发通道已关闭，直接聊就行。")
            return
        dev=await asyncio.to_thread(_dev_reply, text)
        if dev:
            await _send(uid, dev)
        else:
            await _send(uid, "[开发] 开发通道暂时不可用，稍后再试。")
        return
    if not text: text="看看这个"
    first=ids[0] if ids else str(time.time_ns())
    last=ids[-1] if ids else first
    rid=f"qq:{first}-{last}"
    reply=await asyncio.to_thread(_reply,uid,text,rid,image,hint)
    if not reply:
        # 服务端已经幂等记了这一轮，这里什么都不发；空文本没有“重说”的意义，不回报送达
        _log("empty reply", rid)
        return
    ok,sent=await _send(uid,reply)
    await asyncio.to_thread(_report_delivery, uid, rid, ok, reply)
    if not ok:
        _log("partial delivery", rid, f"{sent} bubbles")
        if sent == 0:
            _retry_add(uid, reply, rid, "reply_send_failed")
        elif sent > 0:
            try:
                rest = "\n".join(_bubbles(reply)[sent:]).strip()
                if rest:
                    _retry_add(uid, rest, rid, "reply_partial")
                    _log("partial requeued", rid, rest[:40])
            except Exception:
                pass
    elif _should_ask_rating(reply):
        ask = random.choice(RATING_ASKS)
        sent_ok, _ = await _send(uid, ask)
        if sent_ok:                      # 问句没发出去就不挂 pending，避免下一个"好"被吞
            _log("rating ask", "已发出，等好/差")
            _pending_save({"uid": str(uid), "request_id": rid, "reply": reply,
                           "his": text[:200], "at": time.time()})
        else:
            _log("rating ask failed", "问句没发出去，不挂 pending")

async def _flush(uid, batch):
    try:
        await asyncio.sleep(batch["wait"])
    except asyncio.CancelledError:
        raise
    if _batches.get(uid) is batch: _batches.pop(uid, None)
    batch["phase"]="running"      # 从此不许再 cancel：回复已经在路上，取消就等于丢消息
    try:
        async with _turn_lock(uid):
            await _deliver(uid, batch)
    except asyncio.CancelledError:
        raise
    except Exception as e:
        _log("flush error", type(e).__name__, str(e)[:160])

async def _queue(uid, ev):
    text=_text(ev)
    imgs=_images(ev)
    hint=_image_hint(ev)
    if not text and not imgs: return
    batch=_batches.get(uid)
    if batch is None or batch.get("phase")!="waiting":
        batch={"texts":[],"images":[],"hints":[],"ids":[],"phase":"waiting",
               "task":None,"first_at":time.time(),"wait":MERGE_SECONDS}
        _batches[uid]=batch
    if text: batch["texts"].append(text)
    if imgs: batch["images"].append(imgs[0]); batch["hints"].append(hint)
    mid=str(ev.get("message_id") or f"{uid}-{time.time_ns()}")
    if mid not in batch["ids"]: batch["ids"].append(mid)
    if batch["task"]: batch["task"].cancel()
    left=min(MERGE_SECONDS, max(0.0, MAX_WAIT-(time.time()-batch["first_at"])))
    batch["wait"]=left
    batch["task"]=asyncio.create_task(_flush(uid,batch))

def _ws_headers(ws):
    req=getattr(ws,"request",None)
    if req is not None and getattr(req,"headers",None) is not None: return req.headers
    return getattr(ws,"request_headers",None) or {}

def _authed(ws) -> bool:
    """反向 WS 也要验 token：本机任何进程都不该能冒充他发消息。"""
    if not ONEBOT_TOKEN: return True
    got=str(_ws_headers(ws).get("Authorization","") or "")
    return hmac.compare_digest(got, "Bearer "+ONEBOT_TOKEN)

async def handler(ws):
    if not _authed(ws):
        _log("ws rejected: bad onebot token")
        await ws.close(code=4401, reason="unauthorized")
        return
    try:
        async for raw in ws:
            try: ev=json.loads(raw)
            except Exception: continue
            if not isinstance(ev,dict): continue
            if ev.get("post_type")!="message" or ev.get("message_type")!="private": continue
            uid=str(ev.get("user_id") or "")
            # 白名单 fail-close：没有 OWNER 就谁都不回
            if not uid or not OWNER or uid!=OWNER: continue
            await _queue(uid,ev)
    except ConnectionClosed as e:
        # NapCat 重启/换登录态时会直接断，属正常；只留一行，不刷 traceback
        _log(f"ws closed: {type(e).__name__} code={getattr(e,'code','') or ''}")
    except Exception as e:
        # 连接层的意外不该把整个 handler 打成堆栈；断开后 NapCat 会自己重连
        _log("ws handler error", type(e).__name__, str(e)[:160])

_SENT_TASKS_FILE = Path(os.environ.get("XIAOMAN_SENT_TASKS_FILE") or (Path.home() / "dafeiyu/run/qq-sent-tasks.json"))


def _sent_tasks_load() -> dict:
    try:
        d = json.loads(_SENT_TASKS_FILE.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            now = time.time()
            return {str(k): float(v) for k, v in d.items() if now - float(v) < 48 * 3600}
    except Exception:
        pass
    return {}


def _sent_tasks_save():
    try:
        _SENT_TASKS_FILE.parent.mkdir(parents=True, exist_ok=True)
        _SENT_TASKS_FILE.write_text(json.dumps(_sent_tasks, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


_sent_tasks = _sent_tasks_load()

def _ack(tid, sid, ok, error=""):
    try:
        _api("POST","/api/task/ack",{"id":tid,"session_id":sid,"ok":bool(ok),"error":error})
        return True
    except Exception as e:
        _log("ack failed", tid, type(e).__name__, str(e)[:120])
        return False

async def proactive():
    if not OWNER: return
    sid=f"qq_{OWNER}"
    while True:
        try:
            d=await asyncio.to_thread(_api,"GET","/api/pending?session_id="+urllib.parse.quote(sid))
        except Exception as e:
            _log("pending failed", type(e).__name__); d={}
        for t in (d or {}).get("tasks",[]):
            tid=t.get("id"); text=(t.get("text") or "").strip()
            if not tid or not text: continue
            if tid in _sent_tasks:
                # 上次已经发出去了，只是 ack 没到：补 ack，绝不重发
                await asyncio.to_thread(_ack,tid,sid,True)
                continue
            if time.time() - _recent_sent.get(text, 0) < 600:
                _log("task duplicate skipped", tid)
                await asyncio.to_thread(_ack,tid,sid,False,"duplicate")
                continue
            ok,sent=await _send(OWNER,text)
            if ok:
                _sent_tasks[tid]=time.time()
                while len(_sent_tasks)>256:
                    _sent_tasks.pop(min(_sent_tasks,key=_sent_tasks.get),None)
                _sent_tasks_save()      # P0-4：落盘，adapter 重启后不会把“已发但 ack 没到”的主动任务再发一次
            else:
                _log("task send failed", tid, f"{sent} bubbles")
                if sent == 0:
                    _retry_add(OWNER, text, tid, "task_send_failed")
                elif sent > 0:
                    try:
                        rest = "\n".join(_bubbles(text)[sent:]).strip()
                        if rest:
                            _retry_add(OWNER, rest, tid, "task_partial")
                    except Exception:
                        pass
            await asyncio.to_thread(_ack,tid,sid,ok,"" if ok else "send_failed")
        await asyncio.sleep(POLL_SECONDS)

def _wait_api(timeout=30.0):
    end=time.time()+timeout
    while time.time()<end:
        try:
            _api("GET","/api/health"); return True
        except Exception:
            time.sleep(0.5)
    return False

def _preflight() -> bool:
    ok=True
    if not API_TOKEN:
        _log("缺少 XIAOMAN_API_TOKEN；adapter 需要和 API 用同一个 token"); ok=False
    if not OWNER:
        # 白名单为空就等于对全 QQ 开放，必须拒绝启动
        _log("缺少 QQ_OWNER（且 ~/dafeiyu/private/owner-qq.txt 不存在）；拒绝启动以免对所有人开放"); ok=False
    if not ONEBOT_TOKEN and not ALLOW_NO_ONEBOT_TOKEN:
        _log("缺少 ONEBOT_TOKEN；拒绝启动。确认 NapCat 没配 token 时才用 ONEBOT_ALLOW_NO_TOKEN=1"); ok=False
    return ok

async def main_async(port):
    if not _preflight(): return
    if not await asyncio.to_thread(_wait_api):
        _log("API 还没就绪，仍然启动；连上后自动恢复")
    asyncio.create_task(proactive())
    asyncio.create_task(_retry_worker())
    async with websockets.serve(handler,"127.0.0.1",port,max_size=2**20,ping_interval=20,ping_timeout=60):
        _log(f"QQ adapter WS ws://127.0.0.1:{port}/ws ｜ API {API} ｜ owner {OWNER}")
        await asyncio.Future()

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--port",type=int,default=6200); a=ap.parse_args()
    asyncio.run(main_async(a.port))
if __name__=="__main__": main()
