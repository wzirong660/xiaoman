#!/usr/bin/env python3
"""小满相关文件的定期清理：只删缓存/过期日志/旧快照，不碰记忆、源码、私人档案。

用法：
  python scripts/cleanup.py --dry     看会删什么
  python scripts/cleanup.py --apply   真删（定时任务用）

保留规则：
  项目缓存              全删（可再生）
  logs/backup 迁移副本   >14 天
  logs/eval、blind       >60 天
  logs/cases             >120 天（可能是训练素材，留久点）
  ~/dafeiyu/logs/outbox >30 天
  DB 快照               只留最近 7 份
  iCloud bundle         只留最近 2 份
"""
from __future__ import annotations
import argparse, os, shutil, time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
H = Path.home()
DAYS = 86400


def _older(p: Path, days: float) -> bool:
    try:
        return time.time() - p.stat().st_mtime > days * DAYS
    except OSError:
        return False


def _del(p: Path, actions: list[str], dry: bool):
    actions.append(("would delete " if dry else "delete ") + str(p))
    if not dry:
        try:
            if p.is_dir(): shutil.rmtree(p, ignore_errors=True)
            else: p.unlink(missing_ok=True)
        except OSError as e:
            actions.append(f"  failed: {type(e).__name__}")


def _glob(root: Path, pattern: str, days: float):
    if not root.exists(): return []
    return [p for p in root.glob(pattern) if p.is_file() and _older(p, days)]


def run(apply: bool) -> list[str]:
    dry = not apply
    a: list[str] = []
    # 1) 项目缓存
    for root, dirs, files in os.walk(R):
        if ".git" in Path(root).parts: continue
        for d in list(dirs):
            if d in ("__pycache__", ".pytest_cache", ".ruff_cache"):
                _del(Path(root) / d, a, dry); dirs.remove(d)
        for f in files:
            if f.endswith((".pyc", ".pyo")) or f == ".DS_Store":
                _del(Path(root) / f, a, dry)
    # 2) 日志保留
    for p in _glob(R / "logs/backup", "migrate-*.db", 14): _del(p, a, dry)
    for p in _glob(R / "logs/eval", "*", 60): _del(p, a, dry)
    for p in _glob(R / "logs/blind", "*", 60): _del(p, a, dry)
    for p in _glob(R / "logs/cases", "*", 120): _del(p, a, dry)
    for p in _glob(R / "logs/sim", "*", 60): _del(p, a, dry)
    for p in _glob(H / "dafeiyu/logs/outbox", "*.jsonl", 30): _del(p, a, dry)
    # 3) DB 快照：只留 7
    snaps = sorted((H / "Desktop/小满/04-备份/auto").glob("lore-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in snaps[7:]: _del(p, a, dry)
    # 4) iCloud bundle：只留 2
    bc = H / "Library/Mobile Documents/com~apple~CloudDocs/小满-代码备份"
    bundles = sorted(bc.glob("小满-repo-*.bundle"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in bundles[2:]: _del(p, a, dry)
    return a


def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--apply", action="store_true"); ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    actions = run(a.apply)
    text = "\n".join(actions) if actions else "没有需要清理的"
    print(text)
    try:
        log = H / "dafeiyu/run/cleanup.log"; log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + ("APPLY " if a.apply else "DRY ") + f"{len(actions)} items\n")
    except OSError:
        pass
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
