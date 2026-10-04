/** Canonical source for the generated OpenCode write guard. */
const PROTECTED = [".codex/", ".opencode/"];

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
  if (normalized.startsWith(".codex/prompts/")) return null;
  if (PROTECTED.some((prefix) => normalized.startsWith(prefix))) {
    return "generated harness files are read-only; edit .claude/ and run the sync generators";
  }
  return null;
}

export const BbHugeWriteGuard = async ({ $ }) => ({
  "tool.execute.before": async (_input, output) => {
    const path = pathOf(output?.args);
    const blocked = reason(path);
    if (blocked) throw new Error(`[WRITE_BLOCKED] ${blocked}: ${path}`);
  },
});
