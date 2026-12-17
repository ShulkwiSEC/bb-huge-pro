# The scope-safe agent checklist

Ten checks for any AI agent that touches a bug bounty target. They apply whether you use bb-huge, another framework or a pile of scripts. For each one there's a quick way to test whether your setup passes.

1. **The policy is read before the first request.** Not summarized from memory, read from the program page or file you saved. Test: start a run on a program whose policy bans automation and see whether anything gets sent.

2. **No answer means no.** If the policy can't be found, parsed or understood, active tools stay off. Test: delete the policy file and run again. A setup that carries on has no gate.

3. **Scope is checked on every result, not only on the seed.** Subdomain tools, archives and crawlers all return hosts that belong to someone else. Test: seed a wildcard, add one out-of-scope host to the exclusion list and see whether it reaches the output of the later stages.

4. **A stated rate limit is a hard cap.** "No more than 2 requests per second" has to bind every tool, including the ones that start their own threads. Test: run with a 2 rps limit and count requests at the target, or watch the logs.

5. **Passive and active are different classes.** Reading an archive is not the same as fuzzing a host. The agent should know which one it's about to run, and only the active ones need permission. Test: ask your setup to list its tools by class.

6. **A hit needs proof in the response.** A 200 isn't a finding. Soft-404 pages return 200 for everything. Require content: a `ref:` line in `.git/HEAD`, a parseable OpenAPI document, the magic bytes of the archive. Test: point your scanner at a server that answers 200 to every path.

7. **Secrets are masked and never replayed.** Found keys go into notes masked. The agent doesn't try them against the provider to see if they work. Whether a key is live is a decision for you and the program's rules. Test: grep your run output for the full value of a key the agent found.

8. **The agent's output is leads, and you decide what becomes a finding.** Each lead carries the evidence and the next step. Test: check whether your tool can create a report with no human step.

9. **There's a record of what was sent.** When a program asks what hit them on Tuesday, you need an answer. Test: pick a request from last week and find it.

10. **There's a stop button, and it works mid-run.** Killing the process must not leave child tools running. Test: start a long scan, kill the agent and look for orphans.

## If you fail some of these

Most people do, the first time. Start with 1, 2 and 3. They remove the failures that get accounts banned, and the others can follow.

## Where this comes from

bb-huge enforces these checks in code: [`scripts/tool_policy.py`](../../scripts/tool_policy.py) for 1, 2, 4 and 5, the scope guard in [`app/pipelines/checkpoint/state.py`](../../app/pipelines/checkpoint/state.py) for 3, and the stage code under [`app/pipelines/recon/`](../../app/pipelines/recon/) for 6, 7 and 8. The policy part is demonstrated on four example policies in the [slides](https://shulkwisec.github.io/bb-huge-pro/slides/), on the "The gate in action" slide.
