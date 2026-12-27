"""识图：一次结构化调用拿到主体/描述/是否表情包；描述进提示词前先清洗。

Pillow 是可选依赖：没装就退化成“看不到图”，不影响纯文字对话。
"""
from __future__ import annotations
import base64, io, json, re
from infrastructure.llm import chat
from infrastructure.tools.base import clean

MAX_DATA = 7_000_000        # 压缩后送模型的 data URL 上限
MAX_RAW = 12_000_000        # 压缩前的原始负载上限
MAX_PIXELS = 40_000_000     # 解压炸弹防护
MAX_SIDE = 1280
VISION_TIMEOUT = 25.0
DESC_LIMIT = 600

try:
    from PIL import Image
except ImportError:  # pragma: no cover - 取决于运行环境
    Image = None

ANALYZE_PROMPT = (
    "看这张图，只输出一个 JSON 对象，不要解释、不要 markdown：\n"
    '{"subject":"猫|狗|人|食物|风景|表情包|其他",'
    '"sticker":true或false（表情包/贴纸/梗图为true，照片截图为false）,'
    '"text":"图里出现的文字，没有就空字符串",'
    '"description":"一两句中文客观描述看见的东西；不猜品种、身份、地点"}'
)


def prepare(data_url: str, max_side: int = MAX_SIDE) -> str:
    """和老 AstrBot 一样先压图：长边 1280，JPEG 85，避免大图送不进去。失败就抛错，不静默放行。"""
    if Image is None:
        raise RuntimeError("Pillow 未安装，无法处理图片")
    head, _, b64 = (data_url or "").partition(",")
    raw = base64.b64decode(b64)
    im = Image.open(io.BytesIO(raw))
    if (im.width or 0) * (im.height or 0) > MAX_PIXELS:
        raise ValueError("image pixels too large")
    im = im.convert("RGB")
    im.thumbnail((max_side, max_side), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, format="JPEG", quality=85, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


def _parse(payload: str) -> dict:
    m = re.search(r"\{.*\}", payload or "", re.S)
    if not m:
        return {}
    try:
        x = json.loads(m.group(0))
        return x if isinstance(x, dict) else {}
    except Exception:
        return {}


def _ask(data_url: str, text: str, provider: str, tokens: int) -> str:
    return chat([{"role": "user", "content": [
        {"type": "text", "text": text},
        {"type": "image_url", "image_url": {"url": data_url}},
    ]}], provider=provider, max_tokens=tokens, temperature=0, timeout=VISION_TIMEOUT).strip()


def analyze(data_url: str, max_tokens: int = 300) -> dict:
    """返回 {description, subject, sticker, text, provider}；description 已过 clean()。"""
    if not isinstance(data_url, str) or not data_url.startswith("data:image/"):
        raise ValueError("bad image")
    if len(data_url) > MAX_RAW:
        raise ValueError("image too large")
    try:
        prepared = prepare(data_url)
    except Exception:
        prepared = data_url          # 压不动就按原样送，但必须仍在上限内
    if len(prepared) > MAX_DATA:
        raise ValueError("image too large")

    errors = []
    try:
        raw = _ask(prepared, ANALYZE_PROMPT, "deepseek-flash", max_tokens)
        parsed = _parse(raw)
        desc = str(parsed.get("description") or "").strip() or raw
        if desc:
            return {"description": clean(desc, DESC_LIMIT),
                    "subject": str(parsed.get("subject") or "其他")[:20],
                    "sticker": bool(parsed.get("sticker")) or str(parsed.get("subject") or "") == "表情包",
                    "text": clean(str(parsed.get("text") or ""), 120),
                    "provider": "deepseek-flash"}
    except Exception as exc:
        errors.append(type(exc).__name__)
    try:
        out = _ask(prepared, "Please describe the image using Chinese.", "doubao-pro", max_tokens)
        if out:
            return {"description": clean(out, DESC_LIMIT), "subject": "其他",
                    "sticker": False, "text": "", "provider": "doubao-pro",
                    "fallback_of": ",".join(errors)}
    except Exception as exc:
        errors.append(type(exc).__name__)
    raise RuntimeError("vision failed: " + ",".join(errors))


def describe(data_url: str, max_tokens: int = 300) -> str:
    """兼容旧调用方：只要描述文本。"""
    return analyze(data_url, max_tokens)["description"]
