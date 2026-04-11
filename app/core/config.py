"""Centralised configuration — single source of truth for all settings and paths.

Every module should import constants from here rather than computing paths or
hardcoding values locally.  To override settings, set the corresponding
environment variable or edit this file (see .env.example).
"""

from __future__ import annotations

import os
from pathlib import Path

# ── Project root ──────────────────────────────────────────────────────────────
# app/core/config.py  →  ../..  →  app/  →  project root
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent.parent

# ── Credential & token paths ──────────────────────────────────────────────────
CREDENTIALS_DIR: Path = PROJECT_ROOT / "credentials"


def _first_existing_path(*candidates: Path) -> Path:
    """Return the first existing path, or the first candidate as default."""
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


CREDENTIALS_FILE: Path = _first_existing_path(
    CREDENTIALS_DIR / "credentials.json",
    PROJECT_ROOT / "credentials.json",
)
TOKEN_FILE: Path = _first_existing_path(
    CREDENTIALS_DIR / "token.json",
    PROJECT_ROOT / "token.json",
)

# ── Runtime data directories ──────────────────────────────────────────────────
DATA_DIR: Path = PROJECT_ROOT / "data"
DOWNLOADS_DIR: Path = DATA_DIR / "downloads"
UPLOADS_DIR: Path = DATA_DIR / "uploads"
LOGS_DIR: Path = DATA_DIR / "logs"

# ── Gmail-specific data stores ────────────────────────────────────────────────
DRAFTS_STORE: Path = DATA_DIR / "draft_cache.json"
SCHEDULE_STORE: Path = DATA_DIR / "scheduled_emails.json"
REMINDER_STORE: Path = DATA_DIR / "email_reminders.json"
AUDIT_LOG_FILE: Path = DATA_DIR / "email_audit_log.jsonl"
ATTACHMENT_CACHE_FILE: Path = DATA_DIR / "attachment_cache.json"

# ── LLM / LM Studio settings ──────────────────────────────────────────────────
LM_STUDIO_URL: str = os.getenv(
    "LM_STUDIO_URL", "http://127.0.0.1:1234/v1/chat/completions"
)
MODEL_NAME: str = os.getenv("MODEL_NAME", "gemma-4-e2b-it")
LLM_TIMEOUT: int = int(os.getenv("LLM_TIMEOUT", "120"))
LLM_TEMPERATURE: float = float(os.getenv("LLM_TEMPERATURE", "0.2"))

# ── Agent settings ────────────────────────────────────────────────────────────
AGENT_NAME: str = os.getenv("AGENT_NAME", "G-Assistant")
CONTEXT_WINDOW: int = int(os.getenv("CONTEXT_WINDOW", "30"))
MAX_TOOL_LOOPS: int = int(os.getenv("MAX_TOOL_LOOPS", "3"))
MAX_HISTORY_MSG_CHARS: int = int(os.getenv("MAX_HISTORY_MSG_CHARS", "1500"))

# ── Web UI settings ───────────────────────────────────────────────────────────
WEB_HOST: str = os.getenv("WEB_HOST", "127.0.0.1")
WEB_PORT: int = int(os.getenv("WEB_PORT", "8000"))

# ── OAuth scopes — per integration ───────────────────────────────────────────
# Gmail (active)
GMAIL_SCOPES: list[str] = ["https://www.googleapis.com/auth/gmail.modify"]

# Google Calendar (coming soon — uncomment when integrating)
# CALENDAR_SCOPES: list[str] = ["https://www.googleapis.com/auth/calendar"]

# Google Drive (coming soon — uncomment when integrating)
# DRIVE_SCOPES: list[str] = ["https://www.googleapis.com/auth/drive"]

# Google Docs (coming soon — uncomment when integrating)
# DOCS_SCOPES: list[str] = ["https://www.googleapis.com/auth/documents"]

# Google Sheets (coming soon — uncomment when integrating)
# SHEETS_SCOPES: list[str] = ["https://www.googleapis.com/auth/spreadsheets"]

# ── Future token paths (one token file per integration if needed) ─────────────
# TOKEN_FILE is shared for Gmail.  When adding Calendar / Drive / Docs / Sheets,
# either reuse TOKEN_FILE (by combining scopes) or define per-service tokens:
# CALENDAR_TOKEN_FILE: Path = CREDENTIALS_DIR / "token_calendar.json"
# DRIVE_TOKEN_FILE: Path    = CREDENTIALS_DIR / "token_drive.json"
# DOCS_TOKEN_FILE: Path     = CREDENTIALS_DIR / "token_docs.json"
# SHEETS_TOKEN_FILE: Path   = CREDENTIALS_DIR / "token_sheets.json"
