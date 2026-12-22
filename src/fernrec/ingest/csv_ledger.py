"""Ledger CSV (invoices, bills, credit notes, tax liabilities). PLUMBING.

This is fernrec's own column layout, used by the synthetic generator and as the target
when converting a real accounting export. Real Xero CSV exports use different columns:
write a small mapping function for those rather than changing this layout.
Dates are ISO (YYYY-MM-DD). Money columns are pounds with two decimals.
"""

from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

from fernrec.models import LedgerItem, LedgerKind, VatTreatment
from fernrec.money import parse_pence

LEDGER_COLUMNS = [
    "LedgerId", "Kind", "ContactName", "Number", "Reference", "IssueDate", "DueDate",
    "Currency", "ForeignGross", "Net", "VAT", "Gross", "VATTreatment", "CISRate",
    "CISMaterials", "RetentionRate", "AmountDue", "Site", "ExternalId",
]


def _money(p: int | None) -> str:
    if p is None:
        return ""
    sign = "-" if p < 0 else ""
    p = abs(p)
    return f"{sign}{p // 100}.{p % 100:02d}"


def _bp_to_pct(bp: int | None) -> str:
    return "" if bp is None else f"{bp / 100:g}"


def _pct_to_bp(s: str) -> int | None:
    s = s.strip().rstrip("%")
    if not s:
        return None
    return int((Decimal(s) * 100).to_integral_value())


def ledger_item_to_row(item: LedgerItem) -> dict[str, str]:
    return {
        "LedgerId": item.id,
        "Kind": item.kind.value,
        "ContactName": item.contact_name,
        "Number": item.number,
        "Reference": item.reference,
        "IssueDate": item.issue_date.isoformat(),
        "DueDate": item.due_date.isoformat(),
        "Currency": item.currency,
        "ForeignGross": _money(item.foreign_gross_minor),
        "Net": _money(item.net_pence),
        "VAT": _money(item.vat_pence),
        "Gross": _money(item.gross_pence),
        "VATTreatment": item.vat_treatment.value,
        "CISRate": _bp_to_pct(item.cis_rate_bp),
        "CISMaterials": _money(item.cis_materials_pence),
        "RetentionRate": _bp_to_pct(item.retention_rate_bp),
        "AmountDue": _money(item.amount_due_pence),
        "Site": item.site,
        "ExternalId": item.external_id,
    }


def row_to_ledger_item(row: dict[str, str]) -> LedgerItem:
    def opt_money(key: str) -> int | None:
        v = (row.get(key) or "").strip()
        return parse_pence(v) if v else None

    net = parse_pence(row["Net"])
    vat = parse_pence(row["VAT"]) if row.get("VAT", "").strip() else 0
    gross = parse_pence(row["Gross"]) if row.get("Gross", "").strip() else net + vat
    if gross != net + vat:
        raise ValueError(f"{row.get('LedgerId')}: gross {gross} != net {net} + vat {vat}")
    return LedgerItem(
        id=row["LedgerId"].strip(),
        kind=LedgerKind(row["Kind"].strip()),
        contact_name=row["ContactName"].strip(),
        number=row["Number"].strip(),
        reference=(row.get("Reference") or "").strip(),
        issue_date=date.fromisoformat(row["IssueDate"].strip()),
        due_date=date.fromisoformat(row["DueDate"].strip()),
        currency=(row.get("Currency") or "GBP").strip() or "GBP",
        foreign_gross_minor=opt_money("ForeignGross"),
        net_pence=net,
        vat_pence=vat,
        gross_pence=gross,
        vat_treatment=VatTreatment((row.get("VATTreatment") or "standard").strip()),
        cis_rate_bp=_pct_to_bp(row.get("CISRate") or ""),
        cis_materials_pence=opt_money("CISMaterials") or 0,
        retention_rate_bp=_pct_to_bp(row.get("RetentionRate") or "") or 0,
        amount_due_pence=opt_money("AmountDue"),
        site=(row.get("Site") or "").strip(),
        external_id=(row.get("ExternalId") or "").strip(),
    )


def parse_ledger_csv(path: Path) -> list[LedgerItem]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = {"LedgerId", "Kind", "ContactName", "Number", "IssueDate", "DueDate", "Net"} - set(
            reader.fieldnames or [])
        if missing:
            raise ValueError(f"ledger CSV missing columns: {sorted(missing)}")
        return [row_to_ledger_item(r) for r in reader if (r.get("LedgerId") or "").strip()]
