"""Text normalisation for payee names and references. CORE (Rafael writes).

Bank lines say "MERIDIAN GROUNDWO MGW-00123"; the ledger says "Meridian Groundworks Ltd",
invoice "MGW-00123". Everything downstream compares normalised forms, so mistakes here
show up as missed matches everywhere.
"""

from __future__ import annotations


def normalise_name(name: str) -> str:
    """Canonical form of a company or person name for similarity scoring.

    Expected behaviour (tests in tests/core/test_normalise.py):
    - upper-case, collapse whitespace, strip punctuation except '&'
    - drop legal suffixes as whole words: LTD, LIMITED, LLP, PLC, LDA, CO, & CO
    - expand or drop noise words banks add: "CLIENT A/C", "CLI", "DD", "FP"
    - "Marrow & Teague Solicitors" and "MARROW & TEAGUE CLI" should end up close

    Hints: a small ordered list of regex substitutions is enough. Decide whether "AND"
    and "&" are the same token. Write the test cases first from the synthetic vocab.
    """
    raise NotImplementedError("Rafael: normalise a payee name (see docstring for rules)")


def normalise_reference(ref: str) -> str:
    """Canonical form of an invoice number / payment reference.

    - upper-case, remove spaces, '-', '/', '.'
    - strip common prefixes that humans add: "INV", "INVOICE", "REF"
    - strip leading zeros from the numeric tail: "MGW-00123" -> "MGW123"

    Ask yourself: should "INV-0012" and "12" be equal? What false matches does that create
    across suppliers? (That is why reference equality should be checked per contact.)
    """
    raise NotImplementedError("Rafael: normalise a reference string")


def extract_reference_tokens(description: str) -> set[str]:
    """Pull candidate reference tokens out of a free-text bank description.

    "CORRAN ELECTRICAL CES4471" -> {"CES4471", ...}
    Tokens should be normalised with normalise_reference. Keep tokens that contain at
    least one digit; pure words are payee name, not reference.
    """
    raise NotImplementedError("Rafael: extract reference-like tokens from bank text")
