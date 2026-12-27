#!/bin/bash
# CI/无人工干预版本收口：不跑 doctor/smoke/judge（不需要 private 文件和付费 API）。
# 本地用法：./scripts/ci.sh    CI 里由 .github/workflows/check.yml 调用。
set -u
R="$(cd "$(dirname "$0")/.." && pwd)"; cd "$R" || exit 1
PY="${XIAOMAN_PY:-python3}"
FAIL=0
run(){ "$@" || { FAIL=1; echo "❌ 失败：$*"; }; }
run "$PY" -m unittest discover -s tests -q
run "$PY" check_isolation.py
run "$PY" scripts/check_architecture.py
run "$PY" scripts/check_pii.py
run bash scripts/pre-push
run "$PY" -m ruff check .
if "$PY" -c "import coverage" 2>/dev/null; then
  run "$PY" -m coverage run -m unittest discover -s tests -q
  run "$PY" -m coverage report --fail-under="${COVERAGE_MIN:-79}"
fi
[ "$FAIL" = 0 ] && echo "✅ CI 通过" || echo "❌ CI 有失败项"
exit "$FAIL"
