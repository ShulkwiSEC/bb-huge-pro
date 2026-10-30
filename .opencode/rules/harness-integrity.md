# OpenCode harness integrity

`.opencode/` is this project's only provider harness. Keep its rules, agents,
skills, references, hooks, and configuration native to OpenCode. Do not add a
second provider namespace, compatibility branch, generator, or provider-specific
bootstrap file.

Program workspaces link only `.opencode/`. Shared application and workspace
assets belong outside the harness when they are not OpenCode instructions.

If OpenCode infrastructure is missing, inconsistent, or broken, record the
exact path or error and report it through the operator Inbox. A safe workaround
may continue, but it does not replace fixing the harness.
