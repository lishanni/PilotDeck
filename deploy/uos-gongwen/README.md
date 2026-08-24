# 统信 UOS + 海光物理机 + G9v3-3B + PilotDeck 公文写作部署

面向**海光 C86/Dhyana 物理机**（有 AVX2/FMA/F16C）的开箱部署包。与 QEMU 无 AVX 基线的差异在于编译参数开启 AVX2，以及量化档位改用实测选定的 Q6_K。

```text
浏览器 → PilotDeck Web UI (3001)
              ↓
      PilotDeck Gateway (18789，仅本机)
              ↓  OpenAI Chat Completions
      llama-server (127.0.0.1:8080)
              ↓
      G9v3-3B-Q6_K.gguf（CPU 推理）
              ↓
      gongwen-writer 后处理（确定性规则）
```

## 快速开始

```bash
cd deploy/uos-gongwen

sudo apt-get update && sudo apt-get install -y \
  ca-certificates cmake build-essential git curl wget unzip \
  python3 python3-venv python3-pip ripgrep pkg-config file binutils

# 安装 Node.js 22（>=22.13.0 且 <23），并安装/构建 PilotDeck CLI。
# 若 PilotDeck 已由组织镜像或离线交付包安装，可跳过对应安装命令。
node --version
npm install -g pilotdeck

chmod +x scripts/*.sh

./scripts/01-build-llama.sh                                    # 编译（开 AVX2）
SRC_GGUF=~/models/G9v3-3B-BF16.gguf ./scripts/02-quantize.sh   # 量化到 Q6_K

mkdir -p ~/.pilotdeck ~/gongwen
cp config/pilotdeck.yaml ~/.pilotdeck/pilotdeck.yaml
cp config/PILOTDECK.md ~/gongwen/PILOTDECK.md                  # 放在 PilotDeck 工作目录

./scripts/03-start-llama-server.sh &                           # 启动推理服务
./scripts/05-verify.sh                                         # 自检
./scripts/04-start-pilotdeck.sh                                # 启动 PilotDeck
```

## 1. 资源基线

| 项目 | 要求 |
|---|---|
| CPU | x86_64 海光 C86/Dhyana **物理机**，需有 `avx2`/`fma`/`f16c` |
| 内存 | 16 GB 起步（模型 2.3 GB + KV cache + PilotDeck + Node） |
| 磁盘 | 12 GB 可用（源码、构建、BF16 中间文件、Q6_K 模型） |
| OS | 统信 UOS，可用 `apt` 与 `systemd` |
| Node.js | `>=22.13.0` 且 `<23` |

开工前先确认指令集，`01-build-llama.sh` 会自动检查并在缺失时拒绝继续：

```bash
grep -qw avx2 /proc/cpuinfo && echo '支持 AVX2' || echo '不支持 AVX2'
lscpu | grep -o -w -E 'avx|avx2|fma|f16c|avx512[a-z]*' | sort -u
```

若在 QEMU 虚拟机中且未透传 CPU 型号，请改用 `README_UOS_G9V3_CPU.zh.md` 的无 AVX 基线，或将虚拟机 CPU 改为 host-passthrough。

## 2. 为什么用 Q6_K

本机实测，52 万字真实公文语料，60 chunks，以 BF16 为基准：

| 档位 | 体积 | Mean KLD | 相对 Q4_K_M | Max KLD | top-1 一致率 |
|---|---|---|---|---|---|
| Q8_0 | 2.96 GB | 0.000806 | 0.009× | 0.050 | 98.01% |
| **Q6_K** | **2.29 GB** | **0.009238** | **0.104×** | **0.819** | **93.29%** |
| Q5_K_M | 1.99 GB | 0.023997 | 0.271× | 0.904 | 89.58% |
| Q4_K_M | 1.72 GB | 0.088564 | 1.000× | 3.478 | 81.22% |

Q6_K 的 KLD 是 Q4_K_M 的 1/10，绝对值 0.0092 属基本无感知区间。从 Q6_K 再升到 Q8_0 要多花 0.67 GB 只换 0.0084 改善，边际收益很低；反过来降到 Q4_K_M 省 0.57 GB 却要付 9.6 倍代价。拐点在 Q6_K。

内存吃紧时可退到 Q5_K_M。**不要用 Q4_K_M** —— top-1 一致率仅 81%，近 1/5 的 token 首选发生变化。

> 量化交付必须记录源 GGUF 与目标 GGUF 的 SHA256，以及实际使用的 llama.cpp commit；`sha256sum` 命令示例见文末交付清单。

> ⚠️ 两点边界：KLD 衡量输出分布逼近度，**不等于盲评质量分**；本表未做质量盲评。另外公文场景金额/数字写错即废稿，换档后应人工核验数字、金额、法规和单位名称。`validate.py` 当前提供离线规则实现，但不是面向交付人员的命令行入口，不能直接把 `python3 validate.py` 当作任意文稿校验命令。

## 3. 输入 token 精简

这不是优化，是前提：PilotDeck 默认注入的工具 schema（~24 个，约 40 KB / 10–12K tokens）加 skill 清单（31 个，实测 9366 字节）已经超过 3B 在 CPU 上的建议窗口（8192）。

本部署包已做的精简：

| 措施 | 手段 | 实测效果 |
|---|---|---|
| skill 清单 | `PILOTDECK_BUNDLED_SKILLS_DIR` 指向只含 gongwen-writer 的目录 | 9366 → 403 字节（省 ~2200–4500 tokens） |
| web_search | `tools.webSearch.enabled: false` | 去掉工具 schema，并把「文档查阅策略」段落降为最短变体 |
| 记忆 | `memory.enabled: false` | 去掉 `<memory-context>` 与每轮检索 |
| 智能路由 | `router.enabled: false` | 去掉每轮额外的 judge 模型调用（CPU 上等于延迟翻倍） |
| 遥测/常驻/定时 | 全部 `enabled: false` | — |

**仍未精简的部分**：工具 schema 是最大头（约 40 KB），但当前只有 `webSearch` 能通过 yaml 关闭，其余（`agent`/`web_fetch`/`backgroundTasks`/`planMode`/`structuredOutput`/`readSkill`）在 `src/cli/createLocalGateway.ts:714` 硬编码。要进一步压缩需改源码传入 `agent: false, webFetch: false, ...`，约可再省 15 KB。本包未改动 PilotDeck 源码，保持可升级性。

> 注：`router.autoOrchestrate.allowedTools` 与 `slimSystemPrompt` 在当前版本无实际消费方，配了不生效，不要依赖。

## 4. 公文后处理

`skills/gongwen-writer/` 是本方案的核心价值 —— 实测中提示工程全部失败，确定性后处理是唯一可靠路径：

| 方案 | Markdown 污染 | 中文层级 | 输出字数 |
|---|---|---|---|
| 裸输出 | 31.2 处/篇 | 8% | 1343 |
| **后处理** | **0.0** | **92%** | 1487 |
| 系统提示词 | 19.8 | 58% | 1323 |
| few-shot | 14.4 | 50% | 1067 ↓ |

3B 级模型对长系统提示服从性差，加提示不仅没消除污染，还让输出缩水 20%。

### 三个入口

```bash
cd skills/gongwen-writer/scripts

# a) 纯后处理，不需要模型，可管道调用
cat 草稿.txt | python3 gw_cli.py -r "请起草一份关于开展安全生产检查的通知"

# b) 后处理 + 内容体检（身份错位/缺标题/文体错位）
python3 gw_cli.py -i 草稿.txt -r "请起草…" --check

# c) 完整闭环：生成 → 体检 → 定向重写 → 规范化
python3 pipeline.py "请起草一份关于开展安全生产检查的通知" --material-file 材料.txt
```

端点通过环境变量配置（默认 `http://127.0.0.1:8080/v1`）：

```bash
export GONGWEN_LLM_URL=http://127.0.0.1:8080/v1
export GONGWEN_LLM_MODEL=gongwen-3b
```

### 能力边界

后处理能修体例，**不能修知识**。以下必须人工核验：

- 政治表述准确性（实测出现过误释「两个一以贯之」）
- 法规名称与条款（实测出现过杜撰《新时代宗教工作条例》）
- **数字、金额、日期、单位名称** —— 公文写错金额即废稿

## 5. 性能预期

CPU 推理属低吞吐部署。参考数据（Q4_K_M 档，Q6_K 因体积增大约慢 20–30%）：

| 平台 | 内存带宽 | 3B 生成速度 |
|---|---|---|
| 海光四号 3450（DDR5-5200 8ch） | 83 GB/s | 9.0 tps |
| 兆芯 KX-7000（DDR5-4800 2ch） | 77 GB/s | 8.3 tps |
| 飞腾 D3000（DDR4-3200 2ch） | 51 GB/s | 5.5 tps |

调参要点：

- **`-np 1`（单并发）**。多 slot 会均分上下文并抢内存带宽，只会让每个请求都更慢。
- **`-t` 用物理核数**，不含超线程核 —— 内存带宽是瓶颈，超线程核参与反而更慢。
- **`-c 8192`**。不要照搬模型标称的 131k 上下文，KV cache 会吃光内存。

## 6. 故障排查

| 现象 | 原因与处理 |
|---|---|
| `llama-server` 启动即 SIGILL / Illegal instruction | 编译开了目标机不支持的指令集。确认 AVX-512 已关（海光通常不支持），必要时全关 AVX 重编 |
| PilotDeck 每次对话都报模型错误 | llama-server 未启动或端口不符。先跑 `05-verify.sh` |
| 生成极慢或触发 swap | 上下文过大或并发 >1。降 `-c`，确认 `-np 1` |
| 输出仍带 Markdown | 未走后处理。检查是否调用了 `gw_cli.py` |
| PilotDeck 提示上下文超限 | skill 目录未生效。确认 `PILOTDECK_BUNDLED_SKILLS_DIR` 已导出且只含 gongwen-writer |

## 7. 交付单记录项

- llama.cpp commit（`01-build-llama.sh` 会打印）
- 量化档位、源文件与量化产物 SHA256（`sha256sum "$SRC_GGUF" "$OUT_GGUF"`）
- `05-verify.sh` 全部通过的输出
- 实测生成速度（tps）与单篇耗时
