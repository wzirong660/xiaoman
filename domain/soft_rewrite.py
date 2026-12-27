"""暧昧期专用：V4 草稿 → 豆包 Pro 加一点软语气。stage < 3 不启用。"""
from pathlib import Path
from domain.ports import chat
H=Path.home(); D=Path(__file__).resolve().parents[1]
PERSONA=(D/"persona-v2.md").read_text(encoding="utf-8")

def apply(draft: str, his: str, stage: int) -> str:
    if int(stage) < 3 or not draft:
        return draft
    system=(PERSONA+"\n\n[暧昧期加工]\n"
            "关系已经到暧昧期，可以软一点、撒一点娇，用一点语气词/表情；\n"
            "但不要急着确定关系，不承诺身体/未来，不写动作/旁白；\n"
            "保留原意和事实；只输出改完的话。")
    user=f"他说：{his}\n草稿：{draft}\n"
    return chat([{"role":"system","content":system},{"role":"user","content":user}],
                provider="doubao-pro",max_tokens=500,temperature=0.7).strip() or draft
