#!/usr/bin/env python3
"""Make a shareable stats card from your own hunting data. Numbers only: no program names, no hosts, no findings.

    python scripts/hunt_wrapped.py                       # writes hunt-wrapped.svg from ./programs
    python scripts/hunt_wrapped.py --out card.svg --handle yourname
    python scripts/hunt_wrapped.py --json                # just print the numbers

It reads the pipeline state files under programs/<slug>/pipelines/.state/ and the stage output next to them. Everything is
computed locally and the card is a plain SVG you can look at before you share it. The headline number is how many times the
policy gate said no: stages that were skipped because a program's own rules did not allow them.
"""

from __future__ import annotations

import argparse
import html
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DONE = {"completed", "completed_with_errors"}


def _findings_module():
    spec = importlib.util.spec_from_file_location("pipeline_findings", ROOT / "app/services/pipeline_findings.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # stdlib only, so no Flask import is needed
    return module


def collect(programs: Path) -> dict:
    stats = {"programs": 0, "runs": 0, "stages_done": 0, "gate_said_no": 0, "leads": 0, "high_leads": 0, "years": set()}
    findings = _findings_module()
    for workspace in sorted(p for p in programs.iterdir() if p.is_dir() and not p.name.startswith(".")) if programs.is_dir() else []:
        states = sorted((workspace / "pipelines" / ".state").glob("*.json"))
        if not states:
            continue
        stats["programs"] += 1
        for path in states:
            try:
                state = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            stats["runs"] += 1
            stats["years"].add(str(state.get("started_at", ""))[:4])
            for stage in (state.get("stages") or {}).values():
                if stage.get("status") in DONE:
                    stats["stages_done"] += 1
                elif stage.get("status") == "skipped" and any(str(e.get("warning", "")).startswith("Skipped by program policy") for e in stage.get("errors") or []):
                    stats["gate_said_no"] += 1
        leads = [l for l in findings.program_findings(workspace)["leads"] if l["sev"] != "info"]
        stats["leads"] += len(leads)
        stats["high_leads"] += sum(1 for l in leads if l["sev"] in {"critical", "high"})
    years = sorted(y for y in stats.pop("years") if y.isdigit())
    stats["period"] = years[0] if len(set(years)) <= 1 and years else (f"{years[0]} to {years[-1]}" if years else "")
    return stats


def render(stats: dict, handle: str = "") -> str:
    esc = lambda v: html.escape(str(v))  # noqa: E731
    who = f"{esc(handle)}'s hunt" if handle else "My hunt"
    big = stats["gate_said_no"]
    small = [(stats["programs"], "programs"), (stats["stages_done"], "recon stages run"), (stats["leads"], "leads"), (stats["high_leads"], "high or critical")]
    cells = "".join(f'<g transform="translate({90 + i * 265} 526)"><text class="n">{esc(n)}</text><text class="k" y="34">{esc(label)}</text></g>' for i, (n, label) in enumerate(small))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630" role="img" aria-label="{esc(who)}: the policy gate said no {big} times">
<style>
  text {{ font-family: Inter, -apple-system, "Segoe UI", sans-serif; fill: #e8e8f2; }}
  .m {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
  .k {{ font-size: 22px; fill: #9a9ab5; }} .n {{ font-size: 54px; font-weight: 700; }}
</style>
<rect width="1200" height="630" fill="#07070d"/>
<rect x="0" y="0" width="1200" height="630" fill="url(#g)"/>
<defs><radialGradient id="g" cx="82%" cy="12%" r="70%"><stop offset="0" stop-color="#7c6af5" stop-opacity=".28"/><stop offset="1" stop-color="#7c6af5" stop-opacity="0"/></radialGradient></defs>
<text x="90" y="110" class="m" font-size="26" fill="#a898ff" style="fill:#a898ff">bb-huge</text>
<text x="90" y="170" font-size="40" font-weight="600">{who}{(", " + esc(stats["period"])) if stats["period"] else ""}</text>
<text x="90" y="330" font-size="150" font-weight="800" letter-spacing="-4" style="fill:#ffc942">{esc(big)}</text>
<text x="90" y="392" font-size="38">times the gate said no.</text>
<text x="90" y="430" class="k">Stages skipped because a program's own rules didn't allow them.</text>
{cells}
<text x="90" y="606" class="m k" font-size="19">hunted with bb-huge · open source · numbers only, no program names</text>
</svg>
'''


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--programs", default=str(ROOT / "programs"))
    parser.add_argument("--out", default="hunt-wrapped.svg")
    parser.add_argument("--handle", default="", help="shown on the card; leave empty to stay anonymous")
    parser.add_argument("--json", action="store_true", help="print the numbers and write nothing")
    args = parser.parse_args()
    stats = collect(Path(args.programs))
    if args.json:
        print(json.dumps(stats, indent=1))
        return 0
    Path(args.out).write_text(render(stats, args.handle), encoding="utf-8")
    print(f"Wrote {args.out}. Open it and check it before you share it. It has numbers only.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
