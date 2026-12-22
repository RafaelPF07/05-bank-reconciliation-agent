"""Text normalisation for payee names and references. CORE.

Bank lines say "MERIDIAN GROUNDWO MGW-00123"; the ledger says "Meridian Groundworks Ltd",
invoice "MGW-00123". Everything downstream compares normalised forms, so mistakes here
show up as missed matches everywhere.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from itertools import pairwise

from fernrec.models import BankLine, LedgerItem

# Whole words that say what kind of company it is, not which one. LD is LTD/LDA cut short.
_LEGAL_WORDS = {"LTD", "LIMITED", "LLP", "PLC", "LDA", "LD", "CO", "COMPANY"}
# Whole words banks and solicitors add. The CLI... forms are "CLIENT" cut at 18-20 characters.
_NOISE_WORDS = {"CLI", "CLIE", "CLIEN", "CLIENT", "CLIENTS", "AC", "ACC", "DD", "FP", "FPO", "FPI", "BGC", "SO"}

_REF_PREFIX = re.compile(r"^(?:INVOICE|INV|REF)(?:[\s\-/.:#]+|(?=\d))(?:NO[\s\-/.:#]+)?")
_NUMERIC_TAIL_ZEROS = re.compile(r"(?<!\d)0+(?=\d+$)")


def _ascii_upper(text: str) -> str:
    """Upper-case and drop accents, because banks strip them ("São" arrives as "SAO")."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).upper()


@lru_cache(maxsize=20_000)
def normalise_name(name: str) -> str:
    """Canonical form of a company or person name for similarity scoring.

    Upper-case, no accents, no punctuation except '&', single spaces, "AND" written as "&",
    legal suffixes and bank noise words dropped as whole words. If dropping them would leave
    nothing (a company really called "Client Co Ltd"), the undropped words are kept.
    """
    text = _ascii_upper(name)
    text = re.sub(r"\bA/C\b", " ", text)  # before punctuation goes, or it becomes "A C"
    text = re.sub(r"['’.]", "", text)  # O'NEILL -> ONEILL, L.T.D. -> LTD
    text = re.sub(r"[^A-Z0-9&]+", " ", text.replace("&", " & "))
    words = ["&" if w == "AND" else w for w in text.split()]
    kept = [w for w in words if w not in _LEGAL_WORDS and w not in _NOISE_WORDS]
    while kept and kept[-1] == "&":  # "SMITH & CO" has just become "SMITH &"
        kept.pop()
    return " ".join(kept or words)


@lru_cache(maxsize=20_000)
def normalise_reference(ref: str) -> str:
    """Canonical form of an invoice number / payment reference: "MGW-00123" -> "MGW123".

    Upper-case, human prefixes (INV, INVOICE, REF) removed, separators removed, leading zeros
    stripped from the numeric tail. "INV-0012" and "12" therefore become equal, which would be
    a false match across suppliers: callers must only compare references within one contact, or
    together with an exact amount.
    """
    text = _REF_PREFIX.sub("", _ascii_upper(ref).strip())
    return _NUMERIC_TAIL_ZEROS.sub("", re.sub(r"[^A-Z0-9]", "", text))


@lru_cache(maxsize=20_000)
def _reference_tokens(description: str) -> frozenset[str]:
    words = _ascii_upper(description).split()
    tokens = {normalise_reference(w) for w in words if any(ch.isdigit() for ch in w)}
    # Some suppliers number invoices with a space ("FT 2026/14"), so a short word followed by
    # a number is also tried as one reference.
    for left, right in pairwise(words):
        if left.isalpha() and len(left) <= 4 and right[0].isdigit():
            tokens.add(normalise_reference(f"{left} {right}"))
    return frozenset(t for t in tokens if any(ch.isdigit() for ch in t))


def extract_reference_tokens(description: str) -> set[str]:
    """Reference-like tokens in a free-text bank description, normalised.

    "CORRAN ELECTRICAL CES4471" -> {"CES4471"}. Only tokens with a digit are kept: pure words
    are payee name, not reference.
    """
    return set(_reference_tokens(description))


def bank_text(line: BankLine) -> str:
    """Everything the bank wrote about a line. Some exports split payee and reference out."""
    return " ".join(part for part in (line.description, line.counterparty, line.reference) if part)


@lru_cache(maxsize=20_000)
def _item_references(number: str, reference: str) -> frozenset[str]:
    refs = {normalise_reference(number)} | _reference_tokens(reference)
    return frozenset(r for r in refs if any(ch.isdigit() for ch in r))


def item_references(item: LedgerItem) -> frozenset[str]:
    """Normalised references that identify a ledger item: its number, and any token with a
    digit in its reference field ("PLOT WREN-01/3" gives "WREN013"; "APPLICATION" gives none)."""
    return _item_references(item.number, item.reference)
