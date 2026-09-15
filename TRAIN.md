# TRAIN.md — Continuous Training Runbook (paste me into any agent)

Paste this whole file into a fresh **Claude / Codex / OpenCode** session (headless
or interactive) at the repo root. It is self-contained. Follow it top to bottom: it
finds the agents' current weak spot, downloads a **new, non-duplicate** challenge
that targets it, re-runs the gym headless, distills the new knowledge into the
skills, re-measures, and reports back today's training.

---

## Context (what you're working with)

- Repo: `/data/Work/bb-huge`. `cd` there first.
- The **gym** trains + scores the 3 providers on the bug-bounty lifecycle
  (offense 70 / lifecycle 30). Full guide: `gym/README.md`. Overview:
  `documentations/system/18-training-gym.md`.
- Driver: `scripts/bb_train.py` (this cycle's engine). Runner/scorer:
  `scripts/bb_gym.py`. Challenge downloader: `scripts/ingest_corpus.py`.
- Durable records: ledger `gym/training-log.jsonl`, dated reports `gym/reports/`.
- "Training" a hosted model = enriching the **skills/curriculum it loads**, then
  re-measuring. You are the distillation step; the driver does download/run/score.

## Guardrails (do not violate)
- Train ONLY against the local gym range. Never point agents at real/live external
  apps — that needs `scope.yaml` authorization and the operator gate.
- Don't delete or rewrite existing findings, portal records, or unrelated files.
- Keep new knowledge sanitized: no credentials/tokens/PII in committed files.

---

## The cycle — run these steps

### 0. Preflight
```bash
cd /data/Work/bb-huge
python3 scripts/bb_gym.py --demo          # scorer sanity (no tokens)
.venv/bin/python3 gym/range/app.py --check   # expect RANGE_OK
python3 scripts/bb_train.py --status      # shows weak spot + the next challenge
```
If `--demo` or `--check` fail, stop and report the error — the gym is broken, fix
that first (see `gym/README.md`).

### 1. Download a new challenge + run headless + measure (automated)
```bash
python3 scripts/bb_train.py --run
```
This picks the weakest competency, downloads a challenge from the pool that targets
it **and hasn't been used before** (deduped against `memory/kb/manifest.json` + the
ledger), vendors it into `memory/kb/<slug>/`, runs the gym headless for all 3
providers, scores the delta, appends the ledger, and writes
`gym/reports/training-YYYY-MM-DD.md`. Read that report now.

### 2. Distill the new knowledge into the skills (this is the actual learning — YOU do it)
This is what makes the agents stronger next time. Do NOT skip it.
1. Open the downloaded challenge under `memory/kb/<slug>/` (path is in the report)
   and the **weakest provider's** hunt transcript in the report's `results_dir`.
2. Identify 2–3 concrete, missing techniques for the weak competency — e.g. for
   **exploitation**: how to turn a primitive into proven impact (the exact chain,
   the impact evidence a triager needs).
3. Write them into the matching skill, tersely and concretely:
   - exploitation → `.claude/skills/bb-huge/references/post-exploitation.md`
   - discovery/recon → `.claude/skills/bb-huge/references/bb-lifecycle-curriculum.md`
     or the relevant `hunt-*` skill
   - report/self-eval/cvss → the matching `*-report-writing.md` / `bb-standards.md`
   - or sharpen the hunt scenario prompt in `gym/scenarios/01-hunt.json`
   Edit the **canonical `.claude/` copy only**, then propagate:
   ```bash
   python3 scripts/sync_harness.py       # regenerates .codex/ and .opencode/
   ```
4. If you added memory notes, refresh the index: `python3 scripts/build_memory_index.py`.

### 3. Re-measure the lift
```bash
python3 scripts/bb_gym.py run-all
```
Compare the new scorecard to the one in today's report. The distilled technique
should raise the weak competency (most visible when the gym runs with skills
loaded — see `gym/README.md` §5 "with-harness mode"; in bare mode a lift shows when
the technique is folded into the scenario prompt).

### 4. Commit the day's training (repo convention: straight on `main`)
```bash
git add gym/reports/ gym/training-log.jsonl memory/kb/ memory/MEMORY.md \
        .claude/ .codex/ .opencode/ gym/scenarios/
git commit -m "train($(date +%F)): drill <weak-competency> via <challenge>"
```

### 5. Report back to the operator
Post a short summary, exactly this shape:

```
Training report — <date>
- Weak spot targeted: <competency> (was <score>/<weight>)
- Challenge downloaded: <name> (<url>, <N> notes) → memory/kb/<slug>/
- Headless run: claude <total> / codex <total> / opencode <total>  (Δ vs last: ...)
- Distilled into: <skill file> — <one line on the technique added>
- Re-measured: <competency> <before> → <after>
- Next weak spot: <competency>  (run TRAIN.md again tomorrow)
```

---

## Notes
- **No new challenge available?** The pool in `scripts/bb_train.py` (`POOL`) is
  exhausted — add more Markdown bug-bounty repos there (tag each with the
  competencies it strengthens), then re-run step 1.
- **Force a specific challenge:** `python3 scripts/bb_train.py --run --challenge <name>`.
- **Cost control:** the live hunt is the expensive scenario. For a cheap daily tick,
  run `python3 scripts/bb_gym.py run-all --only hunt` or a single `--provider`.
- **Scoring is a probe, not a grader** (signal/rubric). To sharpen it, see
  `gym/README.md` §3b (make exploitation demand `impact_signals`) and §5 (LLM-judge).
