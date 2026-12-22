"""关系档位：按需选择，用于测试/预览。get() 只返回参数不写库；apply() 会写库并冻结自动演进。"""
from domain.memory import update_state

PROFILES = {
    "just-met": {"stage":0, "fam":0.18, "trust":0.20, "style":"plain",
                 "bg":"刚加好友三天，只知道彼此网名；没交换过现实信息，没见过面。"},
    "friend": {"stage":1, "fam":0.35, "trust":0.30, "style":"warm",
               "bg":"认识三周，常聊日常；知道她在武汉读书、他在外地；没见过面。"},
    "close": {"stage":2, "fam":0.60, "trust":0.50, "style":"warm",
              "bg":"认识两个月，互相说过烦心事；会主动找对方，但仍然没见面。"},
    "ambiguous": {"stage":3, "fam":0.80, "trust":0.70, "style":"soft",
                  "bg":"认识三个月，有过几次暧昧试探；谁也没挑明，也没见面。"},
}

def get(name):
    """只读；返回 None 表示没有这个档位。"""
    return PROFILES.get(name)

def apply(name: str) -> dict:
    """写库并把 stage_mode 设为 manual：之后 tick() 不再自动演进。"""
    p = PROFILES[name]
    update_state({"relationship_stage": p["stage"], "familiarity": p["fam"], "trust": p["trust"],
                  "stage_mode": "manual", "relationship_bg": p["bg"]})
    return p
