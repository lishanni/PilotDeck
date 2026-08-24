#!/usr/bin/env bash
# 编译 llama.cpp —— 海光 C86/Dhyana 物理机（AVX2 + FMA + F16C）
#
# 与「QEMU 无 AVX」基线的区别：本脚本显式开启 AVX2/FMA/F16C。海光基于 AMD Zen
# 架构，物理机上这些指令集是有的，开启后 prompt 处理速度有量级差异。
# 但仍关闭 AVX-512：Zen1/Zen2 衍生的海光不支持，开了会 SIGILL。
set -euo pipefail

LLAMA_DIR="${LLAMA_DIR:-$HOME/llama.cpp}"
JOBS="${LLAMA_BUILD_JOBS:-$(nproc)}"

echo "==> 检查 CPU 指令集"
missing=0
for flag in avx avx2 fma f16c; do
  if grep -qw "$flag" /proc/cpuinfo; then
    echo "    [有] $flag"
  else
    echo "    [缺] $flag"
    missing=1
  fi
done

if [ "$missing" -eq 1 ]; then
  cat >&2 <<'EOF'

错误：缺少 AVX2/FMA/F16C 中的某一项。

本脚本面向海光物理机。若你在 QEMU 虚拟机里且 CPU 型号未透传，
请改用无 AVX 基线（把下面 cmake 的 AVX/AVX2/FMA/F16C 全部改为 OFF），
或修正虚拟机 CPU 型号为 host-passthrough 后重试。
EOF
  exit 1
fi

if grep -qw avx512f /proc/cpuinfo; then
  echo "    [注意] 检测到 AVX-512，但本脚本仍保持关闭（海光通常不支持，避免 SIGILL）"
fi

echo "==> 获取源码"
if [ -d "$LLAMA_DIR/.git" ]; then
  git -C "$LLAMA_DIR" fetch --depth 1 origin master
  git -C "$LLAMA_DIR" checkout FETCH_HEAD
else
  git clone --depth 1 https://github.com/ggml-org/llama.cpp.git "$LLAMA_DIR"
fi
cd "$LLAMA_DIR"
COMMIT=$(git rev-parse HEAD)
echo "    commit: $COMMIT  （请记录到交付单）"

echo "==> 配置"
rm -rf build
cmake -S . -B build \
  -DCMAKE_BUILD_TYPE=Release \
  -DGGML_NATIVE=OFF \
  -DGGML_AVX=ON \
  -DGGML_AVX2=ON \
  -DGGML_FMA=ON \
  -DGGML_F16C=ON \
  -DGGML_AVX512=OFF \
  -DLLAMA_CURL=OFF \
  -DBUILD_SHARED_LIBS=OFF \
  -DGGML_CCACHE=OFF

echo "==> 编译（-j$JOBS）"
cmake --build build --config Release -j"$JOBS"

echo "==> 验证"
for bin in llama-server llama-cli llama-quantize llama-perplexity; do
  p="build/bin/$bin"
  test -x "$p" || { echo "缺少 $p" >&2; exit 1; }
  file "$p" | head -1
done

# 真正跑一次，确认没有 SIGILL（非法指令）—— 文件存在不代表能跑
echo "==> 指令集运行时验证"
if ! ./build/bin/llama-cli --version >/dev/null 2>&1; then
  echo "错误：llama-cli 无法运行（可能是非法指令）。请改用无 AVX 参数重编。" >&2
  exit 1
fi
echo "    通过"

echo
echo "编译完成。commit=$COMMIT"
echo "可执行文件在 $LLAMA_DIR/build/bin/"
