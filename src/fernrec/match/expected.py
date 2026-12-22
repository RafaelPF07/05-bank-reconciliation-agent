"""Expected cash for a ledger item. CORE.

The bank never shows the invoice total for a CIS subcontractor. It shows

    cash = gross - CIS deduction - retention

    gross          = net + VAT  (VAT is 0 under the domestic reverse charge)
    CIS deduction  = cis_rate x (net - materials)      -- never on VAT, never on materials
    retention      = retention_rate x net              -- held back, paid later

The tests compare these numbers with the synthetic generator's separate oracle. This module
must not import or copy it: two independent versions agreeing is the point.
"""

from __future__ import annotations

import logging

from fernrec.models import LedgerItem
from fernrec.money import pct_of

log = logging.getLogger(__name__)


def cis_deduction_pence(item: LedgerItem) -> int:
    """CIS deducted from a payment for this item, in pence (>= 0).

    Materials above net is bad data. The base is clamped to 0 with a warning instead of
    raising, so one bad bill cannot stop a whole reconciliation run (DECISIONS.md D-006).
    """
    if not item.cis_rate_bp:  # None = not a CIS payment, 0 = gross payment status
        return 0
    labour = item.net_pence - item.cis_materials_pence
    if labour < 0:
        log.warning("ledger item %s: materials exceed net, CIS base clamped to 0", item.id)
        return 0
    return pct_of(labour, item.cis_rate_bp)


def retention_pence(item: LedgerItem) -> int:
    """Retention withheld from the first payment (>= 0). rate x net."""
    return pct_of(item.net_pence, item.retention_rate_bp)


def expected_cash_pence(item: LedgerItem, *, include_retention: bool = True) -> int:
    """Positive pence expected to move through the bank for the first payment.

    Sign is handled by the caller using item.direction. For non-GBP items this is the GBP
    gross (the FX difference is a tolerance problem for the matcher, not this function).
    """
    cash = item.gross_pence - cis_deduction_pence(item)
    return cash - retention_pence(item) if include_retention else cash


def expected_amounts(item: LedgerItem) -> list[tuple[str, int]]:
    """All plausible cash amounts for this item, labelled, most likely first, no repeats.

    A plain supplier bill has one amount. A CIS bill with retention has four: the usual first
    payment, the payment if no retention was held, the full gross (deduction forgotten), and
    the later retention release. Nothing above the outstanding balance is plausible, so a bill
    whose cash part is already settled (outstanding = retention) offers only the release.
    """
    cash = expected_cash_pence(item)
    options = [
        ("gross" if cash == item.gross_pence else "cash_after_cis_and_retention", cash),
        ("cash_after_cis", expected_cash_pence(item, include_retention=False)),
        ("gross", item.gross_pence),
        ("retention_only", retention_pence(item)),
        ("outstanding", item.outstanding_pence),
    ]
    seen: set[int] = set()
    out: list[tuple[str, int]] = []
    for label, pence in options:
        if 0 < pence <= item.outstanding_pence and pence not in seen:
            seen.add(pence)
            out.append((label, pence))
    return out


def only_retention_left(item: LedgerItem) -> bool:
    """True if what is still owed is no more than the retention, so the cash part is settled."""
    return 0 < item.outstanding_pence <= retention_pence(item)


def balance_in_doubt(item: LedgerItem) -> bool:
    """True if less than the full retention is owed: some of it seems to be settled already.

    Half may have been released, or the balance may be wrong. We cannot tell which, so a
    payment of such an item is never matched automatically (DECISIONS.md D-020).
    """
    return only_retention_left(item) and item.outstanding_pence < retention_pence(item)
