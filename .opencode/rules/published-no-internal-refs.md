# Nothing internal in anything published (applies to every agent, every task)

A published artifact leaves this workspace: a note or report you send to the team, a figure uploaded to
YourImageShare, a page you render for someone outside the case. Those readers do not have the case, so an
internal locator means nothing to them and reveals case structure for no benefit. The operator rule is
simple: **internal context does not exist in anything published.**

## Internal — strip before publishing

- Case paths and their fragments: `notes/`, `work/`, `reports/`, `sources/original/`, `evidence/`, `work/logs/`,
  the case folder name, and `Source: work/media/...` inside figure captions.
- Line citations into case files (`..., lines 8 and 24-34`), journal entries, manifests, `captures.jsonl`,
  `published.jsonl`, focus note or README references.
- Finding IDs `F-NN`, case IDs (`BUGBOUNTY-SA-2026-10-24`, `BOK-PHISHING-2026-10-25`), and internal status
  labels (archived, retained, reset, superseded, blocked, lead).
- Agent and tool names (report-writer, gap-auditor, evidence-reviewer, focus-curator, cold-reader),
  script commands (`scripts/sudasec-*`), skill and rule names.
- SHA-256 hashes and file names of captures in prose or captions. The image link itself stays.

## What a published artifact keeps

- The claim in plain language, written for a reader who has seen none of the work.
- The figure, embedded inline, with a caption saying what it shows, when it was captured, and what it
  cannot show.
- The recommendation or next step, and honest evidence status in plain words: what was observed, on what
  date, and what is unknown.

## The two copies

Full evidence citations belong in internal files — findings, reports, journal, focus note, test plans. Do
not strip those to satisfy this rule. The published copy is the same facts minus the locators: edit the
published file, never gut the internal one.

Before a file named for publication is handed over, this must return nothing:

```
grep -nE "notes/|work/|reports/|sources/original/|evidence/|F-0[0-9]|SHA-256|scripts/|sudasec-|captures\.jsonl|published\.jsonl|lines [0-9]" <file>
```

Procedure and checks: skill `sudasec-published-output`.
