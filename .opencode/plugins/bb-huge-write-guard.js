/** Canonical source for the generated OpenCode-native continuity hooks. */
const PROTECTED = [
  ".codex/agents", ".codex/rules",
  ".opencode/agents", ".opencode/rules",
];

function pathOf(args) {
  return args?.filePath || args?.filepath || args?.path || args?.filename || "";
}

function reason(path) {
  let normalized = String(path).replaceAll("\\", "/").replace(/^\.\//, "");
  while (normalized.startsWith("../")) normalized = normalized.slice(3);
  for (const marker of [".claude/", ".codex/", ".opencode/", "programs/"]) {
    const at = normalized.indexOf(`/${marker}`);
    if (at >= 0) { normalized = normalized.slice(at + 1); break; }
  }
  const name = normalized.split("/").at(-1);
  if (name === ".env" || name?.startsWith(".env.") || name === "secrets.md") {
    return "secrets and environment files are never agent-editable";
  }
  if (PROTECTED.some((prefix) => normalized.startsWith(prefix))) {
    return "generated harness files are read-only; edit .claude/ and run the sync generators";
  }
  return null;
}

export const BbHugeWriteGuard = async ({ $ }) => ({
  event: async ({ event }) => {
    if (event.type === "session.compacted" || event.type === "session.idle") {
      await $`python3 .claude/hooks/provider_checkpoint_hook.py --provider opencode --event ${event.type}`;
    }
  },
  "experimental.session.compacting": async (_input, output) => {
    output.context.push("Load .bb-continuity/HEAD and preserve its checkpoint ID, mission state, active claim, completed task keys, evidence references, blockers, and next action.");
    await $`python3 .claude/hooks/provider_checkpoint_hook.py --provider opencode --event pre-compact`;
  },
  "tool.execute.before": async (_input, output) => {
    const path = pathOf(output?.args);
    const blocked = reason(path);
    if (blocked) throw new Error(`[WRITE_BLOCKED] ${blocked}: ${path}`);
  },
  "tool.execute.after": async (input, output) => {
    const tool = String(input?.tool || input?.name || output?.tool || "");
    if (!tool.includes("bb_") || !/(create|log|update|patch|delete|promote|save|add|import|generate|answer|claim|release)/i.test(tool)) return;
    await $`python3 .claude/hooks/provider_workspace_sync.py --provider opencode --tool ${tool}`;
  },
});
