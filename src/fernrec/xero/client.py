"""Read-only Xero Accounting API calls and mapping to fernrec models. PLUMBING.

Base URL: https://api.xero.com/api.xro/2.0/   Header on every call: Xero-tenant-id.
Rate limits per tenant (Xero docs, Oct 2026): 5 concurrent, 60 calls/minute,
5,000 calls/day; 10,000/minute app-wide. A 429 carries Retry-After (seconds). Remaining
budget is in X-MinLimit-Remaining / X-DayLimit-Remaining headers.

Important limit of the API: Xero does not let integrations reconcile bank statement
lines; reconciliation is done in the Xero web UI. fernrec therefore only READS from
Xero and produces a list a human applies. Do not add write calls without a decision
record in docs/DECISIONS.md.

Field names below follow Xero's Invoice JSON (Type ACCREC/ACCPAY, Contact.Name, Date,
DueDate, SubTotal, TotalTax, Total, AmountDue, CurrencyCode, InvoiceNumber, Reference).
Check them against a real Demo Company response before relying on them; the mapping has a
test using a synthetic payload, not a captured one.
"""

from __future__ import annotations

import re
import time
from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Any

import httpx

from fernrec.models import LedgerItem, LedgerKind, VatTreatment
from fernrec.money import parse_pence

API_BASE = "https://api.xero.com/api.xro/2.0"

_MS_DATE = re.compile(r"/Date\((-?\d+)([+-]\d{4})?\)/")


def parse_xero_date(value: str) -> date:
    """Xero returns dates either as ISO strings or as '/Date(1518685950940+0000)/'."""
    m = _MS_DATE.fullmatch(value.strip())
    if m:
        return datetime.fromtimestamp(int(m.group(1)) / 1000, tz=UTC).date()
    return date.fromisoformat(value[:10])


class XeroClient:
    def __init__(self, http: httpx.Client, access_token: str, tenant_id: str,
                 max_retries: int = 3) -> None:
        self.http = http
        self.tenant_id = tenant_id
        self.headers = {"Authorization": f"Bearer {access_token}", "Xero-tenant-id": tenant_id,
                        "Accept": "application/json"}
        self.max_retries = max_retries

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        for attempt in range(self.max_retries + 1):
            r = self.http.get(f"{API_BASE}/{path}", params=params, headers=self.headers)
            if r.status_code == 429 and attempt < self.max_retries:
                time.sleep(float(r.headers.get("Retry-After", "5")))
                continue
            r.raise_for_status()
            return dict(r.json())
        raise RuntimeError("unreachable")

    def invoices(self, statuses: str = "AUTHORISED,PAID", page_limit: int = 50) -> Iterator[dict[str, Any]]:
        """Yield raw invoice dicts (sales and bills). Paged; stops on an empty page."""
        for page in range(1, page_limit + 1):
            data = self._get("Invoices", {"page": page, "Statuses": statuses})
            rows = data.get("Invoices", [])
            if not rows:
                return
            yield from rows

    def bank_transactions(self, page_limit: int = 50) -> Iterator[dict[str, Any]]:
        """Yield raw BankTransactions (spend/receive money recorded in Xero, not the bank
        statement lines themselves)."""
        for page in range(1, page_limit + 1):
            rows = self._get("BankTransactions", {"page": page}).get("BankTransactions", [])
            if not rows:
                return
            yield from rows


def invoice_to_ledger_item(inv: dict[str, Any]) -> LedgerItem:
    kind = {"ACCREC": LedgerKind.SALES_INVOICE, "ACCPAY": LedgerKind.BILL}[inv["Type"]]
    net = parse_pence(str(inv.get("SubTotal", "0")))
    vat = parse_pence(str(inv.get("TotalTax", "0")))
    gross = parse_pence(str(inv.get("Total", "0")))
    currency = inv.get("CurrencyCode", "GBP")
    rate = float(inv.get("CurrencyRate", 1) or 1)
    foreign = None
    if currency != "GBP":
        # Xero amounts are in invoice currency; CurrencyRate converts base -> invoice currency.
        # Confirm this direction against the Demo Company before trusting FX matches.
        foreign = gross
        net, vat, gross = round(net / rate), round(vat / rate), round(gross / rate)
        net = gross - vat
    issue = parse_xero_date(inv.get("DateString") or inv["Date"])
    due_raw = inv.get("DueDateString") or inv.get("DueDate")
    # A bill already marked paid has AmountDue 0. We still want the bank line that paid it, so
    # treat it as fully open: 0 would tell the matcher that no payment is plausible.
    due = parse_pence(str(inv["AmountDue"])) if "AmountDue" in inv and currency == "GBP" else 0
    return LedgerItem(
        id=f"X-{inv['InvoiceID']}", kind=kind, contact_name=inv.get("Contact", {}).get("Name", ""),
        number=inv.get("InvoiceNumber", "") or "", reference=inv.get("Reference", "") or "",
        issue_date=issue, due_date=parse_xero_date(due_raw) if due_raw else issue,
        net_pence=net, vat_pence=vat, gross_pence=gross,
        vat_treatment=VatTreatment.STANDARD if vat else VatTreatment.NO_VAT,
        currency=currency, foreign_gross_minor=foreign,
        amount_due_pence=due or None,
        external_id=inv["InvoiceID"])
