"""Write a SynthDataset to disk in the same formats the ingest parsers read. PLUMBING.

Files written to out_dir:
  bank.csv      generic UK bank export (Date, Type, Description, Paid out, Paid in, Balance)
                plus an Id column so ground truth lines up
  bank.ofx      the same lines as OFX 2.2 XML
  bank.qif      the same lines as QIF (!Type:Bank)
  ledger.csv    fernrec ledger CSV (see fernrec.ingest.csv_ledger.LEDGER_COLUMNS)
  truth.csv     bank_id, ledger_id, scenario, unmatched_reason
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from fernrec.ingest.csv_ledger import LEDGER_COLUMNS, ledger_item_to_row
from fernrec.models import BankLine
from fernrec.synth.generator import SynthDataset, running_balances

BANK_CSV_HEADER = ["Id", "Date", "Type", "Description", "Paid out", "Paid in", "Balance"]


def _money(p: int) -> str:
    sign = "-" if p < 0 else ""
    p = abs(p)
    return f"{sign}{p // 100}.{p % 100:02d}"


def write_bank_csv(ds: SynthDataset, path: Path, include_id: bool = True) -> None:
    header = BANK_CSV_HEADER if include_id else BANK_CSV_HEADER[1:]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        for line, bal in zip(ds.bank_lines, running_balances(ds), strict=True):
            out = _money(-line.amount_pence) if line.amount_pence < 0 else ""
            inn = _money(line.amount_pence) if line.amount_pence > 0 else ""
            row = [line.date.strftime("%d/%m/%Y"), line.tx_type, line.description, out, inn, _money(bal)]
            w.writerow(([line.id] if include_id else []) + row)


def write_ledger_csv(ds: SynthDataset, path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LEDGER_COLUMNS)
        w.writeheader()
        for item in ds.ledger_items:
            w.writerow(ledger_item_to_row(item))


def write_truth_csv(ds: SynthDataset, path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["bank_id", "ledger_id", "scenario", "unmatched_reason"])
        for bid, lid in sorted(ds.truth.links):
            w.writerow([bid, lid, ds.truth.scenario.get(bid, ""), ""])
        for bid, reason in sorted(ds.truth.expected_unmatched.items()):
            w.writerow([bid, "", ds.truth.scenario.get(bid, ""), reason])


_OFX_TRNTYPE = {"FPO": "DEBIT", "FPI": "CREDIT", "BGC": "CREDIT", "CHAPS": "CREDIT",
                "DD": "DIRECTDEBIT", "CHG": "SRVCHG", "TFR": "XFER"}


def _ofx_dt(d: date) -> str:
    return d.strftime("%Y%m%d") + "120000"


def bank_lines_to_ofx(lines: list[BankLine], closing_balance_pence: int, currency: str = "GBP") -> str:
    """Render OFX 2.2 XML. Account numbers are zeros on purpose: never put real ones here."""
    start = min(line.date for line in lines)
    end = max(line.date for line in lines)
    trns = []
    for line in lines:
        trntype = _OFX_TRNTYPE.get(line.tx_type, "CREDIT" if line.amount_pence > 0 else "DEBIT")
        trns.append(
            "<STMTTRN>"
            f"<TRNTYPE>{trntype}</TRNTYPE>"
            f"<DTPOSTED>{_ofx_dt(line.date)}</DTPOSTED>"
            f"<TRNAMT>{_money(line.amount_pence)}</TRNAMT>"
            f"<FITID>{escape(line.id)}</FITID>"
            f"<NAME>{escape(line.description[:32])}</NAME>"
            f"<MEMO>{escape(line.description)}</MEMO>"
            "</STMTTRN>"
        )
    status = "<STATUS><CODE>0</CODE><SEVERITY>INFO</SEVERITY></STATUS>"
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n'
        '<?OFX OFXHEADER="200" VERSION="220" SECURITY="NONE" OLDFILEUID="NONE" NEWFILEUID="NONE"?>\n'
        "<OFX>"
        f"<SIGNONMSGSRSV1><SONRS>{status}<DTSERVER>{_ofx_dt(end)}</DTSERVER>"
        "<LANGUAGE>ENG</LANGUAGE></SONRS></SIGNONMSGSRSV1>"
        f"<BANKMSGSRSV1><STMTTRNRS><TRNUID>0</TRNUID>{status}"
        f"<STMTRS><CURDEF>{currency}</CURDEF>"
        "<BANKACCTFROM><BANKID>000000</BANKID><ACCTID>00000000</ACCTID>"
        "<ACCTTYPE>CHECKING</ACCTTYPE></BANKACCTFROM>"
        f"<BANKTRANLIST><DTSTART>{_ofx_dt(start)}</DTSTART><DTEND>{_ofx_dt(end)}</DTEND>"
        + "".join(trns)
        + "</BANKTRANLIST>"
        f"<LEDGERBAL><BALAMT>{_money(closing_balance_pence)}</BALAMT><DTASOF>{_ofx_dt(end)}</DTASOF></LEDGERBAL>"
        "</STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>\n"
    )


def bank_lines_to_qif(lines: list[BankLine]) -> str:
    out = ["!Type:Bank"]
    for line in lines:
        out += [f"D{line.date:%d/%m/%Y}", f"T{_money(line.amount_pence)}", f"P{line.description}",
                f"N{line.tx_type}", "^"]
    return "\n".join(out) + "\n"


def write_all(ds: SynthDataset, out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "bank_csv": out_dir / "bank.csv",
        "bank_ofx": out_dir / "bank.ofx",
        "bank_qif": out_dir / "bank.qif",
        "ledger_csv": out_dir / "ledger.csv",
        "truth_csv": out_dir / "truth.csv",
    }
    write_bank_csv(ds, paths["bank_csv"])
    closing = running_balances(ds)[-1] if ds.bank_lines else ds.opening_balance_pence
    paths["bank_ofx"].write_text(bank_lines_to_ofx(ds.bank_lines, closing), encoding="utf-8")
    paths["bank_qif"].write_text(bank_lines_to_qif(ds.bank_lines), encoding="utf-8")
    write_ledger_csv(ds, paths["ledger_csv"])
    write_truth_csv(ds, paths["truth_csv"])
    return paths
