#!/bin/bash
# 启 Web 测试版：独立 test API(8788) + test DB + Web 8899；不写 QQ 正式库。
set -eu
R="$HOME/Desktop/小满/项目"; D="$HOME/dafeiyu"; RUN="$D/run"
export PY="$D/miniconda3/envs/dafeiyu/bin/python"
export XIAOMAN_API_TOKEN="$(cat "$D/private/xiaoman-api-token.txt")"
export XIAOMAN_DB="$R/lore_test.db"
TEST_API_PORT="${TEST_API_PORT:-8788}"
PORT="${WEB_PORT:-8899}"
mkdir -p "$RUN"
# test API
if ! lsof -nP -iTCP:"$TEST_API_PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  cd "$R"
  nohup "$PY" interfaces/http_api.py --port "$TEST_API_PORT" >> "$RUN/web-api.log" 2>&1 &
  echo $! > "$RUN/web-api.pid"
fi
READY=0
for _ in $(seq 1 30); do
  if curl -s --max-time 1 -H "Authorization: Bearer $XIAOMAN_API_TOKEN" "http://127.0.0.1:$TEST_API_PORT/api/health" >/dev/null 2>&1; then READY=1; break; fi
  sleep 0.5
done
[ "$READY" = 1 ] || { echo "test API 没就绪，看 $RUN/web-api.log"; exit 1; }
# web UI points at test API only
if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  pkill -f "interfaces/web_ui.py --port $PORT" 2>/dev/null || true; sleep 1
fi
cd "$R"
XIAOMAN_API_URL="http://127.0.0.1:$TEST_API_PORT" nohup "$PY" interfaces/web_ui.py --port "$PORT" >> "$RUN/web-ui.log" 2>&1 &
echo $! > "$RUN/web-ui.pid"
sleep 1
open "http://127.0.0.1:$PORT"
echo "Web 测试：http://127.0.0.1:$PORT ｜ API 8788 ｜ DB lore_test.db"
