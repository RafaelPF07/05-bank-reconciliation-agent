"""Bank statement CSV parser. PLUMBING.

UK banks all export slightly different CSVs. Describe each one with a BankCsvFormat
instead of writing a new parser. Presets here are for the synthetic export and a generic
"single signed amount" layout. Add the pilot business's real bank as a preset once you have seen an
export (column names only; never commit the file itself).
"""

from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from fernrec.models import BankLine
from fernrec.money import parse_pence


@dataclass(frozen=True)
class BankCsvFormat:
    date_col: str = "Date"
    date_format: str = "%d/%m/%Y"  # UK day-first. Never let a parser guess.
    description_col: str = "Description"
    # Either a single signed amount column...
    amount_col: str | None = None
    # ...or separate money-out / money-in columns (both positive in the file).
    paid_out_col: str | None = "Paid out"
    paid_in_col: str | None = "Paid in"
    type_col: str | None = "Type"
    counterparty_col: str | None = None
    reference_col: str | None = None
    balance_col: str | None = "Balance"
    id_col: str | None = None  # synthetic exports carry an Id; real ones usually do not
    encoding: str = "utf-8-sig"  # strips the BOM Excel likes to add
    skip_rows: int = 0  # some banks put account details above the header


PRESETS: dict[str, BankCsvFormat] = {
    "synthetic": BankCsvFormat(id_col="Id"),
    "generic_uk": BankCsvFormat(),
    "single_amount": BankCsvFormat(amount_col="Amount", paid_out_col=None, paid_in_col=None,
                                   type_col=None, balance_col=None),
}


@dataclass(frozen=True)
class ParsedBankCsv:
    lines: list[BankLine]
    balances: list[int | None]  # running balance per line if the export has one


def _stable_id(account_id: str, d: date, amount: int, desc: str, occurrence: int) -> str:
    """Deterministic id for exports without one. `occurrence` separates identical rows."""
    h = hashlib.sha1(f"{account_id}|{d.isoformat()}|{amount}|{desc}|{occurrence}".encode()).hexdigest()
    return f"{account_id}-{h[:12]}"


def parse_bank_csv(path: Path, fmt: BankCsvFormat, account_id: str) -> ParsedBankCsv:
    with path.open("r", encoding=fmt.encoding, newline="") as f:
        for _ in range(fmt.skip_rows):
            next(f)
        rows = list(csv.DictReader(f))
    return parse_bank_rows(rows, fmt, account_id)


def parse_bank_rows(rows: list[dict[str, str]], fmt: BankCsvFormat, account_id: str) -> ParsedBankCsv:
    lines: list[BankLine] = []
    balances: list[int | None] = []
    seen: dict[tuple[date, int, str], int] = {}
    for n, row in enumerate(rows, start=1 + fmt.skip_rows):
        raw_date = (row.get(fmt.date_col) or "").strip()
        if not raw_date:
            continue  # blank trailer lines
        try:
            d = datetime.strptime(raw_date, fmt.date_format).date()
        except ValueError as exc:
            raise ValueError(f"row {n}: bad date {raw_date!r} for format {fmt.date_format}") from exc
        amount = _amount(row, fmt, n)
        desc = " ".join((row.get(fmt.description_col) or "").split())
        key = (d, amount, desc)
        occ = seen.get(key, 0)
        seen[key] = occ + 1
        if fmt.id_col and row.get(fmt.id_col):
            line_id = row[fmt.id_col].strip()
        else:
            line_id = _stable_id(account_id, d, amount, desc, occ)
        lines.append(BankLine(
            id=line_id, account_id=account_id, date=d, amount_pence=amount, description=desc,
            counterparty=(row.get(fmt.counterparty_col) or "").strip() if fmt.counterparty_col else "",
            reference=(row.get(fmt.reference_col) or "").strip() if fmt.reference_col else "",
            tx_type=(row.get(fmt.type_col) or "").strip() if fmt.type_col else "",
            source="csv"))
        bal_raw = (row.get(fmt.balance_col) or "").strip() if fmt.balance_col else ""
        balances.append(parse_pence(bal_raw) if bal_raw else None)
    return ParsedBankCsv(lines, balances)


def _amount(row: dict[str, str], fmt: BankCsvFormat, n: int) -> int:
    if fmt.amount_col:
        raw = (row.get(fmt.amount_col) or "").strip()
        if not raw:
            raise ValueError(f"row {n}: empty amount")
        return parse_pence(raw)
    out_raw = (row.get(fmt.paid_out_col or "") or "").strip()
    in_raw = (row.get(fmt.paid_in_col or "") or "").strip()
    if out_raw and in_raw:
        raise ValueError(f"row {n}: both paid in and paid out set")
    if out_raw:
        return -abs(parse_pence(out_raw))
    if in_raw:
        return abs(parse_pence(in_raw))
    raise ValueError(f"row {n}: no amount")


def balance_breaks(parsed: ParsedBankCsv, opening_balance_pence: int | None = None) -> list[int]:
    """Indices where running balance does not follow from the previous line.

    A break means a missing or duplicated line in the export, which will poison every
    metric downstream. Check this before matching. Lines may run oldest first or newest first:
    both directions are checked and the one with fewer breaks is taken to be the statement's.
    """
    breaks = _breaks_oldest_first(parsed, opening_balance_pence)
    if breaks:
        turned = ParsedBankCsv(parsed.lines[::-1], parsed.balances[::-1])
        backwards = _breaks_oldest_first(turned, opening_balance_pence)
        if len(backwards) < len(breaks):
            return sorted(len(parsed.lines) - 1 - i for i in backwards)
    return breaks


def _breaks_oldest_first(parsed: ParsedBankCsv, opening_balance_pence: int | None) -> list[int]:
    breaks: list[int] = []
    prev = opening_balance_pence
    for i, (line, bal) in enumerate(zip(parsed.lines, parsed.balances, strict=True)):
        if bal is None:
            prev = None
            continue
        if prev is not None and prev + line.amount_pence != bal:
            breaks.append(i)
        prev = bal
    return breaks
