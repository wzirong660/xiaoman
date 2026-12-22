#!/bin/bash
# 新机器安装/迁移小满的 launchd 运维资产。
# 用法：
#   ./ops/install.sh --bot-qq 机器人号 [--home /Users/you] [--dry-run]
# 说明：plist 里的 /Users/gugugaga 会替换成 --home（默认 $HOME）；napcat 的 <机器人号> 会替换。
set -u
R="$(cd "$(dirname "$0")/.." && pwd)"
HOME_DIR="$HOME"; BOT=""; DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --bot-qq) BOT="${2:-}"; shift 2 ;;
    --home) HOME_DIR="${2:-$HOME}"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    *) echo "未知参数：$1"; exit 2 ;;
  esac
done
[ -n "$BOT" ] || { echo "必须给 --bot-qq（见 ~/dafeiyu/private/；不能写进仓库）"; exit 2; }
LA="$HOME_DIR/Library/LaunchAgents"; D="$HOME_DIR/dafeiyu"
[ "$DRY" = 1 ] && { echo "[dry-run] 将安装到 $LA，路径前缀 $HOME_DIR，机器人号已提供"; }
mkdir -p "$LA" "$D/run"
for f in "$R"/ops/launchd/com.xiaoman.*.plist; do
  name="$(basename "$f")"
  sed -e "s|/Users/gugugaga|$HOME_DIR|g" -e "s|<机器人号>|$BOT|g" "$f" > "$LA/$name"
  echo "plist → $LA/$name"
done
for s in qq-watch.sh web-watch.sh backup.py; do
  sed -e "s|/Users/gugugaga|$HOME_DIR|g" "$R/ops/$s" > "$D/$s"
  chmod +x "$D/$s"; echo "脚本 → $D/$s"
done
if [ "$DRY" = 0 ]; then
  for f in "$LA"/com.xiaoman.*.plist; do
    launchctl bootout "gui/$(id -u)" "$f" >/dev/null 2>&1 || true
    launchctl bootstrap "gui/$(id -u)" "$f" >/dev/null 2>&1 || echo "加载失败（手动看）：$f"
  done
  echo "已加载：$(launchctl list | grep -c com.xiaoman) 个 com.xiaoman 任务"
fi
