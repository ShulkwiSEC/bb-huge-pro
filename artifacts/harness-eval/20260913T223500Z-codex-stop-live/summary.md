# Codex Stop-hook live acceptance result

Status: PASS

- Installed runtime: Codex CLI 0.154.0.
- Initial response: `BASELINE_STOP` without tools.
- Stop hook created a continuation turn.
- Continuation created and verified `continued-by-stop-hook.txt`.
- Continuation committed durable phase `completed` with evidence and a completed task key.
- Final checkpoint: `689486d8ccbcc6890e1133fbff95e51b8dabcf33242d95c9c2a88679d904bd23`.
- A fresh catalog probe after disabling non-routing project skills emitted no truncation warning and used 25,446 input tokens, down from 150,042 in the original trivial live probe.

`codex-v2.jsonl` is the authoritative provider transcript. The test used
`--dangerously-bypass-hook-trust` only inside a disposable Git repository so
the newly changed hook could be exercised non-interactively.
