# 公文写作工作区

本工作区专用于中文公文起草。模型为本地 G9v3-3B（CPU 推理），能力有限，遵循以下约定。

## 核心约定

**输出体例由后处理保证，不要在提示里堆体例要求。** 实测表明 3B 模型对长系统提示服从性差：加系统提示词只把 Markdown 污染从 31.2 处/篇降到 19.8 处，few-shot 更是让输出缩水 20%。确定性后处理（`skills/gongwen-writer`）能把污染降到 0.0 处。所以：

- 生成时只给写作要求和材料，不要附加「请使用中文序号」「不要用 Markdown」这类指令
- 生成后一律走 `gw_cli.py` 做体例规范化
- 不要手工修正序号、缩进、落款 —— 后处理会做，手工改反而可能与规则冲突

## 起草流程

```bash
# 从工作区根目录执行；部署包中的 skill 由启动脚本通过
# PILOTDECK_BUNDLED_SKILLS_DIR 暴露给 PilotDeck。
cd ~/gongwen

# 一步到位：生成 → 内容体检 → 定向重写 → 体例规范化
python3 "$PILOTDECK_BUNDLED_SKILLS_DIR/gongwen-writer/scripts/pipeline.py" "请起草一份关于开展安全生产检查的通知" --material-file 材料.txt

# 或分两步：先生成，再对已有文本做后处理
cat 草稿.txt | python3 "$PILOTDECK_BUNDLED_SKILLS_DIR/gongwen-writer/scripts/gw_cli.py" -r "请起草一份关于…的通知" --check
```

## 已知能力边界

后处理能修体例，**不能修知识**。以下问题必须人工核验：

- 政治表述准确性（实测出现过误释「两个一以贯之」）
- 法规名称与条款（实测出现过杜撰《新时代宗教工作条例》）
- 数字、金额、日期、单位名称 —— **公文写错金额即废稿，必须逐项核对原始材料**

内容空泛（「厚重而鲜活的历史记忆」这类无指向辞藻）可被预警但无法自动改善，需人工补充具体事实。
