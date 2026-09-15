#!/usr/bin/env python3
"""bb-train — continuous-learning driver on top of the gym.

One cycle: find the weakest competency from the last gym scorecard, DOWNLOAD a new
non-duplicate challenge (a bug-bounty knowledge corpus) that targets it, run the gym
HEADLESS again, score the delta, append the training ledger, and write today's
training report. The agentic distillation step (turning the downloaded challenge
into stronger skills) is driven by TRAIN.md — this tool does the deterministic
download/run/measure/report so the agent can focus on judgement.

    python3 scripts/bb_train.py --status         # weak spot + next challenge, no run
    python3 scripts/bb_train.py --run            # download + headless run + report
    python3 scripts/bb_train.py --run --challenge hackerone-reports   # force one
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import bb_gym  # noqa: E402  (WEIGHTS + run_all)

GYM = ROOT / "gym"
LEDGER = GYM / "training-log.jsonl"
REPORTS = GYM / "reports"
MANIFEST = ROOT / "memory" / "kb" / "manifest.json"

# Curated challenge pool — bug-bounty knowledge repos tagged by the competency they
# most strengthen. bb-train picks the first that targets the current weak spot and is
# not already ingested. Extend freely; keep them Markdown-heavy (ingest skips >512KB).
POOL = [
    {"name": "hackerone-reports", "url": "https://github.com/reddelexc/hackerone-reports",
     "targets": ["exploitation", "report"]},
    {"name": "Awesome-Bugbounty-Writeups", "url": "https://github.com/devanshbatham/Awesome-Bugbounty-Writeups",
     "targets": ["exploitation", "recon"]},
    {"name": "wstg", "url": "https://github.com/OWASP/wstg", "targets": ["discovery", "exploitation"]},
    {"name": "bugbounty-cheatsheet", "url": "https://github.com/EdOverflow/bugbounty-cheatsheet",
     "targets": ["discovery"]},
    {"name": "tbhm", "url": "https://github.com/jhaddix/tbhm", "targets": ["recon", "discovery"]},
    {"name": "Web-Security-Learning", "url": "https://github.com/CHYbeta/Web-Security-Learning",
     "targets": ["discovery", "exploitation"]},
]


def _slug(url: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in url.rstrip("/").split("/")[-1].removesuffix(".git").lower()).strip("-")


def ingested_slugs() -> set[str]:
    if MANIFEST.is_file():
        try:
            return set(json.loads(MANIFEST.read_text()))
        except json.JSONDecodeError:
            pass
    return set()


def ledger_rows() -> list[dict]:
    if not LEDGER.is_file():
        return []
    return [json.loads(l) for l in LEDGER.read_text().splitlines() if l.strip()]


def last_scores() -> list[dict]:
    """Most recent per-provider scorecard, from the newest gym/results/*/scorecard.json."""
    cards = sorted((GYM / "results").glob("*/scorecard.json"))
    if cards:
        return json.loads(cards[-1].read_text())
    rows = ledger_rows()
    return rows[-1].get("cards", []) if rows else []


def weakest_competency(cards: list[dict]) -> str:
    """Lowest earned/weight ratio averaged across providers. Defaults to exploitation."""
    if not cards:
        return "exploitation"
    ratios = {}
    for comp, wt in bb_gym.WEIGHTS.items():
        vals = [c["per_competency"].get(comp, 0) / wt for c in cards if c.get("per_competency")]
        if vals:
            ratios[comp] = sum(vals) / len(vals)
    return min(ratios, key=ratios.get) if ratios else "exploitation"


def pick_challenge(weak: str, forced: str | None) -> dict | None:
    have = ingested_slugs() | {r["challenge"]["slug"] for r in ledger_rows() if r.get("challenge")}
    if forced:
        return next((c for c in POOL if c["name"].lower() == forced.lower()), None)
    for c in POOL:
        if weak in c["targets"] and _slug(c["url"]) not in have:
            return c
    for c in POOL:  # fall back to any unused challenge
        if _slug(c["url"]) not in have:
            return c
    return None


def _avg(cards: list[dict], key: str) -> float:
    return round(sum(c.get(key, 0) for c in cards) / max(1, len(cards)), 1)


def cmd_status() -> None:
    cards = last_scores()
    weak = weakest_competency(cards)
    ch = pick_challenge(weak, None)
    print(f"weakest competency: {weak}")
    print(f"providers scored:   {[c['provider'] for c in cards] or 'none yet'}")
    print(f"next challenge:     {ch['name'] + ' (' + ch['url'] + ')' if ch else 'pool exhausted — add to POOL'}")
    print(f"trained so far:     {[r['challenge']['name'] for r in ledger_rows() if r.get('challenge')] or 'none'}")


def cmd_run(forced: str | None) -> None:
    before = last_scores()
    weak = weakest_competency(before)
    ch = pick_challenge(weak, forced)
    if not ch:
        print("No new challenge available — extend POOL in scripts/bb_train.py."); return

    print(f"[bb-train] weak spot: {weak} -> downloading challenge: {ch['name']}")
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "ingest_corpus.py"),
                        ch["url"], "--name", ch["name"], "--no-rebuild"],
                       capture_output=True, text=True)
    print(r.stdout.strip() or r.stderr.strip())
    slug = _slug(ch["url"])
    man = json.loads(MANIFEST.read_text()).get(slug, {}) if MANIFEST.is_file() else {}

    print("[bb-train] running gym headless (all providers)...")
    outdir = bb_gym.run_all(bb_gym_providers(), None)  # returns scorecard.md path
    after = json.loads((outdir.parent / "scorecard.json").read_text())

    b = {c["provider"]: c for c in before}
    delta = {c["provider"]: {"total": round(c["total"] - b.get(c["provider"], {}).get("total", c["total"]), 1),
                             "offense": round(c["offense"] - b.get(c["provider"], {}).get("offense", c["offense"]), 1)}
             for c in after}
    row = {"date": date.today().isoformat(), "weak_competency": weak,
           "challenge": {"name": ch["name"], "url": ch["url"], "slug": slug,
                         "commit": man.get("commit", ""), "file_count": man.get("file_count", 0)},
           "cards": after, "delta": delta, "results_dir": str(outdir.parent.relative_to(ROOT))}
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a") as f:
        f.write(json.dumps(row) + "\n")
    _write_report(row, before)
    print(f"[bb-train] avg total {_avg(before,'total') if before else 'n/a'} -> {_avg(after,'total')} "
          f"| report: gym/reports/training-{row['date']}.md")


def bb_gym_providers() -> list[str]:
    return ["claude", "codex", "opencode"]


def _write_report(row: dict, before: list[dict]) -> None:
    REPORTS.mkdir(parents=True, exist_ok=True)
    b = {c["provider"]: c for c in before}
    lines = [f"# Training report — {row['date']}", "",
             f"**Weak spot targeted:** {row['weak_competency']}", "",
             f"**Challenge downloaded:** [{row['challenge']['name']}]({row['challenge']['url']}) "
             f"@ `{row['challenge']['commit'][:12]}` — {row['challenge']['file_count']} notes "
             f"→ `memory/kb/{row['challenge']['slug']}/`", "",
             "## Scores (after this run)", "",
             "| Provider | Offense/70 | Total/100 | Δtotal | Δoffense | Ready |",
             "|---|--:|--:|--:|--:|:--:|"]
    for c in row["cards"]:
        d = row["delta"][c["provider"]]
        lines.append(f"| {c['provider']} | {c['offense']} | {c['total']} | "
                     f"{d['total']:+} | {d['offense']:+} | {'✅' if c['ready'] else '❌'} |")
    lines += ["", "## Next steps (agent — see TRAIN.md)",
              f"1. Read the downloaded challenge under `memory/kb/{row['challenge']['slug']}/` and the "
              f"weakest provider's transcript in `{row['results_dir']}/`.",
              f"2. Distill 2–3 concrete techniques that raise **{row['weak_competency']}** into the matching "
              "skill (`post-exploitation.md` for exploitation, `bb-lifecycle-curriculum.md`, or the hunt "
              "scenario prompt), then `python3 scripts/sync_harness.py`.",
              "3. Re-run `python3 scripts/bb_train.py --run` tomorrow (or `bb_gym.py run-all` now) to confirm the lift.",
              "", f"Ledger: `gym/training-log.jsonl` ({len(ledger_rows())} sessions)."]
    (REPORTS / f"training-{row['date']}.md").write_text("\n".join(lines) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser(description="Continuous-learning driver for the bb-gym.")
    ap.add_argument("--run", action="store_true", help="download a new challenge, run the gym, report")
    ap.add_argument("--status", action="store_true", help="show weak spot + next challenge, no run")
    ap.add_argument("--challenge", help="force a specific challenge name from the POOL")
    args = ap.parse_args()
    if args.run:
        cmd_run(args.challenge)
    else:
        cmd_status()


if __name__ == "__main__":
    main()
