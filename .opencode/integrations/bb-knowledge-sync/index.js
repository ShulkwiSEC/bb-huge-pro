// OpenCode v2 promise plugin. The existing watcher handles changes after startup.
import { execFile } from "node:child_process"
import { realpath } from "node:fs/promises"
import { resolve, dirname } from "node:path"
import { fileURLToPath } from "node:url"
import { promisify } from "node:util"

const exec = promisify(execFile)

/** @type {import("@opencode-ai/plugin/v2/promise").Plugin} */
export default {
  id: "bb-knowledge-sync",
  async setup() {
    // Resolve the canonical module before looking up the trigger in linked workspaces.
    const started = Date.now()
    await realpath(fileURLToPath(import.meta.url))
      .then(module => exec(resolve(dirname(module), "../../../scripts/knowledge-trigger"), ["--min-interval", "300"], {
        timeout: 5000,
      }))
      .then(() => console.error(`[bb-knowledge-sync] trigger_finished duration_ms=${Date.now() - started}`))
      .catch(error => {
        const reason = error.killed ? "timeout" : error.code === "ENOENT" ? "missing-trigger" : "trigger-failed"
        console.error(`[bb-knowledge-sync] ${reason} duration_ms=${Date.now() - started}`)
      })
  },
}
