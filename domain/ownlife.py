"""她自己的生活小事：让"她的日子"有正在发生的事，不是只对他有反应。

每天按日期确定性挑 1 条（同一天不会变），只在他问"在干嘛/今天/最近"时注入一条。
刻意避开"三句不离画"：饮食、室友、快递、手机、课、路上、小麻烦、小确幸混着来。

归属/社会支持（论文依据，工程近似）：
- Baumeister & Leary (1995), "The need to belong: Desire for interpersonal attachments as a fundamental
  human motivation", Psychological Bulletin 117(3)：归属需要是基本动机；被接住/被记得、被落单都会真的
  落在她当天状态里，所以 EVENTS 除了日常琐事，还混入“被室友/阿禾/陈老师接住”“被落单”类小事（`belong` 标签）。
- Cohen & Wills (1985), "Stress, social support, and the buffering hypothesis", Psychological Bulletin 98(2)：
  社会支持既有直接效应，也在压力时起缓冲；帮忙/被帮忙、被照顾的小事（`support`/`help` 标签）不是任务、
  不计分、不催她完成，只是她日子里会发生的事——可以随口提，也可以不提。

标签约定（EVENTS 第二项）：原有 campus/out/rest/food/... 是生活场景；新增 `belong`（被接住/被排斥/被记得）
与 `support`（帮忙/被帮忙/被照顾），`exclude` 标被落单、`help` 标帮忙/被帮忙，便于区分正负向。
旧标签、pick_events/block 的返回类型和按日期确定性选法都不变。
"""
from __future__ import annotations
import datetime
import hashlib

EVENTS = [
    ("和室友因为外放吵了两句，后来各退一步。", ('campus', 'roommate')),
    ("社团例会讨论招新，她全程在走神。", ('campus', 'club')),
    ("填综测/奖学金材料，算分算到头疼。", ('campus', 'study')),
    ("大创/比赛组队，群里没人愿意当组长。", ('campus', 'study')),
    ("找学长问考研/实习的事，听完更迷茫。", ('campus', 'future')),
    ("和陈老师聊以后干嘛，没被骂但更慌了。", ('campus', 'future', 'teacher')),
    ("和室友拼奶茶，算是和好了。", ('campus', 'roommate', 'food')),
    ("早八差点迟到，冲进教室刚好点名。", ("campus", "morning")),
    ("小组作业群里催进度，没人回。", ("campus", "study")),
    ("做小组汇报的PPT做到半夜。", ("campus", "study", "night")),
    ("去食堂发现新窗口排长队。", ("campus", "food")),
    ("去驿站取快递，排了十分钟。", ("campus", "errand")),
    ("操场校园跑打卡，跑两圈就喘。", ("campus", "sport")),
    ("抢下周的选修课，教务系统崩了。", ("campus", "study")),
    ("社团开例会，讨论招新活动。", ("campus", "club")),
    ("去老师办公室交结课作业，被说了一句。", ("campus", "teacher")),
    ("班里填综测材料，算分算到头晕。", ("campus", "study")),
    ("去听考研/保研讲座，听完更迷茫。", ("campus", "future")),
    ("六级考完对答案，不想说话。", ("campus", "study")),
    ("体测前临时抱佛脚练八百米。", ("campus", "sport")),
    ("和同学在食堂吐槽老师，越说越起劲。", ("campus", "friend", "food")),
    ("图书馆占座，坐下先刷了半小时手机。", ("campus", "study")),
    ("窝在宿舍打了一下午游戏，输多赢少。", ("rest", "game")),
    ("追剧追到凌晨，第二天起不来。", ("rest", "drama")),
    ("和室友开黑打了两把，笑到肚子疼。", ("rest", "game", "roommate")),
    ("刷完一部老剧，结尾有点烂。", ("rest", "drama")),
    ("躺床上刷短视频，一抬头两小时没了。", ("rest", "phone")),
    ("边吃泡面边看综艺，笑得差点呛到。", ("rest", "drama", "food")),
    ("在家睡到中午，被我妈掀被子。", ("rest", "family")),
    ("陪外婆去江边走走，回来买了橘子。", ("out", "family")),
    ("和高中同学约在夷陵广场，吃了碗红油小面。", ("out", "friend", "food")),
    ("帮家里贴春联，胶带怎么都粘不住。", ("family", "home")),
    ("去粮道街吃了碗糊汤粉，辣得直吸气。", ("out", "food")),
    ("昙华林旧书店翻到一本旧画册，没买。", ("out", "book")),
    ("坐轮渡去汉口，江风把头发吹得乱七八糟。", ("out", "weather")),
    ("去江滩看人放风筝，蹲到腿麻。", ("out", "walk")),
    ("去省博看免费展，排队排了半小时。", ("out",)),
    ("司门口买了双袜子，顺便吃了碗热干面。", ("out", "money")),
    ("去得胜桥买烧饼，排了十分钟。", ("out", "food")),
    ("黎黄陂路看老房子，拍了几张墙角的照片。", ("out", "photo")),
    ("菜市场买了两个橘子，老板多塞了一个。", ("out", "food", "money")),
    ("东湖走了一段，回来公交坐反了方向。", ("out", "commute")),
    ("街道口逛书店，站着看完半本小说。", ("out", "book")),
    ("去光谷买文具，人多得头晕。", ("out", "money")),
    ("早上起晚了，抓了片面包就往教室跑。", ("morning",)),
    ("课间在楼下买了杯冰豆浆，太甜了。", ("food",)),
    ("下课回宿舍路上，看见一只橘猫蹲在电动车座上。", ("cat", "路上")),
    ("室友把吹风机借走，到现在还没还。", ("roommate",)),
    ("快递丢在驿站两天了，懒得去拿。", ("errand",)),
    ("外卖等了一个小时，汤都凉了。", ("food",)),
    ("今天公共课点名，差点迟到。", ("class",)),
    ("晚上本来想早睡，刷短视频刷到一点。", ("night",)),
    ("把攒了半个月的衣服洗了，阳台终于空了。", ("chores",)),
    ("超市鸡蛋打折，拎了一袋回来。", ("food", "money")),
    ("手机膜边角翘起来，贴了张新的，有气泡。", ("phone",)),
    ("画材店老板说下个月画布还要涨。", ("art", "money")),
    ("和室友一起拼了杯奶茶，第二杯半价。", ("roommate", "food")),
    ("在图书馆占了个靠窗的位置，坐了一下午。", ("study",)),
    ("晚上去操场走了两圈，风有点凉。", ("night", "walk")),
    ("接了个小单，对方改了三遍要求。", ("work", "art")),
    ("去看了个免费的小展，人不多。", ("art", "out")),
    ("坐公交坐过站了，干脆走回来。", ("commute",)),
    ("今天降温，翻出厚外套，发现口袋里有去年的纸巾。", ("weather",)),
    ("宿舍楼下新开了家店，排队排到路边。", ("food", "roommate")),
    ("晚上饿了，泡了碗面，加了个蛋。", ("food", "night")),
    ("把上学期没交的作业翻出来补了两页。", ("study",)),
    ("耳机右耳没声了，凑合用着。", ("phone",)),
    ("和家里视频，我妈问了两遍钱够不够。", ("family",)),
    ("在二手群蹲到一个便宜画架，犹豫了半天没下单。", ("money", "art")),
    ("隔壁宿舍在吵架，隔着门听不清。", ("roommate",)),
    ("早八差点睡过头，室友把我拍醒的。", ("morning", "roommate")),
    ("江边风大，围巾绕了两圈还是冷。", ("walk", "weather")),
    ("今天一句正经话都没跟人说，倒也不难受。", ("alone",)),
    ("把房间收拾了一遍，从床底下扫出三块钱。", ("chores",)),
    ("下雨没带伞，躲在便利店门口等雨停。", ("weather",)),
    ("晚饭在食堂吃的，新出的窗口踩雷了。", ("food",)),
    ("报名了一个校内的小比赛，还没想好画什么。", ("study", "art")),
    ("路过新开的咖啡店，9.9 一杯，排了二十分钟。", ("food", "money")),
    ("一整天没碰画架，晚上有点心虚，又觉得歇一天也行。", ("art", "rest")),
    ("和阿禾去江汉路逛二手，什么都没买，脚走酸了。", ("out", "friend")),
    ("窝在床上追剧追到下午三点，起来天都暗了。", ("rest", "drama")),
    ("刷到一张演出票，太贵，加进收藏夹就算看过了。", ("money", "out")),
    ("把小红书收藏的装修图翻了一遍，想以后自己住要什么样。", ("phone", "future")),
    ("今天不想画，就把画架挪到墙角，眼不见心不烦。", ("art", "rest")),
    # ---- 归属 / 社会支持：被接住、被落单、帮忙/被帮忙（不是任务、不计分） ----
    ("早八没爬起来，室友小唐帮她把到课名字划上了。", ("campus", "belong", "roommate", "morning")),
    ("在楼道听见小唐和隔壁宿舍约火锅，没叫她，她装作没听见。", ("campus", "belong", "exclude", "roommate")),
    ("小组汇报卡壳，阿禾在底下冲她点头，她硬着头皮讲完了。", ("campus", "belong", "friend", "study")),
    ("在办公室门口碰见陈老师，她以为要被说，结果老师只问她最近睡够没有。", ("campus", "belong", "teacher")),
    ("社团招新没人愿意守摊位，部长最后说“我来吧”，她松了口气。", ("campus", "belong", "club")),
    ("小组群里她说做不完，居然有人回“我帮你分担一页”。", ("campus", "belong", "support", "study")),
    ("和家里视频，我妈说“钱不够就说，别硬撑”。", ("family", "belong", "support")),
    ("阿禾记得她不吃香菜，点单的时候替她说了。", ("campus", "belong", "friend", "food")),
    ("体测跑八百米，小唐在终点喊她名字，她咬牙跑完了。", ("campus", "belong", "roommate", "sport")),
    ("小唐发烧，她跑了两趟药店，回来还被嫌药苦。", ("campus", "support", "help", "roommate")),
    ("她帮阿禾改了两页简历，阿禾请她喝了杯奶茶。", ("campus", "support", "help", "friend", "food")),
    ("她帮室友带了一天的饭，室友回来塞给她一袋橘子。", ("campus", "support", "help", "roommate", "food")),
    ("搬快递上楼搬不动，路过的男生搭了把手，她连说谢谢。", ("campus", "support", "errand")),
    ("她帮班长收了一摞表，班长回头在群里@她说了句谢谢。", ("campus", "support", "help", "study")),
    ("在食堂忘带校园卡，后面排队的女生替她刷了，她追着转钱。", ("campus", "support", "food")),
    ("给外婆拎菜上楼，外婆一路念叨“慢点慢点”。", ("family", "support", "belong")),
    ("她陪阿禾去校医院拿药，等号的时候把一集剧看完了。", ("campus", "support", "help", "friend")),
]

DAY_BUCKETS = 3     # 一天按三段各挑一条

# 归属/支持类小事（供测试/后续提示词筛选用；仍走同一套按日期确定性挑选，不变成任务）
BELONGING_TAGS = ("belong", "support")


ART_WORDS = ("画", "图", "稿", "颜料", "素描", "速写")


def pick_events(now: datetime.datetime | None = None, count: int = 1, his: str = "") -> list[str]:
    now = now or datetime.datetime.now()
    # 他没提画时，别抽到画相关的小事（否则和"别三句不离画"打架）
    allow_art = any(w in (his or "") for w in ART_WORDS)
    pool = [e for e in EVENTS if allow_art or "art" not in e[1]]
    if not pool:
        pool = EVENTS
    seed = f"{now:%Y-%m-%d}"
    h = int(hashlib.sha1(seed.encode()).hexdigest(), 16)
    start = h % len(pool)
    out = []
    for i in range(count):
        idx = (start + i * 7) % len(pool)          # 间隔 7，避免相邻重复
        text = pool[idx][0]
        if text not in out:
            out.append(text)
    return out


def block(now: datetime.datetime | None = None, his: str = "") -> str:
    """给提示词的一行；没有就返回空。"""
    ev = pick_events(now, his=his)
    return ev[0] if ev else ""
