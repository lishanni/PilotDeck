# PilotDeck + llama.cpp + G9v3 Q6_K 公文模式部署

适用版本：PilotDeck `546bec2a`，分支 `gongwen-g9v3-report`。目标是在统信 OS 或 macOS M5（无 GPU/NPU 也可）运行本地 G9v3 Q6_K GGUF，并生成符合 GB/T 9704-2012 结构的 Word 公文。

## 1. 前置条件

- Git、Python 3.10+、Node.js `>=22.13.0 <23`、pnpm 10
- 8 GB 以上可用内存（Q6_K 模型实际需求取决于上下文长度）
- 已下载 `G9v3-3B-Q6_K.gguf`，建议放在 `/opt/models/` 或用户自定义目录
- LibreOffice 可选，用于 PNG/PDF 版式预览

统信 OS 若没有 Node.js 22，可使用 nvm 或官方二进制包；不要使用 Node 23。

## 2. 获取并构建 PilotDeck

```bash
git clone https://github.com/lishanni/PilotDeck.git
cd PilotDeck
git checkout gongwen-g9v3-report
git rev-parse --short HEAD   # 应为 546bec2a 或其后续提交
pnpm install
pnpm run build
```

## 3. 编译 llama.cpp（CPU）

```bash
git clone https://github.com/ggml-org/llama.cpp.git /opt/llama.cpp
cmake -S /opt/llama.cpp -B /opt/llama.cpp/build -DGGML_NATIVE=ON
cmake --build /opt/llama.cpp/build --config Release -j"$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4)"
```

可执行文件通常位于 `/opt/llama.cpp/build/bin/llama-server`。统信 OS 若使用发行版包管理器，也可以直接使用同名 `llama-server`。

## 4. 启动模型服务

```bash
export MODEL=/opt/models/G9v3-3B-Q6_K.gguf
export LLAMA_SERVER=/opt/llama.cpp/build/bin/llama-server
"$LLAMA_SERVER" \
  -m "$MODEL" \
  --host 127.0.0.1 --port 8080 \
  -c 4096 -ngl 0 \
  --alias g9v3-3b-q6_k
```

`-ngl 0` 强制 CPU 路径，适合无 GPU/NPU 环境；M5 可按内存情况把 `-c` 调到 8192。保持该终端运行。

## 5. 运行公文端到端示例

在 PilotDeck 仓库根目录执行：

```bash
python3 skills/gongwen-writer/scripts/gongwen.py run \
  --endpoint http://127.0.0.1:8080 \
  --model g9v3-3b-q6_k \
  --issue-org 统信软件技术有限公司 \
  --issue-date 2026年9月2日 \
  --output-dir ./gongwen-q6k-out \
  --render
```

输出包括 `gongwen-demo.docx`、`gongwen-polished.txt`、`docx-inspect.json`、`docx-audit.json`、`gongwen-preview.txt` 和 `render/page-*.png`。

## 6. 独立验证已有 Word

```bash
bash skills/docx/scripts/docx.sh validate --input ./gongwen-q6k-out/gongwen-demo.docx
bash skills/docx/scripts/docx.sh audit --input ./gongwen-q6k-out/gongwen-demo.docx --profile final --out ./gongwen-q6k-out/final-audit.json
bash skills/docx/scripts/docx.sh render --input ./gongwen-q6k-out/gongwen-demo.docx --out-dir ./gongwen-q6k-out/render --emit-pdf
```

`audit` 的 `passed: true` 表示结构通过；`personal-metadata` 是警告时可按需执行 `sanitize`。PNG 需要人工检查标题、红线、正文缩进、落款、版记和页码。

## 7. PilotDeck 公文模式配置

在 `~/.pilotdeck/pilotdeck.yaml` 的 agent 配置中设置：

```yaml
agent:
  profile: gongwen
```

公文模式仅允许 `gongwen-writer`，不加载通用 `docx` skill。Web UI 启动：

```bash
pnpm run server
```

然后打开 `http://127.0.0.1:3001`，在公文模式下提交中文草稿或材料。

## 8. 故障排查

- `Connection refused`：确认 llama-server 仍在运行，且端口为 8080。
- `model not found`：`--model` 必须与 llama-server 的 `--alias` 一致；不确定时省略 `--model`。
- 生成超时：降低 `-c` 或 `--max-tokens`，确认机器有足够内存。
- 中文预览缺字：安装 Noto CJK/思源宋体或系统中文字体；DOCX 结构验证不依赖字体。
- Node 版本错误：切换到 Node 22.13+ 且小于 23 后重新执行 `pnpm install`。

