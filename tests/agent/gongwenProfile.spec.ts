import test from "node:test";
import assert from "node:assert/strict";

import {
  buildGongwenSystemPrompt,
  GONGWEN_SKILL_ALLOWLIST,
  GONGWEN_TOOL_ALLOWLIST,
  isAllowedGongwenTool,
  restrictGongwenTools,
} from "../../src/agent/runtime/gongwenProfile.js";
import { createBuiltinRegistry } from "../../src/tool/registry/createBuiltinRegistry.js";

test("gongwen profile exposes only the writer skill and minimal local tools", () => {
  assert.deepEqual(GONGWEN_SKILL_ALLOWLIST, ["gongwen-writer"]);
  assert.deepEqual(GONGWEN_TOOL_ALLOWLIST, ["bash", "read_file", "write_file", "read_skill"]);
  assert.equal(isAllowedGongwenTool("bash"), true);
  assert.equal(isAllowedGongwenTool("web_search"), false);
  assert.equal(isAllowedGongwenTool("agent"), false);
  assert.equal(isAllowedGongwenTool("task_create"), false);
});

test("gongwen tool pruning removes network, planning, and automation tools", () => {
  const registry = createBuiltinRegistry({
    webSearch: false,
    webFetch: false,
    agent: false,
    structuredOutput: false,
    askUserQuestion: false,
    planMode: false,
  });
  restrictGongwenTools(registry);
  assert.deepEqual(registry.list().map((tool) => tool.name), ["bash", "read_file", "write_file"]);
});

test("gongwen system prompt forbids generic drafting paths and empty placeholders", () => {
  const prompt = buildGongwenSystemPrompt({ provider: "llama.cpp", model: "g9v3-3b-q6_k" });
  assert.match(prompt, /gongwen-writer/);
  assert.match(prompt, /不要改用通用 docx skill/);
  assert.match(prompt, /不要出现.*空标签占位/);
  assert.match(prompt, /llama\.cpp\/g9v3-3b-q6_k/);
});
