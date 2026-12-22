#!/bin/bash
# GitHub HTTPS 直连修复：某些网络下 DNS 会把 github.com 解析到不可达 IP（实测 20.247.166.64 超时），
# 而 api.github.com / gh CLI 正常。本脚本探测可用 GitHub IP，并写入 git 全局 http.curloptResolve。
# 用法：scripts/fix_github_net.sh [--check]
# 说明：不改 /etc/hosts、不碰 token；只影响 git 的 https://github.com 连接。IP 失效时重跑即可。
set -u
CANDIDATES="${GITHUB_IPS:-140.82.112.3 140.82.113.3 140.82.114.3 140.82.121.3 20.205.243.166}"
CHECK=0; [ "${1:-}" = "--check" ] && CHECK=1
CUR="$(git config --global --get http.curloptResolve 2>/dev/null || true)"
if [ "$CHECK" = 1 ]; then
  echo "当前固定：${CUR:-未设置}"
  if [ -n "$CUR" ] && GIT_TERMINAL_PROMPT=0 git ls-remote --heads https://github.com/wzirong660/maimai-lens.git >/dev/null 2>&1; then
    echo "✅ git → GitHub 正常"; exit 0
  fi
  echo "❌ 当前配置不可用，请运行：scripts/fix_github_net.sh"; exit 1
fi
for ip in $CANDIDATES; do
  if nc -z -w 3 "$ip" 443 >/dev/null 2>&1; then
    git config --global http.curloptResolve "github.com:443:$ip"
    git config --global http.version HTTP/1.1      # 实测 HTTP/2 偶发 framing 错误/推送挂起；HTTP/1.1 更稳
    echo "固定 github.com → ${ip}（HTTP/1.1）"
    if GIT_TERMINAL_PROMPT=0 git ls-remote --heads https://github.com/wzirong660/maimai-lens.git >/dev/null 2>&1; then
      echo "✅ git → GitHub 正常"; exit 0
    fi
    echo "⚠️ $ip 可连但 git 测试失败，继续试下一个"
  else
    echo "跳过不可达 IP：$ip"
  fi
done
echo "❌ 没有可用 IP；gh API 可能仍可用（插件走 API），稍后重试或检查网络"; exit 1
