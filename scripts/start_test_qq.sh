#!/bin/bash
# 启/停 QQ 正式栈：API 8787 + adapter 6199 + NapCat。
# 守护统一由 launchd 负责（com.xiaoman.napcat / com.xiaoman.qqstack），
# 这里只做"确保现在起着"，不再自己起 while true 循环（会和看护抢端口）。
#
# 用法:
#   start_test_qq.sh                 确保起着（重复跑无害）
#   start_test_qq.sh --stop          停 API + adapter，并停掉看护（不动 NapCat）
#   start_test_qq.sh --stop-legacy   旧参数，现在是空操作
set -eu
R="$HOME/Desktop/小满/项目"
D="$HOME/dafeiyu"
RUN="$D/run"
PY="$D/miniconda3/envs/dafeiyu/bin/python"
U=$(id -u)
API_PORT="${API_PORT:-8787}"
QQ_PORT="${QQ_PORT:-6199}"
mkdir -p "$RUN"

TOK_FILE="$D/private/xiaoman-api-token.txt"
[ -s "$TOK_FILE" ] || { echo "缺 $TOK_FILE" >&2; exit 2; }
TOK=$(cat "$TOK_FILE")

STOP=0
for a in "$@"; do
  case "$a" in
    --stop) STOP=1;;
    --stop-legacy) : ;;   # 旧 AstrBot 已经不在了，参数保留兼容
    *) echo "未知参数: $a" >&2; exit 2;;
  esac
done

if [ "$STOP" = 1 ]; then
  launchctl bootout "gui/$U/com.xiaoman.qqstack" 2>/dev/null || true
  pkill -f "interfaces/http_api.py --port $API_PORT" 2>/dev/null || true
  pkill -f "interfaces/qq_adapter.py --port $QQ_PORT" 2>/dev/null || true
  echo "已停 API ${API_PORT} 与 adapter ${QQ_PORT}，并停掉看护（NapCat 未动）"
  echo "重新启用：${0}"
  exit 0
fi

# 看护没加载就加载，然后让它把缺的拉起来
if ! launchctl print "gui/$U/com.xiaoman.qqstack" >/dev/null 2>&1; then
  launchctl bootstrap "gui/$U" "$HOME/Library/LaunchAgents/com.xiaoman.qqstack.plist" 2>/dev/null || true
fi
launchctl kickstart -k "gui/$U/com.xiaoman.qqstack" 2>/dev/null || true

# NapCat（launchd 常驻；已经在跑会直接返回）
"$D/napcat-native.sh" start >/dev/null 2>&1 || true

for _ in $(seq 1 40); do
  curl -s --max-time 1 -H "Authorization: Bearer $TOK" "http://127.0.0.1:$API_PORT/api/health" >/dev/null 2>&1 && break
  sleep 0.3
done
echo "api: $(curl -s --max-time 2 -H "Authorization: Bearer $TOK" "http://127.0.0.1:$API_PORT/api/health")"
for _ in $(seq 1 40); do
  lsof -nP -iTCP:"$QQ_PORT" -sTCP:LISTEN >/dev/null 2>&1 && break
  sleep 0.25
done
lsof -nP -iTCP:"$QQ_PORT" -sTCP:LISTEN >/dev/null 2>&1 && echo "adapter $QQ_PORT: listening" || echo "adapter $QQ_PORT: 没起来"
"$D/napcat-native.sh" status
