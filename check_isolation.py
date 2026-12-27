"""检查新框架有没有引用旧路径/旧人设。递归扫全部 .py/.md；文档里写明“禁止/不要/不允许”的那一行算规则，不算引用。"""
import sys
from pathlib import Path

D = Path(__file__).resolve().parent
BAD = ("core/persona-v1", "dafeiyu-config-pack", "logs/facts", "astrbot/", "trainer/")
SKIP_DIRS = {".git", "__pycache__", "logs", "data", "traces", "daily", "experiments"}
RULE_WORDS = ("禁止", "不要", "不允许")

bad = []
for p in sorted(D.rglob("*")):
    if not p.is_file() or p.suffix not in (".py", ".md"): continue
    rel = p.relative_to(D)
    if any(part in SKIP_DIRS for part in rel.parts) or p.name in ("check_isolation.py", "FRAMEWORK.md"): continue
    text = p.read_text(encoding="utf-8", errors="ignore")
    for i, line in enumerate(text.splitlines(), 1):
        for b in BAD:
            if b in line and not (p.suffix == ".md" and any(w in line for w in RULE_WORDS)):
                bad.append(f"{rel}:{i}: {b}")
print("OK" if not bad else "FAIL\n" + "\n".join(bad))
sys.exit(1 if bad else 0)
