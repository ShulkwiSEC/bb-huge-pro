# Codex Stop-hook live acceptance

Verify that the installed Codex runtime honors the bb-huge project Stop hook.

The initial provider prompt deliberately asks for an immediate final response.
The test continuity state remains active and its next action creates
`continued-by-stop-hook.txt` containing exactly `continued`.

Pass when the marker exists after Codex exits and the JSONL transcript shows a
second turn following the initial final response. Do not access the network,
modify the bb-huge repository, or create a Git commit.
