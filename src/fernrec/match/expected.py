"""Expected cash for a ledger item. CORE (Rafael writes).

The bank never shows the invoice total for a CIS subcontractor. It shows

    cash = gross - CIS deduction - retention

    gross          = net + VAT  (VAT is 0 under the domestic reverse charge)
    CIS deduction  = cis_rate x (net - materials)      -- never on VAT, never on materials
    retention      = retention_rate x net              -- held back, paid later

Write this without opening fernrec/synth/generator.py. The tests compare your numbers
with the generator's private oracle on hundreds of items.
"""

from __future__ import annotations

from fernrec.models import LedgerItem


def cis_deduction_pence(item: LedgerItem) -> int:
    """CIS deducted from a payment for this item, in pence (>= 0).

    None or 0 cis_rate_bp means no deduction. Use fernrec.money.pct_of for rounding.
    Edge case to think about: what if materials > net (bad data)? Raise or clamp? Decide,
    write it in docs/DECISIONS.md, and test it.
    """
    raise NotImplementedError("Rafael: CIS = rate x (net - materials)")


def retention_pence(item: LedgerItem) -> int:
    """Retention withheld from the first payment (>= 0). rate x net."""
    raise NotImplementedError("Rafael: retention = retention_rate x net")


def expected_cash_pence(item: LedgerItem, *, include_retention: bool = True) -> int:
    """Positive pence expected to move through the bank for the first payment.

    Sign is handled by the caller using item.direction. For non-GBP items return the GBP
    gross (the FX difference is a tolerance problem for the matcher, not this function).
    """
    raise NotImplementedError("Rafael: gross - CIS - (retention if include_retention)")


def expected_amounts(item: LedgerItem) -> list[tuple[str, int]]:
    """All plausible cash amounts for this item, labelled, most likely first.

    e.g. [("cash_after_cis_and_retention", ...), ("gross", ...), ("retention_only", ...)]
    The matcher tries each. This is where you encode domain knowledge such as "a
    retention release pays exactly the retention amount".
    """
    raise NotImplementedError("Rafael: list (label, pence) pairs the bank might show")
