"""Settings loaded from environment / .env. PLUMBING."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    db_path: Path
    private_dir: Path
    anthropic_api_key: str | None
    anthropic_model: str
    llm_enabled: bool
    llm_max_candidates: int
    xero_client_id: str | None
    xero_client_secret: str | None
    xero_redirect_uri: str
    xero_scopes: str
    xero_token_path: Path
    reviewer_name: str
    manual_seconds_per_line: float
    log_level: str


def _bool(v: str | None, default: bool) -> bool:
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


def load_settings(env_file: Path | None = None) -> Settings:
    """Read settings. `.env` is loaded if present; real env vars win."""
    load_dotenv(env_file or PROJECT_ROOT / ".env", override=False)
    private = Path(os.getenv("FERNREC_PRIVATE_DIR", PROJECT_ROOT / "data" / "private"))
    return Settings(
        db_path=Path(os.getenv("FERNREC_DB_PATH", PROJECT_ROOT / "data" / "processed" / "fernrec.db")),
        private_dir=private,
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY") or None,
        anthropic_model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
        llm_enabled=_bool(os.getenv("FERNREC_LLM_ENABLED"), False),
        llm_max_candidates=int(os.getenv("FERNREC_LLM_MAX_CANDIDATES", "8")),
        xero_client_id=os.getenv("XERO_CLIENT_ID") or None,
        xero_client_secret=os.getenv("XERO_CLIENT_SECRET") or None,
        xero_redirect_uri=os.getenv("XERO_REDIRECT_URI", "http://localhost:8765/callback"),
        xero_scopes=os.getenv(
            "XERO_SCOPES",
            "openid profile email offline_access accounting.invoices.read "
            "accounting.payments.read accounting.banktransactions.read "
            "accounting.contacts.read accounting.settings.read",
        ),
        xero_token_path=Path(os.getenv("XERO_TOKEN_PATH", private / "xero_token.json")),
        reviewer_name=os.getenv("FERNREC_REVIEWER", "rafael"),
        manual_seconds_per_line=float(os.getenv("FERNREC_MANUAL_SECONDS_PER_LINE", "90")),
        log_level=os.getenv("FERNREC_LOG_LEVEL", "INFO"),
    )
