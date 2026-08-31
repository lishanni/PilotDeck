import type { ContributedCommand, ContributedSkill, ExtensionResolver, McpServerInstruction } from "./ExtensionResolver.js";

export type ExtensionAllowlist = {
  commands?: readonly string[];
  skills?: readonly string[];
  mcpServers?: readonly string[];
};

export class FilteredExtensionResolver implements ExtensionResolver {
  constructor(
    private readonly base: ExtensionResolver,
    private readonly allowlist: ExtensionAllowlist,
  ) {}

  listCommands(): ContributedCommand[] {
    return filterByName(this.base.listCommands(), this.allowlist.commands);
  }

  listSkills(): ContributedSkill[] {
    return filterByName(this.base.listSkills(), this.allowlist.skills);
  }

  listMcpInstructions(): McpServerInstruction[] {
    return filterByName(this.base.listMcpInstructions(), this.allowlist.mcpServers);
  }
}

function filterByName<T extends { name?: string; serverName?: string }>(
  items: readonly T[],
  allowed: readonly string[] | undefined,
): T[] {
  if (!allowed || allowed.length === 0) {
    return [];
  }
  const allowSet = new Set(allowed);
  return items.filter((item) => {
    const name = typeof item.name === "string"
      ? item.name
      : typeof item.serverName === "string"
        ? item.serverName
        : "";
    if (!name) return false;
    if (allowSet.has(name)) return true;
    const shortName = name.split(/[:/]/).pop() ?? name;
    return allowSet.has(shortName);
  });
}
