#!/bin/bash
# 小满 QQ 正式栈看护：API 8787（lore.db）+ adapter 6199。
# 由 launchd 每分钟调一次；NapCat 自己由 com.xiaoman.napcat 管。
set -u
R="$HOME/Desktop/小满/项目"
D="$HOME/dafeiyu"
PY="$D/miniconda3/envs/dafeiyu/bin/python"
RUN="$D/run"; LOG="$RUN/qq-watch.log"
TOK_FILE="$D/private/xiaoman-api-token.txt"
mkdir -p "$RUN"
say(){ echo "$(date '+%F %T') $*" >> "$LOG"; }
up(){ /usr/sbin/lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

[ -x "$PY" ] || { say "找不到 python：$PY"; exit 1; }
[ -s "$TOK_FILE" ] || { say "缺 $TOK_FILE"; exit 1; }
TOK=$(cat "$TOK_FILE")

if ! up 8787; then
  say "API 8787 掉了，重拉"
  ( cd "$R" && XIAOMAN_API_TOKEN="$TOK" XIAOMAN_DB="$R/lore.db" XIAOMAN_DEV=0 QQ_RATING_ENABLED=0 QQ_RATING_EVERY=0 \
      nohup "$PY" interfaces/http_api.py --port 8787 >> "$RUN/xiaoman-api.log" 2>&1 & )
fi
sleep 1
if ! up 6199; then
  say "adapter 6199 掉了，重拉"
  ( cd "$R" && XIAOMAN_API_TOKEN="$TOK" PYTHONPATH="$R" XIAOMAN_DEV=0 QQ_RATING_ENABLED=0 QQ_RATING_EVERY=0 \
      nohup "$PY" interfaces/qq_adapter.py --port 6199 >> "$RUN/qq-adapter.log" 2>&1 & )
fi
exit 0
