#!/bin/bash
# 机器体检：一条命令看这台机器还健不健康。只读，不改任何东西。
# 用法：./scripts/doctor.sh
set -u
R="$(cd "$(dirname "$0")/.." && pwd)"
D="$HOME/dafeiyu"
PY="${XIAOMAN_PY:-$D/miniconda3/envs/dafeiyu/bin/python}"
[ -x "$PY" ] || PY="$(command -v python3)"
FAIL=0
ok(){ printf "  ✅ %-22s %s\n" "$1" "${2:-}"; }
bad(){ printf "  ❌ %-22s %s\n" "$1" "${2:-}"; FAIL=1; }
port(){ /usr/sbin/lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

echo "环境"
"$PY" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)' \
  && ok "python" "$("$PY" -V 2>&1)" || bad "python" "版本 < 3.10"
NODE="$(command -v node 2>/dev/null || true)"
[ -n "$NODE" ] || NODE="$HOME/.local/node/bin/node"
[ -x "$NODE" ] && ok "node" "$("$NODE" -v)" || bad "node" "没装"
FFMPEG="$(command -v ffmpeg 2>/dev/null || true)"
[ -n "$FFMPEG" ] || FFMPEG="$HOME/.local/bin/ffmpeg"
[ -x "$FFMPEG" ] && ok "ffmpeg" "$("$FFMPEG" -version 2>/dev/null | head -1 | cut -d' ' -f3)" || bad "ffmpeg" "没装（P2 语音才用）"

echo "私密配置"
for f in deepseek-key.txt xiaoman-api-token.txt napcat-ws-token.txt napcat-webui-token.txt owner-qq.txt; do
  [ -s "$D/private/$f" ] && ok "$f" || bad "$f" "缺失"
done
[ -s "$D/private/ofox-key.txt" ] && ok "ofox-key.txt" || echo "  ⚠️  ofox-key.txt          缺（只有切豆包才用）"

echo "服务"
for p in 8787 8788 8799 8899 3001 6099 6199; do
  port "$p" && ok "port $p" || bad "port $p" "没在监听"
done
TOK=$(cat "$D/private/xiaoman-api-token.txt" 2>/dev/null)
for p in 8787 8788; do
  curl -s -m 3 -H "Authorization: Bearer $TOK" "http://127.0.0.1:$p/api/health" | grep -q '"ok": true' \
    && ok "api $p" || bad "api $p" "健康检查失败"
done

echo "launchd"
for L in com.xiaoman.napcat com.xiaoman.qqstack com.xiaoman.webstack com.xiaoman.backup com.xiaoman.initiative com.xiaoman.sample com.xiaoman.weekly com.xiaoman.nightly com.xiaoman.dayplan com.xiaoman.keepawake com.xiaoman.qqguard; do
  launchctl print "gui/$(id -u)/$L" >/dev/null 2>&1 && ok "$L" || bad "$L" "没加载"
done

echo "QQ / NapCat"
"$PY" "$R/scripts/check_qq_version.py" >/tmp/doctor-qq.txt 2>&1 && ok "版本配对" "$(grep 配对 /tmp/doctor-qq.txt | sed 's/.*✅ //')" || bad "版本配对" "看 $R/scripts/check_qq_version.py 输出"
online=$(curl -s -m 5 -H "Authorization: Bearer $(cat "$D/private/napcat-ws-token.txt" 2>/dev/null)" http://127.0.0.1:3001/get_status 2>/dev/null | grep -o '"online": *true')
[ -n "$online" ] && ok "QQ 在线" || bad "QQ 在线" "账号离线（会收不到消息；看 qq-guard 日志或扫码）"
today=$(date +%m-%d)
drops=$(grep "^${today}" "$D/run/napcat.log" 2>/dev/null | grep -c "账号状态变更为离线")
[ "${drops:-0}" -le 2 ] && ok "掉线次数" "${drops:-0} 次（今天）" || bad "掉线次数" "${drops} 次（今天偏多，查网络/是否在手机上登了同一个号）"

echo "数据库"
"$PY" - "$R" <<'PY'
import sqlite3, sys
from pathlib import Path
R = Path(sys.argv[1])
for name in ("lore.db", "lore_test.db"):
    p = R / name
    if not p.exists():
        print(f"  ❌ {name:<22} 不存在"); continue
    try:
        c = sqlite3.connect(str(p))
        q = c.execute("PRAGMA quick_check").fetchone()[0]
        n = c.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        c.close()
        print(f"  {'✅' if q=='ok' else '❌'} {name:<22} quick_check={q} 消息 {n} 条")
    except Exception as e:
        print(f"  ❌ {name:<22} {type(e).__name__}: {e}")
PY

echo "备份 / 磁盘"
latest_db=$(ls -t "$R/../04-备份/auto"/lore-*.db 2>/dev/null | head -1)
if [ -n "$latest_db" ]; then
  age=$(( ( $(date +%s) - $(stat -f %m "$latest_db") ) / 3600 ))
  [ "$age" -le 30 ] && ok "lore.db 备份" "$age 小时前" || bad "lore.db 备份" "$age 小时前（超过 30 小时）"
else
  bad "lore.db 备份" "一份都没有"
fi
latest_b=$(ls -t "$HOME/Library/Mobile Documents/com~apple~CloudDocs/小满-代码备份"/*.bundle 2>/dev/null | head -1)
if [ -n "$latest_b" ]; then
  age=$(( ( $(date +%s) - $(stat -f %m "$latest_b") ) / 3600 ))
  [ "$age" -le 30 ] && ok "代码备份" "$age 小时前" || bad "代码备份" "$age 小时前（超过 30 小时）"
else
  bad "代码备份" "一份都没有"
fi
free=$(df -g / | tail -1 | awk '{print $4}')
[ "$free" -ge 20 ] && ok "磁盘可用" "${free}G" || bad "磁盘可用" "${free}G（不到 20G）"

echo "判官依赖（缺了会静默返回中间分，看起来像评过了）"
[ -f "$R/data/human-chat/human_profile.md" ] && ok "判官画像" "在" || bad "判官画像" "缺 data/human-chat/human_profile.md"
[ -f "$R/logs/eval/judge-baseline.json" ] && ok "判官基线" "$(python3 -c "import json;print(json.load(open('$R/logs/eval/judge-baseline.json')).get('mean'))" 2>/dev/null)" \
  || bad "判官基线" "缺 logs/eval/judge-baseline.json（--judge 第一次跑不会判定）"

echo
[ "$FAIL" = 0 ] && echo "✅ 体检通过" || echo "❌ 有问题（见上）"
exit "$FAIL"
