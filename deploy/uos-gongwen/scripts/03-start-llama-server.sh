#!/usr/bin/env bash
# 启动 llama-server（CPU 推理，仅监听本机）
set -euo pipefail

LLAMA_DIR="${LLAMA_DIR:-$HOME/llama.cpp}"
OUT_GGUF="${OUT_GGUF:-$HOME/models/G9v3-3B-Q6_K.gguf}"
PORT="${PORT:-8080}"
CTX="${CTX:-8192}"
# 线程数：物理核数。超线程核参与推理通常反而更慢（内存带宽是瓶颈）
THREADS="${THREADS:-$(lscpu -p=Core,Socket 2>/dev/null | grep -v '^#' | sort -u | wc -l | tr -d ' ')}"
if [ -z "$THREADS" ] || [ "$THREADS" -lt 1 ] 2>/dev/null; then
  THREADS="$(nproc 2>/dev/null || printf '1')"
  echo "警告：无法可靠读取物理核数，回退到 nproc=$THREADS" >&2
fi

SRV="$LLAMA_DIR/build/bin/llama-server"
test -x "$SRV" || { echo "找不到 $SRV，请先运行 01-build-llama.sh" >&2; exit 1; }
test -f "$OUT_GGUF" || { echo "找不到模型 $OUT_GGUF，请先运行 02-quantize.sh" >&2; exit 1; }

echo "==> 启动 llama-server"
echo "    模型: $OUT_GGUF"
echo "    端口: 127.0.0.1:$PORT   上下文: $CTX   线程: $THREADS"
echo
echo "    注意：CPU 推理下 -np 保持 1（单并发）。多 slot 会均分上下文并抢内存带宽，"
echo "    在 3B+CPU 场景下只会让每个请求都变慢。"
echo

exec "$SRV" \
  -m "$OUT_GGUF" \
  --host 127.0.0.1 \
  --port "$PORT" \
  -c "$CTX" \
  -np 1 \
  -t "$THREADS" \
  --alias gongwen-3b \
  --load-mode mmap+mlock \
  --no-webui
