"""OFX statement parser, built on ofxtools. PLUMBING.

Why ofxtools: it is maintained (1.1.x released 2026) and validates against the OFX spec.
ofxparse has had no release since 2021. Docs: https://ofxtools.readthedocs.io/
Some banks' "OFX" downloads are not spec-valid. If ofxtools rejects a real file, fix it
in a pre-processing step here, not by loosening the matcher.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ofxtools.Parser import OFXTree

from fernrec.models import BankLine
from fernrec.money import parse_pence

_TYPE_MAP = {"DEBIT": "FPO", "CREDIT": "FPI", "DIRECTDEBIT": "DD", "SRVCHG": "CHG",
             "FEE": "CHG", "XFER": "TFR"}


def parse_ofx(path: Path, account_id: str) -> list[BankLine]:
    parser = OFXTree()
    with path.open("rb") as f:
        parser.parse(f)
    ofx: Any = parser.convert()
    lines: list[BankLine] = []
    for stmt in ofx.statements:
        currency = getattr(stmt, "curdef", "GBP") or "GBP"
        for tx in stmt.transactions:
            name = getattr(tx, "name", None) or ""
            memo = getattr(tx, "memo", None) or ""
            # Prefer memo when it contains the name (our writer puts the full text there).
            description = memo if memo and memo.startswith(name) else " ".join(p for p in (name, memo) if p)
            lines.append(BankLine(
                id=str(tx.fitid),
                account_id=account_id,
                date=tx.dtposted.date(),
                amount_pence=parse_pence(tx.trnamt),
                description=" ".join(description.split()),
                tx_type=_TYPE_MAP.get(str(tx.trntype), str(tx.trntype)),
                currency=str(currency),
                source="ofx",
                external_id=str(tx.fitid),
            ))
    return lines
