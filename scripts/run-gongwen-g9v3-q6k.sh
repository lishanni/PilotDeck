#!/usr/bin/env bash
set -euo pipefail

MODEL="${MODEL:-/opt/models/G9v3-3B-Q6_K.gguf}"
LLAMA_SERVER="${LLAMA_SERVER:-/opt/llama.cpp/build/bin/llama-server}"
PORT="${PORT:-8080}"
ENDPOINT="${ENDPOINT:-http://127.0.0.1:${PORT}}"
OUTPUT_DIR="${OUTPUT_DIR:-./gongwen-q6k-out}"
ISSUE_ORG="${ISSUE_ORG:-统信软件技术有限公司}"
ISSUE_DATE="${ISSUE_DATE:-$(date +%Y年%-m月%-d日)}"

command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 2; }
test -f "$MODEL" || { echo "model not found: $MODEL" >&2; exit 2; }
test -x "$LLAMA_SERVER" || { echo "llama-server not executable: $LLAMA_SERVER" >&2; exit 2; }

if ! curl -fsS "$ENDPOINT/health" >/dev/null 2>&1; then
  "$LLAMA_SERVER" -m "$MODEL" --host 127.0.0.1 --port "$PORT" -c "${CTX:-4096}" -ngl 0 --alias "${LLAMA_MODEL:-g9v3-3b-q6_k}" &
  SERVER_PID=$!
  trap 'kill "$SERVER_PID" 2>/dev/null || true' EXIT INT TERM
  for _ in $(seq 1 "${STARTUP_TIMEOUT:-120}"); do
    curl -fsS "$ENDPOINT/health" >/dev/null 2>&1 && break
    sleep 1
  done
  curl -fsS "$ENDPOINT/health" >/dev/null 2>&1 || { echo "llama-server did not become ready" >&2; exit 3; }
fi

python3 skills/gongwen-writer/scripts/gongwen.py run \
  --endpoint "$ENDPOINT" --model "${LLAMA_MODEL:-g9v3-3b-q6_k}" \
  --issue-org "$ISSUE_ORG" --issue-date "$ISSUE_DATE" \
  --output-dir "$OUTPUT_DIR" --render
