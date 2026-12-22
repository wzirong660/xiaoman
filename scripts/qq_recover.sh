#!/bin/bash
# 自动恢复 QQ 登录：重启 NapCat 等"快速登录"；不行再试一次；仍不行就打开二维码。
# 用法：./scripts/qq_recover.sh
set -u
D="$HOME/dafeiyu"; TOK=$(cat "$D/private/napcat-ws-token.txt")
U=$(id -u); LABEL="gui/$U/com.xiaoman.napcat"

status(){ curl -s -m 5 -H "Authorization: Bearer $TOK" http://127.0.0.1:3001/get_status 2>/dev/null | grep -q '"online": *true'; }

if status; then echo "已经在线，不用恢复"; exit 0; fi

for attempt in 1 2; do
  echo "第 $attempt 次重启 NapCat…"
  launchctl kickstart -k "$LABEL" 2>/dev/null
  for _ in $(seq 1 30); do
    sleep 5
    if status; then echo "✅ 已自动登录（第 ${attempt} 次尝试）"; exit 0; fi
  done
done

echo "❌ 快速登录失败，需要扫码"
open "$HOME/Library/Application Support/QQ/NapCat/cache/qrcode.png" 2>/dev/null
exit 1
