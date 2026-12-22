"""Xero OAuth 2.0 authorization code flow. PLUMBING.

Endpoints (from Xero developer docs, checked Oct 2026):
  authorize    https://login.xero.com/identity/connect/authorize
  token        https://identity.xero.com/connect/token
  connections  https://api.xero.com/connections   (lists tenants; take tenantId)
Access tokens last 30 minutes. Refresh tokens rotate: every refresh returns a new one and
the old one stops working, so save the new token file every time. Unused refresh tokens
expire after 60 days. `offline_access` scope is needed to get a refresh token.

Apps created on or after 2 March 2026 must use granular scopes (accounting.invoices,
accounting.payments, accounting.banktransactions, ... and their .read variants) instead
of the old broad accounting.transactions scope. We only ask for .read scopes.

Tokens are stored in data/private/xero_token.json (gitignored, denied to Claude Code).
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlencode

import httpx

AUTHORIZE_URL = "https://login.xero.com/identity/connect/authorize"
TOKEN_URL = "https://identity.xero.com/connect/token"
CONNECTIONS_URL = "https://api.xero.com/connections"


@dataclass
class Token:
    access_token: str
    refresh_token: str
    expires_at: float  # unix seconds
    scope: str = ""

    def expired(self, skew_s: float = 60.0) -> bool:
        return time.time() >= self.expires_at - skew_s

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self)), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> Token:
        return cls(**json.loads(path.read_text(encoding="utf-8")))

    @classmethod
    def from_response(cls, data: dict[str, object]) -> Token:
        return cls(access_token=str(data["access_token"]), refresh_token=str(data["refresh_token"]),
                   expires_at=time.time() + float(data.get("expires_in", 1800)),  # type: ignore[arg-type]
                   scope=str(data.get("scope", "")))


def pkce_pair() -> tuple[str, str]:
    """(code_verifier, code_challenge) for PKCE (S256)."""
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def authorize_url(client_id: str, redirect_uri: str, scopes: str, state: str,
                  code_challenge: str | None = None) -> str:
    params = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri,
              "scope": scopes, "state": state}
    if code_challenge:
        params |= {"code_challenge": code_challenge, "code_challenge_method": "S256"}
    return f"{AUTHORIZE_URL}?{urlencode(params)}"


def _basic(client_id: str, client_secret: str) -> str:
    return "Basic " + base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()


def exchange_code(http: httpx.Client, client_id: str, client_secret: str | None, code: str,
                  redirect_uri: str, code_verifier: str | None = None) -> Token:
    data = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri}
    headers = {}
    if client_secret:
        headers["Authorization"] = _basic(client_id, client_secret)
    else:  # PKCE public client
        data["client_id"] = client_id
    if code_verifier:
        data["code_verifier"] = code_verifier
    r = http.post(TOKEN_URL, data=data, headers=headers)
    r.raise_for_status()
    return Token.from_response(r.json())


def refresh(http: httpx.Client, client_id: str, client_secret: str | None, token: Token) -> Token:
    data = {"grant_type": "refresh_token", "refresh_token": token.refresh_token}
    headers = {}
    if client_secret:
        headers["Authorization"] = _basic(client_id, client_secret)
    else:
        data["client_id"] = client_id
    r = http.post(TOKEN_URL, data=data, headers=headers)
    r.raise_for_status()
    return Token.from_response(r.json())


def connections(http: httpx.Client, token: Token) -> list[dict[str, object]]:
    r = http.get(CONNECTIONS_URL, headers={"Authorization": f"Bearer {token.access_token}"})
    r.raise_for_status()
    return list(r.json())
