from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from fernrec.config import Settings, load_settings
from fernrec.match.expected import expected_amounts
from fernrec.store import Store
from fernrec.xero.client import invoice_to_ledger_item
from fernrec.xero.pull import code_from_redirect, get_token, pull_invoices

INVOICE = {"Type": "ACCPAY", "InvoiceID": "i-1", "InvoiceNumber": "SI-1", "Contact": {"Name": "Harrow Timber"},
           "DateString": "2026-05-01T00:00:00", "DueDateString": "2026-05-31T00:00:00", "SubTotal": "100.00",
           "TotalTax": "20.00", "Total": "120.00", "AmountDue": "0.00", "CurrencyCode": "GBP"}


def _handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/connect/token":
        return httpx.Response(200, json={"access_token": "a", "refresh_token": "r2", "expires_in": 1800})
    if request.url.path == "/connections":
        return httpx.Response(200, json=[{"tenantId": "t-1", "tenantName": "Demo Company (UK)"}])
    assert request.method == "GET" and request.headers["Xero-tenant-id"] == "t-1"
    return httpx.Response(200, json={"Invoices": [INVOICE] if request.url.params["page"] == "1" else []})


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return replace(load_settings(tmp_path / "none.env"), xero_client_id="cid", xero_client_secret="dummy",
                   xero_token_path=tmp_path / "token.json")


def test_sign_in_then_pull(settings: Settings, capsys: pytest.CaptureFixture[str],
                           open_store: Callable[..., Store]) -> None:
    def person(prompt: str) -> str:
        shown = next(line for line in capsys.readouterr().out.splitlines() if line.startswith("https://login"))
        state = parse_qs(urlparse(shown).query)["state"][0]
        return f"http://localhost:8765/callback?code=abc&state={state}"

    store = open_store()
    with httpx.Client(transport=httpx.MockTransport(_handler)) as http:
        token = get_token(http, settings, person)
        assert settings.xero_token_path.exists()
        assert pull_invoices(http, token, store, "Demo Company (UK)") == 1
        with pytest.raises(SystemExit, match="not connected"):
            pull_invoices(http, token, store, "Some Live Company Ltd")
    assert store.ledger_items()[0].gross_pence == 12_000


def test_expired_token_is_refreshed_and_saved(settings: Settings) -> None:
    settings.xero_token_path.write_text('{"access_token": "old", "refresh_token": "r1", "expires_at": 0}')
    with httpx.Client(transport=httpx.MockTransport(_handler)) as http:
        assert get_token(http, settings, lambda _: "").refresh_token == "r2"
    assert '"r2"' in settings.xero_token_path.read_text()


def test_redirect_address_is_checked() -> None:
    assert code_from_redirect("http://localhost/cb?code=x&state=s", "s") == "x"
    with pytest.raises(ValueError, match="state"):
        code_from_redirect("http://localhost/cb?code=x&state=other", "s")
    with pytest.raises(ValueError, match="access_denied"):
        code_from_redirect("http://localhost/cb?error=access_denied&state=s", "s")


def test_paid_bill_can_still_be_matched() -> None:
    """Xero reports AmountDue 0 on a paid bill; the matcher must still look for its payment."""
    assert expected_amounts(invoice_to_ledger_item(INVOICE)) == [("gross", 12_000)]
    part = invoice_to_ledger_item({**INVOICE, "AmountDue": "50.00"})
    assert part.amount_due_pence == 5_000
