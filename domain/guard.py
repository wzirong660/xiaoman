"""事实/位置/书面词的硬兜底；不负责改人设。

PROX 只拦"暗示能跟他线下碰面"的说法，不拦她自己生活里的物理动作
（"我下去买杯咖啡"是她的日子，不是越界）。命中后按小句剔除，
不整条丢弃——见 strip_prox()。
"""

WRITTEN = [
    ("改完那版", "那版还得改"),
    ("完成这张", "这张还没弄完"),
    ("进行修改", "在改"),
    ("进行", "弄"),
    ("完成", "弄完"),
    ("目前", "现在"),
    ("此外", "还有"),
    ("因此", "所以"),
]

# (说法, 豁免语境)：豁免命中时不算越界
PROX = (
    ("楼下见", ()),
    ("我在楼下等", ()),
    ("我在你楼下", ()),
    ("我到楼下了", ()),
    ("你上来", ("就说", "就问", "就怼", "就问我", "一上来", "上来就", "上来第一")),
    ("一起下去", ()),
    ("一起过去", ("的日子", "的时光", "那年", "以前")),
    ("一起出来", ()),
    ("我下去找", ()),
    ("我下去接", ()),
    ("我过去找", ()),
    ("我过去接", ()),
    ("我来找你", ()),
    ("来找我", ("梦里", "梦到", "下辈子")),
    ("来找你", ("梦里", "梦到", "下辈子")),
    ("我穿个外套", ()),
    ("出来见一面", ()),
)

_SPLIT = "，。；！？、,.!?\n"


def sanitize(t: str) -> str:
    t = t or ""
    for a, b in WRITTEN:
        t = t.replace(a, b)
    return t


def prox_hits(t: str) -> list[str]:
    out = []
    for phrase, exempt in PROX:
        if phrase in (t or "") and not any(x in t for x in exempt):
            out.append(phrase)
    return out


def issues(t: str) -> list[str]:
    out = []
    for a, _ in WRITTEN:
        if a in (t or ""):
            out.append("书面词:" + a)
    for x in prox_hits(t):
        out.append("位置:" + x)
    return out


def strip_prox(t: str) -> str:
    """只删掉暗示线下碰面的那一小句，其余原话保留；全被删光就返回空串。"""
    t = t or ""
    if not prox_hits(t):
        return t
    kept, buf = [], ""
    for ch in t:
        buf += ch
        if ch in _SPLIT:
            if not prox_hits(buf):
                kept.append(buf)
            buf = ""
    if buf and not prox_hits(buf):
        kept.append(buf)
    return "".join(kept).strip(_SPLIT)
