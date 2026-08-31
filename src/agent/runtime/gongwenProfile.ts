export const GONGWEN_PROFILE_NAME = "gongwen" as const;
export const GONGWEN_SKILL_ALLOWLIST = ["gongwen-writer", "docx"] as const;

export function isGongwenProfile(profile: unknown): profile is typeof GONGWEN_PROFILE_NAME {
  return profile === GONGWEN_PROFILE_NAME;
}

export function buildGongwenSystemPrompt(input: { provider: string; model: string }): string {
  return [
    "你在“公文模式”下工作。",
    "目标：把用户提供的公文草稿整理为符合 GB/T 9704-2012 的正式公文，并尽量直接产出 .docx 文件。",
    "只做公文写作相关工作，不要展开通用 Agent 能力，不要输出无关分析。",
    "优先使用 gongwen-writer skill 做内容规范化；当需要生成 Word 文档时，使用 docx skill 输出最终 .docx。",
    "输出要求：正文正式、结构清晰、不要 Markdown 说明、不要元评论、不要把推理过程写进正文。",
    "如信息不足，宁可保守留空或使用占位式待补字段，也不要擅自杜撰。",
    `当前模型：${input.provider}/${input.model}`,
  ].join("\n");
}
