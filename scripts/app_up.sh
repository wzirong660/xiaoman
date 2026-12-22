#!/bin/zsh
# 小满 App 后端拉起：按需启动 API / adapter / Web / 数据台 / 思考台 / 统一控制台。
ROOT="/Users/gugugaga/Desktop/小满/项目"
PY="$HOME/dafeiyu/miniconda3/envs/dafeiyu/bin/python"
D="$HOME/dafeiyu"; RUN="$D/run"; TOK="$(cat "$D/private/xiaoman-api-token.txt" 2>/dev/null)"; LOG="$RUN/app-up.log"
mkdir -p "$RUN"; exec >>"$LOG" 2>&1
echo "== app_up $(date '+%F %T') =="
has_port() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }
api_ok() { curl -s -m 1 -H "Authorization: Bearer $TOK" http://127.0.0.1:8787/api/health 2>/dev/null | grep -q '"ok": true'; }
wait_http() { local u="$1"; for i in {1..80}; do curl -s -m 1 "$u" >/dev/null 2>&1 && return 0; sleep 0.25; done; return 1; }
cd "$ROOT" || exit 1
if ! api_ok; then
  echo "start api"
  XIAOMAN_API_TOKEN="$TOK" XIAOMAN_DB="$ROOT/lore.db" XIAOMAN_OWNER_PROFILE="$D/private/owner/owner-profile.md" \
    XIAOMAN_EXPRESSION_AUTO=1 XIAOMAN_DEEP=1 XIAOMAN_DEV=0 XIAOMAN_CARE=0 XIAOMAN_SHADOW=1 \
    nohup "$PY" interfaces/http_api.py --port 8787 >>"$RUN/xiaoman-api.log" 2>&1 &
  wait_http "http://127.0.0.1:8787/api/health" || true
fi
if ! has_port 6199; then echo "start adapter"; XIAOMAN_API_TOKEN="$TOK" PYTHONPATH="$ROOT" XIAOMAN_DEV=0 nohup "$PY" interfaces/qq_adapter.py --port 6199 >>"$RUN/qq-adapter.log" 2>&1 & fi
if ! has_port 8899; then echo "start web"; XIAOMAN_API_TOKEN="$TOK" XIAOMAN_API_URL="http://127.0.0.1:8787" nohup "$PY" interfaces/web_ui.py --port 8899 >>"$RUN/web-ui.log" 2>&1 & fi
if ! has_port 8799; then echo "start project dashboard"; nohup "$PY" dashboard/server.py --port 8799 >>"$RUN/dashboard.log" 2>&1 & fi
if ! has_port 8798; then echo "start rsi dashboard"; nohup "$PY" dashboard/rsi_server.py --port 8798 >>"$RUN/rsi-dashboard.log" 2>&1 & fi
if ! has_port 8797; then echo "start app server"; nohup "$PY" dashboard/app_server.py --port 8797 >>"$RUN/app-server.log" 2>&1 & fi
if ! has_port 8890 && [ -f "$ROOT/data/canary/config.json" ]; then echo "start canary worker"; nohup "$PY" brain/canary_worker.py --port 8890 >>"$RUN/canary-worker.log" 2>&1 & fi
# warm project dashboard（首次自检约 50s；后台预热，数据台打开时就有数）
(curl -s -m 180 http://127.0.0.1:8799/api/status >/dev/null 2>&1 &)
wait_http "http://127.0.0.1:8797/healthz" || echo "app server not ready"
echo "done: $(lsof -tiTCP:8787 -sTCP:LISTEN | head -1)/$(lsof -tiTCP:6199 -sTCP:LISTEN | head -1)/$(lsof -tiTCP:8899 -sTCP:LISTEN | head -1)/$(lsof -tiTCP:8799 -sTCP:LISTEN | head -1)/$(lsof -tiTCP:8798 -sTCP:LISTEN | head -1)/$(lsof -tiTCP:8797 -sTCP:LISTEN | head -1)"
