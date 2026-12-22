"""事件级记忆：从一轮对话里抽 0–1 条有信息量的事件（评价/需要/立场/影响/披露/人物）。

与 domain.auto_memory 的分工：
- auto_memory 只抽“他明确说出的稳定事实”，写 entities(kind='his_fact')；
- 本模块抽“这一轮发生了什么”的动态事件，写 events（source='对话'），带
  appraisal/need/stance/impact/people/disclosure，供已有的 recent_events / prompt /
  review / foundation / forgetting 使用。
两者并存、互不覆盖；规则启发式、不调 LLM；不写静态事实（static=False）、不碰 facts/threads。
寒暄/测试/无信息/安全/错误兜底轮次不写；同一 request_id 用 claim_effect 保证最多写一次。

事件类型（kind）：
- 他的事：他的个人/情感/关系事件（前任、分手、喜欢上谁等）；
- 她的事：她的回复里带出的具体经历（被老师叫去改画、被夸等）；
- 两人之间：他对她说的想念/喜欢/道歉/和好/吵架等关系事件；
- 校园或生活：他的校园/工作/日常/身体/钱/宠物等事件。

impact 存 JSON（mood/tension/energy/competence/attention 等轻量增量），与
domain.foundation.values() 现有 impact 读取方式兼容；appraisal/need/stance 是短句，
给 prompt 的 [最近发生] / review 的“态度”使用。expires=0，交给 forgetting 的
should_archive/should_forget 做读取时归档与夜间遗忘。
"""
from __future__ import annotations
import json
import os
import re

from domain import memory

SOURCE = "对话"
KINDS = ("他的事", "她的事", "两人之间", "校园或生活")

# ---- 文本归一化 / 寒暄 / 测试 / 问句 ----

_PUNCT_RE = re.compile(r"[\s\u3000，。！？!?；;、~～….,:：\"'“”‘’()（）\[\]【】<>《》]+")
_TRAIL_PARTICLE_RE = re.compile(r"(?:啊|呀|呢|吧|嘛|哦|啦|咯|呐|噢|哈|~)+$")
_CLAUSE_SPLIT = re.compile(r"[，,。！？!?；;\n]+")
_Q_TAIL_RE = re.compile(r"(?:吗|么|呢|嘛)\s*$")
_Q_WORDS = ("怎么", "为什么", "是不是", "能不能", "要不要", "该不该", "会不会", "有没有",
            "什么", "谁", "哪", "多少", "咋", "你觉得", "你说", "如何")
_FILLERS = ("其实", "就是", "然后", "对了", "话说", "那个", "哎", "唉", "嗯", "啊", "哦", "诶", "欸", "哈哈", "呃")

# 寒暄/应答：只含这些字符的短句不算事件。
CHITCHAT_CORE = {
    "", "在", "在吗", "在么", "在嘛", "在不在", "在吗在吗", "在不在呀", "在呢", "在的在的",
    "早", "早安", "早上好", "上午好", "午安", "中午好", "下午好", "晚上好", "晚安", "晚安啦", "晚安呀",
    "睡了吗", "睡了没", "睡了", "还没睡", "睡吧", "早点睡", "晚安晚安",
    "吃了吗", "吃了没", "吃了", "吃过了", "吃饭了吗", "吃了吗你", "吃饭没", "你吃了吗",
    "干嘛", "在干嘛", "干嘛呢", "在干嘛呢", "忙吗", "忙不忙", "在忙吗",
    "哈哈", "嘿嘿", "呵呵", "嘻嘻", "嗯", "嗯嗯", "哦", "哦哦", "啊", "好", "好的", "好呀", "好嘞",
    "行", "行吧", "可以", "ok", "okay", "收到", "知道了", "你好", "你好呀", "哈喽", "hello", "hi", "嗨",
    "谢了", "谢谢", "感谢", "厉害", "牛", "666", "笑死", "好耶", "支持", "嗯呢", "是的", "对", "对的",
    "没有", "没事", "算了", "随便", "都行", "也行",
}
CHITCHAT_CHARS = set("".join(CHITCHAT_CORE) + "哈嘿嘻呵呵嗯哦啊呀呢吧啦咯呐噢")
_META_EXACT = {
    "你是谁", "你是机器人", "你是机器人吗", "你是ai", "你是ai吗", "你叫什么", "你几岁", "你多大",
    "你是什么模型", "随便说说", "你好吗", "你好不好", "测试", "测试一下", "test", "testing",
}
_MATH_RE = re.compile(r"^\s*\d+\s*[+\-*/×÷]\s*\d+\s*=?\s*[?？]?\s*$")


def enabled() -> bool:
    """事件记忆开关：XIAOMAN_EVENT_MEMORY 默认开；0/false/no 关闭。"""
    return os.environ.get("XIAOMAN_EVENT_MEMORY", "1") not in ("0", "false", "no")


def _core(text: str) -> str:
    s = _PUNCT_RE.sub("", str(text or ""))
    s = _TRAIL_PARTICLE_RE.sub("", s)
    return s.lower()


def _is_chitchat(text: str) -> bool:
    core = _core(text)
    if not core or core in CHITCHAT_CORE:
        return True
    return len(core) <= 6 and set(core) <= CHITCHAT_CHARS


def _is_test_or_meta(text: str) -> bool:
    s = (text or "").strip()
    low = s.lower()
    if not s or _MATH_RE.match(s):
        return True
    if low in _META_EXACT or s in _META_EXACT:
        return True
    return s.startswith("测试") or low.startswith(("test", "testing"))


def _is_question_clause(c: str) -> bool:
    s = (c or "").strip()
    if not s:
        return True
    if s.endswith(("？", "?")):
        return True
    if _Q_TAIL_RE.search(s):
        return True
    return any(w in s for w in _Q_WORDS)


def _question_only(text: str) -> bool:
    parts = [c.strip() for c in _CLAUSE_SPLIT.split(text or "") if c.strip()]
    if not parts:
        return True
    return all(_is_question_clause(c) or _is_chitchat(c) for c in parts)


def _strip_filler(c: str) -> str:
    s = (c or "").strip()
    changed = True
    while changed:
        changed = False
        for f in _FILLERS:
            if s.startswith(f) and len(s) > len(f):
                s = s[len(f):].lstrip("，,、 ")
                changed = True
                break
    return s.strip()


def _short(s: str, limit: int = 80) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    if len(s) <= limit:
        return s
    cut = s[:limit]
    for p in ("，", "。", "；", ",", ";", " "):
        i = cut.rfind(p)
        if i >= limit * 0.5:
            return cut[:i].rstrip("，。；,; ") + "…"
    return cut.rstrip() + "…"


def _to_third(text: str, *, her: bool = False, couple: bool = False) -> str:
    """把第一人称口述转成事件摘要用的第三人称（他/她）。"""
    s = (text or "").strip()
    if her:
        for a, b in (("我妈妈", "她妈妈"), ("我爸爸", "她爸爸"), ("我妈", "她妈妈"), ("我爸", "她爸爸")):
            s = s.replace(a, b)
        s = s.replace("我们", "她们").replace("你们", "他们").replace("我", "她").replace("你", "他")
        if not s.startswith(("她", "她们")):
            s = "她" + s
    elif couple:
        for a, b in (("我妈妈", "他妈妈"), ("我爸爸", "他爸爸"), ("我妈", "他妈妈"), ("我爸", "他爸爸")):
            s = s.replace(a, b)
        s = s.replace("我们", "他和她").replace("咱们", "他和她").replace("咱俩", "他和她").replace("咱", "他")
        s = s.replace("我", "他").replace("你", "她")
        if not s.startswith(("他", "他和她")):
            s = "他" + s
    else:
        for a, b in (("我妈妈", "他妈妈"), ("我爸爸", "他爸爸"), ("我妈", "他妈妈"), ("我爸", "他爸爸")):
            s = s.replace(a, b)
        s = s.replace("我们", "他们").replace("咱们", "他们").replace("你们", "他们").replace("咱", "他")
        s = s.replace("我", "他").replace("你", "她")
        if not s.startswith(("他", "他们")):
            s = "他" + s
    return s


# ---- 词表 ----

COUPLE_YOU_WORDS = ("想你", "喜欢", "爱你", "想见你", "想抱", "想亲", "抱抱", "亲亲", "表白", "约会",
                     "在一起", "离不开你", "需要你", "在乎你")
COUPLE_REPAIR_WORDS = ("我错了", "对不起", "别生气", "别生气了", "不生气了", "原谅我", "我道歉", "我哄你")

EX_TERMS = ("前女友", "前男友", "前妻", "前夫", "前任")
EX_CUES = ("有新", "有男朋友", "有女朋友", "有新男友", "有新女友", "找了", "交了", "谈了", "分手", "复合",
           "结婚", "订婚", "怀孕", "联系", "找我", "回来", "搬走", "出国", "官宣", "脱单", "领证",
           "发消息", "给我发", "加我", "删了", "拉黑", "拒绝", "约我", "吵架", "冷战", "不理我", "生气了")
PARTNER_TERMS = ("女朋友", "男朋友", "对象", "女友", "男友")
PARTNER_CUES = ("分手", "吵架", "冷战", "和好", "复合", "生气", "不理我", "闹别扭", "哭了", "找我",
                "发消息", "打电话", "约我", "来找我", "搬走", "离开", "结婚", "订婚", "怀孕", "见家长",
                "官宣", "脱单", "出轨", "劈腿", "删了", "拉黑", "拒绝", "表白")
REUNION_WORDS = ("和好", "复合", "重归于好")
BREAKUP_WORDS = ("分手", "失恋", "被甩")

LIFE_TOPICS = (
    # 校园 / 学业
    "老师", "上课", "下课", "课", "作业", "考试", "挂科", "补考", "论文", "答辩", "评图", "交稿",
    "小组", "社团", "学生会", "宿舍", "寝室", "食堂", "画室", "学校", "学院", "专业", "图书馆",
    "自习", "操场", "讲座", "比赛", "奖学金", "毕业", "开学", "放假", "同学", "室友", "学长", "学姐",
    "考研", "保研", "教资", "四六级", "证书", "作品集", "毕设", "开题", "汇报",
    # 工作 / 钱
    "上班", "工作", "老板", "领导", "同事", "公司", "面试", "实习", "兼职", "辞职", "离职", "工资",
    "加班", "接单", "客户", "稿费", "钱", "房租", "画布", "颜料", "快递", "offer",
    # 生活 / 身体 / 家庭 / 宠物 / 休闲
    "猫", "狗", "宠物", "医院", "医生", "生病", "感冒", "发烧", "住院", "受伤", "失眠", "熬夜", "通宵",
    "没睡好", "睡不着", "搬家", "租房", "地铁", "公交", "天气", "下雨", "江滩", "日落", "散步", "奶茶",
    "火锅", "电影", "音乐", "旅行", "逛街", "公园", "咖啡", "做饭", "游戏", "衣服", "手机", "电脑",
    "朋友", "家人", "妈妈", "爸爸", "爸妈", "家里", "哥", "姐", "弟", "妹", "亲戚", "邻居", "画",
)

LIFE_MARKERS = (
    "被说", "被骂", "被夸", "被批评", "被挑刺", "被表扬", "被辞", "被录取", "被拒", "被叫", "被选",
    "被刷", "被罚", "被催", "被安排", "被吵", "被吵醒", "被拖", "被挂", "被点名", "被嫌弃", "被吐槽",
    "说了", "骂了", "夸了", "批评了", "被当众", "说形不准", "擦掉", "重画",
    "吵架", "吵了", "吵到", "吵醒", "闹别扭", "冷战", "和好", "复合", "分手", "失恋", "被甩", "表白",
    "约会", "在一起", "不理我", "生气了", "惹你生气",
    "养了", "领养", "买了", "接回", "带回家", "搬了", "搬家", "搬走", "辞职", "离职", "失业",
    "找到", "拿到", "考上", "录取", "录用", "通过", "获奖", "赢了", "中奖", "拿奖", "拿第一", "考了第一",
    "面试", "实习", "上班", "加班", "加班到", "赶完", "交稿", "交作业", "交了", "评图", "答辩", "毕业",
    "考试", "考完", "挂科", "补考", "开学", "放假", "生病", "感冒", "发烧", "住院", "受伤", "失眠",
    "睡不着", "没睡好", "熬夜", "通宵", "熬到",
    "丢了", "丢了工作", "拒绝", "去了", "来了", "回了", "遇到", "认识", "加了", "见了",
    "碰到", "发生", "出事", "收到", "接到", "开始", "决定", "申请", "报名", "投了", "接了", "换了",
    "换了工作", "换工作", "改了", "画完", "改完", "写完", "做完", "弄完", "完成", "结束", "没写完",
    "没交", "没做", "忘了", "拖了", "催了", "找我", "给我", "打电话", "发消息", "发微信", "催我",
    "骂我", "夸我", "说我", "叫我", "让我", "接我", "送我", "喜欢上", "动心", "有好感", "画到",
    "写到", "做到", "忙到", "赶作业", "赶稿", "赶论文", "复习", "备考", "接单", "接了个单",
    "回家了", "出门", "出去", "失败", "没考好", "考砸", "砸了", "没过", "没通过", "走丢",
)

# 无“我”也能成立的具体事件（时间/被/和/分手 开头）
_IMPLICIT_START_RE = re.compile(
    r"^(?:今天|昨天|昨晚|前天|刚才|刚刚|早上|上午|中午|下午|晚上|半夜|凌晨|周末|上周|这周|最近|这阵子)")
_GO_RE = re.compile(r"(?:去|来|回|看|逛|见|找|吃|喝|买|养|搬|交|考|面|约|加|认|遇)[^，。！？]{0,8}了")
_DURATION_RE = re.compile(
    r"(?:改|画|写|做|弄|赶|忙|熬|复习|练|加班|开会|上课|学)[^，。！？]{0,8}"
    r"(?:到|完|了一|了一[下晚整]|到[一二三四五六七八九十两\d]+点)")
_PARTY_EVENT_RE = re.compile(
    r"(?:被|挨|遭)[^，。！？]{0,8}(?:说|骂|夸|批|批评|挑刺|催|罚|辞|拒|录取|选|表扬|叫|找|吵|打|安排|拖|刷|挂|点名|嫌弃|吐槽)"
    r"|(?:老师|老板|领导|室友|同学|同事|朋友|家人|妈妈|爸爸|前女友|前男友|前任|女朋友|男朋友|对象)"
    r"[^，。！？]{0,8}(?:说|骂|夸|批评|挑刺|催|罚|辞|拒|吵|找我|发消息|打电话|结婚|住院|生病|出事|搬走)")

# 她的回复里的强事件线索（不含“刚下课/去食堂/回宿舍”这类日常流水）
_HER_MARKERS = (
    "被老师", "被老板", "被领导", "被室友", "被同学", "被夸", "被表扬", "被说", "被骂", "被批评",
    "被挑刺", "被叫", "被安排", "被催", "被罚", "被拒", "被录取", "被选", "评图", "答辩", "交稿",
    "交作业", "面试", "考试", "挂科", "补考", "生病", "感冒", "发烧", "住院", "受伤", "吵架",
    "闹别扭", "和好", "分手", "复合", "获奖", "拿奖", "拿到", "考上", "录取", "录用", "通过",
    "没写完", "没交", "没做完", "考完", "赶完", "改完", "画完", "写完", "做完", "弄完", "交完",
    "加班到", "学到", "改到", "画到", "写到", "做到", "忙到", "熬到", "改了一", "画了一", "忙了一",
    "熬了一", "赶了一", "加了一", "丢了", "走丢", "养了", "领养", "搬了", "摔了", "病了", "哭",
    "表白", "拒绝", "吵架", "原谅",
)
_HER_RE = re.compile(
    r"(?:被|挨|遭)[^，。！？]{0,8}(?:说|骂|夸|批评|挑刺|叫|罚|催|安排|选|录取|拒|刷|辞|点名)"
    r"|(?:改|画|写|做|弄|赶|忙|熬|复习|练|加班|开会)[^，。！？]{0,6}(?:到|完|了一|了一[下晚整]|到[一二三四五六七八九十两\d]+点)"
    r"|(?:去|逛|看|吃|喝)[^，。！？]{0,8}(?:江滩|公园|电影|展览|火锅|奶茶|咖啡|日落|操场|美术馆)")

# 评价/意图线索
PRAISE_WORDS = ("被夸", "被表扬", "被认可", "被看中", "被选上", "夸我", "表扬我", "说我画得好", "被点赞")
PRAISE_RE = re.compile(r"被[^，。！？]{0,8}(?:夸|表扬|认可|看中|选上|点赞)")
ACHIEVE_WORDS = ("找到工作", "找到实习", "考上", "录取", "录用", "通过", "获奖", "赢了", "中奖", "拿奖",
                 "拿第一", "考了第一", "拿到", "转正", "升职", "加薪", "画完", "改完", "写完", "做完",
                 "交完", "毕业", "被夸", "被表扬")
ACHIEVE_RE = re.compile(
    r"(?:收到|拿到)[^，。！？]{0,6}(?:offer|录用|录取|通知|奖金)"
    r"|(?:考|拿|得)了?第一|(?:考试|面试|答辩|评图)[^，。！？]{0,4}过了")
CRITICISM_WORDS = ("被说", "被骂", "被批评", "被挑刺", "被罚", "被催", "被当众", "说形不准", "被否定",
                   "被拒", "被刷", "被辞", "挨骂", "挨批", "被点名", "被说教", "挨说", "被嫌弃", "被吐槽")
CRITICISM_RE = re.compile(
    r"被[^，。！？]{0,8}(?:说|骂|批评|挑刺|批(?!准)|罚|催|否|拒|刷|辞|点名|嫌弃|吐槽)"
    r"|(?:老师|老板|领导|室友|同学|同事)[^，。！？]{0,6}(?:说|骂|批评|挑刺|训)我")
TROUBLE_WORDS = ("出事", "进医院", "抢救", "车祸", "家里出事")
HEALTH_WORDS = ("生病", "感冒", "发烧", "住院", "受伤", "病了", "头疼", "胃疼", "拉肚子", "过敏", "牙疼", "骨折", "不舒服")
SLEEP_WORDS = ("熬夜", "通宵", "没睡好", "失眠", "睡不着", "吵醒", "吵到", "熬到", "没睡")
LOSS_WORDS = ("丢了", "丢了工作", "被拒", "挂科", "挂了", "没写完", "没交", "没做完", "没考上", "落榜",
              "失败", "被刷", "被辞", "吵翻", "没考好", "考砸", "砸了", "没过", "没通过", "走丢")
CONFLICT_WORDS = ("吵架", "吵了", "吵起来", "冷战", "闹别扭", "别扭", "矛盾", "争执", "不理我", "生气了", "惹你生气", "翻脸")
PET_WORDS = ("猫", "狗", "宠物", "仓鼠", "兔子", "乌龟", "鸟")
PET_VERBS = ("养", "领养", "收养", "买了", "接回", "带回家", "捡")
CHANGE_WORDS = ("辞职", "离职", "换工作", "换了", "搬家", "搬了", "搬走", "退学", "休学", "转专业", "换专业", "开始", "决定", "换个")
STRESS_WORDS = ("考试", "作业", "论文", "答辩", "评图", "小组", "面试", "申请", "报名", "加班", "赶", "复习",
                "备考", "截止", "ddl", "DDL", "毕设", "作品集", "开题", "汇报", "赶作业", "赶稿", "赶论文",
                "改到", "画到", "写到", "做到", "忙到", "熬到", "改画", "改稿", "画稿", "改图", "稿子", "交稿",
                "交作业", "补考")
STRESS_RE = re.compile(
    r"(?:改|画|写|做|弄|赶|忙|熬|复习|练)[^，。！？]{0,8}(?:到|完|了一|了一[下晚整]|到[一二三四五六七八九十两\d]+点)")
MONEY_WORDS = ("借钱", "钱", "房租", "工资", "画布", "颜料", "涨价", "贵", "穷", "花呗", "信用卡", "账单",
               "生活费", "接单", "稿费", "兼职")
CRUSH_WORDS = ("喜欢上", "动心", "有好感", "暗恋", "表白")
POSITIVE_WORDS = ("江滩", "日落", "江边", "散步", "奶茶", "火锅", "电影", "音乐", "旅行", "逛街", "公园",
                  "好吃", "开心", "高兴", "笑", "玩", "喜欢", "顺利", "轻松", "放空", "晒太阳", "咖啡",
                  "买了", "买到了", "出去玩", "吃火锅", "喝奶茶")
NEGATIVE_WORDS = ("难受", "难过", "烦", "委屈", "崩", "累", "堵", "生气", "郁闷", "焦虑", "害怕", "孤单",
                  "孤独", "不爽", "糟", "倒霉", "出事", "疼", "困")

_REPLY_COMFORT_WORDS = ("我在", "听着", "心疼", "陪", "慢慢", "先别", "抱", "不怪", "不是你的错", "不容易", "辛苦", "别")
_REPLY_HAPPY_WORDS = ("真好", "太好了", "恭喜", "厉害", "不错", "哈哈", "替你高兴", "想听", "叫什么", "然后呢", "好棒", "羡慕", "可爱")

# ---- 字段生成表：appraisal（评价/目标相关）/ need（需要）/ stance（她的态度） ----

_TEXT = {
    "affection": ("想靠近，想知道对方怎么想", "想确认对方的心意，想被接住", "不绕，直接给回应"),
    "repair": ("关系缓过来了，松了口气", "想确认关系稳不稳，不想翻旧账", "不翻旧账，先接住"),
    "conflict": ("关系卡住了，心里不踏实", "想有人听他把话说完", "先听他说，不急着评价"),
    "breakup": ("像被丢下，心里空了一块", "想有人陪着缓一缓，不想被追问", "不评价，先听他说"),
    "reunion": ("兜了一圈又靠近了，又松又有点乱", "想有人听他说说，不急着下判断", "不评价，先听他说"),
    "ex": ("旧事被翻出来，有点被刺到", "想有人陪着缓一缓，不想被追问", "不评价，先听他说"),
    "criticism": ("像被否定了一下，有点不服又有点闷", "想被理解，不想被讲道理", "先听他说，不急着评价"),
    "trouble": ("家里出了事，心里发紧", "想有人听他说说，不急着追问", "先听他说，不急着追问"),
    "health": ("身体不舒服，有点担心", "想被关心，想歇一歇", "先问他难不难受，不催"),
    "sleep": ("没睡够，脑子发沉", "想歇一歇，不想被催", "先让他缓一缓，不急着讲事情"),
    "loss": ("原本在手里的东西没了，心里空落落的", "想有人陪着缓一缓", "不评价，先听他说"),
    "achievement": ("努力被看见了/有着落了，松了口气", "想被认可，想有人跟着高兴", "替他高兴，想多听两句"),
    "pet": ("生活里多了个伴，挺开心，想分享", "想分享，想被回应", "替他高兴，想听细节"),
    "change": ("生活要换个样子了，有点乱也有点期待", "想有人听他想想下一步，不急着出主意", "顺着他说，不急着出主意"),
    "stress": ("事压着，得赶紧弄完，有点紧", "想有人听他说说，或者给个实际的支点", "顺着他的事接，不抢话"),
    "money": ("钱的事让人发紧", "想有人商量一下，不想被说教", "先听他说，不急着给意见"),
    "crush": ("心里有人了，有点乱，想说说", "想有人听他讲讲，不急着下判断", "不评价，先听他说"),
    "positive": ("这件事让他心情好了点", "想分享，想被回应", "接一句，想听细节"),
    "negative": ("这件事让他有点堵", "想被人听见，不想被急着安慰", "先听他说，不急着评价"),
    "neutral": ("这件事对他有点分量，值得记一下", "想被听见，想有人接一句", "不评价，先听着"),
}

_HER_TEXT = {
    "affection": ("想靠近，想知道对方怎么想", "想确认心意", "不绕，直接接住"),
    "repair": ("关系缓过来了，松了口气", "想确认关系稳不稳", "不翻旧账，先接住"),
    "conflict": ("和人闹了点别扭，心里不太舒服", "想被听一句，不想被劝", "轻描淡写，不主动铺开"),
    "breakup": ("像被丢下，心里空了一块", "想有人陪着缓一缓", "不评价，先听她说"),
    "reunion": ("兜了一圈又靠近了，又松又有点乱", "想缓一缓", "轻描淡写"),
    "ex": ("旧事被翻出来，有点被刺到", "想有人陪着缓一缓", "不评价，先听她说"),
    "criticism": ("被说了两句，有点闷，但想把它改好", "想被理解，不想被追着问", "可以自然提一点，不铺开"),
    "trouble": ("出了点事，心里发紧", "想被听一句", "轻描淡写"),
    "health": ("身体不太舒服，有点没力气", "想歇一歇，不想被安排", "提一句就好，不卖惨"),
    "sleep": ("没睡够，脑子发沉", "想歇一歇", "轻描淡写，不主动卖惨"),
    "loss": ("事情没成，有点失落", "想缓一缓，不想被追问", "可以自然提一点"),
    "achievement": ("把事情做成了，心里松了点", "想被回应，想有人跟着高兴", "愿意讲一点，不炫耀"),
    "pet": ("生活里多了个伴，挺开心", "想分享", "愿意讲一点"),
    "change": ("生活有点变动，还在适应", "想说说，不急着被安排", "可以自然提一点"),
    "stress": ("事情压着，有点紧", "想有人听听，或给个实际的支点", "顺着说，不铺开"),
    "money": ("钱的事有点紧", "想商量一下，不想被说教", "提一点，不细算"),
    "crush": ("心里有人了，有点乱", "想说说，不急着下判断", "轻描淡写"),
    "positive": ("出去走了走，松了点", "想分享那一下", "愿意讲一点"),
    "negative": ("有点闷，还没缓过来", "想被听一句", "轻描淡写，不主动卖惨"),
    "neutral": ("今天有件小事值得说一下", "想被听见", "可以自然提一点"),
}

_IMPACT = {
    "affection": {"mood": 0.08, "tension": 0.02},
    "repair": {"mood": 0.06, "tension": -0.06},
    "conflict": {"mood": -0.1, "tension": 0.1},
    "breakup": {"mood": -0.18, "tension": 0.12},
    "reunion": {"mood": 0.06, "tension": 0.05},
    "ex": {"mood": -0.15, "tension": 0.1},
    "criticism": {"mood": -0.12, "tension": 0.08, "competence": -0.08},
    "trouble": {"mood": -0.14, "tension": 0.12},
    "health": {"mood": -0.1, "energy": -0.1},
    "sleep": {"mood": -0.08, "energy": -0.12},
    "loss": {"mood": -0.16, "tension": 0.1},
    "achievement": {"mood": 0.12, "competence": 0.08},
    "pet": {"mood": 0.1},
    "change": {"mood": -0.02, "tension": 0.04},
    "stress": {"mood": -0.06, "tension": 0.08, "attention": 0.04},
    "money": {"mood": -0.08, "tension": 0.07},
    "crush": {"mood": 0.06, "tension": 0.05},
    "positive": {"mood": 0.08},
    "negative": {"mood": -0.08, "tension": 0.05},
    "neutral": {"mood": 0.0, "attention": 0.03},
}

_NEG_BUCKETS = {"criticism", "trouble", "health", "sleep", "loss", "conflict", "breakup", "ex", "negative", "money", "stress"}
_DEEP_BUCKETS = {"breakup", "ex", "criticism", "trouble", "health", "loss", "money", "conflict", "crush"}
_COUPLE_BUCKET = {"affection": "affection", "repair": "repair", "conflict": "conflict", "breakup": "breakup"}
_PEOPLE = (
    "前女友", "前男友", "前妻", "前夫", "新男友", "新女友", "男朋友", "女朋友", "男友", "女友", "对象",
    "喜欢的人", "暗恋的人", "陈老师", "导师", "老师", "小唐", "阿禾", "学长", "学姐", "室友", "同学",
    "朋友", "老板", "领导", "同事", "家人", "妈妈", "爸爸", "爸妈", "家里", "哥哥", "姐姐", "弟弟",
    "妹妹", "猫", "狗", "宠物", "医生", "护士", "顾客", "客户",
)


# ---- 分类 ----

def _couple_kind(t: str) -> str:
    """他对她说的两人关系事件：affection / repair / conflict / breakup / ''。"""
    if "我们" in t or "咱" in t:
        if "分手" in t:
            return "breakup"
        if any(w in t for w in ("吵架", "冷战", "闹别扭", "吵了")):
            return "conflict"
        if any(w in t for w in REUNION_WORDS):
            return "repair"
        if any(w in t for w in ("在一起", "算什么", "什么关系", "约会", "表白")):
            return "affection"
    if "我" in t and "你" in t:
        if any(w in t for w in ("吵架", "冷战", "闹别扭", "惹你生气", "不理你")):
            return "conflict"
        if any(w in t for w in COUPLE_REPAIR_WORDS):
            return "repair"
        if any(w in t for w in COUPLE_YOU_WORDS):
            return "affection"
    if "我" in t and any(w in t for w in ("吃醋", "想你了")):
        return "affection"
    if "你" in t and not any(w in t for w in ("你爸", "你妈", "你们", "你室友", "你朋友", "你老板", "你老师")):
        if any(w in t for w in ("想你了", "想见你", "喜欢你", "爱你")):
            return "affection"
    if any(w in t for w in COUPLE_REPAIR_WORDS) and len(t) <= 20:
        return "repair"
    return ""


def _ex_event(t: str) -> bool:
    return any(w in t for w in EX_TERMS) and any(w in t for w in EX_CUES)


def _partner_event(t: str) -> bool:
    return any(w in t for w in PARTNER_TERMS) and any(w in t for w in PARTNER_CUES)


def _reunion_hit(t: str) -> bool:
    return any(w in t for w in REUNION_WORDS) and ("我" in t or "咱" in t or "我们" in t)


def _breakup_hit(t: str) -> bool:
    if not any(w in t for w in BREAKUP_WORDS):
        return False
    return ("我" in t or "咱" in t or t.startswith(("分手", "失恋", "被甩")) or "我们" in t)


def _praise_hit(t: str) -> bool:
    return any(w in t for w in PRAISE_WORDS) or bool(PRAISE_RE.search(t))


def _achieve_hit(t: str) -> bool:
    return any(w in t for w in ACHIEVE_WORDS) or bool(ACHIEVE_RE.search(t))


def _criticism_hit(t: str) -> bool:
    return any(w in t for w in CRITICISM_WORDS) or bool(CRITICISM_RE.search(t))


def _loss_hit(t: str) -> bool:
    return any(w in t for w in LOSS_WORDS)


def _pet_hit(t: str) -> bool:
    return any(w in t for w in PET_WORDS) and any(w in t for w in PET_VERBS)


def _stress_hit(t: str) -> bool:
    return any(w in t for w in STRESS_WORDS) or bool(STRESS_RE.search(t))


def _has_event_marker(t: str) -> bool:
    if any(w in t for w in LIFE_MARKERS):
        return True
    return bool(_GO_RE.search(t) or _DURATION_RE.search(t) or _PARTY_EVENT_RE.search(t))


def _life_event(t: str) -> bool:
    if not _has_event_marker(t):
        return False
    return any(w in t for w in LIFE_TOPICS)


def _personal_event(t: str) -> bool:
    if not ("我" in t or "咱" in t or "被" in t or _IMPLICIT_START_RE.match(t)):
        return False
    return _has_event_marker(t)


def _bucket(t: str, *, ex_hit: bool = False, breakup_hit: bool = False, reunion_hit: bool = False) -> str:
    if reunion_hit:
        return "reunion"
    if breakup_hit:
        return "breakup"
    if ex_hit:
        return "ex"
    if _praise_hit(t) or _achieve_hit(t):
        return "achievement"
    if _criticism_hit(t):
        return "criticism"
    if any(w in t for w in TROUBLE_WORDS):
        return "trouble"
    if any(w in t for w in HEALTH_WORDS):
        return "health"
    if any(w in t for w in SLEEP_WORDS):
        return "sleep"
    if _loss_hit(t):
        return "loss"
    if any(w in t for w in CONFLICT_WORDS):
        return "conflict"
    if _pet_hit(t):
        return "pet"
    if any(w in t for w in CHANGE_WORDS):
        return "change"
    if _stress_hit(t):
        return "stress"
    if any(w in t for w in MONEY_WORDS):
        return "money"
    if any(w in t for w in CRUSH_WORDS):
        return "crush"
    if any(w in t for w in POSITIVE_WORDS):
        return "positive"
    if any(w in t for w in NEGATIVE_WORDS):
        return "negative"
    return "neutral"


def _people(text: str, *, kind: str, couple: bool) -> str:
    t = text or ""
    used = [False] * len(t)
    found = []
    for w in sorted(_PEOPLE, key=len, reverse=True):
        start = 0
        while True:
            i = t.find(w, start)
            if i < 0:
                break
            end = i + len(w)
            if not any(used[i:end]):
                found.append((i, w))
                for k in range(i, end):
                    used[k] = True
            start = i + 1
    found.sort()
    words = []
    for _, w in found:
        if w not in words:
            words.append(w)
    words = words[:4]
    if words:
        return "、".join(words)
    if couple:
        return "他、她"
    return "她" if kind == "她的事" else "他"


def _summary_clauses(t: str) -> str:
    parts = []
    for c in _CLAUSE_SPLIT.split(t or ""):
        c = _strip_filler(c.strip())
        if not c or _is_question_clause(c):
            continue
        parts.append(c)
    return "，".join(parts)


# ---- 字段生成 ----

def _reply_has(reply: str, words) -> bool:
    r = reply or ""
    return any(w in r for w in words)


def _make(kind: str, bucket: str, summary: str, people: str, *, her: bool = False,
          couple: str = "", intent: str = "", reply: str = "", emotion=None) -> dict:
    table = _HER_TEXT if her else _TEXT
    appraisal, need, stance = table.get(bucket, table["neutral"])
    if not her:
        if bucket in _NEG_BUCKETS and (intent == "comfort" or _reply_has(reply, _REPLY_COMFORT_WORDS)):
            stance = "先接住他，不急着讲道理"
        elif bucket in ("achievement", "pet", "positive") and _reply_has(reply, _REPLY_HAPPY_WORDS):
            stance = "替他高兴，想听细节" if bucket == "pet" else "替他高兴，想多听两句"
    imp = dict(_IMPACT.get(bucket, _IMPACT["neutral"]))
    if her:
        imp = {k: round(float(v) * 0.8, 2) for k, v in imp.items()}
    if isinstance(emotion, dict):
        try:
            v = float(emotion.get("valence") or 0.0)
        except Exception:
            v = 0.0
        if abs(v) > 1e-9:
            base = float(imp.get("mood", 0.0))
            imp["mood"] = round(max(-0.25, min(0.25, base + 0.3 * v)), 2)
        try:
            load = float(emotion.get("load") or 0.0)
        except Exception:
            load = 0.0
        if load >= 40 and "tension" in imp:
            imp["tension"] = round(min(0.25, float(imp["tension"]) + 0.03), 2)
    if her:
        disclosure = 1
    elif bucket in _DEEP_BUCKETS or couple in ("affection", "repair", "breakup", "conflict"):
        disclosure = 2
    else:
        disclosure = 1
    confidence = 0.8 if bucket not in ("neutral", "negative", "positive") else 0.7
    return {
        "kind": kind,
        "summary": _short(summary, 60),
        "people": people,
        "appraisal": _short(appraisal, 40),
        "need": _short(need, 40),
        "stance": _short(stance, 40),
        "impact": json.dumps(imp, ensure_ascii=False, sort_keys=True),
        "disclosure": disclosure,
        "confidence": confidence,
        "source": SOURCE,
        "bucket": bucket,
    }


def _his_event(t: str) -> dict | None:
    couple = _couple_kind(t)
    if couple:
        return {"kind": "两人之间", "couple": couple, "bucket": _COUPLE_BUCKET.get(couple, "affection")}
    ex_hit = _ex_event(t)
    partner_hit = _partner_event(t)
    reunion_hit = _reunion_hit(t)
    breakup_hit = _breakup_hit(t)
    if ex_hit or partner_hit:
        return {"kind": "他的事", "couple": "", "ex_hit": ex_hit, "breakup_hit": breakup_hit,
                "reunion_hit": reunion_hit, "bucket": _bucket(t, ex_hit=ex_hit, breakup_hit=breakup_hit,
                                                              reunion_hit=reunion_hit)}
    if breakup_hit:
        return {"kind": "他的事", "couple": "", "ex_hit": False, "breakup_hit": True,
                "reunion_hit": reunion_hit, "bucket": "breakup"}
    first = ("我" in t or "咱" in t)
    if not first:
        if "你" in t:
            return None
        if not (_IMPLICIT_START_RE.match(t) or t.startswith(("被", "和", "跟", "分手", "失恋", "复合"))):
            return None
    if _life_event(t):
        return {"kind": "校园或生活", "couple": "", "ex_hit": False, "breakup_hit": breakup_hit,
                "reunion_hit": reunion_hit, "bucket": _bucket(t, breakup_hit=breakup_hit, reunion_hit=reunion_hit)}
    if _personal_event(t):
        return {"kind": "他的事", "couple": "", "ex_hit": False, "breakup_hit": breakup_hit,
                "reunion_hit": reunion_hit, "bucket": _bucket(t, breakup_hit=breakup_hit, reunion_hit=reunion_hit)}
    return None


def _her_marker(c: str) -> bool:
    return any(w in c for w in _HER_MARKERS) or bool(_HER_RE.search(c))


def _extract_her(reply: str) -> dict | None:
    r = (reply or "").strip()
    if not r or _is_chitchat(r) or _question_only(r):
        return None
    clauses = [c.strip() for c in _CLAUSE_SPLIT.split(r) if c.strip()]
    if not any(not _is_question_clause(c) and _her_marker(c) for c in clauses):
        return None
    bucket = _bucket(r)
    src = _summary_clauses(r) or r
    summary = _to_third(src, her=True)
    people = _people(r, kind="她的事", couple=False)
    return _make("她的事", bucket, summary, people, her=True)


# ---- 对外接口 ----

def extract(his: str, reply: str = "", *, decision=None, emotion=None, safety: str = "") -> dict | None:
    """纯函数：从一轮 (his, reply, decision/intent, emotion) 抽 0–1 条有信息量的事件。

    返回事件字段 dict（kind/summary/people/appraisal/need/stance/impact/disclosure/
    confidence/source/bucket）；寒暄、测试、问句、无信息、安全/敏感输入返回 None。
    """
    t = (his or "").strip()
    if not t or safety:
        return None
    try:
        from domain import safety as safety_mod
        if safety_mod.classify(t):
            return None
    except Exception:
        pass
    if _is_test_or_meta(t):
        return None
    intent = ""
    if isinstance(decision, dict):
        intent = str(decision.get("intent") or "")
    elif isinstance(decision, str):
        intent = decision
    # 他这句是寒暄/纯问句时不写“他的事”，但她的回复里如果有具体经历，仍可作为“她的事”。
    if not _is_chitchat(t) and not _question_only(t):
        found = _his_event(t)
        if found:
            kind = found["kind"]
            couple = found["couple"]
            bucket = found["bucket"]
            src = _summary_clauses(t) or t
            if couple == "repair" and not any(w in t for w in REUNION_WORDS):
                summary = "他先低头想缓和"
            else:
                summary = _to_third(src, couple=bool(couple))
            people = _people(t, kind=kind, couple=bool(couple))
            return _make(kind, bucket, summary, people, couple=couple, intent=intent,
                         reply=reply, emotion=emotion)
    return _extract_her(reply)


def _now_ts(now):
    if now is None:
        return None
    if hasattr(now, "timestamp"):
        try:
            return float(now.timestamp())
        except Exception:
            return None
    try:
        return float(now)
    except Exception:
        return None


def _dedupe_key(kind, summary) -> str:
    s = re.sub(r"[\s，。！？!?；;、,.：:]+", "", str(summary or ""))
    return f"{kind or ''}|{s}"


def record(his: str, reply: str = "", *, session_id: str = "default", request_id: str = "",
           decision=None, emotion=None, now=None, safety: str = "") -> dict:
    """抽取并写 0–1 条事件到 events；返回 {written, id?, reason, kind?, summary?}。

    幂等：同一 request_id 用 claim_effect("event_memory") 只写一次；同会话最近事件里
    kind+summary 相同的也不重复写；写失败静默返回 error（调用方不得因此影响回复）。
    """
    if not enabled():
        return {"written": False, "reason": "disabled"}
    try:
        ev = extract(his, reply, decision=decision, emotion=emotion, safety=safety)
    except Exception as exc:
        return {"written": False, "reason": "error", "error": type(exc).__name__}
    if not ev:
        return {"written": False, "reason": "low_info"}
    try:
        if request_id and not memory.claim_effect(session_id, request_id, "event_memory"):
            return {"written": False, "reason": "duplicate_request"}
    except Exception as exc:
        return {"written": False, "reason": "error", "error": type(exc).__name__}
    ts_now = _now_ts(now)
    try:
        recent = memory.recent_events(12, include_static=False, session_id=session_id, now=ts_now)
    except Exception:
        recent = []
    key = _dedupe_key(ev["kind"], ev["summary"])
    for e in recent:
        if _dedupe_key(e.get("kind"), e.get("summary")) == key:
            return {"written": False, "reason": "duplicate_content", "id": e.get("id")}
    try:
        eid = memory.add_event(
            ev["summary"], kind=ev["kind"], static=False, people=ev["people"],
            impact=ev["impact"], appraisal=ev["appraisal"], need=ev["need"], stance=ev["stance"],
            disclosure=ev["disclosure"], source=SOURCE, confidence=ev["confidence"],
            expires=0, at=ts_now, session_id=session_id,
        )
    except Exception as exc:
        return {"written": False, "reason": "error", "error": type(exc).__name__}
    return {"written": True, "id": eid, "reason": "ok", "kind": ev["kind"], "summary": ev["summary"]}
