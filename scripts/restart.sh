#!/bin/bash
# 改完代码一键重启，约 5 秒。默认只重启 QQ 正式栈（API 8787 + adapter 6199）；
# 加 --web 连 Web 测试栈（8788 + 8899）一起重启。
set -u
R="$(cd "$(dirname "$0")/.." && pwd)"
D="$HOME/dafeiyu"
PY="${XIAOMAN_PY:-$D/miniconda3/envs/dafeiyu/bin/python}"
[ -x "$PY" ] || PY="$(command -v python3)"
RUN="$D/run"; mkdir -p "$RUN"
TOK_FILE="$D/private/xiaoman-api-token.txt"
[ -s "$TOK_FILE" ] || { echo "缺 $TOK_FILE"; exit 1; }
TOK=$(cat "$TOK_FILE")
WEB=0
for a in "$@"; do [ "$a" = "--web" ] && WEB=1; done

echo "== 重启 QQ 正式栈 =="
pkill -f "interfaces/http_api.py --port 8787" 2>/dev/null
pkill -f "interfaces/qq_adapter.py --port 6199" 2>/dev/null
sleep 1

( cd "$R" && XIAOMAN_API_TOKEN="$TOK" XIAOMAN_DB="$R/lore.db" \
    XIAOMAN_OWNER_PROFILE="$D/private/owner/owner-profile.md" \
    XIAOMAN_EXPRESSION_AUTO=1 XIAOMAN_DEEP=1 XIAOMAN_DEV=0 XIAOMAN_CARE=0 QQ_RATING_ENABLED=0 QQ_RATING_EVERY=0 \
    nohup "$PY" interfaces/http_api.py --port 8787 >> "$RUN/xiaoman-api.log" 2>&1 & )
for _ in $(seq 1 40); do
  curl -s -m 1 -H "Authorization: Bearer $TOK" http://127.0.0.1:8787/api/health >/dev/null 2>&1 && break
  sleep 0.25
done
( cd "$R" && XIAOMAN_API_TOKEN="$TOK" PYTHONPATH="$R" XIAOMAN_DEV=0 QQ_RATING_ENABLED=0 QQ_RATING_EVERY=0 \
    nohup "$PY" interfaces/qq_adapter.py --port 6199 >> "$RUN/qq-adapter.log" 2>&1 & )
for _ in $(seq 1 40); do
  lsof -nP -iTCP:6199 -sTCP:LISTEN >/dev/null 2>&1 && break
  sleep 0.25
done

health=$(curl -s -m 2 -H "Authorization: Bearer $TOK" http://127.0.0.1:8787/api/health)
echo "API 8787: ${health:-没起来}"
lsof -nP -iTCP:6199 -sTCP:LISTEN >/dev/null 2>&1 && echo "adapter 6199: listening" || echo "adapter 6199: 没起来"
# NapCat 的 3 秒重连窗口
for _ in $(seq 1 12); do
  [ "$(lsof -nP -iTCP:6199 2>/dev/null | grep -c ESTABLISHED)" -ge 2 ] && break
  sleep 0.5
done
n=$(lsof -nP -iTCP:6199 2>/dev/null | grep -c ESTABLISHED)
echo "QQ ↔ adapter WS: $([ "$n" -ge 2 ] && echo 已连上 || echo 未连上（等 NapCat 重连，或看 napcat-native.sh status）)"

if [ "$WEB" = 1 ]; then
  echo
  echo "== 重启 Web 测试栈 =="
  pkill -f "interfaces/http_api.py --port 8788" 2>/dev/null
  pkill -f "interfaces/web_ui.py --port 8899" 2>/dev/null
  sleep 1
  "$R/scripts/start_web.sh" 2>&1 | tail -1
fi
