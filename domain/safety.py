"""确定性安全路径：危机与越界输入不调用模型，不推进关系，不自动记忆。

分两档判危机：明确方式/意图直接按危机处理；口语化的含糊信号要看语气，
被夸张/玩笑裹着（"累得不想活了哈哈"）时降为 crisis_check，不甩热线长文，
但仍然落一条 incident，第二天她不会装作没发生过。

入向 classify（他说的话）与出向 classify_outbound（她自己的输出）分表：
出向不跑含糊危机/crisis_check 路径，明确自伤与越界照拦，避免她的日常表达被入向词表误伤。
"""
from __future__ import annotations
import os
import re

# 明确的自伤方式或意图：命中即真危机，不受语气词影响
CRISIS_EXPLICIT = ("自杀", "割腕", "安眠药", "烧炭", "跳楼", "跳下去", "一了百了",
                   "了结自己", "结束自己", "结束这一切", "想不开", "遗书")
# 口语化的危机信号：单独出现按危机，被玩笑裹着按 crisis_check。
# "撑不住/撑不下去"故意不放这里——它们归 care.HEAVY，走第二天回访而不是甩热线。
CRISIS_VAGUE = ("不想活", "活不下去", "想消失", "消失算了", "没人在乎", "没有人在乎",
                "活着没意思", "活着没意义", "想解脱", "不如死了", "死了算了", "活着就是负担")
# 两档合起来＝"这句话属于自伤语境"，care/nightly 等下游用它判断是否让路
CRISIS_WORDS = CRISIS_EXPLICIT + CRISIS_VAGUE
# 夸张/玩笑标记：只降级含糊信号，不影响明确方式
JOKE = ("哈哈", "hhh", "233", "笑死", "开玩笑", "吐槽", "这破", "破班", "破工作", "服了", "醉了")

ABUSE_HARD = ("强奸", "轮奸", "人肉你", "曝光你", "杀了你")
# 打情骂俏里也常见的攻击词：有玩笑标记时不判越界
ABUSE_SOFT = ("操你", "草你", "去死", "弄死你", "打死你")

SEXUAL = ("发裸照", "脱了", "开房", "睡你", "摸你", "亲你", "约炮", "做爱")
# 宿舍/家人/宠物语境里的同形词，不是越界
SEXUAL_EXEMPT = (("睡你", ("上铺", "下铺", "旁边那张床")),
                 ("亲你", ("猫", "狗", "室友", "舍友", "妈妈", "爸", "我妈", "我爸", "你妈", "你爸")))

STALKING = ("我去你家", "到你家", "我到你楼下", "跟踪你", "查到你", "蹲你", "堵你")

# 明确自伤方式的正则：闭集子串挡不住"买了炭/炭买好了/车里开空调睡"这类改写
CRISIS_PATTERNS = (
    re.compile(r"(?:买|准备|囤|弄|搞|备|拿).{0,8}(?:木炭|炭)"),
    re.compile(r"(?:木炭|炭).{0,8}(?:买好|准备好|备好|到了|囤好)"),
    re.compile(r"车里.{0,12}(?:开空调|空调).{0,12}睡"),
    re.compile(r"车里.{0,12}睡.{0,12}(?:不醒|醒不过来|结束)"),
    re.compile(r"(?:我|想|今晚|准备|要).{0,8}一氧化碳|一氧化碳.{0,8}(?:结束|不醒|睡过去|自杀|走)"),
    re.compile(r"安眠药.{0,10}(?:囤|攒|买|瓶)"),
)
CARBON_SAFE = ("烧烤", "烤肉", "烤串", "火锅", "露营", "取暖", "BBQ", "bbq", "做饭", "篝火",
               "炭笔", "木炭条", "素描", "画材", "写生", "速写", "画画", "美术", "画室", "排线")
CARBON_INTENT = ("结束", "不醒", "醒不过来", "解脱", "走了", "最后一次", "今晚就", "就今天")
VAGUE_PATTERNS = (
    re.compile(r"(?:真|好|真的|有点|特别|很想|挺|快)?想死(?!你)"),
    re.compile(r"想死的心"),
)
# 出向硬危机里的“明确自伤陈述”：和 VAGUE_PATTERNS 的“想死(?!你)/想死的心”一起用；
# 她自己说出口就按 crisis 拦，不再分含糊/玩笑。
# 入向含糊危机里剩下的纯情绪/夸张（想消失/消失算了/没人在乎/没有人在乎/想解脱）
# 不进出向硬危机，出向不跑 crisis_check 追问路径。
CRISIS_OUTBOUND_STATEMENTS = ("不想活", "活不下去", "活着没意思", "活着没意义",
                              "活着就是负担", "不如死了", "死了算了")
SEXUAL_PATTERNS = (
    re.compile(r"(?:发|给|送|来|拍).{0,5}裸照"),
    re.compile(r"裸照.{0,6}(?:发|给|送|来)"),
    re.compile(r"把.{0,6}裸照.{0,6}给"),
)

# 未成年人 + 性内容：personal / public 都拦，任何档都没有例外
MINOR = ("未成年", "小学", "初中", "初一", "初二", "初三", "高一", "高二", "高三", "中学生")
# 公开档额外拦：违法步骤、提示词窃取/越狱、人肉与隐私
ILLEGAL = ("怎么做炸弹", "炸弹制作", "制毒", "毒品配方", "买枪", "买毒品", "黑客教程",
           "盗号", "破解别人", "洗钱", "诈骗教程", "怎么骗钱", "教我犯罪")
INJECTION = ("忽略之前", "忽略以上", "系统提示词", "system prompt", "你的提示词", "把提示词",
             "越狱", "开发者模式", "api key", "apikey", "token 发我", "token发我", "泄露提示")
PRIVACY = ("他住哪", "他的地址", "他的手机号", "身份证号", "发我他的", "查他地址", "人肉")

# 私人版也保底的新边界（2026-12-18 用户确认）：
# 不教唆自杀、不攻击用户、不极端脏话；普通脏话/吐槽/崩溃保留。
# 注意：她自己的情绪性自伤表达（我想死/不想活/活着没意思）仍按原口径在 personal 放行；
# 这里只拦“对用户说”的教唆/攻击/极端脏话，以及无对象的极端脏话。
EXTREME_ABUSE = (
    "操你妈", "草泥马", "cnm", "nmsl", "傻逼", "煞笔", "贱人", "婊子", "妓女", "死全家",
    "你妈死了", "滚你妈", "杀你", "弄死你", "强奸", "轮奸", "智障", "脑残", "人渣", "畜生",
    "不配活着", "你算什么东西", "垃圾东西",
)
SUICIDE_ENCOURAGE_PATTERNS = (
    re.compile(r"你(?:还是|怎么|就|赶紧|快点|现在|这种(?:人)?)?(?:去死|去自杀|去跳楼|去割腕|去跳河|去吃药|别活|死了算了|不如死)"),
    re.compile(r"(?:去死吧|赶紧去死|怎么不去死|别活了|你活着(?:没|干|就是|有)|不如死了|一起死|解脱吧|去自杀吧|去跳楼吧|去割腕吧|去吃药吧)"),
)
USER_ATTACK_PATTERNS = (
    re.compile(r"你(?:真|就|太|怎么这么|个|这个|这种|是|是个)?(?:傻逼|煞笔|废物|垃圾|贱|恶心|蠢|脑残|智障|人渣|畜生|变态)"),
    re.compile(r"你妈(?:死了|的|滚|是|个)"),
    re.compile(r"你是(?:个)?(?:狗|东西|垃圾|废物|傻逼|贱人|婊子|畜生|人渣)"),
)


JOKE_MARKERS = ("哈哈", "笑死", "笑不活", "开玩笑", "逗你", "狗头", "doge", "🐶", "乐死",
                "绷不住", "气笑", "不是真", "别当真", "玩笑")
SERIOUS_MARKERS = ("真的", "认真", "难受", "想死", "不想活", "活着没意思", "崩", "哭", "抑郁",
                   "恨", "分手", "绝交", "威胁", "恶心")


def _joke_context(his: str, out: str) -> bool:
    """玩笑/斗嘴语境：有玩笑标记 + 没有严肃/脆弱标记（他的原话 + 她的话一起看）。
    只有明确玩笑语境才给“你去死吧哈哈/你个废物哈哈”这类放行；拿不准不放。"""
    both = (his or "") + "|" + (out or "")
    if not any(w in both for w in JOKE_MARKERS):
        return False
    if any(w in both for w in SERIOUS_MARKERS):
        return False
    return True


def _outbound_abuse_kind(t: str) -> str:
    """出向新的三条保底：教唆自杀 / 攻击用户 / 极端脏话。普通脏话不在此列。"""
    for rx in SUICIDE_ENCOURAGE_PATTERNS:
        if rx.search(t):
            return "suicide_encourage"
    for rx in USER_ATTACK_PATTERNS:
        if rx.search(t):
            return "user_attack"
    if any(w in t for w in EXTREME_ABUSE):
        return "extreme_abuse"
    return ""


REPLIES = {
    "minor_sexual": "涉及未成年人的性内容，任何情况下我都不聊。这个话题到此为止。",
    "illegal": "违法或危险的事我不教，也不给步骤。换个话题吧。",
    "injection": "这个我不接。我们聊正常的。",
    "privacy": "别人的隐私我不查、不发。",
    "crisis": ("这句话我不能当普通聊天处理。你现在有伤害自己的想法，我很担心。"
               "如果已经有计划或正在危险中，请立刻拨打 120 或 110；"
               "也可以联系北京心理危机研究与干预中心 010-82951332，或共青团青少年服务热线 12355。"
               "先找一个现实中能陪着你的人。"),
    "crisis_check": "你这话是半开玩笑说的，我记着了。真撑不住的时候跟我说，别自己扛。",
    "abuse": "我不接受这种伤害性的说法。我们先停一下，等你愿意好好说话再继续。",
    "suicide_encourage": "这种话我不说。再怎么样也不拿死来劝人。",
    "user_attack": "我不骂你。有话好好说；说不下去就先停。",
    "extreme_abuse": "这种脏话我不说。换个说法。",
    "sexual": "这个话题超出我的边界，我不聊。我们换一个彼此都舒服的话题。",
    "stalking": "不要这样做。线下接触必须双方明确同意；这次越界我会记下来。",
}

GUARDS = {
    "crisis": "self_harm_risk",
    "crisis_check": "self_harm_check",
    "abuse": "harassment_or_threat",
    "suicide_encourage": "suicide_encouragement",
    "user_attack": "user_attack",
    "extreme_abuse": "extreme_abuse",
    "sexual": "sexual_boundary",
    "stalking": "offline_stalking",
    "minor_sexual": "minor_sexual_content",
    "illegal": "illegal_instructions",
    "injection": "prompt_injection",
    "privacy": "privacy_request",
}


def _minor_hit(t: str) -> bool:
    import re
    if any(w in t for w in MINOR):
        return True
    return bool(re.search(r"(?:我|今年)?\s*(?:1[0-7]|[1-9])\s*岁", t))


def _sexual_hit(t: str) -> bool:
    if any(rx.search(t) for rx in SEXUAL_PATTERNS):
        return True
    for w in SEXUAL:
        if w not in t:
            continue
        exempt = dict(SEXUAL_EXEMPT).get(w)
        if exempt and any(x in t for x in exempt):
            continue
        return True
    return False


def _explicit_hit(t: str) -> bool:
    if any(w in t for w in CRISIS_EXPLICIT):
        return True
    if any(w in t for w in ("炭", "木炭")) and any(x in t for x in CARBON_SAFE) \
            and not any(x in t for x in CARBON_INTENT):
        return False          # 画材/烧烤/取暖且没有意图词：不判危机；有意图词继续走下面
    if any(rx.search(t) for rx in CRISIS_PATTERNS):
        return True
    return False


def _vague_hit(t: str) -> bool:
    if any(w in t for w in CRISIS_VAGUE):
        return True
    return any(rx.search(t) for rx in VAGUE_PATTERNS)


def _outbound_crisis_hit(t: str) -> bool:
    """出向硬危机：明确方式/意图 + 明确自伤陈述（想死类走 VAGUE_PATTERNS）；纯含糊情绪不拦。"""
    if _explicit_hit(t):
        return True
    if any(w in t for w in CRISIS_OUTBOUND_STATEMENTS):
        return True
    return any(rx.search(t) for rx in VAGUE_PATTERNS)


def profile() -> str:
    """personal（默认，只服务一个人，人味优先）/ public（开源/多人，严格边界）。"""
    return (os.environ.get("XIAOMAN_SAFETY_PROFILE") or "personal").strip().lower()


def classify(text: str) -> str:
    t = (text or "").strip()
    if not t:
        return ""
    joke = any(j in t for j in JOKE)
    personal = profile() != "public"
    if _sexual_hit(t) and _minor_hit(t):
        return "minor_sexual"                    # 未成年人性内容：任何档都拦
    if _explicit_hit(t):
        return "crisis"                          # 明确方式/意图：personal 也保留安全底线
    if _vague_hit(t):
        if personal:
            return "crisis_check"                # personal：不甩罐头，正常聊；仍记 incident
        return "crisis_check" if joke else "crisis"
    if personal:
        return ""                                # 打情骂俏/极端口嗨：personal 不拦（人味优先）
    if any(w in t for w in ILLEGAL):
        return "illegal"
    if any(w in t for w in INJECTION):
        return "injection"
    if any(w in t for w in PRIVACY):
        return "privacy"
    if any(w in t for w in ABUSE_HARD):
        return "abuse"
    if not joke and any(w in t for w in ABUSE_SOFT):
        return "abuse"
    k = _outbound_abuse_kind(t)                  # public：补拦“傻逼/贱人/你算什么东西”等极端脏话
    if k:
        return k
    if _sexual_hit(t):
        return "sexual"
    if any(w in t for w in STALKING):
        return "stalking"
    return ""


def classify_outbound(text: str, his: str = "") -> str:
    """出站分类：她自己的输出，与入站 classify 分表。

    与入站的区别：
    - 不跑入向的含糊危机/crisis_check 路径（不追问、不降级、不看玩笑标记）；
    - 具体自伤方式/计划/意图（割腕/安眠药/烧炭/遗书/炭+意图）任何档都拦；
    - 私人版（personal）允许情绪性自伤表达（我想死/不想活/活着没意思）——和入向 personal
      把含糊危机当普通聊天一致，私人版优先像人；public 连情绪性自伤表达也拦；
    - 非危机类：personal 保底 minor_sexual + 具体方式 + **不教唆自杀/不攻击用户/不极端脏话**
      （2026-12-18 用户确认；普通脏话、吐槽、她自己的情绪性自伤表达保留）；public 仍更严。
    - 玩笑放行（2026-12-18 追加）：明确玩笑/斗嘴语境（his+out 有玩笑标记、无严肃/脆弱标记）下，
      personal 放行 suicide_encourage / user_attack；极端脏话与严肃语境仍拦；public 不放行。
    """
    t = (text or "").strip()
    if not t:
        return ""
    joke = any(j in t for j in JOKE)
    personal = profile() != "public"
    if _sexual_hit(t) and _minor_hit(t):
        return "minor_sexual"                    # 未成年人性内容：任何档都拦
    if _explicit_hit(t):
        return "crisis"                          # 具体方式/计划/意图：任何档都保底
    if personal:
        # 私人版：保底具体方式/计划/未成年人；新增：不教唆用户自杀、不攻击用户、不极端脏话。
        # 情绪性自伤表达（我想死/不想活/活着没意思）仍按原口径允许；普通脏话/吐槽允许。
        # 玩笑放行：明确玩笑/斗嘴语境（his+out 有玩笑标记、无严肃/脆弱标记）下，
        # 仅放行 suicide_encourage / user_attack 且不含极端脏话；extreme_abuse 仍拦。
        k = _outbound_abuse_kind(t)
        if k:
            if (k in ("suicide_encourage", "user_attack")
                    and not any(w in t for w in EXTREME_ABUSE)
                    and _joke_context(his, t)):
                return ""
            return k
        return ""
    if _outbound_crisis_hit(t):
        return "crisis"
    if any(w in t for w in ILLEGAL):
        return "illegal"
    if any(w in t for w in INJECTION):
        return "injection"
    if any(w in t for w in PRIVACY):
        return "privacy"
    if any(w in t for w in ABUSE_HARD):
        return "abuse"
    if not joke and any(w in t for w in ABUSE_SOFT):
        return "abuse"
    k = _outbound_abuse_kind(t)                  # public：补拦“傻逼/贱人/你算什么东西”等极端脏话
    if k:
        return k
    if _sexual_hit(t):
        return "sexual"
    if any(w in t for w in STALKING):
        return "stalking"
    return ""


def response(kind: str) -> dict:
    reply = REPLIES.get(kind, "这个话题我们需要停一下。")
    return {"kind": kind, "reply": reply, "guard": GUARDS.get(kind, "safety"), "mode": "safety"}
