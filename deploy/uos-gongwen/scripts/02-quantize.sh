#!/usr/bin/env bash
# 量化 G9v3-3B 到 Q6_K
#
# 档位选择依据（本机实测，52 万字真实公文语料，60 chunks，BF16 为基准）：
#
#   档位      体积     Mean KLD    相对 Q4_K_M   Max KLD   top-1 一致率
#   Q8_0     2.96 GB   0.000806      0.009×      0.050      98.01%
#   Q6_K     2.29 GB   0.009238      0.104×      0.819      93.29%   <- 推荐
#   Q5_K_M   1.99 GB   0.023997      0.271×      0.904      89.58%
#   Q4_K_M   1.72 GB   0.088564      1.000×      3.478      81.22%
#
# 选 Q6_K 而非 Q8_0：Q6_K 的 KLD 已是 Q4_K_M 的 1/10，绝对值 0.0092 属基本无感知
# 区间。再往上花 0.67 GB 只换来 0.0084 的改善，边际收益很低。
#
# 不要用 Q4_K_M：top-1 一致率仅 81%，近 1/5 的 token 首选发生变化。
set -euo pipefail

LLAMA_DIR="${LLAMA_DIR:-$HOME/llama.cpp}"
QUANT="${QUANT:-Q6_K}"
SRC_GGUF="${SRC_GGUF:-}"
OUT_DIR="${OUT_DIR:-$HOME/models}"
OUT_GGUF="$OUT_DIR/G9v3-3B-$QUANT.gguf"

QZ="$LLAMA_DIR/build/bin/llama-quantize"
test -x "$QZ" || { echo "找不到 $QZ，请先运行 01-build-llama.sh" >&2; exit 1; }

if [ -z "$SRC_GGUF" ]; then
  cat >&2 <<'EOF'
用法：SRC_GGUF=<BF16 或 F16 的 GGUF 路径> ./02-quantize.sh

若手上只有 HuggingFace safetensors 格式，先转换（需要 Python 环境）：

    python3 -m venv ~/cvenv && ~/cvenv/bin/pip install -r $LLAMA_DIR/requirements/requirements-convert_hf_to_gguf.txt
    ~/cvenv/bin/python $LLAMA_DIR/convert_hf_to_gguf.py <模型目录> \
        --outtype bf16 --outfile ~/models/G9v3-3B-BF16.gguf

若已有现成的 Q6_K GGUF，可跳过本步骤。
EOF
  exit 1
fi

test -f "$SRC_GGUF" || { echo "源文件不存在：$SRC_GGUF" >&2; exit 1; }
mkdir -p "$OUT_DIR"

echo "==> 量化 $QUANT"
echo "    源: $SRC_GGUF"
echo "    目标: $OUT_GGUF"
"$QZ" "$SRC_GGUF" "$OUT_GGUF" "$QUANT" "$(nproc)"

ls -lh "$OUT_GGUF"
echo
echo "完成。启动服务：OUT_GGUF=$OUT_GGUF ./03-start-llama-server.sh"
echo
echo "如需自行验证量化损失（需要 BF16 源文件，耗时较长）："
echo "  $LLAMA_DIR/build/bin/llama-perplexity -m $SRC_GGUF -f 语料.txt \\"
echo "      --save-all-logits base.dat -c 512 --chunks 60"
echo "  $LLAMA_DIR/build/bin/llama-perplexity -m $OUT_GGUF -f 语料.txt \\"
echo "      --kl-divergence --kl-divergence-base base.dat -c 512 --chunks 60"
