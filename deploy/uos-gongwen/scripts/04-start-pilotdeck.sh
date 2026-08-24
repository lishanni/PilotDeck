#!/usr/bin/env bash
# 启动 PilotDeck（公文写作专用，最小提示词）
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PILOT_HOME="${PILOT_HOME:-$HOME/.pilotdeck}"
WORKDIR="${WORKDIR:-$HOME/gongwen}"

command -v pilotdeck >/dev/null 2>&1 || {
  echo "找不到 pilotdeck。请先按 README 安装 PilotDeck CLI，或将其加入 PATH。" >&2
  exit 1
}

# 关键：只暴露 gongwen-writer 一个 skill。
# 默认 PilotDeck 会把 skills/ 下全部 31 个 skill 的名称+描述+路径注入每一次请求，
# 约 8-9 KB。本目录只有 gongwen-writer，注入量降到约 0.3 KB。
export PILOTDECK_BUNDLED_SKILLS_DIR="$HERE/skills"

# 与 pilotdeck.yaml 保持一致
export PILOTDECK_MAX_OUTPUT_TOKENS="${PILOTDECK_MAX_OUTPUT_TOKENS:-2048}"

test -d "$PILOTDECK_BUNDLED_SKILLS_DIR" || {
  echo "找不到 skill 目录：$PILOTDECK_BUNDLED_SKILLS_DIR" >&2; exit 1; }
test -d "$WORKDIR" || {
  echo "找不到工作目录：$WORKDIR，请先执行 mkdir -p $WORKDIR 并放入 PILOTDECK.md" >&2; exit 1; }

if [ ! -f "$PILOT_HOME/pilotdeck.yaml" ]; then
  cat >&2 <<EOF
错误：$PILOT_HOME/pilotdeck.yaml 不存在。

请先执行：
    mkdir -p "$PILOT_HOME"
    cp "$HERE/config/pilotdeck.yaml" "$PILOT_HOME/pilotdeck.yaml"
EOF
  exit 1
fi

# 检查 llama-server 是否在跑 —— 否则 PilotDeck 会起来但每次对话都失败
if ! curl -fsS --max-time 3 http://127.0.0.1:8080/v1/models >/dev/null 2>&1; then
  echo "警告：127.0.0.1:8080 无响应，请先运行 03-start-llama-server.sh" >&2
fi

echo "==> 启动 PilotDeck"
echo "    skill 目录: $PILOTDECK_BUNDLED_SKILLS_DIR"
echo "    工作目录: $WORKDIR"
echo "    配置: $PILOT_HOME/pilotdeck.yaml"
echo

cd "$WORKDIR"
exec pilotdeck "$@"
