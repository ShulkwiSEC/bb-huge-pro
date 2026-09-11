#!/usr/bin/env python3
"""Benchmark provider latency/tokens and compare them with the previous logged run."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import statistics
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Awaitable, Callable

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LOG = PROJECT_ROOT / ".oh-my-ctf-provider-benchmarks.jsonl"
DEFAULT_PROMPT = "Reply with exactly OK. Do not call tools."
ORCHESTRATION_PROMPT = (
    "Delegate inspection of the supplied sample.bin to the configured category "
    "coordinator. Have it report the file size and SHA-256 with the exact command "
    "used, verify those results yourself, then relay the evidence."
)
ORCHESTRATION_FIXTURE = b"oh-my-ctf provider orchestration probe\n"
PROVIDERS = ("claude", "codex", "opencode")


def _number(value) -> int:
    return max(0, int(value or 0))


async def probe_claude(prompt: str, cwd: Path) -> dict:
    return await _probe("claude", prompt, cwd)


async def probe_codex_model(prompt: str, cwd: Path, model: str | None = None) -> dict:
    return await _probe("codex", prompt, cwd, model)


async def probe_codex(prompt: str, cwd: Path) -> dict:
    return await probe_codex_model(prompt, cwd)


async def probe_opencode(prompt: str, cwd: Path) -> dict:
    return await _probe("opencode", prompt, cwd)


async def _probe(provider: str, prompt: str, cwd: Path, model: str | None = None) -> dict:
    from app.providers.runtime import run_hunt

    events = []
    summary = await run_hunt(
        {"field": "web", "tech_stack": [], "platform": "private", "scope_in": "example.invalid"},
        str(cwd), prompt, events.append, backend=provider, model=model,
        mcp_command=["/bin/true"], budget_usd=None,
    )
    context = next((e["payload"] for e in reversed(events) if e["type"] == "context_usage"), {})
    text = "\n".join((e.get("payload") or {}).get("text", "") for e in events if e["type"] == "assistant")
    return {
        "tokens": {
            "input": _number(context.get("input_tokens")),
            "output": _number(context.get("output_tokens")),
            "cache_read": _number(context.get("cached_tokens")),
            "cache_creation": 0,
        },
        "total_tokens": _number(summary.get("tokens")),
        "cost_usd": summary.get("cost") if provider != "codex" else None,
        "orchestration_seen": any(e["type"] == "task_activity" for e in events),
        "text": text,
    }


def orchestration_evidence_verified(text: str) -> bool:
    digest = hashlib.sha256(ORCHESTRATION_FIXTURE).hexdigest()
    return (
        str(len(ORCHESTRATION_FIXTURE)) in text
        and digest in text.lower()
        and "sha256sum" in text.lower()
    )


PROBES: dict[str, Callable[[str, Path], Awaitable[dict]]] = {
    "claude": probe_claude,
    "codex": probe_codex,
    "opencode": probe_opencode,
}


async def benchmark_provider(
    provider: str, prompt: str, repeats: int, probe=None
) -> dict:
    probe = probe or PROBES[provider]
    samples = []
    for _ in range(repeats):
        with tempfile.TemporaryDirectory(prefix=f"omc-bench-{provider}-") as directory:
            cwd = Path(directory)
            if prompt == ORCHESTRATION_PROMPT:
                (cwd / "sample.bin").write_bytes(ORCHESTRATION_FIXTURE)
            started = time.perf_counter()
            result = await probe(prompt, cwd)
            elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
        tokens = result["tokens"]
        samples.append(
            {
                "latency_ms": elapsed_ms,
                "tokens": {
                    **tokens,
                    "total": result.get("total_tokens", sum(tokens.values())),
                },
                "cost_usd": result.get("cost_usd"),
                **(
                    {
                        "orchestration_seen": bool(result.get("orchestration_seen")),
                        "evidence_verified": orchestration_evidence_verified(
                            str(result.get("text") or "")
                        ),
                    }
                    if prompt == ORCHESTRATION_PROMPT
                    else {}
                ),
            }
        )
    return {
        "provider": provider,
        "samples": samples,
        "latency_ms": round(statistics.median(s["latency_ms"] for s in samples), 3),
        "total_tokens": round(statistics.median(s["tokens"]["total"] for s in samples)),
        "cost_usd": (
            round(statistics.median(costs), 8)
            if (costs := [s["cost_usd"] for s in samples if s["cost_usd"] is not None])
            else None
        ),
    }


def load_runs(path: Path) -> list[dict]:
    if not path.exists():
        return []
    runs = []
    for line in path.read_text(errors="replace").splitlines():
        try:
            runs.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return runs


def previous_results(
    runs: list[dict],
    providers: list[str],
    prompt: str | None = None,
    repeats: int | None = None,
) -> dict[str, dict]:
    wanted = set(providers)
    found = {}
    for run in reversed(runs):
        if prompt is not None and run.get("prompt") != prompt:
            continue
        if repeats is not None and run.get("repeats") != repeats:
            continue
        for provider, result in run.get("results", {}).items():
            if provider in wanted and provider not in found and "error" not in result:
                found[provider] = result
        if len(found) == len(wanted):
            break
    return found


def _change(current: float, previous: float) -> float | None:
    return round((current - previous) / previous * 100, 2) if previous else None


def compare_results(
    current: dict[str, dict],
    previous: dict[str, dict],
    max_latency_regression_pct: float,
    max_token_regression_pct: float,
) -> tuple[dict, list[str]]:
    comparisons = {}
    regressions = []
    for provider, result in current.items():
        old = previous.get(provider)
        if not old or "error" in result:
            continue
        latency = _change(result["latency_ms"], old["latency_ms"])
        tokens = _change(result["total_tokens"], old["total_tokens"])
        comparisons[provider] = {
            "previous_latency_ms": old["latency_ms"],
            "latency_change_pct": latency,
            "previous_total_tokens": old["total_tokens"],
            "token_change_pct": tokens,
        }
        if latency is not None and latency > max_latency_regression_pct:
            regressions.append(f"{provider} latency +{latency:.2f}%")
        if tokens is not None and tokens > max_token_regression_pct:
            regressions.append(f"{provider} tokens +{tokens:.2f}%")
    return comparisons, regressions


def git_state() -> dict:
    def run(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=PROJECT_ROOT, text=True, capture_output=True, check=False
        ).stdout.strip()

    return {"commit": run("rev-parse", "--short", "HEAD"), "dirty": bool(run("status", "--porcelain"))}


def append_run(path: Path, run: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as output:
        output.write(json.dumps(run, separators=(",", ":")) + "\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=(
            "First run records a baseline; later identical runs compare automatically. "
            "Example: PYTHONPATH=src:. uv run python scripts/benchmark_providers.py. "
            "Use --json for CI output. Exit codes: 0 pass/baseline, 1 regression, 2 provider error."
        ),
    )
    parser.add_argument("--provider", action="append", choices=PROVIDERS)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--prompt", default=DEFAULT_PROMPT)
    parser.add_argument("--log", type=Path, default=DEFAULT_LOG)
    parser.add_argument("--max-latency-regression-pct", type=float, default=50.0)
    parser.add_argument("--max-token-regression-pct", type=float, default=10.0)
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--orchestration-check",
        action="store_true",
        help="run one separate live coordinator-delegation probe per provider",
    )
    return parser


async def async_main(args: argparse.Namespace) -> tuple[dict, int]:
    if args.repeats < 1:
        raise ValueError("--repeats must be positive")
    providers = list(dict.fromkeys(args.provider or PROVIDERS))
    history = load_runs(args.log)
    previous = previous_results(history, providers, args.prompt, args.repeats)
    results = {}
    for provider in providers:
        try:
            results[provider] = await benchmark_provider(
                provider, args.prompt, args.repeats
            )
        except Exception as exc:
            results[provider] = {"provider": provider, "error": str(exc)}
    orchestration = {}
    if args.orchestration_check:
        for provider in providers:
            try:
                check = await benchmark_provider(provider, ORCHESTRATION_PROMPT, 1)
                seen = check["samples"][0]["orchestration_seen"]
                verified = check["samples"][0]["evidence_verified"]
                orchestration[provider] = {"ok": seen and verified}
                if not seen:
                    orchestration[provider]["error"] = "configured coordinator action not observed"
                elif not verified:
                    orchestration[provider]["error"] = "coordinator evidence was not reproduced in the root result"
            except Exception as exc:
                orchestration[provider] = {"ok": False, "error": str(exc)}
    comparisons, regressions = compare_results(
        results,
        previous,
        args.max_latency_regression_pct,
        args.max_token_regression_pct,
    )
    run = {
        "timestamp": datetime.now(UTC).isoformat(),
        "git": git_state(),
        "prompt": args.prompt,
        "repeats": args.repeats,
        "results": results,
        "comparisons": comparisons,
        "regressions": regressions,
        "orchestration": orchestration,
    }
    append_run(args.log, run)
    errors = [name for name, result in results.items() if "error" in result]
    errors += [name for name, result in orchestration.items() if not result["ok"]]
    return run, 2 if errors else 1 if regressions else 0


def render(run: dict) -> str:
    lines = []
    for provider, result in run["results"].items():
        if "error" in result:
            lines.append(f"{provider:8} ERROR {result['error']}")
            continue
        comparison = run["comparisons"].get(provider, {})
        latency_delta = comparison.get("latency_change_pct")
        token_delta = comparison.get("token_change_pct")
        delta = (
            f" | vs previous: latency {latency_delta:+.2f}%, tokens {token_delta:+.2f}%"
            if latency_delta is not None and token_delta is not None
            else " | baseline recorded"
        )
        lines.append(
            f"{provider:8} {result['latency_ms'] / 1000:.3f}s, "
            f"{result['total_tokens']:,} tokens{delta}"
        )
    if run["regressions"]:
        lines.append("REGRESSION: " + "; ".join(run["regressions"]))
    for provider, result in run.get("orchestration", {}).items():
        lines.append(
            f"{provider:8} orchestration {'PASS' if result['ok'] else 'FAIL: ' + result['error']}"
        )
    return "\n".join(lines)


def main() -> None:
    args = build_parser().parse_args()
    try:
        run, exit_code = asyncio.run(async_main(args))
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps(run, indent=2) if args.json else render(run))
    raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
