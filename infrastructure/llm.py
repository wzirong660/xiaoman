"""可切换的输出模型：deepseek / deepseek-pro / doubao（Ofox 网关）。

一次调用可能因为网关抖动/限流失败；这里做有限重试和同族降级，
让“模型挂了”不至于直接变成她已读不回。
"""
import json, os, random, socket, threading, time, urllib.error, urllib.request
from pathlib import Path
H=Path.home()
_R = Path(__file__).resolve().parents[1]
_ctx = threading.local()          # 每次调用带上 session/request，方便成本对账


def set_context(session_id: str = "", request_id: str = ""):
    _ctx.session_id = session_id
    _ctx.request_id = request_id


def _cost_dir() -> Path:
    return Path(os.environ.get("XIAOMAN_COST_DIR") or (_R / "logs/cost"))


def _prices() -> dict:
    try:
        return json.loads((_R / "data/prices.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _record(provider: str, model: str, usage: dict):
    """记录 token 用量和估算成本（价格见 data/prices.json，单位：元/百万 token）。"""
    if not usage or os.environ.get("XIAOMAN_COST", "1") in ("0", "false", "no"):
        return
    try:
        d = _cost_dir(); d.mkdir(parents=True, exist_ok=True)
        pin = int(usage.get("prompt_tokens") or 0)
        pout = int(usage.get("completion_tokens") or 0)
        price = _prices().get(model) or {}
        cost = pin / 1e6 * float(price.get("in", 0)) + pout / 1e6 * float(price.get("out", 0))
        item = {"at": time.time(), "provider": provider, "model": model,
                "prompt_tokens": pin, "completion_tokens": pout, "cost": round(cost, 6),
                "session_id": getattr(_ctx, "session_id", ""),
                "request_id": getattr(_ctx, "request_id", "")}
        with (d / time.strftime("%Y-%m-%d.jsonl")).open("a", encoding="utf-8") as f:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    except OSError:
        pass

DEFAULT_TIMEOUT=60.0
RETRY_DELAYS=(0.6, 1.8)
# 只在同一家族内降级，避免换供应商导致语气突变
FALLBACK={"deepseek-pro":"deepseek", "doubao-pro":"doubao"}
TRANSIENT_HTTP={408, 409, 425, 429, 500, 502, 503, 504}
MODELS={
    "openai": ("", "openai-compat"),   # 任意 OpenAI 兼容接口：智谱/百炼/硅基流动…见 _openai_config()
    "deepseek": ("https://api.deepseek.com/chat/completions", "deepseek-flash"),
    "deepseek-pro": ("https://api.deepseek.com/chat/completions", "deepseek-v4-pro"),
    "deepseek-flash": ("https://api.deepseek.com/chat/completions", "deepseek-flash"),
    "doubao": ("https://api.ofox.ai/v1/chat/completions", "volcengine/doubao-seed-character"),
    "doubao-pro": ("https://api.ofox.ai/v1/chat/completions", "volcengine/doubao-seed-2.1-pro"),
}

def _openai_config() -> tuple[str, str]:
    """OpenAI 兼容端点：XIAOMAN_OPENAI_BASE / XIAOMAN_OPENAI_MODEL（智谱、百炼、硅基流动等都支持）。"""
    base = os.environ.get("XIAOMAN_OPENAI_BASE", "").strip().rstrip("/")
    model = os.environ.get("XIAOMAN_OPENAI_MODEL", "").strip()
    if not base or not model:
        raise ValueError("provider=openai 需要 XIAOMAN_OPENAI_BASE 和 XIAOMAN_OPENAI_MODEL")
    return base + "/chat/completions", model


def default_provider() -> str:
    """默认模型：环境变量 > data/model.json > deepseek-pro。换模型只改这里。"""
    env = os.environ.get("XIAOMAN_LLM")
    if env in MODELS:
        return env
    try:
        cfg = json.loads((_R / "data/model.json").read_text(encoding="utf-8"))
        p = cfg.get("default")
        if p in MODELS:
            return p
    except Exception:
        pass
    return "deepseek-pro"


def key(provider) -> str:
    """延迟读取：只在真正要调模型时才碰密钥文件。"""
    if provider == "openai":
        v = os.environ.get("XIAOMAN_OPENAI_KEY", "").strip()
        if v:
            return v
        p = Path(os.environ.get("XIAOMAN_OPENAI_KEY_FILE") or (H/"dafeiyu/private/openai-key.txt"))
        return p.read_text().strip()
    if provider.startswith("deepseek"):
        # 开源版本地体验：优先环境变量；生产仍可放私有文件
        v = (os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("XIAOMAN_DEEPSEEK_KEY") or "").strip()
        if v:
            return v
        return (H/"dafeiyu/private/deepseek-key.txt").read_text().strip()
    if provider.startswith("doubao"):
        return (H/"dafeiyu/private/ofox-key.txt").read_text().strip()
    raise ValueError(provider)

def _body(provider, messages, max_tokens, temperature, top_p):
    url, model = _openai_config() if provider == "openai" else MODELS[provider]
    body={"model":model,"max_tokens":max_tokens,"temperature":temperature,"top_p":top_p,"messages":messages}
    if provider in ("deepseek","deepseek-pro","deepseek-flash","doubao-pro"):
        body["thinking"]={"type":"disabled"}
    return url, body

def _transient(exc) -> bool:
    """能靠重试解决的错误：网络抖动、超时、限流、5xx、网关返回的非 JSON。"""
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in TRANSIENT_HTTP
    if isinstance(exc, (json.JSONDecodeError, socket.timeout, TimeoutError, ConnectionError)):
        return True
    if isinstance(exc, urllib.error.URLError):
        return isinstance(exc.reason, (socket.timeout, TimeoutError, ConnectionError, OSError))
    return False

def _once(messages, provider, max_tokens, temperature, top_p, timeout) -> str:
    url, body = _body(provider, messages, max_tokens, temperature, top_p)
    req=urllib.request.Request(url,data=json.dumps(body).encode(),
        headers={"Authorization":"Bearer "+key(provider),"Content-Type":"application/json"},method="POST")
    d=json.loads(urllib.request.urlopen(req,timeout=timeout).read())
    _, model = MODELS[provider]
    _record(provider, model, d.get("usage") or {})
    return (d["choices"][0]["message"].get("content") or "").strip()

def chat(messages, provider=None, max_tokens=700, temperature=1.0, top_p=0.95,
         timeout=None, retries=None, allow_fallback=None) -> str:
    provider = provider or os.environ.get("XIAOMAN_LLM", "deepseek")
    if provider not in MODELS:
        raise ValueError(provider)
    try: timeout=float(timeout if timeout is not None else os.environ.get("XIAOMAN_LLM_TIMEOUT", DEFAULT_TIMEOUT))
    except (TypeError, ValueError): timeout=DEFAULT_TIMEOUT
    delays=list(RETRY_DELAYS if retries is None else [0.5]*max(0,int(retries)))
    if allow_fallback is None:
        allow_fallback=os.environ.get("XIAOMAN_LLM_FALLBACK","1") not in ("0","false","no")
    chain=[provider]
    if allow_fallback and FALLBACK.get(provider):
        chain.append(FALLBACK[provider])
    last=None
    for index, prov in enumerate(chain):
        for attempt in range(len(delays)+1):
            if attempt:
                time.sleep(delays[attempt-1]*(1+random.random()*0.3))
            try:
                return _once(messages, prov, max_tokens, temperature, top_p, timeout)
            except Exception as exc:
                last=exc
                if not _transient(exc):
                    raise
    raise last
