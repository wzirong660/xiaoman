#!/bin/bash
# 小满 Web 测试栈看护：API 8788 / 页面 8899 / 看板 8799，掉了就拉起来。
# 由 launchd 每分钟调一次；不弹浏览器。
set -u
R="$HOME/Desktop/小满/项目"
D="$HOME/dafeiyu"
PY="$D/miniconda3/envs/dafeiyu/bin/python"
RUN="$D/run"
LOG="$RUN/web-watch.log"
TOK_FILE="$D/private/xiaoman-api-token.txt"
mkdir -p "$RUN"
say(){ echo "$(date '+%F %T') $*" >> "$LOG"; }
up(){ /usr/sbin/lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

[ -x "$PY" ] || { say "找不到 python：$PY"; exit 1; }
[ -s "$TOK_FILE" ] || { say "缺 $TOK_FILE"; exit 1; }
TOK=$(cat "$TOK_FILE")

if ! up 8788; then
  say "API 8788 掉了，重拉"
  ( cd "$R" && XIAOMAN_API_TOKEN="$TOK" XIAOMAN_DB="$R/lore_test.db" \
      nohup "$PY" interfaces/http_api.py --port 8788 >> "$RUN/web-api.log" 2>&1 & )
fi
sleep 1
if ! up 8899; then
  say "Web 8899 掉了，重拉"
  ( cd "$R" && XIAOMAN_API_URL="http://127.0.0.1:8788" XIAOMAN_API_TOKEN="$TOK" \
      nohup "$PY" interfaces/web_ui.py --port 8899 >> "$RUN/web-ui.log" 2>&1 & )
fi
if ! up 8799; then
  say "看板 8799 掉了，重拉"
  ( cd "$R" && nohup "$PY" dashboard/server.py --port 8799 >> "$RUN/dashboard.log" 2>&1 & )
fi
exit 0
