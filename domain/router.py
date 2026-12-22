"""这一轮用哪种问法；不存状态、不改关系。"""
EMO = ("难受","烦","失败","累","不舒服","撑不住","委屈","想哭","崩溃")
# 只放多字词：单字（他/她/课/画/钱）几乎每句都中，会把情绪句全判成 daily
CAUSE = ("因为","由于","老师","同学","家里","工作","考试","作业","上课","下课","画得","画画","没钱","花钱")
PLAN = ("周末","明天","计划","安排","去哪","几点","要不要","陪我","一起")

def mode(his: str, history=None) -> str:
    t = (his or "").strip()
    if not t:
        return "daily"
    # “麻烦问你个事”里的“烦”不是情绪
    emo_src = t.replace("麻烦", "")
    if any(k in emo_src for k in EMO) and len(t) <= 40 and not any(k in t for k in CAUSE):
        return "emotional"
    if any(k in t for k in PLAN):
        return "planning"
    return "daily"
