#!/bin/bash
# 一条命令收口（docs/02-开发流程）。
# 用法：
#   ./scripts/check.sh              单测 + 隔离 + 架构 + PII + 空白 + 版本块
#   ./scripts/check.sh --smoke      再加真实通道冒烟（NapCat 登录/WS/API/一次对话）
#   ./scripts/check.sh --full       再加 ruff + coverage 门槛
#   ./scripts/check.sh --judge      再加判官门禁（20 句人味，会调模型，约 ¥0.1–0.2）
#   ./scripts/check.sh --full --judge --smoke   （发版前全跑）
set -u
R="$(cd "$(dirname "$0")/.." && pwd)"; cd "$R" || exit 1
PY="${XIAOMAN_PY:-$HOME/dafeiyu/miniconda3/envs/dafeiyu/bin/python}"
[ -x "$PY" ] || PY="$(command -v python3)"
FAIL=0
step(){ printf "\n== %s ==\n" "$1"; }
run(){ "$@" || { FAIL=1; echo "❌ 失败：$*"; }; }

step "单元测试"
run "$PY" -m unittest discover -s tests -q

step "隔离检查（不碰旧框架路径）"
run "$PY" check_isolation.py

step "提交钩子"
if [ -n "${CI:-}" ]; then
  echo "（CI：跳过本地 hooks 断言；发布前请在本地跑 ./scripts/install_hooks.sh）"
elif [ "$(git config --get core.hooksPath 2>/dev/null || true)" = "scripts" ]; then
  echo "✅ hooks 已安装（core.hooksPath=scripts）"
else
  echo "❌ hooks 未安装：运行 ./scripts/install_hooks.sh"; FAIL=1
fi

step "架构边界（ARCHITECTURE.md 第 8 节）"
run "$PY" scripts/check_architecture.py

step "防偏移（人设/提示词/黄金集/判官基线指纹）"
run "$PY" scripts/check_drift.py

step "PII/密钥扫描"
run "$PY" scripts/check_pii.py

step "空白/冲突检查"
run git diff --check

step "版本块（docs/01 + docs/07）"
run "$PY" scripts/update_status.py

for arg in "$@"; do
  case "$arg" in
    --smoke)
      step "真实通道冒烟"
      run "$PY" scripts/smoke_qq.py
      ;;
    --full)
      step "ruff"
      if "$PY" -c "import ruff" 2>/dev/null; then
        run "$PY" -m ruff check .
      else
        echo "（没装 ruff，跳过；pip install -r requirements-dev.txt）"
      fi
      step "coverage"
      if "$PY" -c "import coverage" 2>/dev/null; then
        run "$PY" -m coverage run -m unittest discover -s tests -q
        run "$PY" -m coverage report --fail-under="${COVERAGE_MIN:-79}"
      else
        echo "（没装 coverage，跳过；pip install -r requirements-dev.txt）"
      fi
      ;;
    --supervise)
      step "全链路监管"
      run "$PY" scripts/supervise.py
      ;;
    --judge)
      step "判官门禁（20 句人味）"
      run "$PY" scripts/judge_gate.py
      ;;
  esac
done

echo
if [ "$FAIL" = 0 ]; then echo "✅ 收口通过"; else echo "❌ 收口有失败项（见上）"; fi
exit "$FAIL"
