"""Program knowledge lifecycle: discover -> authorize -> provision -> sync -> verify -> revoke -> purge.

One place for every step that creates, changes or removes a program's FalkorDB footprint. Authorization is the only
step a person must take; everything after it is automated by scripts/knowledge-sync.

State (outside the repo): ~/.local/share/bb-huge-knowledge-browser (secrets 0600, ACL file, sync markers).
Accounts are loaded into the running database with ACL LOAD through the `lifecycle` account, which can do nothing else.
"""

import hashlib
import json
import os
import secrets
import time
from pathlib import Path

from app.services import knowledge_falkor
from app.services import reference_discovery as rd

DEFAULT_STATE = Path.home() / ".local/share/bb-huge-knowledge-browser"
MIN_AVAILABLE_MB = 1500            # defer a heavy import when the host is short of memory
MAX_ARTIFACT_BYTES = 1 << 30       # refuse artifacts larger than 1 GiB
SERVICE_ACCOUNTS = {
    # name: ACL rules after the password hash. Least privilege: each can reach only what it needs.
    "discovery": "-@all ~bb_reference_discovery +info +graph.query",
    "agent": "-@all ~bb_approved_shared ~bb_reference_discovery +info +ping +graph.ro_query +graph.explain",
    "builder": "-@all ~bb_graphrag_builder +info +graph.query",   # GraphRAG Builder projection writer
    "lifecycle": "-@all +acl|load +info +ping",   # ACL LOAD to provision live; INFO only to read memory use
}


def state_dir():
    return Path(os.environ.get("BB_BROWSER_STATE_DIR", str(DEFAULT_STATE)))


def accounts(slug):
    user = "prog_" + slug.replace("-", "_")
    return f"{user}_ro", f"{user}_rw"


def _secret(path):
    """Create a 0600 secret once; return its sha256 (the only thing the ACL file ever holds)."""
    path = Path(path)
    if not path.exists():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(32) + "\n")
    return hashlib.sha256(path.read_text().strip().encode()).hexdigest()


def _write_acl(path, lines):
    path = Path(path)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n")
    tmp.replace(path)


def _acl_lines(state):
    return (Path(state) / "access/users.acl").read_text().splitlines()


def load_acl(state=None):
    """Apply the ACL file to the running database (atomic: a bad file changes nothing)."""
    import redis

    state = Path(state or state_dir())
    secret = state / "lifecycle.secret"
    if not secret.is_file():
        raise RuntimeError("Lifecycle account missing; run: scripts/knowledge-program accounts")
    client = redis.Redis(unix_socket_path=str(state / "socket/graph.sock"), username="lifecycle",
                         password=secret.read_text().strip(), socket_timeout=5)
    try:
        client.execute_command("ACL", "LOAD")
    except redis.exceptions.AuthenticationError as error:
        raise RuntimeError("Lifecycle account not loaded yet; restart ./scripts/knowledge-browser once") from error


def ensure_service_accounts(state=None):
    """Idempotently provision the shared service accounts (discovery publisher, agent reader, lifecycle)."""
    state = Path(state or state_dir())
    lines = _acl_lines(state)
    changed = False
    for name, rules in SERVICE_ACCOUNTS.items():
        line = f"user {name} on #{_secret(state / f'{name}.secret')} {rules}"
        if line not in lines:
            lines = [l for l in lines if not l.startswith(f"user {name} ")] + [line]
            changed = True
    if changed:
        _write_acl(state / "access/users.acl", lines)
    return changed


def provisioned(slug, state=None):
    state = Path(state or state_dir())
    ro, rw = accounts(slug)
    text = (state / "access/users.acl").read_text()
    return all(f"user {u} on " in text for u in (ro, rw)) and all((state / f"{u}.secret").is_file() for u in (ro, rw))


def provision(root, slug, state=None, load=True):
    """Create a program's two scoped accounts (read: its three layers + shared; write: its three layers). Needs authorization."""
    state = Path(state or state_dir())
    if slug not in rd.authorizations(root):
        raise PermissionError(f"{slug} is not authorized (scripts/knowledge-program authorize)")
    ro, rw = accounts(slug)
    ro_line, rw_line = rd.program_acl(slug, _secret(state / f"{ro}.secret"), _secret(state / f"{rw}.secret"))
    lines = [l for l in _acl_lines(state) if not l.startswith((f"user {ro} ", f"user {rw} "))] + [ro_line, rw_line]
    if any("~*" in l.split() for l in (ro_line, rw_line)):
        raise ValueError("Program accounts must never receive a wildcard key pattern")
    _write_acl(state / "access/users.acl", lines)
    if load:
        load_acl(state)
    return {"accounts": [ro, rw], "graphs": [rd.program_graph(slug), *rd.layer_names(slug)]}


def deprovision(slug, state=None, load=True):
    """Remove a program's accounts and secrets. Connections of those accounts are dropped by ACL LOAD."""
    state = Path(state or state_dir())
    ro, rw = accounts(slug)
    lines = [l for l in _acl_lines(state) if not l.startswith((f"user {ro} ", f"user {rw} "))]
    _write_acl(state / "access/users.acl", lines)
    if load:
        load_acl(state)
    for u in (ro, rw):
        (state / f"{u}.secret").unlink(missing_ok=True)


def program_config(slug, state=None, role="rw"):
    """Client config for one program's accounts (reader is always its read-only account)."""
    state = Path(state or state_dir())
    ro, rw = accounts(slug)
    return {"KNOWLEDGE_FALKOR_SOCKET": state / "socket/graph.sock", "KNOWLEDGE_PROGRAM_IMPORT_ENABLED": True,
            "KNOWLEDGE_FALKOR_READER": ro, "KNOWLEDGE_FALKOR_READER_SECRET": state / f"{ro}.secret",
            "KNOWLEDGE_FALKOR_WRITER": rw if role == "rw" else ro,
            "KNOWLEDGE_FALKOR_WRITER_SECRET": state / f"{rw if role == 'rw' else ro}.secret"}


def _auth_file(root):
    path = Path(root) / "deployments/program-graph-authorizations.json"
    return path, (json.loads(path.read_text()) if path.is_file() else {"programs": []})


def _save_auth(path, data):
    data["programs"].sort(key=lambda p: p["slug"])
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    tmp.replace(path)


def authorize(root, slug, retention_days, by="operator"):
    """Record the operator's explicit authorization for one program."""
    rd.program_artifact(root, slug)          # must be the program's own explicit artifact
    if type(retention_days) is not int or not 1 <= retention_days <= 365:
        raise ValueError("retention_days must be 1-365")
    path, data = _auth_file(root)
    data["programs"] = [p for p in data["programs"] if p["slug"] != slug] + [{
        "slug": slug, "authorized_by": by, "authorized_at": time.strftime("%Y-%m-%d"), "retention_days": retention_days}]
    data["exclude"] = [x for x in data.get("exclude", []) if x != slug]
    _save_auth(path, data)
    rd.authorizations(root)                  # re-validate what was written


def revoke(root, slug):
    """Withdraw authorization. Under a standing authorization the slug is also excluded so it is not re-authorized."""
    path, data = _auth_file(root)
    data["programs"] = [p for p in data["programs"] if p["slug"] != slug]
    if data.get("standing", {}).get("enabled") and slug not in data.setdefault("exclude", []):
        data["exclude"].append(slug)
    _save_auth(path, data)


def artifact_slugs(root):
    return sorted(a.parents[1].name for a in (Path(root) / "programs").glob("*/recon/GRAPH.graphify.json")
                  if rd.SLUG.fullmatch(a.parents[1].name))


def set_standing(root, retention_days, by="operator", enabled=True):
    """Standing authorization: every program with its own graph artifact, present or future, is authorized
    (minus `exclude`) with this retention. Recorded explicitly; revoke a program to opt it out."""
    if type(retention_days) is not int or not 1 <= retention_days <= 365:
        raise ValueError("retention_days must be 1-365")
    path, data = _auth_file(root)
    data["standing"] = {"enabled": enabled, "retention_days": retention_days, "authorized_by": by,
                        "authorized_at": time.strftime("%Y-%m-%d")}
    data.setdefault("exclude", [])
    _save_auth(path, data)


def auto_authorize(root):
    """Apply the standing authorization to programs that appeared since the last run. Returns the slugs added."""
    _, data = _auth_file(root)
    st = data.get("standing") or {}
    if not st.get("enabled"):
        return []
    have = {p["slug"] for p in data["programs"]} | set(data.get("exclude", []))
    added = [s for s in artifact_slugs(root) if s not in have]
    for slug in added:
        authorize(root, slug, st["retention_days"], by=f"{st['authorized_by']} (standing authorization {st['authorized_at']})")
    return added


def purge(root, slug, state=None):
    """Delete a program's graphs, markers, accounts and secrets. Canonical data (SQLite, workspace) is untouched."""
    state = Path(state or state_dir())
    if provisioned(slug, state):
        rd.purge_program(program_config(slug, state), slug, state)
        deprovision(slug, state)
    for name in (f"program-{slug}.sha256", f"semantic-{slug}.sha256", f"semantic-{slug}.json"):
        (state / name).unlink(missing_ok=True)


def awaiting_artifact(root, db_path=None):
    """Programs that have findings in SQLite but no recon artifact, so they are in no graph yet.

    Read-only. The fix is a HuntGraph rebuild (portal "Rebuild graph"), which writes the artifact; the standing
    authorization then picks the program up on the next sync with no further step."""
    import sqlite3

    root = Path(root)
    db = Path(db_path or root / "instance/bb_huge.db")
    if not db.is_file():
        return []
    have = set(artifact_slugs(root))
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = con.execute("select p.workspace_slug, count(f.id) from programs p join findings f on f.program_id = p.id "
                           "group by p.id order by 2 desc, 1").fetchall()
    finally:
        con.close()
    return [{"slug": slug, "findings": n, "state": "awaiting HuntGraph rebuild (no recon artifact)"}
            for slug, n in rows if slug and rd.SLUG.fullmatch(slug) and slug not in have]


def discover(root, state=None):
    """Programs that have a graph artifact, with their lifecycle state. Reads metadata only, never artifact content."""
    state, root = Path(state or state_dir()), Path(root)
    auth = rd.authorizations(root)
    rows = []
    for artifact in sorted((root / "programs").glob("*/recon/GRAPH.graphify.json")):
        slug = artifact.parents[1].name
        if not rd.SLUG.fullmatch(slug):
            continue
        marker = state / f"program-{slug}.sha256"
        row = {"slug": slug, "artifact_mb": round(artifact.stat().st_size / 1048576, 1), "authorized": slug in auth,
               "provisioned": provisioned(slug, state), "synced": marker.is_file()}
        if slug in auth:
            row["retention_days"] = auth[slug]["retention_days"]
            if marker.is_file():
                row["retention_left_days"] = round(auth[slug]["retention_days"] - (time.time() - marker.stat().st_mtime) / 86400, 1)
        rows.append(row)
    return rows


def resource_ok(artifact_bytes=0):
    """(ok, reason). Defer rather than risk the host: needs free memory and a bounded artifact."""
    if artifact_bytes > MAX_ARTIFACT_BYTES:
        return False, "artifact exceeds 1 GiB"
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemAvailable:"):
                mb = int(line.split()[1]) // 1024
                return (mb >= MIN_AVAILABLE_MB), f"{mb} MB available (need {MIN_AVAILABLE_MB})"
    except OSError:
        pass
    return True, "memory unknown"


def db_memory_used(state=None):
    import redis

    state = Path(state or state_dir())
    client = redis.Redis(unix_socket_path=str(state / "socket/graph.sock"), username="lifecycle",
                         password=(state / "lifecycle.secret").read_text().strip(), socket_timeout=5)
    return int(client.info("memory")["used_memory"])


def db_has_room(artifact_bytes, state=None, factor=4):
    """(ok, reason). A first import needs roughly 4x the artifact size inside the database (raw + two layers); a refresh about
    2x (the new generation's edges exist beside the old ones until it verifies). Keep 15% headroom
    below the container limit (BB_KNOWLEDGE_DB_LIMIT_MB, default 3072) so a refresh can never OOM the shared database."""
    limit = int(os.environ.get("BB_KNOWLEDGE_DB_LIMIT_MB", "3072")) << 20
    used = db_memory_used(state)
    need = artifact_bytes * factor
    ok = used + need <= limit * 0.85
    return ok, f"database {used >> 20} MB used + ~{need >> 20} MB needed vs {int(limit * 0.85) >> 20} MB budget"


def verify(root, slug, state=None):
    """Integrity + scope check for one program. Returns {"ok": bool, "checks": {...}}; never raises on a failed check."""
    state, root = Path(state or state_dir()), Path(root)
    checks = {}
    ro, rw = accounts(slug)
    raw, sem, ins = rd.program_graph(slug), *rd.layer_names(slug)
    cfg = program_config(slug, state)
    def q(graph, query):
        return knowledge_falkor._graph(cfg, graph=graph, timeout=60).ro_query(query).result_set
    def denied(fn):
        try:
            fn()
        except Exception:
            return True
        return False
    checks["authorized"] = slug in rd.authorizations(root)
    checks["provisioned"] = provisioned(slug, state)
    if not (checks["authorized"] and checks["provisioned"]):
        return {"ok": False, "checks": checks}
    path = rd.program_artifact(root, slug)
    marker = state / f"program-{slug}.sha256"
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    checks["artifact_matches_published"] = marker.is_file() and marker.read_text() == h.hexdigest()
    # raw: both import paths label every artifact node ReferenceNode and give every artifact edge an id
    gen = q(raw, "MATCH (x:ReferenceGeneration) WHERE x.status = 'complete' OR x.status IS NULL RETURN x.nodes,x.edges ORDER BY x.at DESC LIMIT 1")
    checks["raw_counts_match_generation"] = bool(gen) and gen[0][0] == q(raw, "MATCH (n:ReferenceNode) RETURN count(n)")[0][0] \
        and gen[0][1] == q(raw, "MATCH ()-[r]->() WHERE r.id IS NOT NULL RETURN count(r)")[0][0]
    for layer, graph in (("semantic", sem), ("insight", ins)):
        gen = q(graph, "MATCH (x:LayerGeneration {status:'complete'}) RETURN x.nodes,x.edges ORDER BY x.at DESC LIMIT 1")
        live_n = q(graph, "MATCH (n) WHERE n.gen IS NOT NULL RETURN count(n)")[0][0]
        live_e = q(graph, "MATCH ()-[r]->() WHERE r.gen IS NOT NULL RETURN count(r)")[0][0]
        checks[f"{layer}_counts_match_generation"] = bool(gen) and gen[0][0] == live_n and gen[0][1] == live_e
    from app.services import semantic_graph
    ver = q(sem, "MATCH (x:LayerGeneration {status:'complete'}) RETURN x.derivation_version ORDER BY x.at DESC LIMIT 1")
    checks["derivation_current"] = bool(ver) and ver[0][0] == semantic_graph.VERSION
    checks["no_wildcard_keys"] = not any("~*" in l.split() for l in _acl_lines(state) if l.startswith((f"user {ro} ", f"user {rw} ")))
    # isolation probes with the program's own accounts
    probe = lambda graph, c=cfg, w=False: (knowledge_falkor._graph(c, writer=True, graph=graph, timeout=10).query("MATCH (n:__NoSuchLabel) DELETE n")
                                           if w else knowledge_falkor._graph(c, graph=graph, timeout=10).ro_query("MATCH (n) RETURN n LIMIT 1"))
    ro_cfg = program_config(slug, state, role="ro")
    checks["cannot_read_discovery"] = denied(lambda: probe("bb_reference_discovery"))
    checks["cannot_read_other_program"] = denied(lambda: probe("bb_program___other__"))
    checks["reader_cannot_write_own"] = denied(lambda: probe(raw, ro_cfg, True))
    checks["writer_cannot_write_shared"] = denied(lambda: probe("bb_approved_shared", cfg, True))
    checks["writer_cannot_write_discovery"] = denied(lambda: probe("bb_reference_discovery", cfg, True))
    return {"ok": all(checks.values()), "checks": checks}


# ---- security boundary validation ------------------------------------------------------------------

PROBE_READ = "MATCH (n:__NoSuchLabel) RETURN n LIMIT 1"     # touches nothing even where permitted
PROBE_WRITE = "MATCH (n:__NoSuchLabel) DELETE n"             # a write-class command that changes nothing
UNIVERSE = ("bb_approved_shared", "bb_reference_discovery", "bb_graphrag_builder", "bb_synthetic_program_1", "bb_synthetic_program_2",
            "bb_program_zzz_other", "bb_semantic_zzz_other", "bb_insight_zzz_other")


def intended_policy(root):
    """account -> {"ro": graphs it may GRAPH.RO_QUERY, "rw": graphs it may GRAPH.QUERY}. The single statement of intent."""
    policy = {"publisher": {"ro": set(), "rw": {"bb_approved_shared"}},
              "discovery": {"ro": set(), "rw": {"bb_reference_discovery"}},
              "agent": {"ro": {"bb_approved_shared", "bb_reference_discovery"}, "rw": set()},
              "builder": {"ro": set(), "rw": {"bb_graphrag_builder"}},
              "lifecycle": {"ro": set(), "rw": set()}}
    for slug in rd.authorized_programs(root):
        ro, rw = accounts(slug)
        own = {rd.program_graph(slug), *rd.layer_names(slug)}
        policy[ro] = {"ro": {"bb_approved_shared"} | own, "rw": set()}
        policy[rw] = {"ro": set(), "rw": set(own)}
    return policy


def isolation_matrix(root, state=None):
    """Probe every service/program account against every graph with harmless commands; return violations of the policy."""
    import redis

    state, violations, checked = Path(state or state_dir()), [], 0
    universe = list(UNIVERSE)
    for slug in rd.authorized_programs(root):
        universe += [rd.program_graph(slug), *rd.layer_names(slug)]
    for account, allowed in sorted(intended_policy(root).items()):
        secret = state / f"{account}.secret"
        if not secret.is_file():
            violations.append(f"{account}: secret missing")
            continue
        client = redis.Redis(unix_socket_path=str(state / "socket/graph.sock"), username=account,
                             password=secret.read_text().strip(), socket_timeout=15)
        for graph in dict.fromkeys(universe):
            for mode, command, query in (("ro", "GRAPH.RO_QUERY", PROBE_READ), ("rw", "GRAPH.QUERY", PROBE_WRITE)):
                try:
                    client.execute_command(command, graph, query)
                    got = True
                except redis.exceptions.NoPermissionError:
                    got = False
                except redis.exceptions.ResponseError:
                    got = True      # permitted; the graph merely does not exist yet (probe is read-only in effect)
                checked += 1
                if got != (graph in allowed[mode]):
                    violations.append(f"{account} {command} {graph}: {'allowed' if got else 'denied'}, policy says {'allow' if graph in allowed[mode] else 'deny'}")
        if account != "lifecycle":
            try:
                client.execute_command("ACL", "LOAD")
                violations.append(f"{account}: may run ACL LOAD")
            except redis.exceptions.ResponseError:
                pass
    try:   # the default user must be off
        redis.Redis(unix_socket_path=str(state / "socket/graph.sock"), socket_timeout=5).execute_command("PING")
        violations.append("default user is enabled (unauthenticated access)")
    except redis.exceptions.AuthenticationError:
        pass
    except redis.exceptions.ResponseError:
        pass
    return {"ok": not violations, "probes": checked, "violations": violations}
