"""Stage 1 — subdomain discovery, zero AI tokens.

Passive sources: subfinder, amass -passive, assetfinder, chaos (key), crt.sh (certificate transparency).
DNS-only sources (they query public resolvers, never the target's own servers):
  puredns   wordlist brute force of <word>.<target> with wildcard filtering + trusted-resolver validation
  permute   alterx permutations of every subdomain the other sources already found, resolved with puredns
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from urllib.parse import quote

from ...checkpoint.state import (
    UnitFailure,
    UnitResult,
    _binary,
    _chunk_units,
    _http_text,
    _normalize_host,
    _read_snapshot,
    _run_command,
    _run_dir,
    _utcnow,
    load_state,
)
from ..liveness.handoff import stop_check

TOOLS = ("subfinder", "amass", "assetfinder", "puredns", "alterx")
RESOLVERS = Path(__file__).with_name("resolvers.txt")  # a few well-known public resolvers; override with BB_RESOLVERS
BRUTE_WORDLIST = "/usr/share/seclists/Discovery/DNS/subdomains-top1million-5000.txt"
PERMUTE_CAP = 20000  # alterx output cap per run


def _dns_ready() -> bool:
    return bool(_binary("puredns") and _binary("massdns") and Path(os.environ.get("BB_DNS_WORDLIST", BRUTE_WORDLIST)).is_file())


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    target = state["target"]
    rows: list[str] = [target]
    relative = "inputs/discovery.txt"
    units = []
    sources = (["subfinder", "amass", "assetfinder"] + (["chaos"] if os.getenv("CHAOS_API_KEY") else []) + ["crtsh"]
               + (["puredns", "permute"] if _dns_ready() else []))  # DNS sources last: `permute` reads what the others committed
    for seq, source in enumerate(sources, 1):
        units.append({
            **_chunk_units(rows, 1, source=source)[0],
            "seq": seq,
            "id": f"{source}:{target}",
        })
    return relative, rows, units


def _resolve(state_path: Path, unit: dict, command: list[str], timeout: int, **kwargs) -> list[str]:
    """puredns with wildcard filtering and trusted-resolver validation; rate-limited so public resolvers stay friendly."""
    resolvers = os.environ.get("BB_RESOLVERS", str(RESOLVERS))
    return _run_command(state_path, "discovery", unit, [*command, "-r", resolvers, "--resolvers-trusted", resolvers, "-l", "300",
                                                         "--rate-limit-trusted", "300", "-q"], timeout=timeout, **kwargs)


def _committed_subdomains(state_path: Path) -> list[str]:
    state = load_state(state_path)
    run_dir = _run_dir(state_path, state)
    found: set[str] = set()
    for unit in state["stages"]["discovery"]["units"]:
        if unit.get("status") == "committed" and unit.get("output_part"):
            for row in _read_snapshot(run_dir, unit["output_part"]):
                if isinstance(row, dict) and row.get("category") == "subdomain":
                    found.add(row["value"])
    return sorted(found)


def _rows(values, source: str, target: str) -> list[dict]:
    """subdomain rows for names under the target only (assetfinder & co. also print unrelated domains)."""
    now = _utcnow()
    names = {_normalize_host(v) for v in values}
    return [{"category": "subdomain", "value": name, "source": source, "discovered_at": now}
            for name in sorted(names) if name and (name == target or name.endswith("." + target))]


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    target = str(items[0])
    source = unit["source"]
    if source in {"puredns", "permute"}:
        with tempfile.TemporaryDirectory(prefix="bbh-") as temp:
            out = Path(temp) / "resolved.txt"
            if source == "puredns":
                wordlist = os.environ.get("BB_DNS_WORDLIST", BRUTE_WORDLIST)
                _resolve(state_path, unit, [_binary("puredns"), "bruteforce", wordlist, target, "-w", str(out)], 1800)
            else:
                known = _committed_subdomains(state_path)
                if not known:
                    return UnitResult([], warnings=["permute skipped: no other discovery source committed any subdomain to permute"])
                candidates = _run_command(state_path, "discovery", unit, [_binary("alterx"), "-silent", "-limit", str(PERMUTE_CAP)],
                                          input_text="\n".join(known) + "\n", timeout=600)
                if not candidates:
                    return UnitResult([])
                _resolve(state_path, unit, [_binary("puredns"), "resolve", "/dev/stdin", "-w", str(out)], 1800, input_text="\n".join(candidates) + "\n")
            values = out.read_text(encoding="utf-8", errors="replace").split() if out.exists() else []
        return UnitResult(_rows(values, source, target))
    if source == "crtsh":
        stop_check(state_path)
        text = _http_text(f"https://crt.sh/?q=%25.{quote(target)}&output=json", timeout=60)
        try:
            entries = json.loads(text)
        except json.JSONDecodeError as exc:
            raise UnitFailure("crt.sh returned a non-JSON page (overloaded)", retryable=True, retry_after=60) from exc
        names = {name.strip().lstrip("*.").lower() for entry in entries for name in str(entry.get("name_value", "")).splitlines()}
        return UnitResult(_rows(names, "crtsh", target))
    commands = {
        # both tools stop on their own after 8 min and print what they have, instead of hitting our 10 min kill
        "subfinder": [_binary("subfinder"), "-d", target, "-all", "-silent", "-max-time", "8"],
        "amass": [_binary("amass"), "enum", "-passive", "-d", target, "-timeout", "8"],
        "assetfinder": [_binary("assetfinder"), "--subs-only", target],
    }
    if source == "chaos":
        stop_check(state_path)
        text = _http_text(
            f"https://dns.projectdiscovery.io/dns/{quote(target)}/subdomains",
            headers={"Authorization": os.environ["CHAOS_API_KEY"]},
        )
        data = json.loads(text)
        values = [f"{sub}.{target}" for sub in data.get("subdomains", [])]
    else:
        values = _run_command(state_path, "discovery", unit, commands[source], timeout=900)
    return UnitResult(_rows(values, source, target))
