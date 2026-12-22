"""Connect to Xero and copy its invoices into the SQLite store. PLUMBING. Read-only.

Used by `fernrec xero`. The OAuth step has no callback server: the person signs in, the
browser lands on a localhost page that does not load, and they paste that page's address
back. NOT YET RUN AGAINST XERO: tested only with fake HTTP responses. See
docs/PILOT_CHECKLIST.md.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable
from urllib.parse import parse_qs, urlparse

import httpx

from fernrec.config import Settings
from fernrec.store import Store
from fernrec.xero import auth
from fernrec.xero.client import XeroClient, invoice_to_ledger_item


def code_from_redirect(url: str, expected_state: str) -> str:
    """The authorisation code from the pasted address. A wrong state means the address does
    not belong to the sign-in we started, so it is refused."""
    query = parse_qs(urlparse(url.strip()).query)
    if query.get("state") != [expected_state]:
        raise ValueError("state does not match: start again and paste the newest address")
    if "code" not in query:
        raise ValueError(f"no code in the address: {query.get('error', ['unknown error'])[0]}")
    return query["code"][0]


def get_token(http: httpx.Client, s: Settings, ask: Callable[[str], str]) -> auth.Token:
    """Load and refresh the saved token, or run the sign-in. The new token is always saved,
    because Xero's refresh tokens work only once."""
    if not s.xero_client_id:
        raise SystemExit("XERO_CLIENT_ID is not set in .env")
    if s.xero_token_path.exists():
        token = auth.Token.load(s.xero_token_path)
        if not token.expired():
            return token
        token = auth.refresh(http, s.xero_client_id, s.xero_client_secret, token)
    else:
        state = secrets.token_urlsafe(16)
        verifier, challenge = auth.pkce_pair()
        print("Open this address and sign in:\n")
        print(auth.authorize_url(s.xero_client_id, s.xero_redirect_uri, s.xero_scopes, state, challenge))
        code = code_from_redirect(ask("\nPaste the address the browser ends on: "), state)
        token = auth.exchange_code(http, s.xero_client_id, s.xero_client_secret, code, s.xero_redirect_uri, verifier)
    token.save(s.xero_token_path)
    return token


def pull_invoices(http: httpx.Client, token: auth.Token, store: Store, organisation: str) -> int:
    """Store every authorised or paid invoice and bill of one named organisation.

    The name must be given and match exactly, so that the live books are never read by accident
    when the Demo Company was meant.
    """
    tenants = {str(t.get("tenantName")): str(t["tenantId"]) for t in auth.connections(http, token)}
    if organisation not in tenants:
        raise SystemExit(f"organisation {organisation!r} is not connected; connected: {sorted(tenants)}")
    client = XeroClient(http, token.access_token, tenants[organisation])
    return store.upsert_ledger_items(invoice_to_ledger_item(inv) for inv in client.invoices())
