# bb-huge

bb-huge is an open-source workbench for hunting bugs with AI agents. It reads a program's policy before it sends a request, and it keeps your recon, evidence and notes from one session to the next.

If you're new, read [[Why bb-huge]] and then [[Getting Started]]. If you want to know how it works, there's [[How It Works]] and [[The Recon Engine]]. Worried about scope? [[Safety and Policy]] explains what's enforced in code. Common questions are in the [[FAQ]], and [[Contributing]] and [[Roadmap and Ideas]] are for people who want to help.

To see the policy gate at work, the [slides](https://shulkwisec.github.io/bb-huge-pro/slides/) run it on four example policies (the "The gate in action" slide). For your own program, `python scripts/tool_policy.py --program <slug> --tool nuclei` gives the verdict and the quote that decided it.

bb-huge is for authorized testing. What you test is on you.
