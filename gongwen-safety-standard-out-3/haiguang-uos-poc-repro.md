# 海光 UOS × PilotDeck × G9v3 公文 PoC 复现文档

本文档对应 `haiguang-uos-poc-report.html`，用于复现当前这条“公文草稿 → PilotDeck 公文模式 → G9v3 → Word 交付”的 PoC 链路。

## 1. 目标与范围

目标是验证下面这条链路是否成立：

1. 用户输入公文草稿 / 要点 / 规范要求
2. PilotDeck 进入 `gongwen` 公文模式，只保留公文相关能力
3. 本地量化 G9v3 做结构化改写与补全
4. 规则后处理负责体例映射、格式修正和字段检查
5. 导出 `.docx`
6. 进行 GB/T 9704-2012 版式检查

当前 PoC 的关键点不是“聊天好看”，而是“能稳定交付可打开的 Word 公文”。

## 2. 环境前提

### 目标场景

- 海光 4 号 / 3450 桌面类环境
- 统信OS
- 默认 16G 内存
- 默认无 NPU

### 当前验证口径

实际验证分两层：

- 海光虚拟机：已验证部署成功，G9v3 和 PilotDeck 链路可跑
- M5 本机：用于回归验证公文样例、结构校验与截图

### 需要准备

- PilotDeck 源码
- Node.js 22
- 本地 OpenAI 兼容模型服务
- G9v3 的本地量化 GGUF 文件
- Python 运行环境和 docx 相关依赖

## 3. 推荐的 PilotDeck 配置

如果是第一次启动，可以先初始化配置：

```bash
cd /Users/lishanni/openBMB/code/PilotDeck
node scripts/bootstrap-pilotdeck-config.mjs
```

然后把 `~/.pilotdeck/pilotdeck.yaml` 调成类似下面这样：

```yaml
schemaVersion: 1
agent:
  profile: gongwen
  model: local/g9v3-3b-q6k
model:
  providers:
    local:
      protocol: openai
      url: http://127.0.0.1:8080/v1
      models:
        g9v3-3b-q6k: {}
```

这个配置的意义是：

- `profile: gongwen`：只保留公文写作相关能力
- `local/g9v3-3b-q6k`：指向本地模型
- `protocol: openai`：接 llama.cpp 这类 OpenAI 兼容服务

## 4. 启动本地模型服务

以 llama.cpp 为例：

```bash
./llama-server -m /path/to/G9v3-3B-Q6_K.gguf --port 8080
```

说明：

- `/path/to/G9v3-3B-Q6_K.gguf` 请换成你本机已经准备好的权重路径
- 如果是离线部署，就用已下载好的内部镜像或本地介质
- 本 PoC 默认使用 Q6_K 量化，以便先把可部署性和稳定性跑通

## 5. 跑通端到端公文流程

推荐使用仓库里的独立命令：

```bash
cd /Users/lishanni/openBMB/code/PilotDeck
python skills/gongwen-writer/scripts/gongwen.py run \
  --endpoint http://127.0.0.1:8080 \
  --model local/g9v3-3b-q6k \
  --output-dir ./gongwen-safety-standard-out-3 \
  --render
```

如果你要换成自己的草稿和材料，建议改成文件输入：

```bash
python skills/gongwen-writer/scripts/gongwen.py run \
  --endpoint http://127.0.0.1:8080 \
  --model local/g9v3-3b-q6k \
  --instruction-file /path/to/draft.txt \
  --material-file /path/to/material.txt \
  --output-dir ./gongwen-poc-out \
  --render
```

## 6. 复现后应看到的产物

输出目录里通常会有：

- `gongwen-demo.docx`：最终 Word
- `gongwen-polished.txt`：后处理后的正文
- `gongwen-preview.txt`：从 DOCX 里抽取出来的文字预览
- `docx-inspect.json`：DOCX 结构检查结果
- `docx-audit.json`：审计结果
- `gongwen-report.json`：流水线总报告
- `gongwen-preview-shot.png`：可视化截图（如果启用了 `--render`）

## 7. 只做 DOCX 复核

如果已经有了 Word 成品，只想做结构复核：

```bash
python skills/gongwen-writer/scripts/gongwen.py verify \
  --input ./gongwen-safety-standard-out-3/安全生产检查通知.docx \
  --output-dir ./gongwen-verify-out \
  --render
```

## 8. 如何判断这次复现是否成功

最少应满足：

- 能生成真实 `.docx`
- `docx inspect` 没有错误
- `docx audit` 为 `passed`
- `gongwen-preview.txt` 的正文和 Word 成品一致
- 截图能看到公文标题、正文、落款和版记样式

当前样例的结果是：

- `inspect`: ok
- `audit`: passed
- 仍有 2 个 warning
  - `missing-headings`
  - `personal-metadata`

这意味着流程已经成立，但仍有两个可继续优化的点：

1. 元数据清理
2. 语义 Heading / 底部版记进一步打磨

## 9. 当前版本的判断

这条 PoC 的价值在于：

- PilotDeck 的公文模式已经变成“瘦身智能体”
- G9v3 负责内容层
- 确定性后处理负责格式层
- Word 导出和结构检查负责交付层

所以它不是“模型单打独斗”，而是一个可解释、可复现、可交付的本地公文链路。

