import os
import warnings
from datetime import timedelta
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"), override=False)


def _get_env(key: str, default: str, *, secret: bool = False) -> str:
    """Return env var or default, emitting a warning when falling back."""
    value = os.environ.get(key)
    if value is None:
        warnings.warn(
            f"[config] {key} not set — using {'placeholder' if secret else 'default'} value. "
            f"Set {key} in your environment or .env file before deploying.",
            stacklevel=3,
        )
        return default
    return value


# ── Collected at import time so the summary prints once ──────────────────────
_MISSING: list[str] = []


def _require_env(key: str, default: str) -> str:
    """Like _get_env but also records the key as missing for the summary."""
    value = os.environ.get(key)
    if value is None:
        _MISSING.append(key)
        return default
    return value


class Config:
    # ── Secrets (warn loudly) ─────────────────────────────────────────────────
    SECRET_KEY = _require_env("SECRET_KEY", "change-me-in-production")
    DEV_KEY    = _require_env("DEV_KEY",    "bb-huge-dev-key-change-me")

    # ── Database ──────────────────────────────────────────────────────────────
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        f"sqlite:///{os.path.join(BASE_DIR, 'instance', 'bb_huge.db')}",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLITE_BUSY_TIMEOUT_MS = int(os.environ.get("SQLITE_BUSY_TIMEOUT_MS", "1000"))
    WORKSPACE_SYNC_ASYNC = os.environ.get("WORKSPACE_SYNC_ASYNC", "1") == "1"

    # ── Uploads ───────────────────────────────────────────────────────────────
    UPLOAD_FOLDER       = os.path.join(BASE_DIR, "app", "static", "uploads")
    PROGRAMS_ROOT       = os.environ.get("PROGRAMS_ROOT", os.path.join(BASE_DIR, "programs"))
    HARNESS_ROOT        = os.environ.get("HARNESS_ROOT", os.path.join(BASE_DIR, ".opencode"))
    # Repo root of the Obsidian/Graphify vault recon-run summaries are written into (spec 03).
    MEMORY_VAULT_ROOT   = os.environ.get("MEMORY_VAULT_ROOT", BASE_DIR)
    MAX_CONTENT_LENGTH  = 16 * 1024 * 1024
    ALLOWED_EXTENSIONS  = {"png", "jpg", "jpeg", "gif", "pdf", "txt", "md", "xml", "json", "html", "zip"}

    KNOWLEDGE_ENABLED = os.environ.get("BB_KNOWLEDGE_ENABLED", "0") == "1"
    KNOWLEDGE_SHARED_ROOT = os.environ.get("BB_KNOWLEDGE_SHARED_ROOT")
    KNOWLEDGE_SHARED_MANIFEST = os.environ.get("BB_KNOWLEDGE_SHARED_MANIFEST")
    KNOWLEDGE_SHARED_SNAPSHOT = os.environ.get("BB_KNOWLEDGE_SHARED_SNAPSHOT")
    KNOWLEDGE_GRANTS_FILE = os.environ.get("BB_KNOWLEDGE_GRANTS_FILE")
    KNOWLEDGE_PRIVATE_LINKS_DIR = os.environ.get("BB_KNOWLEDGE_PRIVATE_LINKS_DIR")

    KNOWLEDGE_SYNC_STATUS = os.environ.get("BB_KNOWLEDGE_SYNC_STATUS") or os.path.expanduser("~/.local/share/bb-huge-knowledge-browser/sync-status.json")
    KNOWLEDGE_BROWSER_URL = os.environ.get("BB_KNOWLEDGE_BROWSER_URL", "http://127.0.0.1:13000")
    KNOWLEDGE_FALKOR_ENABLED = os.environ.get("BB_KNOWLEDGE_FALKOR_ENABLED", "0") == "1"
    KNOWLEDGE_FALKOR_SOCKET = os.environ.get("BB_KNOWLEDGE_FALKOR_SOCKET")
    KNOWLEDGE_FALKOR_WRITER = os.environ.get("BB_KNOWLEDGE_FALKOR_WRITER")
    KNOWLEDGE_FALKOR_WRITER_SECRET = os.environ.get("BB_KNOWLEDGE_FALKOR_WRITER_SECRET")
    KNOWLEDGE_FALKOR_READER = os.environ.get("BB_KNOWLEDGE_FALKOR_READER")
    KNOWLEDGE_FALKOR_READER_SECRET = os.environ.get("BB_KNOWLEDGE_FALKOR_READER_SECRET")

    # ── Sessions ──────────────────────────────────────────────────────────────
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)
    SESSION_COOKIE_HTTPONLY    = True
    SESSION_COOKIE_SAMESITE    = os.environ.get("SESSION_COOKIE_SAMESITE", "Lax")
    SESSION_COOKIE_SECURE      = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    SESSION_COOKIE_NAME        = os.environ.get("SESSION_COOKIE_NAME", "bb_huge_session")
    PREFERRED_URL_SCHEME       = "https" if SESSION_COOKIE_SECURE else "http"

    # ── Evaluation gate ───────────────────────────────────────────────────────
    # Legacy intake evaluator only: off | advisory | validation | submission | full.
    # The authoritative vuln-eval-2 lifecycle remains mandatory in every mode.
    EVALUATION_ENFORCEMENT = os.environ.get("EVALUATION_ENFORCEMENT", "full")

    # ── MCP / Flask ports ─────────────────────────────────────────────────────
    MCP_HOST   = os.environ.get("MCP_HOST",   "127.0.0.1")
    MCP_PORT   = int(os.environ.get("MCP_PORT",   "5001"))
    FLASK_PORT = int(os.environ.get("FLASK_PORT", "5000"))

    # ── Validation summary (runs once when the class body is evaluated) ───────
    @classmethod
    def validate(cls) -> None:
        """Call from your app factory — prints a grouped warning summary."""
        if _MISSING:
            border = "=" * 60
            lines  = [
                border,
                "  ⚠️  CONFIG WARNING — missing environment variables",
                border,
                "  The following vars were not found; safe defaults are",
                "  being used so the app can still start, but you MUST",
                "  set real values before going to production:",
                "",
            ]
            for key in _MISSING:
                lines.append(f"    • {key}")
            lines += [
                "",
                "  Tip: copy .env.example → .env and fill in the blanks.",
                border,
            ]
            warnings.warn("\n".join(lines), stacklevel=2)


# Pretty-print the summary at import time (useful during `flask run`)
if _MISSING:
    Config.validate()
