#!/usr/bin/env bash
# 部署自检 —— 逐项验证，不做「看起来没报错就算成功」的判断
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LLAMA_DIR="${LLAMA_DIR:-$HOME/llama.cpp}"
PORT="${PORT:-8080}"
PASS=0; FAIL=0

ok()   { echo "  [通过] $1"; PASS=$((PASS+1)); }
bad()  { echo "  [失败] $1"; FAIL=$((FAIL+1)); }

echo "==> 1. CPU 指令集"
for f in avx avx2 fma f16c; do
  grep -qw "$f" /proc/cpuinfo && ok "$f" || bad "$f 缺失"
done

echo "==> 2. llama.cpp 可执行文件"
if [ -x "$LLAMA_DIR/build/bin/llama-server" ]; then
  if "$LLAMA_DIR/build/bin/llama-server" --version >/dev/null 2>&1; then
    ok "llama-server 可运行"
  else
    bad "llama-server 存在但无法运行（可能是非法指令，需重编）"
  fi
else
  bad "llama-server 不存在"
fi

echo "==> 3. Python 与后处理"
if command -v python3 >/dev/null 2>&1; then
  ok "python3: $(python3 --version 2>&1)"
  if out=$(printf '# 测试通知\n\n## 一、内容\n\n各单位要**认真**落实：\n\n1. 第一项\n' \
        | python3 "$HERE/skills/gongwen-writer/scripts/gw_cli.py" \
          -r "请起草一份测试通知" 2>/dev/null); then
    # 实际校验产出内容，而不是只看退出码
    if echo "$out" | grep -q '\*\*'; then
      bad "后处理未清除 Markdown 加粗标记"
    elif echo "$out" | grep -q '　　一、'; then
      ok "后处理输出正常（Markdown 已清除，中文序号已生成）"
    else
      bad "后处理输出异常：未生成中文序号"
    fi
  else
    bad "后处理脚本执行失败"
  fi
else
  bad "python3 未安装"
fi

echo "==> 4. llama-server 服务"
if curl -fsS --max-time 5 "http://127.0.0.1:$PORT/v1/models" >/dev/null 2>&1; then
  ok "127.0.0.1:$PORT 有响应"
  echo "==> 5. 端到端生成（约需 1-3 分钟，CPU 推理较慢）"
  body='{"model":"gongwen-3b","messages":[{"role":"user","content":"请用一句话说明公文写作的基本要求。"}],"max_tokens":64,"chat_template_kwargs":{"enable_thinking":false}}'
  if resp=$(curl -fsS --max-time 300 -H 'Content-Type: application/json' \
       -d "$body" "http://127.0.0.1:$PORT/v1/chat/completions" 2>/dev/null); then
    content=$(echo "$resp" | python3 -c 'import sys,json; print(json.load(sys.stdin)["choices"][0]["message"]["content"][:60])' 2>/dev/null)
    if [ -n "$content" ]; then
      ok "生成成功：${content}…"
    else
      bad "响应格式异常"
    fi
  else
    bad "生成请求失败或超时"
  fi
else
  bad "127.0.0.1:$PORT 无响应（未启动 03-start-llama-server.sh？）"
  echo "  [跳过] 5. 端到端生成"
fi

echo
echo "==> 结果：$PASS 项通过，$FAIL 项失败"
[ "$FAIL" -eq 0 ] || exit 1
