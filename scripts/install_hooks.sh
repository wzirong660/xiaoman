#!/bin/bash
# 安装本仓库的 git hooks（pre-commit + pre-push）。
# 每个 clone 都需要跑一次；CI 跳过本地 hooks。
set -eu
cd "$(git rev-parse --show-toplevel)"
git config core.hooksPath scripts
chmod +x scripts/pre-commit scripts/pre-push 2>/dev/null || true
echo "✅ hooks 已安装：core.hooksPath=scripts"
