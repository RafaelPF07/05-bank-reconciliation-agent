"""Xero auth + client tests with httpx.MockTransport. Payloads are synthetic, not captured."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from fernrec.models import LedgerKind
from fernrec.xero import auth, client


def test_authorize_url_has_required_params() -> None:
    _, challenge = auth.pkce_pair()
    url = auth.authorize_url("cid", "http://localhost:8765/callback", "openid offline_access", "st", challenge)
    q = parse_qs(urlparse(url).query)
    assert url.startswith(auth.AUTHORIZE_URL)
    assert q["response_type"] == ["code"] and q["client_id"] == ["cid"] and q["state"] == ["st"]
    assert q["code_challenge_method"] == ["S256"]


def test_pkce_challenge_is_s256_of_verifier() -> None:
    import base64
    import hashlib

    v, c = auth.pkce_pair()
    assert 43 <= len(v) <= 128
    assert c == base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()


def test_exchange_and_save_token(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        assert str(req.url) == auth.TOKEN_URL
        assert req.headers["Authorization"].startswith("Basic ")
        assert b"grant_type=authorization_code" in req.content
        return httpx.Response(200, json={"access_token": "a", "refresh_token": "r", "expires_in": 1800})

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        tok = auth.exchange_code(http, "cid", "secret", "code", "http://localhost/cb")
    assert not tok.expired()
    tok.save(tmp_path / "t.json")
    assert auth.Token.load(tmp_path / "t.json") == tok


def test_parse_xero_dates() -> None:
    assert client.parse_xero_date("/Date(1767225600000+0000)/") == date(2026, 1, 1)
    assert client.parse_xero_date("2026-03-02T00:00:00") == date(2026, 3, 2)


def test_invoice_mapping() -> None:
    inv = {"InvoiceID": "abc", "Type": "ACCPAY", "Contact": {"Name": "Demo Supplier"},
           "InvoiceNumber": "SI-1", "Reference": "", "DateString": "2026-05-01T00:00:00",
           "DueDateString": "2026-05-31T00:00:00", "SubTotal": 100.0, "TotalTax": 20.0,
           "Total": 120.0, "AmountDue": 120.0, "CurrencyCode": "GBP"}
    item = client.invoice_to_ledger_item(inv)
    assert item.kind == LedgerKind.BILL and item.gross_pence == 12000 and item.vat_pence == 2000
    assert item.due_date == date(2026, 5, 31) and item.external_id == "abc"


def test_retries_on_429(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        assert req.headers["Xero-tenant-id"] == "t1"
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        if req.url.params.get("page") == "1":
            return httpx.Response(200, json={"Invoices": [{"InvoiceID": "x"}]})
        return httpx.Response(200, json={"Invoices": []})

    monkeypatch.setattr(client.time, "sleep", lambda s: None)
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        rows = list(client.XeroClient(http, "tok", "t1").invoices())
    assert rows == [{"InvoiceID": "x"}]
