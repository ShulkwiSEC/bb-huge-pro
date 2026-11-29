// Keeps the FalkorDB knowledge graphs current: nudges the throttled sync trigger when an opencode session starts
// and when it goes idle. The trigger returns immediately and does nothing if it ran in the last 5 minutes.
import path from "node:path"
import { fileURLToPath } from "node:url"

const trigger = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../scripts/knowledge-trigger")

export const BbKnowledgeSync = async ({ $ }) => ({
  event: async ({ event }) => {
    if (event.type === "session.created" || event.type === "session.idle") {
      await $`${trigger} --min-interval 300`.quiet().nothrow()
    }
  },
})
