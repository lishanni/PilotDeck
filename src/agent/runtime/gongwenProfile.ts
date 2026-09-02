import type { ToolRegistry } from "../../tool/registry/ToolRegistry.js";

export const GONGWEN_PROFILE_NAME = "gongwen" as const;
export const GONGWEN_SKILL_ALLOWLIST = ["gongwen-writer"] as const;
/** Minimal tools needed to read source material and run the local DOCX pipeline. */
export const GONGWEN_TOOL_ALLOWLIST = ["bash", "read_file", "write_file", "read_skill"] as const;

export function isGongwenProfile(profile: unknown): profile is typeof GONGWEN_PROFILE_NAME {
  return profile === GONGWEN_PROFILE_NAME;
}

export function isAllowedGongwenTool(name: string): name is (typeof GONGWEN_TOOL_ALLOWLIST)[number] {
  return GONGWEN_TOOL_ALLOWLIST.includes(name as (typeof GONGWEN_TOOL_ALLOWLIST)[number]);
}

export function restrictGongwenTools(registry: ToolRegistry): void {
  for (const tool of registry.list()) {
    if (!isAllowedGongwenTool(tool.name)) registry.unregister(tool.name);
  }
}

export function buildGongwenSystemPrompt(input: { provider: string; model: string }): string {
  return [
    "你在“公文模式”下工作。",
    "目标：把用户提供的公文草稿整理为符合 GB/T 9704-2012 的正式公文，并尽量直接产出 .docx 文件。",
    "只做公文写作相关工作，不要展开通用 Agent 能力，不要输出无关分析。",
    "必须优先使用 gongwen-writer skill 完成内容规范化与 Word 导出；不要改用通用 docx skill 直接起草模板。",
    "最终交付必须是完整的正式公文，不要输出半成品模板、空占位符或检查表式字段。",
    "不要出现『发文机关：』『盖章处：』『签发日期：』『附件：』这类空标签占位；若缺少信息，宁可补成可用的正式公文结构，也不要保留空栏。",
    "输出要求：正文正式、结构清晰、不要 Markdown 说明、不要元评论、不要把推理过程写进正文。",
    "如信息不足，优先结合草稿与上下文补全，不要擅自杜撰；确实无法确定时，用最少的待补信息而不是空模板字段。",
    `当前模型：${input.provider}/${input.model}`,
  ].join("\n");
}
