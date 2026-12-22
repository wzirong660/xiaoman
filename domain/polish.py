"""最后一道：按静态人设把草稿改得像她，不新增事实。"""
from pathlib import Path
from domain.ports import chat

D=Path(__file__).resolve().parents[1]
PERSONA=(D/"persona-v2.md").read_text(encoding="utf-8")

def polish(draft: str, his: str, history=None, provider: str = "deepseek") -> str:
    draft=(draft or "").strip()
    if not draft: return draft
    system=(PERSONA+"\n\n[最后加工]\n"
            "只改语气和语序，让她更像这个人。\n"
            "不新增事实、人名、地点、承诺；不改原意；不写动作/旁白；\n"
            "保持 1–2 句、最多 3 条；保留草稿的换行/气泡，多条就逐条改，不要合并；像微信打字，可以不加句号；只输出改完的话。")
    user=f"他说：{his}\n她的草稿：{draft}\n只输出加工后的回复。"
    try:
        out=chat([{"role":"system","content":system},{"role":"user","content":user}],
                 provider=provider,max_tokens=300,temperature=0.5)
        return out or draft
    except Exception:
        return draft
