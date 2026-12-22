#!/bin/zsh
# 夜间回忆（只读 lore.db；写 data/life 软记忆；默认 dry-run，--apply 才写并留回档）
# 已安装 launchd：com.xiaoman.life-nightly（每天 04:40，--apply --limit 30；日志 ~/dafeiyu/run/life-nightly.log）
set -e
ROOT="/Users/gugugaga/Desktop/小满/项目"
PY="$HOME/dafeiyu/miniconda3/envs/dafeiyu/bin/python"
cd "$ROOT"
"$PY" brain/life_nightly.py --limit "${LIMIT:-20}" "$@"
"$PY" brain/canary_report.py >> "$HOME/dafeiyu/run/canary-report.log" 2>&1 || true
"$PY" brain/rsi_status.py >> "$HOME/dafeiyu/run/canary-report.log" 2>&1 || true
"$PY" brain/audit_outbound.py >> "$HOME/dafeiyu/run/outbound-audit.log" 2>&1 || true
