#!/bin/bash
# 装 git 钩子（.git/hooks 不进版本库，换机器/重新 clone 后跑一次这个）。
# 用法：./scripts/install-hooks.sh
set -eu
R="$(cd "$(dirname "$0")/.." && pwd)"
cp "$R/scripts/pre-commit" "$R/.git/hooks/pre-commit"
chmod +x "$R/.git/hooks/pre-commit"
echo "已装 pre-commit：单测 + 隔离 + 空白检查（约 4 秒，--no-verify 可跳过）"
