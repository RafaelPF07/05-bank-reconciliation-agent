"""QIF (Quicken Interchange Format) bank parser. PLUMBING.

QIF is a line-based format: each record is a set of lines starting with a one-letter
code, ended by "^". Codes used here: D date, T amount, P payee, M memo, N number/type.
QIF dates are ambiguous (UK banks write day-first). Pass the format explicitly.
QIF has no transaction id, so ids are derived from content plus an occurrence counter.
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path

from fernrec.models import BankLine
from fernrec.money import parse_pence


def parse_qif(path: Path, account_id: str, date_format: str = "%d/%m/%Y") -> list[BankLine]:
    return parse_qif_text(path.read_text(encoding="utf-8-sig"), account_id, date_format)


def parse_qif_text(text: str, account_id: str, date_format: str = "%d/%m/%Y") -> list[BankLine]:
    lines: list[BankLine] = []
    rec: dict[str, str] = {}
    seen: dict[str, int] = {}
    for raw in text.splitlines():
        raw = raw.rstrip()
        if not raw or raw.startswith("!"):
            continue
        if raw == "^":
            if rec:
                lines.append(_record(rec, account_id, date_format, seen))
            rec = {}
            continue
        code, value = raw[0], raw[1:]
        rec[code] = value
    if rec:
        lines.append(_record(rec, account_id, date_format, seen))
    return lines


def _record(rec: dict[str, str], account_id: str, date_format: str, seen: dict[str, int]) -> BankLine:
    if "D" not in rec or "T" not in rec:
        raise ValueError(f"QIF record missing date or amount: {rec}")
    d = datetime.strptime(rec["D"].strip().replace("'", "/"), date_format).date()
    amount = parse_pence(rec["T"])
    desc = " ".join(p for p in (rec.get("P", ""), rec.get("M", "")) if p)
    desc = " ".join(desc.split())
    key = f"{d}|{amount}|{desc}"
    occ = seen.get(key, 0)
    seen[key] = occ + 1
    h = hashlib.sha1(f"{account_id}|{key}|{occ}".encode()).hexdigest()[:12]
    return BankLine(id=f"{account_id}-{h}", account_id=account_id, date=d, amount_pence=amount,
                    description=desc, tx_type=rec.get("N", "").strip(), source="qif")
