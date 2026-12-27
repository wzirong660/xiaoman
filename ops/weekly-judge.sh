#!/bin/bash
# 每周本地判官体检：起本地 MLX 服务 → 同一批回复让 DeepSeek/本地各打分 → 存报告 → 关服务。
# 手动跑：bash ops/weekly-judge.sh    由 launchd com.xiaoman.weeklyjudge（周日 21:00）调用。
set -u
R="$(cd "$(dirname "$0")/.." && pwd)"; cd "$R" || exit 1
PY="${XIAOMAN_PY:-$HOME/dafeiyu/miniconda3/envs/dafeiyu/bin/python}"
MODEL="${XIAOMAN_MLX_MODEL_DIR:-$HOME/dafeiyu/models/Qwen3.8-27B-4bit}"
PORT="${XIAOMAN_MLX_PORT:-8780}"
BASE="http://127.0.0.1:$PORT/v1"
OUT="$R/logs/eval"; RUN="$HOME/dafeiyu/run"; mkdir -p "$OUT" "$RUN"
LOG="$RUN/weekly-judge.log"
say(){ echo "$(date '+%F %T') $*" | tee -a "$LOG"; }
up(){ /usr/sbin/lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; }

if [ ! -d "$MODEL" ]; then say "❌ 模型目录不存在：${MODEL}"; exit 1; fi
[ -s "$HOME/dafeiyu/private/openai-key.txt" ] || { echo mlx-local > "$HOME/dafeiyu/private/openai-key.txt"; chmod 600 "$HOME/dafeiyu/private/openai-key.txt"; }

STARTED=0
cleanup(){
  if [ "${STARTED:-0}" = 1 ]; then
    say "关闭本地模型（cleanup）"
    kill "$(/usr/sbin/lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null)" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM
if ! up; then
  say "起本地模型：${MODEL}（:${PORT}）"
  nohup "$PY" -m mlx_lm server --model "$MODEL" --host 127.0.0.1 --port "$PORT" \
        --max-tokens 512 --chat-template-args '{"enable_thinking": false}' >> "$RUN/local-model.log" 2>&1 &
  STARTED=1
  for i in $(seq 1 60); do up && break; sleep 2; done
fi
if ! up; then say "❌ 本地模型没起来（看 $RUN/local-model.log）"; exit 1; fi

export XIAOMAN_OPENAI_BASE="$BASE" XIAOMAN_OPENAI_MODEL="$MODEL" XIAOMAN_OPENAI_KEY="mlx-local"
say "判官对照：DeepSeek(同族) vs 本地 $(basename "$MODEL")"
"$PY" scripts/compare_judges.py --a deepseek --b openai --limit 20 >> "$LOG" 2>&1
say "判官对照完成（报告在 logs/eval/compare-judges-*.md）"
"$PY" scripts/weekly_trend.py --append --dir "$OUT" >> "$LOG" 2>&1 || say "趋势记录失败"
say "离线穿帮审计（近 7 天，信息性，不设门禁）"
"$PY" scripts/fabrication_audit.py --days 7 --limit 20 >> "$LOG" 2>&1 || say "穿帮审计失败"

# 只保留最近 8 份对照报告
ls -t "$OUT"/compare-judges-*.json 2>/dev/null | tail -n +9 | while read -r f; do rm -f "$f" "${f%.json}.md"; done

say "完成（本地模型由 cleanup 关闭）"
