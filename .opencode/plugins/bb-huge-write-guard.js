/** OpenCode's own write guard. Secrets/env only — .claude/, .codex/, and
 * .opencode/ are three independently hand-authored harnesses, none generated
 * from another, so none is blocked here. See .claude/rules/harness-integrity.md. */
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
  return null;
}

export const BbHugeWriteGuard = async ({ $ }) => ({
  "tool.execute.before": async (_input, output) => {
    const path = pathOf(output?.args);
    const blocked = reason(path);
    if (blocked) throw new Error(`[WRITE_BLOCKED] ${blocked}: ${path}`);
  },
});
