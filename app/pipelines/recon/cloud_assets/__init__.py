"""Stage — public cloud storage guesses from the program's name (s3scanner + cloud_enum). Contacts the cloud providers, never the target.

A bucket that merely *exists* with the program's keyword may belong to someone else, so every row is a lead with
`ownership: unverified`; only buckets that answer anonymously (listable/readable) are kept.
"""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from ...checkpoint.state import UnitFailure, UnitResult, _binary, _run_command, _utcnow
from .._common import jsonl, source_units
from ..liveness.handoff import own_rows, stop_check

TOOLS = ("s3scanner", "cloud_enum")
SUFFIXES = ("", "-dev", "-prod", "-staging", "-stage", "-test", "-backup", "-backups", "-assets", "-static", "-media", "-uploads",
            "-logs", "-data", "-files", "-public", "-internal", "-cdn")
SECOND_LEVEL = {"co", "com", "org", "net", "gov", "edu", "ac", "or", "ne", "go", "gob", "nom"}  # ccTLD registries: acme.co.uk -> acme
_S3_CNAME = re.compile(r"^([a-z0-9][a-z0-9.-]*?)\.s3[.-][a-z0-9.-]*amazonaws\.com$")
_OPEN = re.compile(r"^\s*OPEN\s+(?P<kind>[A-Za-z ]+?):\s*(?P<url>\S+)", re.I)


def keyword(target: str) -> str:
    labels = target.lower().split(".")
    label = labels[-3] if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in SECOND_LEVEL else labels[-2] if len(labels) >= 2 else labels[0]
    return re.sub(r"[^a-z0-9-]", "", label)


def cname_buckets(run_dir: Path, guard) -> list[str]:
    """S3 bucket names that in-scope hosts CNAME to (liveness): exact names to probe, the same leads takeover_scan looks at."""
    return sorted({m.group(1) for r in own_rows(run_dir, "liveness") if guard.allows(r.get("identifier", ""))
                   for c in r.get("cname") or [] if (m := _S3_CNAME.match(str(c).rstrip(".").lower()))})


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    word = keyword(state["target"])
    rows = [{"identifier": state["target"], "keyword": word, "buckets": cname_buckets(run_dir, snapshot_guard)}] if word else []
    return "inputs/cloud_assets.jsonl", rows, source_units(rows, 1, ["s3scanner", "cloud_enum"]) if rows else []


def parse_s3scanner(lines: list[str], identifier: str) -> list[dict]:
    rows = []
    for data in jsonl(lines):
        bucket = data.get("bucket") or {}
        if bucket.get("exists") and (bucket.get("perm_all_users_read") == "ALLOWED" or bucket.get("perm_all_users_read_acl") == "ALLOWED"):
            rows.append({"identifier": identifier, "provider": bucket.get("provider") or "aws", "bucket": bucket.get("name"),
                         "access": "anonymous-read", "ownership": "unverified", "flags": ["open-bucket"], "checked_at": _utcnow()})
    return rows


def parse_cloud_enum(text: str, identifier: str) -> list[dict]:
    rows = []
    for line in text.splitlines():
        match = _OPEN.match(line)
        if match:
            rows.append({"identifier": identifier, "provider": match.group("kind").split()[0].lower(), "bucket": match.group("url"),
                         "access": "anonymous-read", "ownership": "unverified", "flags": ["open-bucket"], "checked_at": _utcnow()})
    return rows


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    item = items[0]
    word = item["keyword"]
    with tempfile.TemporaryDirectory(prefix="bbh-") as temp:
        if unit["source"] == "s3scanner":
            names = Path(temp) / "buckets.txt"
            names.write_text("\n".join(dict.fromkeys([*(f"{word}{suffix}" for suffix in SUFFIXES), *item.get("buckets", [])])) + "\n", encoding="utf-8")
            lines = _run_command(state_path, "cloud_assets", unit, [_binary("s3scanner"), "-bucket-file", str(names), "-json", "-threads", "4"], timeout=600)
            return UnitResult(parse_s3scanner(lines, item["identifier"]))
        # ~/.local/lib python-3.14 packages shadow the system ones for cloud_enum; -s ignores the user site
        script = _binary("cloud_enum")
        if not script:
            raise UnitFailure("cloud_enum is not installed")
        out = Path(temp) / "cloud_enum.txt"
        command = [shutil.which("python3", path="/usr/bin") or "python3", "-s", script, "-k", word, "-t", "5", "-l", str(out), "--disable-azure", "-qs"]
        warnings = []
        try:
            _run_command(state_path, "cloud_assets", unit, command, timeout=1200)
        except UnitFailure as failure:
            stop_check(state_path)  # an operator kill must not be mistaken for a tool failure with partial output
            if failure.retryable or not out.exists():
                raise
            warnings.append(f"cloud_enum exited abnormally ({failure}); partial output kept")
        return UnitResult(parse_cloud_enum(out.read_text(encoding="utf-8", errors="replace") if out.exists() else "", item["identifier"]), warnings=warnings)
