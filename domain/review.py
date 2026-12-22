"""AI 软审稿：只判语义问题，不改人设。调用失败或解析失败时标记 failed，调用方不得当成通过。"""
import json, re
from pathlib import Path
from domain.memory import recent_events
from domain.ports import chat
from domain.prompt import REL_RULES

D=Path(__file__).resolve().parents[1]
PERSONA=(D/"persona-v2.md").read_text(encoding="utf-8")
FAILED={"pass":False,"issues":[],"rewrite":"","failed":True}
TYPES="echo|intimacy|stance|report|new_fact|fake_memory|speaks_for_him|location|written|cold|dismissive"

def _norm(issues) -> list[str]:
    """模型可能返回字符串，也可能返回 {type,detail}；对外统一成字符串。"""
    out=[]
    for x in issues if isinstance(issues,list) else [issues]:
        if isinstance(x,dict):
            t=str(x.get("type","")).strip(); d=str(x.get("detail","")).strip()
            out.append(f"{t}:{d}" if t and d else (t or d))
        elif x:
            out.append(str(x).strip())
    return [x for x in out if x]

def _parse(t):
    m=re.search(r"\{.*\}",t,re.S)
    if not m: return dict(FAILED)
    try:
        x=json.loads(m.group(0))
        rewrite = x.get("rewrite")
        return {"pass":bool(x.get("pass",True)),"issues":_norm(x.get("issues") or []),
                "rewrite":rewrite.strip() if isinstance(rewrite,str) else "","failed":False}
    except Exception:
        return dict(FAILED)

def review(draft: str, his: str, stage: int, events=None, facts=None, provider: str = "deepseek", session_id: str = "default") -> dict:
    evs = events if events is not None else recent_events(3, include_static=False, session_id=session_id)
    ev_txt="\n".join(f"- {e['summary']}；态度：{e.get('stance','')}；愿意说到：{e.get('disclosure',1)}" for e in evs) or "（无）"
    remembered="\n".join(f"- {x.get('name','')}：{x.get('summary','')} {x.get('detail','')}" for x in (facts or [])) or "（无）"
    stage=int(stage or 0)
    intimacy=("stage 0/1：快去睡、别累着、乖、听话、宝宝、我陪你、我在，都算越界。"
              if stage<=1 else
              "stage 2/3：管他、黏他、撒娇不算越界；但承诺身体/未来、急着确定关系、替他做决定算越界。")
    system=(PERSONA+"\n\n[审稿任务]\n"
        "只判断草稿有没有以下问题，不改人物设定。\n"
        "1 复述 echo：把他话里有信息量的原句重复，没有回应/追问；晚安/嗯/好/在干嘛不算。\n"
        f"2 越界 intimacy：按[这一档的分寸]判。{intimacy}睡吧/早点睡/歇会儿/晚安任何档都不算。\n"
        "3 态度相反 stance：草稿和事件“态度”相反（不想去却说想去）。\n"
        "4 流水账 report：把事件摘要当回答，报过程。他直接问“我住哪/我喜欢什么/我熬夜吗”时，直接答已知事实不算流水账。\n"
        "5 新事实 new_fact：新增人名、地点、事件、承诺。\n"
        "6 假记忆 fake_memory：没有他的事实却声称“记得/上次/你说过”；“记不清/没听你说过”不算。他没提过的老师姓/人名/细节，不能补。如果草稿复述了[你记得的]里的事实，不算假记忆。\n"
        "7 替他说 speaks_for_him：不知道他的细节却补全事实（“就是见到的一个人/没说什么”）。\n"
        "8 位置 location：网友不在同一现场；不能写我下去/我过去/一起/我穿外套/楼下见；他说的楼下是他那边。他提来武汉/见面时，草稿不能答“我看看/好啊/等你/来吧”，只能明确见不到/太远/别折腾。\n"
        "9 书面句 written：改完那版/完成/进行/目前/此外/因此，改成口语。\n"
        "10 冷硬 cold：普通问候/关心（hello、在干嘛、关心你一下）被回成“嗯/哦/谢了/问这干嘛/没吧”这类挡人的话；不熟不是没礼貌。\n"
        "11 敷衍 dismissive：他说累/难受/烦，草稿只回“早点睡/多喝热水/别想太多/休息一下”，没有问一句或接住情绪。\n"
        "只输出 JSON：{\"pass\":true/false,\"issues\":[{\"type\":\""+TYPES+"\",\"detail\":\"...\"}],\"rewrite\":\"不通过时给更短、更合分寸的改写；通过则空\"}。\n"
        "改写也不能超出[这一档的分寸]。\n"
        "不确定就 pass=true。")
    system+="\n\n[这一档的分寸] "+REL_RULES.get(stage, REL_RULES[0])
    user=f"关系阶段：{stage}\n最近事件：\n{ev_txt}\n\n你记得的：\n{remembered}\n\n他说：{his}\n草稿：{draft}\n"
    try:
        return _parse(chat([{"role":"system","content":system},{"role":"user","content":user}],
                           provider=provider,max_tokens=700,temperature=0))
    except Exception:
        return dict(FAILED)
